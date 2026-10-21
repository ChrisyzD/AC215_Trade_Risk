# RAG + LLM Baseline（proof of concept）实施计划

> 这是 `docs/` 下的第一份文档。命名约定：`docs/tasks/NN-kebab-case.md`，序号递增；中文叙述 + 英文标识符，`## Context` 开头。

## Context

`CLAUDE.md` 把当前阶段定义为 baseline：**"RAG plus a Gemini call: retrieve GKG news from before t and output alerts in the same schema with an 8-week probability."** 它的作用是建立一个下限——等 Jev 主系统（事件聚合 + 先验 + 校准）做出来，才能说清那些额外设计加了多少价值。

现在 repo 里只有 `src/data-collector/` 是真代码，其余 `src/*` 全是 `.gitkeep` 占位。没有 LLM/RAG/embedding 代码，没有 pydantic，没有 alert schema，没有受控词表。GTA 标签尚未采集，所以**本阶段不做 evaluation**，但输出格式必须让日后 +8/+12 周结算直接能跑。

交付：一个独立的 `src/rag-baseline/` 服务，吃 collector 产出的 Parquet，**本地模型做 embedding、Gemini 做生成**，吐结构化预警 JSON + 完整调用轨迹 JSONL + 人工抽查清单。

---

## 运行参数（已定）

| 项 | 值 |
|---|---|
| 语料窗口 | 2026-10-04 00:00:00 → 2026-10-18 00:00:00 UTC（14 天，1,344 个批次） |
| 截至日 as-of | `2026-10-18`（窗口最后一天），**参数化** `--as-of` |
| 回看长度 | 14 天（整个窗口），**参数化** `--lookback-days` |
| LLM 调用 | 20 条 standing query × 3 次重复 = **60 次** |
| Embedding | 本地模型，零 API 调用 |
| 数据目录 | `COLLECTOR_DATA_DIR=~/projects/data/trade-risk`（已存在） |
| API 档位 | Free tier，key 放进 `.env` |

实测存档体积：每批次平均 4.63 MB（抽样 10 批），14 天 ≈ **6.2 GB raw + 8.3 GB clean**，串行回填 ≈ 1.5–2.5 小时。磁盘 934 GB 可用，充裕。

**3 次重复的用途**：没有 ground truth 的情况下，重复跑是少数几个能测的东西之一——它衡量**判断稳定性**。默认 `temperature=0`，此时若同一条 query 三次产出的 alert 集合仍然打架，那是对 baseline 的强负面信号；若完全一致，则至少确立了可复现下限，再调高温度探稳健性。

---

## 关键决策与取舍

### A. 原文抓取：**不在建索引时抓，只对检索出的 top-K 延迟抓取**

**为什么必须有原文**：GKG 只给标题 + 元数据，实测标题中位数 **69 字符**。像 `"Doug Ford says Canada must plan as if tariffs are permanent"` 这种，判断不出 stage、生效日期、商品范围——而这正是 8 周概率的依据。光靠标题，LLM 只能瞎猜。

**为什么不能全量抓**：过滤后约 3 万篇。3 万次 HTTP 抓取意味着付费墙、JS 渲染、robots、反爬、数天运行时间。这部分复杂度解决的不是本阶段要验证的问题。

**折中**：索引只用 GKG“文档卡片”（标题 + 解码后的 Themes/Locations/Organizations/Persons/AllNames/Amounts/Tone + 来源 + 时间）。卡片信息量不差——实测 `Amounts` 字段里直接出现过 `232,tariffs on steel`（Section 232）。检索命中后**只对 top-K=40（去重后 ≤24 篇进 prompt）抓正文**；单个 as-of 日、20 条 query，去重后约 200–400 次抓取。

这和 `CLAUDE.md` 的主系统设计一致：*"coarse screen, then fetch full text, then fine screen"*——baseline 只是把 Jev 换成 Gemini。

**退路（必须实现）**：每张卡片记 `text_source: "full_text" | "gkg_card"`，抓取失败静默降级，不阻塞。先跑 50 URL smoke test，**成功率 < 50% 就砍掉抓取模块全量走卡片**，管线两种模式都能跑。

**必须写进文档的 PIT 瑕疵**：今天抓到的正文是“今天的正文”，不是 t 时刻的。新闻正文一般不改，但这确实是一处时点不纯。trace 记 `fetched_at`，文档明写。

### B. Embedding：本地 `BAAI/bge-small-en-v1.5`（384 维）

开发机有 **RTX 5070 Ti Laptop（12 GB VRAM）+ 24 核 CPU**，两条路都走得通。默认选 CPU 友好的小模型，理由是**避免安装陷阱吃掉 PoC 的时间**：

- 33M 参数、384 维、512 token 上下文。24 核 CPU 上 3 万条卡片约 **2–5 分钟**，GPU 更快但没必要。
- 384 维正好对上 `.env.example` 已声明的 `EMBEDDING_DIMENSION=384`（那里写的 `all-MiniLM-L6-v2` 上下文只有 256 token，会截断卡片，所以换成 bge-small）。
- 检索质量明显优于 MiniLM-L6，且自带**非对称检索**约定：query 侧加前缀 `"Represent this sentence for searching relevant passages: "`，document 侧不加。这正好替代了云端 embedding 的 `RETRIEVAL_QUERY` / `RETRIEVAL_DOCUMENT` 区分。
- 本地跑，零 API 成本、零配额压力、可无限重跑迭代。

**升级路径（可选）**：`Qwen3-Embedding-0.6B`，Apache-2.0，MTEB-eng-v2 70.7，1024 维（支持 MRL 截断），12 GB 显存绰绰有余。

> **Blackwell 显卡的 torch 坑**：RTX 5070 Ti 是 sm_120 架构，需要 **cu128 及以上**的 PyTorch wheel，否则报 `CUDA error: no kernel image is available for execution on the device`。装完先验：`python -c "import torch; print(torch.cuda.get_arch_list())"`，**输出里必须有 `sm_120`**。没有就老实用 CPU——bge-small 在 24 核上本来就够快。这是把默认设成 CPU 小模型的主要原因。

`config.py` 里 `EMBED_MODEL` / `EMBED_DEVICE`（默认 `auto`）都是参数，换模型不用改代码。模型 revision 要 pin 死，否则复现不了。

### C. 生成：`gemini-3.8-flash`

查证自官方文档（`ai.google.dev/gemini-api/docs/models`，页面标注 2026-10-13 更新）：该模型标注 **New Stable**，且官方明确写 *"For any new projects, use our latest models: 3.5 Flash-Lite or 3.8 Flash."*

选 stable 而非 preview 是为了**可复现**（preview 只保证 2 周下线通知）。**不要用 alias `gemini-flash-latest`**——它会被热替换，跑两次得到不同模型，3 次重复的稳定性测量就失去意义。

**Free tier 适配**：官方 rate-limits 页面不列每模型的 RPM/TPM/RPD（要去 `aistudio.google.com/rate-limit` 看自己的档位）。60 次调用总量不大，但 free tier 的 RPM 可能很紧，所以 `generate.py` 必须带 **429 指数退避重试 + 可配置的调用间隔 `--sleep`**，让整轮跑完不需要人工干预。

### D. 向量检索：numpy + Parquet，不上 ChromaDB

3 万量级语料，`float32[30000, 384]` 只有 **44 MB**，内存里点积就够。零基础设施、完全确定性，而且**时点过滤可以在点积之前用 pandas mask 完成**——这让时点正确性的单测能测真实行为，而不是测一个 mock 过的 Chroma `where` 子句。docker-compose 里的 ChromaDB 留给后面 api-service。

（注意开发机只有 15 GB RAM，8.3 GB 的 clean Parquet 绝不能整目录一次读进来，见 S4。）

### E. 代码位置：新建 `src/rag-baseline/`

独立 uv 服务，布局照抄 `src/data-collector/`。baseline 是**用完要扔的对照组**，单独一个目录，等 Jev 主系统落地时整目录删掉。

---

## 受控词表

repo 里原本**没有任何受控词表**。下面这版落在 `src/rag-baseline/src/trade_risk_baseline/vocab.py`，作为 **Pydantic schema 和 Gemini `response_schema` 的唯一来源**（一处定义两处使用，不会漂移）。

### 工具类型：照搬 GTA 的七大族（已核实）

从 GTA `globaltradealert.org/coverage` 页面抓到的原文分族：

```python
INSTRUMENT_GROUP = [
    "import_barrier",            # GTA "Import barriers"：关税、TRQ、进口配额/禁令/许可、最低进口价、进口环节税、口岸限制
    "export_barrier",            # GTA "Export barriers"：出口税、出口禁令/配额/许可、出口管制
    "trade_defence",             # GTA "Trade defence"：反倾销、反补贴、保障措施
    "subsidy",                   # GTA "Subsidies"
    "localisation_requirement",  # GTA "Localisation requirements"：本地含量、采购本地化
    "fdi_restriction",           # GTA "FDI restrictions"
    "export_promotion",          # GTA "Export promotion"
    "sps_tbt",                   # GTA 明确不收录，日后只能用 ePing 结算
    "other",
    "unknown",
]
```

GTA 原话：*"Instruments follow UNCTAD's MAST classification for non-tariff measures wherever it applies. Tariffs, foreign direct investment and labour migration sit outside that classification and carry GTA's own groupings."* 细到 instrument 级的完整取值表在 GTA 的 PDF 里（`GTA+intervention+types.pdf`），未抓取（跨域托管）。**这七族是占位，日后换成完整 instrument 列表时映射是一对多，不会推翻 schema。**

### 方向：GTA 的 Direction of change（已核实）

```python
DIRECTION = ["restrictive", "liberalising"]
```

GTA 原话：*"Green records group as liberalising. Amber and red group as restrictive."* 结算时 GTA 的红/黄 → `restrictive`，绿 → `liberalising`，一一对得上，不需要中间档。

### 阶段：4 档

```python
STAGE = ["rumor", "proposal", "passed", "in_force"]
```

> 两点要知道：(1) 没有 `unknown`，模型在证据不足时会被迫选一档，这会把噪声压进 stage 字段——见开放问题 1。(2) GTA 明确不收录 *"Announcements without a credible path to implementation"* 和 *"draft regulations still subject to approval"*，所以 `rumor` / 多数 `proposal` 阶段的 alert 日后在 GTA 里**根本查不到对应条目**。这不影响 8 周概率的结算（结算问的是“有没有在 8 周内生效”），但“GTA 里没有”≠“预测错了”，这条要写进结算逻辑。

### 实施方：ISO 代码 + EU

```python
IMPLEMENTER = ["US", "EU", "GB", "JP", "AU", "CN", "CA", "IN", "MX", "BR", "RU", "KR", "TR", "other", "unknown"]
```

ISO 3166-1 **alpha-2**，加 `EU` 作为独立取值（EU 不是 ISO 国家，这是刻意的例外）。

> GTA 的实施方用 **ISO-3**（原文：*"The implementing jurisdiction, by name and ISO-3 code."*）。所以 `vocab.py` 带一个 `ISO2_TO_ISO3` 辅助映射，**只在结算时用**，不进 schema——一个字段一个事实，不存两份。

### 严重度

```python
SEVERITY = ["low", "medium", "high"]
```

### FIPS ↔ ISO 映射（必须有单测）

`CLAUDE.md` 的 GDELT 那行已改为：

```
- GDELT GKG 2.0: the news signal. Location country codes are FIPS 10-4, not ISO:
  UK = United Kingdom, JA = Japan, AS = Australia, AU = Austria, GB = Gabon.
  Alert fields use ISO codes.
```

实测佐证：样本里 **`GB` 出现 0 次**，英国全部挂在 `UK` 下（`UK` 1,800+ 次命中：`United Kingdom` / `London` / `Glasgow` / `Aberdeenshire` …）。其余已逐一实测确认：`JA`=Japan、`AS`=Australia、`AU`=Austria、`CH`=China、`GM`=Germany、`FR`=France、`IT`=Italy、`SP`=Spain、`NL`=Netherlands、`EI`=Ireland。

代码里默认市场的 `GB` 一并改成 `UK`（**仅限 GKG location 过滤侧**；alert 侧的 `GB` 是 ISO 的英国，是对的——两者同形不同义，正是必须测的点）。

```python
FIPS_TO_ISO2 = {"UK": "GB", "JA": "JP", "AS": "AU", "AU": "AT", "CH": "CN", "GB": "GA", ...}
EU_MEMBER_FIPS = {"AU","BE","BU","HR","CY","EZ","DA","EN","FI","FR","GM","GR","HU","EI",
                  "IT","LG","LH","LU","MT","NL","PL","PO","RO","LO","SI","SP","SW"}   # 27 个
# 默认市场 US/EU/GB/JP/AU(ISO) → GKG 过滤用的 FIPS 集合
MARKET_FIPS = {"US"} | EU_MEMBER_FIPS | {"UK", "JA", "AS"}
```

**单测（`tests/test_vocab.py`）**：

- `FIPS_TO_ISO2["UK"] == "GB"`、`["AS"] == "AU"`、`["AU"] == "AT"`、`["JA"] == "JP"`、`["CH"] == "CN"`、`["GB"] == "GA"`
- 反向：`ISO2_TO_FIPS["GB"] == "UK"`、`["AU"] == "AS"`、`["CH"] == "SZ"`（ISO 的 CH 是瑞士，FIPS 的 CH 是中国——两边都要锁死）
- 双向映射单射，互为逆
- `len(EU_MEMBER_FIPS) == 27` 且映射到 27 个不同 ISO 码
- **`"GB" not in MARKET_FIPS`**（专门防回归：按旧 `CLAUDE.md` 写会把加蓬当英国）

---

## 输出 schema

`schema.py`（Pydantic v2），既是 Gemini 的 `response_schema`，也是落盘格式。

```python
class Citation(BaseModel):
    gkg_record_id: str        # GKGRECORDID，如 "20261017183000-15"
    url: str                  # DocumentIdentifier
    source: str               # SourceCommonName
    available_at: datetime    # = crawl_time，该记录在 GDELT 上可见的时刻
    text_source: Literal["full_text", "gkg_card"]

class Alert(BaseModel):
    alert_id: str                      # 见下
    as_of: date
    horizon_end: date                  # as_of + 56 天，结算边界
    run_index: int                     # 1..3，第几次重复

    implementer: Implementer           # ISO alpha-2 + EU
    affected_markets: list[Implementer]
    instrument_group: InstrumentGroup  # GTA 七大族
    direction: Direction               # restrictive / liberalising
    stage: Stage                       # rumor / proposal / passed / in_force

    product_text: str                        # 自由文本，如 "steel and aluminium derivatives"
    hs_codes: list[str]                      # HS-2 或 HS-4，可多个；正则 ^\d{2}(\d{2})?$
    product_scope: Literal["specific", "all_products"]

    severity: Severity                 # low / medium / high
    measure_summary: str               # ≤ 200 字符
    expected_effective_date: date | None
    prob_in_force_within_8w: float     # [0, 1]
    probability_rationale: str         # ≤ 300 字符，必须引用具体证据
    already_in_force_at_issue: bool    # 对应 CLAUDE.md 的校准排除规则
    citations: list[Citation]          # 至少 1 条
```

**`alert_id` 的构造**（关键，决定 3 次重复能不能对齐）：

```python
alert_id = sha1(f"{as_of}|{implementer}|{instrument_group}|{direction}|"
                f"{','.join(sorted(hs_codes))}|{product_scope}").hexdigest()[:16]
```

**刻意不含 `measure_summary`**——三次重复的措辞必然不同，含进去就永远对不齐。代价是同一实施方的两条不同措施若 instrument + HS 全同会撞 id，baseline 阶段接受，见开放问题 5。

**HS 前缀匹配为什么成立**：GTA 原文 *"Products at the six-digit Harmonised System level"*。HS-2 / HS-4 都是 HS-6 的前缀，所以 `gta_hs6.startswith(pred_hs)` 直接可用，不需要映射表。

**为什么用 Pydantic 而不是 `.json` schema 文件**：`.gitignore` 里有 `*.json`（只放行 `package*.json` / `tsconfig.json`），schema 文件会被静默忽略。而且 google-genai SDK 直接吃 Pydantic model 当 `response_schema`。

---

## 实施步骤与验收标准

### S0 建 `docs/`，落盘本计划，修 `CLAUDE.md`

**验收**：`docs/tasks/01-rag-llm-baseline.md` 存在；`CLAUDE.md` 的 GDELT 那行已换。

### S1 回填 14 天 GKG（复用现有 collector，不改一行代码）

```bash
cd src/data-collector
export COLLECTOR_DATA_DIR=~/projects/data/trade-risk
for d in 04 05 06 07 08 09 10 11 12 13 14 15 16 17; do
  uv run collect --backfill 202610${d}000000 202610${d}234500
done
```

**验收**：`$COLLECTOR_DATA_DIR/clean/gkg/` 下 1,344 个 Parquet；`runs.jsonl` 里 `status=error` 为 0；`missing` 全部列出（GDELT 偶有缺批，正常，但要记下来）。

### S2 搭 `src/rag-baseline/` 骨架

依赖：`google-genai`、`pydantic`、`python-dotenv`、`sentence-transformers`、`pandas`、`pyarrow`、`numpy`、`httpx`、`trafilatura`；dev: `pytest`。

`config.py` 沿用 collector 的风格——**模块级常量 + `os.environ`**，不引 pydantic-settings，这样测试能照 collector 的方式 `monkeypatch.setattr(config, ...)`。

**验收**：`uv sync && uv run pytest` 通过；`uv run baseline --help` 可用；`uv run baseline doctor` 打印 embedding 设备和 `torch.cuda.get_arch_list()`。

### S3 `vocab.py` + `schema.py`

**验收**：上面列的 FIPS/ISO 单测全绿；越界值（`instrument_group="tariff"`）抛 `ValidationError`；`hs_codes` 校验 —— `"72"` 通过、`"7208"` 通过、`"720851"` 拒绝、`"7"` 拒绝、`"ab"` 拒绝。

### S4 `corpus.py`：过滤、去重、造卡片

**按天逐日读** `clean/gkg/`，**带 `columns=[...]` 投影**——8.3 GB 对 15 GB 内存来说，整目录读必炸。

过滤 = 贸易政策主题集合 ∩ `MARKET_FIPS` location。去重：`normalize(title) + 日期`（实测 7,555 行里只有 5,290 个唯一标题，约 30% 是转载）。输出 `data/baseline/candidates.parquet`。

**验收**：行数落在 20k–60k（实测外推 ≈ 42k，去重后 ≈ 30k）；峰值内存 < 4 GB；随机抽 30 条标题人工看，贸易政策相关度 ≥ 60%；`GKGRECORDID` 唯一。

### S5 `pit.py`：时点过滤（重点）

**规则**：`available_at = crawl_time`（实测 `batch_ts == DATE` 在 **100%** 的行上成立，所以可见时刻无歧义）。给定 as-of `t`：

```
t - lookback_days ≤ available_at < t        # 上界严格小于
```

**绝不能用 `pub_time` 做切分**，这是实测结论：

- **3.07%** 的行 `pub_time` 晚于 `crawl_time`（元数据标了未来时间，最多超前 5 小时）
- **1.42%** 的行 `pub_time` 比 `crawl_time` 早 7 天以上，最极端的早 34 年（垃圾元数据）
- `pub_time` 本身 **45.6% 为空**

`pub_time` 只用于展示（空则回落 `crawl_time`）。

**单元测试（`tests/test_pit.py`）**：

1. 边界：`available_at == t` 排除，`t - 1s` 包含
2. **泄漏**：`pub_time < t` 但 `crawl_time ≥ t` → 必须排除
3. 未来标注：`crawl_time < t` 但 `pub_time > t` → 必须包含（可见性说了算）并打 flag
4. 下界 `t - lookback_days` 闭区间
5. 时区：裸日期串 `"2026-10-18"` 按 UTC 00:00:00 解释；传入别的时区的 aware datetime 能正确换算
6. 空结果不抛异常
7. 不变量：对一组 as-of，`max(available_at) < t` 恒成立
8. **端到端**：`retrieve.search(query, as_of=t)` 返回的 ID 中没有任何一条 `available_at ≥ t`

第 8 条是真正防泄漏的那条——过滤必须发生在 `search()` **内部**，不能靠调用方自觉。前 7 条测 helper，第 8 条测它**确实被用上了**。

**验收**：8 条全绿；`search()` 的 `as_of` 是**必填位置参数、无默认值**。

### S6 `embed.py`：本地建索引

`sentence-transformers` 加载 `config.EMBED_MODEL`（默认 `BAAI/bge-small-en-v1.5`，revision pin 死），`normalize_embeddings=True`，批大小 64，device 取 `config.EMBED_DEVICE`（`auto`）。**query 侧加 bge 前缀，document 侧不加。** 缓存 `data/baseline/index.parquet`（`GKGRECORDID` + `available_at` + `vector`），断点续跑。

**验收**：行数 == candidates 行数；`np.linalg.norm(v)` 全部 ≈ 1.0（单测断言 `abs(norm-1) < 1e-5`）；3 万条 CPU 上 < 15 分钟；重跑不重复计算；`doctor` 报告的维度与 `.env` 里 `EMBEDDING_DIMENSION` 一致。

### S7 `retrieve.py`：时点感知检索

`STANDING_QUERIES`（20 条，market × instrument_group 交叉，放 `config.py`，随 `prompt_version` 一起版本化）→ 加 bge query 前缀编码 → **先 PIT mask，后点积** → top-K=40 → 按 URL 去重 → ≤24 条。

**验收**：S5 第 8 条通过；同 query 同 as-of 跑两次结果逐位相同（本地 embedding，必须完全确定）。

### S8 `fulltext.py`：top-K 延迟抓取

`httpx` + `trafilatura`，10s 超时、并发 3、不重试、缓存 `data/baseline/fulltext/{sha1(url)}.txt`、正文截断 4000 字符。

**验收**：50 URL smoke test 成功率 ≥ 50%（否则按决策 A 砍掉本模块）；每条 citation 的 `text_source` 如实反映实际用了哪个。

### S9 `generate.py`：Gemini 结构化调用

```python
client.models.generate_content(
    model=config.GEN_MODEL,                      # "gemini-3.8-flash"
    contents=prompt,
    config=types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=AlertBatch,
        temperature=config.TEMPERATURE,          # 默认 0
    ),
)
```

20 条 query × `--repeats 3`，429 指数退避，`--sleep` 控制调用间隔。prompt 要求：每条 alert 至少 1 条 citation，`gkg_record_id` **只能取自本次提供的检索结果**；判断不出就返回空列表而不是编。

**验收**：返回对象过 Pydantic 校验；**引用核验——每个 `gkg_record_id` 必须在该次检索结果集合内，不在就丢弃该 alert 并计数**（防幻觉硬闸）；60 次调用无需人工干预跑完；free tier 限流被退避吸收。

### S10 `trace.py`：调用轨迹 JSONL

`data/baseline/traces/{as_of}.jsonl`，一次 LLM 调用一行：`call_id`、`ts`、`as_of`、`lookback_days`、`query_id`、**`run_index`**、`prompt_version`、`model`、**`model_version`**（取 `response.model_version`，不是配置里那个字符串）、`embed_model` + `embed_revision`、`temperature`、`retrieved`（`[{gkg_record_id, score, available_at, text_source}]`）、`prompt`（全文）、`raw_output`、`parsed_alerts`、`dropped_alerts`（引用核验没过的）、`usage`、`latency_ms`、`error`。

**验收**：LLM 调用次数 == JSONL 行数 == 60；每行能 `json.loads`；`model_version` 非空；任挑一行，`retrieved` 里 ID 全部满足 `available_at < as_of`。

### S11 `cli.py`

```bash
uv run baseline doctor
uv run baseline build-corpus
uv run baseline build-index
uv run baseline run --as-of 2026-10-18 --lookback-days 14 --repeats 3
uv run baseline stability --as-of 2026-10-18
uv run baseline audit --as-of 2026-10-18
uv run baseline spotcheck --as-of 2026-10-18 --n 10
```

**验收**：全部跑通；产出 `data/baseline/alerts/2026-10-18/run{1,2,3}.json`；退出码语义照抄 collector（有 error → 1，参数错 → 2）。

### S12 稳定性报告

`stability` 按 `alert_id` 跨 3 次 run 对齐，输出 `stability_{as_of}.md`：每个 alert_id 出现在几次 run 里、`prob_in_force_within_8w` 的均值与标准差、字段级分歧（同一 id 的 stage/direction 是否三次一致）。

**验收**：报告生成；**只报告不设闸**。判读参考：若超过一半的 alert_id 只在 1/3 次 run 里出现，说明检索或 prompt 太不稳，不值得往上搭东西。

### S13 人工抽查（**不是 evaluation**）

`spotcheck` 从 run1 随机抽 N=10 条 alert，生成 `data/baseline/spotcheck_{as_of}.md`。每条包含 alert 的可读渲染 + 每条引用的（标题、来源、`available_at`、URL、**实际进了 prompt 的那段 400 字符摘录**）+ 三个勾选框：

- [ ] 引用真实存在，且 `available_at` 早于 as-of
- [ ] 引用确实在讲这条措施（不是蹭主题词）
- [ ] 8 周概率与引文内容一致，没有明显离谱

底部统计三项各自通过数。**没有 ground truth，不算命中率、不算 Brier**——只回答“预测有没有新闻依据”。

**验收**：markdown 能直接读完，不用开第二个文件对照；结论写回本文档末尾的小结。

---

## 复用现有 collector：能用什么、缺什么

**直接复用，不改一行**：`gdelt.parse_ts/prev_ts/fetch_gkg`（时间戳校验 + 404/5xx 重试）、`cli.backfill_range`、`cli.collect` 的幂等逻辑（`storage.clean_exists()` 判存在即跳过，backfill 可随意中断重跑）、`storage` 的本地/GCS 双写、`parse.parse_gkg`。

**缺口（本计划不补，但要知道）**：

| 缺口 | 影响 | 对策 |
|---|---|---|
| 没有 `--day YYYYMMDD` | 必须传 14 位网格时间戳 | S1 用 shell 循环，14 行 |
| `run_batches` 完全串行无并发 | 1,344 批 ≈ 1.5–2.5 h | 接受；幂等保证可分段 |
| `clean/gkg/` 平铺无 `date=` 分区 | 整目录读 8.3 GB，15 GB 内存下必 OOM | S4 按天读 + 列投影 |
| 只抓英文 feed | `{ts}.translation.gkg.csv.zip` 从没下过，非英文新闻全缺 | 接受，见开放问题 4 |
| Cloud Run Job `--task-timeout=10m` | 回填不可能在 Cloud Run 跑完 | S1 本地跑 |
| `runs.jsonl` 只写本地盘 | 已知，collector README 有记录 | 不影响本阶段 |
| 没有 `tests/test_parse.py` | collector README 自标的 TODO | 不在本计划范围 |

**两个会咬人的坑**：

1. `config.DATA_DIR` 在 import 时按**当前工作目录**解析（默认相对路径 `"data"`），所以 `COLLECTOR_DATA_DIR` 必须绝对路径。
2. `.gitignore` 里 `data/` 和 `*.json` 都被忽略——traces/alerts 不进版本库（这是对的），但想提交脱敏样例要放 `docs/` 下并用 `.jsonl` / `.md` 后缀。

---

## 端到端验证

```bash
# 1. 环境自检（先确认 embedding 设备，别等建索引时才发现 torch 装错）
cd src/rag-baseline && uv run baseline doctor

# 2. 单元测试（核心是 PIT 的 8 条 + FIPS/ISO 映射）
uv run pytest -v
cd ../data-collector && uv run pytest        # 确认没碰坏 collector：应 33 passed, 1 skipped

# 3. 不花钱的冒烟（mock 掉 genai client，跑通全链路）
cd ../rag-baseline && uv run pytest tests/test_pipeline_smoke.py

# 4. 真实小样本：先只跑 1 条 query、1 次重复，确认 trace 格式
uv run baseline run --as-of 2026-10-18 --queries 1 --repeats 1

# 5. 全量
uv run baseline run --as-of 2026-10-18 --lookback-days 14 --repeats 3

# 6. 泄漏复核（独立于单测的事后检查）
uv run baseline audit --as-of 2026-10-18      # 扫 trace，任何 available_at >= as_of 就非零退出

# 7. 稳定性 + 人工抽查
uv run baseline stability --as-of 2026-10-18
uv run baseline spotcheck --as-of 2026-10-18 --n 10
```

第 6 步刻意和单测分开：单测防代码写错，audit 防**配置写错**（as-of 传成字符串没解析、时区弄反、lookback 算成负数）。

---

## 需要手动完成的操作

1. **`.env` 放 `GEMINI_API_KEY`**。顺手往 `.env.example` 补一行占位——现在那文件完全没有 Gemini 相关项。
   SDK 会自动读 `GEMINI_API_KEY` **或** `GOOGLE_API_KEY`，**两个都设时 `GOOGLE_API_KEY` 优先**，所以别同时设。
2. ~~**改 `.env.example` 的 embedding 两行**~~ —— 合进 `milestone2` 后作废。`EMBEDDING_MODEL` 归 data-processor
   （fastembed/ONNX，`all-MiniLM-L6-v2`）。baseline 改读 `BASELINE_EMBEDDING_MODEL` / `BASELINE_EMBEDDING_DIMENSION`
   / `BASELINE_EMBED_DEVICE`，默认值不变，不设就是 `BAAI/bge-small-en-v1.5`。
3. **跑 S1 的回填**（1.5–2.5 小时，中断安全，可分几次）。
4. **装 torch 后立刻验一次**：`python -c "import torch; print(torch.cuda.is_available(), torch.cuda.get_arch_list())"`。没有 `sm_120` 就把 `BASELINE_EMBED_DEVICE=cpu` 写死，别在这上面耗时间。
5. **review 受控词表**——尤其是 `STAGE` 只有 4 档没有 `unknown`（开放问题 1）和 `IMPLEMENTER` 的取值范围。枚举值一旦进了 schema 和 prompt，改动成本就上去了。
6. **S13 的人工抽查本身**——10 条 alert × 3 个勾选框。
7. **（可选）抓 GTA 的两份 PDF**：`GTA+intervention+types.pdf` 和 `GTA+handbook.pdf`（链接在 `globaltradealert.org/methodology`，托管在 S3 跨域）。有了它们就能把七大族展开成完整 instrument 列表，顺便拿到 GTA 的状态字段取值。

---

## 开放问题

1. **`STAGE` 没有 `unknown`**。4 档是封闭的，模型在证据不足时会被迫硬选一档——噪声会进 stage 字段，而 stage 又是 8 周概率的主要依据之一。要不要加第 5 档 `unknown`？（上个项目的约定是“**缺失 ≠ 否**，用三态不用布尔”，这里同理。）
2. **工具类型只有七大族**，是占位。GTA 细到 instrument 级的完整列表在跨域 PDF 里没抓到。换成完整列表时映射是一对多、不推翻 schema，但 prompt 和抽查标准要重做一遍。什么时候换？
3. **`sps_tbt` 永远结算不了**：GTA 明确不收录 SPS/TBT（也不收 UNSC 制裁、CITES、谈判承诺、全经济体措施、金额 < 1000 万美元的资助）。`CLAUDE.md` 说 ePing 补这块。baseline 要不要干脆不产 `sps_tbt` 的 alert？另外——**实测 `SANCTIONS` 是 GKG 样本里最高频的贸易类主题（247 次命中）**，而 UNSC 制裁不在 GTA 里，这会系统性地制造“查不到对应条目”的 alert。
4. **只有英文 feed**。中文/日文/德文来源的措施消息系统性缺失，对 EU/JP 市场的召回影响多大，目前没有量化。collector 补 `.translation.` feed 不难，但是另一个工作量。
5. **`alert_id` 可能撞**：同一实施方、同一 instrument_group、同一 HS 集合的两条不同措施会得到同一个 id，3 次重复对齐时会被错误合并。baseline 阶段接受，但如果抽查时发现撞得厉害，就得加 `expected_effective_date` 进 hash。
6. **`IMPLEMENTER` 是封闭枚举**（13 个值 + other/unknown）。用 alpha-2 是按“Alert fields use ISO codes”的措辞定的；GTA 那边是 ISO-3，所以 `vocab.py` 带一个结算用的 `ISO2_TO_ISO3`。要不要干脆直接存 ISO-3 省掉这层转换？
7. **20 条 standing query 决定召回上限**——query 没覆盖到的措施类型，baseline 永远看不见。要不要加一条无差别“兜底 query”？
8. **全文抓取的 PIT 不纯**（决策 A 末尾）：抓到的是今天的正文不是 t 时刻的。能接受，还是宁可全程只用卡片换严格时点正确？
9. **`temperature=0` 下跑 3 次**，若三次完全一致，稳定性报告就只证明了“可复现”而没测出“稳健性”。要不要补一轮 `temperature=0.7`？（再 60 次调用，free tier 够。）
10. **是否要 `gemini-4-argon` 对照**：官方 models 页上唯一标 Stable 的旗舰推理模型，跑一轮 20 次调用就能回答“换更强的模型会不会改变结论”。free tier 是否可用未核实。

---

## 本次不做

- 任何 evaluation / 命中率 / Brier / ECE（GTA 标签还没有）
- 事件聚合、先验、logistic 校准层（这些正是 baseline 要衬托的东西）
- 用户画像排序、建议动作库、周报渲染
- 把 baseline 接进 api-service / ChromaDB / Postgres
- 改 collector 的任何代码
- 09-18 → 10-04 那半个月的回填（随时可补，幂等；补完只需重跑 S4–S7）
- 多个截至日（当前只跑 2026-10-18；`--as-of` 已参数化，加一个就是再跑一遍）

---

# 执行记录（2026-10-18）

S0–S8、S10–S13 已完成并验证；**S9（真实 Gemini 调用）被账户额度阻塞**，见下。

## 实测结果 vs 计划估算

| 项 | 计划估算 | 实测 | 说明 |
|---|---|---|---|
| 回填耗时 | 1.5–2.5 小时 | **8 分钟** | 每批次约 0.25s，不是估的 3–6s。估算错得离谱，但方向无害 |
| 回填结果 | 1,344 批 | 1,344 批，**全部 `ok`**，0 missing / 0 error | 5.4 GB raw + 7.2 GB clean |
| GKG 原始行数 | ~60k/天 | **~95k/天**（14 天共 1,334,136 行） | |
| 候选语料 | 20k–60k | **7,206**（过滤后 36,111 → 收紧后 → 去重） | 验收标准本身写错了，见下 |
| 建索引 | CPU < 15 分钟 | **GPU 25 秒** | torch 2.14.1+cu130 自带 `sm_120`，Blackwell 开箱即用，没踩到坑 |
| 全文抓取成功率 | ≥ 50% | **92%（46/50）**，13 秒 | 远超阈值，抓取模块保留 |
| 单元测试 | 8 条 PIT | **142 条全绿**（PIT 24 条） | collector 回归仍 33 passed / 1 skipped |

## 两处计划需要修正

### 1. 主题过滤器按真实数据重写了

计划里的 `TRADE_THEMES` 是**猜的**，实测下来 `ECON_TARIFF`、`WTO`、`ECON_CUSTOMS`、`ECON_IMPORT`、`ECON_EXPORT`、`ECON_EMBARGO` 等**在 GKG 里根本不存在**，贡献 0 行。扫了一整天的真实数据（9,355 个不同主题）之后换成了实际存在的名字。

更关键的是：**`SANCTIONS` 单独命中了 17,907 行里的 8,603 行（48%）**，而且基本是地缘政治而非贸易政策——这正是开放问题 3 预判的情况。现在拆成两层：

- `STRONG_TRADE_THEMES`（13 个）：单独即可入选
- `WEAK_TRADE_THEMES`（9 个，含 `SANCTIONS`、`ECON_SUBSIDIES`、`WB_698_TRADE`）：必须有标题关键词佐证

标题关键词表也扩了（`anti-subsidy`、`rules of origin`、`carbon border`、`section 201` 等）。

### 2. 语料验收标准原本就写错了

计划写的是「随机抽 30 条标题人工看，贸易政策相关度 ≥ 60%」。**这个指标选错了对象**——候选池的职责是**召回**，精度是检索层的事。实测：

- 候选池随机 30 条标题的相关度：**约 20–25%**（没达到 60%）
- 但 top-10 检索结果的相关度：**约 85%**

所以正确的验收标准应该是在**检索结果**上测精度，而不是在候选池上。四条 standing query 的 top-10 实测：

| query | top-10 命中示例 |
|---|---|
| `us_tariff` | US lamb imports investigation、Section 301 Tariffs On Thailand、USMCA 关税公告 |
| `us_export_control` | GPU Export Controls、China semiconductor subsidies probe、对墨西哥苹果出口壁垒 |
| `eu_trade_defence` | 欧委会 PVC 反倾销调查、中国对欧反倾销立案、DGTR 五起反倾销 |
| `cn_retaliation` | 欧中混动车进口限制、英国对华二氧化钛反倾销 63.66%、中欧关税磋商 |

**留作后续**：`us_tariff` 的 top-10 里出现了同一标题的两条（跨天的转载）。去重键是 `(标题, 日期)`，跨天不合并，进 prompt 时只按 URL 去重。prompt 里已要求模型合并同一措施的报道，但如果抽查发现重复严重，去重键要改。

## S9 阻塞：Gemini 账户额度耗尽

```
ClientError 402 RESOURCE_EXHAUSTED:
  'Your prepayment credits are depleted. Please go to AI Studio at
   https://ai.studio/projects to manage your project and billing.'
```

已确认是**账户级**而非模型级：

- `gemini-3.8-flash`、`gemini-3.5-flash-lite` 均返回 402
- `gemini-2.5-flash`、`gemini-2.5-flash-lite` 返回 404（"no longer available to new users"）
- `client.models.list()` 能列出 46 个模型，`gemini-3.8-flash` / `gemini-4-argon` 都在列表里——**模型 ID 配置正确，纯粹是没钱**

**这暴露了一个真 bug 并已修复**：402 和 429 都叫 `RESOURCE_EXHAUSTED`，原来的重试判断按字符串匹配，把 402 当成限流重试了 4 次、白等 30 秒。现在按 HTTP 状态码分类：`{408,429,500,502,503,504}` 重试，`{400,401,402,403,404,422}` 立即失败。新增 4 条单测覆盖。

**管线本身在 402 之前全部跑通**：索引加载 7,206 条 → 检索出 24 篇 → 抓到 23 篇正文 → prompt 构建完成 → 调用失败被记进 trace → 进程正常退出，`audit` 报告干净。也就是说**充值之后一条命令即可完成 S9**。

## 恢复运行的方法

1. 去 https://ai.studio/projects 给项目充值（60 次调用的量很小）
2. 然后：

```bash
cd src/rag-baseline
uv run baseline run --as-of 2026-10-18 --lookback-days 14 --repeats 3
uv run baseline audit     --as-of 2026-10-18     # 必须 exit 0
uv run baseline stability --as-of 2026-10-18
uv run baseline spotcheck --as-of 2026-10-18 --n 10
```

`candidates.parquet`、`index.parquet` 和 64 个正文缓存都已就位，不需要重跑 S1/S4/S6。

## 本次实现中的几个决定（计划里没写的）

- **引用只给 record id**：模型返回 `citation_ids`，URL / 来源 / `available_at` 全部由我们从检索集合里回填。模型无法编造 URL，编造的 id 会被 `verify_citations` 整条丢弃并计数。
- **HS 码容错**：模型可能给出 HS-6 或商品名。不合规的码被丢弃而非让整条 alert 失败，被丢的记进 trace 的 `rejected_hs_codes`。
- **`.env` 已改**：`BASELINE_EMBEDDING_MODEL=BAAI/bge-small-en-v1.5`（合进 `milestone2` 时从 `EMBEDDING_MODEL` 改名，
  那个名字已归 data-processor）、新增 `COLLECTOR_DATA_DIR=/home/haolin/projects/data/trade-risk`。`.env.example` 同步，并补了 `GEMINI_API_KEY` 占位。
- **`CLAUDE.md:8` 一并改了**：原本 `Markets: US, EU, GB, JA, AS` 在 ISO / FIPS 两种标准下都不自洽，现在写成 `US, EU, GB, JP, AU (ISO, as used in alert fields)` 并列出对应的 GKG location 码。

---

# 首次真实运行结果（2026-10-18，as-of 2026-10-18）

充值后重跑。按要求**只跑了 1 轮**（repeats 2–3 已取消），所以 `stability` 这次无意义——它需要多轮才能算一致性。

## 运行指标

| 项 | 值 |
|---|---|
| 调用 | 20 次（20 条 query × 1 轮） |
| 产出 alert | **25 条** |
| 错误 | **0** |
| 引用核验丢弃 | **0** |
| HS 码被拒 | 0 |
| token 合计 | 437,319（含思考 token，约占 40%） |
| 单次延迟中位数 | 24 秒 |
| 进 prompt 的文档 | 480 篇，其中 **459 篇（96%）带正文** |
| `baseline audit` | **clean，无时点泄漏** |

## 分布

```
implementer       GB 7, EU 6, US 5, AU 3, JP 2, CN 1, IN 1
instrument_group  trade_defence 11, import_barrier 9, sps_tbt 3, export_barrier 1, export_promotion 1
direction         restrictive 22, liberalising 3
stage             in_force 14, proposal 6, passed 4, rumor 1
severity          low 18, high 4, medium 3
hs_codes 非空     0 / 25
already_in_force  14 / 25
```

## 四个实质发现

### 1. HS 码一条都没产出（0/25）—— 开放问题 3 有答案了

模型从新闻里**完全提取不出 HS 编码**。这不是 prompt 调一调能解决的：新闻就是不写编码。`product_text` 工作正常（"rutile titanium dioxide"、"steel and aluminium"），所以结算时得靠商品名而不是 HS 前缀匹配，或者在这一层之后加商品名→HS 的映射。计划里「不建映射表」的决定需要重新考虑。

### 2. `alert_id` 碰撞严重（已修）—— 开放问题 5 的触发条件达成

HS 码恒为空，id 退化成 `(as_of, implementer, instrument_group, direction, product_scope)`，**25 条 alert 只有 14 个不同 id**，其中一个 id 同时覆盖了 5 条毫不相干的英国措施（二氧化钛反倾销、对华电车关税传闻、印尼钢铁关税）。

已按计划预案修复：id 加入 `expected_effective_date` 和 `product_text` 的归一化词干（取前 4 个去停用词的排序词，对改写稳健）。修复后 **25 条 → 23 个不同 id**，剩下的 2 个碰撞是**正确**的——同一条措施被两条不同 query 各召回一次。

### 3. 跨 query 重复：这是 baseline 的固有缺陷，不是 bug

英国二氧化钛反倾销被 `gb_tariff` 和 `gb_trade_defence` 各报一次，**概率还不一样（0.25 vs 0.35）**；英国印尼钢铁关税被 `gb_tariff` 和 `steel_aluminium` 各报一次。

**不打算修**。`CLAUDE.md` 写明 baseline「No event aggregation」，这正是主系统第 3 步（把报道聚合成事件）要解决的问题。把它藏起来就失去了对照组的意义——这是衡量「事件聚合值多少」的直接证据。

### 4. 56% 的 alert 是已生效措施，不是预测

14/25 已经 `in_force`（`already_in_force_at_issue=True`，概率 0.95–1.00）。真正有预测价值的只有 **11 条**，而这 11 条的概率分布是合理分层的、理由也扎实：

| 概率 | 措施 | 理由（模型给的） |
|---|---|---|
| 0.95 | 印度–新西兰 FTA 10/20 生效 | 已批准，生效日明确 |
| 0.45 | 欧盟限制中国混动车进口 35 万辆 | 生效日报道互相矛盾 |
| 0.35 | 英国 TRA 对华二氧化钛反倾销 63.66% | 咨询期 10/26 截止，之后还要终裁 |
| 0.20 | 澳洲钢铁反倾销初裁 70% | 只是初步建议，还要终审+批准 |
| 0.10 | 中国对欧对硝基甲苯反倾销立案 | 10 月初立案，程序通常要数月 |
| 0.01 | 欧委会 PVC 反倾销立案 | 欧盟反倾销调查通常 7–8 个月 |
| 0.00 | 欧盟 CSDDD | 2029 年才适用，远超 8 周窗口 |

这个分层说明模型**确实在读程序性事实而不是瞎猜**——这是本阶段最想验证的东西。

## 另外两个待办

- **`severity` 看起来没在工作**：18/25 判为 `low`，但其中包含多条 50% 关税。要么 prompt 里的定义不够具体，要么这个字段对 baseline 没用。
- **3 条 `sps_tbt`**（CBAM、EUDR、CSDDD）日后无法用 GTA 结算，开放问题 3 已预判。其中 CSDDD 生效日是 2029 年，严格说不该算「预警」。

## 本轮修掉的两个 bug

1. **spot-check 摘录为空**：prompt 模板里 `DOCUMENTS\n{documents}` 只隔一个换行，而解析器按空行切块，导致**每个 prompt 的第一篇文档永远解析不出来**；文章正文自带空行也会把块切碎。改成按行首 `[<14位id>-<n>]` 正则定位。修复后空摘录 0 条、有效摘录 26 条。
2. **`alert_id` 过粗**（见上）。

单测从 142 增至 **148 条全绿**，两个 bug 各有回归测试。

## 重跑多轮的方法

```bash
uv run baseline run --as-of 2026-10-18 --lookback-days 14 --repeats 3
uv run baseline stability --as-of 2026-10-18
```

注意 `traces/2026-10-18.jsonl` 是追加写的，重跑前若想要干净的 trace 需先删除。
