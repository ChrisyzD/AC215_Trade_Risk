"""Show, step by step, what the path (a) hazard model does on real AD/CVD cases.

Run from src/forecaster:  uv run --with matplotlib python scripts/demo_hazard.py

Trains the AD/CVD champion (stage + dur_bins, C=2) on rows settled before 2023-01-01, then follows one case
issued after that date, week by week, and writes a figure to data/demo/hazard_demo.png. Reads nothing from 2025.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pandas as pd

from trade_risk_forecaster import tracks
from trade_risk_forecaster.baselines import Baselines
from trade_risk_forecaster.hazard import WEEK, HazardModel, weekly_outcome

CUTOFF = pd.Timestamp("2023-01-01")
H = 8  # weeks
OUT = Path("data/demo")
BLUE, ORANGE, AQUA = "#2a78d6", "#eb6834", "#1baf7a"
INK, INK2, GRID = "#0b0b0b", "#52514e", "#e4e3df"
STAGE_CN = {"itc_instituted": "ITC立案", "itc_prelim_aff": "ITC初裁肯定", "itc_final_phase": "ITC终裁阶段"}


def hr(title: str) -> None:
    print("\n" + "=" * 100 + f"\n{title}\n" + "=" * 100)


def pick_case(panel: pd.DataFrame) -> str:
    """An effective case that started after the cutoff and passed through all three ITC stages."""
    g = panel.groupby("candidate_id")
    ok = g.agg(first=("t", "min"), eff=("effective_date", "first"), n=("stage", "nunique"))
    ok = ok[(ok["first"] >= CUTOFF) & ok["eff"].notna() & (ok["eff"] < pd.Timestamp("2024-10-01")) & (ok["n"] == 3)]
    return ok.sort_values("first").index[0]


def cif_unrolled(model: HazardModel, row: pd.DataFrame, weeks: int) -> pd.DataFrame:
    rows, surv, cif = [], 1.0, 0.0
    for k in range(weeks):
        h1, h2 = (float(a[0]) for a in model.hazards(row, k))
        add = surv * h1
        cif += add
        rows.append({"k": k + 1, "week": f'{(row["t"].iloc[0] + k * WEEK).date()} → {(row["t"].iloc[0] + (k + 1) * WEEK).date()}',
                     "weeks_in_stage": int(row["weeks_in_stage"].iloc[0]) + k, "h1 生效": h1, "h2 终止": h2,
                     "S 之前都没发生": surv, "S×h1 本周生效": add, "累计 P(生效)": cif})
        surv *= max(0.0, 1 - h1 - h2)
    return pd.DataFrame(rows)


def hazard_curve(model: HazardModel, stage: str, weeks: np.ndarray, template: pd.Series) -> np.ndarray:
    rows = pd.DataFrame([template] * len(weeks)).reset_index(drop=True)
    rows["stage"], rows["weeks_in_stage"], rows["weeks_since_first_doc"] = stage, weeks, weeks
    return model.hazards(rows)[0]


def main() -> None:
    os.environ.setdefault("FORECASTER_REGISTRY_DIR", "../measure-registry/data/registry")
    adir = tracks.registry_dirs()[1]
    panel = tracks.load("adcvd")
    notices = pd.read_parquet(adir / "notices.parquet")
    commerce = pd.read_parquet(adir / "commerce_events.parquet")
    events = pd.read_parquet(adir / "stage_events.parquet")

    # ---------------------------------------------------------------- 1. training data
    train = panel[panel["t"] + WEEK <= CUTOFF]
    base_train = panel[panel["t"] + pd.Timedelta(weeks=H) <= CUTOFF]
    hr("1. 训练数据：每一行 = 一个案子在某个周一的状态；标签 = 接下来 7 天发生了什么")
    y = weekly_outcome(train)
    print(f"训练行 {len(train)}（t + 7天 <= {CUTOFF.date()}），案子 {train['candidate_id'].nunique()} 个")
    print(f"下一周结果: 0 无事 {int((y == 0).sum())} / 1 生效 {int((y == 1).sum())} / 2 终止 {int((y == 2).sum())}")
    show = train[train["candidate_id"] == train["candidate_id"].iloc[0]].head(6)
    print(show.assign(下一周结果=weekly_outcome(show))[["candidate_id", "t", "stage", "weeks_in_stage",
                                                        "下一周结果"]].to_string(index=False))

    champ = HazardModel(c=2.0, groups=("stage", "dur_bins")).fit(train)
    old = HazardModel(c=0.5, groups=("stage", "time")).fit(train)
    dl = HazardModel(c=2.0, groups=("stage", "dur_bins", "deadline")).fit(train)  # near miss: + Commerce windows
    base = Baselines(base_train)

    # ---------------------------------------------------------------- 2. learned weekly hazard per stage
    hr("2. 模型学到了什么：每个阶段里，'在阶段内第 w 周' 时下周生效的概率 h1")
    weeks = np.arange(0, 60)
    tmpl = train.iloc[0]
    emp = train.assign(o=y.eq(1).astype(float), wb=np.minimum(train["weeks_in_stage"], 59))
    curves = {}
    for s in champ.stages:
        curves[s] = (hazard_curve(champ, s, weeks, tmpl), hazard_curve(old, s, weeks, tmpl),
                     emp[emp["stage"] == s].groupby("wb")["o"].agg(["mean", "size"]))
        c = curves[s][0]
        top = np.argsort(c)[-3:][::-1]
        print(f"{STAGE_CN[s]:<10} 最高 h1 出现在第 {top.tolist()} 周: {np.round(c[top], 3).tolist()}；"
              f"第 1 周 {c[1]:.3f}")

    # ---------------------------------------------------------------- 3. one real case, week by week
    cid = pick_case(panel)
    case = panel[panel["candidate_id"] == cid].reset_index(drop=True)
    nums = set(events.loc[events["candidate_id"] == cid, "document_number"])
    title = notices.loc[notices["document_number"].isin(nums), "title"].iloc[0]
    hr(f"3. 一个真实案子（训练时完全没见过）: {cid}\n   {title}")
    tl = pd.concat([events.loc[events["candidate_id"] == cid, ["date", "stage"]].assign(机构="ITC"),
                    commerce.loc[commerce["candidate_id"] == cid, ["date", "stage"]].assign(机构="Commerce")])
    tl["date"] = pd.to_datetime(tl["date"])
    print(tl.sort_values("date").to_string(index=False))

    case["h1 生效"], case["h2 终止"] = champ.hazards(case)
    case["P8周 hazard"] = champ.p_effective_within(case, H)
    case["P8周 旧模型(log时间)"] = old.p_effective_within(case, H)
    case["P8周 +Commerce期限"] = dl.p_effective_within(case, H)
    case["P8周 baseline"] = base.predict(case)["stage_duration"].to_numpy()
    case["8周内真的生效?"] = case["y"].astype(int)
    hr("4. 逐周预测：每个周一，模型只用当时公开的信息")
    cols = ["t", "stage", "weeks_in_stage", "h1 生效", "h2 终止", "P8周 hazard", "P8周 旧模型(log时间)",
            "P8周 +Commerce期限", "P8周 baseline", "8周内真的生效?"]
    print(case[cols].to_string(index=False, float_format=lambda v: f"{v:.3f}"))
    print(f"\n真实生效日: {case['effective_date'].iloc[0].date()}")

    # ---------------------------------------------------------------- 5. cumulative incidence unrolled
    eff = case["effective_date"].iloc[0]
    i = int(np.argmax(case["t"] >= eff - pd.Timedelta(weeks=H)))  # first Monday within 8 weeks of the outcome
    row = case.iloc[[i]]
    hr(f"5. 拆开一次预测：站在 {row['t'].iloc[0].date()}，问 '8 周内生效的概率'\n"
       "   每周 h1、h2 由模型给出（时间往前推，阶段假定不变）；S = 之前每周都没事的概率；P = Σ S×h1")
    un = cif_unrolled(champ, row, H)
    print(un.to_string(index=False, float_format=lambda v: f"{v:.3f}"))
    print("\n同一行，换成 +Commerce期限 模型（它知道 Commerce 终裁是哪天发布的）:")
    un2 = cif_unrolled(dl, row, H)
    print(un2.to_string(index=False, float_format=lambda v: f"{v:.3f}"))
    print(f"→ 冠军 P = {un['累计 P(生效)'].iloc[-1]:.3f}，+Commerce期限 P = {un2['累计 P(生效)'].iloc[-1]:.3f}；baseline 给 {case['P8周 baseline'].iloc[i]:.3f}；"
          f"实际 {eff.date()} 生效")

    # ---------------------------------------------------------------- 6. arbitrary PO date
    hr("6. 用户问法：'我的 PO 日期之前会不会生效？'（同一个模型，任意日期）")
    for po_weeks in (2, 4, 8, 12, 20):
        po = row["t"].iloc[0] + pd.Timedelta(weeks=po_weeks)
        print(f"  站在 {row['t'].iloc[0].date()}，PO 日期 {po.date()}（{po_weeks:>2} 周后）: "
              f"P(之前生效) = {champ.p_effective_by(row, po)[0]:.3f}")

    plot(curves, case, un, cid, title, tl)


def plot(curves, case, un, cid, title, tl) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family": ["Hiragino Sans GB", "Heiti SC", "Arial Unicode MS", "sans-serif"],
                         "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
                         "axes.spines.top": False, "axes.spines.right": False, "font.size": 10})
    fig = plt.figure(figsize=(16, 10), dpi=160, facecolor="#fcfcfb")
    gs = fig.add_gridspec(2, 3, height_ratios=[1, 1.15], hspace=0.38, wspace=0.22)
    for j, s in enumerate(tracks.ADCVD_STAGES):
        c_new, c_old, e = curves[s]
        ax = fig.add_subplot(gs[0, j])
        n = int(e.index[e["size"] >= 5].max()) + 1  # draw only where training rows exist: beyond that a bin is an extrapolation
        c_new, c_old = c_new[:n], c_old[:n]
        ax.grid(axis="y", color=GRID, lw=0.8)
        big = e[e["size"] >= 5]
        ax.scatter(big.index, big["mean"], s=np.clip(big["size"] / 2, 8, 60), color=INK2, alpha=0.35,
                   label="训练数据实际比例（点大小 = 行数）", zorder=2)
        ax.plot(range(len(c_new)), c_new, color=BLUE, lw=2, label="冠军: 阶段 + 分段时长", zorder=3)
        ax.plot(range(len(c_old)), c_old, color=ORANGE, lw=2, ls="--", label="旧: 阶段 + log(时间)", zorder=3)
        ax.set_title(f"{STAGE_CN[s]}：下周生效的概率 h1", color=INK, loc="left", fontsize=11)
        ax.set_xlabel("在该阶段已待的周数")
        if j == 0:
            ax.legend(frameon=False, fontsize=8.5, loc="upper left")
    # case timeline
    ax = fig.add_subplot(gs[1, :2])
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.plot(case["t"], case["P8周 hazard"], color=BLUE, lw=2, marker="o", ms=4, label="冠军 hazard 模型")
    ax.plot(case["t"], case["P8周 baseline"], color=ORANGE, lw=2, ls="--", label="baseline（阶段×时长查表）")
    ax.plot(case["t"], case["P8周 +Commerce期限"], color=INK, lw=1.6, marker="s", ms=3,
            label="冠军 + Commerce 期限窗口（未晋升）")
    ax.plot(case["t"], case["P8周 旧模型(log时间)"], color=AQUA, lw=2, ls=":", label="旧 hazard（log 时间）")
    eff = case["effective_date"].iloc[0]
    ax.axvspan(eff - pd.Timedelta(weeks=H), eff, color=BLUE, alpha=0.07, lw=0)
    ax.axvline(eff, color=INK, lw=1.5)
    ax.text(eff, 0.97, "实际生效 " + str(eff.date()) + " ", color=INK, fontsize=9, va="top", ha="right")
    shown = set()
    for _, r in tl.sort_values("date").iterrows():
        if r["stage"] in ("scheduled_effective",) or r["date"] < case["t"].min() - pd.Timedelta(weeks=2):
            continue
        if r["date"] > eff:
            continue
        ax.axvline(r["date"], color=INK2, lw=0.7, alpha=0.5)
        if r["stage"] not in shown:
            ax.text(r["date"], 0.62, r["stage"].replace("doc_", "Commerce ").replace("itc_", "ITC ") + " ",
                    rotation=90, fontsize=7.5, color=INK2, ha="right", va="top")
            shown.add(r["stage"])
    ax.set_ylim(0, 1)
    ax.set_xlim(case["t"].min() - pd.Timedelta(weeks=1), eff + pd.Timedelta(weeks=3))
    ax.set_title(f"真实案子 {cid}（训练没见过）：每个周一预测 '8 周内生效' 的概率；浅蓝区 = 答案应为'是'的周",
                 color=INK, loc="left", fontsize=11)
    ax.legend(frameon=False, fontsize=8.5, loc="upper left", bbox_to_anchor=(0.0, 1.0))
    # CIF unrolled
    ax = fig.add_subplot(gs[1, 2])
    ax.grid(axis="y", color=GRID, lw=0.8)
    bottom = un["累计 P(生效)"] - un["S×h1 本周生效"]
    ax.bar(un["k"], un["S×h1 本周生效"], bottom=bottom, color=BLUE, width=0.6, label="本周新增 S×h1")
    ax.plot(un["k"], un["S 之前都没发生"], color=ORANGE, lw=2, marker="o", ms=4, label="S：之前都没发生")
    for k, v in zip(un["k"], un["累计 P(生效)"], strict=True):
        ax.text(k, v + 0.02, f"{v:.2f}", ha="center", fontsize=8, color=INK)
    ax.set_ylim(0, 1.08)
    ax.set_xlabel("往后第 k 周")
    ax.set_title(f"拆开一次预测（站在 {un['week'].iloc[0][:10]}）\n累计 P(生效) = Σ S×h1", color=INK, loc="left",
                 fontsize=11)
    ax.legend(frameon=False, fontsize=8.5, loc="center right")
    fig.suptitle(f"Hazard 模型在做什么 · AD/CVD · 训练截止 {CUTOFF.date()}   ({title.split(";")[0]})", x=0.01, ha="left",
                 color=INK, fontsize=13)
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / "hazard_demo.png", bbox_inches="tight", facecolor=fig.get_facecolor())
    print(f"\n图: {OUT / 'hazard_demo.png'}")


if __name__ == "__main__":
    main()
