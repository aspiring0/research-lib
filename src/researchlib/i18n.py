"""Zero-dependency bilingual localization (English / Simplified Chinese) for CLI and interactive mode."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .config import read_env_file, save_env_values, user_env_path

SUPPORTED_LANGS: tuple[str, ...] = ("en", "zh")
LANG_ENV_KEY = "RESEARCHLIB_LANG"

_RUNTIME_LANG: str | None = None

_LANG_ALIASES: dict[str, str] = {
    "en": "en",
    "en-us": "en",
    "en_us": "en",
    "en-gb": "en",
    "en_gb": "en",
    "english": "en",
    "zh": "zh",
    "zh-cn": "zh",
    "zh_cn": "zh",
    "zh-hans": "zh",
    "zh_hans": "zh",
    "chinese": "zh",
    "中文": "zh",
    "简体中文": "zh",
}


def normalize_lang(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip().lower()
    if not cleaned:
        return None
    return _LANG_ALIASES.get(cleaned)


def get_lang() -> str:
    if _RUNTIME_LANG is not None:
        return _RUNTIME_LANG
    env_val = normalize_lang(os.getenv(LANG_ENV_KEY))
    return env_val or "en"


def set_lang(lang: str) -> str:
    global _RUNTIME_LANG
    normalized = normalize_lang(lang)
    if normalized is None:
        raise ValueError(f"unsupported language {lang!r}; expected one of: {', '.join(SUPPORTED_LANGS)}")
    _RUNTIME_LANG = normalized
    return normalized


def reset_lang() -> None:
    global _RUNTIME_LANG
    _RUNTIME_LANG = None


def has_saved_lang(path: Path | None = None) -> bool:
    if normalize_lang(os.getenv(LANG_ENV_KEY)) is not None:
        return True
    env_vals = read_env_file(path)
    return normalize_lang(env_vals.get(LANG_ENV_KEY)) is not None


def save_lang(lang: str, path: Path | None = None) -> Path:
    normalized = set_lang(lang)
    return save_env_values({LANG_ENV_KEY: normalized}, path=path)


def lang_display_name(lang: str | None = None) -> str:
    code = normalize_lang(lang) or get_lang()
    return "中文 (简体)" if code == "zh" else "English"


CATALOG: dict[str, dict[str, str]] = {
    "en": {
        # Language selector & rlib lang
        "lang.select_prompt": "Select language / 选择语言:",
        "lang.current": "Current language: {label} ({code}) [{source}]",
        "lang.source_saved": "saved in {path}",
        "lang.source_env": "from RESEARCHLIB_LANG",
        "lang.source_default": "default",
        "lang.usage_hint": "Change with `rlib lang zh` or `rlib lang en`, or override once with `rlib --lang zh ...`.",
        "lang.saved": "Default language set to {label} ({code}) in {path}.",
        "lang.switched": "Language switched to {label} (saved to {path}).",
        "lang.menu_item": "Language / 语言 [{current}]",
        "lang.unsupported": "unsupported language {value!r}; expected 'en' or 'zh'",

        # Common labels
        "common.back": "<- Back",
        "common.back_to": "<- {target}",
        "common.back_to_main": "Back to main menu",
        "common.back_to_target": "Back to {target}",
        "common.cancelled": "Cancelled.",
        "common.no_changes": "No changes made.",
        "common.error_prefix": "Error: {error}",
        "common.warning_source": "Warning [{source}]: {message}",
        "common.untitled": "[untitled]",
        "common.unknown_author": "Unknown",
        "common.loaded_tag": "[loaded]",
        "common.set": "set",
        "common.unset": "unset",
        "common.yes": "yes",
        "common.no": "no",
        "common.none": "(none)",
        "common.defaults": "(defaults)",
        "common.paper_count": "{n} {noun}",
        "common.paper_singular": "paper",
        "common.paper_plural": "papers",
        "common.authors_et_al": "{first} et al. ({count} authors)",

        # Validation
        "val.int_range": "Enter a whole number between {minimum} and {maximum}",
        "val.between": "Must be between {minimum} and {maximum}",

        # CLI paper & summary output
        "cli.citations": "citations: {count}",
        "cli.sources": "Sources: {sources}",
        "cli.score": "score: {score:.4f}",
        "cli.abstract_label": "Abstract:",
        "cli.abstract_unavailable": "Abstract: [unavailable]",
        "cli.no_matching_papers": "No matching papers found.",
        "cli.tip_expand_window": "Tip: try expanding the date window (e.g. --days 30) or broadening filters.",
        "cli.tip_setup_keys": "Tip: run 'rlib setup' to configure {keys} for faster, reliable searches.",
        "cli.invalid_ids": "Invalid IDs: {ids}",
        "cli.not_found": "Not found: {ids}",
        "cli.unresolved_ids": "Unresolved IDs: {ids}",
        "cli.failures": "Failures: {failures}",
        "cli.removed": "ResearchLib removed.",
        "cli.confirm_purge": "Delete ~/.config/researchlib including keys and watchlists?",
        "cli.target_paper": "Target: {title}",
        "cli.sort_explain": "Sort ({sort}): {desc}",
        "cli.explain_note": "Note: {note}",
        "cli.explain_line": "{index}. Title matches: {terms} | Source ranks: {ranks} | Keyword: {kw} | BM25: {bm25}",
        "cli.explain_signals": "   Signals: {signals}",
        "cli.explain_none": "none",
        "cli.explain_unavailable": "unavailable",
        "cli.explain_order_balanced": "Topic tier first, then balanced score (T/C/J/F/R; relative ranking signal) with preprint policy.",
        "cli.explain_order_recent": "Newest publication first, then topic relevance.",
        "cli.explain_order_citations": "Highest citation count first, then topic relevance.",
        "cli.explain_order_relevance": "Topic relevance (T) and multi-source reciprocal ranks (R). Citations, journal, age, and preprint cap are ignored.",

        # Search guidance
        "guide.candidates_truncated_quick": "Candidate limit reached. Additional matches may remain. Narrow the filters or try --mode deep.",
        "guide.candidates_truncated_deep": "Candidate limit reached. Additional matches may remain. Narrow the filters.",
        "guide.display_truncated": "Display limit reached. Showing {shown} of {total} ranked results.",
        "guide.show_more": "Show more: {cmd}",
        "guide.max_display": "Maximum display limit is 100. Narrow the filters.",
        "guide.retry_failed": "Retry failed sources: {cmd}",

        # Progress messages
        "prog.searching_query": "Searching for '{query}'...",
        "prog.searching_author": "Searching papers by {authors}...",
        "prog.fetching_ids": "Fetching {count} identifier(s)...",
        "prog.fetching_papers": "Fetching {count} paper(s)...",
        "prog.fetching_related": "Fetching related papers for {identifier}...",
        "prog.tracking_venues": "Tracking journals...",
        "prog.tracking_preprints": "Tracking preprints...",
        "prog.running_watchlist": "Running watchlist '{name}'...",
        "prog.enriching_export": "Enriching {count} paper(s) for export...",

        # Interactive welcome & main menu
        "menu.banner": "ResearchLib Interactive CLI (stateless real-time literature discovery)",
        "menu.nav_hint": "Use arrow keys to navigate, Enter to select, Ctrl+C to go back/exit.",
        "menu.missing_keys_tip": "Tip: {keys} not set — choose 'Configure API keys' below or run 'rlib setup' to avoid rate limits and slow searches.",
        "menu.prompt": "What would you like to do?",
        "menu.search": "Search papers (keyword / author)",
        "menu.watchlist": "Track watchlist (presets from watchlists.yml)",
        "menu.track_venues": "Track journals (venues)",
        "menu.track_preprints": "Track preprints (arXiv / bioRxiv / medRxiv)",
        "menu.get": "Get paper details & abstracts (by ID)",
        "menu.related": "Explore related papers (references & citations)",
        "menu.setup": "Configure API keys & email (rlib setup)",
        "menu.config": "Inspect config & diagnostics (watchlists / venues / doctor)",
        "menu.exit": "Exit",
        "menu.goodbye": "Goodbye.",

        # Scopes
        "scope.title_abstract": "Title + Abstract (default, high precision)",
        "scope.title_abstract_keywords": "Title + Abstract + Keywords",
        "scope.title": "Title only",
        "scope.all": "All fields (includes fulltext on OpenAlex)",
        "scope.semantic": "Semantic search (OpenAlex)",

        # Setup flow
        "setup.title": "Configure API keys & email ({path})",
        "setup.hint": "Leave blank to keep current value; enter '-' to clear.",
        "setup.key_prompt": "{key} (Enter to keep):",
        "setup.saved": "Saved to {path} (shared by CLI and MCP).",
        "setup.cli_title": "ResearchLib API Key Setup",
        "setup.cli_desc": "Values are saved to {path} (mode 0600) and loaded automatically by both `rlib` and `rlib-mcp`.",
        "setup.cli_hint": "Press Enter to keep the current value, or enter '-' to clear a key.",
        "setup.cli_free_key": "Free key: {url}",
        "setup.cli_get_free_key": "Get a free key: {url}",
        "setup.cli_saved": "Saved configuration to {path} (permissions 0600).",
        "setup.cli_next": "Next: run `rlib mcp install` to connect Claude Code, Codex, Antigravity (agy), or Cursor.",
        "setup.cli_restart": "Restart any running MCP clients so they pick up updated keys.",
        "setup.cli_env_file": "Env file: {path} ({state})",
        "setup.cli_exists": "exists",
        "setup.cli_not_created": "not created yet",

        # Venue picker
        "venues.filter_prompt": "Journal / venue filter:",
        "venues.any": "Any journal (no filter)",
        "venues.pick": "Pick from configured venues.yml ({count} journals)",
        "venues.custom": "Enter journal name(s) or ISSN(s)",
        "venues.all": "All enabled venues in venues.yml ({count})",
        "venues.select_checkbox": "Select journals (Space to toggle, Enter to confirm):",
        "venues.extra_text": "Additional journal name(s) or ISSN(s) (comma-separated, Enter to skip):",
        "venues.custom_text": "Journal name(s), slug(s), or ISSN(s) (comma-separated):",

        # Search flow
        "search.query_prompt": "Keyword / Boolean query (Enter to skip if searching by author):",
        "search.author_prompt": "Author — name, ORCID, or OpenAlex A... (optional; ';' for multiple):",
        "search.missing_input": "Please provide a keyword query or at least one author.",
        "search.run_mode_prompt": "How would you like to run the search?",
        "search.run_now": "Search now (default: title+abstract, quick, limit 10)",
        "search.run_custom": "Customize filters (sort, scope, year, journal, sources, limit...)",
        "search.run_custom_short": "Customize filters",
        "search.run_current": "Search with current filters",
        "search.sort_prompt": "Sort order:",
        "search.sort_auto": "Auto (balanced with query; recent for author-only)",
        "search.sort_balanced": "Balanced (topic-first + recency/impact + preprint cap)",
        "search.sort_relevance": "Relevance (topic + source rank only)",
        "search.sort_recent": "Recent (newest first)",
        "search.sort_citations": "Citations (most cited first)",
        "search.scope_prompt": "Search field scope:",
        "search.mode_prompt": "Candidate budget mode:",
        "search.mode_quick": "quick (fast, balanced)",
        "search.mode_deep": "deep (broader recall)",
        "search.sources_prompt": "Data sources (Space to toggle, Enter to confirm):",
        "search.sources_empty": "At least one source must be selected.",
        "search.from_year": "From year (YYYY, Enter to skip):",
        "search.to_year": "To year (YYYY, Enter to skip):",
        "search.author_role_prompt": "Author position / role:",
        "search.author_role_any": "Any position",
        "search.author_role_first": "First author",
        "search.author_role_last": "Last author",
        "search.author_role_corr": "Corresponding author",
        "search.author_match_prompt": "Multiple authors match:",
        "search.author_match_any": "Any of the authors (OR)",
        "search.author_match_all": "All authors together (AND / co-authored)",
        "search.include_preprints": "Include preprints (arXiv, etc.)?",
        "search.preprint_policy_prompt": "Preprint policy (for balanced sort):",
        "search.preprint_policy_auto": "Auto (limit preprints in top results)",
        "search.preprint_policy_unrestricted": "Unrestricted (no preprint ratio cap)",
        "search.limit_prompt": "Max results (1-100):",
        "search.heading_query": "Search: {query}",
        "search.heading_author": "Author: {authors}",

        # Watchlist create/delete/run flows
        "wl.slug_prompt": "Watchlist slug (e.g. protein-design, lowercase letters/digits/-/_):",
        "wl.name_prompt": "Display name (Enter for '{default}'):",
        "wl.desc_prompt": "Short description (optional, Enter to skip):",
        "wl.include_venues": "Include journals (venues)?",
        "wl.preprints_prompt": "Preprint sources (Space to toggle, Enter to skip/confirm):",
        "wl.categories_prompt": "Preprint categories (optional CSV, e.g. cs.AI,cs.LG, Enter to skip):",
        "wl.query_prompt": "Boolean keyword query (optional, Enter to skip):",
        "wl.scope_prompt": "Keyword search scope:",
        "wl.days_prompt": "Default lookback window in days:",
        "wl.limit_prompt": "Default max results (1-100, Enter for 20):",
        "wl.conflict": "Watchlist '{slug}' already exists: {name} (days={days}, venues={venues})",
        "wl.confirm_overwrite": "Overwrite existing watchlist '{slug}'?",
        "wl.save_failed": "Could not save watchlist: {error}",
        "wl.saved": "Watchlist '{slug}' {action} in {path}",
        "wl.none_to_delete": "No watchlists to delete.",
        "wl.select_delete": "Select a watchlist to delete:",
        "wl.confirm_delete": "Delete watchlist '{slug}'?",
        "wl.delete_failed": "Could not delete watchlist: {error}",
        "wl.deleted": "Deleted watchlist '{slug}' from {path}",
        "wl.create_option": "+ Create new watchlist",
        "wl.delete_option": "- Delete a watchlist",
        "wl.select_prompt": "Select a watchlist:",
        "wl.run_now": "Run watchlist '{slug}' now?",
        "wl.run_mode_prompt": "Run '{slug}' with preset defaults or override parameters?",
        "wl.run_default": "Run with preset defaults",
        "wl.run_override": "Override days / scope / journals / limit",
        "wl.override_days": "Lookback days (preset: {days}, Enter to keep):",
        "wl.override_scope": "Override scope:",
        "wl.keep_preset": "Keep preset default",
        "wl.override_venues": "Override preset journals?",
        "wl.override_limit": "Max results (1-100, preset: {limit}, Enter to keep):",
        "wl.heading": "Watchlist: {slug} ({window})",
        "wl.dynamic_note": "Note: resolved dynamically via OpenAlex at runtime: {venues}",
        "wl.run_hint": "Run: rlib watch {slug}",

        # Track venues flow
        "tv.query_prompt": "Optional keyword filter (Enter for all recent articles):",
        "tv.days_prompt": "Lookback window in days:",
        "tv.articles_only": "Research articles only (exclude editorials/corrections)?",
        "tv.heading": "Tracked Venues ({window})",

        # Track preprints flow
        "tp.query_prompt": "Optional keyword / Boolean query (Enter for all recent preprints):",
        "tp.sources_prompt": "Preprint servers (Space to toggle, Enter to confirm):",
        "tp.sources_empty": "At least one preprint server must be selected.",
        "tp.categories_prompt": "Optional categories (e.g. cs.LG, q-bio.QM, bioinformatics; comma-separated, Enter to skip):",
        "tp.heading": "Tracked Preprints ({window})",

        # Get papers flow
        "get.ids_prompt": "Enter 1-15 paper IDs (DOI, PMID, arXiv, or OpenAlex W..., space/comma-separated):",
        "get.no_ids": "No identifiers provided.",
        "get.too_many": "Too many identifiers (max 15); truncating to the first 15.",
        "get.heading": "Paper Details",

        # Related papers flow
        "rel.id_prompt": "Target paper ID (DOI, OpenAlex W..., PMID, or arXiv ID):",
        "rel.direction_prompt": "Citation direction:",
        "rel.dir_citations": "Incoming citations (papers citing this work)",
        "rel.dir_references": "Outgoing references (papers cited by this work)",
        "rel.dir_both": "Both references and citations",
        "rel.limit_prompt": "Max results per direction (1-100):",
        "rel.heading": "Related: {identifier}",
        "rel.none_found": "No related papers found for the selected direction/filters.",

        # Config & doctor flow
        "cfg.prompt": "Inspect configuration & diagnostics:",
        "cfg.watchlists": "Configured watchlists (watchlists.yml)",
        "cfg.venues": "Configured venues & ISSNs (venues.yml)",
        "cfg.doctor": "Doctor (config paths, providers & env keys)",
        "cfg.mcp_none": "mcp clients: none configured (run `rlib mcp install`)",
        "cfg.recommended_missing": "Recommended API keys / email not yet configured:",

        # Result action loop & export
        "act.empty_rerun": "No results found. Modify filters & run again?",
        "act.prompt": "Action for {heading} ({count}):",
        "act.abstracts": "View full details & abstracts (pick from {count})",
        "act.related": "Explore references / citations (pick a paper)",
        "act.export": "Export results (all {n} or pick specific papers)",
        "act.show_list": "Show result list again ({count})",
        "act.rerun": "Modify filters & run again",
        "act.no_resolvable": "None of the returned papers have a resolvable identifier (DOI/PMID/arXiv/OpenAlex).",
        "act.no_resolvable_short": "None of the returned papers have a resolvable identifier.",
        "act.pick_abstracts": "Select up to 15 papers to fetch full details & abstracts (Space to select, Enter to confirm):",
        "act.none_selected": "No papers selected (press Space to select items before Enter).",
        "act.limit_15": "Selecting first 15 papers (get_papers limit).",
        "act.abstracts_banner": "--- Full details & abstracts ({count} selected from {heading}) ---",
        "act.pick_related": "Choose a paper to explore its citation network:",
        "act.returned_to": "Returned to: {heading} ({count})",
        "act.export_format": "Export format:",
        "act.export_bibtex": "BibTeX (.bib)",
        "act.export_md": "Markdown (.md)",
        "act.export_md_abs": "Markdown with abstracts (.md)",
        "act.export_json": "JSON (.json)",
        "act.export_which": "Which papers to export?",
        "act.export_all": "All {n} results",
        "act.export_pick": "Select specific papers",
        "act.export_pick_prompt": "Select papers to export (Space to select, Enter to confirm):",
        "act.export_compact_note": "Note: {count} compact records exceed get_papers limit (15); exporting cached/compact fields.",
        "act.export_dest": "Where should the export go?",
        "act.export_file": "Save to file",
        "act.export_print": "Print to terminal",
        "act.export_path": "File path:",
        "act.export_saved": "Saved {count} paper(s) to {path}",
    },
    "zh": {
        # Language selector & rlib lang
        "lang.select_prompt": "Select language / 选择语言:",
        "lang.current": "当前语言：{label} ({code}) [{source}]",
        "lang.source_saved": "已保存至 {path}",
        "lang.source_env": "来自环境变量 RESEARCHLIB_LANG",
        "lang.source_default": "默认",
        "lang.usage_hint": "可使用 `rlib lang zh` 或 `rlib lang en` 切换默认语言，或用 `rlib --lang zh ...` 临时指定。",
        "lang.saved": "已将默认语言设为 {label} ({code})，并保存到 {path}。",
        "lang.switched": "已切换为 {label}（已保存到 {path}）。",
        "lang.menu_item": "Language / 语言 [{current}]",
        "lang.unsupported": "不支持的语言 {value!r}；请使用 'en' 或 'zh'",

        # Common labels
        "common.back": "<- 返回",
        "common.back_to": "<- {target}",
        "common.back_to_main": "返回主菜单",
        "common.back_to_target": "返回 {target}",
        "common.cancelled": "已取消。",
        "common.no_changes": "未做任何更改。",
        "common.error_prefix": "错误：{error}",
        "common.warning_source": "警告 [{source}]：{message}",
        "common.untitled": "[无标题]",
        "common.unknown_author": "未知作者",
        "common.loaded_tag": "[已加载]",
        "common.set": "已设置",
        "common.unset": "未设置",
        "common.yes": "是",
        "common.no": "否",
        "common.none": "（无）",
        "common.defaults": "（默认配置）",
        "common.paper_count": "{n} {noun}",
        "common.paper_singular": "篇论文",
        "common.paper_plural": "篇论文",
        "common.authors_et_al": "{first} 等（共 {count} 位作者）",

        # Validation
        "val.int_range": "请输入 {minimum} 到 {maximum} 之间的整数",
        "val.between": "数值必须在 {minimum} 到 {maximum} 之间",

        # CLI paper & summary output
        "cli.citations": "引用: {count}",
        "cli.sources": "来源: {sources}",
        "cli.score": "得分: {score:.4f}",
        "cli.abstract_label": "摘要:",
        "cli.abstract_unavailable": "摘要: [暂无]",
        "cli.no_matching_papers": "未找到匹配的论文。",
        "cli.tip_expand_window": "提示：可尝试扩大时间窗口（如 --days 30）或放宽筛选条件。",
        "cli.tip_setup_keys": "提示：运行 `rlib setup` 配置 {keys}，以获得更快、更稳定的检索体验。",
        "cli.invalid_ids": "无效 ID：{ids}",
        "cli.not_found": "未找到：{ids}",
        "cli.unresolved_ids": "无法解析的 ID：{ids}",
        "cli.failures": "失败项：{failures}",
        "cli.removed": "ResearchLib 已卸载。",
        "cli.confirm_purge": "确定要删除 ~/.config/researchlib（包含 API 密钥与追踪列表）吗？",
        "cli.target_paper": "目标论文：{title}",
        "cli.sort_explain": "排序 ({sort})：{desc}",
        "cli.explain_note": "说明：{note}",
        "cli.explain_line": "{index}. 标题命中词: {terms} | 来源排名: {ranks} | 关键词分: {kw} | BM25: {bm25}",
        "cli.explain_signals": "   排序信号: {signals}",
        "cli.explain_none": "无",
        "cli.explain_unavailable": "不可用",
        "cli.explain_order_balanced": "优先按主题相关层级排序，再按综合分（T/C/J/F/R 相对排序信号）并应用预印本比例策略。",
        "cli.explain_order_recent": "按发表时间从新到旧排序，其次按主题相关性。",
        "cli.explain_order_citations": "按引用次数从高到低排序，其次按主题相关性。",
        "cli.explain_order_relevance": "仅按主题相关性（T）与多来源倒数排名（R）排序，不考虑引用、期刊、年份与预印本上限。",

        # Search guidance
        "guide.candidates_truncated_quick": "已达到候选上限，可能还有更多匹配结果。请缩小筛选范围或尝试 --mode deep。",
        "guide.candidates_truncated_deep": "已达到候选上限，可能还有更多匹配结果。请缩小筛选范围。",
        "guide.display_truncated": "已达到显示上限，当前展示 {shown} / {total} 篇已排序结果。",
        "guide.show_more": "查看更多：{cmd}",
        "guide.max_display": "单次最多显示 100 篇结果，请缩小筛选范围。",
        "guide.retry_failed": "重试失败的数据源：{cmd}",

        # Progress messages
        "prog.searching_query": "正在检索 '{query}'...",
        "prog.searching_author": "正在检索作者 {authors} 的论文...",
        "prog.fetching_ids": "正在获取 {count} 篇论文详情...",
        "prog.fetching_papers": "正在获取 {count} 篇论文详情...",
        "prog.fetching_related": "正在获取 {identifier} 的相关引文...",
        "prog.tracking_venues": "正在追踪期刊最新论文...",
        "prog.tracking_preprints": "正在追踪预印本最新论文...",
        "prog.running_watchlist": "正在运行追踪列表 '{name}'...",
        "prog.enriching_export": "正在补全 {count} 篇论文元数据以供导出...",

        # Interactive welcome & main menu
        "menu.banner": "ResearchLib 交互式命令行（无状态实时学术文献检索与追踪）",
        "menu.nav_hint": "使用方向键移动，Enter 确认，Ctrl+C 返回或退出。",
        "menu.missing_keys_tip": "提示：尚未配置 {keys} — 可选择下方「配置 API 密钥与邮箱」或运行 `rlib setup`，避免限流与慢速检索。",
        "menu.prompt": "你想做什么？",
        "menu.search": "搜索论文（关键词 / 作者）",
        "menu.watchlist": "运行或管理追踪列表（watchlists.yml 预设）",
        "menu.track_venues": "追踪期刊最新论文（venues）",
        "menu.track_preprints": "追踪预印本（arXiv / bioRxiv / medRxiv）",
        "menu.get": "按 ID 获取论文详情与摘要（DOI / PMID / arXiv / OpenAlex）",
        "menu.related": "探索引文网络（参考文献与施引论文）",
        "menu.setup": "配置 API 密钥与邮箱（rlib setup）",
        "menu.config": "查看配置与诊断（watchlists / venues / doctor）",
        "menu.exit": "退出",
        "menu.goodbye": "再见。",

        # Scopes
        "scope.title_abstract": "标题 + 摘要（默认，高精度）",
        "scope.title_abstract_keywords": "标题 + 摘要 + 关键词",
        "scope.title": "仅标题",
        "scope.all": "全部字段（在 OpenAlex 上包含全文）",
        "scope.semantic": "语义检索（OpenAlex）",

        # Setup flow
        "setup.title": "配置 API 密钥与邮箱（{path}）",
        "setup.hint": "直接回车保留当前值；输入 '-' 可清除该项。",
        "setup.key_prompt": "{key}（回车保留当前值）:",
        "setup.saved": "已保存到 {path}（CLI 与 MCP 共用）。",
        "setup.cli_title": "ResearchLib API 密钥配置",
        "setup.cli_desc": "配置将保存到 {path}（权限 0600），`rlib` 与 `rlib-mcp` 会自动读取。",
        "setup.cli_hint": "直接回车保留当前值，输入 '-' 清除对应密钥。",
        "setup.cli_free_key": "免费申请地址：{url}",
        "setup.cli_get_free_key": "获取免费密钥：{url}",
        "setup.cli_saved": "配置已保存到 {path}（权限 0600）。",
        "setup.cli_next": "下一步：运行 `rlib mcp install` 连接 Claude Code、Codex、Antigravity (agy) 或 Cursor。",
        "setup.cli_restart": "请重启正在运行的 MCP 客户端以加载更新后的密钥。",
        "setup.cli_env_file": "环境配置文件：{path}（{state}）",
        "setup.cli_exists": "已存在",
        "setup.cli_not_created": "尚未创建",

        # Venue picker
        "venues.filter_prompt": "期刊 / 会议筛选：",
        "venues.any": "不限期刊（无筛选）",
        "venues.pick": "从已配置的 venues.yml 中选择（共 {count} 本期刊）",
        "venues.custom": "手动输入期刊名称或 ISSN",
        "venues.all": "全部已启用期刊（venues.yml 共 {count} 本）",
        "venues.select_checkbox": "选择期刊（空格键勾选/取消，回车确认）：",
        "venues.extra_text": "额外期刊名称或 ISSN（逗号分隔，直接回车跳过）：",
        "venues.custom_text": "期刊名称、简称或 ISSN（逗号分隔）：",

        # Search flow
        "search.query_prompt": "关键词 / 布尔检索式（若仅按作者搜索可直接回车跳过）：",
        "search.author_prompt": "作者 — 姓名、ORCID 或 OpenAlex A...（可选，多位作者用 ';' 分隔）：",
        "search.missing_input": "请至少提供关键词检索式或一位作者。",
        "search.run_mode_prompt": "选择搜索方式：",
        "search.run_now": "立即搜索（默认：标题+摘要，quick 模式，最多 10 篇）",
        "search.run_custom": "自定义筛选条件（排序、字段范围、年份、期刊、数据源、数量...）",
        "search.run_custom_short": "自定义筛选条件",
        "search.run_current": "使用当前条件重新搜索",
        "search.sort_prompt": "排序方式：",
        "search.sort_auto": "自动（有关键词时 balanced；仅作者时 recent）",
        "search.sort_balanced": "综合平衡（主题优先 + 时效/影响力 + 预印本比例控制）",
        "search.sort_relevance": "纯相关性（仅主题匹配 + 多源排名）",
        "search.sort_recent": "最新发表（时间倒序）",
        "search.sort_citations": "最多引用（引用数倒序）",
        "search.scope_prompt": "检索字段范围：",
        "search.mode_prompt": "候选检索模式：",
        "search.mode_quick": "quick（快速、均衡）",
        "search.mode_deep": "deep（更大召回范围）",
        "search.sources_prompt": "数据源（空格键勾选/取消，回车确认）：",
        "search.sources_empty": "至少需要选择一个数据源。",
        "search.from_year": "起始年份（YYYY，回车跳过）：",
        "search.to_year": "结束年份（YYYY，回车跳过）：",
        "search.author_role_prompt": "作者位次 / 角色：",
        "search.author_role_any": "任意位次",
        "search.author_role_first": "第一作者",
        "search.author_role_last": "末位作者",
        "search.author_role_corr": "通讯作者",
        "search.author_match_prompt": "多位作者匹配逻辑：",
        "search.author_match_any": "任一作者命中即可（OR）",
        "search.author_match_all": "所有作者共同署名（AND / 合著）",
        "search.include_preprints": "是否包含预印本（arXiv 等）？",
        "search.preprint_policy_prompt": "预印本策略（balanced 排序生效）：",
        "search.preprint_policy_auto": "自动（限制顶部结果中的预印本比例）",
        "search.preprint_policy_unrestricted": "不限制（不设预印本比例上限）",
        "search.limit_prompt": "最大返回数量（1-100）：",
        "search.heading_query": "搜索: {query}",
        "search.heading_author": "作者: {authors}",

        # Watchlist create/delete/run flows
        "wl.slug_prompt": "追踪列表标识 slug（如 protein-design，仅限小写字母/数字/-/_）：",
        "wl.name_prompt": "显示名称（回车默认 '{default}'）：",
        "wl.desc_prompt": "简短说明（可选，回车跳过）：",
        "wl.include_venues": "是否包含期刊（venues）？",
        "wl.preprints_prompt": "预印本来源（空格键勾选/取消，回车跳过或确认）：",
        "wl.categories_prompt": "预印本分类（可选，逗号分隔如 cs.AI,cs.LG，回车跳过）：",
        "wl.query_prompt": "布尔关键词过滤（可选，回车跳过）：",
        "wl.scope_prompt": "关键词检索字段范围：",
        "wl.days_prompt": "默认回溯天数：",
        "wl.limit_prompt": "默认最大返回数量（1-100，回车默认 20）：",
        "wl.conflict": "追踪列表 '{slug}' 已存在：{name}（days={days}, venues={venues}）",
        "wl.confirm_overwrite": "是否覆盖已有追踪列表 '{slug}'？",
        "wl.save_failed": "保存追踪列表失败：{error}",
        "wl.saved": "追踪列表 '{slug}' 已{action}，保存位置：{path}",
        "wl.none_to_delete": "没有可删除的追踪列表。",
        "wl.select_delete": "选择要删除的追踪列表：",
        "wl.confirm_delete": "确定删除追踪列表 '{slug}' 吗？",
        "wl.delete_failed": "删除追踪列表失败：{error}",
        "wl.deleted": "已从 {path} 删除追踪列表 '{slug}'",
        "wl.create_option": "+ 新建追踪列表",
        "wl.delete_option": "- 删除追踪列表",
        "wl.select_prompt": "选择一个追踪列表：",
        "wl.run_now": "是否立即运行追踪列表 '{slug}'？",
        "wl.run_mode_prompt": "使用预设默认参数运行 '{slug}'，还是临时覆盖参数？",
        "wl.run_default": "使用预设默认参数运行",
        "wl.run_override": "临时覆盖天数 / 字段范围 / 期刊 / 数量",
        "wl.override_days": "回溯天数（预设：{days}，回车保留）：",
        "wl.override_scope": "覆盖检索字段范围：",
        "wl.keep_preset": "保留预设默认值",
        "wl.override_venues": "是否临时覆盖预设期刊？",
        "wl.override_limit": "最大返回数量（1-100，预设：{limit}，回车保留）：",
        "wl.heading": "追踪列表: {slug} ({window})",
        "wl.dynamic_note": "提示：以下期刊将在运行时通过 OpenAlex 动态解析：{venues}",
        "wl.run_hint": "运行命令：rlib watch {slug}",

        # Track venues flow
        "tv.query_prompt": "可选关键词过滤（直接回车获取全部最新文章）：",
        "tv.days_prompt": "回溯时间窗口（天）：",
        "tv.articles_only": "仅保留研究论文（排除社论/勘误）？",
        "tv.heading": "期刊追踪 ({window})",

        # Track preprints flow
        "tp.query_prompt": "可选关键词 / 布尔检索式（直接回车获取全部最新预印本）：",
        "tp.sources_prompt": "预印本平台（空格键勾选/取消，回车确认）：",
        "tp.sources_empty": "至少需要选择一个预印本平台。",
        "tp.categories_prompt": "可选分类（如 cs.LG, q-bio.QM, bioinformatics；逗号分隔，回车跳过）：",
        "tp.heading": "预印本追踪 ({window})",

        # Get papers flow
        "get.ids_prompt": "输入 1-15 个论文 ID（DOI、PMID、arXiv 或 OpenAlex W...，空格或逗号分隔）：",
        "get.no_ids": "未提供任何论文 ID。",
        "get.too_many": "ID 数量超过上限（最多 15 个），将仅处理前 15 个。",
        "get.heading": "论文详情",

        # Related papers flow
        "rel.id_prompt": "目标论文 ID（DOI、OpenAlex W...、PMID 或 arXiv ID）：",
        "rel.direction_prompt": "引文方向：",
        "rel.dir_citations": "施引论文（引用了该论文的新研究）",
        "rel.dir_references": "参考文献（该论文引用的文献）",
        "rel.dir_both": "双向（参考文献 + 施引论文）",
        "rel.limit_prompt": "每个方向的最大返回数量（1-100）：",
        "rel.heading": "相关引文: {identifier}",
        "rel.none_found": "在当前方向与筛选条件下未找到相关论文。",

        # Config & doctor flow
        "cfg.prompt": "查看配置与环境诊断：",
        "cfg.watchlists": "已配置的追踪列表（watchlists.yml）",
        "cfg.venues": "已配置的期刊与 ISSN（venues.yml）",
        "cfg.doctor": "环境诊断（配置路径、数据源与 API 密钥状态）",
        "cfg.mcp_none": "mcp 客户端：尚未配置（可运行 `rlib mcp install`）",
        "cfg.recommended_missing": "以下推荐的 API 密钥 / 邮箱尚未配置：",

        # Result action loop & export
        "act.empty_rerun": "未找到匹配结果，是否修改筛选条件并重新运行？",
        "act.prompt": "针对「{heading}」（共 {count}）执行操作：",
        "act.abstracts": "查看完整详情与摘要（从 {count} 中选择）",
        "act.related": "探索参考文献 / 施引论文（选择一篇论文）",
        "act.export": "导出结果（全部 {n} 篇或勾选指定论文）",
        "act.show_list": "重新显示结果列表（{count}）",
        "act.rerun": "修改筛选条件并重新运行",
        "act.no_resolvable": "当前结果均缺少可解析的论文 ID（DOI/PMID/arXiv/OpenAlex）。",
        "act.no_resolvable_short": "当前结果均缺少可解析的论文 ID。",
        "act.pick_abstracts": "选择最多 15 篇论文以获取完整详情与摘要（空格键勾选，回车确认）：",
        "act.none_selected": "未选择任何论文（请先按空格键勾选，再按回车确认）。",
        "act.limit_15": "已超过单次上限，将仅获取前 15 篇论文。",
        "act.abstracts_banner": "--- 完整详情与摘要（已从「{heading}」选取 {count} 篇）---",
        "act.pick_related": "选择一篇论文以探索其引文网络：",
        "act.returned_to": "已返回：{heading}（{count}）",
        "act.export_format": "导出格式：",
        "act.export_bibtex": "BibTeX (.bib)",
        "act.export_md": "Markdown (.md)",
        "act.export_md_abs": "Markdown（含摘要，.md）",
        "act.export_json": "JSON (.json)",
        "act.export_which": "选择要导出的论文范围：",
        "act.export_all": "全部 {n} 篇结果",
        "act.export_pick": "手动勾选指定论文",
        "act.export_pick_prompt": "选择要导出的论文（空格键勾选，回车确认）：",
        "act.export_compact_note": "提示：待补全记录共 {count} 篇，超过单次补全上限（15），将直接导出已有字段。",
        "act.export_dest": "导出方式：",
        "act.export_file": "保存到文件",
        "act.export_print": "打印到终端",
        "act.export_path": "保存路径：",
        "act.export_saved": "已保存 {count} 篇论文到 {path}",
    },
}


def t(key: str, **kwargs: Any) -> str:
    lang = get_lang()
    template = CATALOG.get(lang, CATALOG["en"]).get(key) or CATALOG["en"].get(key, key)
    if kwargs:
        return template.format(**kwargs)
    return template


def paper_count_label(n: int) -> str:
    noun = t("common.paper_singular") if n == 1 else t("common.paper_plural")
    return t("common.paper_count", n=n, noun=noun)
