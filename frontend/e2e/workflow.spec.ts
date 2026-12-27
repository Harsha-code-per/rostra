import { expect, test } from "@playwright/test";
import { ADMIN, EMPLOYEE, appCode, expectNoA11yViolations, signIn as submitSignIn, signInOk as signIn } from "./helpers";

test.describe.configure({ mode: "serial" });

const stamp = Date.now();
const newbie = { email: `jo.${stamp}@example.com`, first: "Jo", last: "Newhire", code: `E2E-${String(stamp).slice(-6)}` };
let tempPassword = "";

test("admin onboards an employee and gets a one-time password", async ({ page }) => {
  await signIn(page, ADMIN);
  await expect(page).toHaveURL(/dashboard\/admin/);
  await expect(page.getByText("Total staff")).toBeVisible();

  await page.goto("/dashboard/admin/employees");
  await page.getByRole("button", { name: "Onboard employee" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("First name").fill(newbie.first);
  await dialog.getByLabel("Last name").fill(newbie.last);
  await dialog.getByLabel("Work email").fill(newbie.email);
  await dialog.getByLabel("Department").fill("Support");
  await dialog.getByLabel("Job title").fill("Agent");
  await dialog.getByLabel("Employee ID").fill(newbie.code);
  await dialog.getByRole("button", { name: "Onboard" }).click();

  const creds = page.getByRole("dialog", { name: /sign-in details/i });
  await expect(creds).toBeVisible();
  tempPassword = (await creds.locator("strong.select-all").innerText()).trim();
  expect(tempPassword.length).toBeGreaterThan(12);
  await creds.getByRole("button", { name: "Done" }).click();
  await expect(page.getByText(`${newbie.first} ${newbie.last}`)).toBeVisible();
});

test("new hire must set a password, and the session survives it", async ({ page }) => {
  await signIn(page, { email: newbie.email, password: tempPassword });
  await expect(page).toHaveURL(/force-password-reset/);
  await page.getByLabel("Temporary password").fill(tempPassword);
  await page.getByLabel("New password", { exact: true }).fill("Brand#NewPass9");
  await page.getByLabel("Confirm new password").fill("Brand#NewPass9");
  await page.getByRole("button", { name: "Set password" }).click();
  await expect(page).toHaveURL(/dashboard\/employee/);
  // Regression: the old client kept a dead token here and every call then failed with 401.
  await expect(page.getByRole("heading", { name: `Hello, ${newbie.first}` })).toBeVisible();
  await expect(page.getByText("Could not load")).toHaveCount(0);
});

test("employee checks in, then asks for leave", async ({ page }) => {
  await signIn(page, { email: newbie.email, password: "Brand#NewPass9" });
  await expect(page).toHaveURL(/dashboard\/employee/);
  await page.getByRole("button", { name: "Check in" }).click();
  await expect(page.getByRole("button", { name: "Check out" })).toBeVisible();

  await page.getByRole("button", { name: "Apply for leave" }).click();
  const dialog = page.getByRole("dialog");
  const monday = new Date(Date.now() + 14 * 86_400_000);
  monday.setUTCDate(monday.getUTCDate() + ((8 - monday.getUTCDay()) % 7));
  const day = (n: number) => new Date(monday.getTime() + n * 86_400_000).toISOString().slice(0, 10);
  await dialog.getByLabel("From").fill(day(0));
  await dialog.getByLabel("To").fill(day(7)); // Monday to Monday: six working days, or fewer with holidays
  await dialog.getByLabel("Reason").fill("E2E family event");
  await dialog.getByRole("button", { name: "Send request" }).click();
  await expect(page.getByText("Leave request sent to HR")).toBeVisible();
  await expect(page.getByText("6 working days")).toBeVisible();
});

test("admin approves it and the employee sees the decision", async ({ page }) => {
  await signIn(page, ADMIN);
  await page.goto("/dashboard/admin/leaves");
  const card = page.locator("div", { hasText: `${newbie.first} ${newbie.last}` }).filter({ has: page.getByRole("button", { name: /Review/ }) }).last();
  await card.getByRole("button", { name: /Review/ }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Approve" }).click();
  await expect(page.getByText("Request approved")).toBeVisible();

  await page.evaluate(() => localStorage.clear());
  await signIn(page, { email: newbie.email, password: "Brand#NewPass9" });
  await page.goto("/dashboard/employee/leaves");
  await expect(page.getByRole("cell", { name: "APPROVED" })).toBeVisible();
});

test("employee cancels the leave and gets the days back", async ({ page }) => {
  await signIn(page, { email: newbie.email, password: "Brand#NewPass9" });
  await page.goto("/dashboard/employee/leaves");
  await page.getByRole("button", { name: /^Cancel leave from/ }).click();
  await expect(page.getByRole("cell", { name: "CANCELLED" })).toBeVisible();
  await expect(page.getByText("0 used this year").first()).toBeVisible();
});

test("admin sets a salary, closes the month, and the employee gets a final payslip", async ({ page }) => {
  await signIn(page, ADMIN);
  await page.goto("/dashboard/admin/payroll");
  await expect(page.getByText(`${newbie.first} ${newbie.last} has no salary set`)).toBeVisible();
  await page.getByRole("button", { name: `Edit salary for ${newbie.first} ${newbie.last}` }).click();
  const salary = page.getByRole("dialog", { name: "Salary" });
  await salary.getByLabel(/Monthly gross wage/).fill("60000");
  await expect(salary.getByText("₹56,800")).toBeVisible(); // less PF 3,000 and Karnataka professional tax 200, unless it is February
  await salary.getByRole("button", { name: "Save salary" }).click();
  await expect(page.getByText(/^Salary saved for/)).toBeVisible();

  const extra = page.getByRole("region", { name: "One-off payments and deductions" });
  await extra.getByLabel("Person").selectOption({ label: `${newbie.first} ${newbie.last} (${newbie.code})` });
  await extra.getByLabel("Name on the payslip").fill("Welcome bonus");
  await extra.getByLabel("Amount (₹)").fill("5000");
  await extra.getByRole("button", { name: "Add", exact: true }).click();
  await expect(extra.getByText("+₹5,000")).toBeVisible();
  await expectNoA11yViolations(page);

  await page.goto("/dashboard/admin/employees");
  await page.getByRole("button", { name: `Edit ${newbie.first} ${newbie.last}` }).click();
  const profile = page.getByRole("dialog", { name: "Edit profile" });
  await profile.getByLabel("PAN").fill("ABCPD1234E");
  await profile.getByLabel("Bank account number").fill("001234567890");
  await profile.getByLabel("IFSC").fill("HDFC0001234");
  await profile.getByRole("button", { name: "Save details" }).click();
  await expect(profile.getByText("Saved: ••••7890")).toBeVisible();
  await expectNoA11yViolations(page);
  await profile.getByLabel("Works in").selectOption({ label: "Karnataka" });
  await profile.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("Profile updated")).toBeVisible();

  await page.goto("/dashboard/admin/payroll");
  await page.getByRole("button", { name: "Close month" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Close month" }).click();
  await expect(page.getByText(/cannot alter these payslips/)).toBeVisible();
  const payments = page.waitForEvent("download");
  await page.getByRole("button", { name: "Bank payments" }).click();
  expect((await payments).suggestedFilename()).toMatch(/^bank-payments-.*\.csv$/);
  await expect(page.getByText("Not in the bank payments:")).toBeVisible();
  await expectNoA11yViolations(page);

  await page.evaluate(() => localStorage.clear());
  await signIn(page, { email: newbie.email, password: "Brand#NewPass9" });
  await page.goto("/dashboard/employee/payroll");
  await expect(page.getByText(/^Final\. HR closed this month/)).toBeVisible();
  await expect(page.getByText("Welcome bonus")).toBeVisible();
  const file = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download PDF" }).click();
  expect((await file).suggestedFilename()).toMatch(/^Payslip_E2E-.*\.pdf$/);

  await page.goto("/dashboard/employee/profile");
  await expect(page.getByText("••••234E")).toBeVisible();
  await expect(page.getByText(/set the monthly wage to ₹60,000/)).toBeVisible();

  await page.evaluate(() => localStorage.clear());
  await signIn(page, ADMIN);
  await page.goto("/dashboard/admin/payroll");
  await page.getByRole("button", { name: "Reopen month" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Reopen month" }).click();
  await expect(page.getByRole("button", { name: "Close month" })).toBeEnabled();
});

test("admin adds a holiday and the change log records it", async ({ page }) => {
  await signIn(page, ADMIN);
  await page.goto("/dashboard/admin/settings");
  const name = `Festival ${stamp}`;
  await page.getByLabel("Date", { exact: true }).fill("2031-01-26");
  await page.getByLabel("Name", { exact: true }).fill(name);
  await page.getByRole("button", { name: "Add holiday" }).click();
  await expect(page.getByText(name)).toBeVisible();
  await page.getByRole("button", { name: `Remove ${name}` }).click();
  await expect(page.getByText(name)).toHaveCount(0);
  await page.goto("/dashboard/admin/activity");
  await expect(page.getByText(`added the holiday ${name}`)).toBeVisible();
});

test("employees cannot open the admin area", async ({ page }) => {
  await signIn(page, EMPLOYEE);
  await expect(page).toHaveURL(/dashboard\/employee/);
  await page.goto("/dashboard/admin");
  await expect(page).toHaveURL(/dashboard\/employee/);
});

test("signed-in pages pass axe", async ({ page }) => {
  await signIn(page, ADMIN);
  for (const path of ["/dashboard/admin", "/dashboard/admin/employees", "/dashboard/admin/attendance", "/dashboard/admin/leaves", "/dashboard/admin/payroll", "/dashboard/admin/analytics", "/dashboard/admin/activity", "/dashboard/admin/settings"]) {
    await page.goto(path);
    await expect(page.locator("main h1").first()).toBeVisible();
    await expect(page.getByText(/Loading|Calculating/)).toHaveCount(0, { timeout: 20_000 });
    await expectNoA11yViolations(page);
    await page.setViewportSize({ width: 390, height: 844 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth), `${path} is wider than a phone`).toBeLessThanOrEqual(390);
    await page.setViewportSize({ width: 1280, height: 720 });
  }
  await page.evaluate(() => localStorage.clear());
  await signIn(page, EMPLOYEE);
  for (const path of ["/dashboard/employee", "/dashboard/employee/attendance", "/dashboard/employee/leaves", "/dashboard/employee/payroll", "/dashboard/employee/profile"]) {
    await page.goto(path);
    await expect(page.locator("main h1").first()).toBeVisible();
    await expect(page.getByText(/^Loading/)).toHaveCount(0, { timeout: 20_000 });
    await expectNoA11yViolations(page);
  }
});

test("two-step sign-in: turn on, sign in with a code, turn off", async ({ page }) => {
  const who = { email: "alex.rivera@demo.example.com", password: "password123" };
  await signIn(page, who);
  await page.goto("/dashboard/employee/profile");
  await page.getByRole("button", { name: "Turn on" }).click();
  await page.getByLabel("Your password").fill(who.password);
  await page.getByRole("button", { name: "Continue" }).click();
  const secret = await page.getByRole("dialog").locator(".select-all").innerText();
  await expectNoA11yViolations(page);
  const step = Math.floor(Date.now() / 30_000);
  await page.getByLabel("Code from the app").fill(appCode(secret, step));
  await page.getByRole("dialog").getByRole("button", { name: "Turn on" }).click();
  const codes = page.getByRole("dialog").getByRole("listitem");
  await expect(codes).toHaveCount(8);
  const recovery = await codes.allInnerTexts();
  await page.getByRole("button", { name: "I saved them" }).click();
  await expect(page.getByRole("heading", { name: "Two-step sign-in is on" })).toBeVisible();

  await page.evaluate(() => localStorage.clear());
  await submitSignIn(page, who);
  await page.getByLabel("Code from your authenticator app").fill(appCode(secret, step + 1));
  await expectNoA11yViolations(page);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/dashboard\/employee/);

  await page.goto("/dashboard/employee/profile");
  await page.getByRole("button", { name: "Turn off" }).click();
  await page.getByLabel("Your password").fill(who.password);
  await page.getByLabel("Code from the app").fill(recovery[0]);
  await page.getByRole("dialog").getByRole("button", { name: "Turn off" }).click();
  await expect(page.getByRole("heading", { name: "Two-step sign-in is off" })).toBeVisible();
});
