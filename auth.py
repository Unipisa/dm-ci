"""Single-operator authentication, revocable sessions and bounded login throttling."""

import hashlib
import hmac
import os
import secrets
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from urllib.parse import urlsplit

from fastapi import HTTPException, Request

COOKIE = "dm_ci_session"
SESSION_SECONDS = 8 * 60 * 60


@dataclass(frozen=True)
class Settings:
    username: str
    password: str
    secret: str
    public_url: str
    secure_cookie: bool

    @classmethod
    def from_env(cls):
        url = os.getenv("DM_CI_PUBLIC_URL", "").rstrip("/")
        if url:
            parsed = urlsplit(url)
            if (
                parsed.scheme not in ("http", "https")
                or not parsed.netloc
                or parsed.username
                or parsed.password
                or parsed.path not in ("", "/")
                or parsed.query
                or parsed.fragment
            ):
                raise RuntimeError(
                    "DM_CI_PUBLIC_URL must be an http(s) origin without credentials or a path"
                )
        return cls(
            os.getenv("DM_CI_UI_USERNAME", ""),
            os.getenv("DM_CI_UI_PASSWORD", ""),
            os.getenv("DM_CI_SESSION_SECRET", ""),
            url,
            os.getenv("DM_CI_COOKIE_SECURE", "true").lower() != "false",
        )

    @property
    def enabled(self):
        return bool(self.username and self.password and len(self.secret) >= 32)


class Auth:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.sessions = {}
        self.failures = defaultdict(deque)
        self.global_attempts = deque()

    def require_enabled(self):
        if not self.settings.enabled:
            raise HTTPException(
                503,
                "Dashboard unavailable: configure UI credentials and a session secret of at least 32 characters",
            )

    def digest(self, token: str):
        return hmac.new(
            self.settings.secret.encode(), token.encode(), hashlib.sha256
        ).hexdigest()

    def check_origin(self, request: Request):
        origin = request.headers.get("origin")
        expected = self.settings.public_url or str(request.base_url).rstrip("/")
        # Requests without Origin still need JSON for login or a session CSRF token.
        if origin and origin != expected:
            raise HTTPException(403, "Invalid request origin")
        if request.headers.get("sec-fetch-site") == "cross-site":
            raise HTTPException(403, "Cross-site requests are not allowed")

    def login(self, request: Request, username: str, password: str):
        self.require_enabled()
        self.check_origin(request)
        instant = time.monotonic()
        cutoff = instant - 300
        for host in list(self.failures):
            while self.failures[host] and self.failures[host][0] < cutoff:
                self.failures[host].popleft()
            if not self.failures[host]:
                del self.failures[host]
        while self.global_attempts and self.global_attempts[0] < cutoff:
            self.global_attempts.popleft()
        host = request.client.host if request.client else "unknown"
        if len(self.failures.get(host, ())) >= 10 or len(self.global_attempts) >= 100:
            raise HTTPException(
                429,
                "Too many login attempts. Try again in five minutes.",
                headers={"Retry-After": "300"},
            )
        self.global_attempts.append(instant)
        username_ok = secrets.compare_digest(
            username.encode(), self.settings.username.encode()
        )
        password_ok = secrets.compare_digest(
            password.encode(), self.settings.password.encode()
        )
        if not (username_ok and password_ok):
            self.failures[host].append(instant)
            raise HTTPException(401, "Invalid username or password")
        self.failures.pop(host, None)
        self.prune()
        # Bound memory even when credentials are repeatedly used successfully.
        if len(self.sessions) >= 1000:
            self.sessions.pop(next(iter(self.sessions)))
        self.revoke(request)
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        self.sessions[self.digest(token)] = {
            "username": self.settings.username,
            "csrf_token": csrf,
            "expires": time.time() + SESSION_SECONDS,
        }
        return token, {"username": self.settings.username, "csrf_token": csrf}

    def prune(self):
        instant = time.time()
        self.sessions = {
            key: value
            for key, value in self.sessions.items()
            if value["expires"] > instant
        }

    def require(self, request: Request, mutation=False):
        self.require_enabled()
        self.prune()
        session = self.sessions.get(self.digest(request.cookies.get(COOKIE, "")))
        if session is None:
            raise HTTPException(401, "Please sign in")
        if mutation:
            self.check_origin(request)
            if not secrets.compare_digest(
                request.headers.get("x-csrf-token", "").encode(),
                session["csrf_token"].encode(),
            ):
                raise HTTPException(403, "Invalid CSRF token")
        return {"username": session["username"], "csrf_token": session["csrf_token"]}

    def revoke(self, request: Request):
        self.sessions.pop(self.digest(request.cookies.get(COOKIE, "")), None)
