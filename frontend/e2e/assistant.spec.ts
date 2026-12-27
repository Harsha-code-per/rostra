import { createHash } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";
import { ADMIN, EMPLOYEE, expectNoA11yViolations, signInOk as signIn } from "./helpers";

/** Stands in for the AI provider's answers. Everything else, such as confirming a change, uses the real server. */
async function fakeAi(page: Page, reply: object) {
  const asked: { messages: { role: string; content: string }[] }[] = [];
  await page.route("**/api/v1/assistant", (r) => r.fulfill({ json: { available: true, provider: "Groq" } }));
  await page.route("**/api/v1/assistant/chat", (r) => {
    asked.push(r.request().postDataJSON());
    return r.fulfill({ json: reply });
  });
  return asked;
}

test("without a key there is no assistant, and the app works as before", async ({ page }) => {
  await signIn(page, EMPLOYEE);
  await expect(page.getByRole("heading", { name: /^Hello/ })).toBeVisible();
  await expect(page.getByRole("button", { name: "Ask Rostra" })).toHaveCount(0);
});

test("an employee asks, and a change happens only after they confirm it", async ({ page }) => {
  const day = new Date(Date.now() + (60 + (Math.floor(Date.now() / 1000) % 200) * 7) * 86_400_000);
  day.setUTCDate(day.getUTCDate() + ((10 - day.getUTCDay()) % 7)); // a Wednesday
  const date = day.toISOString().slice(0, 10);
  const text = `Ask for unpaid leave on ${date}. Reason: House move`;
  const asked = await fakeAi(page, {
    text: "I prepared your request. Please confirm it.",
    used: ["Company calendar"],
    changes: [{ tool: "request_leave", args: { leave_type: "UNPAID", start_date: date, end_date: date, reason: "House move" }, text }],
  });
  const mine = () => page.evaluate(async () => {
    const api = (window as unknown as { __api: string }).__api;
    const { token } = JSON.parse(localStorage.getItem("rostra_session")!);
    return (await fetch(`${api}/leaves/me`, { headers: { Authorization: `Bearer ${token}` } })).text();
  });
  await page.addInitScript((api) => Object.assign(window, { __api: api }), process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8100/api/v1");

  await signIn(page, EMPLOYEE);
  await page.getByRole("button", { name: "Ask Rostra" }).click();
  const chat = page.getByRole("dialog", { name: "Ask Rostra" });
  await expect(chat.getByRole("button", { name: "Explain my latest payslip" })).toBeVisible();
  await expectNoA11yViolations(page);

  await chat.getByLabel("Your question").fill("I need a day off for moving house");
  await chat.getByRole("button", { name: "Send" }).click();
  await expect(chat.getByText("Looked at: Company calendar")).toBeVisible();
  await expectNoA11yViolations(page);
  expect(await mine()).not.toContain(date);
  await chat.getByRole("button", { name: "Confirm" }).click();
  await expect(chat.getByText("Done", { exact: true })).toBeVisible();
  expect(await mine()).toContain(date);

  // The conversation survives closing the window, and the AI is told what became of the change.
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Ask Rostra" }).click();
  await chat.getByLabel("Your question").fill("Thanks");
  await chat.getByRole("button", { name: "Send" }).click();
  await expect.poll(() => asked.length).toBe(2);
  expect(asked[1].messages[1].content).toContain("confirmed and done");
});

test("provider trouble keeps the question so it can be sent again", async ({ page }) => {
  await fakeAi(page, {});
  await page.route("**/api/v1/assistant/chat", (r) => r.fulfill({ status: 502, json: { detail: "The AI account has no credit left." } }));
  await signIn(page, EMPLOYEE);
  await page.getByRole("button", { name: "Ask Rostra" }).click();
  await page.getByLabel("Your question").fill("How many days do I have?");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("alert").filter({ hasText: "no credit left" })).toBeVisible();
  await expect(page.getByLabel("Your question")).toHaveValue("How many days do I have?");
});

test("an admin connects a provider with the company's own key", async ({ page }) => {
  let sent: Record<string, unknown> = {};
  await page.route("**/api/v1/company/ai/models", (r) => r.fulfill({ json: ["fast-model", "smart-model"] }));
  await page.route("**/api/v1/company/ai", (r) => {
    if (r.request().method() !== "PUT") return r.fallback();
    sent = r.request().postDataJSON();
    return r.fulfill({ json: { provider: "CUSTOM", base_url: "https://ai.example.com/v1", model: "smart-model", key_hint: "9876", audience: "STAFF" } });
  });
  await signIn(page, ADMIN);
  await page.goto("/dashboard/admin/settings");
  await page.getByLabel("AI provider").selectOption({ label: "Another provider" });
  await page.getByLabel("API key").fill("test-key-9876");
  await page.getByLabel("Address", { exact: true }).fill("https://ai.example.com/v1");
  await page.getByRole("button", { name: "Load the list" }).click();
  await expect(page.getByText("2 models found")).toBeVisible();
  await page.getByLabel("Model", { exact: true }).fill("smart-model");
  await page.getByRole("group", { name: "Who can use it" }).getByLabel("Only HR and admins").check();
  await expectNoA11yViolations(page);
  await page.getByRole("button", { name: "Test and connect" }).click();
  await expect(page.getByText("The assistant answered and is ready")).toBeVisible();
  expect(sent).toEqual({ provider: "CUSTOM", base_url: "https://ai.example.com/v1", key: "test-key-9876", model: "smart-model", audience: "STAFF" });
  await expect(page.getByLabel("API key")).toHaveValue("");
  await expect(page.getByLabel("API key")).toHaveAttribute("placeholder", "Saved, ends in 9876");
});

test("a person connects their own assistant after the admin allows it, and disconnects it", async ({ page, request }) => {
  const api = (process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8100/api/v1").replace("/api/v1", "");
  const callback = "http://localhost:4711/callback";
  const verifier = "v".repeat(64);
  await signIn(page, ADMIN);
  await page.goto("/dashboard/admin/settings");
  const saved = page.waitForResponse((r) => r.url().endsWith("/company/connections") && r.request().method() === "PUT" && r.ok());
  await page.getByRole("group", { name: "Who may connect one" }).getByLabel("Everyone").click();
  await saved;
  await page.evaluate(() => localStorage.clear());

  // What the assistant does: register itself, then open the browser.
  const { client_id } = await (await request.post(`${api}/register`, { data: { client_name: "Test Agent", redirect_uris: [callback], token_endpoint_auth_method: "none" } })).json();
  const ask = new URLSearchParams({ client_id, redirect_uri: callback, response_type: "code", code_challenge: createHash("sha256").update(verifier).digest("base64url"), code_challenge_method: "S256", state: "abc" });
  const opened = await request.get(`${api}/authorize?${ask}`, { maxRedirects: 0 });
  const consent = new URL(opened.headers()["location"]);
  await page.route(`${callback}**`, (r) => r.fulfill({ body: "back in the assistant" }));

  await page.goto(`${consent.pathname}${consent.search}`);
  await expect(page).toHaveURL(/login/);
  await page.getByLabel(/^(Work )?email$/i).fill(EMPLOYEE.email);
  await page.getByLabel("Password").fill(EMPLOYEE.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Connect Test Agent?" })).toBeVisible();
  await expect(page.getByText("an app on this computer")).toBeVisible();
  await expect(page.getByLabel("It may also make changes for me")).not.toBeChecked();
  await expectNoA11yViolations(page);
  await page.getByRole("button", { name: "Allow", exact: true }).click();
  await expect(page.getByText("back in the assistant")).toBeVisible();
  const back = new URL(page.url());
  expect(back.searchParams.get("state")).toBe("abc");
  const tokens = await (await request.post(`${api}/token`, { form: { grant_type: "authorization_code", code: back.searchParams.get("code")!, redirect_uri: callback, client_id, code_verifier: verifier } })).json();
  expect(tokens.scope).toBe("read");

  await page.goto("/dashboard/employee/profile");
  const card = page.getByRole("region", { name: "Connected assistants" });
  await expect(card.getByText("Can only read")).toBeVisible();
  await card.getByText("How to connect one").click();
  await expect(card.getByText(/claude mcp add --transport http rostra .*\/mcp/)).toBeVisible();
  await expectNoA11yViolations(page);
  page.once("dialog", (d) => d.accept());
  await card.getByRole("button", { name: "Disconnect Test Agent" }).click();
  await expect(page.getByText("Test Agent is disconnected")).toBeVisible();
});
