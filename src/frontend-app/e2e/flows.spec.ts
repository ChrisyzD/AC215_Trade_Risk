import { expect, test } from "@playwright/test";

/** The primary user flows, through the browser, nginx and the API: a new user describes their business and gets a
 *  brief; a user browses the measures and opens one; an unknown address says so. Screenshots go to
 *  docs/milestone4/screenshots/. */
const SHOTS = "../../docs/milestone4/screenshots";

test("a new user describes their business and gets their brief", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Tell us what you trade." })).toBeVisible();
  const side = page.getByRole("complementary", { name: "Your trade and what it shows" });
  await expect(side.getByRole("button", { name: "Type your trade on the left first" })).toBeDisabled();   // nothing described yet
  await page.getByRole("button", { name: /Auto parts distributor, US/ }).click();                       // a preset fills the box
  const start = side.getByRole("button", { name: "Show what affects my trade" });
  await expect(start).toBeEnabled({ timeout: 60_000 });                // the API read the sentence into a trade
  await expect(side).toContainText("You buy");
  await page.screenshot({ path: `${SHOTS}/flow-1-onboarding.png`, fullPage: true });
  await start.click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1);
  await expect(page.getByRole("heading", { name: "Tell us what you trade." })).toHaveCount(0);
  const news = page.getByRole("region", { name: "From the news" });
  await expect(news).toBeVisible({ timeout: 60_000 });
  // the stories have loaded: cards, or the sentence that says none touches this user
  // the updates have loaded: rows, or the heading that says none affects this trade
  await expect(news.locator("details.upd").first().or(news.getByRole("heading", { name: /No update affects/ }))).toBeVisible({ timeout: 90_000 });
  const saved = await page.evaluate(() => JSON.parse(localStorage.getItem("trw.profile.v2") ?? "null"));
  expect(saved.products.length).toBeGreaterThan(0);
  expect(saved.matching.buys.length).toBeGreaterThan(0);
  await page.screenshot({ path: `${SHOTS}/flow-2-brief.png`, fullPage: true });
});

test("a user browses the measures and opens one", async ({ page }) => {
  await page.goto("/explore");
  await expect(page.getByRole("heading", { name: "US duty cases, to the end of 2024." })).toBeVisible();
  const first = page.locator("a[href*='/measures/']").first();
  await expect(first).toBeVisible({ timeout: 30_000 });
  await page.screenshot({ path: `${SHOTS}/flow-3-explore.png` });
  await first.click();
  await expect(page).toHaveURL(/\/measures\//);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible({ timeout: 30_000 });
  await page.screenshot({ path: `${SHOTS}/flow-4-measure.png`, fullPage: true });
});

test("the API answers through the web server, and an unknown page says so", async ({ page, request }) => {
  const meta = await request.get("/api/v2/meta");
  expect(meta.ok()).toBeTruthy();
  expect((await meta.json()).cases).toBeGreaterThan(0);
  expect((await request.get("/api/health")).ok()).toBeTruthy();
  await page.goto("/no-such-page");
  await expect(page.getByRole("main")).toContainText(/not found|no such|doesn.t exist|nothing here/i);
});
