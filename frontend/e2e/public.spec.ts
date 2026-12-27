import { expect, test } from "@playwright/test";
import { expectNoA11yViolations, signIn } from "./helpers";

test("landing page tells the story and links to contact @mobile", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/Count everyone in\./);
  await expect(page.getByRole("heading", { level: 2 })).toHaveCount(5);
  await expect(page.getByRole("link", { name: "Request a workspace" }).first()).toHaveAttribute("href", "/contact");
  await expect(page.getByRole("link", { name: "Sign in" })).toBeVisible();
});

test("pricing shows three plans and Enterprise preselects on the form", async ({ page }) => {
  await page.goto("/#pricing");
  const pricing = page.getByRole("list", { name: "Pricing" });
  for (const t of ["Starter", "Growth", "Enterprise", "₹999", "₹3,999", "up to 25 employees", "up to 100 employees", "unlimited employees"]) {
    await expect(pricing.getByText(t, { exact: false }).first()).toBeAttached();
  }
  await pricing.getByRole("link", { name: "Enterprise" }).click();
  await expect(page.getByLabel("Plan")).toHaveValue("Enterprise");
});

test("landing page has no horizontal scroll @mobile", async ({ page }) => {
  await page.goto("/");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

// Focusing a control in another beat has to bring that beat on screen, or keyboard users would be lost.
test("landing demos work from the keyboard @mobile", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator("[data-film]")).toBeAttached();
  await page.getByRole("button", { name: "Check in" }).focus();
  await page.getByRole("button", { name: "Check in" }).click();
  await expect(page.getByRole("button", { name: "Check out" })).toBeVisible();
  await page.getByRole("button", { name: "Approve Priya’s request" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "2 days approved" })).toBeVisible();
  await page.getByLabel(/Take-home on/).focus();
  await page.getByLabel(/Take-home on/).fill("100000");
  await expect(page.getByText("₹93,800")).toBeInViewport();
});

test("landing page downloads no video for reduced motion", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const videos: string[] = [];
  page.on("request", (r) => r.url().endsWith(".mp4") && videos.push(r.url()));
  await page.goto("/#pricing");
  await expect(page.getByRole("list", { name: "Pricing" })).toBeInViewport();
  await page.waitForTimeout(1000);
  expect(videos).toEqual([]);
});

test("landing page reads as a plain document without JavaScript", async ({ browser, baseURL }) => {
  const context = await browser.newContext({ javaScriptEnabled: false, baseURL });
  const page = await context.newPage();
  await page.goto("/");
  await page.getByRole("list", { name: "Pricing" }).scrollIntoViewIfNeeded();
  await expect(page.getByRole("list", { name: "Pricing" })).toBeInViewport();
  await context.close();
});

test("trust page shows what each person may see @mobile", async ({ page }) => {
  await page.goto("/trust");
  await expect(page.getByText("Priya Nair, Designer")).toBeVisible();
  await expect(page.getByText("₹60,000 a month")).toHaveCount(0);
  await page.getByRole("radio", { name: "HR and admins" }).check();
  await expect(page.getByText("₹60,000 a month")).toBeVisible();
  await page.getByRole("radio", { name: "Another company" }).check();
  await expect(page.getByText("Not shown")).toHaveCount(8);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("landing, trust, login, contact and reset pages pass axe @mobile", async ({ page }) => {
  for (const path of ["/", "/trust", "/login", "/contact", "/forgot-password"]) {
    await page.goto(path);
    await expect(page.locator("main")).toBeVisible();
    await expectNoA11yViolations(page);
  }
});

test("wrong password shows the error and stays on login", async ({ page }) => {
  await signIn(page, { email: "admin@demo.example.com", password: "not-the-password" });
  await expect(page.getByText("Invalid email or password")).toBeVisible();
  await expect(page).toHaveURL(/\/login/);
});

test("dashboard redirects to login when signed out", async ({ page }) => {
  await page.goto("/dashboard/admin");
  await expect(page).toHaveURL(/\/login/);
});

test("contact form creates an inquiry", async ({ page }) => {
  await page.goto("/contact");
  await page.getByLabel("Company").fill("Acme E2E");
  await page.getByLabel("Your name").fill("Pat Tester");
  await page.getByLabel("Work email").fill(`pat-${Date.now()}@example.com`);
  await page.getByRole("button", { name: "Request my workspace" }).click();
  await expect(page.getByRole("heading", { name: /we have it/i })).toBeVisible();
});

test("sidebar collapses to a rail without a scrollbar and the logo re-opens it", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Work email").fill("admin@demo.example.com");
  await page.getByLabel("Password").fill("password123");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL(/dashboard/);
  await page.getByRole("button", { name: "Collapse sidebar" }).click();
  const nav = page.locator("aside nav");
  expect(await nav.evaluate((n) => n.scrollWidth <= n.clientWidth)).toBe(true);
  await page.getByRole("link", { name: "Employees" }).hover();
  await expect(page.locator("span[role=presentation]", { hasText: "Employees" })).toBeVisible();
  await page.getByRole("button", { name: "Expand sidebar" }).click();
  await expect(page.getByRole("button", { name: "Collapse sidebar" })).toBeVisible();
});

test("unknown page shows the 404", async ({ page }) => {
  await page.goto("/definitely-not-here");
  await expect(page.getByRole("heading", { name: "Page not found" })).toBeVisible();
});
