# ResearchLib MCP 服务使用指南

[English](MCP.md) · 中文 · [CLI 手册](CLI_ZH.md) · [配置指南](CONFIGURATION_ZH.md)

ResearchLib 以本地 **stdio MCP 服务**（`rlib-mcp` 或 `rlib mcp serve`）的方式运行，会自动与 `rlib` CLI 共用 `~/.config/researchlib/.env` 和 `~/.config/researchlib/` 中的配置。

## 自动连接 AI 客户端（推荐）

```bash
rlib mcp install                 # 交互式勾选已检测到的 AI 客户端
rlib mcp install claude-code     # ~/.claude.json
rlib mcp install codex           # ~/.codex/config.toml
rlib mcp install agy             # ~/.gemini/antigravity/mcp_config.json
rlib mcp install cursor          # ~/.cursor/mcp.json
rlib mcp install claude-desktop  # claude_desktop_config.json
rlib mcp install --all           # 一键配置所有已检测到的客户端
```

加上 `--dry-run` 可在写入前预览变更，运行 `rlib mcp status` 可校验连接状态。

## 手动配置片段

运行 `rlib mcp config` 可打印包含本机实际 `rlib-mcp` 路径的配置片段。

### JSON 客户端（Claude Code、Antigravity、Cursor、Claude Desktop）

```json
{
  "mcpServers": {
    "researchlib": {
      "command": "/absolute/path/to/.local/bin/rlib-mcp"
    }
  }
}
```

### Codex（`~/.codex/config.toml`）

```toml
[mcp_servers.researchlib]
command = "/absolute/path/to/.local/bin/rlib-mcp"
```

> 通过 `rlib setup` 保存在 `~/.config/researchlib/.env` 的 API 密钥会被自动加载，无需把密钥重复写进客户端配置文件。

---

## 8 个 MCP 工具（v0.4.0）

| 工具 | 主要参数 | 用途 |
| :--- | :--- | :--- |
| `search_papers` | `query`（若设置 `author` 可省略）、`sources`、`scope="title_abstract"\|"title_abstract_keywords"\|"title"\|"all"\|"semantic"`、`mode="quick"\|"deep"`、`sort="balanced"\|"relevance"\|"recent"\|"citations"`（为 `None` 时：有 `query` 自动选 `balanced`，仅作者自动选 `recent`）、`limit=10`、`from_year`、`to_year`、`from_date`、`to_date`、`author`（姓名/ORCID/OpenAlex `A...`，单个或列表）、`author_role="any"\|"first"\|"last"\|"corresponding"`、`author_match="any"\|"all"`、`venue`、`include_preprints=True`、`preprint_policy="auto"\|"unrestricted"`、`output="compact"\|"full"` | 按主题、作者或二者组合进行忠实的多源学术文献检索 |
| `get_papers` | `identifiers: list[str]`（1–15 个）、`output="full"\|"compact"` | 批量获取 DOI、PMID、OpenAlex 或 arXiv ID 的核验元数据与可用摘要 |
| `get_related_papers` | `identifier`、`direction="both"\|"references"\|"citations"`、`sort="citations"\|"recent"`、`limit=10`、`from_year`、`output="compact"\|"full"` | 通过 OpenAlex 查询参考文献（outgoing）和/或施引论文（incoming） |
| `track_venues` | `days=7`、`venues`、`query`、`scope="title_abstract"`、`from_date`、`to_date`、`article_types="articles"\|"all"`、`limit=20`、`output="compact"\|"full"` | 按任意期刊名、别名、简称或 ISSN 追踪最新发表文章 |
| `track_preprints` | `days=7`、`query`、`scope="title_abstract"`、`sources`、`categories`、`from_date`、`to_date`、`limit=20`、`output="compact"\|"full"` | 按关键词和/或学科分类追踪 arXiv、bioRxiv 与 medRxiv 最新预印本 |
| `track_watchlist` | `name`、`venues`、`scope`、`days`、`from_date`、`to_date`、`limit`、`output="compact"\|"full"` | 一键运行 `watchlists.yml` 中配置好的追踪预设 |
| `manage_watchlist` | `action="save"\|"delete"`、`slug`、`name`、`description`、`query`、`scope`、`venues`、`preprint_sources`、`categories`、`days`、`limit`、`overwrite=False` | 在 `~/.config/researchlib/watchlists.yml` 中创建、更新或删除可复用追踪清单（若 `slug` 已存在且 `overwrite=False`，返回 `conflict`） |
| `list_config` | `section="all"\|"venues"\|"watchlists"\|"providers"` | 查看已配置的期刊简称（ISSN）、追踪清单与启用的数据源 |

### 支持的论文标识符格式（`get_papers` 与 `get_related_papers`）

- **DOI**：`10.1038/s41586-021-04233-4`、`doi:...` 或 `https://doi.org/...`
- **PMID**：`pmid:31696235` 或纯数字 `31696235`
- **OpenAlex**：`openalex:W2984894304`、`W2984894304` 或 `https://openalex.org/W2984894304`
- **arXiv**：`arxiv:2401.12345`、裸 ID `2401.12345` 或 `https://arxiv.org/abs/2401.12345`

### 推荐的低 Token AI 工作流

1. 先调用 `search_papers(query=..., output="compact", limit=10..20)`。直接构造精确的英文检索式，按需用 `sources`、`sort`、`from_year`/`from_date`、`author` 或 `venue` 缩小范围。
2. 检查返回的 `status`、`failures`、`has_more` 及精简卡片（`id`、`title`、`first_author`、`journal`、`published_date`、`citation_count`、`url`、`abstract_available`、`sources`）。
3. 挑出 5–15 篇目标论文 ID，调用 `get_papers(identifiers=[...])` 获取完整摘要并在 OpenAlex、Europe PMC、Crossref 间核验 DOI。
4. 使用 `get_related_papers(identifier, direction="citations", sort="recent", from_year=2025)` 追踪引用该论文的最新工作，或用 `direction="references", sort="citations"` 追溯核心前人文献。
5. 日常文献跟进时，可先调用 `list_config("watchlists")` 与 `track_watchlist(...)`，通过 `manage_watchlist(...)` 创建或更新清单（遇到 `conflict` 或删除前先向用户确认），或直接调用 `track_venues` / `track_preprints`。
