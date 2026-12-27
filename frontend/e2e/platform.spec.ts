import { expect, test } from "@playwright/test";
import { OWNER, signIn } from "./helpers";

test("platform owner creates a workspace; suspending it locks the admin out", async ({ page }) => {
  const adminEmail = `boss.${Date.now()}@example.com`;
  await signIn(page, OWNER, "/platform-admin/login");
  await expect(page).toHaveURL(/platform-admin$/);

  await page.getByRole("button", { name: "New workspace" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Company name").fill("Suspend Me Ltd");
  await dialog.getByLabel("Admin name").fill("Sam Boss");
  await dialog.getByLabel("Admin email").fill(adminEmail);
  await dialog.getByRole("button", { name: "Create workspace" }).click();
  const ready = page.getByRole("dialog", { name: /Workspace ready/ });
  const password = (await ready.locator("strong.select-all").innerText()).trim();
  await ready.getByRole("button", { name: "Done" }).click();

  await page.getByLabel("Search workspaces").fill(adminEmail);
  await expect(page.getByRole("row")).toHaveCount(2);
  await page.getByRole("button", { name: "Edit Suspend Me Ltd" }).click();
  await page.getByLabel("Plan").selectOption("Enterprise");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("changed the plan from Growth to Enterprise, the employee limit from 100 to unlimited").first()).toBeVisible();

  page.once("dialog", (d) => d.accept());
  await page.getByRole("button", { name: "Suspend Suspend Me Ltd" }).click();
  await expect(page.getByRole("button", { name: "Reactivate Suspend Me Ltd" })).toBeVisible();

  await page.evaluate(() => localStorage.clear());
  await signIn(page, { email: adminEmail, password });
  await expect(page.getByText(/workspace is suspended/i)).toBeVisible();
  await expect(page).toHaveURL(/\/login/);

  await page.evaluate(() => localStorage.clear());
  await signIn(page, OWNER, "/platform-admin/login");
  await page.getByLabel("Search workspaces").fill(adminEmail);
  await page.getByRole("button", { name: "Delete Suspend Me Ltd" }).click();
  const confirm = page.getByRole("dialog");
  await expect(confirm.getByRole("button", { name: "Delete for good" })).toBeDisabled();
  await confirm.getByLabel(/^Type Suspend Me Ltd/).fill("Suspend Me Ltd");
  await confirm.getByRole("button", { name: "Delete for good" }).click();
  await expect(page.getByText("No workspace matches your search.")).toBeVisible();
  await expect(page.getByText("deleted the workspace Suspend Me Ltd and all its data").first()).toBeVisible();
});

test("the console has its own address, and customer pages are not on it", async ({ page }) => {
  const admin = "http://localhost:3100";
  await page.goto("/platform-admin");
  await expect(page).toHaveURL(`${admin}/platform-admin/login`);
  await page.goto(admin);
  await expect(page).toHaveURL(`${admin}/platform-admin/login`);
  await page.goto(`${admin}/dashboard/admin`);
  await expect(page).toHaveURL(/^http:\/\/127\.0\.0\.1:3100\/login/);
});

test("non-platform users are turned away from the console", async ({ page }) => {
  await signIn(page, { email: "alex.rivera@demo.example.com", password: "password123" }, "/platform-admin/login");
  await expect(page.getByText(/restricted to Rostra platform staff/)).toBeVisible();
});

test("the platform owner cannot use the customer sign-in", async ({ page }) => {
  await signIn(page, OWNER);
  await expect(page.getByText(/Platform staff sign in at/)).toBeVisible();
  await expect(page).toHaveURL(/\/login/);
});
