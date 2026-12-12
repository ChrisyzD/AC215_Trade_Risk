import { expect, test } from "@playwright/test";

/** The browser, nginx, the API and the live folder together: the brief's news says where the feed stands and lists
 *  what the last batches changed. Screenshots go to docs/milestone4/screenshots/. */
const PROFILE = {
  role: "importer", home: "US", origins: [{ code: "SA", name: "Saudi Arabia" }],
  products: [{ label: "crude oil", hs: ["2709"] }], order: { lead_weeks: 6 },
  raw_text: "We import crude oil from Saudi Arabia into the US. Next cargo in about 6 weeks.", created_week: "2023-08-28",
};
const SHOTS = "../../docs/milestone4/screenshots";

test.beforeEach(async ({ page }) => {
  await page.addInitScript((p) => localStorage.setItem("trw.profile.v2", JSON.stringify(p)), PROFILE);
});

test("the news shows the feed's state and what each batch changed", async ({ page, request }) => {
  const live = await (await request.get("/api/v2/live")).json();
  await page.goto("/");
  const news = page.getByRole("region", { name: "From the news" });
  const strip = news.getByRole("status", { name: "News feed" });
  await expect(strip).toBeVisible();
  if (live.source === "seed") {
    await expect(strip).toContainText("Not live: a saved sample of reports");
  } else {
    await expect(strip).toContainText(`newest batch ${live.latest.batch.slice(11, 16)} UTC`);
    await strip.locator("summary").click();
    await expect(strip.locator(".live-batch").first()).toContainText("articles read");
  }
  // the tuned model has answered: a row, or a group of rows closed until asked for
  await expect(news.locator("details.upd, details.unconfirmed, details.folded").first()).toBeVisible({ timeout: 60_000 });
  await news.scrollIntoViewIfNeeded();
  await news.screenshot({ path: `${SHOTS}/news-${live.source}.png` });
  await page.screenshot({ path: `${SHOTS}/brief-${live.source}.png`, fullPage: true });
});

test("the same on a phone", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  const news = page.getByRole("region", { name: "From the news" });
  await expect(news.getByRole("status", { name: "News feed" })).toBeVisible();
  await expect(news.locator("details.upd, details.unconfirmed, details.folded").first()).toBeVisible({ timeout: 60_000 });
  await news.scrollIntoViewIfNeeded();
  await page.screenshot({ path: `${SHOTS}/news-phone.png` });
});
