"""一条命令：给定主题或主体 + 时间窗 → 结构化事件时间线。

设计原则（与 phase0/timeline/schema.md 对齐）：
- 输出落字段，不落自由文本；抽不出来返回显式拒绝态，不猜。
- 缺来源 URL / 抓取时刻 / 原文片段任一项的事件不许进表。
- 同一事件多家报道合并为一条，保留最早，保留全部来源。

用法：
    python phase0/timeline/timeline.py --topic "clinical trial" --start 2026-10-01 --end 2026-11-08
    python phase0/timeline/timeline.py --entity XBI --start 2026-10-01 --end 2026-11-08
    python phase0/timeline/timeline.py --topic "clinical trial" --start 2026-10-01 --end 2026-11-08 --replay phase0/timeline/out/raw_items.json

产物写到 --out-dir（默认 phase0/timeline/out）：events.json / events.md / raw_items.json。
第三方原文只留在 out/（已被 out/.gitignore 排除），不入库。
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote_plus

import requests

UA = "OmniNexus-timeline/0.1 (+https://github.com/an0319/OmniNexus)"
TIMEOUT = 30
RULESET_DIR = Path(__file__).resolve().parent / "rulesets"
DEFAULT_LANG = "zh"


class Ruleset:
    """一份语言规则集：只装数据，不含任何分支逻辑。

    判据与引擎解耦（AGENTS.md R24）：引擎按规则集参数判，语言差异全部落在
    rulesets/<lang>.json 的四样东西——动作动词表、门槛、拒绝码、正反例。
    """

    def __init__(self, data: dict):
        self.lang = data["lang"]
        self.version = data.get("version", "unknown")
        self.extract_method = data.get("extract_method", f"rules_{self.lang}")
        self.source_params = data.get("source_params", {})
        self.default_sources = data.get("default_sources", {"topic": [], "entity": []})
        self.actions = set(data["actions"])
        self.action_patterns = [
            (action, [re.compile(p, re.I) for p in pats]) for action, pats in data["action_patterns"]
        ]
        # 否定前置：动作词紧跟在「未/不/没/无/非」之后时不算命中（开放集，未命中回退）。
        self.action_negation = (
            re.compile(data["action_negation"]) if data.get("action_negation") else None
        )
        self.action_negation_lookback = int(data.get("action_negation_lookback", 0))
        self.value_patterns = [
            (p["kind"], re.compile(p["pattern"], re.I), p) for p in data["value_patterns"]
        ]
        self.filters = [
            {
                "key": f["key"],
                "stage": f.get("stage", "title"),
                "where": f.get("where", "contains"),
                "pattern": re.compile(f["pattern"], re.I),
                "unless": [re.compile(p, re.I) for p in f.get("unless_patterns") or []],
            }
            for f in data.get("filters", [])
        ]
        s = data["subject"]
        self.subject = {
            "anchor_prefix": bool(s.get("anchor_prefix", False)),
            "anchor_skip_res": [re.compile(p) for p in s.get("anchor_skip") or []],
            "strip_chars": s.get("strip_chars", " .\"'()"),
            "split_re": re.compile(s["split"]) if s.get("split") else None,
            "cut_re": re.compile(s["cut"], re.I) if s.get("cut") else None,
            "leading_re": re.compile(s["leading_clause"], re.I) if s.get("leading_clause") else None,
            "trailing_re": re.compile(s["trailing_strip"], re.I) if s.get("trailing_strip") else None,
            "article_re": re.compile(s["article_strip"], re.I) if s.get("article_strip") else None,
        }
        self.gates = data["gates"]
        self.tokenize = data["tokenize"]
        self.dedupe = data["dedupe"]
        self.reject_codes = data["reject_codes"]
        self.samples = data.get("samples", {})
        view = data.get("view") or {}
        self.view = (
            {
                "quote_pairs": [tuple(p) for p in view.get("quote_pairs", [])],
                "main_clause_split": re.compile(view["main_clause_split"])
                if view.get("main_clause_split")
                else None,
                "exclusions": [
                    (x["key"], re.compile(x["pattern"], re.I))
                    for x in view.get("exclusions", [])
                ],
                "generic_actor": re.compile(view["generic_actor"])
                if view.get("generic_actor")
                else None,
                "object_evidence": re.compile(view["object_evidence"])
                if view.get("object_evidence")
                else None,
                "object_fallback_min_chars": view.get("object_fallback_min_chars", 3),
                "named_actor_forbidden": re.compile(view["named_actor_forbidden"]),
                "after_strip_prefix": re.compile(view["after_strip_prefix"]),
                "after_core_strip": re.compile(view["after_core_strip"]),
                "genre_suffix": re.compile(view["genre_suffix"]),
                "object_char_pattern": re.compile(view["object_char_pattern"]),
                "labels": view["labels"],
            }
            if view
            else None
        )
        self.data_quality = data.get("data_quality", {})
        r3 = data.get("r3") or {}
        self.r3 = (
            {
                "collective": re.compile(r3["collective_pattern"])
                if r3.get("collective_pattern")
                else None,
                "publisher": re.compile(r3["publisher_pattern"])
                if r3.get("publisher_pattern")
                else None,
                "time_or_unit": re.compile(r3["time_or_unit_pattern"])
                if r3.get("time_or_unit_pattern")
                else None,
                "scope": re.compile(r3["scope_pattern"]) if r3.get("scope_pattern") else None,
                "missing_publisher_code": r3["missing_publisher_code"],
                "missing_scope_code": r3["missing_scope_code"],
            }
            if r3
            else None
        )
        fc = data.get("future_commitment") or {}
        self.future_commitment = (
            {
                "marker": re.compile(fc["marker_pattern"]) if fc.get("marker_pattern") else None,
                "collective": re.compile(fc["collective_pattern"])
                if fc.get("collective_pattern")
                else None,
                "question": re.compile(fc["question_pattern"])
                if fc.get("question_pattern")
                else None,
                "schedule": re.compile(fc["schedule_pattern"])
                if fc.get("schedule_pattern")
                else None,
                "head_split": re.compile(fc["head_split_pattern"])
                if fc.get("head_split_pattern")
                else None,
                "head_min_len": fc.get("head_min_len"),
                "reject_code": fc["reject_code"],
                "skip_key": fc["skip_key"],
            }
            if fc
            else None
        )
        pd = data.get("procedural_disclosure") or {}
        self.procedural_disclosure = (
            {
                "doc_form": re.compile(pd["doc_form_pattern"]) if pd.get("doc_form_pattern") else None,
                "decision": re.compile(pd["decision_pattern"])
                if pd.get("decision_pattern")
                else None,
                "completed_state": re.compile(pd["completed_state_pattern"])
                if pd.get("completed_state_pattern")
                else None,
                "non_substantive": re.compile(pd["non_substantive_pattern"])
                if pd.get("non_substantive_pattern")
                else None,
                "result_evidence": re.compile(pd["result_evidence_pattern"])
                if pd.get("result_evidence_pattern")
                else None,
                "matter": re.compile(pd["matter_pattern"]) if pd.get("matter_pattern") else None,
                "reject_code": pd["reject_code"],
            }
            if pd
            else None
        )
        pp = data.get("proposal_disclosure") or {}
        self.proposal_disclosure = (
            {
                "marker": re.compile(pp["marker_pattern"]) if pp.get("marker_pattern") else None,
                "collective": re.compile(pp["collective_pattern"])
                if pp.get("collective_pattern")
                else None,
                "question": re.compile(pp["question_pattern"])
                if pp.get("question_pattern")
                else None,
                "schedule": re.compile(pp["schedule_pattern"])
                if pp.get("schedule_pattern")
                else None,
                "matter": re.compile(pp["matter_pattern"]) if pp.get("matter_pattern") else None,
                "head_split": re.compile(pp["head_split_pattern"])
                if pp.get("head_split_pattern")
                else None,
                "head_prefix_split": re.compile(pp["head_prefix_split_pattern"])
                if pp.get("head_prefix_split_pattern")
                else None,
                "head_min_len": pp.get("head_min_len"),
                "tail_char_pattern": re.compile(pp["tail_char_pattern"])
                if pp.get("tail_char_pattern")
                else None,
                "tail_min_chars": pp.get("tail_min_chars"),
                "action": pp["action"],
                "skip_key": pp["skip_key"],
            }
            if pp
            else None
        )
        st = data.get("statistical_release") or {}
        self.statistical_release = (
            {
                "publisher": re.compile(st["publisher_pattern"])
                if st.get("publisher_pattern")
                else None,
                "data": re.compile(st["data_pattern"]) if st.get("data_pattern") else None,
                "decision": re.compile(st["decision_pattern"])
                if st.get("decision_pattern")
                else None,
                "reject_code": st["reject_code"],
            }
            if st
            else None
        )

    def code(self, key: str) -> str:
        return self.reject_codes[key]

    def params(self, source_id: str) -> dict:
        return self.source_params.get(source_id, {})


def load_ruleset(lang: str) -> Ruleset:
    path = RULESET_DIR / f"{lang}.json"
    return Ruleset(json.loads(path.read_text(encoding="utf-8")))


DEFAULT_RULESET = load_ruleset(DEFAULT_LANG)

TAG_RE = re.compile(r"<[^>]+>")
SPACE_RE = re.compile(r"\s+")


def now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_date(value: str) -> dt.datetime | None:
    if not value:
        return None
    v = str(value).strip()
    parsed = None
    if v.isdigit() and len(v) in (10, 13):
        # 中文源多回 epoch：快讯 sort/showtime 可能是秒，巨潮 announcementTime、36 氪 publishTime 是毫秒
        try:
            ts = int(v) / (1000 if len(v) == 13 else 1)
            return dt.datetime.fromtimestamp(ts, dt.timezone.utc)
        except (ValueError, OSError, OverflowError):
            return None
    try:
        parsed = dt.datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        try:
            from email.utils import parsedate_to_datetime

            parsed = parsedate_to_datetime(v)
        except (TypeError, ValueError):
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed


def tz_unmarked(value: str) -> bool:
    """原始时间串是否没有时区标记。

    只有无时区的时间戳才存在「本地日 vs UTC 日」的歧义，窗口边界要保守保留；
    带 Z / ±hh:mm / GMT 的时间戳是精确时刻，窗口外就是窗口外。
    """
    s = str(value or "").strip()
    if not s:
        return False
    if s.isdigit():
        return False  # epoch 是精确时刻
    if s.endswith(("Z", "z")):
        return False
    if re.search(r"[+-]\d{2}:?\d{2}$", s):
        return False
    if re.search(r"\b(GMT|UTC)\b", s, re.I):
        return False
    return True


def clean(text: str) -> str:
    """去标签、解 HTML 实体、压空白。首版漏了解实体，摘要里残留 &nbsp;，此处修正。"""
    import html

    return SPACE_RE.sub(" ", TAG_RE.sub(" ", html.unescape(text or ""))).strip()


def rss_items(text: str) -> list[dict]:
    root = ET.fromstring(text)
    items: list[dict] = []
    for node in root.iter():
        if node.tag.split("}")[-1].lower() not in ("item", "entry"):
            continue
        row = {"title": "", "link": "", "date": "", "excerpt": "", "source_name": "", "source_url": ""}
        for child in list(node):
            ctag = child.tag.split("}")[-1].lower()
            if ctag == "title":
                row["title"] = clean(child.text or "")
            elif ctag == "link":
                row["link"] = (child.text or "").strip() or child.get("href", "")
            elif ctag in ("pubdate", "published", "updated", "date"):
                if not row["date"]:
                    row["date"] = (child.text or "").strip()
            elif ctag in ("description", "summary", "content", "abstract"):
                if not row["excerpt"]:
                    row["excerpt"] = clean(child.text or "")[:400]
            elif ctag == "source":
                row["source_name"] = clean(child.text or "")
                row["source_url"] = child.get("url", "")
        items.append(row)
    return items


# ---------------------------------------------------------------- 源适配器


class RulesetConfigError(Exception):
    """规则集缺必要参数：宁可明确失败，也不静默兜底。"""


def _need(cfg: dict, key: str, source: str) -> str:
    value = (cfg or {}).get(key)
    if not value:
        raise RulesetConfigError(
            f"规则集 source_params.{source} 缺 {key}；语言/地区参数必须由规则集提供，引擎不设默认值"
        )
    return value


def fetch_google_news(
    query: str, start: dt.date, end: dt.date, limit: int, cfg: dict | None = None
) -> list[dict]:
    """近期窗口用 when:Nd；历史窗口用 after:/before: 运算符（已实测可用，2026-11-08）。

    语言区参数全部来自规则集；引擎不留任何语言默认值，缺参数直接报错。
    """
    hl = _need(cfg, "hl", "google_news")
    gl = _need(cfg, "gl", "google_news")
    ceid = _need(cfg, "ceid", "google_news")
    source_id = _need(cfg, "source_id", "google_news")
    today = dt.datetime.now(dt.timezone.utc).date()
    if (today - end).days <= 7:
        days = max(1, (end - start).days + 1)
        q = f"{quote_plus(query)}+when:{days}d"
    else:
        q = f"{quote_plus(query)}+after:{start.isoformat()}+before:{(end + dt.timedelta(days=1)).isoformat()}"
    url = f"https://news.google.com/rss/search?q={q}&hl={hl}&gl={gl}&ceid={ceid}"
    resp = requests.get(url, headers={"User-Agent": UA}, timeout=TIMEOUT)
    resp.raise_for_status()
    out = []
    for it in rss_items(resp.text)[:limit]:
        title = it["title"]
        name = it["source_name"]
        excerpt = it["excerpt"]
        if name:
            if title.endswith(f" - {name}"):
                title = title[: -(len(name) + 3)].strip()
            if excerpt.endswith(name):
                excerpt = excerpt[: -len(name)].strip()
        out.append(
            {
                "source_id": source_id,
                "title": title,
                "link": it["link"],
                "url_kind": "aggregator",
                "date": it["date"],
                "excerpt": excerpt or title,
                "excerpt_kind": None,
                "source_name": name or "Google News",
                "fetched_at_utc": now_utc(),
                "subject_hint": None,
                "action_hint": None,
                "object": None,
            }
        )
    return out


def fetch_bing_news(query: str, start: dt.date, end: dt.date, limit: int, **_cfg) -> list[dict]:
    url = f"https://www.bing.com/news/search?q={quote_plus(query)}&format=RSS"
    resp = requests.get(url, headers={"User-Agent": UA}, timeout=TIMEOUT)
    resp.raise_for_status()
    out = []
    for it in rss_items(resp.text)[:limit]:
        out.append(
            {
                "source_id": "bing_news",
                "title": it["title"],
                "link": it["link"],
                "url_kind": "publisher",
                "date": it["date"],
                "excerpt": it["excerpt"] or it["title"],
                "excerpt_kind": None,
                "source_name": it["source_name"] or "Bing News",
                "fetched_at_utc": now_utc(),
                "subject_hint": None,
                "action_hint": None,
                "object": None,
            }
        )
    return out


def fetch_federal_register(query: str, start: dt.date, end: dt.date, limit: int, **_cfg) -> list[dict]:
    params = {
        "conditions[term]": query,
        "conditions[publication_date][gte]": start.isoformat(),
        "conditions[publication_date][lte]": end.isoformat(),
        "per_page": str(min(limit, 100)),
        "order": "newest",
    }
    resp = requests.get(
        "https://www.federalregister.gov/api/v1/documents.json", params=params, headers={"User-Agent": UA}, timeout=TIMEOUT
    )
    resp.raise_for_status()
    out = []
    for r in resp.json().get("results", [])[:limit]:
        agencies = r.get("agencies") or []
        agency = agencies[0].get("name") if agencies and isinstance(agencies[0], dict) else None
        out.append(
            {
                "source_id": "federal_register",
                "title": r.get("title", ""),
                "link": r.get("html_url", ""),
                "url_kind": "official",
                "date": r.get("publication_date", ""),
                "excerpt": (r.get("abstract") or r.get("title") or "")[:400],
                "excerpt_kind": "abstract" if r.get("abstract") else "headline",
                "source_name": agency or "Federal Register",
                "fetched_at_utc": now_utc(),
                "subject_hint": agency,
                "action_hint": "policy",
                "object": r.get("title"),
            }
        )
    return out


def fetch_clinicaltrials(query: str, start: dt.date, end: dt.date, limit: int, **_cfg) -> list[dict]:
    params = {
        "query.term": query,
        "pageSize": str(min(limit, 100)),
        "sort": "LastUpdatePostDate:desc",
    }
    resp = requests.get(
        "https://clinicaltrials.gov/api/v2/studies", params=params, headers={"User-Agent": UA}, timeout=TIMEOUT
    )
    resp.raise_for_status()
    out = []
    for s in resp.json().get("studies", [])[:limit]:
        p = s.get("protocolSection", {})
        ident = p.get("identificationModule", {}) or {}
        status = p.get("statusModule", {}) or {}
        sponsor = (p.get("sponsorCollaboratorsModule", {}) or {}).get("leadSponsor", {}) or {}
        phases = (p.get("designModule", {}) or {}).get("phases", []) or []
        first_post = status.get("studyFirstPostDateStruct")
        date = first_post.get("date", "") if isinstance(first_post, dict) else str(first_post or "")
        out.append(
            {
                "source_id": "clinicaltrials",
                "title": ident.get("briefTitle", ""),
                "link": f"https://clinicaltrials.gov/study/{ident.get('nctId', '')}",
                "url_kind": "official",
                "date": date,
                "excerpt": (p.get("descriptionModule", {}) or {}).get("briefSummary", "")[:400],
                "excerpt_kind": "abstract",
                "source_name": sponsor.get("name") or "ClinicalTrials.gov",
                "fetched_at_utc": now_utc(),
                "subject_hint": sponsor.get("name"),
                "action_hint": "registration",
                "object": ident.get("briefTitle"),
                "phase_hint": phases[0] if phases else None,
            }
        )
    return out


def fetch_arxiv(query: str, start: dt.date, end: dt.date, limit: int, **_cfg) -> list[dict]:
    url = (
        "http://export.arxiv.org/api/query?search_query=all:%22"
        f"{quote_plus(query)}%22&start=0&max_results={min(limit, 100)}"
        "&sortBy=submittedDate&sortOrder=descending"
    )
    resp = requests.get(url, headers={"User-Agent": UA}, timeout=TIMEOUT)
    resp.raise_for_status()
    out = []
    for it in rss_items(resp.text)[:limit]:
        out.append(
            {
                "source_id": "arxiv",
                "title": it["title"],
                "link": it["link"],
                "url_kind": "official",
                "date": it["date"],
                "excerpt": it["excerpt"],
                "excerpt_kind": "abstract",
                "source_name": "arXiv",
                "fetched_at_utc": now_utc(),
                "subject_hint": None,
                "action_hint": "publication",
                "object": it["title"],
            }
        )
    return out


def fetch_yahoo(symbol: str, start: dt.date, end: dt.date, limit: int, cfg: dict | None = None) -> list[dict]:
    """region/lang 由规则集提供；引擎不留英文兜底。"""
    region = _need(cfg, "region", "yahoo_finance")
    lang = _need(cfg, "lang", "yahoo_finance")
    url = f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={quote_plus(symbol)}&region={region}&lang={lang}"
    resp = requests.get(url, headers={"User-Agent": UA}, timeout=TIMEOUT)
    resp.raise_for_status()
    out = []
    for it in rss_items(resp.text)[:limit]:
        out.append(
            {
                "source_id": "yahoo_finance",
                "title": it["title"],
                "link": it["link"],
                "url_kind": "publisher",
                "date": it["date"],
                "excerpt": it["excerpt"] or it["title"],
                "excerpt_kind": None,
                "source_name": it["source_name"] or "Yahoo Finance",
                "fetched_at_utc": now_utc(),
                "subject_hint": symbol,
                "action_hint": None,
                "object": None,
            }
        )
    return out


def fetch_cnbc(query: str, start: dt.date, end: dt.date, limit: int, **_cfg) -> list[dict]:
    resp = requests.get(
        "https://www.cnbc.com/id/100003114/device/rss/rss.html", headers={"User-Agent": UA}, timeout=TIMEOUT
    )
    resp.raise_for_status()
    out = []
    for it in rss_items(resp.text)[:limit]:
        out.append(
            {
                "source_id": "cnbc",
                "title": it["title"],
                "link": it["link"],
                "url_kind": "publisher",
                "date": it["date"],
                "excerpt": it["excerpt"] or it["title"],
                "excerpt_kind": None,
                "source_name": "CNBC",
                "fetched_at_utc": now_utc(),
                "subject_hint": None,
                "action_hint": None,
                "object": None,
            }
        )
    return out


def _epoch(ts, unit: str = "s") -> str:
    try:
        val = float(ts)
    except (TypeError, ValueError):
        return ""
    if unit == "ms":
        val = val / 1000.0
    return dt.datetime.fromtimestamp(val, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _match_query(query: str, text: str) -> bool:
    """取数层的粗筛（不是判据）：主题词或其 ≥2 字片段命中即保留。"""
    if not query:
        return True
    if query in text:
        return True
    return any(t and len(t) >= 2 and t in text for t in re.split(r"[\s,，、]+", query))


def fetch_eastmoney_news(query: str, start: dt.date, end: dt.date, limit: int, **_cfg) -> list[dict]:
    """东方财富快讯：JSONP，需剥 `var ajaxResult=` 前缀（2026-11-08 实测）。"""
    resp = requests.get(
        "https://newsapi.eastmoney.com/kuaixun/v1/getlist_102_ajaxResult_50_1_.html",
        headers={"User-Agent": UA},
        timeout=TIMEOUT,
    )
    resp.raise_for_status()
    payload = json.loads(resp.text.split("=", 1)[1])
    out = []
    for r in (payload.get("LivesList") or [])[:limit]:
        title = clean(r.get("title") or "")
        excerpt = clean(r.get("digest") or "")[:400]
        if not _match_query(query, f"{title}{excerpt}"):
            continue
        out.append(
            {
                "source_id": "eastmoney_news",
                "title": title,
                "link": r.get("url_unique") or "",
                "url_kind": "publisher",
                "date": r.get("showtime") or "",
                "excerpt": excerpt or title,
                "excerpt_kind": None,
                "source_name": "东方财富",
                "fetched_at_utc": now_utc(),
                "subject_hint": None,
                "action_hint": None,
                "object": None,
            }
        )
    return out


def fetch_sina_roll(query: str, start: dt.date, end: dt.date, limit: int, **_cfg) -> list[dict]:
    """新浪财经滚动列表：JSON（2026-11-08 实测；当天 `pdps` 可能为空，属源侧波动）。"""
    url = f"https://feed.mix.sina.com.cn/api/roll/get?pageid=153&lid=2516&num={min(limit, 30)}"
    resp = requests.get(url, headers={"User-Agent": UA}, timeout=TIMEOUT)
    resp.raise_for_status()
    out = []
    for r in (resp.json().get("result", {}).get("pdps") or [])[:limit]:
        title = clean(r.get("title") or "")
        excerpt = clean(r.get("intro") or "")[:400]
        if not _match_query(query, f"{title}{excerpt}"):
            continue
        out.append(
            {
                "source_id": "sina_roll",
                "title": title,
                "link": r.get("url") or "",
                "url_kind": "publisher",
                "date": _epoch(r.get("ctime")),
                "excerpt": excerpt or title,
                "excerpt_kind": None,
                "source_name": "新浪财经",
                "fetched_at_utc": now_utc(),
                "subject_hint": None,
                "action_hint": None,
                "object": None,
            }
        )
    return out


def fetch_wallstreetcn(query: str, start: dt.date, end: dt.date, limit: int, **_cfg) -> list[dict]:
    """华尔街见闻快讯：JSON，`display_time` 为 epoch 秒（2026-11-08 实测）。"""
    url = f"https://api-one.wallstcn.com/apiv1/content/lives?channel=global-channel&limit={min(limit, 50)}"
    resp = requests.get(url, headers={"User-Agent": UA}, timeout=TIMEOUT)
    resp.raise_for_status()
    out = []
    for r in (resp.json().get("data", {}).get("items") or [])[:limit]:
        title = clean(r.get("title") or (r.get("content_text") or "")[:60])
        excerpt = clean(r.get("content_text") or "")[:400]
        if not _match_query(query, f"{title}{excerpt}"):
            continue
        out.append(
            {
                "source_id": "wallstreetcn",
                "title": title,
                "link": r.get("uri") or "https://wallstreetcn.com/livenews",
                "url_kind": "publisher",
                "date": _epoch(r.get("display_time")),
                "excerpt": excerpt or title,
                "excerpt_kind": None,
                "source_name": "华尔街见闻",
                "fetched_at_utc": now_utc(),
                "subject_hint": None,
                "action_hint": None,
                "object": None,
            }
        )
    return out


def fetch_kr36(query: str, start: dt.date, end: dt.date, limit: int, **_cfg) -> list[dict]:
    """36 氪快讯：gateway JSON POST，无需登录（2026-11-08 实测）。

    边界（zh_source_access.md §0.5）：这是公开网页自己调的接口，不是绕过技术措施；
    随前端改版可能失效，失效时按取源失败处理，不做逆向修补。
    """
    body = {
        "partner_id": "web",
        "param": {
            "siteId": 1,
            "platformId": 2,
            "pageSize": min(limit, 30),
            "pageEvent": 0,
            "pageCallback": "",
            "type": 1,
        },
    }
    resp = requests.post(
        "https://gateway.36kr.com/api/mis/nav/newsflash/flow",
        json=body,
        headers={"User-Agent": UA},
        timeout=TIMEOUT,
    )
    resp.raise_for_status()
    out = []
    for r in (resp.json().get("data", {}).get("itemList") or [])[:limit]:
        mat = r.get("templateMaterial") or {}
        title = clean(mat.get("widgetTitle") or "")
        excerpt = clean(mat.get("widgetContent") or "")[:400]
        if not _match_query(query, f"{title}{excerpt}"):
            continue
        out.append(
            {
                "source_id": "kr36",
                "title": title,
                "link": f"https://36kr.com/newsflashes/{r.get('itemId')}" if r.get("itemId") else "",
                "url_kind": "publisher",
                "date": _epoch(mat.get("publishTime"), "ms"),
                "excerpt": excerpt or title,
                "excerpt_kind": None,
                "source_name": "36氪",
                "fetched_at_utc": now_utc(),
                "subject_hint": None,
                "action_hint": None,
                "object": None,
            }
        )
    return out


def fetch_cninfo(query: str, start: dt.date, end: dt.date, limit: int, **_cfg) -> list[dict]:
    """巨潮资讯公告查询：JSON POST，需 Referer/Origin/X-Requested-With（2026-11-08 实测）。"""
    headers = {
        "User-Agent": UA,
        "Referer": "http://www.cninfo.com.cn/new/commonUrl?url=disclosure/list/notice",
        "Origin": "http://www.cninfo.com.cn",
        "X-Requested-With": "XMLHttpRequest",
    }
    data = {
        "pageNum": 1,
        "pageSize": min(limit, 30),
        "column": "szse",
        "tabName": "fulltext",
        "searchkey": query or "",
        "sortName": "",
        "sortType": "",
        "isHLtitle": "true",
        "seDate": f"{start.isoformat()}~{end.isoformat()}",
    }
    resp = requests.post(
        "http://www.cninfo.com.cn/new/hisAnnouncement/query", data=data, headers=headers, timeout=TIMEOUT
    )
    resp.raise_for_status()
    out = []
    for a in (resp.json().get("announcements") or [])[:limit]:
        sec = clean(a.get("secName") or "")
        ann = clean(a.get("announcementTitle") or "")
        out.append(
            {
                "source_id": "cninfo",
                "title": f"{sec}：{ann}" if sec else ann,
                "link": f"http://static.cninfo.com.cn/{a.get('adjunctUrl')}" if a.get("adjunctUrl") else "",
                "url_kind": "official",
                "date": _epoch(a.get("announcementTime"), "ms"),
                "excerpt": ann,
                "excerpt_kind": None,
                "source_name": "巨潮资讯",
                "fetched_at_utc": now_utc(),
                "subject_hint": sec or None,
                "action_hint": None,
                "object": ann or None,
            }
        )
    return out


def fetch_bse(query: str, start: dt.date, end: dt.date, limit: int, **_cfg) -> list[dict]:
    """北交所公告列表：JSONP，公开接口，无需登录（2026-12-28 实测）。

    - 响应主体为 `null([...])`，取 `[0].listInfo.content`；
    - 服务端 pageSize 上限 20（传 30/50/100 也只回 20），多取按页翻；
    - `startTime`/`endTime`（yyyy-mm-dd，含端点）是服务端时间窗过滤；
    - `searchkey` 被服务端忽略，沿用快讯源的本地粗筛；
    - `publishDate` 为北京日历日，直接作 `date`；`pubDate.time` 是同日 00:00 +08:00
      对应的 UTC（前一日 16:00Z），用它会把日期整体提前一天；
    - `destFilePath` 是相对路径，需拼 `https://www.bse.cn` 前缀。
    """
    headers = {"User-Agent": UA, "Referer": "https://www.bse.cn/"}
    page_size = min(limit, 20)
    max_pages = max(1, (limit + page_size - 1) // page_size)
    rows: list[dict] = []
    for page in range(max_pages):
        resp = requests.post(
            "https://www.bse.cn/disclosureInfoController/infoResult.do",
            data={
                "page": page,
                "companyCd": "",
                "disclosureType": 5,
                "pageSize": page_size,
                "isNew": 1,
                "startTime": start.isoformat(),
                "endTime": end.isoformat(),
            },
            headers=headers,
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
        text = resp.text.strip()
        if text.startswith("null(") and text.endswith(")"):
            text = text[5:-1]
        payload = json.loads(text)
        content = (((payload or [{}])[0]).get("listInfo") or {}).get("content") or []
        if not content:
            break
        rows.extend(content[: limit - len(rows)])
        if len(rows) >= limit:
            break
    out = []
    for a in rows:
        title = clean(a.get("disclosureTitle") or "")
        if not title or not _match_query(query, title):
            continue
        sec = clean(a.get("companyName") or "")
        path = (a.get("destFilePath") or "").strip()
        if path:
            link = path if path.startswith(("http://", "https://")) else f"https://www.bse.cn/{path.lstrip('/')}"
        else:
            link = ""
        date = a.get("publishDate") or _epoch((a.get("pubDate") or {}).get("time"), "ms")
        out.append(
            {
                "source_id": "bse",
                "title": title,
                "link": link,
                "url_kind": "official",
                "date": date,
                "excerpt": title,
                "excerpt_kind": None,
                "source_name": "北京证券交易所",
                "fetched_at_utc": now_utc(),
                "subject_hint": sec or None,
                "action_hint": None,
                "object": title,
            }
        )
    return out


FETCHERS = {
    "google_news": fetch_google_news,
    "bing_news": fetch_bing_news,
    "federal_register": fetch_federal_register,
    "clinicaltrials": fetch_clinicaltrials,
    "arxiv": fetch_arxiv,
    "yahoo_finance": fetch_yahoo,
    "cnbc": fetch_cnbc,
    "eastmoney_news": fetch_eastmoney_news,
    "sina_roll": fetch_sina_roll,
    "wallstreetcn": fetch_wallstreetcn,
    "kr36": fetch_kr36,
    "cninfo": fetch_cninfo,
    "bse": fetch_bse,
}


# ---------------------------------------------------------------- 抽取


def filter_hit(flt: dict, text: str) -> bool:
    where = flt["where"]
    m = flt["pattern"].match(text) if where == "title_prefix" else flt["pattern"].search(text)
    if not m:
        return False
    return not any(u.search(text) for u in flt["unless"])


def apply_filters(stage: str, text: str, rs: Ruleset, skip: set[str] | None = None) -> str | None:
    """按规则集的过滤表判；命中返回拒绝码键，否则 None。"""
    for flt in rs.filters:
        if skip and flt["key"] in skip:
            continue
        if flt["stage"] == stage and filter_hit(flt, text):
            return flt["key"]
    return None


def detect_action(text: str, rs: Ruleset) -> tuple[str | None, str | None, int | None]:
    """返回 (action, 原文锚点, 锚点起始位)。位置最早者胜；同位置按规则集表序。"""
    best: tuple[int, int, str, str] | None = None
    for order, (action, pats) in enumerate(rs.action_patterns):
        for pat in pats:
            m = pat.search(text)
            if not m:
                continue
            if rs.action_negation and rs.action_negation.search(
                text[max(0, m.start() - rs.action_negation_lookback) : m.start()]
            ):
                # 「未签署」「不合作」：否定前置时不得命中正向动作词
                continue
            key = (m.start(), order, action, m.group(0))
            if best is None or key[:2] < best[:2]:
                best = key
    if best is None:
        return None, None, None
    return best[2], best[3][:60], best[0]


def detect_value(text: str, rs: Ruleset) -> dict:
    best: tuple[int, int, str, str] | None = None
    for order, (kind, pat, _cfg) in enumerate(rs.value_patterns):
        m = pat.search(text)
        if not m:
            continue
        key = (m.start(), order, kind, m.group(0))
        if best is None or key[:2] < best[:2]:
            best = key
    if best is None:
        return {"kind": "none", "raw": None, "number": None, "unit": None}
    kind, raw = best[2], best[3]
    number = None
    unit = None
    for k, pat, cfg in rs.value_patterns:
        if k != kind:
            continue
        m = pat.search(text)
        if not m:
            break
        try:
            number = float(m.group(cfg.get("number_group", 1)).replace(",", ""))
        except (ValueError, IndexError):
            number = None
        if cfg.get("unit") == "lower":
            unit = m.group(cfg["unit_group"]).lower()
        else:
            unit = cfg.get("unit")
        break
    return {"kind": kind, "raw": raw.strip(), "number": number, "unit": unit}


def extract_subject(prefix: str, rs: Ruleset, action_start: int | None = None) -> str | None:
    s = rs.subject
    strip = s["strip_chars"]
    raw = prefix.replace("\n", " ").strip()
    if s["anchor_prefix"] and action_start:
        # 中文：以动作锚点为右边界取前缀，主体名天然逐字落在原文里
        head = raw[:action_start]
        parts = [p.strip(strip) for p in (s["split_re"].split(head) if s["split_re"] else [head])]
        parts = [p for p in parts if p]
        # 「关于…的公告」这类定语小句落在锚点左侧时会被当成主体，按规则集给的式样回退一段
        while parts and any(r.match(parts[-1]) for r in s["anchor_skip_res"]):
            parts.pop()
        cand = parts[-1] if parts else ""
    else:
        chunks = [c.strip(strip) for c in s["split_re"].split(raw) if c.strip(strip)]
        if not chunks:
            return None
        # 以时间/原因状语开头的标题（"After two deaths..., Artiva is shutting down"），主体在最后一段
        cand = chunks[-1] if s["leading_re"] and s["leading_re"].match(chunks[0]) else chunks[0]
        if s["cut_re"]:
            cand = s["cut_re"].split(cand, maxsplit=1)[0].strip(strip)
        if s["trailing_re"]:
            cand = s["trailing_re"].sub("", cand)
        if s["article_re"]:
            cand = s["article_re"].sub("", cand).strip(strip)
    g = rs.gates
    if len(cand) < g["subject_min_len"] or len(cand) > g["subject_max_len"]:
        return None
    # 股票代码开头的标题（"301189 再签…"）主体就是那个代码：规则集给了式样才启用
    lead = g.get("subject_lead_code")
    code_m = re.match(lead, cand) if lead else None
    if code_m:
        cand = code_m.group(0)
    else:
        # 首版把 "83% problem" 当主体，这里要求主体以字母/汉字开头且达到最少字符数
        if not re.match(g["subject_first_char"], cand):
            return None
        if len(re.findall(g["subject_first_char"], cand)) < g["subject_min_class_chars"]:
            return None
    return cand


# ---------------------------------------------------------------- 视图层（自足 / 增量）
# 判据见 view_filter_definition_zh.md。只写 view.* 标记，不改变 is_event，不产分值。
# 「无增量」是体裁代理，不是客观事实：第 4 条股权真的过户了，仍按体裁判无增量。


def strip_quoted(text: str, pairs: list[tuple[str, str]]) -> str:
    """剥掉成对引号/括号内的内容，支持嵌套。

    只剥《》不够：第 7 条的动作在《…》里，第 1 条在《…》里，若漏剥「」或（）
    仍会把文件里的动作当成标题断言。这里按栈逐字符处理，「《…（…）…》」也能剥干净。
    """
    if not pairs:
        return text
    openers = {o: c for o, c in pairs}
    out: list[str] = []
    stack: list[str] = []
    for ch in text:
        if stack and ch == stack[-1]:
            stack.pop()
            continue
        if ch in openers:
            stack.append(openers[ch])
            continue
        if not stack:
            out.append(ch)
    return "".join(out)


def main_clause(text: str, rs: Ruleset) -> str:
    """取主句：第一个完整命题。切分点由规则集给（「暨」「并」「；」「。」）。"""
    if rs.view and rs.view["main_clause_split"]:
        return rs.view["main_clause_split"].split(text, maxsplit=1)[0]
    return text


def compute_view(title: str, subject: str, rs: Ruleset) -> dict | None:
    """按规则集的 view 段判自足 / 增量。三值，判不了显式，不用「否」代替。"""
    cfg = rs.view
    if not cfg:
        return None
    outside = strip_quoted(title, cfg["quote_pairs"])
    main = main_clause(outside, rs)

    action_outside, _a1, _p1 = detect_action(outside, rs)
    action_main, _a2, pos_main = detect_action(main, rs)
    reference_only = action_outside is None

    subject_txt = str(subject or "")
    named_actor = bool(subject_txt) and not cfg["named_actor_forbidden"].search(subject_txt)
    if named_actor and cfg["generic_actor"] and cfg["generic_actor"].search(subject_txt):
        named_actor = False

    after = main[pos_main + len(_a2 or "") :] if pos_main is not None else main
    after = cfg["after_strip_prefix"].sub("", after)
    # 对象可以在动作前（「关于选举职工代表董事的公告」→ 董事在锚点前），
    # 所以先看整条标题；但主体自身不算对象，否则「甲公司…」会被自己的「公司」蒙混过关。
    haystack = (
        outside.replace(subject_txt, "", 1)
        if subject_txt and subject_txt in outside
        else outside
    )
    identifiable = False
    if cfg["object_evidence"] and cfg["object_evidence"].search(haystack):
        identifiable = True
    elif after:
        # 兜底：动作后还剩一段像名字/状态的字，也算可指认；但「的公告」这类体裁尾巴不算
        core = cfg["after_core_strip"].sub("", after)
        core = cfg["genre_suffix"].sub("", core)
        identifiable = (
            len(cfg["object_char_pattern"].findall(core)) >= cfg["object_fallback_min_chars"]
        )

    yes, no, unknown = (
        cfg["labels"]["yes"],
        cfg["labels"]["no"],
        cfg["labels"]["unknown"],
    )
    reason = ""
    if reference_only:
        self_contained = no
        increment = no
        reason = "needs_source_doc"
    else:
        self_contained = yes if (named_actor and identifiable) else unknown
        hit = next(((k, p.search(main)) for k, p in cfg["exclusions"] if p.search(main)), None)
        if hit:
            increment = no
            reason = hit[0]
        elif action_main is None:
            increment = unknown
            reason = "needs_source_doc"
        else:
            increment = yes
            if not named_actor or not identifiable:
                reason = "needs_source_doc"

    return {"self_contained": self_contained, "increment": increment, "reason": reason}


def compute_data_quality(url_kind: str, rs: Ruleset) -> str:
    """载体闸门：url_kind 只产出 data_quality，不否决 is_event（§2.5 上位）。"""
    cfg = rs.data_quality or {}
    return (cfg.get("by_url_kind") or {}).get(url_kind, cfg.get("default", "unverified"))


def r3_check(text: str, subject: str, rs: Ruleset) -> str | None:
    """R3 例外：集体主体仅当 ①发布主体、②时段/单位、④统计范围齐备时可通过 S。

    返回 None=不适用；"PASS"=通过并跳过 zh_generalized_subject；否则拒绝码键。
    ③ 归属不在本函数：代码无分池，见 frozen_issues F3。
    """
    cfg = rs.r3
    if not cfg or not cfg["collective"] or not cfg["collective"].search(subject):
        return None
    if cfg["publisher"] and not cfg["publisher"].search(text):
        return cfg["missing_publisher_code"]
    if cfg["time_or_unit"] and not cfg["time_or_unit"].search(text):
        return cfg["missing_scope_code"]
    if cfg["scope"] and not cfg["scope"].search(text):
        return cfg["missing_scope_code"]
    return "PASS"


def future_commitment_candidate(title: str, rs: Ruleset) -> bool:
    """D1（用户裁决）：具名主体对未来的承诺/指引算事件，产 future=true。

    只看标题；集体主体、问句、调度类（召开/发布/披露等）不算承诺。
    追踪状态由用户在应用层手动开关，系统不自作主张；本轮不实现后续行为。
    """
    cfg = rs.future_commitment
    if not cfg or not cfg["marker"] or not cfg["marker"].search(title):
        return False
    head = cfg["head_split"].split(title)[0].strip()
    if not (cfg["head_min_len"] <= len(head) <= rs.gates["subject_max_len"]):
        return False
    if cfg["collective"] and cfg["collective"].search(head):
        return False
    if cfg["question"] and cfg["question"].search(head):
        return False
    if cfg["schedule"] and cfg["schedule"].search(title):
        return False
    return True


def proposal_candidate(title: str, rs: Ruleset) -> bool:
    """2026-12-01 裁决：具名主体的拟议/方案，披露已完成，按 D1 延伸判事件（future=true）。

    只做「具名主体 + 拟议标记 + 事项」的结构判断，不枚举文种；调度类（召开/举行/举办）不算拟议。
    """
    cfg = rs.proposal_disclosure
    if not cfg or not cfg["marker"]:
        return False
    m = cfg["marker"].search(title)
    if not m:
        return False
    prefix = title[: m.start()]
    head = cfg["head_prefix_split"].split(prefix)[0].strip()
    head = cfg["head_split"].split(head)[0].strip()
    if not (cfg["head_min_len"] <= len(head) <= rs.gates["subject_max_len"]):
        return False
    if cfg["collective"] and cfg["collective"].search(head):
        return False
    if cfg["question"] and cfg["question"].search(head):
        return False
    if cfg["schedule"] and cfg["schedule"].search(title):
        return False
    rest = title[len(head) :]
    if cfg["matter"] and cfg["matter"].search(rest):
        return True
    tail = title[m.end() :]
    return len(cfg["tail_char_pattern"].findall(tail)) >= cfg["tail_min_chars"]


def procedural_disclosure(title: str, rs: Ruleset) -> bool:
    """2026-12-01 裁决 + 2026-12-02 §7.1.4：标题只有文种外壳 → 不是。

    判的是标题命题是否完整（工程名 proposition_complete），不与视图层
    `view.self_contained` 混用：那个标记只挂在 is_event=是 上、不改变 is_event。

    顺序：先看结果反例（已完成状态改变 / 判赔 / 具体金额比例），命中即按实质判；
    再看非实质标记（进展/提示/情况/名单/摘要/收到某文书）；都未命中时回退原
    decision+matter 判断。三张词表都是开放集。
    """
    cfg = rs.procedural_disclosure
    if not cfg or not cfg["doc_form"] or not cfg["doc_form"].search(title):
        return False
    if cfg["completed_state"] and cfg["completed_state"].search(title):
        return False
    if cfg["result_evidence"] and cfg["result_evidence"].search(title):
        return False
    if cfg["non_substantive"] and cfg["non_substantive"].search(title):
        return True
    decision = cfg["decision"].search(title) if cfg["decision"] else None
    if decision and cfg["matter"] and cfg["matter"].search(title):
        return False
    return True


def statistical_release(title: str, rs: Ruleset) -> bool:
    """2026-12-01 裁决：主体是记账人（测算并公布）而非当事人（作出决定）→ 不是。

    决定类（央行利率决议、监管新规等）命中 decision_pattern 时不适用。
    """
    cfg = rs.statistical_release
    if not cfg or not cfg["publisher"] or not cfg["publisher"].search(title):
        return False
    if not cfg["data"] or not cfg["data"].search(title):
        return False
    if cfg["decision"] and cfg["decision"].search(title):
        return False
    return True


def build_event(
    item: dict,
    start: dt.date,
    end: dt.date,
    entity: str | None = None,
    ruleset: Ruleset | None = None,
) -> tuple[dict | None, str | None]:
    rs = ruleset or DEFAULT_RULESET
    when = parse_date(item.get("date", ""))
    if when is None:
        return None, rs.code("missing_time")
    day = when.date()
    if not (start <= day <= end):
        return None, rs.code("out_of_window")

    url = (item.get("link") or "").strip()
    if not url.startswith(("http://", "https://")):
        return None, rs.code("missing_url")

    excerpt = SPACE_RE.sub(" ", (item.get("excerpt") or "")).strip()
    if len(excerpt) < rs.gates["excerpt_min"]:
        return None, rs.code("missing_excerpt")

    title = item.get("title", "") or ""
    text = f"{title}. {excerpt}"
    if entity and entity.lower() not in text.lower():
        return None, rs.code("subject_not_in_text")
    proposal = proposal_candidate(title, rs)
    future_candidate = future_commitment_candidate(title, rs) or proposal
    if not proposal:
        if statistical_release(title, rs):
            return None, rs.code(rs.statistical_release["reject_code"])
        if procedural_disclosure(title, rs):
            return None, rs.code(rs.procedural_disclosure["reject_code"])
    skip = set()
    if future_candidate:
        skip.add(rs.future_commitment["skip_key"])
    if proposal:
        skip.add(rs.proposal_disclosure["skip_key"])
    key = apply_filters("title", title.strip(), rs, skip=skip or None)
    if key:
        return None, rs.code(key)
    key = apply_filters("text", text, rs)
    if key:
        return None, rs.code(key)

    action = item.get("action_hint")
    anchor = None
    action_start = None
    if action is None:
        action, anchor, action_start = detect_action(text, rs)
        if proposal and (action is None or action == "publication"):
            m = rs.proposal_disclosure["marker"].search(title)
            if m:
                action, anchor, action_start = (
                    rs.proposal_disclosure["action"],
                    m.group(0),
                    m.start(),
                )
        if action is None:
            return None, rs.code(
                rs.future_commitment["reject_code"]
                if future_candidate
                else "unparsed_action"
            )
    else:
        anchor = title[:60] or action

    subject = item.get("subject_hint")
    if not subject:
        subject = extract_subject(title, rs, action_start)
        if not subject:
            return None, rs.code(
                rs.future_commitment["reject_code"]
                if future_candidate
                else "unparsed_subject"
            )
    r3 = r3_check(text, str(subject), rs)
    if r3 == "PASS":
        key = apply_filters(
            "subject", str(subject), rs, skip={rs.r3["missing_publisher_code"]}
        )
    elif r3:
        return None, rs.code(r3)
    else:
        key = apply_filters("subject", str(subject), rs)
    if key:
        return None, rs.code(key)

    value = detect_value(text, rs)
    if item.get("phase_hint") and value["kind"] == "none":
        value = {"kind": "phase", "raw": item["phase_hint"], "number": None, "unit": "phase"}

    event = {
        "event_id": hashlib.sha256(
            f"{subject}|{action}|{day.isoformat()}|{url}".encode()
        ).hexdigest()[:16],
        "time": day.isoformat(),
        "time_precision": "day" if not re.search(r"\d{2}:\d{2}", item.get("date", "")) else "minute",
        "future": future_candidate,
        "subject": subject,
        "action": action,
        "action_text": anchor,
        "object": item.get("object"),
        "value": value,
        "source_url": url,
        "url_kind": item.get("url_kind", "publisher"),
        "data_quality": compute_data_quality(item.get("url_kind", "publisher"), rs),
        "source_name": item.get("source_name") or "unknown",
        "fetched_at_utc": item.get("fetched_at_utc"),
        "excerpt": excerpt[:400],
        "excerpt_kind": item.get("excerpt_kind")
        or ("summary" if len(excerpt) >= rs.gates["excerpt_kind_min"] else "headline"),
        "extract_method": rs.extract_method,
        "sources": [
            {
                "source_url": url,
                "source_name": item.get("source_name") or "unknown",
                "url_kind": item.get("url_kind", "publisher"),
                "fetched_at_utc": item.get("fetched_at_utc"),
                "excerpt": excerpt[:200],
            }
        ],
    }
    if rs.view:
        event["view"] = compute_view(title, subject, rs)
    reason = validate_event(event, rs)
    return (None, reason) if reason else (event, None)


def validate_event(ev: dict, ruleset: Ruleset | None = None) -> str | None:
    rs = ruleset or DEFAULT_RULESET
    g = rs.gates
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", ev.get("time", "")):
        return rs.code("missing_time")
    if not ev.get("subject") or len(ev["subject"]) > g["subject_max_len"]:
        return rs.code("unparsed_subject")
    if ev.get("action") not in rs.actions:
        return rs.code("unparsed_action")
    if not str(ev.get("source_url", "")).startswith(("http://", "https://")):
        return rs.code("missing_url")
    if parse_date(ev.get("fetched_at_utc", "")) is None:
        return rs.code("missing_time")
    if len(SPACE_RE.sub(" ", ev.get("excerpt", "")).strip()) < g["excerpt_min"]:
        return rs.code("missing_excerpt")
    for src in ev.get("sources") or []:
        if not str(src.get("source_url", "")).startswith(("http://", "https://")):
            return rs.code("missing_url")
        if parse_date(src.get("fetched_at_utc", "")) is None:
            return rs.code("missing_time")
        if len(SPACE_RE.sub(" ", src.get("excerpt", "")).strip()) < g["excerpt_min"]:
            return rs.code("missing_excerpt")
    if not ev.get("sources"):
        return rs.code("missing_excerpt")
    return None


# ---------------------------------------------------------------- 去重


def norm_tokens(title: str, rs: Ruleset) -> set[str]:
    words = re.findall(rs.tokenize["pattern"], title.lower())
    stop = set(rs.tokenize.get("stopwords") or [])
    return {w for w in words if w not in stop and len(w) >= rs.tokenize.get("min_len", 1)}


def same_event(a: dict, b: dict, rs: Ruleset | None = None) -> bool:
    rs = rs or DEFAULT_RULESET
    cfg = rs.dedupe
    # 官方记录（Federal Register / ClinicalTrials / arXiv / 巨潮公告）每条是独立文书，
    # 标题相近不代表同一事件，所以只在新闻源之间做合并。
    if a.get("_source_id") not in cfg["merge_sources"] or b.get("_source_id") not in cfg["merge_sources"]:
        return False
    if a["action"] != b["action"]:
        return False
    d1 = dt.date.fromisoformat(a["time"])
    d2 = dt.date.fromisoformat(b["time"])
    if abs((d1 - d2).days) > cfg["day_tolerance"]:
        return False
    ta, tb = norm_tokens(a["_title"], rs), norm_tokens(b["_title"], rs)
    if not ta or not tb:
        return False
    inter = len(ta & tb)
    union = len(ta | tb)
    return union > 0 and inter / union >= cfg["jaccard_min"]


def merge_events(events: list[dict], ruleset: Ruleset | None = None) -> tuple[list[dict], int]:
    merged: list[dict] = []
    dup_count = 0
    for ev in sorted(events, key=lambda e: (e["time"], e["sources"][0]["fetched_at_utc"])):
        for cur in merged:
            if same_event(cur, ev, ruleset):
                if len(cur["sources"]) < 8:
                    cur["sources"].append(ev["sources"][0])
                dup_count += 1
                break
        else:
            merged.append(ev)
    return merged, dup_count


# ---------------------------------------------------------------- 输出


def write_outputs(out_dir: Path, status: str, meta: dict, events: list[dict], rejects: list[dict], raw: list[dict]) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "events.json").write_text(
        json.dumps({"status": status, "meta": meta, "events": events, "rejects": rejects}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (out_dir / "raw_items.json").write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        f"# 事件时间线：{meta['query']}",
        "",
        f"- 时间窗：{meta['window_start']} → {meta['window_end']}",
        f"- 生成时刻（UTC）：{meta['generated_at_utc']}",
        f"- 抽取器：{meta['extract_method']}",
        f"- **本次状态：{status}**（ok=全部源抓取成功；partial=部分源失败；failed=全部源失败，此表不代表「今天没有事件」）",
        f"- 入表 {len(events)} 条，拒绝 {len(rejects)} 条，合并重复 {meta['stats']['merged_duplicates']} 条",
        f"- 窗口外（输入端剔除）{meta['stats']['window_excluded']} 条；边界保留 {meta['stats']['window_edge_kept']} 条（仅限无时区时间戳，标 `window_edge`）",
        f"- 源统计：{json.dumps(meta['sources_stats'], ensure_ascii=False)}",
        "",
    ]
    if status == "failed":
        lines.append("_全部源抓取失败：本表为空是因为没抓到数据，不表示这段时间没有事件。_")
    elif status == "partial":
        lines.append("_部分源抓取失败：本表只覆盖成功的源，不表示全量。拒绝原因见 events.json 的 rejects 字段。_")
    elif not events:
        lines.append("_本次没有事件通过硬校验。拒绝原因见 events.json 的 rejects 字段。_")
    current_day = None
    for ev in events:
        if ev["time"] != current_day:
            current_day = ev["time"]
            lines += ["", f"## {current_day}", ""]
        val = ev["value"]
        val_txt = f"{val['raw']}" if val["kind"] != "none" else "—"
        edge = " ·（窗口边界保留）" if ev.get("window_edge") else ""
        view = ev.get("view") or {}
        view_txt = ""
        if view:
            view_txt = f" · 自足 {view['self_contained']} / 增量 {view['increment']}"
            if view.get("reason"):
                view_txt += f"（{view['reason']}）"
        lines.append(f"- **{ev['subject']}** · `{ev['action']}` · 数值 {val_txt}{view_txt}{edge}")
        lines.append(f"  > {ev['excerpt'][:200]}")
        for src in ev["sources"]:
            lines.append(
                f"  - [{src['source_name']}]({src['source_url']}) · {src['url_kind']} · 抓取 {src['fetched_at_utc']}"
            )
    (out_dir / "events.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(args: argparse.Namespace) -> int:
    start = dt.date.fromisoformat(args.start)
    end = dt.date.fromisoformat(args.end)
    if start > end:
        print("时间窗起止反了：--start 必须 <= --end", file=sys.stderr)
        return 2

    rs = load_ruleset(args.lang)
    out_dir = Path(args.out_dir)
    raw: list[dict] = []
    sources_stats: dict[str, dict] = {}
    # 源名（--sources 里的名字）↔ raw item 的 source_id（可能由规则集改写，如 google_news→google_news_zh）
    stat_alias: dict[str, str] = {}

    if args.replay:
        raw = json.loads(Path(args.replay).read_text(encoding="utf-8"))
        for it in raw:
            stats = sources_stats.setdefault(it["source_id"], {"fetched": 0, "accepted": 0, "rejected": 0})
            stats["fetched"] += 1
        print(f"[replay] 读取 {len(raw)} 条：{args.replay}")
    else:
        names = [s.strip() for s in args.sources.split(",") if s.strip()]
        query = args.topic if args.topic else (args.entity or "")
        if not query:
            print("必须给 --topic 或 --entity", file=sys.stderr)
            return 2
        for i, name in enumerate(names):
            if name not in FETCHERS:
                print(f"未知源：{name}；可选 {sorted(FETCHERS)}", file=sys.stderr)
                return 2
            if i:
                time.sleep(1.2)
            stats = sources_stats.setdefault(name, {"fetched": 0, "accepted": 0, "rejected": 0})
            t0 = time.perf_counter()
            try:
                items = FETCHERS[name](query, start, end, args.max_per_source, cfg=rs.params(name))
                raw.extend(items)
                for it in items:
                    stat_alias.setdefault(str(it.get("source_id")), name)
                stats["fetched"] += len(items)
                stats["elapsed_s"] = round(time.perf_counter() - t0, 2)
                print(f"[fetch] {name}: {len(items)} 条 / {stats['elapsed_s']}s")
            except Exception as exc:  # noqa: BLE001 - 单源失败不影响其它源
                stats["elapsed_s"] = round(time.perf_counter() - t0, 2)
                stats["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
                print(f"[fetch] {name}: FAIL {stats['elapsed_s']}s {type(exc).__name__}: {str(exc)[:300]}")

    # 抓取状态：与「有没有事件」分开记。全部源失败 ≠ 今天没有事件。
    if args.replay:
        status = "ok"
    else:
        requested = [s.strip() for s in args.sources.split(",") if s.strip()]
        failed = [n for n in requested if sources_stats.get(n, {}).get("error")]
        if len(failed) == len(requested):
            status = "failed"
        elif failed:
            status = "partial"
        else:
            status = "ok"

    # 窗口过滤：窗口外的条目在输入端剔除，不进判定、不进待定池。
    # 按天粒度判。只有「时间戳无时区」的条目才留 ±1 天保守带：那种条目可能因
    # 本地时区换算跨日，属于合法边界；带内保留并标 window_edge。带 Z/GMT/epoch
    # 的时间戳是精确时刻，窗口外就剔除，不享受保守带。
    margin = dt.timedelta(days=1)
    win_lo, win_hi = start - margin, end + margin
    kept: list[dict] = []
    window_excluded = 0
    window_edge = 0
    for item in raw:
        when = parse_date(item.get("date", ""))
        if when is not None:
            day = when.date()
            if day < start or day > end:
                raw_date = item.get("date", "")
                if tz_unmarked(raw_date) and win_lo <= day <= win_hi:
                    item["window_edge"] = True
                    window_edge += 1
                else:
                    window_excluded += 1
                    continue
        kept.append(item)
    raw = kept
    print(f"[window] 输入剔除窗口外 {window_excluded} 条；边界保留 {window_edge} 条（仅限无时区时间戳，标 window_edge）")

    rejects: list[dict] = []
    events: list[dict] = []
    for item in raw:
        ev, reason = build_event(item, win_lo, win_hi, entity=args.entity, ruleset=rs)
        if ev is None:
            rejects.append(
                {
                    "source_id": item.get("source_id"),
                    "title": (item.get("title") or "")[:120],
                    "url": item.get("link"),
                    "date": item.get("date"),
                    "reason": reason,
                }
            )
            sid = str(item.get("source_id", "?"))
            stat_key = stat_alias.get(sid, sid)
            stats = sources_stats.setdefault(stat_key, {"fetched": 0, "accepted": 0, "rejected": 0})
            stats["rejected"] = stats.get("rejected", 0) + 1
            continue
        if item.get("window_edge"):
            ev["window_edge"] = True
        ev["_title"] = item.get("title", "")
        ev["_source_id"] = item.get("source_id")
        events.append(ev)

    merged, dup_count = merge_events(events, rs)
    for ev in merged:
        ev.pop("_title", None)
        source_id = str(ev.pop("_source_id", None) or "?")
        stats = sources_stats.setdefault(stat_alias.get(source_id, source_id), {"fetched": 0, "accepted": 0, "rejected": 0})
        stats["accepted"] = stats.get("accepted", 0) + 1

    reason_counts: dict[str, int] = {}
    for r in rejects:
        reason_counts[r["reason"]] = reason_counts.get(r["reason"], 0) + 1

    meta = {
        "query": args.topic or args.entity,
        "mode": "topic" if args.topic else "entity",
        "window_start": start.isoformat(),
        "window_end": end.isoformat(),
        "generated_at_utc": now_utc(),
        "extract_method": rs.extract_method,
        "ruleset": f"{rs.lang}/{rs.version}",
        "sources": [s.strip() for s in args.sources.split(",") if s.strip()],
        "sources_stats": sources_stats,
        "stats": {
            "raw_items": len(raw),
            "events": len(merged),
            "rejects": len(rejects),
            "merged_duplicates": dup_count,
            "reject_reasons": reason_counts,
            "window_excluded": window_excluded,
            "window_edge_kept": window_edge,
        },
    }

    write_outputs(out_dir, status, meta, merged, rejects, raw)

    print(
        f"\n[result] raw={len(raw)} events={len(merged)} rejects={len(rejects)} "
        f"merged={dup_count} reasons={reason_counts}"
    )
    print(f"[status] {status}  sources={json.dumps(sources_stats, ensure_ascii=False)}")
    print(f"[write] {out_dir / 'events.json'}")
    print(f"[write] {out_dir / 'events.md'}")
    print(f"[write] {out_dir / 'raw_items.json'}")
    if status == "failed":
        print("[status] FAILED: 全部源抓取失败，本次结果无证据力（退出码 3）", file=sys.stderr)
        return 3
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="主题/主体 + 时间窗 → 事件时间线")
    ap.add_argument("--topic", help="主题词，如 clinical trial")
    ap.add_argument("--entity", help="主体词，如 XBI 或公司名")
    ap.add_argument("--start", required=True, help="YYYY-MM-DD")
    ap.add_argument("--end", required=True, help="YYYY-MM-DD")
    ap.add_argument("--sources", default=None, help="逗号分隔的源名；默认按规则集的 default_sources 给")
    ap.add_argument("--lang", default=DEFAULT_LANG, help=f"规则集语言；默认 {DEFAULT_LANG}（可用：zh / en）")
    ap.add_argument("--max-per-source", type=int, default=60)
    ap.add_argument("--out-dir", default=str(Path(__file__).resolve().parent / "out"))
    ap.add_argument("--replay", default=None, help="离线复跑：读取 raw_items.json")
    args = ap.parse_args()
    if args.sources is None:
        rs = load_ruleset(args.lang)
        args.sources = ",".join(rs.default_sources["topic" if args.topic else "entity"])
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
