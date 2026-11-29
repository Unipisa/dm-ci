import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { Project } from "../types";
import { api } from "../api";
import { Credentials } from "./Credentials";
import { Login } from "./Login";
import { ProjectList } from "./ProjectList";
import { UpdateConfirm } from "./UpdateConfirm";
import { CopyButton } from "./Common";

vi.mock("../api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api")>()),
  api: vi.fn(),
}));
const request = vi.mocked(api);
const project: Project = {
  id: "project-id",
  name: "website",
  directory: "/srv/website",
  configured: true,
  configuration_error: null,
  key_count: 1,
  latest_update: null,
  queued: 0,
  running: 0,
};

describe("production actions", () => {
  it("only queues an update after confirmation and blocks double submission", async () => {
    let resolve: (value: unknown) => void = () => {};
    request.mockImplementation(
      () =>
        new Promise((done) => {
          resolve = done;
        }),
    );
    const onQueued = vi.fn();
    render(
      <UpdateConfirm
        project={project}
        csrf="csrf-token"
        onClose={vi.fn()}
        onQueued={onQueued}
      />,
    );
    expect(request).not.toHaveBeenCalled();
    const button = screen.getByRole("button", { name: "Confirm update" });
    fireEvent.click(button);
    fireEvent.click(button);
    expect(request).toHaveBeenCalledTimes(1);
    expect(request).toHaveBeenCalledWith(
      "/api/projects/project-id/updates",
      { method: "POST" },
      "csrf-token",
    );
    expect(screen.getByRole("button", { name: "Queuing…" })).toBeDisabled();
    resolve({
      status: "queued",
      job_id: "job-id",
      project_dir: "/srv/website",
    });
    await waitFor(() => expect(onQueued).toHaveBeenCalledOnce());
  });

  it("cancels without issuing an update request", async () => {
    const close = vi.fn();
    render(
      <UpdateConfirm
        project={project}
        csrf="csrf"
        onClose={close}
        onQueued={vi.fn()}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(close).toHaveBeenCalledOnce();
    expect(request).not.toHaveBeenCalled();
  });

  it("keeps the confirmation open with a useful error if the queue is full", async () => {
    request.mockRejectedValue(new Error("Update queue is full"));
    const onQueued = vi.fn();
    render(
      <UpdateConfirm
        project={project}
        csrf="csrf"
        onClose={vi.fn()}
        onQueued={onQueued}
      />,
    );
    await userEvent.click(
      screen.getByRole("button", { name: "Confirm update" }),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Update queue is full",
    );
    expect(onQueued).not.toHaveBeenCalled();
    expect(
      screen.getByRole("button", { name: "Confirm update" }),
    ).toBeEnabled();
  });

  it("disables actions for active jobs and invalid configuration", () => {
    render(
      <ProjectList
        projects={[
          { ...project, running: 1 },
          { ...project, id: "missing", name: "missing", configured: false },
        ]}
        onSelect={vi.fn()}
        onUpdate={vi.fn()}
        accepting
      />,
    );
    expect(screen.getAllByRole("button", { name: "Update now" })).toHaveLength(
      2,
    );
    for (const button of screen.getAllByRole("button", { name: "Update now" }))
      expect(button).toBeDisabled();
  });
});

describe("credentials and authentication", () => {
  it("fetches credentials only after explicit reveal and removes them on hide", async () => {
    request.mockResolvedValue({
      items: [{ api_key: "sensitive-key", curl: "curl example" }],
    });
    render(<Credentials projectId="project-id" csrf="csrf" count={1} />);
    expect(request).not.toHaveBeenCalled();
    expect(screen.queryByText("sensitive-key")).not.toBeInTheDocument();
    await userEvent.click(
      screen.getByRole("button", { name: "Reveal secrets" }),
    );
    expect(await screen.findByText("sensitive-key")).toBeInTheDocument();
    expect(request).toHaveBeenCalledWith(
      "/api/projects/project-id/credentials",
      expect.objectContaining({ method: "POST" }),
      "csrf",
    );
    await userEvent.click(screen.getByRole("button", { name: "Hide secrets" }));
    expect(screen.queryByText("sensitive-key")).not.toBeInTheDocument();
    expect(screen.queryByText("curl example")).not.toBeInTheDocument();
  });

  it("signs in with username and password, then passes the session upward", async () => {
    const session = { username: "operator", csrf_token: "csrf" };
    request.mockResolvedValue(session);
    const onLogin = vi.fn();
    render(<Login onLogin={onLogin} />);
    await userEvent.type(screen.getByLabelText("Username"), "operator");
    await userEvent.type(screen.getByLabelText("Password"), "password");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(request).toHaveBeenCalledWith("/api/login", {
      method: "POST",
      body: JSON.stringify({ username: "operator", password: "password" }),
    });
    expect(onLogin).toHaveBeenCalledWith(session);
  });

  it("clears the entered password after failed login", async () => {
    request.mockRejectedValue(new Error("Invalid username or password"));
    render(<Login onLogin={vi.fn()} />);
    await userEvent.type(screen.getByLabelText("Username"), "operator");
    await userEvent.type(screen.getByLabelText("Password"), "wrong");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Invalid username or password",
    );
    expect(screen.getByLabelText("Password")).toHaveValue("");
  });

  it("reports clipboard failure without pretending the command was copied", async () => {
    vi.mocked(navigator.clipboard.writeText).mockRejectedValueOnce(
      new Error("Denied"),
    );
    render(<CopyButton value="command" label="Copy command" />);
    fireEvent.click(screen.getByRole("button", { name: "Copy command" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Copy unavailable",
    );
    expect(screen.queryByText("Copied")).not.toBeInTheDocument();
  });
});
