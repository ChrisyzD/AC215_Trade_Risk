import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { addDays, countWord, fmt, fmtDay, fmtLong, mondayOf, pct } from "../src/format";
import quiet from "./fixtures/brief-2023-04-17.json";
import brief from "./fixtures/brief-2023-09-04.json";
import news from "./fixtures/measure-2023-01-02.json";
import active from "./fixtures/measure-2023-09-04.json";
import settled from "./fixtures/measure-2023-10-23.json";
import parse from "./fixtures/parse.json";
import question from "./fixtures/preview-question.json";
import preview from "./fixtures/preview.json";
import { PROFILE, renderAt, stubApi } from "./helpers";

const ID = "adcvd-701-TA-684";
const measures: Record<string, unknown> = { "2023-09-04": active, "2023-01-02": news, "2023-10-23": settled };

describe("Monday brief", () => {
  it("leads with the one change, the number for the user's date and what to do", async () => {
    const calls = stubApi((_m, p) => (p === "/v2/brief" ? brief : undefined));
    renderAt("/?as_of=2023-09-04");
    expect(await screen.findByRole("heading", { level: 1, name: "One change this week touches your orders." })).toBeInTheDocument();
    expect(screen.getByText("Before your 15 Nov order")).toBeInTheDocument();
    expect(screen.getByText("26%")).toBeInTheDocument();
    expect(screen.getByText(/Ask your broker if cash deposits already apply/)).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "5 of 7 steps done, the sixth is next" })).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/v2/brief")?.body).toEqual({ profile: { role: "importer", home: "US", origins: ["VN"], products: [{ label: "pressure washers", hs: ["8424"], match: "any" }], order: { date: "2023-11-15" }, follow: [], mute: [] }, as_of: "2023-09-04" });
  });

  it("says so with confidence in a quiet week", async () => {
    stubApi((_m, p) => (p === "/v2/brief" ? quiet : undefined));
    renderAt("/?as_of=2023-04-17");
    expect(await screen.findByRole("heading", { level: 1, name: "Nothing changed this week." })).toBeInTheDocument();
    expect(screen.getByText("You do not need to do anything this week.")).toBeInTheDocument();
    expect(screen.getByText("Nothing has settled in the last four weeks.")).toBeInTheDocument();
  });

  it("shows the first-week version on the week the profile was made", async () => {
    stubApi((_m, p) => (p === "/v2/brief" ? brief : undefined));
    renderAt("/?as_of=2023-09-04", { ...PROFILE, created_week: "2023-09-04" });
    expect(await screen.findByText("Your first brief · 4 Sep 2023")).toBeInTheDocument();
    expect(screen.getByText("What we understood")).toBeInTheDocument();
    expect(screen.getByText("First reading. No change to show yet.")).toBeInTheDocument();
  });

  it("reads one box as you type, shows the profile with where each item came from, and the brief it would show", async () => {
    const calls = stubApi((_m, p) => (p === "/v2/profile/parse" ? parse : p === "/v2/profile/preview" ? preview : p === "/v2/brief" ? brief : p === "/v2/countries" ? { items: [] } : undefined));
    renderAt("/?as_of=2023-09-04", null);
    expect(screen.getByRole("heading", { name: "Tell us what you import." })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Describe your goods to start" })).toBeDisabled();
    await userEvent.type(screen.getByLabelText(/What do you buy/), "pressure washers from Vietnam, next order 15 Nov 2023");
    const side = screen.getByRole("complementary", { name: "Your profile and what it shows" });
    expect(await within(side).findByText("Duties on gas powered pressure washers from China and Vietnam", {}, { timeout: 3000 })).toBeInTheDocument();
    expect(within(side).getByText("you wrote “Next order 15 Nov 2023”")).toBeInTheDocument();
    expect(within(side).getByText(/open measure touches your goods/)).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/v2/profile/parse")?.body).toMatchObject({ as_of: "2023-09-04" });
    await userEvent.click(within(side).getByRole("button", { name: "Remove Vietnam" }));
    expect(within(side).getByText("Any country")).toBeInTheDocument();
    await userEvent.click(within(side).getByRole("button", { name: "Start my brief" }));
    expect(await screen.findByText("Your first brief · 4 Sep 2023")).toBeInTheDocument();
    const saved = JSON.parse(localStorage.getItem("trw.profile.v2")!);
    expect(saved.origins).toEqual([]);
    expect(saved.products[0]).toMatchObject({ label: "pressure washers", match: "name" });
  });

  it("says how to use it and offers businesses to start from; one click fills the box", async () => {
    stubApi((_m, p) => (p === "/v2/profile/parse" ? parse : p === "/v2/profile/preview" ? preview : p === "/v2/countries" ? { items: [] } : undefined));
    renderAt("/", null);
    const how = screen.getByRole("region", { name: "How to use" });
    expect(within(how).getAllByRole("listitem").slice(0, 3).map((li) => li.textContent)).toEqual([
      expect.stringMatching(/^Describe your business/), expect.stringMatching(/^Check what we understood/), expect.stringMatching(/^Read the news that touches you/)]);
    const list = within(how).getByRole("list", { name: "Preset businesses" });
    expect(within(list).getAllByRole("button")).toHaveLength(4);
    await userEvent.click(within(list).getByRole("button", { name: /Energy importer, Japan/ }));
    expect(screen.getByLabelText(/What do you buy/)).toHaveValue("We import LNG and crude oil from Qatar and Saudi Arabia into Japan.");
    expect(screen.queryByRole("region", { name: "How to use" })).not.toBeInTheDocument();   // out of the way once there is text
  });

  it("folds the duty cases into one closed line when none touches the user", async () => {
    const none = { ...brief, changed: [], watching: [], settled: [] };
    stubApi((_m, p) => (p === "/v2/brief" ? none : undefined));
    renderAt("/?as_of=2023-09-04", { ...PROFILE, created_week: "2023-09-04" });
    const fold = (await screen.findByText("No US duty case touches your goods")).closest("details")!;
    expect(fold).not.toHaveAttribute("open");
    expect(screen.getByText("What we understood")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Your brief");    // no headline about nothing
    expect(screen.queryByText(/Nothing we follow/)).not.toBeInTheDocument();
  });

  it("asks only a question whose answer changes the brief, and applies the answer", async () => {
    const calls = stubApi((_m, p, b) => (p === "/v2/profile/parse" ? parse
      : p === "/v2/profile/preview" ? (b.skip.length ? preview : question) : p === "/v2/countries" ? { items: [] } : undefined));
    renderAt("/?as_of=2023-09-04", null);
    await userEvent.type(screen.getByLabelText(/What do you buy/), "disposable food trays");
    expect(await screen.findByRole("heading", { name: "Which of these are your disposable food trays?" }, { timeout: 3000 })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /^paper plates/ }));
    await waitFor(() => expect(calls.filter((c) => c.path === "/v2/profile/preview").at(-1)?.body.skip).toEqual(["goods:disposable food trays"]), { timeout: 3000 });
    expect(screen.queryByRole("heading", { name: /Which of these/ })).not.toBeInTheDocument();
  });
});

describe("Measure page", () => {
  const route = (_m: string, p: string, b: any) => (p === `/v2/measures/${ID}` ? measures[b.as_of] : undefined);

  it("answers in order: does it hit me, how likely by my date, where it stands, why", async () => {
    stubApi(route);
    renderAt(`/measures/${ID}?as_of=2023-09-04`);
    expect(await screen.findByText("Yes, this touches your business:")).toBeInTheDocument();
    expect(screen.getByText("Before your next order, 15 Nov 2023")).toBeInTheDocument();
    expect(screen.getByText(/About a 1 in 4 chance/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Where it stands" })).toBeInTheDocument();
    expect(screen.getByText("Next, around mid-October")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Why 26%" })).toBeInTheDocument();
    expect(screen.getByText("Week 10 of the final phase")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Official record" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "News" })).toBeInTheDocument();
  });

  it("lets the user follow a measure that does not match, and remembers it in the profile", async () => {
    stubApi((_m, p) => (p === `/v2/measures/${ID}` ? { ...(active as object), touches_you: false } : undefined));
    renderAt(`/measures/${ID}?as_of=2023-09-04`);
    await userEvent.click(await screen.findByRole("button", { name: "Follow this measure" }));
    expect(JSON.parse(localStorage.getItem("trw.profile.v2")!).follow).toEqual([ID]);
    expect(await screen.findByText("Following")).toBeInTheDocument();
  });

  it("gives every chart a table", async () => {
    stubApi(route);
    renderAt(`/measures/${ID}?as_of=2023-09-04`);
    const road = (await screen.findByRole("heading", { name: "The road to your order" })).closest(".card") as HTMLElement;
    await userEvent.click(within(road).getByRole("button", { name: "Show as table" }));
    expect(within(road).getByRole("table")).toBeInTheDocument();
    expect(within(road).getByText("15 Nov 2023 (your date)")).toBeInTheDocument();
  });

  it("has no number before anything official, and says why", async () => {
    stubApi(route);
    renderAt(`/measures/${ID}?as_of=2023-01-02`);
    expect(await screen.findByText("No number yet")).toBeInTheDocument();
    expect(screen.getByText("News only, nothing official")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "What would come next" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /^Why/ })).not.toBeInTheDocument();
    expect(screen.getByText(/Nothing official yet/)).toBeInTheDocument();
  });

  it("compares what we said with what happened once settled", async () => {
    stubApi(route);
    renderAt(`/measures/${ID}?as_of=2023-10-23`);
    expect(await screen.findByText("In force")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "What we said, and what happened" })).toBeInTheDocument();
    expect(screen.getByText("In force on 18 Oct 2023")).toBeInTheDocument();
    expect(screen.getByText(/The second opinion, which reads Commerce's deadlines, was closer/)).toBeInTheDocument();
  });
});

describe("Time travel", () => {
  it("makes the past obvious and goes back to today", async () => {
    stubApi((_m, p, b) => (p === "/v2/brief" ? { ...brief, as_of: b.as_of } : undefined));
    renderAt("/?as_of=2023-09-04");
    const banner = await screen.findByRole("status");
    expect(banner).toHaveTextContent("You are looking at the past: Monday 4 September 2023");
    await userEvent.click(within(banner).getByRole("button", { name: "Back to today" }));
    await waitFor(() => expect(screen.queryByRole("status")).not.toBeInTheDocument());
  });
});

describe("format", () => {
  it("writes dates the way the design does", () => {
    expect(fmt("2023-09-04")).toBe("4 Sep 2023");
    expect(fmt("2023-11-15", "2023-09-04")).toBe("15 Nov");
    expect(fmtDay("2023-09-04")).toBe("Mon 4 Sep 2023");
    expect(fmtLong("2023-01-02")).toBe("Monday 2 January 2023");
    expect(mondayOf("2023-09-10")).toBe("2023-09-04");
    expect(addDays("2023-12-30", 3)).toBe("2024-01-02");
    expect(pct(0.2621)).toBe("26%");
    expect(countWord(4)).toBe("Four");
  });
});

describe("learning from use", () => {
  it("offers a heading after three unmatched measures on it, unless declined or already in the profile", async () => {
    const { suggestion } = await import("../src/components/Learn");
    const o = (id: string, hs: string[], matched = false) => ({ id, product: `Steel ${id}`, hs, matched });
    const seen = [o("a", ["7317"]), o("b", ["7317", "7213"]), o("c", ["7317"]), o("d", ["8424"], true)];
    expect(suggestion(PROFILE, seen, [])).toEqual({ hs: "7317", label: "steel a", n: 3 });
    expect(suggestion(PROFILE, seen, ["7317"])).toBeNull();
    expect(suggestion({ ...PROFILE, products: [{ label: "nails", hs: ["7317"] }] }, seen, [])).toBeNull();
    expect(suggestion({ ...PROFILE, mute: ["a"] }, seen, [])).toBeNull();
  });
});

describe("From the news", () => {
  const story = {
    id: "s1", title: "US raises duties on Chinese steel pipes", source: "reuters.com", url: "https://example.com/s1",
    crawl_time: "2026-09-26T08:15:00", category: "policy", summary: "s", countries: ["CN", "US"], stage: "passed",
    chokepoint: null, relevance: "direct", urgency: "high", touches: "your steel pipes from China",
    why: "The US has raised duties on steel pipes from China, in force now.",
    match: { relevance: "direct", channel: "landed_cost", sign: "cost_up", goods: "hs4", reason: "US on steel pipes from CN",
      lane: { good: "steel pipes", use: "", origin: "CN", dest: "US", side: "buy" } },
    storyline: { id: "sl-1", reports: 2, first_seen: "2026-09-26", last_seen: "2026-09-26", sources: ["reuters.com", "bloomberg.com"],
      events: [{ event_id: "ev-1", stage: "passed", first_seen: "2026-09-26", reports: 2, title: "t" }],
      odds: { next: "in_force", stage: "passed", days: 7, p: 0.09, base: 0.026, ratio: 3.5, band: "much_more", band_day_ago: "usual",
        track: { n: 543, moved: 66 }, usual: { n: 8652, moved: 127 },
        factors: [{ factor: "date", multiple: 1.9, up: true }, { factor: "coverage", multiple: 1.6, up: true }, { factor: "age", multiple: 0.7, up: false }],
        facts: { reports: 2, sources: 2, last24h: 2, prev24h: 0, days_at_stage: 3.2, effective_date: "2026-10-01", claims_next: 0, claim: null } } },
    consider: ["Check who carries the duty: on FOB or EXW terms it is yours."],
    similar: [{ id: "s2", title: "t", source: "bloomberg.com", url: "u" }],
  };

  it("shows what the tuned model judged relevant, with why, and records a reaction", async () => {
    const calls = stubApi((_m, p) => (p === "/v2/brief" ? brief : p === "/v2/stories"
      ? { days: ["20260926"], stories: 900, checked: 24, method: "tuned", model: "m", failed: 0, items: [story] }
      : p === "/v2/stories/feedback" ? {} : undefined));
    renderAt("/?as_of=2023-09-04");
    expect(await screen.findByRole("heading", { name: "From the news, for you" })).toBeInTheDocument();
    expect(await screen.findByText(story.why)).toBeInTheDocument();
    expect(screen.getByText("Hits your trade")).toBeInTheDocument();
    expect(screen.getByText(/2 reports from 2 sources · passed/)).toBeInTheDocument();
    // how likely: a comparison, what that rating went on to do, and why with the facts; no bare percentage
    const odds = screen.getByRole("group", { name: "How likely the next step is" });
    expect(odds).toHaveTextContent("Much more likely than usual to go from adopted to in force within a week · yesterday: about as likely as usual");
    expect(odds).toHaveTextContent("Usually about 1 in 40 adopted measures move on within a week.");
    expect(odds).toHaveTextContent("Of 543 times we gave this rating to a storyline the model had not seen, it moved on 66 times (about 1 in 8, about 8× as often as usual).");
    expect(within(odds).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "↑Raises it: a date is given: 1 Oct 2026", "↑Raises it: 2 reports in the last 24 hours (0 the day before)",
      "↓Lowers it: at this stage for 3 days; the longer one sits, the less often it moves"]);
    expect(odds).not.toHaveTextContent("%");
    expect(screen.getByText("What a trader would look at")).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/v2/stories")?.body).toMatchObject({ text: PROFILE.raw_text, limit: 8 });
    await userEvent.click(screen.getByRole("button", { name: "Not relevant" }));
    expect(calls.find((c) => c.path === "/v2/stories/feedback")?.body).toMatchObject({ story_id: "s1", verdict: "not_relevant" });
    expect(screen.getByText(/We use this to get better/)).toBeInTheDocument();
  });

  it("says whether a storyline with no stages is being written about more than yesterday, and claims no likelihood", async () => {
    const strait = { ...story, id: "d1", category: "disruption", stage: "ongoing", chokepoint: "hormuz",
      storyline: { ...story.storyline, odds: null, activity: { last24h: 94, prev24h: 31 } } };
    stubApi((_m, p) => (p === "/v2/brief" ? brief : p === "/v2/stories"
      ? { days: ["20260926"], stories: 900, checked: 24, method: "tuned", model: "m", failed: 0, items: [strait] } : undefined));
    renderAt("/?as_of=2023-09-04");
    expect(await screen.findByText("Picking up")).toBeInTheDocument();
    expect(screen.getByText("94 reports in the last 24 hours, 31 the day before")).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "How likely the next step is" })).not.toBeInTheDocument();
  });

  it("leaves the brief alone when the news cannot load", async () => {
    stubApi((_m, p) => (p === "/v2/brief" ? brief : undefined));
    renderAt("/?as_of=2023-09-04");
    expect(await screen.findByRole("heading", { level: 1, name: "One change this week touches your orders." })).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("heading", { name: "From the news, for you" })).not.toBeInTheDocument());
  });
});
