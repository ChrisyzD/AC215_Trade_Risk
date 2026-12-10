import { describe, expect, it } from "vitest";

import { chance, datesText, dueText, firstRated, nextWord, passedText, q2Text, rated, readCount } from "../src/components/record";
import type { ForecastQuestion, ModelRead } from "../src/types";
import user0927 from "./fixtures/official-user-2026-09-27.json";
import user1201 from "./fixtures/official-user-2026-12-01.json";

/** The words the page uses for a measure wherever it shows one (src/components/record.tsx), on rows the API sent. */

const [coal, vietnam, choline] = user0927.in_process.items;
const [fence] = user1201.in_process.items;
const qs = (m: { questions: unknown[] }) => m.questions as ForecastQuestion[];

describe("a measure's dates in words", () => {
  it("says a due determination is awaited, never passed, and a date that went by has had no document since", () => {
    expect(dueText(fence)).toBe("30 Nov 2026, USITC determination due: no notice printed yet");
    expect(dueText(fence, true)).toBe("30 Nov 2026, USITC determination due: no notice printed yet (it may still be printed until 9 Dec 2026)");
    expect(passedText(coal)).toBe("21 Jul 2026, comments closed: no document since");
    expect(dueText(coal)).toBeNull();
    expect(passedText(fence)).toBeNull();
  });

  it("lists the next date, the awaited notice and the passed date, in that order, as the measure has them", () => {
    expect(datesText(fence)).toEqual([
      "next official date: 7 Jan 2027, Commerce's preliminary determination due",
      "notice awaited: 30 Nov 2026, USITC determination due: no notice printed yet",
    ]);
    expect(datesText(coal)).toEqual(["date passed: 21 Jul 2026, comments closed: no document since"]);
  });

  it("names the next date in the record's words, ours where they must be short, and a rule's start as a rule's", () => {
    expect(nextWord(fence)).toBe("Commerce's preliminary determination due");
    expect(nextWord(fence, false, true)).toBe("preliminary determination due");
    expect(nextWord({ next_date_kind: "scheduled_effective", next_date_label: null }, true)).toBe("rule starts");
    expect(nextWord({ next_date_kind: "scheduled_effective", next_date_label: null })).toBe("duties start");
  });
});

describe("Q2 in words", () => {
  it("gives a rate with its word, and the sentence about past measures at the step", () => {
    const [w8] = qs(coal);
    expect(rated(w8)).toBe(true);
    expect(q2Text(w8)).toBe("In force by 22 Nov 2026: very unlikely, 6%. Section 232 measure proposed, no start set: 13 measures have stood "
      + "at this step since 2025; in 33 of their 559 weeks there, the measure was in force within 8 weeks.");
  });

  it("gives no rate and no counts where too few measures stood at the step, though the API still sends them", () => {
    const [w8] = qs(vietnam);
    expect([w8.p, w8.enough, w8.k, w8.n]).toEqual([null, false, expect.any(Number), expect.any(Number)]);
    expect(rated(w8)).toBe(false);
    const text = q2Text(w8);
    expect(text).toBe("In force by 22 Nov 2026. Section 301 measure proposed, no start set: 9 measures have stood at this step since "
      + "2025: too few to give a rate (at least 10 are needed).");
    expect(text).not.toContain(`${w8.k} of ${w8.n}`);
    expect(firstRated(qs(vietnam))).toBeNull();
    expect(firstRated(qs(choline))?.window_days).toBe(56);
  });

  it("writes a percentage whole, never 0 or 100", () => {
    expect([chance(0.004), chance(0.059), chance(0.5), chance(0.995)]).toEqual(["under 1%", "6%", "50%", "over 99%"]);
  });
});

describe("what a model read, counted", () => {
  it("counts the values a measure's own view lists, by field", () => {
    expect(readCount(fence.read as ModelRead)).toBe("2 dates");
    expect(readCount(user0927.in_force.items[0].read as ModelRead)).toBe("6 rates, 8 dates");
    expect(readCount(null)).toBe("");
  });
});
