import { expect, test } from "@playwright/test";
import { OWNER, appCode, expectNoA11yViolations, signInOk } from "./helpers";

test.describe.configure({ mode: "serial" });

const PASSWORD = "Own#Pass2026";
const admin = `asha.${Date.now()}@example.com`;
let temporary = "";

test("a new company imports its people from a spreadsheet", async ({ page }) => {
  await signInOk(page, OWNER, "/platform-admin/login");
  await page.getByRole("button", { name: "New workspace" }).click();
  await page.getByLabel("Company name").fill("Spreadsheet Ltd");
  await page.getByLabel("Admin name").fill("Asha Rao");
  await page.getByLabel("Admin email").fill(admin);
  await page.getByRole("button", { name: "Create workspace" }).click();
  temporary = (await page.getByRole("dialog", { name: /Workspace ready/ }).locator("strong.select-all").innerText()).trim();
  await page.evaluate(() => localStorage.clear());

  await signInOk(page, { email: admin, password: temporary });
  await page.getByLabel("Temporary password").fill(temporary);
  await page.getByLabel("New password", { exact: true }).fill(PASSWORD);
  await page.getByLabel("Confirm new password").fill(PASSWORD);
  await page.getByRole("button", { name: "Set password" }).click();
  await expect(page).toHaveURL(/dashboard\/admin/);

  await page.goto("/dashboard/admin/employees");
  await page.getByRole("button", { name: "Import" }).click();
  const head = "First name,Last name,Work email,Department,Job title,Joining date,Monthly wage\n";
  const upload = (text: string) => page.getByLabel("CSV file").setInputFiles({ name: "people.csv", mimeType: "text/csv", buffer: Buffer.from(head + text) });
  await upload("Ravi,Das,nobody,Sales,Agent,01/04/2026,45000\n");
  await expect(page.getByText("Work email is not valid")).toBeVisible();
  await expect(page.getByRole("button", { name: "Add people" })).toBeDisabled();
  await expectNoA11yViolations(page);

  await upload(`Ravi,Das,ravi.${admin},Sales,Agent,01/04/2026,45000\nMeera,Iyer,meera.${admin},Sales,Lead,2026-05-04,\n`);
  await expect(page.getByText("1 April 2026")).toBeVisible();
  await page.getByRole("button", { name: "Add 2 people" }).click();
  await expect(page.getByRole("heading", { name: "2 people added" })).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download links" }).click();
  expect((await download).suggestedFilename()).toBe("rostra-sign-in-links.csv");
  page.once("dialog", (d) => d.accept());
  await page.getByRole("button", { name: "Done" }).click();
  await expect(page.getByText("Meera Iyer")).toBeVisible();
});

test("the admin downloads all data, then requires two-step sign-in and has to set it up", async ({ page }) => {
  await signInOk(page, { email: admin, password: PASSWORD });
  await page.goto("/dashboard/admin/settings");
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download all data" }).click();
  expect((await download).suggestedFilename()).toBe("rostra-company-data.zip");

  await page.getByLabel(/Everyone needs two-step sign-in/).check();
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByText("Settings saved")).toBeVisible();
  await page.goto("/dashboard/admin/employees");
  await expect(page).toHaveURL(/set-up-two-step/);
  await expectNoA11yViolations(page);

  await page.getByRole("button", { name: "Turn on" }).click();
  await page.getByLabel("Your password").fill(PASSWORD);
  await page.getByRole("button", { name: "Continue" }).click();
  const secret = await page.locator("span.select-all").innerText();
  await page.getByLabel("Code from the app").fill(appCode(secret));
  await page.getByRole("dialog").getByRole("button", { name: "Turn on" }).click();
  await page.getByRole("button", { name: "I saved them" }).click();
  await expect(page).toHaveURL(/dashboard\/admin/);
  await page.goto("/dashboard/admin/employees");
  await expect(page.getByText("Meera Iyer")).toBeVisible();
});
