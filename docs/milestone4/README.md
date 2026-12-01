# Milestone 4 计划：把 15 分钟的新闻流接到页面上

2026-11-28。这份计划覆盖两件事：让 GDELT 每 15 分钟的新批次在几分钟内出现在 app 里；把整套东西部署到 Kubernetes。
计划的取舍背景在 [docs/ambition/PLAN.md](../ambition/PLAN.md) 开头的状态表。

## Status in English (2026-11-30)

The course's Milestone 4 requirements (<https://harvard-iacs.github.io/2026-AC215/milestone4/>), where each one is
met, and its state. The rest of this page is the team's working plan, in Chinese.

| Requirement | Where | State |
|---|---|---|
| Design document: wireframes and user flows, solution and technical architecture, data flow, sequence diagram, API contract, code organization | [design.md](design.md) | Done |
| One command starts the app, no manual configuration, local addresses documented | Root [README](../../README.md): `make app`; web app on :3000, API on :8000 | Done; also checked on a machine without credentials |
| Frontend containerized; loading, error and empty states; end-to-end screenshots | `src/frontend-app`, [screenshots/](screenshots/) | Done |
| CI: build, lint and test on every push and pull request | [ci.yml](../../.github/workflows/ci.yml) | Done; green on every merge into `milestone4` |
| Unit, integration and system tests; coverage of at least 50%, reported in CI | [testing.md](testing.md) | Done; lowest Python service 65% (model-training), API 93% |
| Test documentation: tools and how to run the tests locally | [testing.md](testing.md) | Done |
| TF presentation (15 minutes, slides) | [ms4-deck.html](ms4-deck.html) | Draft |

## Milestone 4 交付清单（截止 12/1 晚 10 点美东，提交 `milestone4` 分支的 commit hash）

课程原文：<https://harvard-iacs.github.io/2026-AC215/milestone4/>。Kubernetes 和云端部署属于 Milestone 5。

| 要求 | 在哪 | 状态 |
|---|---|---|
| 设计文档：线框图和用户流程、方案架构、技术架构、数据流图、时序图、API 约定、代码组织 | [design.md](design.md) | 完成 |
| 一条命令启动，无需手动配置，本地地址写明 | 根 [README](../../README.md)：`make app`，3000 和 8000 | 完成；无凭证的机器上也验证过 |
| 前端容器化，加载、出错、空状态，端到端截图 | `src/frontend-app`，[screenshots/](screenshots/) | 完成 |
| CI：每次 push 构建、lint、测试 | `.github/workflows/ci.yml` | 完成；合进 `milestone4` 的每次都通过 |
| 单元、集成、系统测试；覆盖率 ≥ 50% 且在 CI 里报告 | 同上；10 个 Python 服务最低 65%（model-training） | 完成 |
| 测试文档 | [testing.md](testing.md) | 完成 |
| TF 展示（15 分钟，带幻灯片） | [ms4-deck.html](ms4-deck.html)，11 页，英文 | 初稿 |

还要做的：全组过一遍幻灯片和仓库（TF 会向每个人提问所有部分）。PR #27 已合并。

## 进度（2026-11-28）

| 阶段 | 状态 | 证据 |
|---|---|---|
| 0. 基线 | **完成** | Docker 里 `docker compose --profile app up --build` 起前后端；截图 [brief-seed.png](screenshots/brief-seed.png) |
| 1. 本地 live 处理 | **完成** | `processor live`；8 个真实批次用真实的 Jev 和 Gemini 跑通，每批 7.5–10.3 秒，按在线标价共 $0.72 |
| 2. API 读活数据 | **完成** | 同一个 API 进程，放入第 8 批后 3 秒内 `/v2/stories` 从 79 条变成 81 条；新增 `/v2/live` |
| 3. 页面 | **完成** | `make live` 的三个容器里：`processor-live` 自己发现新批次并处理，页面经 nginx 拿到更新。Playwright 端到端检查（`npm run e2e`）通过，截图 [news-live.png](screenshots/news-live.png)、[brief-live.png](screenshots/brief-live.png)、[news-phone.png](screenshots/news-phone.png) |
| 4–6 | 未开始 | |

截图说明：`*-live.png` 用的是重放数据，即 2026-09-01 头两小时的 8 个真实批次，时间戳挪到了周一（8 月 31 日）以便从一周的开头跑起，
所以页面上显示 "Behind … 89 days ago"，这是如实显示。`*-seed.png` 和手机截图是没有 live 数据时的状态（"Not live"）。
用当天的真实批次截图要等 live 处理正式启动。

已修复（2026-11-30）：API 容器被重建而前端容器没有重建时，nginx 还指着旧地址，`/api` 返回 502。现在 nginx 每次请求时
通过容器的 DNS 查 API 的地址（`src/frontend-app/nginx.conf.template`），API 换了地址十秒内就能找到，不用重启前端容器。

实测和原估算的两处出入：

- **花费比估算高。** 实测 8 批（一周最开始的两小时）按在线标价是 $0.72，折合约 $8.7/天、$60/周；原估算是 $27/周。
  一周刚开始时每条报道对这一周都是新的，过 Layer 1 的比例最高，之后几天会低一些，所以 $60 是偏高的估计。
  （11/28 当天先报的 $0.40 和 $33/周用的是 Layer 3 配置里的价格，那是 gemini-3.8-flash 的 batch 价；
  在 Cloud Billing Catalog 上核实后，在线调用是它的两倍：$1.50 / $7.50 每百万 token。配置已改正。）
- **每日上限。** `LIVE_DAY_BUDGET_USD`（默认 $12）：每个付费步骤之前，当天已花的加上这一步预计要花的必须不超过上限，
  否则这次运行在调用之前停下，页面显示落后。换成 `LAYER3_PROFILE=economy`（flash-lite）每次调用约为四分之一的价格。
- **不能从一周中间冷启动。** Layer 1 的定义是"一条报道每周只留一次"，所以处理周三必须先有周一、周二的批次和处理结果。
  要在周中开始，得先补采并处理本周前几天，每天约 $7。从周一开始则没有这个问题。

## 现在的情况（开工之前）

```
已经自动、每 15 分钟                      手动、按整天                         静态文件
GDELT ──> collector ──> GCS clean/gkg    Layer 1 ──> Layer 2 ──> Layer 3      seed/stories.jsonl.gz ──> API ──> 页面
          (Cloud Run Job + Scheduler)    (只在本地 / Docker 跑过)              (9 月 26–27 日两天，11/15 导出)
                        │                    ▲                │                     ▲
                        └──── 没有连接 ───────┘                └──── 手动导出 ────────┘
```

- **采集是活的**：`trade-risk-collector` 每 15 分钟把一个批次写进 `gs://trade-risk-data/clean/gkg/`。
- **处理不是**：三层都只接受完整的 UTC 日（`processor layer1 START END` 要求整天），云上只有一个手动的冒烟任务，
  它只跑 Layer 1 和 Layer 2 的 `--plan`。Layer 2 的 Jev 调用和 Layer 3 从没在云上跑过。
- **页面读的是静态文件**：前端调 `/v2/stories`，API 读提交在仓库里的 974 条报道。前后端是连着的，但数据是两个月前的两天。

所以"每 15 分钟"这个卖点现在在产品里看不到。断点有两个：采集之后没有东西触发处理；处理结果没有路到 API。

## 目标

```
每 15 分钟
GDELT ─> collector ─> GCS clean/gkg ─> live processor ───────────────> GCS live/stories ─> API ─> 页面
                                       Layer 1 → Layer 2 → Layer 3      （只追加新报道）     （每分钟看一次有没有新批次）
                                       只处理这一批的新文章
```

用户看到的：

1. 页面顶部一行：**"最近一批 14:45 UTC，3 分钟前。这一批读了 1,912 篇，留下 9 篇，其中 2 篇和你有关。"**
2. 一个 **"刚刚变了什么"** 列表，按批次倒序：哪条 storyline 新增了报道、哪条的阶段变了、哪条的可能性升了或降了，
   每一条都点得开触发它的那篇报道。
3. 卡片上的内容随批次更新，更新过的卡片有标记。

**做完的标准**：一个批次从 GDELT 发布到它的报道出现在页面上，不超过 10 分钟；连续跑 24 小时不需要人管；
延迟、每批的数量和花费都有记录可查。

## 为什么做得到

三层的逐篇结果本来就有缓存：Layer 2 按文章缓存 Jev 的分数，Layer 3 按文章缓存抓到的正文和 Gemini 的回答。
所以"只处理新文章"不需要改三层的判断逻辑，只需要一个新的入口，允许处理**还没结束的今天**：

- Layer 1 的去重是"本周到目前为止第一次出现"，这个定义对半天的数据同样成立。
- 整天的不可变 run（`runs/<run_id>/` 和 `CURRENT.json`）保持原样。live 路径在同一棵目录里为"今天到目前为止"写 run，
  manifest 标明 `partial` 和截止的批次；当天最后一批跑完得到的就是整天的正式 run。给 API 的结果另写在 `live/` 下。
  （原计划是 live 用完全独立的目录，实做时改了：独立目录意味着缓存也独立，同一篇文章要付两次钱。）

每批的量（按现有配置里的实测数字推算）：约 86 次 Jev 调用，约 10 篇进入 Layer 3（抓正文加一次 Gemini）。
阶段 1 已确认：三层的判断逻辑一行没改，测试证明逐批跑完一天和整天跑一次得到相同的文章、分数、判断和报道，调用次数也相同。

## 分阶段

每个阶段结束时都有一样能演示的东西。前一阶段没达标不进下一阶段。

| 阶段 | 做什么 | 做完的标准 |
|---|---|---|
| **0. 基线** | 启动 Docker，验证 `make app` 在干净环境能起来；记录现在页面的样子 | 一条命令起前后端，截图存档 |
| **1. 本地 live 处理** | processor 加 `live` 入口：给一个批次时间戳，跑 Layer 1→2→3，只调用新文章，结果追加到 `live/stories/<day>.jsonl`，格式和现在的 `stories.jsonl.gz` 每行一致 | 对同一个历史日，逐批跑完 96 批得到的报道集合，和整天跑一次的结果一致（测试）；同一批跑两次不产生新调用（测试） |
| **2. API 读活数据** | `Stories` 从 `live/` 读最近 N 天，发现新批次就重新加载；新增 `/v2/live`：最近一批的时间、数量，以及"刚刚变了什么" | 往目录里放一个新批次的结果，不重启 API，一分钟内 `/v2/stories` 返回新报道 |
| **3. 页面** | 顶部新鲜度一行；"刚刚变了什么"列表；卡片更新标记；页面定时刷新 | 本地端到端：放入一个新批次，页面在不手动刷新的情况下出现变化；Playwright 截图 |
| **4. 上云** | live processor 做成 Cloud Run Job，collector 成功后触发；读写 GCS；API 的 Cloud Run 服务读 `gs://.../live/` | 云上连续 24 小时，每批延迟的中位数和最大值写进本文档 |
| **5. Kubernetes** | API 和前端部署到 GKE（Deployment、Service、Ingress），手动扩缩容演示；合并到默认分支后自动部署 | 公开 URL 能打开；`kubectl scale` 前后的截图；一次合并触发一次部署 |
| **6. MS4 文档** | 设计文档（架构图、数据流图、时序图、API contract）、测试文档、CI 覆盖所有服务、根 README | 课程清单逐项对上 |

阶段 6 的文档会随着 1–5 一起写，不留到最后。

## 花费

按在线标价，实测和推算（2026-11-28 核实价格后更新；最初的估算是 $27/周，用的是 batch 价）：

| 项目 | 数字 | 依据 |
|---|---|---|
| Layer 2（Jev） | 约 $0.8/天 | 每天约 8,300 次调用 × 2,622 token × 团队用量页的单价 |
| Layer 3（Gemini，quality 配置） | 约 $6–8/天 | 8 个真实批次里 Gemini 部分 $0.65，按一周最忙的两小时折算偏高 |
| 合计 | **约 $60/周**，上限 $12/天 | 高于 11/01 批准的 $20/周；11/28 批准的是 $33/周，当时价格报低了 |
| GKE | 待估 | 取决于节点规格，开始前给数字 |

live 处理一旦开着就持续花钱。上云（阶段 4）之前需要确认预算；本地开发只重放已有的历史批次，缓存命中的部分不花钱。

## 风险

- **正文抓取慢或失败。** 抓取有 15 秒超时，约四分之一的文章抓不到正文，这时 Layer 3 只读标题卡片。
  新报道会先以"仅标题"出现，后续批次重试成功后再更新。
- **Jev 或 Gemini 不可用。** 这一批的文章留在队列里，下一批一起处理；页面上的新鲜度那一行会如实显示落后了多久。
- **storyline 聚类是临时规则**（`storylines.py`），偶尔会把同两国之间的不同措施串成一条。PR #24 的聚类模型好了就替换，接口不变。
- **时间。** 课程表里（11/01 抄在 PLAN §9.3）Kubernetes 属于 MS5，MS4 要的是一条命令本地启动、设计文档、CI 和测试文档。
  如果 MS4 的截止日期是 11/30，阶段 0–3 加阶段 6 是 MS4 的最小集合，阶段 4–5 往后排。

## 卡片上"多大可能"怎么表示

**已定并已实现（2026-11-28）。** 卡片不再显示孤立的百分比，改成三样可以追溯的东西：

- **一个档位**：这条 storyline 进入下一阶段的可能，相对同阶段通常水平是"高很多 / 偏高 / 差不多 / 偏低"。
- **这个档位过去实际怎样**：例如"这个评级给过 543 次，一周内真的进入下一阶段 66 次（约八分之一，是通常的 8 倍）"。
  评级时模型没有见过那条 storyline。倍数来自这张实际发生表，不来自模型。
- **为什么**：把它推高或压低的因素，每条带事实（过去 24 小时几篇报道、昨天几篇；是否给出生效日期；
  是否已有报道说进入了下一阶段，并引用标题；在当前阶段停了几天）。

为什么不给百分比：一个月的数据里，一周内进入下一阶段的只有约 1/68；原来显示的"8 周内 68%"没有数据能核对。
只看一周，是因为一个月的数据只够核对一周。事故类（例如海峡）没有阶段，不给可能性，只说报道量比昨天多还是少。
细节和数字见 [docs/matching/README.md](../matching/README.md)。

## 需要决定的

1. ~~live 处理的花费~~ **已定（2026-11-28）**：一直跑，quality 配置，约 $60/周，每日上限 $12；不做"有人用才跑"的折中。
2. MS4 的截止日期和 Kubernetes 是否确实属于 MS4（影响阶段 4–5 的排序）。
3. ~~"多大可能"的表示方式~~ **已定（2026-11-28）**：档位 + 实际发生记录 + 因素，见上。
