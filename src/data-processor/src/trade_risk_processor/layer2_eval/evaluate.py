"""Score a question set on layer 1's pass set: recall against the relevant articles layer 1 passes (English titles,
overall and per category), retention of the pass set, borderline kept, end-to-end recall, cost; all as functions of
the threshold, with paired bootstrap intervals (experiments/layer2/README.md, Metrics).

No threshold is chosen here. Results are curves, the retention at recall targets, the recall at retention budgets,
and paired differences.
"""

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from trade_risk_processor.jev_lab import questions
from trade_risk_processor.jev_lab.cli import COST_PER_TOKEN
from trade_risk_processor.layer1_eval import manifest
from trade_risk_processor.layer2_eval import config, data, jev, metrics

CATEGORIES = ("policy", "disruption")
LABELS = (("relevant", "rel"), ("borderline", "bord"), ("none", "none"))   # label -> mask, for the kept composition


@dataclass
class SetScores:
    """One question set's scores on the evaluator's rows."""
    name: str
    fingerprint: str
    score_source: str
    s_lab: np.ndarray                     # aligned to Evaluator.P.P; NaN where the row was not scored
    ret: dict = field(default_factory=dict)     # week -> (scope, scores aligned to the week's Retention rows)
    tokens: list = field(default_factory=list)  # per scored article, where recorded
    nan_scores: int = 0
    tags: pd.DataFrame | None = None      # tag_* columns aligned to Evaluator.P.P (labelled rows only)


class Evaluator:
    """Labels and retention samples of some weeks, with one set of bootstrap draws shared by every question set."""

    def __init__(self, weeks, n_boot: int = metrics.m1.B):
        self.weeks = [str(w) for w in weeks]
        self.n_boot = n_boot
        self.L = data.load_labels(self.weeks)
        self.N = {w: len(data.load_passset(w)) for w in self.weeks}
        rel_en = (self.L["llm_label"] == "relevant") & self.L["english"]
        self.P = metrics.Positives(self.L, self.L["l1"] | rel_en, n_boot, seed=config.SEED)
        R = self.P.P
        en, l1 = R["english"].to_numpy(bool), R["l1"].to_numpy(bool)
        lab, cat = R["llm_label"].to_numpy(), R["llm_category"].to_numpy()
        self.m = {"rel": (lab == "relevant") & en & l1, "rel_all": (lab == "relevant") & en,
                  "bord": (lab == "borderline") & en & l1, "none": (lab == "none") & en & l1, "en_l1": en & l1}
        self.cat = {c: self.m["rel"] & (cat == c) for c in CATEGORIES}
        self.wk = {w: R["week"].to_numpy() == w for w in self.weeks}
        self._ret: dict[tuple, tuple] = {}

    # ----- inputs -----------------------------------------------------------------------------------------------
    def retention(self, week: str, scope: str) -> tuple[metrics.Retention, np.ndarray]:
        """The week's Retention object for a scope (built once, so sets share its draws) and its row_ids."""
        if (week, scope) not in self._ret:
            if scope == "full":
                P = data.load_passset(week)
                S = P.assign(n_h=P.groupby("region")["row_id"].transform("size"),
                             N_h=lambda d: d["n_h"])[["row_id", "region", "n_h", "N_h"]]
            else:
                S = data.load_sample(week)[["row_id", "region", "n_h", "N_h"]]
            self._ret[(week, scope)] = (metrics.Retention(S, self.N[week], self.n_boot, config.SEED),
                                        S["row_id"].to_numpy())
        return self._ret[(week, scope)]

    def retention_scope(self, name: str, fp: str, week: str) -> str:
        """full when the set was scored on the whole pass set, else the retention sample."""
        for scope in ("full", "sample"):
            if config.scores_path(name, fp, week, scope).exists():
                return scope
        raise SystemExit(f"{name} has no retention scores for {week}: run it first (layer2-eval plan/run {name})")

    def load_set(self, mod, scopes: dict | None = None) -> SetScores:
        """The set's scores on the labelled rows and on each week's retention rows. `scopes` (week -> scope) forces
        the retention scope; "sample" is read from the full scores when the set has no sample file (the sample's
        rows are pass-set rows, so the full file covers them)."""
        fp = questions.fingerprint(mod)
        R = self.P.P
        s_lab = np.full(len(R), np.nan)
        ss = SetScores(mod.NAME, fp, jev.score_source(mod), s_lab)
        tag_parts = []
        for w in self.weeks:
            p = config.scores_path(mod.NAME, fp, w, "labels")
            if not p.exists():
                raise SystemExit(f"{mod.NAME} has no label scores for {w}: run it first (layer2-eval plan/run {mod.NAME})")
            manifest.require(p)
            S = pd.read_parquet(p)
            ss.tokens += S["tokens"].dropna().tolist()
            ss.nan_scores += int(S["score"].isna().sum())
            rows = self.wk[w] & R["l1"].to_numpy(bool)
            got = S.set_index("row_id")["score"].reindex(R.loc[rows, "row_id"].to_numpy())
            if got.index.difference(S["row_id"]).size:
                raise SystemExit(f"{mod.NAME}: {got.index.difference(S['row_id']).size} labelled layer-1-pass rows of "
                                 f"{w} have no score; run it again")
            s_lab[np.flatnonzero(rows)] = got.to_numpy()
            tag_cols = [c for c in S.columns if c.startswith("tag_")]
            if tag_cols:
                T = S.set_index("row_id")[tag_cols].reindex(R.loc[rows, "row_id"].to_numpy())
                T.index = np.flatnonzero(rows)
                tag_parts.append(T)
            scope = (scopes or {}).get(w) or self.retention_scope(mod.NAME, fp, w)
            src = config.scores_path(mod.NAME, fp, w, scope)
            if not src.exists() and scope == "sample":
                src = config.scores_path(mod.NAME, fp, w, "full")
            if not src.exists():
                raise SystemExit(f"{mod.NAME} has no {scope} retention scores for {w}: run it first")
            manifest.require(src)
            Sr = pd.read_parquet(src)
            ss.tokens += Sr["tokens"].dropna().tolist()
            ss.nan_scores += int(Sr["score"].isna().sum())
            _, ids = self.retention(w, scope)
            sr = Sr.set_index("row_id")["score"].reindex(ids)
            if sr.index.difference(Sr["row_id"]).size:
                raise SystemExit(f"{mod.NAME}: retention rows of {w} without a score; run it again")
            ss.ret[w] = (scope, sr.to_numpy())
        if tag_parts:
            ss.tags = pd.concat(tag_parts).reindex(range(len(R)))
        return ss

    # ----- statistics at one threshold ---------------------------------------------------------------------------
    def point(self, ss: SetScores, t: float) -> dict:
        P, m = self.P, self.m
        k = metrics.kept_at(ss.s_lab, t)
        kept = {w: self.retention(w, ss.ret[w][0])[0].kept(ss.ret[w][1], t) for w in self.weeks}
        return {"threshold": float(t),
                "recall": metrics.ratio(P, m["rel"], m["rel"], k),
                "recall_by_category": {c: metrics.ratio(P, self.cat[c], self.cat[c], k) for c in CATEGORIES},
                "recall_by_week": {w: metrics.ratio(P, m["rel"] & self.wk[w], m["rel"] & self.wk[w], k) for w in self.weeks},
                "kept": kept, "kept_share": sum(kept.values()) / sum(self.N.values()),
                "kept_share_by_week": {w: kept[w] / self.N[w] for w in self.weeks},
                "borderline_kept": metrics.total(P, m["bord"], k),
                "borderline_share": metrics.ratio(P, m["bord"], m["en_l1"] & k, k),
                "kept_by_label": {lab: metrics.total(P, m[key], k) for lab, key in LABELS},
                "kept_share_by_label": {lab: metrics.ratio(P, m[key], m["en_l1"] & k, k) for lab, key in LABELS},
                "e2e_recall": metrics.ratio(P, m["rel"], m["rel_all"], k)}

    def with_ci(self, ss: SetScores, t: float) -> dict:
        P, m = self.P, self.m
        k = metrics.kept_at(ss.s_lab, t)
        out = self.point(ss, t)
        kept_b = {w: self.retention(w, ss.ret[w][0])[0].boot_kept(ss.ret[w][1], t) for w in self.weeks}
        out |= {"recall_ci95": metrics.ci(metrics.boot_ratio(P, m["rel"], m["rel"], k)),
                "recall_by_category_ci95": {c: metrics.ci(metrics.boot_ratio(P, self.cat[c], self.cat[c], k))
                                            for c in CATEGORIES},
                "kept_share_ci95": metrics.ci(sum(kept_b.values()) / sum(self.N.values())),
                "kept_share_se": {w: self.retention(w, ss.ret[w][0])[0].se_share(ss.ret[w][1], t) for w in self.weeks},
                "borderline_kept_ci95": metrics.ci(metrics.boot_total(P, m["bord"], k)),
                "borderline_share_ci95": metrics.ci(metrics.boot_ratio(P, m["bord"], m["en_l1"] & k, k)),
                "e2e_recall_ci95": metrics.ci(metrics.boot_ratio(P, m["rel"], m["rel_all"], k)),
                "recall_cp_lower": self.conservative(ss, t)}
        return out

    def conservative(self, ss: SetScores, t: float) -> float:
        """Every label stratum's dropped relevant articles at their 97.5% Clopper-Pearson upper limit at once, from
        the labelled layer-1-pass English rows: a stratum with 0 relevant among its labels still allows some."""
        R, m = self.P.P, self.m
        k = metrics.kept_at(ss.s_lab, t)
        w = self.P.w
        kept_rel = float((w * m["rel"] * k).sum())
        upper = 0.0
        for (_, _), g in R.groupby(["week", "stratum"], sort=False):
            idx = g.index.to_numpy()
            rows = idx[m["en_l1"][idx]]
            rej = rows[~k[rows]]
            if not len(rej):
                continue
            miss = int(m["rel"][rej].sum())
            upper += float(w[rej].sum()) * metrics.cp_interval(miss, len(rej))[1]
        return kept_rel / (kept_rel + upper) if kept_rel + upper else float("nan")

    # ----- at a recall target ------------------------------------------------------------------------------------
    def at_target(self, ss: SetScores, target: float) -> dict:
        """The largest threshold whose pooled recall is >= target, and everything at it. The retention interval
        takes both errors: per replicate the threshold from the label draw, then the retention draw."""
        P, m = self.P, self.m
        t = metrics.threshold_at(P, m["rel"], ss.s_lab, target)
        out = {"target": target} | self.with_ci(ss, t)
        tb = metrics.boot_thresholds(P, m["rel"], ss.s_lab, target)
        kept_b = {w: self.retention(w, ss.ret[w][0])[0].boot_kept(ss.ret[w][1], tb) for w in self.weeks}
        out["kept_share_ci95_at_target"] = metrics.ci(sum(kept_b.values()) / sum(self.N.values()))
        out["kept_ci95_at_target"] = {w: metrics.ci(kept_b[w]) for w in self.weeks}
        out["threshold_ci95"] = metrics.ci(tb)
        return out

    # ----- at a retention budget ---------------------------------------------------------------------------------
    def _share_parts(self, ss: SetScores) -> tuple[np.ndarray, list]:
        """Candidate thresholds over every week's retention rows, and per (week, stratum): N_h, the stratum's rows,
        their bins and the week's Retention (for its draws)."""
        C = metrics.share_candidates([ss.ret[w][1] for w in self.weeks])
        parts = []
        for w in self.weeks:
            R, _ = self.retention(w, ss.ret[w][0])
            inv = metrics.binned(C, ss.ret[w][1])
            for k, (_, idx, N_h, _) in enumerate(R.strata):
                parts.append((N_h, idx, inv, R, k))
        return C, parts

    def threshold_for_share(self, ss: SetScores, share: float, b: int | None = None) -> float:
        """Smallest threshold whose pooled kept share is <= share; b picks a retention replicate."""
        C, parts = self._share_parts(ss)
        kept = np.zeros(len(C))
        for N_h, idx, inv, R, k in parts:
            rows = idx if b is None else R.draws[b][k]
            kept += metrics.kept_curve(C, inv, rows, N_h)
        return metrics.share_threshold(C, kept, sum(self.N.values()), share)

    def boot_share_thresholds(self, ss: SetScores, share: float) -> np.ndarray:
        C, parts = self._share_parts(ss)
        N = sum(self.N.values())
        out = np.empty(self.n_boot)
        for b in range(self.n_boot):
            kept = np.zeros(len(C))
            for N_h, idx, inv, R, k in parts:
                kept += metrics.kept_curve(C, inv, R.draws[b][k], N_h)
            out[b] = metrics.share_threshold(C, kept, N, share)
        return out

    def at_share(self, ss: SetScores, share: float) -> dict:
        """Everything at the smallest threshold that keeps at most `share` of the pass set. The recall interval
        takes both errors: per replicate the threshold from the retention draw, then the recall on the label draw."""
        P, m = self.P, self.m
        t = self.threshold_for_share(ss, share)
        out = {"target_share": share} | self.with_ci(ss, t)
        tb = self.boot_share_thresholds(ss, share)
        out["threshold_ci95"] = metrics.ci(tb)
        out["recall_ci95_at_share"] = metrics.ci(metrics.boot_ratio_at(P, m["rel"], m["rel"], ss.s_lab, tb))
        out["recall_by_category_ci95_at_share"] = {
            c: metrics.ci(metrics.boot_ratio_at(P, self.cat[c], self.cat[c], ss.s_lab, tb)) for c in CATEGORIES}
        return out

    # ----- working points -----------------------------------------------------------------------------------------
    def working_points(self, mod, shares, vs=None) -> dict:
        """The set at each retention budget (as at_share), its kept articles per week and Jev's cost per week (Jev
        answers every article layer 1 passes, so the cost does not depend on the budget); with `vs`, the paired
        recall difference set minus vs at the same budgets (compare, so both are read on a common retention scope)."""
        ss = self.load_set(mod)
        per_article = float(np.mean(ss.tokens)) if ss.tokens else float("nan")
        usd_week = {w: per_article * COST_PER_TOKEN * self.N[w] for w in self.weeks}
        diff = self.compare(vs, mod, targets=(), shares=shares)["at_share"] if vs is not None else {}
        rows = {}
        for s in shares:
            x = self.at_share(ss, s)
            x["kept_per_week_mean"] = float(np.mean(list(x["kept"].values())))
            if vs is not None:
                d = diff[str(s)]
                x["vs"] = {"set": vs.NAME, "threshold": d["threshold_a"], "recall": d["recall_a"],
                           "recall_diff": d["recall_diff"], "recall_diff_ci95": d["recall_diff_ci95"],
                           "recall_diff_by_category": d["recall_diff_by_category"]}
            rows[str(s)] = x
        return {"set": ss.name, "fingerprint": ss.fingerprint, "score_source": ss.score_source, "weeks": self.weeks,
                "retention_scope": {w: ss.ret[w][0] for w in self.weeks}, "pass_set": dict(self.N),
                "cost": {"tokens_per_article": per_article, "articles_measured": len(ss.tokens),
                         "usd_per_week": usd_week, "usd_per_week_mean": float(np.mean(list(usd_week.values())))},
                "vs": vs.NAME if vs is not None else None, "at_share": rows}

    # ----- curves, misses, confusion ----------------------------------------------------------------------------
    def curve(self, ss: SetScores) -> pd.DataFrame:
        rows = []
        for t in metrics.grid(ss.s_lab[self.m["rel"]], config.REPORT_T):
            p = self.point(ss, t)
            rows.append({"threshold": t, "recall": p["recall"],
                         **{f"recall_{c}": v for c, v in p["recall_by_category"].items()},
                         **{f"recall_{w}": v for w, v in p["recall_by_week"].items()},
                         "kept_share": p["kept_share"], **{f"kept_{w}": v for w, v in p["kept"].items()},
                         "borderline_kept": p["borderline_kept"], "borderline_share": p["borderline_share"],
                         **{f"kept_{lab}": v for lab, v in p["kept_by_label"].items()},
                         **{f"kept_share_{lab}": v for lab, v in p["kept_share_by_label"].items()},
                         "e2e_recall": p["e2e_recall"]})
        return pd.DataFrame(rows)

    def missed(self, ss: SetScores, t: float) -> pd.DataFrame:
        """Relevant English layer-1-pass rows the set drops at t (no titles: tune-week misses are not read while
        designing question sets)."""
        R = self.P.P
        drop = self.m["rel"] & ~metrics.kept_at(ss.s_lab, t)
        out = R.loc[drop, ["week", "row_id", "stratum", "weight", "llm_category"]].copy()
        out["score"], out["threshold"] = ss.s_lab[drop], t
        return out.sort_values(["week", "row_id"]).reset_index(drop=True)

    def label_class(self) -> np.ndarray:
        """relevant/<category>, borderline/<type>, none: one class per labelled row."""
        R = self.P.P
        lab, cat = R["llm_label"].astype(str).to_numpy(), R["llm_category"].astype(str).to_numpy()
        typ = R["llm_borderline_type"].astype(str).to_numpy() if "llm_borderline_type" in R else np.full(len(R), "")
        return np.where(lab == "relevant", np.char.add("relevant/", cat),
                        np.where(lab == "borderline", np.char.add("borderline/", typ), lab))

    def confusion(self, ss: SetScores, tag: str = "category") -> dict | None:
        """A Jev tag against the label class, over the labelled English layer-1-pass rows: weighted articles and
        sampled rows (the tag of a row that was not scored counts as 'unscored')."""
        if ss.tags is None or f"tag_{tag}" not in ss.tags:
            return None
        sel = self.m["en_l1"]
        pred = ss.tags[f"tag_{tag}"].astype(object).where(ss.tags[f"tag_{tag}"].notna(), "unscored").to_numpy()[sel]
        truth = self.label_class()[sel]
        w = self.P.w[sel]
        weighted = pd.crosstab(pd.Series(truth, name="label"), pd.Series(pred, name=tag), values=w, aggfunc="sum").fillna(0.0)
        sampled = pd.crosstab(pd.Series(truth, name="label"), pd.Series(pred, name=tag))
        return {"tag": tag, "weighted": weighted, "sampled": sampled}

    # ----- a set's full result ------------------------------------------------------------------------------------
    def labels_summary(self) -> dict:
        w = self.P.w
        out = {}
        for wk in self.weeks:
            sel = self.wk[wk]
            rel, bord, rel_all = self.m["rel"] & sel, self.m["bord"] & sel, self.m["rel_all"] & sel
            out[wk] = {"pass_set": self.N[wk], "labelled_l1_pass": int((self.m["en_l1"] & sel).sum()),
                       "relevant_sampled": int(rel.sum()), "relevant_weighted": float(w[rel].sum()),
                       "relevant_by_category": {c: int((self.cat[c] & sel).sum()) for c in CATEGORIES},
                       "borderline_sampled": int(bord.sum()), "borderline_weighted": float(w[bord].sum()),
                       "l1_recall": float(w[rel].sum() / w[rel_all].sum()) if w[rel_all].sum() else float("nan")}
        return out

    def result(self, mod) -> dict:
        ss = self.load_set(mod)
        per_article = float(np.mean(ss.tokens)) if ss.tokens else float("nan")
        res = {"set": ss.name, "fingerprint": ss.fingerprint, "score_source": ss.score_source,
               "description": getattr(mod, "DESCRIPTION", ""), "inputs": list(mod.INPUTS),
               "questions": list(mod.QUESTIONS), "weeks": self.weeks,
               "retention_scope": {w: ss.ret[w][0] for w in self.weeks}, "labels": self.labels_summary(),
               "at_threshold": {str(t): self.with_ci(ss, t) for t in config.REPORT_T},
               "at_recall": {str(r): self.at_target(ss, r) for r in config.TARGETS},
               "at_share": {str(s): self.at_share(ss, s) for s in config.SHARE_TARGETS},
               "cost": {"tokens_per_article": per_article, "articles_measured": len(ss.tokens),
                        "usd_per_article": per_article * COST_PER_TOKEN,
                        "usd_per_week_at_l1_volume": {w: per_article * COST_PER_TOKEN * self.N[w] for w in self.weeks}},
               "nan_scores": ss.nan_scores}
        res["e2e_check"] = {"e2e_recall_at_minus_inf": self.point(ss, -np.inf)["e2e_recall"],
                            "l1_recall_pooled": float(self.P.w[self.m["rel"]].sum() / self.P.w[self.m["rel_all"]].sum())}
        res["curve"] = self.curve(ss)
        res["missed"] = pd.concat([self.missed(ss, res["at_recall"][str(r)]["threshold"]) for r in config.TARGETS],
                                  ignore_index=True)
        res["confusion"] = self.confusion(ss)
        return res

    # ----- paired comparison ---------------------------------------------------------------------------------------
    def common_scopes(self, ma, mb) -> dict:
        """Per week the retention scope both sets are read on: full only when both have it."""
        scopes = {}
        for w in self.weeks:
            sa, sb = (self.retention_scope(x.NAME, questions.fingerprint(x), w) for x in (ma, mb))
            scopes[w] = "full" if sa == sb == "full" else "sample"
        return scopes

    def at_own_thresholds(self, ma, mb, ta: float, tb: float) -> dict:
        """Each set at its own fixed threshold (carried over from other weeks): what it keeps and its recall, and b
        minus a, paired, both read on the same retention rows."""
        P, m = self.P, self.m
        scopes = self.common_scopes(ma, mb)
        a, b = self.load_set(ma, scopes), self.load_set(mb, scopes)
        N = sum(self.N.values())
        ka, kb = metrics.kept_at(a.s_lab, ta), metrics.kept_at(b.s_lab, tb)
        pa, pb = self.with_ci(a, ta), self.with_ci(b, tb)
        ra = sum(self.retention(w, a.ret[w][0])[0].boot_kept(a.ret[w][1], ta) for w in self.weeks) / N
        rb = sum(self.retention(w, b.ret[w][0])[0].boot_kept(b.ret[w][1], tb) for w in self.weeks) / N
        return {"a": a.name, "b": b.name, "threshold_a": ta, "threshold_b": tb, "at_a": pa, "at_b": pb,
                "recall_diff": pb["recall"] - pa["recall"],
                "recall_diff_ci95": metrics.ci(metrics.boot_ratio(P, m["rel"], m["rel"], kb)
                                               - metrics.boot_ratio(P, m["rel"], m["rel"], ka)),
                "recall_diff_by_category": {c: {"diff": pb["recall_by_category"][c] - pa["recall_by_category"][c],
                                                "ci95": metrics.ci(metrics.boot_ratio(P, self.cat[c], self.cat[c], kb)
                                                                   - metrics.boot_ratio(P, self.cat[c], self.cat[c], ka))}
                                            for c in CATEGORIES},
                "kept_share_diff": pb["kept_share"] - pa["kept_share"], "kept_share_diff_ci95": metrics.ci(rb - ra)}

    def compare(self, ma, mb, targets=config.TARGETS, thresholds: tuple | None = None,
                shares=config.SHARE_TARGETS) -> dict:
        """b minus a on the same draws: at matched recall (retention), at matched retention (recall), and at given
        thresholds (recall, retention, borderline share). `rows` lists the relevant rows one set keeps and the other
        drops at each matched point. Both sets are read on the same retention rows of a week (full only when both
        have it), so retention differences are paired too."""
        P, m = self.P, self.m
        scopes = self.common_scopes(ma, mb)
        a, b = self.load_set(ma, scopes), self.load_set(mb, scopes)
        out = {"a": a.name, "b": b.name, "fingerprints": [a.fingerprint, b.fingerprint], "weeks": self.weeks,
               "retention_scope": {"a": {w: a.ret[w][0] for w in self.weeks}, "b": {w: b.ret[w][0] for w in self.weeks}},
               "at_recall": {}, "at_share": {}, "at_threshold": {}}
        N = sum(self.N.values())
        rows = []
        for r in targets:
            ta, tb_ = (metrics.threshold_at(P, m["rel"], x.s_lab, r) for x in (a, b))
            da, db = (metrics.boot_thresholds(P, m["rel"], x.s_lab, r) for x in (a, b))
            ka = sum(self.retention(w, a.ret[w][0])[0].boot_kept(a.ret[w][1], da) for w in self.weeks) / N
            kb = sum(self.retention(w, b.ret[w][0])[0].boot_kept(b.ret[w][1], db) for w in self.weeks) / N
            pa, pb = self.point(a, ta), self.point(b, tb_)
            out["at_recall"][str(r)] = {"threshold_a": ta, "threshold_b": tb_, "kept_share_a": pa["kept_share"],
                                        "kept_share_b": pb["kept_share"], "kept_share_diff": pb["kept_share"] - pa["kept_share"],
                                        "kept_share_diff_ci95": metrics.ci(kb - ka),
                                        "kept_diff_by_week": {w: pb["kept"][w] - pa["kept"][w] for w in self.weeks},
                                        "kept_share_by_label_a": pa["kept_share_by_label"],
                                        "kept_share_by_label_b": pb["kept_share_by_label"]}
            rows.append(self._rows_diff(a, b, ta, tb_, f"recall>={r}"))
        for s in shares:
            ta, tb_ = self.threshold_for_share(a, s), self.threshold_for_share(b, s)
            da, db = self.boot_share_thresholds(a, s), self.boot_share_thresholds(b, s)
            ra = metrics.boot_ratio_at(P, m["rel"], m["rel"], a.s_lab, da)
            rb = metrics.boot_ratio_at(P, m["rel"], m["rel"], b.s_lab, db)
            pa, pb = self.point(a, ta), self.point(b, tb_)
            out["at_share"][str(s)] = {
                "threshold_a": ta, "threshold_b": tb_, "kept_share_a": pa["kept_share"], "kept_share_b": pb["kept_share"],
                "recall_a": pa["recall"], "recall_b": pb["recall"], "recall_diff": pb["recall"] - pa["recall"],
                "recall_diff_ci95": metrics.ci(rb - ra),
                "recall_diff_by_category": {
                    c: {"diff": pb["recall_by_category"][c] - pa["recall_by_category"][c],
                        "ci95": metrics.ci(metrics.boot_ratio_at(P, self.cat[c], self.cat[c], b.s_lab, db)
                                           - metrics.boot_ratio_at(P, self.cat[c], self.cat[c], a.s_lab, da))}
                    for c in CATEGORIES},
                "kept_share_by_label_a": pa["kept_share_by_label"], "kept_share_by_label_b": pb["kept_share_by_label"]}
            rows.append(self._rows_diff(a, b, ta, tb_, f"share<={s}"))
        for t in thresholds or ():
            ka_, kb_ = metrics.kept_at(a.s_lab, t), metrics.kept_at(b.s_lab, t)
            pa, pb = self.point(a, t), self.point(b, t)
            ra = sum(self.retention(w, a.ret[w][0])[0].boot_kept(a.ret[w][1], t) for w in self.weeks) / N
            rb = sum(self.retention(w, b.ret[w][0])[0].boot_kept(b.ret[w][1], t) for w in self.weeks) / N
            d = {"recall_a": pa["recall"], "recall_b": pb["recall"], "recall_diff": pb["recall"] - pa["recall"],
                 "recall_diff_ci95": metrics.ci(metrics.boot_ratio(P, m["rel"], m["rel"], kb_)
                                                - metrics.boot_ratio(P, m["rel"], m["rel"], ka_)),
                 "recall_diff_by_category": {c: {"diff": pb["recall_by_category"][c] - pa["recall_by_category"][c],
                                                 "ci95": metrics.ci(metrics.boot_ratio(P, self.cat[c], self.cat[c], kb_)
                                                                    - metrics.boot_ratio(P, self.cat[c], self.cat[c], ka_))}
                                             for c in CATEGORIES},
                 "kept_share_diff": pb["kept_share"] - pa["kept_share"], "kept_share_diff_ci95": metrics.ci(rb - ra),
                 "borderline_share_diff": pb["borderline_share"] - pa["borderline_share"],
                 "borderline_share_diff_ci95": metrics.ci(metrics.boot_ratio(P, m["bord"], m["en_l1"] & kb_, kb_)
                                                          - metrics.boot_ratio(P, m["bord"], m["en_l1"] & ka_, ka_))}
            out["at_threshold"][str(t)] = d
            rows.append(self._rows_diff(a, b, t, t, f"t={t}"))
        out["rows"] = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()
        return out

    def _rows_diff(self, a: SetScores, b: SetScores, ta: float, tb: float, point: str) -> pd.DataFrame:
        """Relevant English layer-1-pass rows kept by exactly one of the sets at their thresholds (no titles)."""
        R = self.P.P
        ka, kb = metrics.kept_at(a.s_lab, ta), metrics.kept_at(b.s_lab, tb)
        diff = self.m["rel"] & (ka != kb)
        out = R.loc[diff, ["week", "row_id", "stratum", "weight", "llm_category"]].copy()
        out["point"] = point
        out["kind"] = np.where(ka[diff], "lost_in_b", "gained_in_b")
        out["score_a"], out["score_b"] = a.s_lab[diff], b.s_lab[diff]
        out["threshold_a"], out["threshold_b"] = ta, tb
        return out.sort_values(["point", "kind", "week", "row_id"]).reset_index(drop=True)
