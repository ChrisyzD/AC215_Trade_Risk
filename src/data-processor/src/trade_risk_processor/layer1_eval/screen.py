"""Jev-free label design for a new week (the test week, and any later one): no Jev answers are needed.

  coarse-hit   rows the current coarse rule keeps: a simple random sample of N_HIT, all labelled
  coarse-miss  rows it drops: a simple random sample of N_MISS, screened blind in batches of ~SCREEN_BATCH with one
               loose question, "could this be about trade: yes / no" (when in doubt, yes). Every yes is labelled, and a
               simple random sample of N_NO of the no's

Each step's inclusion probability is recorded: pi1 for phase 1 (N_HIT / coarse-hit articles, N_MISS / coarse-miss
articles) and pi2 for phase 2 (1 for coarse-hit and for screen yes, N_NO / screen no's). Weight = 1 / (pi1 x pi2). The
label sample keeps the tune weeks' columns, pi = pi1 and label_pi = pi2, so the evaluation treats both designs alike.
Label strata: coarse|all, dropped|screen-yes, dropped|screen-no (in the code and the files the regions keep their first
names, "coarse" and "dropped"). The mining weeks (config.MINE_WEEKS) sample MINE_N_MISS coarse-miss rows, label every
screen yes and none of the no's, and label MINE_N_HIT_LABEL of their coarse-hit rows. A week in
config.WEEK_SCREEN_ROUND screens only a random subset of its screen batches (subsample): the kept rows are a simple
random sample of the phase-1 sample, so of the region, and their pi1 is scaled by the share kept.

Before a new week relies on it, the screen is checked on the tune weeks' labels (check_sample, check_summary): every
relevant title plus a random sample of none titles, screened blind the same way.
"""

import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

from trade_risk_processor.jev_lab.cli import GOLD_DIR
from trade_risk_processor.layer1_eval import config, frame, label, metrics, rules

N_HIT, N_MISS, N_NO = 3000, 30000, 1000          # N_NO was 2,000 until 2026-10-29, lowered before the test week
MINE_N_MISS, MINE_N_NO = 60000, 0
MINE_N_HIT_LABEL = {"20261005": 1500, "20261012": 0}      # coarse-hit phase-1 rows labelled, per mining week
SCREEN_BATCH = 200
N_CHECK_NONE = 3000                            # screen check on the tune weeks: every relevant title + this many none
ANSWERS = ("yes", "no")

SCREEN_INSTRUCTIONS = """# Task

Screen each news headline in your input file with one loose question: could this story possibly be about trade, in
the sense of guideline.md? This is a first pass before a careful reading, so err on the side of yes.

- "yes": the guideline's trade_relevant could possibly be true for the story; or it is oil, fuel or gas price news; or
  it is a summit, state visit, leaders' call or investment announcement between countries; or you are not sure.
- "no": only when the headline is plainly about something else.

Judge every headline yourself, one at a time, from the headline text alone. Do not write or run code, and do not use
keyword lists or any other mechanical rule: read each headline and decide. Do not look anything up, and do not open any
file other than guideline.md, this file and your input file. Headlines in other languages count if you can read them;
answer yes for text you cannot read.

# Output

One JSON object per line, one line per input headline, in the input order, with exactly these keys:

{"id": "...", "maybe_trade": "yes"}

Write all lines to your output file with a single Write call.
"""


def sizes(week: str) -> tuple[int, int, int, int | None]:
    """(coarse-hit phase-1 sample, coarse-miss sample, screen no's labelled, coarse-hit phase-1 rows labelled; None =
    all of them) for a week. The mining weeks label a random subset of their 3,000 coarse-hit phase-1 rows (a simple
    random sample of a simple random sample, so still one of the region; none for 20261012) and none of the screen
    no's."""
    if week in config.MINE_WEEKS:
        return N_HIT, MINE_N_MISS, MINE_N_NO, MINE_N_HIT_LABEL[week]
    return N_HIT, N_MISS, N_NO, None


def phase1(f: pd.DataFrame, week: str, seed: int) -> tuple[pd.DataFrame, dict]:
    """f: frame with rules.COMPONENT_COLUMNS, indexed by row_id. Simple random samples of each coarse region."""
    hit = rules.coarse(f)
    rng = np.random.default_rng(seed)
    n_hit, n_miss, _, _ = sizes(week)
    parts, info = [], {"kind": "phase1", "week": week, "seed": seed, "N_frame": len(f)}
    for region, ids, n in (("coarse", hit.index[hit], n_hit), ("dropped", hit.index[~hit], n_miss)):
        k = min(n, len(ids))
        take = np.sort(rng.choice(ids.to_numpy(), size=k, replace=False))
        parts.append(pd.DataFrame({"week": week, "row_id": take, "region": region, "pi1": k / len(ids)}))
        info[region] = {"articles": len(ids), "sampled": k, "pi1": k / len(ids)}
    P = pd.concat(parts, ignore_index=True)
    return P, info | {"rows": len(P)}


def screen_batches(P1: pd.DataFrame, workdir: Path, seed: int) -> pd.DataFrame:
    """Blind screen batches of the coarse-miss rows in workdir (guideline.md, instructions.md, in/s<nnn>.json with
    random ids + titles only). Returns the private map: blind id -> week, row_id, batch."""
    return write_batches(P1.loc[P1["region"] == "dropped", ["week", "row_id"]], workdir, seed)


def write_batches(rows: pd.DataFrame, workdir: Path, seed: int, prefix: str = "s") -> pd.DataFrame:
    """Blind screen batches <prefix><nnn> of rows (week, row_id, any other columns), shuffled. Returns the private map:
    blind id, the rows' columns, batch."""
    rng = np.random.default_rng(seed)
    rows = rows.iloc[rng.permutation(len(rows))].reset_index(drop=True)
    rows["title"] = ""
    for w, g in rows.groupby("week"):
        rows.loc[g.index, "title"] = frame.load_rows(w, ["title"], g["row_id"])["title"].to_numpy()
    rows["blind_id"] = label._blind_ids(len(rows), rng)
    rows["batch"] = [f"{prefix}{i // SCREEN_BATCH + 1:03d}" for i in range(len(rows))]
    _batch_files(rows, workdir)
    return rows[["blind_id", *(c for c in rows.columns if c not in ("blind_id", "title", "batch")), "batch"]]


def write_batch_files(M: pd.DataFrame, workdir: Path) -> None:
    """The batch files of an existing screen map (blind_id, week, row_id, batch), e.g. a frozen one: titles from the
    frame, in the map's order."""
    rows = M.copy()
    rows["title"] = ""
    for w, g in rows.groupby("week"):
        rows.loc[g.index, "title"] = frame.load_rows(w, ["title"], g["row_id"])["title"].to_numpy()
    _batch_files(rows, workdir)


def _batch_files(rows: pd.DataFrame, workdir: Path) -> None:
    (workdir / "in").mkdir(parents=True, exist_ok=True)
    (workdir / "out").mkdir(exist_ok=True)
    shutil.copyfile(GOLD_DIR / "GUIDELINES_v2_scope.md", workdir / "guideline.md")
    (workdir / "instructions.md").write_text(SCREEN_INSTRUCTIONS)
    for b, g in rows.groupby("batch"):
        items = [{"id": r.blind_id, "headline": r.title} for r in g.itertuples()]
        (workdir / "in" / f"{b}.json").write_text(json.dumps({"headlines": items}, ensure_ascii=False, indent=1) + "\n")


def subsample(P1: pd.DataFrame, M: pd.DataFrame, n_batches: int, seed: int) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """A random n_batches of the screen map's batches, and the phase-1 sample cut to them. The map shuffled the
    coarse-miss rows before cutting batches, so any set of batches is a simple random sample of them; the kept rows'
    pi1 is multiplied by the share kept. Coarse-hit rows are unchanged."""
    batches = np.sort(M["batch"].unique())
    keep = np.sort(np.random.default_rng(seed).choice(batches, size=min(n_batches, len(batches)), replace=False))
    M2 = M[M["batch"].isin(keep)].reset_index(drop=True)
    drop = P1["region"] == "dropped"
    share = len(M2) / int(drop.sum())
    P2 = pd.concat([P1[~drop], P1[drop & P1["row_id"].isin(M2["row_id"])].assign(pi1=lambda d: d["pi1"] * share)],
                   ignore_index=True)
    info = {"batches": len(keep), "of_batches": len(batches), "rows": len(M2), "of_rows": int(drop.sum()),
            "share": share, "seed": seed, "kept": keep.tolist()}
    return P2, M2, info


def check_screen(path: Path, ids: list[str]) -> tuple[list[dict], list[str]]:
    """Parse one screen output file; returns its records and every problem found."""
    if not path.exists():
        return [], ["missing output file"]
    recs, problems = [], []
    for n, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            problems.append(f"line {n}: not JSON")
            continue
        if set(r) != {"id", "maybe_trade"} or r["maybe_trade"] not in ANSWERS:
            problems.append(f"line {n}: {r}")
            continue
        recs.append(r)
    got = [r["id"] for r in recs]
    if sorted(got) != sorted(ids):
        problems.append(f"ids differ: {len(set(ids) - set(got))} missing, {len(set(got) - set(ids))} unexpected, "
                        f"{len(got) - len(set(got))} duplicated")
    return recs, problems


def screen_table(M: pd.DataFrame, recs: dict, models: dict, effort: str | None = None) -> pd.DataFrame:
    """One row per screened title: its answer, batch, screening model and (when recorded) reasoning effort."""
    Sc = M.assign(screen=[recs[b]["maybe_trade"] for b in M["blind_id"]],
                  screen_model=M["batch"].map(models))[["week", "row_id", "screen", "batch", "screen_model", "blind_id"]]
    return Sc if effort is None else Sc.assign(screen_effort=effort)


def phase2(P1: pd.DataFrame, Sc: pd.DataFrame, seed: int) -> tuple[pd.DataFrame, dict]:
    """The label sample: every screen yes, a sample of the screen no's, and every coarse-hit phase-1 row or a sample of
    them (sizes()). A stratum sampled to 0 rows is recorded but has no labels."""
    P = P1.merge(Sc[["week", "row_id", "screen"]], on=["week", "row_id"], how="left", validate="1:1")
    if P.loc[P["region"] == "dropped", "screen"].isna().any():
        raise SystemExit("some coarse-miss phase-1 rows have no screen answer")
    P["bin"] = np.where(P["region"] == "coarse", "all", "screen-" + P["screen"].fillna(""))
    rng = np.random.default_rng(seed)
    parts, strata = [], {}
    for (w, region, b), g in P.groupby(["week", "region", "bin"], sort=True):
        cap = {"screen-no": sizes(w)[2], "all": sizes(w)[3]}.get(b)
        n = len(g) if cap is None else min(cap, len(g))
        strata[f"{w}|{region}|{b}"] = {"phase1_rows": len(g), "sampled": n, "pi1": float(g["pi1"].iloc[0])}
        if n == 0:
            continue
        s = g.iloc[np.sort(rng.choice(len(g), size=n, replace=False))].copy()
        s["label_pi"], s["n_h"], s["design_rows_h"] = n / len(g), n, len(g)
        parts.append(s)
    S = pd.concat(parts, ignore_index=True).rename(columns={"pi1": "pi"})
    S["lstratum"] = S["region"] + "|" + S["bin"]
    S["final_weight"] = 1.0 / (S["pi"] * S["label_pi"])
    S["score"], S["pilot"] = np.nan, False
    S = S.iloc[rng.permutation(len(S))].reset_index(drop=True)
    S["label_id"] = [f"T{i:05d}" for i in range(1, len(S) + 1)]
    weeks = sorted(S["week"].unique())
    return S[label.COLS], {"kind": "label_sample", "design": "jev-free", "week": weeks[0] if len(weeks) == 1 else weeks,
                           "rows": len(S), "seed": seed, "strata": strata}


def design_rows(P1: pd.DataFrame, Sc: pd.DataFrame) -> pd.DataFrame:
    """Phase-1 rows in the shape of a tune week's design: stratum, pi, weight, label stratum (lstratum)."""
    D = P1.merge(Sc[["week", "row_id", "screen"]], on=["week", "row_id"], how="left", validate="1:1")
    D["lstratum"] = np.where(D["region"] == "coarse", "coarse|all", "dropped|screen-" + D["screen"].fillna(""))
    return D.rename(columns={"region": "stratum", "pi1": "pi"}).assign(weight=lambda d: 1.0 / d["pi"], score=np.nan)


def check_sample(T: pd.DataFrame, seed: int) -> pd.DataFrame:
    """Tune-week titles to test the screen on, before any new week uses it: every title labelled relevant and a simple
    random sample of N_CHECK_NONE of those labelled none. check_pi: the chance a title with its label was taken."""
    rng = np.random.default_rng(seed)
    rel, none = T[T["llm_label"] == "relevant"], T[T["llm_label"] == "none"]
    n = min(N_CHECK_NONE, len(none))
    take = none.iloc[np.sort(rng.choice(len(none), size=n, replace=False))]
    C = pd.concat([rel.assign(check_pi=1.0), take.assign(check_pi=n / len(none))], ignore_index=True)
    return C[["week", "row_id", "check_pi"]]


def check_summary(Sc: pd.DataFrame, T: pd.DataFrame) -> dict:
    """Sc: the checked titles with their answers (week, row_id, check_pi, screen); T: the tune weeks' labels.

    Share screened yes among the relevant titles (by region), the none titles and all checked titles, and the yes rate
    to expect on a week's coarse-miss sample: weighted to the coarse-miss articles (final_weight / check_pi). Titles
    labelled borderline were not checked, so that rate is a range, from all of them no to all of them yes.
    """
    X = Sc.merge(T[["week", "row_id", "region", "lstratum", "llm_label", "final_weight"]], on=["week", "row_id"],
                 how="left", validate="1:1")
    X["yes"] = X["screen"] == "yes"

    def share(g: pd.DataFrame) -> dict:
        k, n = int(g["yes"].sum()), len(g)
        return {"yes": k, "n": n, "rate": k / n if n else None, "ci95": list(metrics.cp_interval(k, n))}

    rel = X[X["llm_label"] == "relevant"]
    miss = X[X["region"] == "dropped"]
    w = miss["final_weight"] / miss["check_pi"]
    Td = T[T["region"] == "dropped"]
    n_miss, border = Td["final_weight"].sum(), Td.loc[Td["llm_label"] == "borderline", "final_weight"].sum()
    lo = float((w * miss["yes"]).sum() / n_miss)
    rm = miss[miss["llm_label"] == "relevant"]
    return {
        "relevant": share(rel) | {"by_region": {r: share(g) for r, g in rel.groupby("region")},
                                  "coarse_miss_weighted_rate": float((rm["final_weight"] * rm["yes"]).sum()
                                                                     / rm["final_weight"].sum())},
        "none": share(X[X["llm_label"] == "none"]),
        "all_checked": share(X),
        "by_stratum": {s: {lab: share(h) for lab, h in g.groupby("llm_label")} for s, g in X.groupby("lstratum")},
        "coarse_miss_yes_rate": {"if_borderline_no": lo, "if_borderline_yes": lo + float(border / n_miss),
                                 "borderline_share": float(border / n_miss), "articles": float(n_miss)},
        "expected_yes_in_sample": [round(N_MISS * lo), round(N_MISS * (lo + float(border / n_miss)))],
    }
