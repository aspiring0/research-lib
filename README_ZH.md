# ResearchLib

[English](README.md) · 中文 · [CLI](docs/CLI_ZH.md) · [MCP](docs/MCP_ZH.md)

**在终端或 AI 助手里跨库查论文、追踪引用、跟进期刊和预印本。**

ResearchLib 提供命令行工具和 MCP 服务，直接查询 OpenAlex、PubMed、Europe PMC、Crossref 和 arXiv。它根据论文标识符合并重复记录，保留每篇论文的来源。检索和排序无需调用大模型，也不用维护本地数据库。

> **接入后，可以这样问 AI 助手**
>
> 用 ResearchLib 查一下过去 7 天里，*Nature Methods* 和 bioRxiv 上有哪些关于蛋白质语言模型的论文。能确认是同一篇的预印本和期刊论文放在一起。先给我标题和链接，等我选好再取摘要。

## 快速上手

一条命令同时安装 CLI 和 MCP 服务。ResearchLib 需要 Python 3.11 或更高版本。

**macOS / Linux**

```sh
curl -fsSL https://senmao.org/rlib.py | python3 -
```

**Windows PowerShell**

```powershell
curl.exe -fsSL https://senmao.org/rlib.py | py -
```

安装脚本会自动把 `rlib` 加入用户 `PATH`；安装完成后请新开一个终端窗口再运行 `rlib`。

### 在终端查论文

```sh
rlib search "protein language model" -n 5
```

直接运行 `rlib` 可打开交互菜单（首次进入支持选择中文/英文，之后也可在主菜单切换，或通过 `rlib lang zh` / `rlib --lang zh` 设置）。想知道论文为什么排在前面，可以在检索命令末尾加上 `--explain`。

### 接入 AI 助手

```sh
rlib mcp install
rlib mcp status
```

在安装菜单中选择 Claude Code、Codex、Antigravity、Cursor 或 Claude Desktop。重启客户端后，就能试试开头的提问。也可以直接指定客户端，例如 `rlib mcp install codex`。

## 从一篇论文追踪引用

有 DOI、PMID、arXiv ID 或 OpenAlex 论文 ID 就能查。以 AlphaFold 论文为例，先查看原文信息，再找最近引用它的 10 篇论文，最后导出原文的 BibTeX 引用。

```sh
rlib get 10.1038/s41586-021-03819-2
rlib related 10.1038/s41586-021-03819-2 -d citations --sort recent -n 10
rlib get 10.1038/s41586-021-03819-2 -f bibtex > alphafold.bib
```

想看这篇论文引用了哪些前人工作，把 `-d citations` 换成 `-d references`。

在 AI 助手里，可以先用 `search_papers` 获取精简列表，选好后用 `get_papers` 读取可用的摘要，再用 `get_related_papers` 追踪引用。

## 每周跟进一个方向

```sh
# 用同一组关键词分别查期刊和预印本
rlib watch -v "Nature Methods" -q "protein language model" --days 7
rlib track preprints -s biorxiv -q "protein language model" --days 7

# 查看、创建或运行追踪清单
rlib watchlists
rlib watchlists add                        # 终端交互式向导（也可用 -v/-q/--preprints 传参）
rlib watch computational-biology --days 7 -f markdown
```

每次运行都会查询指定时间范围内的论文。你可以用 `rlib watchlists add`（或 `rlib watch -v ... --save <名称>`）创建自定义清单，也可以直接让 AI 助手通过 `manage_watchlist` 帮你创建（自动保存到 `~/.config/researchlib/watchlists.yml`，也可参照[清单示例](config/watchlists.yml)手动编辑）。

## 检索范围与配置

- **结果是否完整？** 如果某个来源只返回部分结果或查询失败，ResearchLib 会标明，并提示是否可能还有更多记录。元数据中有正式发表版本的 DOI 时，工具会关联预印本和期刊论文。
- **如何配置 API？** 运行 `rlib setup`，可选填 OpenAlex 和 NCBI 的密钥，以及用于 Crossref 的联系邮箱。CLI 和 MCP 共用这份配置。
- **本地会保存什么？** 响应只在内存中临时缓存。工具不保存检索历史，也不下载 PDF。你可以把选中的记录导出为 BibTeX、Markdown 或 JSON。

[CLI 手册](docs/CLI_ZH.md) · [MCP 工具](docs/MCP_ZH.md) · [配置指南](docs/CONFIGURATION_ZH.md) · [排序与设计](docs/DESIGN.md) · [参与贡献](CONTRIBUTING.md) · [MIT 许可](LICENSE)
