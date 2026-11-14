"""Stage C: news -> measures -> official registry -> hazard probability -> Gemini report -> one HTML page.

Run from src/forecaster (forecaster environment), after stages A and B:
    GOOGLE_GENAI_USE_VERTEXAI=1 GOOGLE_CLOUD_PROJECT=... uv run --with matplotlib python scripts/e2e/c_link_forecast_report.py

Everything is as of AS_OF: news with available_at after it, registry events published after it, and training rows
whose week closes after it are all invisible. One Gemini call writes the report; every number in it must appear in the
facts it was given (checked after the call).
"""
from __future__ import annotations

import base64
import html
import io
import json
import os
import re
from pathlib import Path

import numpy as np
import pandas as pd

from trade_risk_forecaster import gemini, tracks
from trade_risk_forecaster.hazard import WEEK, HazardModel

AS_OF = pd.Timestamp(os.environ.get("E2E_AS_OF", "2023-09-04"))  # a Monday
USER = {"text": "我在美国做进口，从越南进口汽油高压清洗机（gas-powered pressure washers），下一批订单 2023-11-15 下单。会不会被加税？",
        "role": "importer", "home": "US", "partners": ["VN"], "product": "gas powered pressure washers", "hs": "8424",
        "po_date": "2023-11-15"}
D = Path("data/e2e")
ADCVD = Path("../measure-registry/data/registry_adcvd")
COUNTRY = {"china": "CN", "vietnam": "VN", "india": "IN", "korea": "KR", "taiwan": "TW", "thailand": "TH",
           "malaysia": "MY", "indonesia": "ID", "mexico": "MX", "turkey": "TR", "brazil": "BR", "canada": "CA",
           "japan": "JP", "germany": "DE", "cambodia": "KH", "south africa": "ZA", "oman": "OM", "russia": "RU"}
STOP = {"of", "and", "the", "for", "from", "on", "in", "to", "a", "an", "imports", "import", "products", "certain",
        "anti", "dumping", "duty", "duties", "investigation", "probe", "ad", "cvd", "tax"}
LINK_THRESHOLD = 0.5
STAGE_CN = {"itc_instituted": "ITC 立案", "itc_prelim_aff": "ITC 初裁肯定", "itc_final_phase": "ITC 终裁阶段",
            "scheduled_effective": "ITC 终裁肯定（生效）", "terminated": "终止", "doc_initiated": "Commerce 立案",
            "doc_prelim_aff": "Commerce 初裁肯定", "doc_prelim_neg": "Commerce 初裁否定",
            "doc_final_aff": "Commerce 终裁肯定", "doc_final_neg": "Commerce 终裁否定",
            "doc_prelim_postponed": "Commerce 推迟初裁", "doc_final_postponed": "Commerce 推迟终裁"}


# ----------------------------------------------------------------------------------------------- 1. link news
def words(s) -> set[str]:
    toks = re.findall(r"[a-z]+", ("" if s is None or pd.isna(s) else str(s)).lower().replace("-", " "))
    return {t.rstrip("s") for t in toks if t not in STOP and len(t) > 2}


def jacc(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def link_score(art: dict, m: dict) -> tuple[float, dict]:
    """How much an article looks like an existing measure. 0 when implementer or instrument differ (blocking)."""
    if not (set(art["implementers"]) & m["implementers"]) or art["instrument"] != m["instrument"]:
        return 0.0, {"blocked": True}
    prod = jacc(art["words"], m["words"])
    hs = float(bool({h[:4] for h in art["hs"]} & m["hs4"])) if art["hs"] and m["hs4"] else 0.0
    aff = jacc(set(art["affected"]), m["affected"])
    gap = abs((art["t"] - m["last"]).days)
    recency = 1.0 if gap <= 120 else 0.0
    s = 0.5 * prod + 0.2 * hs + 0.2 * aff + 0.1 * recency
    return s, {"product": round(prod, 2), "hs": hs, "affected": round(aff, 2), "days_since_last": gap}


def link(arts: pd.DataFrame) -> tuple[pd.DataFrame, list[dict]]:
    """Online linking in publication order: join the best-scoring measure above the threshold, or open a new one."""
    measures: list[dict] = []
    rows = []
    for r in arts.sort_values("available_at").itertuples():
        a = {"implementers": list(r.implementers), "affected": list(r.affected) if r.affected is not None else [], "instrument": r.instrument,
             "hs": list(r.hs_codes) if r.hs_codes is not None else [], "t": r.available_at,
             "words": words(r.products) | words(r.measure_name)}
        scored = [(link_score(a, m), i) for i, m in enumerate(measures)]
        best = max(scored, key=lambda x: x[0][0], default=((0.0, {}), None))
        (s, why), i = best
        if i is not None and s >= LINK_THRESHOLD:
            m = measures[i]
            m["words"] |= a["words"]
            m["hs4"] |= {h[:4] for h in a["hs"]}
            m["affected"] |= set(a["affected"])
            m["last"] = max(m["last"], a["t"])
            m["articles"].append(r.GKGRECORDID)
            decision = f"挂到 M{i + 1}（得分 {s:.2f}）"
        else:
            i = len(measures)
            measures.append({"id": f"M{i + 1}", "implementers": set(a["implementers"]), "instrument": a["instrument"],
                             "words": set(a["words"]), "hs4": {h[:4] for h in a["hs"]}, "affected": set(a["affected"]),
                             "first": a["t"], "last": a["t"], "articles": [r.GKGRECORDID], "product": r.products})
            decision = f"新建 M{i + 1}" + (f"（最像的 M{best[1] + 1} 只有 {s:.2f}）" if best[1] is not None else "")
        rows.append({"GKGRECORDID": r.GKGRECORDID, "measure": f"M{i + 1}", "decision": decision, "why": why})
    return pd.DataFrame(rows), measures


# ----------------------------------------------------------------------------------------------- 2. registry match
def registry_candidates() -> pd.DataFrame:
    c = pd.read_parquet(ADCVD / "candidates.parquet")
    e = pd.read_parquet(ADCVD / "stage_events.parquet")
    n = pd.read_parquet(ADCVD / "notices.parquet")
    first_doc = e.sort_values("date").groupby("candidate_id")["document_number"].first()
    title = n.set_index("document_number")["title"]
    c["title"] = c["candidate_id"].map(first_doc).map(title).str.split(";").str[0]
    c["product"] = c["title"].str.split(" From ").str[0]
    c["countries"] = c["title"].str.split(" From ").str[1].fillna("").str.lower().map(
        lambda s: {v for k, v in COUNTRY.items() if k in s})
    c["first_seen"] = pd.to_datetime(c["first_seen"])
    return c


def match_registry(m: dict, cands: pd.DataFrame) -> tuple[pd.Series | None, float]:
    if "US" not in m["implementers"] or m["instrument"] != "trade_defence":
        return None, 0.0
    near = cands[(cands["first_seen"] - m["first"].tz_localize(None)).abs() <= pd.Timedelta(days=120)]
    best, score = None, 0.0
    for r in near.itertuples():
        s = 0.7 * jacc(m["words"], words(r.product)) + 0.3 * jacc(m["affected"], r.countries)
        if s > score:
            best, score = r, s
    return (best, score) if score >= 0.5 else (None, score)


# ----------------------------------------------------------------------------------------------- 3. forecast
def forecast(cid: str) -> dict:
    os.environ.setdefault("FORECASTER_REGISTRY_DIR", "../measure-registry/data/registry")
    panel = tracks.load("adcvd")
    train = panel[panel["t"] + WEEK <= AS_OF]  # only weeks whose outcome was known by AS_OF
    champ = HazardModel(c=2.0, groups=("stage", "dur_bins")).fit(train)
    dl = HazardModel(c=2.0, groups=("stage", "dur_bins", "deadline")).fit(train)
    case = panel[(panel["candidate_id"] == cid) & (panel["t"] <= AS_OF)].reset_index(drop=True)
    row = case[case["t"] == AS_OF]
    po = pd.Timestamp(USER["po_date"])
    curve = case.assign(p_champ=champ.p_effective_within(case, 8), p_dl=dl.p_effective_within(case, 8))
    h1, h2 = champ.hazards(row)
    # base rate among cases settled by AS_OF that reached the ITC final phase before it
    fin = train[train["stage"] == "itc_final_phase"]["candidate_id"].unique()
    settled = panel[panel["candidate_id"].isin(fin)].groupby("candidate_id").agg(
        eff=("effective_date", "first"), ter=("terminated_at", "first"))
    settled = settled[(settled["eff"] <= AS_OF) | (settled["ter"] <= AS_OF)]
    return {
        "train_rows": len(train), "train_cases": int(train["candidate_id"].nunique()),
        "stage": row["stage"].iloc[0], "weeks_in_stage": int(row["weeks_in_stage"].iloc[0]),
        "weekly_h1": round(float(h1[0]), 3), "weekly_h2": round(float(h2[0]), 3),
        "p_by_po_champion": round(float(champ.p_effective_by(row, po)[0]), 2),
        "p_by_po_with_commerce_deadline": round(float(dl.p_effective_by(row, po)[0]), 2),
        "p_8w_champion": round(float(curve["p_champ"].iloc[-1]), 2),
        "final_phase_cases_settled": len(settled), "final_phase_cases_effective": int(settled["eff"].notna().sum()),
        "curve": curve[["t", "stage", "weeks_in_stage", "p_champ", "p_dl"]],
    }


# ----------------------------------------------------------------------------------------------- 4. report
def report(facts: dict) -> tuple[str, list[str], gemini.Call]:
    prompt = f"""你是贸易风险分析助手。根据下面 FACTS（JSON）用中文给用户写一份简短报告（250 字以内），分四部分：
1. 跟你有关的措施（一句话）；2. 现在到哪一步了（按时间列官方进展，引用 [O1] 这种编号）；3. 在你下单日前生效的概率，以及这个数怎么来的；
4. 建议动作（2-3 条）。
硬规则：所有数字（日期、概率、个数、HS 编码）必须原样来自 FACTS，不得计算或编造新数字；概率写成百分数时只能把 FACTS 里的小数乘 100。
新闻只能作为背景，引用 [N1] 这种编号。不要提 FACTS 以外的事实。

用户问题：{USER['text']}
FACTS:
{json.dumps(facts, ensure_ascii=False, indent=1, default=str)}"""
    call = gemini.generate(os.environ.get("E2E_REPORT_MODEL", "gemini-3.8-flash"), prompt, thinking="low")
    allowed = set(re.findall(r"\d+(?:\.\d+)?", json.dumps(facts, ensure_ascii=False, default=str)))
    allowed |= {str(round(float(x) * 100)) for x in re.findall(r"0\.\d+", json.dumps(facts, default=str))}
    found = re.findall(r"(?<![\w\[])\d+(?:\.\d+)?", re.sub(r"\[[NO]\d+\]", "", call.text))
    bad = sorted({x for x in found if x not in allowed and x not in {"1", "2", "3", "4"}})
    return call.text, bad, call


# ----------------------------------------------------------------------------------------------- 5. page
def figure(curve: pd.DataFrame, official: pd.DataFrame, news: pd.DataFrame, eff_after: pd.Timestamp | None) -> str:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family": ["Hiragino Sans GB", "Heiti SC", "sans-serif"], "axes.spines.top": False,
                         "axes.spines.right": False, "axes.edgecolor": "#e4e3df", "font.size": 10})
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(13, 6.2), dpi=150, sharex=True, height_ratios=[1, 2],
                                 facecolor="#fcfcfb")
    for y, (label, d, color) in enumerate([("新闻（Layer 3 判为 relevant 且挂到这项措施）", news, "#2a78d6"),
                                           ("官方（Federal Register）", official, "#0b0b0b")]):
        a1.scatter(d["date"], [y] * len(d), s=40, color=color, zorder=3)
        for k, r in enumerate(d.itertuples()):
            a1.annotate(r.tag, (r.date, y), xytext=(0, 7 if k % 2 == 0 else -13), textcoords="offset points",
                        fontsize=7.5, ha="center", color="#52514e")
    a1.set_yticks([0, 1], ["新闻", "官方"])
    a1.set_ylim(-0.7, 1.7)
    a1.axvline(AS_OF, color="#eb6834", lw=1.5)
    a1.set_title(f"一项措施的时间线（截至 {AS_OF.date()}，橙线右边系统看不到）", loc="left", fontsize=11)
    a2.grid(axis="y", color="#e4e3df")
    a2.plot(curve["t"], curve["p_champ"], color="#2a78d6", lw=2, marker="o", ms=3, label="冠军 hazard（阶段 + 分段时长）")
    a2.plot(curve["t"], curve["p_dl"], color="#0b0b0b", lw=1.5, marker="s", ms=3, label="+ Commerce 期限窗口（未晋升）")
    a2.axvline(AS_OF, color="#eb6834", lw=1.5)
    a2.text(AS_OF, 0.95, f" 今天 {AS_OF.date()}", color="#eb6834", va="top", fontsize=9)
    a2.set_ylim(0, 1)
    a2.set_ylabel("8 周内生效的概率")
    a2.legend(frameon=False, loc="upper left")
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", facecolor=fig.get_facecolor())
    fig.savefig(D / "timeline.png", bbox_inches="tight", facecolor=fig.get_facecolor())
    return base64.b64encode(buf.getvalue()).decode()


def md(text: str) -> str:
    t = html.escape(text)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    return re.sub(r"\[([NO]\d+(?:[-–, ]+[NO]?\d+)*)\]", r"<sup style='color:#2a78d6'>[\1]</sup>", t)


def table_html(df: pd.DataFrame) -> str:
    return df.to_html(index=False, escape=True, border=0, classes="t")


def main() -> None:
    l1 = pd.read_parquet(D / "b_layer1.parquet")
    l2 = pd.read_parquet(D / "b_layer2.parquet")
    l3 = pd.read_parquet(D / "b_layer3.parquet").merge(l1[["GKGRECORDID", "title", "DocumentIdentifier"]],
                                                       on="GKGRECORDID")
    raw = pd.read_parquet(D / "a_gkg.parquet")
    l3["available_at"] = pd.to_datetime(l3["available_at"], utc=True)
    # point in time: the article's own crawl time stands in for available_at here, because the pages were fetched
    # and judged today; in production available_at is the latest of crawl, fetch and judgment
    l3["available_at"] = pd.to_datetime(l3["crawl_time"], utc=True)
    rel = l3[(l3["label"] == "relevant") & (l3["category"] == "policy") & l3["implementers"].map(lambda v: v is not None and len(v) > 0)]
    seen = rel[rel["available_at"].dt.tz_localize(None) <= AS_OF]

    links, measures = link(seen)
    cands = registry_candidates()
    mt = []
    for m in measures:
        best, s = match_registry(m, cands)
        m["registry"] = best.candidate_id if best is not None else None
        m["registry_title"] = best.title if best is not None else None
        m["registry_score"] = round(s, 2)
        mt.append({"措施": m["id"], "实施": ",".join(sorted(m["implementers"])), "影响": ",".join(sorted(m["affected"])),
                   "产品（新闻里）": m["product"], "文章数": len(m["articles"]), "首次见报": m["first"].date(),
                   "官方记录": m["registry"] or ("—（registry 只覆盖美国 AD/CVD 和 301）" if "US" not in m["implementers"]
                                               else "—（没对上）"),
                   "匹配分": m["registry_score"]})
    mine = [m for m in measures if m["registry"] and "VN" in m["affected"] and words(USER["product"]) & m["words"]]
    assert mine, "no measure matches the user"
    m = mine[0]
    cid = m["registry"]

    ev = pd.read_parquet(ADCVD / "stage_events.parquet")
    ce = pd.read_parquet(ADCVD / "commerce_events.parquet")
    off = pd.concat([ev[ev["candidate_id"] == cid][["date", "stage", "document_number", "available_at"]],
                     ce[ce["candidate_id"] == cid][["date", "stage", "document_number", "available_at"]]])
    off["known"] = pd.to_datetime(off["available_at"], utc=True).dt.tz_localize(None)
    off = off[off["known"] <= AS_OF].sort_values("known").drop_duplicates(["stage", "date"]).reset_index(drop=True)
    off["date"] = pd.to_datetime(off["date"])
    off["tag"] = off["stage"].map(STAGE_CN).fillna(off["stage"])
    news = l3[l3["GKGRECORDID"].isin(m["articles"])].sort_values("available_at").reset_index(drop=True)
    news["date"] = news["available_at"].dt.tz_localize(None)
    news["tag"] = news["SourceCommonName"] if "SourceCommonName" in news else news["DocumentIdentifier"].str.split("/").str[2]

    fc = forecast(cid)
    facts = {
        "today": str(AS_OF.date()), "user": {k: USER[k] for k in ("role", "home", "partners", "product", "hs", "po_date")},
        "measure": {"registry_id": cid, "official_title": m["registry_title"], "implementer": "US",
                    "instrument": "antidumping and countervailing duty investigations (AD/CVD)",
                    "affected": sorted(m["affected"]), "hs_from_news": sorted(m["hs4"])},
        "official_timeline": [{"id": f"O{i + 1}", "published": str(r.known.date()), "event": r.tag,
                               "fr_document": r.document_number} for i, r in enumerate(off.itertuples())],
        "news": [{"id": f"N{i + 1}", "date": str(r.date.date()), "title": r.title, "url": r.DocumentIdentifier}
                 for i, r in enumerate(news.itertuples())],
        "model": {k: v for k, v in fc.items() if k != "curve"} | {
            "what_effective_means": "ITC final affirmative determination (the order follows); Commerce cash deposits "
                                    "can start earlier, at its preliminary determination",
            "method": "discrete-time hazard: weekly chance of taking effect by stage and weeks in stage, learned from "
                      "past AD/CVD cases, chained week by week up to the PO date"},
    }
    text, bad, call = report(facts)
    (D / "facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=1, default=str))
    (D / "report.md").write_text(text)
    off["tag"] = [f"O{i + 1}" for i in range(len(off))]  # the ids the report cites
    news["tag"] = [f"N{i + 1}" for i in range(len(news))]
    img = figure(fc["curve"], off, news, None)
    ids = pd.DataFrame([{"编号": x["id"], "日期": x.get("published", x.get("date")),
                         "内容": x.get("event") or x.get("title"), "来源": x.get("fr_document") or x.get("url")}
                        for x in facts["official_timeline"] + facts["news"]])

    funnel = pd.DataFrame([
        ["A 新闻（GDELT GKG，BigQuery）", f"{len(raw)} 篇", "URL/标题含 pressure washer，或 反倾销/反补贴 + 中国/越南；2022-11 至 2023-10"],
        ["Layer 1 规则（mine_vocab_x）", f"{len(l1)} → 保留 {int(l1['l1_keep'].sum())}", "每周同标题只留最早一篇；关键词规则"],
        ["Layer 2 Jev（v2_mean ≥ 0.605）", f"{len(l2)} → 保留 {int(l2['kept'].sum())}", "小模型打分：是不是贸易政策/扰动"],
        ["Layer 3 Gemini（抓全文 + 抽取）", f"送 {len(l3)} 篇 → relevant {int((l3['label'] == 'relevant').sum())}",
         f"本 demo 只送 {len(l3)} 篇（案子相关的全部 + 随机干扰项），{call.model} 另写报告 1 次"],
        ["归并成措施（新，v0 规则）", f"截至 {AS_OF.date()} 的 {len(seen)} 篇 → {len(measures)} 项措施", "同实施国+同工具才比较；产品词、HS、受影响国、时间打分"],
        ["对上官方记录", f"{sum(1 for x in measures if x['registry'])} 项对上", "美国 AD/CVD registry：产品词 + 国家 + 立案前后 120 天"],
        ["hazard 模型", f"训练 {fc['train_cases']} 个案子 / {fc['train_rows']} 周", f"只用 {AS_OF.date()} 前已有结果的周"],
    ], columns=["步骤", "数量", "做了什么"])
    lt = links.merge(l3[["GKGRECORDID", "available_at", "title", "label"]], on="GKGRECORDID")
    lt = lt.assign(日期=lt["available_at"].dt.date, 理由=lt["why"].map(lambda w: json.dumps(w, ensure_ascii=False)))[
        ["日期", "title", "decision", "理由"]].rename(columns={"title": "标题", "decision": "归并决定"})
    ex = l3[l3["GKGRECORDID"].isin(m["articles"])][["crawl_time", "title", "implementers", "affected", "instrument",
                                                    "stage", "products", "hs_codes", "text_source"]]
    ex = ex.assign(crawl_time=ex["crawl_time"].dt.date)
    later = ev[(ev["candidate_id"] == cid) & (pd.to_datetime(ev["available_at"], utc=True).dt.tz_localize(None) > AS_OF)]
    truth = ", ".join(f"{r.date} {STAGE_CN.get(r.stage, r.stage)}" for r in later.itertuples())
    guard = "通过：报告里每个数字都出自 FACTS" if not bad else f"⚠️ 报告里有 FACTS 之外的数字：{bad}"
    page = f"""<!doctype html><meta charset="utf-8"><title>Trade Risk 全链路 demo</title>
<style>body{{font-family:-apple-system,"PingFang SC",sans-serif;max-width:1180px;margin:24px auto;color:#0b0b0b;background:#fcfcfb}}
h2{{border-bottom:1px solid #e4e3df;padding-bottom:4px;margin-top:34px}} .t{{border-collapse:collapse;font-size:13px;width:100%}}
.t td,.t th{{border-bottom:1px solid #eee;padding:4px 6px;text-align:left;vertical-align:top}} .q{{background:#eef4fc;padding:12px 16px;border-radius:6px}}
.r{{background:#fff;border:1px solid #e4e3df;padding:12px 18px;border-radius:6px;white-space:pre-wrap;line-height:1.6}} .muted{{color:#52514e;font-size:13px}}</style>
<h1>一个问题的全链路（截至 {AS_OF.date()}）</h1>
<div class="q"><b>用户：</b>{html.escape(USER['text'])}</div>
<h2>0. 系统给用户的回答（Gemini 写，数字全部来自下面各步）</h2><div class="r">{md(text)}</div>
<p class="muted">数字检查：{guard}。模型 {call.model}（{call.model_version}），输入 {call.prompt_tokens} tokens，输出 {call.output_tokens}。</p>
<h2>1. 漏斗：新闻一层层被过滤</h2>{table_html(funnel)}
<h2>2. Layer 3 从这项措施的文章里抽出了什么</h2>{table_html(ex)}
<h2>3. 归并：每篇 relevant 文章挂到哪项措施（按时间顺序，一篇一篇决定）</h2>{table_html(lt)}
<h2>4. 归并出的措施，以及和官方记录的对应</h2>{table_html(pd.DataFrame(mt))}
<h2>5. 时间线 + 每周概率</h2><img src="data:image/png;base64,{img}" style="width:100%">{table_html(ids)}
<h2>6. hazard 模型的输入和输出</h2>{table_html(pd.DataFrame([{k: v for k, v in fc.items() if k != 'curve'}]).T.reset_index().set_axis(['项', '值'], axis=1))}
<h2>7. 事后答案（系统当时看不到）</h2><p>{html.escape(truth) or '—'}</p>
<p class="muted">中间文件：data/e2e/a_gkg.parquet → b_layer1/2/3.parquet → facts.json → report.md。BigQuery 一次 ≈ $0.97；Jev {len(l2)} 次；Gemini {len(l3)} + 1 次。</p>"""
    (D / "e2e.html").write_text(page)
    print(text)
    print("\n" + guard)
    print(f"page: {D / 'e2e.html'}")


if __name__ == "__main__":
    main()
