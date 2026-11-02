"""Score layer-1 methods on frozen weeks: exact pass counts, weighted recall against a reference, and the selection
rules of experiments/layer1/README.md (Evaluation rules).

References, by name (label references need frozen relevance labels for the weeks scored):
  MAIN    relevant, English titles: absolute recall, the main metric and the one the selection rules use; with a
          conservative Clopper-Pearson bound per week
  NON_EN  the same, non-English titles: reported separately, no target
  WIDE    relevant or borderline & Jev >= 0.55, English titles: secondary, reported only
  JEV55   relevant & Jev >= 0.55, English titles: the earlier main metric, appendix
  jev>=t  Jev positives on the design rows: the earlier reference, appendix of the baseline report
WIDE, JEV55 and jev>=t need Jev answers, so they exist only for weeks with a Jev design (the tune weeks); a week with
the Jev-free design (screen.py: the test week and later ones) has MAIN and NON_EN.

The two regions of a design are called coarse-hit and coarse-miss in reports; in the frozen files and the code they
keep their first names, "coarse" and "dropped".
"""

import time
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from trade_risk_processor.jev_lab import evaluate as lab_eval
from trade_risk_processor.layer1_eval import config, frame, gold, label, manifest, methods, metrics, screen

MAIN = "relevant (English)"
NON_EN = "relevant (non-English)"
WIDE = "relevant+borderline & jev>=0.55 (English)"
JEV55 = "relevant & jev>=0.55 (English)"
LABEL_REFS = (MAIN, NON_EN, WIDE, JEV55)
TAGS = ["p_none", "trade_effect", "tag_category", "tag_sector"]
JEV_KEEP = 0.55                 # the frozen layer-2 threshold
RECALL_MIN = 0.94               # selection condition 1, per tune week (0.97 until 2026-10-28; README, Selection)
RUNTIME_MAX_S = 600             # method constraint: a whole week in at most 10 minutes
FRAME_INFO = ["title", "SourceCommonName", "DocumentIdentifier", "english"]


def jev_ref(t: float) -> str:
    return f"jev>={t}"


def location_codes(v2locations) -> list[tuple[str, str, str]]:
    """GKG V2Locations -> (country code, country name as written, location type) per location."""
    if not isinstance(v2locations, str):
        return []
    out = []
    for loc in v2locations.split(";"):
        p = loc.split("#")
        if len(p) > 2 and p[2]:
            out.append((p[2], p[1].split(", ")[-1], p[0]))
    return out


def load_week(week: str) -> pd.DataFrame:
    """Design rows of one week with their label stratum: the Jev design with its answers (tune weeks), or the phase-1
    sample of the Jev-free design."""
    if config.screen_design(week):
        p1, sc = config.screen_file(week, "phase1.parquet"), config.screen_file(week, "screen.parquet")
        for p in (config.frame_path(week), p1, sc):
            manifest.require(p)
        return screen.design_rows(pd.read_parquet(p1), pd.read_parquet(sc))
    for p in (config.frame_path(week), config.design_path(week), config.scores_path(week)):
        manifest.require(p)
    D = pd.read_parquet(config.design_path(week)).merge(pd.read_parquet(config.scores_path(week)), on="row_id",
                                                         how="left", validate="1:1")
    if D["score"].isna().any():
        raise SystemExit(f"{int(D['score'].isna().sum())} design rows of {week} have no Jev score")
    return D.assign(week=week, lstratum=D["stratum"] + "|" + label.bin_of(D["score"]))


def labels_file(week: str) -> Path:
    return config.label_file(week, "labels.parquet") if config.screen_design(week) else config.labels_path()


def load_labels(weeks) -> pd.DataFrame | None:
    parts = []
    for p in dict.fromkeys(labels_file(w) for w in weeks):
        if not p.exists():
            return None
        manifest.require(p)
        parts.append(pd.read_parquet(p))
    return pd.concat(parts, ignore_index=True)


def reselect(sel: dict) -> dict:
    """Condition 1 and eligibility of a selection block against the current RECALL_MIN. A stored result keeps its
    recall; when the threshold moves (0.97 -> 0.94 on 2026-10-28) the leaderboard re-checks every result with this."""
    if not sel.get("keep_rule"):
        return sel
    weeks = {w: v | {"ok": bool(v["recall"] >= RECALL_MIN)} for w, v in sel["weeks"].items()}
    c1 = all(v["ok"] for v in weeks.values()) and any(v["ok"] and not v["in_sample"] for v in weeks.values())
    return sel | {"weeks": weeks, "condition_1": c1, "recall_min": RECALL_MIN,
                  "eligible": bool(sel["runtime_ok"] and c1 and sel["condition_2"])}


class Evaluator:
    """Frozen design, Jev scores (where the design has them) and relevance labels for some weeks, with bootstrap
    replicates per reference."""

    def __init__(self, weeks, t_refs=(config.T_REF, config.T_REF_ALSO), n_boot: int = metrics.B,
                 require_labels: bool = True):
        self.weeks = list(weeks)
        self.jev = not any(config.screen_design(w) for w in self.weeks)
        self.D = pd.concat([load_week(w) for w in self.weeks], ignore_index=True)
        self.N = {w: pq.read_metadata(config.frame_path(w)).num_rows for w in self.weeks}
        self.D["english"] = self._column(self.D, "english").astype(bool)
        self.refs: dict[str, metrics.Positives] = {}
        self.L = None
        self.runtime: dict[str, dict] = {}
        self._coarse = None
        labels = load_labels(self.weeks)
        if labels is not None and set(self.weeks) <= set(labels["week"]):
            if labels["llm_label"].isna().any():
                raise SystemExit(f"{int(labels['llm_label'].isna().sum())} sampled titles have no label")
            tags = self.D.reindex(columns=["week", "row_id", *TAGS, "english"])
            L = labels[labels["week"].isin(self.weeks)].merge(tags, on=["week", "row_id"], how="left", validate="1:1")
            self.L = L.rename(columns={"lstratum": "stratum", "final_weight": "weight"}).reset_index(drop=True)
            lab, hi, en = self.L["llm_label"], self.L["score"] >= JEV_KEEP, self.L["english"].astype(bool)
            refs = {MAIN: (lab == "relevant") & en, NON_EN: (lab == "relevant") & ~en}
            if self.jev:
                refs |= {WIDE: (lab != "none") & hi & en, JEV55: (lab == "relevant") & hi & en}
            for name, pos in refs.items():
                self.refs[name] = metrics.Positives(self.L, pos, n_boot, seed=config.SEED)
        elif require_labels:
            raise SystemExit(f"no frozen relevance labels for {', '.join(self.weeks)}; label them first (label-sample, "
                             "label-batches, label-ingest; --week W for a Jev-free week)")
        for t in t_refs if self.jev else ():
            self.refs[jev_ref(t)] = metrics.Positives(self.D, self.D["score"] >= t, n_boot, seed=config.SEED)
        self.gold = {w: gold.load_gold(w) for w in self.weeks if w in config.TUNE_WEEKS}

    def _column(self, rows: pd.DataFrame, col: str) -> np.ndarray:
        out = np.empty(len(rows), dtype=object)
        for w in self.weeks:
            m = (rows["week"] == w).to_numpy()
            out[m] = frame.load(w, [col])[col].reindex(rows.loc[m, "row_id"]).to_numpy()
        return out

    def run(self, mod) -> dict:
        """The method's output on each week's whole frame, as a Series on row_id; layer1 time goes to runtime."""
        outs, secs = {}, {}
        for w in self.weeks:
            f = frame.load(w, mod.COLUMNS)
            t0 = time.monotonic()
            out = pd.Series(mod.layer1(f))
            secs[w] = round(time.monotonic() - t0, 1)
            if len(out) != len(f) or not out.index.equals(f.index):
                raise SystemExit(f"{mod.NAME}.layer1 must return one value per frame row, on the frame's index")
            outs[w] = out
        self.runtime[mod.NAME] = secs
        return outs

    @staticmethod
    def is_score(outs: dict) -> bool:
        return not all(pd.api.types.is_bool_dtype(o) for o in outs.values())

    @staticmethod
    def keep(mod, outs: dict) -> dict | None:
        """Boolean keep decision per week: the method's own output, or score >= mod.THRESHOLD; None if neither."""
        if not Evaluator.is_score(outs):
            return {w: o.astype(bool) for w, o in outs.items()}
        if getattr(mod, "THRESHOLD", None) is None:
            return None
        return {w: o.fillna(-np.inf) >= mod.THRESHOLD for w, o in outs.items()}

    def coarse(self) -> dict:
        """The current layer 1, the baseline every method is compared with."""
        if self._coarse is None:
            self._coarse = self.keep(methods.load("coarse"), self.run(methods.load("coarse")))
        return self._coarse

    def _on(self, rows: pd.DataFrame, outs: dict) -> np.ndarray:
        """Method output for rows with week and row_id."""
        v = np.empty(len(rows), dtype=float if self.is_score(outs) else bool)
        for w in self.weeks:
            m = (rows["week"] == w).to_numpy()
            v[m] = outs[w].reindex(rows.loc[m, "row_id"]).to_numpy()
        return v

    def curve(self, outs: dict, ref: str) -> dict:
        """Score methods: pass count against recall over every threshold, and the pass at recall 0.99 / 0.995."""
        pos = self.refs[ref]
        s_pos = self._on(pos.P, outs)
        frames = [np.sort(np.nan_to_num(o.to_numpy(float), nan=-np.inf)) for o in outs.values()]
        res = {"curve": metrics.curve(s_pos, pos.w, frames), "at_recall": {}}
        for target in metrics.TARGETS:
            t = metrics.threshold_for(s_pos, pos.w, target)
            n = metrics.pass_count(frames, t)
            res["at_recall"][str(target)] = {"threshold": t, "pass": n, "pass_share": n / sum(self.N.values()),
                                             "pass_ci95": metrics.ci(pos.boot_pass_at(s_pos, frames, target))}
        return res

    def score(self, kept: dict, ref: str) -> tuple[dict, pd.DataFrame]:
        """Metrics for one boolean keep decision against one reference, and the missed positives."""
        pos = self.refs[ref]
        P = pos.P
        k = self._on(P, kept)
        res = {"reference": ref, "positives_weighted": round(pos.total(), 1), "positives_sample": len(P),
               "pass": {w: int(kept[w].sum()) for w in self.weeks},
               "pass_share": {w: round(float(kept[w].mean()), 4) for w in self.weeks},
               "recall": pos.recall(k), "recall_ci95": metrics.ci(pos.boot_recall(k)), "by_week": {}}
        for w in self.weeks:
            mw = (P["week"] == w).to_numpy()
            res["by_week"][w] = {"recall": pos.recall(k, mw), "recall_ci95": metrics.ci(pos.boot_recall(k, mw)),
                                 "positives_weighted": round(pos.total(mw), 1),
                                 "positives_sample": int(mw.sum()),
                                 "missed_weighted": round(float(pos.w[mw & ~k].sum()), 1)}
        if ref == MAIN:
            res.update(self._strata_cp(kept, pos))
        elif ref not in LABEL_REFS:
            res.update(self._dropped_zero_bound(kept, pos, k))
            res["gold"] = self.gold_recall(kept)
        return res, P[~k]

    def selection(self, mod, kept: dict | None) -> dict:
        """The selection checklist: runtime, condition 1 per tune week (in- or out-of-sample), condition 2."""
        derived = set(getattr(mod, "DERIVED_FROM", ()))
        secs = self.runtime.get(mod.NAME, {})
        out = {"derived_from": sorted(derived), "runtime_s": secs,
               "runtime_ok": bool(secs) and max(secs.values()) <= RUNTIME_MAX_S}
        if kept is None:
            return out | {"keep_rule": False, "eligible": False,
                          "why_not": "a score method needs THRESHOLD to be selectable"}
        r, _ = self.score(kept, MAIN)
        weeks = {w: {"recall": r["by_week"][w]["recall"], "recall_cp_lower": r["recall_cp_lower_by_week"].get(w),
                     "in_sample": w in derived} for w in self.weeks}
        cmp = self.compare(self.coarse(), kept, MAIN)
        total = sum(self.N.values())
        return reselect(out | {"keep_rule": True, "weeks": weeks,
                               "out_of_sample_weeks": [w for w, v in weeks.items() if not v["in_sample"]],
                               "diff_vs_coarse": cmp["recall_diff"], "diff_vs_coarse_ci95": cmp["recall_diff_ci95"],
                               "condition_2": bool(cmp["recall_diff_ci95"][0] >= 0),
                               "pass_share_all_weeks": sum(int(kept[w].sum()) for w in self.weeks) / total})

    def kept_after_jev(self, kept: dict) -> dict | None:
        """Articles per week the method passes that Jev then keeps (score >= 0.55): exact for coarse-hit rows,
        estimated with the design weights for the sampled rest. None for weeks without Jev answers."""
        if not self.jev:
            return None
        D = self.D[self.D["score"] >= JEV_KEEP]
        k = self._on(D, kept)
        out = {}
        for w in self.weeks:
            m = (D["week"] == w).to_numpy()
            exact = m & (D["stratum"] == "coarse").to_numpy()
            out[w] = {"kept": round(float(D["weight"].to_numpy()[m & k].sum())),
                      "exact_part": int((exact & k).sum()),
                      "estimated_part": round(float(D["weight"].to_numpy()[m & ~exact & k].sum()))}
        return out

    def diagnostics(self, kept: dict) -> tuple[dict, pd.DataFrame]:
        """Relevant or borderline articles at any Jev score (any language) the method drops, split by label, category,
        borderline type, Jev sector, language and countries mentioned; weighted shares of the dropped total. Weeks
        without Jev answers have no sector."""
        L = self.L
        cand = L[L["llm_label"] != "none"]
        T = cand[~self._on(cand, kept)].reset_index(drop=True)
        if T.empty:
            return {"dropped_weighted": 0.0, "dropped_sample": 0, "by": {}}, T
        locs = self._locations()
        name = self._country_names()
        T["countries"] = [sorted({name[c] for c, _, _ in locs.get((w, r), [])})
                          for w, r in zip(T["week"], T["row_id"])]
        T["llm_borderline_type"] = T["llm_borderline_type"].where(T["llm_label"] == "borderline", "n/a (relevant)")
        tot = float(T["weight"].sum())
        by = {}
        for col in ("llm_label", "llm_category", "llm_borderline_type", "tag_sector", "english"):
            if T[col].isna().all():
                continue
            g = T.groupby(col, dropna=False)["weight"].agg(["sum", "size"]).sort_values("sum", ascending=False)
            by[col] = [{"value": str(v), "weighted": round(float(r["sum"]), 1), "share": float(r["sum"]) / tot,
                        "sampled": int(r["size"])} for v, r in g.iterrows()]
        X = T[["weight", "countries"]].explode("countries").fillna({"countries": "(none named)"})
        g = X.groupby("countries")["weight"].agg(["sum", "size"]).sort_values("sum", ascending=False)
        by["countries"] = [{"value": v, "weighted": round(float(r["sum"]), 1), "share": float(r["sum"]) / tot,
                            "sampled": int(r["size"])} for v, r in g.iterrows()]
        return {"dropped_weighted": round(tot, 1), "dropped_sample": len(T), "by": by}, T

    def _locations(self) -> dict:
        """(week, row_id) -> location codes, for every labelled row (loaded once)."""
        if not hasattr(self, "_locs"):
            self._locs = {}
            for w, g in self.L.groupby("week"):
                f = frame.load_rows(w, ["V2Locations"], g["row_id"])
                self._locs.update({(w, r): location_codes(v) for r, v in f["V2Locations"].items()})
        return self._locs

    def _country_names(self) -> dict:
        """Country code -> one name, so 'Chinese' and 'China' (both CH) count as one country. City and province
        locations end in the official country name ('Riyadh, Ar Riyad, Saudi Arabia'), so their most common name wins;
        then the most common country-level name; then any."""
        geo, level, any_ = Counter(), Counter(), Counter()
        for locs in self._locations().values():
            for code, nm, typ in locs:
                any_[(code, nm)] += 1
                (level if typ == "1" else geo)[(code, nm)] += 1
        best = {}
        for (code, nm), _ in geo.most_common() + level.most_common() + any_.most_common():
            best.setdefault(code, nm)
        return best

    def _strata_cp(self, kept: dict, pos: metrics.Positives) -> dict:
        """MAIN: per label stratum, Clopper-Pearson intervals for its relevant articles and for those the method drops,
        among English rows.

        The relevant rate of stratum h is CP(k, n) over its n sampled English rows. For the dropped ones the base is
        the rows the method rejects: of the r sampled English rows it rejects in h, k are relevant, so the dropped
        relevant articles are CP(k, r) x the English articles it rejects in h, which the design gives (every design
        row carries the method's output). A stratum the method keeps whole drops nothing; one where it rejects rows
        but no sampled row is rejected is bounded by everything it rejects there. The conservative lower bound puts
        every stratum at its 97.5% upper limit at once, per week and over all weeks; where no relevant article was
        dropped the limit reflects sample size alone."""
        L, rows = self.L, []
        kl, en = self._on(L, kept), L["english"].to_numpy(bool)
        for (w, s), g in L.groupby(["week", "stratum"], sort=True):
            idx = g.index.to_numpy()[en[g.index.to_numpy()]]
            if not len(idx):
                continue
            pg, kg, wt = pos.mask[idx], kl[idx], L["weight"].to_numpy()[idx]
            miss, r = int((pg & ~kg).sum()), int((~kg).sum())
            Dh = self.D[(self.D["week"] == w) & (self.D["lstratum"] == s) & self.D["english"]]
            W_rej = float(Dh["weight"].to_numpy()[~self._on(Dh, kept)].sum())
            lo, hi = metrics.cp_interval(miss, r) if r else ((0.0, 0.0) if W_rej == 0 else (0.0, 1.0))
            articles = float(wt.sum())
            rate = metrics.cp_interval(int(pg.sum()), len(idx))
            rows.append({"week": w, "stratum": s, "n": len(idx), "articles": round(articles), "positives": int(pg.sum()),
                         "relevant_rate_cp95": list(rate), "relevant_articles": round(float(wt[pg].sum()), 1),
                         "relevant_articles_cp95": [round(articles * rate[0], 1), round(articles * rate[1], 1)],
                         "sample_rejected": r, "articles_rejected": round(W_rej), "missed": miss,
                         "missed_articles": round(float(wt[pg & ~kg].sum()), 1),
                         "missed_articles_cp95": [round(W_rej * lo, 1), round(W_rej * hi, 1)],
                         "kept_articles": float(wt[pg & kg].sum())})

        def bound(rs):
            kw = sum(x["kept_articles"] for x in rs)
            return kw / (kw + sum(x["missed_articles_cp95"][1] for x in rs)) if kw else 0.0

        return {"strata": rows, "recall_cp_lower": bound(rows),
                "recall_cp_lower_by_week": {w: bound([x for x in rows if x["week"] == w]) for w in self.weeks}}

    def _dropped_zero_bound(self, kept: dict, pos: metrics.Positives, k: np.ndarray) -> dict:
        """Jev references: when no sampled dropped-stratum positive is missed, a one-sided Clopper-Pearson bound."""
        P, out, bound_ok = pos.P, {}, True
        for w in self.weeks:
            mw = (P["week"] == w).to_numpy()
            Dd = self.D[(self.D["week"] == w) & (self.D["stratum"] == "dropped")]
            miss_drop = int((mw & (P["stratum"] == "dropped").to_numpy() & ~k).sum())
            miss_coarse = float(pos.w[mw & (P["stratum"] == "coarse").to_numpy() & ~k].sum())
            if miss_drop:
                bound_ok = False
                continue
            coarse_ids = self.D.loc[(self.D["week"] == w) & (self.D["stratum"] == "coarse"), "row_id"]
            n_rej = int((~self._on(Dd, kept)).sum())
            N_rej = int((~kept[w]).sum() - (~kept[w].reindex(coarse_ids)).sum())
            ub = metrics.cp_upper_zero(n_rej) * N_rej
            kw = float(pos.w[mw & k].sum())
            out[w] = {"sample_rejected": n_rej, "frame_rejected": N_rej, "missed_upper95": round(ub, 1),
                      "missed_coarse_stratum": miss_coarse,
                      "recall_lower95": kw / (kw + miss_coarse + ub) if kw else 0.0}
        res = {"dropped_zero_bound": out}
        if bound_ok:
            kw = float(pos.w[k].sum())
            den = kw + sum(b["missed_coarse_stratum"] + b["missed_upper95"] for b in out.values())
            res["recall_lower95_all_weeks"] = kw / den if den else 0.0
        return res

    def gold_recall(self, kept: dict) -> dict:
        """Auxiliary: recall against ALL gold-relevant articles of the AI-labelled gold weeks, gold weights."""
        out = {}
        for w, G in self.gold.items():
            d = G[G["row_id"].notna()].reset_index(drop=True)
            k = pd.Series(kept[w].reindex(d["row_id"].astype(int)).to_numpy(), index=d.index)
            lo, hi = lab_eval.bootstrap_recall(d, k)
            out[w] = {"recall_weighted": round(lab_eval.recall(d, k), 3), "recall_weighted_ci95": [lo, hi],
                      "recall_unweighted": round(lab_eval.recall(d, k, False), 3),
                      "missed_relevant_sample": int((d["rel"] & ~k).sum()), "relevant_sample": int(d["rel"].sum()),
                      "unmapped_gold_rows": int(G["row_id"].isna().sum())}
        return out

    def compare(self, a: dict, b: dict, ref: str) -> dict:
        """B minus A on the same bootstrap replicates (boolean keep decisions)."""
        pos = self.refs[ref]
        ka, kb = self._on(pos.P, a), self._on(pos.P, b)
        diff = pos.boot_recall(kb) - pos.boot_recall(ka)
        return {"reference": ref, "recall_a": pos.recall(ka), "recall_b": pos.recall(kb),
                "recall_diff": pos.recall(kb) - pos.recall(ka), "recall_diff_ci95": metrics.ci(diff),
                "pass_a": {w: int(a[w].sum()) for w in self.weeks}, "pass_b": {w: int(b[w].sum()) for w in self.weeks},
                "pass_diff": {w: int(b[w].sum() - a[w].sum()) for w in self.weeks}}

    def missed_table(self, missed: pd.DataFrame) -> pd.DataFrame:
        """Missed rows with frame fields and, where the article is in a gold week, its gold category."""
        parts = []
        for w in self.weeks:
            m = missed[missed["week"] == w]
            if m.empty:
                continue
            f = frame.load_rows(w, FRAME_INFO, m["row_id"]).drop(columns="english", errors="ignore")
            t = m.reset_index(drop=True).join(f.reset_index(drop=True))
            if w in self.gold:
                G = self.gold[w].dropna(subset=["row_id"]).astype({"row_id": int}).set_index("row_id")
                t["gold_category"] = t["row_id"].map(G["category"])
            parts.append(t)
        if not parts:
            return pd.DataFrame()
        T = pd.concat(parts, ignore_index=True)
        keep = ["week", "stratum", "weight", "row_id", "label_id", "llm_label", "llm_category", "llm_borderline_type",
                "llm_confidence", "llm_note", "score", "p_none", "trade_effect", "tag_category", "tag_sector", "english",
                "countries", *[c for c in FRAME_INFO if c != "english"], "gold_category"]
        return T[[c for c in keep if c in T]]
