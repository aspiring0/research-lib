# ResearchLib

[English](README.md) | **中文**

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![MCP Compatible](https://img.shields.io/badge/MCP-stdio%20server-8A2BE2.svg)](https://modelcontextprotocol.io)
[![Zero Database](https://img.shields.io/badge/storage-stateless%20%2F%20zero--DB-lightgrey.svg)](docs/DESIGN.md)

**别再让 AI 靠记忆“编”论文、或用谷歌随便搜网页片段了。**
为你的 AI 助手（与终端）接入 **5 大真实学术数据库**的实时直连检索——DOI 逐条核验、零幻觉编造、100% 免费、无需维护本地数据库。

[为什么需要它？](#为什么需要-researchlib对比网页-ai-与市面竞品) · [你能直接怎么问 AI](#连上-ai-后你能直接这样问) · [30 秒上手](#30-秒快速上手) · [接入 AI 助手](#接入-ai-助手mcp) · [终端命令行](#终端命令行速览cli) · [底层原理与工具](#底层原理与-7-个-mcp-工具) · [文档](#文档索引)

---

## 为什么需要 ResearchLib？

如果你用过网页版 ChatGPT 或 Gemini 找论文，多半踩过这些坑：DOI 点不开或张冠李戴、年份和作者对不上、漏掉领域内的奠基文献、或者把几年前的预印本和正式发表版当成两篇论文。这背后的根源是**两者的检索机制完全不同**：

- **网页版 ChatGPT / Gemini 是怎么查论文的？** 它们依赖**模型训练记忆** + **通用网页搜索（Google/Bing）**，只能零散抓取几个网页摘要、博客或公开 PDF。因此它们经常漏掉学术库里的正式期刊论文、拼错或编造 DOI、无法做精确的布尔检索/作者/期刊过滤、不会合并预印本与正式版，而且哪怕只看了 5 条网页结果，也依然会自信地给你作答。
- **ResearchLib 是怎么查论文的？** 它直接并行调用 **5 大专业学术数据库官方 API**（**OpenAlex、PubMed、Europe PMC、Crossref、arXiv**），用真实学术 ID（DOI / PMID / arXiv / OpenAlex）逐条去重核验，自动将预印本关联到正式发表的期刊版本，再把干净、可溯源的元数据、摘要和引文网络交给你的 AI 助手或终端。

```mermaid
flowchart LR
    subgraph WebAI["网页版 ChatGPT / Gemini"]
        direction TB
        W1["你的问题"] --> W2["通用网页搜索 + 模型记忆"]
        W2 --> W3["拼凑网页片段与猜测 - 容易漏文献、编造或错配 DOI"]
    end

    subgraph RLib["你的 AI 助手 + ResearchLib (MCP / CLI)"]
        direction TB
        R1["你的问题 / 精确检索式"] --> R2["并行直连 5 大专业学术 API (OpenAlex, PubMed, Europe PMC, Crossref, arXiv)"]
        R2 --> R3["真实 ID 去重合并 + 确定性排序"]
        R3 --> R4["核验后的 DOI、真实摘要、引文网络与诚实覆盖率报告"]
    end
```

| 能力维度 | **ResearchLib** | 网页版 ChatGPT / Gemini | AI 文献网站 (Elicit / Consensus / Perplexity) | 单源学术 MCP (arXiv / PubMed MCP) | 本地文献库 (Zotero / PDF RAG) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **数据源覆盖** | **5 大库并行 + 跨 ID 去重** | 通用网页搜索 + 模型记忆 | 封闭网页索引，进阶常需付费 | 仅 1 个库，需装多个 MCP 拼凑 | 仅限你已手动收藏的本地文献 |
| **期刊、预印本与 Watchlist 雷达** | **任意刊名/ISSN + arXiv/bioRxiv/medRxiv + 自定义 Watchlist** | 无（每次手动反复问） | 多为单次问答，追踪常收费 | 极少支持跨期刊与专题追踪 | 仅靠外部 RSS，无结构化过滤 |
| **预印本自动关联正式版** | **自动去重并链接已发表期刊 DOI** | 常重复列出或引用旧预印本 | 各平台支持不一 | 不支持跨源关联 | 需手动更新条目 |
| **引文网络与 DOI 核验** | **实时查引用/被引 + 零幻觉核验 + 导 BibTeX** | 易编造或张冠李戴 DOI | 部分支持（常有额度限制） | 多数不支持引文图谱 | 仅管理本地已有条目 |
| **原生接入 AI & 终端** | **MCP + CLI 一体，一键接入 5 大 AI 客户端** | 仅限网页端 | 仅限网页端，需切屏复制 | 仅 MCP，常灌入臃肿原始 JSON | 仅查本地库，不负责实时查新 |
| **精确检索与透明度** | **原样布尔检索 + 省 Token 两步流 + 失败明说** | 黑盒猜测，搜不全也自信 | 黑盒改写与 LLM 重排 | 过滤能力弱 | 依赖本地 PDF 向量召回 |
| **费用与本地负担** | **100% 开源免费 · 零本地 DB** | 免费 / 订阅 | 免费额度有限，进阶需月付 | 免费 | 需维护本地库 / 向量索引 / PDF |

### 三大突出优势

- **自带任意期刊、预印本与个人 Watchlist 雷达**：不用折腾 RSS、不用买商业文献提醒。按任意刊名或 ISSN（通过 OpenAlex + Crossref 自动解析）叠加 arXiv / bioRxiv / medRxiv 追踪最近 7 天新文，还能把自己的研究方向写进 `~/.config/researchlib/watchlists.yml`，一句话或一条命令一键巡检本周动态。
- **一个工具替代 5 个单源 MCP**：并行查询 OpenAlex、PubMed、Europe PMC、Crossref、arXiv，跨 ID 去重并自动将预印本升级为正式发表的期刊版；配合 `search_papers`（精简列表）→ `get_papers`（按需拉摘要）两步流，不会把 AI 的上下文窗口灌爆。
- **100% 免费、忠实检索、与 Zotero 完美互补**：没有月费额度限制、不做黑盒关键词改写、不在硬盘里堆砌 SQLite/PDF 向量库——专注实时发现与 DOI 核验，导出干净 BibTeX 直接交给 Zotero 或 LaTeX。

---

## 连上 AI 后，你能直接这样问

接入 Claude Code、Cursor、Antigravity、Codex 或 Claude Desktop 后，直接用自然语言对话即可：

1. **零幻觉文献调研 + 摘要精读**
   > *“帮我检索 2022 年以来关于细菌 small ORF 最具影响力的 10 篇论文，核验每篇的 DOI，并总结前 3 篇的真实摘要。”*
2. **核验论文草稿里的参考文献 & 预印本转正式版 BibTeX**
   > *“帮我检查草稿里这 6 个 DOI / arXiv ID 是否真实存在，如果预印本已经正式发表就换成期刊版，并导出干净的 BibTeX。”*
3. **引文网络顺藤摸瓜**
   > *“帮我查一下 2025–2026 年有哪些最新论文引用了 AlphaFold 2（`10.1038/s41586-021-03819-2`），以及这篇论文最核心的参考文献。”*
4. **每周顶刊与预印本雷达**
   > *“过去 7 天里，Nature、Science、Bioinformatics 和 bioRxiv 上有哪些关于 protein language model 的最新论文？”*

---

## 30 秒快速上手

**100% 免费，零 API Key 也能开箱即用。**

### 方式一：让你的 AI 助手直接帮你装

把下面这段话直接复制发给 **Claude Code、Codex、Antigravity 或 Cursor**（随时可用 `rlib mcp prompt` 打印）：

```text
Please install and connect ResearchLib (a stateless scholarly literature search MCP server & CLI) for me:
1. If `rlib` is not installed yet, run:
   curl -fsSL https://senmao.org/rlib.py | python3 -
   (On Windows PowerShell: curl.exe -fsSL https://senmao.org/rlib.py | py -)
   and ensure the install bin directory is on PATH.
2. Connect the ResearchLib MCP server to my AI client by running:
   rlib mcp install --all   # or specify: claude-code | codex | agy | cursor | claude-desktop
3. Run `rlib doctor` and `rlib mcp status` to verify the installation and report the result.
4. Remind me I can optionally run `rlib setup` later to add free OPENALEX_API_KEY, CONTACT_EMAIL, and NCBI_API_KEY for faster searches.
```

### 方式二：30 秒终端手动安装

```sh
# 1. 安装（Linux / macOS — 自动使用 uv 或 Python 3.11+，无需 sudo）
curl -fsSL https://senmao.org/rlib.py | python3 -

# Windows（PowerShell — 自动使用 uv 或 Python 3.11+，无需管理员权限）
curl.exe -fsSL https://senmao.org/rlib.py | py -

# 2. 一键接入已安装的 AI 助手
rlib mcp install --all

# 3. 可选提速（推荐）：填入免费 API Key，避开匿名限流、检索更稳更快
rlib setup
```

也可以随时在终端输入 `rlib` 启动交互式向导。

> 需要源码安装或卸载更新？见 [开发与维护指南](docs/CLI.md#installation-update--uninstall)。

---

## 接入 AI 助手（MCP）

`rlib mcp` 自动完成配置写入，不用手动改 JSON 或 TOML 路径：

| AI 客户端 | 一键接入命令 | 自动更新的配置文件 |
| :--- | :--- | :--- |
| **Claude Code** | `rlib mcp install claude-code` | `~/.claude.json` |
| **Codex** | `rlib mcp install codex` | `~/.codex/config.toml` |
| **Antigravity (`agy`)** | `rlib mcp install agy` | `~/.gemini/antigravity/mcp_config.json` |
| **Cursor** | `rlib mcp install cursor` | `~/.cursor/mcp.json` |
| **Claude Desktop** | `rlib mcp install claude-desktop` | `claude_desktop_config.json` |
| **全部已检测客户端** | `rlib mcp install --all` | 自动扫描并接入本机客户端 |

常用辅助命令：`rlib mcp install --dry-run <client>`（仅预览不写入）· `rlib mcp config [client]`（打印配置片段）· `rlib mcp status`（体检状态）· `rlib mcp uninstall <client>`（干净移除）。

---

## 终端命令行速览（CLI）

所有命令都支持 `--format text|markdown|bibtex|json`，交互终端下会实时显示各数据源进度：

```bash
# 多源布尔检索（默认采用主题优先的综合平衡排序）
rlib search '("small ORF" OR smORF OR microprotein) AND bacteria' -n 10

# 作者 + 关键词检索（支持全名、姓氏、ORCID 或 OpenAlex Author ID）
rlib search "microbial genes" -a "Luis Pedro Coelho" --author-role first

# 批量核验 1–15 个混合 ID（DOI / PMID / arXiv / OpenAlex）并导出干净 BibTeX
rlib get 10.1038/s41586-021-04233-4 arxiv:2401.12345 -f bibtex > refs.bib

# 顺藤摸瓜：查看引用某篇奠基论文的最新文献
rlib related 10.1038/s41586-021-03819-2 -d citations --sort recent --from-year 2025 -n 15

# 追踪任意期刊或预印本最新文章（支持刊名或 ISSN）
rlib watch -v "Nature,Science,Bioinformatics" --days 7
rlib track preprints -q "protein language model" -s arxiv,biorxiv --days 7
```

完整 CLI 用法（检索范围、`--explain` 排序解释、交互模式、`update`/`uninstall`）见 **[docs/CLI.md](docs/CLI.md)**。

---

## 底层原理与 7 个 MCP 工具

### 7 个精简 MCP 工具

ResearchLib 通过标准 stdio（`rlib-mcp` / `rlib mcp serve`）提供 7 个高信噪比、省 Token 的工具：

| 工具名 | 作用 |
| :--- | :--- |
| `search_papers` | 并行检索 OpenAlex、Europe PMC、PubMed、Crossref、arXiv（支持布尔式、作者、期刊、日期过滤） |
| `get_papers` | 批量获取 1–15 个 DOI / PMID / OpenAlex / arXiv ID 的核验元数据与真实摘要 |
| `get_related_papers` | 通过 OpenAlex 探索参考文献与施引文献（支持按引用数或最新时间排序） |
| `track_venues` | 追踪任意期刊最近新文（支持刊名、别名或 ISSN，自动通过 OpenAlex 解析） |
| `track_preprints` | 按关键词或学科分类追踪 arXiv、bioRxiv、medRxiv 最新预印本 |
| `track_watchlist` | 一键运行 `watchlists.yml` 中预设的专题追踪清单 |
| `list_config` | 查看当前已配置的期刊快捷名、追踪清单与启用的数据源 |

**省 Token 推荐工作流**：先用 `search_papers(output="compact")` 拿精简列表筛选 → 再对挑中的论文调 `get_papers` 拉取完整摘要 → 最后用 `get_related_papers` 延展引文网络。

### 核心设计原则

- **无状态、零本地数据库**：不建 SQLite、不建向量库、不同步 Zotero、不下载堆满硬盘的 PDF（仅在进程内存中保留有界 TTL 缓存）。
- **忠实执行检索式**：原样执行你的布尔逻辑（`AND`/`OR`/`NOT`、短语匹配），不做隐藏的关键词改写。
- **确定性排序（无 LLM 依赖）**：主题平衡排序与纯相关性排序全部本地确定性完成，不消耗任何付费模型 API。
- **诚实汇报覆盖率**：哪个数据库超时、失败或还有更多结果都会明确返回，绝不假装一次有限检索就是全量覆盖。

---

## 免费 API Key（可选提速配置）

零 Key 即可直接运行；配置以下**全部免费**的 Key 后，检索速度会明显提升，并可避开公共匿名限流：

| 环境变量 | 作用 | 免费获取地址 |
| :--- | :--- | :--- |
| `OPENALEX_API_KEY` | 避免匿名 503/429 限流并开启高效游标翻页 | [openalex.org/settings/api](https://openalex.org/settings/api) |
| `CONTACT_EMAIL` | 进入 Crossref 高速 Polite Pool 并标识请求 | 你的常用邮箱 |
| `NCBI_API_KEY` | 将 PubMed 速率上限从 3 req/s 提升至 10 req/s | [account.ncbi.nlm.nih.gov/settings](https://account.ncbi.nlm.nih.gov/settings/) |

运行一次 `rlib setup` 即可安全保存至 `~/.config/researchlib/.env`（`0600` 权限），`rlib` 与 `rlib-mcp` 会自动读取。

---

## 文档索引

- **[docs/CLI.md](docs/CLI.md)** — 完整命令行参考、检索语法、导出格式与维护命令（英文）
- **[docs/MCP.md](docs/MCP.md)** — MCP 工具参数规范、支持的 ID 格式与手动配置示例（英文）
- **[docs/CONFIGURATION.md](docs/CONFIGURATION.md)** — 配置发现机制、`default.yaml`、`venues.yml` 与 `watchlists.yml`（英文）
- **[docs/DESIGN.md](docs/DESIGN.md)** — 系统架构、排序契约与设计不变量（英文）
- **[CONTRIBUTING.md](CONTRIBUTING.md)** · **[CHANGELOG.md](CHANGELOG.md)** · **[LICENSE](LICENSE)**（MIT）
