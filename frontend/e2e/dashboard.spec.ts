import { test, expect, type Page } from "@playwright/test";

async function signIn(page: Page) {
  await page.goto("/");
  await page.getByLabel("Username").fill("operator");
  await page
    .getByLabel("Password", { exact: true })
    .fill("browser-test-password");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Container deployments" }),
  ).toBeVisible();
}

test("login, project details, explicit credentials and sign out", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await signIn(page);
  await expect(page.getByRole("table")).toContainText("website");
  await page.getByRole("button", { name: "View website", exact: true }).click();
  const drawer = page.getByRole("dialog", { name: "website", exact: true });
  await expect(drawer.getByText("nginx:stable", { exact: true })).toBeVisible();
  await expect(
    drawer.getByText("example-website-key", { exact: true }),
  ).toHaveCount(0);
  await drawer.getByRole("button", { name: "Reveal secrets" }).click();
  await expect(
    drawer.getByText("example-website-key", { exact: true }),
  ).toBeVisible();
  await expect(drawer.locator("pre")).toContainText(
    "X-API-Key: example-website-key",
  );
  await drawer.getByRole("button", { name: "Hide secrets" }).click();
  await expect(
    drawer.getByText("example-website-key", { exact: true }),
  ).toHaveCount(0);
  await drawer.getByRole("button", { name: "Close dialog" }).click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(
    page.getByRole("heading", { name: "Welcome back." }),
  ).toBeVisible();
  expect(errors).toEqual([]);
});

test("confirmed update appears in activity and can be inspected", async ({
  page,
}) => {
  await signIn(page);
  const row = page.getByRole("row").filter({
    has: page.getByRole("button", { name: "View website", exact: true }),
  });
  await row.getByRole("button", { name: "Update now" }).click();
  const dialog = page.getByRole("dialog", {
    name: "Update production project?",
  });
  await expect(dialog).toContainText("website");
  const queued = page.waitForResponse(
    (response) =>
      response.url().endsWith("/updates") &&
      response.request().method() === "POST",
  );
  await dialog.getByRole("button", { name: "Confirm update" }).click();
  const response = await queued;
  expect(response.status()).toBe(202);
  const accepted = await response.json();
  await expect(page.getByRole("status")).toContainText("Update queued");
  await page.getByRole("button", { name: "Activity", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Deployment activity" }),
  ).toBeVisible();
  await page
    .getByRole("button")
    .filter({ hasText: accepted.job_id.slice(0, 8) })
    .click();
  const details = page.getByRole("dialog", { name: "Update details" });
  await expect(details).toContainText(accepted.job_id);
  await expect(details).toContainText("Succeeded", { timeout: 10000 });
});

test("APIs reject unauthenticated access and authenticated mutations without CSRF", async ({
  page,
  request,
}) => {
  expect((await request.get("/api/projects")).status()).toBe(401);
  await signIn(page);
  const projects = await (await page.request.get("/api/projects")).json();
  const id = projects.items[0].id;
  expect(
    (await page.request.post(`/api/projects/${id}/updates`)).status(),
  ).toBe(403);
  expect(
    (await page.request.post(`/api/projects/${id}/credentials`)).status(),
  ).toBe(403);
});

test("layout stays within the viewport and activity filters work", async ({
  page,
}) => {
  await signIn(page);
  await expect(page.getByRole("table")).toBeVisible();
  const dimensions = await page.evaluate(() => ({
    scroll: document.documentElement.scrollWidth,
    width: window.innerWidth,
  }));
  expect(dimensions.scroll).toBeLessThanOrEqual(dimensions.width);
  await page.getByRole("button", { name: "Activity", exact: true }).click();
  await page.getByLabel("Outcome").selectOption("failed");
  await expect(page.locator(".activity-row")).toHaveCount(1);
  await expect(page.locator(".activity-row")).toContainText("research-api");
});
