#!/usr/bin/env python3
from __future__ import annotations

import argparse
import concurrent.futures
import email.utils
import html
import json
import logging
import re
import sys
import time
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

import requests


USER_AGENT = "Mozilla/5.0 (compatible; ai-hot-brief-telegram-public/1.0)"
REQUEST_TIMEOUT_SECONDS = 15
RECENT_ONGOING_HEAT_MAX_AGE_HOURS = 24
WATCH_LOOKBACK_HOURS = 72
BEIJING_TZ = timezone(timedelta(hours=8), name="UTC+8")
SCHEDULER_SLEEP_SLICE_SECONDS = 1.0
HIGH_FREQUENCY_INTERVAL_SECONDS = 60
MEDIUM_FREQUENCY_INTERVAL_SECONDS = 90
LOW_FREQUENCY_INTERVAL_SECONDS = 180

HOT_NEWS_QUERIES = [
    "OpenAI OR ChatGPT OR Anthropic OR Claude OR Gemini OR xAI OR Grok OR Midjourney OR AI when:2h",
    "\"Sam Altman\" OR \"Elon Musk\" OR \"Dario Amodei\" OR \"Demis Hassabis\" AI when:2h",
    "\"AI\" partnership OR lawsuit OR regulation OR funding when:2h",
    "\"AI\" scam OR deepfake OR copyright OR safety when:2h",
]

WATCH_NEWS_QUERIES = [
    "OpenAI OR ChatGPT OR Anthropic OR Claude OR Gemini OR xAI OR Grok OR Midjourney when:3d",
    "\"Sam Altman\" OR \"Elon Musk\" OR \"Dario Amodei\" OR \"Demis Hassabis\" AI when:3d",
    "\"AI\" partnership OR lawsuit OR regulation OR funding OR preview OR interview when:3d",
    "\"AI\" rollout OR testing OR coming soon OR teaser when:3d",
]

MEDIA_EXPANSION_NEWS_QUERIES = [
    "\"ChatGPT\" update OR rollout OR outage OR store OR policy when:2h",
    "\"OpenAI\" OR \"Anthropic\" OR \"xAI\" interview OR partnership OR regulation when:2h",
    "\"AI\" creator policy OR misinformation OR lawsuit OR copyright when:2h",
    "\"AI\" video OR voice OR shopping OR classroom when:2h",
]

REDDIT_SUBREDDITS = [
    "ChatGPT",
    "OpenAI",
    "artificial",
    "singularity",
]

X_ACCOUNT_WEIGHTS = {
    "OpenAI": 34,
    "sama": 32,
    "AnthropicAI": 28,
    "googledeepmind": 26,
    "xai": 24,
}

SECONDARY_X_ACCOUNT_WEIGHTS = {
    "OpenAIDevs": 22,
    "MiraMurati": 22,
    "kevinweil": 20,
    "MustafaSuleyman": 20,
    "demishassabis": 20,
    "karpathy": 20,
    "AndrewYNg": 18,
    "ylecun": 18,
    "satyanadella": 18,
}

OFFICIAL_FEEDS = [
    ("OpenAI News", "official_rss", 24, "https://openai.com/news/rss.xml"),
    ("Google AI Blog", "official_rss", 20, "https://blog.google/technology/ai/rss/"),
]

MEDIA_EXPANSION_FEEDS = [
    ("Techmeme", "aggregator_rss", 24, "https://www.techmeme.com/feed.xml"),
    ("VentureBeat AI", "media_rss", 20, "https://venturebeat.com/category/ai/feed/"),
    ("MIT Technology Review AI", "media_rss", 20, "https://www.technologyreview.com/topic/artificial-intelligence/feed/"),
    ("Product Hunt", "aggregator_rss", 18, "https://www.producthunt.com/feed"),
    ("TechCrunch AI", "media_rss", 18, "https://techcrunch.com/category/artificial-intelligence/feed/"),
    ("The Verge AI", "media_rss", 18, "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml"),
    ("Ars Technica AI", "media_rss", 16, "https://arstechnica.com/ai/feed/"),
]

WEB_SOURCE_HINTS = [
    ("Techmeme Page", "https://www.techmeme.com/", "聚合首页，适合补抓当天正在刷屏的 AI 话题。"),
    ("Wired AI", "https://www.wired.com/tag/artificial-intelligence/", "专题页经常会出现大众层面的 AI 争议和趋势报道。"),
    ("CNBC AI Search", "https://www.cnbc.com/search/?query=artificial%20intelligence&qsearchterm=artificial%20intelligence", "适合补抓商业、监管和大公司相关 AI 新闻。"),
    ("Financial Times AI", "https://www.ft.com/artificial-intelligence", "适合补抓投融资、合作、监管和公司动作。"),
    ("Product Hunt AI", "https://www.producthunt.com/topics/artificial-intelligence", "适合补抓容易面向普通用户传播的新工具和新产品。"),
]

ENTITY_WEIGHTS = {
    "ChatGPT": 34,
    "OpenAI": 32,
    "Sam Altman": 28,
    "Elon Musk": 28,
    "xAI": 24,
    "Grok": 22,
    "Anthropic": 24,
    "Claude": 22,
    "Google": 20,
    "Google DeepMind": 22,
    "Gemini": 22,
    "Meta": 18,
    "Midjourney": 18,
    "Microsoft": 18,
    "Nvidia": 16,
}

CATEGORY_BASE_SCORES = {
    "controversy": 64,
    "regulation": 60,
    "product": 56,
    "business": 54,
    "people": 52,
    "demo": 50,
    "general": 40,
}

CATEGORY_BREAKOUT_SCORES = {
    "controversy": 68,
    "regulation": 64,
    "product": 60,
    "business": 58,
    "people": 58,
    "demo": 56,
    "general": 42,
}

SOURCE_BASE_SCORES = {
    "google_news": 18,
    "official_rss": 24,
    "aggregator_rss": 22,
    "media_rss": 18,
    "hn_recent": 12,
    "hn_front_page": 22,
    "reddit_new": 12,
    "reddit_hot": 22,
    "x_rss": 18,
}

GENERAL_AUDIENCE_KEYWORDS = {
    "chatgpt",
    "openai",
    "claude",
    "gemini",
    "grok",
    "midjourney",
    "copilot",
    "sora",
    "ai app",
    "ai tool",
    "iphone",
    "android",
    "video",
    "image",
    "voice",
    "partnership",
    "lawsuit",
    "regulation",
    "funding",
    "acquires",
    "acquisition",
    "ban",
    "warning",
    "interview",
    "preview",
    "launch",
    "release",
    "unveil",
    "announc",
}

TECHNICAL_EXCLUSION_KEYWORDS = {
    "arxiv",
    "paper",
    "benchmark",
    "study",
    "studies",
    "eval",
    "evaluation",
    "evaluating",
    "detector",
    "detection",
    "latency",
    "quantization",
    "quantized",
    "inference",
    "tokenizer",
    "attention",
    "flashattention",
    "dataset",
    "gpu",
    "kernel",
    "memory-efficient",
    "architecture",
    "17.6b",
    "27b",
    "llama.cpp",
    "weights",
    "finetuning",
    "fine-tuning",
}

ACADEMIC_SOURCE_KEYWORDS = {
    "arxiv",
    "journal",
    "university",
    "cureus",
    "researchgate",
    "biorxiv",
    "medrxiv",
}

LOW_SIGNAL_REDDIT_PATTERNS = (
    "click baiting me",
    "using the same reference photo",
    "am i the only one",
    "anyone else",
    "why does chatgpt",
    "my chatgpt",
    "help me",
    "is this normal",
)

AI_RELATED_PATTERNS = (
    r"\bai\b",
    r"\bartificial intelligence\b",
    r"\bopenai\b",
    r"\bchatgpt\b",
    r"\banthropic\b",
    r"\bclaude\b",
    r"\bgemini\b",
    r"\bgrok\b",
    r"\bxai\b",
    r"\bmidjourney\b",
    r"\bcopilot\b",
    r"\bsora\b",
    r"\bllm\b",
)

STOPWORDS = {
    "the",
    "a",
    "an",
    "to",
    "for",
    "of",
    "and",
    "or",
    "is",
    "are",
    "with",
    "from",
    "on",
    "in",
    "by",
    "at",
    "ai",
    "openai",
    "chatgpt",
    "anthropic",
    "google",
    "meta",
    "xai",
    "grok",
    "gemini",
    "claude",
}

COMMON_LOCALIZATION_MAP = {
    "launches": "发布",
    "launch": "发布",
    "launched": "发布",
    "releases": "发布",
    "released": "发布",
    "unveils": "发布",
    "unveiled": "发布",
    "announces": "宣布",
    "announced": "宣布",
    "preview": "预览",
    "research preview": "研究预览",
    "partnership": "合作",
    "partners": "合作",
    "funding": "融资",
    "raises": "融资",
    "raised": "融资",
    "lawsuit": "诉讼",
    "lawsuits": "诉讼",
    "regulation": "监管",
    "interview": "访谈",
    "warning": "警告",
    "warns": "警告",
    "says": "表示",
    "said": "表示",
    "hints": "暗示",
    "teases": "预告",
    "plans": "计划",
    "tests": "测试",
    "testing": "测试",
    "rollout": "上线",
    "rolls out": "开始上线",
    "update": "更新",
    "upgrades": "升级",
    "feature": "功能",
    "features": "功能",
    "app": "应用",
    "shopping": "购物",
    "memory": "记忆",
    "controls": "控制",
    "phones": "手机",
    "consumer": "面向普通用户",
    "users": "用户",
    "outage": "故障",
    "backlash": "争议",
    "video": "视频",
    "image": "图像",
    "voice": "语音",
    "security": "安全",
}

LOGGER = logging.getLogger("ai_hot_brief")


@dataclass(slots=True)
class Candidate:
    title: str
    url: str
    source: str
    published_at: datetime
    source_type: str
    source_priority: int
    raw: dict[str, Any] = field(default_factory=dict)
    current_heat_signal: bool = False
    engagement_score: float = 0.0
    entity: str = ""
    category: str = "general"
    audience_score: float = 0.0
    heat_score: float = 0.0
    breakout_score: float = 0.0
    summary: str = ""
    selected_section: str | None = None
    story_key: str = ""
    time_basis: str = "published_at"
    first_seen_at: datetime | None = None
    last_seen_at: datetime | None = None
    published_at_local: str = ""
    seen_cycles: int = 0
    source_count: int = 0
    observed_sources: set[str] = field(default_factory=set)
    seen_cycle_ids: set[int] = field(default_factory=set, repr=False)

    def review_score(self) -> float:
        return round(self.heat_score + self.breakout_score, 2)

    def to_dict(self) -> dict[str, Any]:
        effective_time = self.effective_timestamp()
        return {
            "title": self.title,
            "translated_title": self.localized_title(),
            "summary": self.summary,
            "url": self.url,
            "source": self.source,
            "published_at": self.published_at.astimezone(timezone.utc).isoformat(),
            "published_at_local": self.published_at_local or format_beijing_timestamp(effective_time),
            "time_basis": self.time_basis,
            "first_seen_at": self.first_seen_at.astimezone(timezone.utc).isoformat() if self.first_seen_at else None,
            "last_seen_at": self.last_seen_at.astimezone(timezone.utc).isoformat() if self.last_seen_at else None,
            "seen_cycles": self.seen_cycles,
            "source_count": self.source_count,
            "observed_sources": sorted(self.observed_sources),
            "story_key": self.story_key,
            "category": self.category,
            "heat_score": round(self.heat_score, 2),
            "breakout_score": round(self.breakout_score, 2),
            "review_score": self.review_score(),
            "selected_section": self.selected_section,
            "entity": self.entity,
            "current_heat_signal": self.current_heat_signal,
        }

    def effective_timestamp(self) -> datetime:
        if self.time_basis == "published_at":
            return self.published_at
        if self.first_seen_at is not None:
            return self.first_seen_at
        return self.published_at

    def sync_local_timestamp(self) -> None:
        self.published_at_local = format_beijing_timestamp(self.effective_timestamp())

    def localized_title(self) -> str:
        entity = self.entity or infer_entity_from_source(self.source)
        focus = extract_focus_phrase(self.title, entity)
        if focus:
            if entity and entity.lower() not in focus.lower():
                joined = f"{entity}{focus if focus.startswith(('发布', '宣布', '预览', '预告', '计划', '测试', '升级', '更新', '合作', '融资', '诉讼', '监管', '警告', '表示')) else '：' + focus}"
            else:
                joined = focus
            return truncate_text(joined.strip(), 58)
        return truncate_text(localize_fragment(self.title), 58)


@dataclass(slots=True)
class SourceSpec:
    name: str
    cadence_seconds: int
    fetcher: Callable[[], list[Candidate]]
    tier: str
    last_polled_monotonic: float | None = None
    attempts: int = 0

    def is_due(self, now_monotonic: float) -> bool:
        if self.last_polled_monotonic is None:
            return True
        return now_monotonic >= self.last_polled_monotonic + self.cadence_seconds

    def seconds_until_due(self, now_monotonic: float) -> float:
        if self.last_polled_monotonic is None:
            return 0.0
        return max(0.0, self.last_polled_monotonic + self.cadence_seconds - now_monotonic)


@dataclass(slots=True)
class SourceBatch:
    name: str
    specs: list[SourceSpec]
    tier: str


@dataclass(slots=True)
class WebSourceHint:
    name: str
    url: str
    reason: str

    def to_dict(self) -> dict[str, str]:
        return {"name": self.name, "url": self.url, "reason": self.reason}


@dataclass(slots=True)
class CollectionResult:
    candidates: list[Candidate]
    collection_started_at: datetime
    collection_finished_at: datetime
    runtime_seconds: float
    candidate_pool_size: int
    collection_cycles: int
    expanded_sources_used: list[str]
    collection_mode: str = "single_pass"
    source_batches_completed: list[str] = field(default_factory=list)
    structured_sources_used: list[str] = field(default_factory=list)
    stage2_web_sources_used: list[str] = field(default_factory=list)
    stage2_web_source_hints: list[WebSourceHint] = field(default_factory=list)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build and optionally send a Chinese AI hot brief.")
    parser.add_argument("--cwd", type=Path, default=Path.cwd(), help="Workspace root that will receive output/briefings files.")
    parser.add_argument("--window-minutes", type=int, default=120, help="Recent hot window in minutes.")
    parser.add_argument("--runtime-budget-seconds", type=int, default=600, help="Max intended runtime budget.")
    parser.add_argument("--x-budget-seconds", type=int, default=180, help="Budget reserved for X/Twitter-compatible feeds.")
    parser.add_argument("--hot-count", type=int, default=5, help="Number of hot items.")
    parser.add_argument("--watch-count", type=int, default=5, help="Number of watch items.")
    parser.add_argument("--send", action="store_true", help="Send the generated brief to Telegram.")
    parser.add_argument("--skip-send", action="store_true", help="Do not send, even if --send was also passed.")
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    return parser.parse_args(argv)


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        force=True,
    )


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    configure_logging(args.log_level)

    start_time = time.monotonic()
    workspace = args.cwd.resolve()
    output_dir = workspace / "output" / "briefings"
    output_dir.mkdir(parents=True, exist_ok=True)

    LOGGER.info("Collecting candidates for workspace: %s", workspace)
    collection = collect_candidate_pool(
        window_minutes=args.window_minutes,
        runtime_budget_seconds=args.runtime_budget_seconds,
        x_budget_seconds=args.x_budget_seconds,
    )
    LOGGER.info(
        "Collected %s pooled candidates across %s batches (%s)",
        collection.candidate_pool_size,
        collection.collection_cycles,
        collection.collection_mode,
    )

    review_candidates = prepare_candidates_for_review(
        collection.candidates,
        now=collection.collection_finished_at,
        window_minutes=args.window_minutes,
    )
    ensure_item_summaries(review_candidates, section="review")
    review_candidates = sort_candidates_for_review(review_candidates)
    candidate_pool_text = render_candidate_pool_note(
        review_candidates,
        collection=collection,
        now=collection.collection_finished_at.astimezone(BEIJING_TZ),
        hot_count=args.hot_count,
        watch_count=args.watch_count,
    )
    json_payload = build_json_payload(
        candidate_pool=review_candidates,
        collection=collection,
        generated_at=datetime.now(timezone.utc),
        runtime_seconds=time.monotonic() - start_time,
        workspace=workspace,
        hot_count=args.hot_count,
        watch_count=args.watch_count,
    )

    text_path = output_dir / "latest.txt"
    json_path = output_dir / "latest.json"
    text_path.write_text(candidate_pool_text, encoding="utf-8")
    json_path.write_text(json.dumps(json_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    LOGGER.info("Wrote Stage 1 candidate note to %s", text_path)
    LOGGER.info("Wrote Stage 1 candidate metadata to %s", json_path)

    send_enabled = args.send and not args.skip_send
    if send_enabled:
        send_status = {
            "attempted": False,
            "ok": False,
            "reason": "Stage 1 collection only. Final send must happen after Codex Stage 2 review.",
        }
        LOGGER.error(send_status["reason"])
        json_payload["send_status"] = send_status
        json_path.write_text(json.dumps(json_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return 2

    LOGGER.info("Finished in %.2fs", time.monotonic() - start_time)
    return 0


def collect_candidate_pool(
    *,
    window_minutes: int,
    runtime_budget_seconds: int,
    x_budget_seconds: int,
    monotonic_fn: Callable[[], float] = time.monotonic,
    utc_now_fn: Callable[[], datetime] | None = None,
    source_plan: tuple[list[SourceBatch], list[WebSourceHint]] | None = None,
) -> CollectionResult:
    utc_now = utc_now_fn or (lambda: datetime.now(timezone.utc))
    collection_started_at = utc_now()
    start_monotonic = monotonic_fn()
    deadline = start_monotonic + max(1, runtime_budget_seconds)

    if source_plan is None:
        structured_batches, browser_source_hints = build_source_plan(window_minutes=window_minutes, x_budget_seconds=x_budget_seconds)
    else:
        structured_batches, browser_source_hints = source_plan

    pool: dict[str, Candidate] = {}
    collection_cycles = 0
    expanded_sources_used: list[str] = []
    source_batches_completed: list[str] = []
    structured_sources_used: list[str] = []

    for batch in structured_batches:
        now_monotonic = monotonic_fn()
        if now_monotonic >= deadline:
            break
        collection_cycles += 1
        observed_at = utc_now()
        results = execute_source_specs(
            batch.specs,
            timeout_seconds=min(25.0, max(1.0, deadline - now_monotonic)),
        )
        merge_candidate_pool(pool, results, observed_at=observed_at, cycle_id=collection_cycles)
        source_batches_completed.append(batch.name)
        structured_sources_used.extend(spec.name for spec in batch.specs)
        if batch.tier != "core":
            expanded_sources_used.extend(spec.name for spec in batch.specs)
        LOGGER.info(
            "Batch %s processed %s sources; candidate pool size %s",
            collection_cycles,
            len(batch.specs),
            len(pool),
        )

    collection_finished_at = utc_now()
    finished_monotonic = monotonic_fn()
    candidates = list(pool.values())
    for candidate in candidates:
        candidate.sync_local_timestamp()

    return CollectionResult(
        candidates=candidates,
        collection_started_at=collection_started_at,
        collection_finished_at=collection_finished_at,
        runtime_seconds=max(0.0, finished_monotonic - start_monotonic),
        candidate_pool_size=len(candidates),
        collection_cycles=collection_cycles,
        expanded_sources_used=expanded_sources_used,
        collection_mode="single_pass",
        source_batches_completed=source_batches_completed,
        structured_sources_used=structured_sources_used,
        stage2_web_sources_used=[],
        stage2_web_source_hints=browser_source_hints,
    )


def build_source_plan(*, window_minutes: int, x_budget_seconds: int) -> tuple[list[SourceBatch], list[WebSourceHint]]:
    core_specs: list[SourceSpec] = []
    for query in HOT_NEWS_QUERIES:
        core_specs.append(
            SourceSpec(
                name=f"google_hot:{query}",
                cadence_seconds=MEDIUM_FREQUENCY_INTERVAL_SECONDS,
                fetcher=lambda q=query: fetch_google_news_candidates(q, "google_news", 18),
                tier="core",
            )
        )
    for query in WATCH_NEWS_QUERIES:
        core_specs.append(
            SourceSpec(
                name=f"google_watch:{query}",
                cadence_seconds=MEDIUM_FREQUENCY_INTERVAL_SECONDS,
                fetcher=lambda q=query: fetch_google_news_candidates(q, "google_news", 14),
                tier="core",
            )
        )
    core_specs.append(
        SourceSpec(
            name="hn_recent",
            cadence_seconds=HIGH_FREQUENCY_INTERVAL_SECONDS,
            fetcher=lambda: fetch_hn_recent_candidates(datetime.now(timezone.utc), window_minutes),
            tier="core",
        )
    )
    core_specs.append(
        SourceSpec(
            name="hn_front_page",
            cadence_seconds=LOW_FREQUENCY_INTERVAL_SECONDS,
            fetcher=fetch_hn_front_page_candidates,
            tier="core",
        )
    )
    for subreddit in REDDIT_SUBREDDITS:
        core_specs.append(
            SourceSpec(
                name=f"reddit_new:{subreddit}",
                cadence_seconds=HIGH_FREQUENCY_INTERVAL_SECONDS,
                fetcher=lambda sub=subreddit: fetch_reddit_candidates(sub, listing="new"),
                tier="core",
            )
        )
        core_specs.append(
            SourceSpec(
                name=f"reddit_hot:{subreddit}",
                cadence_seconds=HIGH_FREQUENCY_INTERVAL_SECONDS,
                fetcher=lambda sub=subreddit: fetch_reddit_candidates(sub, listing="hot"),
                tier="core",
            )
        )
    for label, source_type, priority, url in OFFICIAL_FEEDS:
        core_specs.append(
            SourceSpec(
                name=label,
                cadence_seconds=LOW_FREQUENCY_INTERVAL_SECONDS,
                fetcher=lambda item=(label, source_type, priority, url): fetch_rss_feed(*item),
                tier="core",
            )
        )
    for account, weight in X_ACCOUNT_WEIGHTS.items():
        core_specs.append(
            SourceSpec(
                name=f"x:{account}",
                cadence_seconds=HIGH_FREQUENCY_INTERVAL_SECONDS,
                fetcher=lambda a=account, w=weight: fetch_x_rss_candidates(a, w),
                tier="core",
            )
        )

    secondary_limit = max(3, min(len(SECONDARY_X_ACCOUNT_WEIGHTS), max(1, x_budget_seconds // 45)))
    secondary_accounts = list(SECONDARY_X_ACCOUNT_WEIGHTS.items())[:secondary_limit]
    x_expansion_specs = [
        SourceSpec(
            name=f"x:{account}",
            cadence_seconds=HIGH_FREQUENCY_INTERVAL_SECONDS,
            fetcher=lambda a=account, w=weight: fetch_x_rss_candidates(a, w),
            tier="expansion_x",
        )
        for account, weight in secondary_accounts
    ]

    media_expansion_specs: list[SourceSpec] = []
    for query in MEDIA_EXPANSION_NEWS_QUERIES:
        media_expansion_specs.append(
            SourceSpec(
                name=f"google_media:{query}",
                cadence_seconds=MEDIUM_FREQUENCY_INTERVAL_SECONDS,
                fetcher=lambda q=query: fetch_google_news_candidates(q, "google_news", 16),
                tier="expansion_media",
            )
        )
    for label, source_type, priority, url in MEDIA_EXPANSION_FEEDS:
        media_expansion_specs.append(
            SourceSpec(
                name=label,
                cadence_seconds=LOW_FREQUENCY_INTERVAL_SECONDS,
                fetcher=lambda item=(label, source_type, priority, url): fetch_rss_feed(*item),
                tier="expansion_media",
            )
        )

    structured_batches = [
        SourceBatch(name="structured_core", specs=core_specs, tier="core"),
        SourceBatch(name="structured_x_expansion", specs=x_expansion_specs, tier="expansion_x"),
        SourceBatch(name="structured_media_expansion", specs=media_expansion_specs, tier="expansion_media"),
    ]
    browser_hints = [WebSourceHint(name=name, url=url, reason=reason) for name, url, reason in WEB_SOURCE_HINTS]
    return structured_batches, browser_hints


def execute_source_specs(
    specs: list[SourceSpec],
    *,
    timeout_seconds: float,
) -> list[tuple[SourceSpec, list[Candidate]]]:
    if not specs:
        return []

    results: list[tuple[SourceSpec, list[Candidate]]] = []
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(specs)))
    try:
        future_map = {executor.submit(spec.fetcher): spec for spec in specs}
        try:
            for future in concurrent.futures.as_completed(future_map, timeout=timeout_seconds):
                spec = future_map[future]
                try:
                    items = future.result()
                    LOGGER.debug("Source %s returned %s items", spec.name, len(items))
                except Exception as exc:  # pragma: no cover
                    LOGGER.warning("Source %s failed: %s", spec.name, exc)
                    items = []
                results.append((spec, items))
        except concurrent.futures.TimeoutError:
            LOGGER.warning("Source round timed out after %.1fs", timeout_seconds)
        finally:
            for future, spec in future_map.items():
                if not future.done():
                    future.cancel()
                    LOGGER.info("Cancelled slow source: %s", spec.name)
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
    return results


def merge_candidate_pool(
    pool: dict[str, Candidate],
    results: list[tuple[SourceSpec, list[Candidate]]],
    *,
    observed_at: datetime,
    cycle_id: int,
) -> None:
    for _spec, items in results:
        for incoming in items:
            initialize_candidate_tracking(incoming, observed_at=observed_at, cycle_id=cycle_id)
            existing = pool.get(incoming.story_key)
            if existing is None:
                pool[incoming.story_key] = incoming
                continue
            merge_candidate(existing, incoming, observed_at=observed_at, cycle_id=cycle_id)


def initialize_candidate_tracking(candidate: Candidate, *, observed_at: datetime, cycle_id: int) -> None:
    candidate.entity = extract_entity(candidate.title, candidate.source)
    candidate.category = classify_candidate(candidate.title)
    candidate.story_key = build_story_key(candidate.title, candidate.entity)
    candidate.first_seen_at = candidate.first_seen_at or observed_at
    candidate.last_seen_at = observed_at
    candidate.seen_cycle_ids.add(cycle_id)
    candidate.seen_cycles = len(candidate.seen_cycle_ids)
    candidate.observed_sources.add(candidate.source)
    candidate.source_count = len(candidate.observed_sources)
    candidate.sync_local_timestamp()


def merge_candidate(existing: Candidate, incoming: Candidate, *, observed_at: datetime, cycle_id: int) -> None:
    existing.first_seen_at = min(existing.first_seen_at or observed_at, incoming.first_seen_at or observed_at)
    existing.last_seen_at = observed_at
    existing.seen_cycle_ids.update(incoming.seen_cycle_ids or {cycle_id})
    existing.seen_cycle_ids.add(cycle_id)
    existing.seen_cycles = len(existing.seen_cycle_ids)

    source_is_new = incoming.source not in existing.observed_sources
    existing.observed_sources.update(incoming.observed_sources or {incoming.source})
    existing.observed_sources.add(incoming.source)
    existing.source_count = len(existing.observed_sources)

    if should_prefer_incoming_candidate(existing, incoming):
        existing.title = incoming.title
        existing.url = incoming.url
        existing.source = incoming.source
        existing.source_type = incoming.source_type
        existing.source_priority = incoming.source_priority
        existing.raw = incoming.raw

    if existing.time_basis != "published_at" and incoming.time_basis == "published_at":
        existing.published_at = incoming.published_at
        existing.time_basis = "published_at"
    elif existing.time_basis == incoming.time_basis == "published_at":
        existing.published_at = min(existing.published_at, incoming.published_at)

    bonus_multiplier = 0.45 if source_is_new else 0.15
    existing.engagement_score = min(
        260.0,
        max(existing.engagement_score, incoming.engagement_score) + incoming.engagement_score * bonus_multiplier,
    )
    existing.current_heat_signal = existing.current_heat_signal or incoming.current_heat_signal
    existing.sync_local_timestamp()


def should_prefer_incoming_candidate(existing: Candidate, incoming: Candidate) -> bool:
    if incoming.current_heat_signal and not existing.current_heat_signal:
        return True
    if incoming.source_priority > existing.source_priority:
        return True
    if incoming.engagement_score > existing.engagement_score + 8:
        return True
    if len(incoming.title) > len(existing.title) + 12:
        return True
    return False


def fetch_google_news_candidates(query: str, source_type: str, priority: int) -> list[Candidate]:
    encoded_query = urllib.parse.quote_plus(query)
    url = (
        "https://news.google.com/rss/search"
        f"?q={encoded_query}&hl=en-US&gl=US&ceid=US:en"
    )
    xml_text = fetch_text(url)
    root = ET.fromstring(xml_text)
    items: list[Candidate] = []
    for rank, item in enumerate(root.findall("./channel/item"), start=1):
        title = clean_title(item.findtext("title", default=""))
        link = item.findtext("link", default="").strip()
        description = html_to_text(item.findtext("description", default=""))
        published_at, time_basis = resolve_rss_timestamp(item.findtext("pubDate", default=""))
        source_name = item.findtext("source", default="Google News").strip() or "Google News"
        if not title or not link:
            continue
        candidate = Candidate(
            title=title,
            url=link,
            source=source_name,
            published_at=published_at,
            source_type=source_type,
            source_priority=priority,
            raw={"query": query, "rank": rank, "summary": description},
            time_basis=time_basis,
        )
        candidate.engagement_score = max(0.0, 30 - rank * 2.2)
        items.append(candidate)
    return items


def fetch_hn_recent_candidates(now: datetime, window_minutes: int) -> list[Candidate]:
    oldest_timestamp = int((now - timedelta(minutes=window_minutes)).timestamp())
    url = (
        "https://hn.algolia.com/api/v1/search_by_date"
        f"?tags=story&numericFilters=created_at_i>{oldest_timestamp}&hitsPerPage=100"
    )
    payload = fetch_json(url)
    items: list[Candidate] = []
    for hit in payload.get("hits", []):
        title = clean_title(hit.get("title") or hit.get("story_title") or "")
        if not title or not looks_ai_related(title):
            continue
        published_at, time_basis = resolve_iso_timestamp(hit.get("created_at") or "")
        url_value = (hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID')}").strip()
        candidate = Candidate(
            title=title,
            url=url_value,
            source="Hacker News",
            published_at=published_at,
            source_type="hn_recent",
            source_priority=SOURCE_BASE_SCORES["hn_recent"],
            raw={"objectID": hit.get("objectID"), "summary": hit.get("story_text") or ""},
            time_basis=time_basis,
        )
        points = float(hit.get("points") or 0)
        comments = float(hit.get("num_comments") or 0)
        candidate.engagement_score = points * 0.8 + comments * 1.1
        items.append(candidate)
    return items


def fetch_hn_front_page_candidates() -> list[Candidate]:
    payload = fetch_json("https://hn.algolia.com/api/v1/search?tags=front_page")
    items: list[Candidate] = []
    for rank, hit in enumerate(payload.get("hits", []), start=1):
        title = clean_title(hit.get("title") or hit.get("story_title") or "")
        if not title or not looks_ai_related(title):
            continue
        published_at, time_basis = resolve_iso_timestamp(hit.get("created_at") or "")
        url_value = (hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID')}").strip()
        candidate = Candidate(
            title=title,
            url=url_value,
            source="Hacker News Front Page",
            published_at=published_at,
            source_type="hn_front_page",
            source_priority=SOURCE_BASE_SCORES["hn_front_page"],
            current_heat_signal=True,
            raw={"rank": rank, "summary": hit.get("story_text") or ""},
            time_basis=time_basis,
        )
        points = float(hit.get("points") or 0)
        comments = float(hit.get("num_comments") or 0)
        candidate.engagement_score = points * 1.1 + comments * 1.2 + max(0, 18 - rank)
        items.append(candidate)
    return items


def fetch_reddit_candidates(subreddit: str, *, listing: str) -> list[Candidate]:
    url = f"https://www.reddit.com/r/{subreddit}/{listing}.json?limit=40"
    payload = fetch_json(url)
    items: list[Candidate] = []
    children = payload.get("data", {}).get("children", [])
    for rank, child in enumerate(children, start=1):
        data = child.get("data", {})
        title = clean_title(data.get("title", ""))
        if not title or not looks_ai_related(title):
            continue
        created_utc = float(data.get("created_utc", 0) or 0)
        published_at = datetime.fromtimestamp(created_utc, tz=timezone.utc) if created_utc else datetime.now(timezone.utc)
        permalink = data.get("permalink", "")
        if not permalink:
            continue
        candidate = Candidate(
            title=title,
            url=f"https://reddit.com{permalink}",
            source=f"Reddit / r/{subreddit}",
            published_at=published_at,
            source_type=f"reddit_{listing}",
            source_priority=SOURCE_BASE_SCORES[f"reddit_{listing}"],
            current_heat_signal=(listing == "hot"),
            raw={"rank": rank, "summary": data.get("selftext") or ""},
            time_basis="published_at" if created_utc else "first_seen_at",
        )
        score = float(data.get("score") or 0)
        comments = float(data.get("num_comments") or 0)
        candidate.engagement_score = score * 0.35 + comments * 1.0 + max(0, 18 - rank)
        items.append(candidate)
    return items


def fetch_rss_feed(label: str, source_type: str, priority: int, url: str) -> list[Candidate]:
    xml_text = fetch_text(url)
    root = ET.fromstring(xml_text)
    items: list[Candidate] = []
    for rank, item in enumerate(iter_rss_entries(root), start=1):
        title = clean_title(item["title"])
        link = item["link"].strip()
        if not title or not link:
            continue
        published_at = item["published_at"]
        candidate = Candidate(
            title=title,
            url=link,
            source=label,
            published_at=published_at,
            source_type=source_type,
            source_priority=priority,
            raw={"rank": rank, "summary": item.get("summary", "")},
            time_basis=item.get("time_basis", "published_at"),
        )
        candidate.engagement_score = max(0.0, 22 - rank * 1.7)
        items.append(candidate)
    return items


def fetch_x_rss_candidates(account: str, weight: int) -> list[Candidate]:
    xml_text = fetch_text(f"https://nitter.net/{account}/rss")
    root = ET.fromstring(xml_text)
    items: list[Candidate] = []
    for rank, item in enumerate(root.findall("./channel/item"), start=1):
        title = clean_title(item.findtext("title", default=""))
        link = item.findtext("link", default="").strip()
        published_at, time_basis = resolve_rss_timestamp(item.findtext("pubDate", default=""))
        description = html_to_text(item.findtext("description", default=""))
        if description:
            title = clean_title(description)
        if not title or not link:
            continue
        candidate = Candidate(
            title=title,
            url=link,
            source=f"X / @{account}",
            published_at=published_at,
            source_type="x_rss",
            source_priority=weight,
            raw={"rank": rank, "account": account, "summary": description},
            time_basis=time_basis,
        )
        candidate.engagement_score = max(0.0, 20 - rank * 1.8)
        items.append(candidate)
    return items


def fetch_text(url: str) -> str:
    response = requests.get(url, timeout=REQUEST_TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT})
    response.raise_for_status()
    return response.text


def fetch_json(url: str) -> dict[str, Any]:
    response = requests.get(url, timeout=REQUEST_TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT})
    response.raise_for_status()
    return response.json()


def run_source_jobs(
    jobs: list[tuple[str, Any]],
    *,
    timeout_seconds: float,
    max_workers: int,
) -> list[Candidate]:
    if not jobs or timeout_seconds <= 0:
        return []

    candidates: list[Candidate] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(max_workers, len(jobs))) as executor:
        future_map = {executor.submit(job): name for name, job in jobs}
        try:
            for future in concurrent.futures.as_completed(future_map, timeout=timeout_seconds):
                name = future_map[future]
                try:
                    items = future.result()
                    LOGGER.debug("Source %s returned %s items", name, len(items))
                    candidates.extend(items)
                except Exception as exc:  # pragma: no cover
                    LOGGER.warning("Source %s failed: %s", name, exc)
        except concurrent.futures.TimeoutError:
            LOGGER.warning("Source collection timed out after %.1fs", timeout_seconds)
        finally:
            for future, name in future_map.items():
                if not future.done():
                    future.cancel()
                    LOGGER.info("Cancelled slow source: %s", name)
    return candidates


def iter_rss_entries(root: ET.Element) -> Iterable[dict[str, Any]]:
    channel_items = root.findall("./channel/item")
    if channel_items:
        for item in channel_items:
            published_at, time_basis = resolve_rss_timestamp(item.findtext("pubDate", default=""))
            yield {
                "title": item.findtext("title", default=""),
                "link": item.findtext("link", default=""),
                "summary": html_to_text(item.findtext("description", default="")),
                "published_at": published_at,
                "time_basis": time_basis,
            }
        return

    ns = {"atom": "http://www.w3.org/2005/Atom"}
    for entry in root.findall("./atom:entry", ns):
        published = entry.findtext("atom:published", default="", namespaces=ns) or entry.findtext("atom:updated", default="", namespaces=ns)
        link = ""
        link_element = entry.find("atom:link", ns)
        if link_element is not None:
            link = link_element.attrib.get("href", "")
        published_at, time_basis = resolve_iso_timestamp(published)
        summary = (
            entry.findtext("atom:summary", default="", namespaces=ns)
            or entry.findtext("atom:content", default="", namespaces=ns)
        )
        yield {
            "title": entry.findtext("atom:title", default="", namespaces=ns),
            "link": link,
            "summary": html_to_text(summary),
            "published_at": published_at,
            "time_basis": time_basis,
        }


def score_candidates(candidates: list[Candidate], *, now: datetime, window_minutes: int) -> list[Candidate]:
    scored: list[Candidate] = []
    for candidate in candidates:
        candidate.entity = extract_entity(candidate.title, candidate.source)
        candidate.category = classify_candidate(candidate.title)
        candidate.story_key = build_story_key(candidate.title, candidate.entity)
        if is_low_audience_candidate(
            candidate.title,
            candidate.category,
            candidate.entity,
            source=candidate.source,
            source_type=candidate.source_type,
        ):
            continue
        candidate.audience_score = compute_audience_score(candidate)
        candidate.heat_score = compute_heat_score(candidate, now=now, window_minutes=window_minutes)
        candidate.breakout_score = compute_breakout_score(candidate, now=now)
        candidate.sync_local_timestamp()
        scored.append(candidate)
    return dedupe_candidates(scored)


def prepare_candidates_for_review(
    candidates: list[Candidate],
    *,
    now: datetime,
    window_minutes: int,
) -> list[Candidate]:
    prepared: list[Candidate] = []
    for candidate in candidates:
        candidate.entity = extract_entity(candidate.title, candidate.source)
        candidate.category = classify_candidate(candidate.title)
        candidate.story_key = build_story_key(candidate.title, candidate.entity)
        candidate.audience_score = compute_audience_score(candidate)
        candidate.heat_score = compute_heat_score(candidate, now=now, window_minutes=window_minutes)
        candidate.breakout_score = compute_breakout_score(candidate, now=now)
        candidate.selected_section = None
        candidate.sync_local_timestamp()
        prepared.append(candidate)
    return dedupe_candidates(prepared)


def select_hot_items(
    candidates: list[Candidate],
    *,
    now: datetime,
    hot_count: int,
    window_minutes: int,
) -> list[Candidate]:
    selected: list[Candidate] = []
    selected_keys: set[str] = set()
    for candidate in sorted(candidates, key=lambda item: item.heat_score, reverse=True):
        age_minutes = (now - candidate.published_at).total_seconds() / 60
        is_recent = age_minutes <= window_minutes
        has_non_reddit_support = any(not source.lower().startswith("reddit") for source in candidate.observed_sources)
        ongoing_heat = (
            candidate.current_heat_signal
            and age_minutes <= RECENT_ONGOING_HEAT_MAX_AGE_HOURS * 60
            and candidate.heat_score >= 86
            and candidate.source_count >= 2
            and has_non_reddit_support
        )
        if not (is_recent or ongoing_heat):
            continue
        if candidate.story_key in selected_keys:
            continue
        candidate.selected_section = "hot"
        selected.append(candidate)
        selected_keys.add(candidate.story_key)
        if len(selected) >= hot_count:
            break

    if len(selected) < hot_count:
        for candidate in sorted(candidates, key=lambda item: item.heat_score, reverse=True):
            age_hours = (now - candidate.published_at).total_seconds() / 3600
            if age_hours > RECENT_ONGOING_HEAT_MAX_AGE_HOURS:
                continue
            if age_hours > (window_minutes / 60):
                has_non_reddit_support = any(not source.lower().startswith("reddit") for source in candidate.observed_sources)
                if candidate.source_count < 2 or not has_non_reddit_support:
                    continue
            if candidate.story_key in selected_keys:
                continue
            candidate.selected_section = "hot"
            selected.append(candidate)
            selected_keys.add(candidate.story_key)
            if len(selected) >= hot_count:
                break
    return selected


def select_watch_items(
    candidates: list[Candidate],
    *,
    hot_items: list[Candidate],
    now: datetime,
    watch_count: int,
) -> list[Candidate]:
    hot_story_keys = {item.story_key for item in hot_items}
    selected: list[Candidate] = []
    selected_keys: set[str] = set()
    for candidate in sorted(candidates, key=lambda item: item.breakout_score, reverse=True):
        if candidate.story_key in hot_story_keys or candidate.story_key in selected_keys:
            continue
        if candidate.source_type.startswith("reddit"):
            continue
        age_hours = (now - candidate.published_at).total_seconds() / 3600
        if age_hours > WATCH_LOOKBACK_HOURS:
            continue
        if candidate.breakout_score < 58:
            continue
        candidate.selected_section = "watch"
        selected.append(candidate)
        selected_keys.add(candidate.story_key)
        if len(selected) >= watch_count:
            break

    if len(selected) < watch_count:
        for candidate in sorted(candidates, key=lambda item: item.breakout_score, reverse=True):
            if candidate.story_key in hot_story_keys or candidate.story_key in selected_keys:
                continue
            if candidate.source_type.startswith("reddit"):
                continue
            candidate.selected_section = "watch"
            selected.append(candidate)
            selected_keys.add(candidate.story_key)
            if len(selected) >= watch_count:
                break
    return selected


def ensure_item_summaries(items: list[Candidate], *, section: str) -> None:
    for item in items:
        item.summary = build_summary(item, section=section)


def compute_audience_score(candidate: Candidate) -> float:
    category_score = CATEGORY_BASE_SCORES.get(candidate.category, CATEGORY_BASE_SCORES["general"])
    entity_score = ENTITY_WEIGHTS.get(candidate.entity, 0)
    source_score = SOURCE_BASE_SCORES.get(candidate.source_type, candidate.source_priority)
    keyword_bonus = 0
    lowered = candidate.title.lower()
    for keyword in GENERAL_AUDIENCE_KEYWORDS:
        if keyword in lowered:
            keyword_bonus += 3
    return category_score + entity_score + source_score + min(keyword_bonus, 18)


def compute_source_tier_bonus(candidate: Candidate) -> float:
    source_type_bonus = {
        "official_rss": 14.0,
        "x_rss": 13.0,
        "aggregator_rss": 12.0,
        "media_rss": 8.0,
        "google_news": 6.0,
        "hn_front_page": 5.0,
        "hn_recent": 3.0,
        "reddit_hot": 2.0,
        "reddit_new": 0.0,
    }.get(candidate.source_type, 4.0)
    source_label_bonus = 0.0
    if "Techmeme" in candidate.source:
        source_label_bonus += 4.0
    if candidate.source.startswith("X / @"):
        source_label_bonus += 2.0
    if any(label in candidate.source for label in ("Financial Times", "Wired", "CNBC")):
        source_label_bonus += 2.0
    return source_type_bonus + source_label_bonus


def compute_heat_score(candidate: Candidate, *, now: datetime, window_minutes: int) -> float:
    age_minutes = max(1.0, (now - candidate.published_at).total_seconds() / 60)
    freshness_score = max(0.0, 44 - (age_minutes / max(window_minutes, 1)) * 28)
    if candidate.current_heat_signal and age_minutes > window_minutes:
        freshness_score = max(freshness_score, 18)
    cross_source_bonus = min(max(candidate.source_count - 1, 0) * 9.0, 27.0)
    source_tier_bonus = compute_source_tier_bonus(candidate)
    return candidate.audience_score + candidate.engagement_score + freshness_score + cross_source_bonus + source_tier_bonus


def compute_breakout_score(candidate: Candidate, *, now: datetime) -> float:
    age_hours = max(0.1, (now - candidate.published_at).total_seconds() / 3600)
    recency_score = max(0.0, 26 - age_hours * 1.1)
    breakout_base = CATEGORY_BREAKOUT_SCORES.get(candidate.category, CATEGORY_BREAKOUT_SCORES["general"])
    official_bonus = 14 if candidate.source_type in {"official_rss", "x_rss"} else 0
    heat_penalty = min(candidate.engagement_score * 0.2, 18)
    cross_source_bonus = min(max(candidate.source_count - 1, 0) * 6.0, 18.0)
    source_tier_bonus = compute_source_tier_bonus(candidate)
    return (
        breakout_base
        + recency_score
        + ENTITY_WEIGHTS.get(candidate.entity, 0) * 0.45
        + official_bonus
        + cross_source_bonus
        + source_tier_bonus
        - heat_penalty
    )


def render_brief(hot_items: list[Candidate], watch_items: list[Candidate], *, now: datetime) -> str:
    lines: list[str] = [f"AI 热报 | {now.strftime('%Y-%m-%d %H:%M')}", "", "过去 2 小时最值得发的 5 条", ""]
    for index, item in enumerate(hot_items, start=1):
        lines.extend(
            [
                f"{index}. 标题：{item.localized_title()}",
                f"时间：{item.published_at_local or format_beijing_timestamp(item.effective_timestamp())}",
                f"简介：{item.summary}",
                f"来源：{item.source}",
                f"链接：{item.url}",
                "",
            ]
        )

    lines.extend(["接下来可能爆的 5 条", ""])
    for index, item in enumerate(watch_items, start=1):
        lines.extend(
            [
                f"{index}. 标题：{item.localized_title()}",
                f"时间：{item.published_at_local or format_beijing_timestamp(item.effective_timestamp())}",
                f"简介：{item.summary}",
                f"来源：{item.source}",
                f"链接：{item.url}",
                "",
            ]
        )

    return "\n".join(lines).strip() + "\n"


def sort_candidates_for_review(candidates: list[Candidate]) -> list[Candidate]:
    return sorted(
        candidates,
        key=lambda item: (
            item.review_score(),
            item.heat_score,
            item.breakout_score,
            item.source_count,
            item.engagement_score,
        ),
        reverse=True,
    )


def render_candidate_pool_note(
    candidates: list[Candidate],
    *,
    collection: CollectionResult,
    now: datetime,
    hot_count: int,
    watch_count: int,
) -> str:
    preview = candidates[:20]
    lines: list[str] = [
        f"AI 热报候选池 | {now.strftime('%Y-%m-%d %H:%M')}",
        "",
        "这是 Stage 1 候选池，不是最终发送版。",
        f"脚本和后续联网补抓都只负责往候选池补充内容，最终必须由 Codex 在 Stage 2 统一完成定量分 + 定性判断，再选出 {hot_count} 条热门和 {watch_count} 条待热门。",
        "",
        f"候选池规模：{collection.candidate_pool_size}",
        f"采集模式：{collection.collection_mode}",
        f"已完成批次：{', '.join(collection.source_batches_completed) if collection.source_batches_completed else '无'}",
        "",
        "优先复核的候选预览：",
        "",
    ]
    for index, item in enumerate(preview, start=1):
        lines.extend(
            [
                f"{index}. 标题：{item.localized_title()}",
                f"时间：{item.published_at_local or format_beijing_timestamp(item.effective_timestamp())}",
                f"简介：{item.summary}",
                f"来源：{item.source}",
                f"量化分：review={item.review_score()} / hot={round(item.heat_score, 2)} / watch={round(item.breakout_score, 2)}",
                f"链接：{item.url}",
                "",
            ]
        )
    if collection.stage2_web_source_hints:
        lines.extend(["建议第二阶段检查的网页：", ""])
        for item in collection.stage2_web_source_hints:
            lines.extend([f"- {item.name} | {item.url}", f"  原因：{item.reason}", ""])
    return "\n".join(lines).strip() + "\n"


def build_json_payload(
    *,
    candidate_pool: list[Candidate],
    collection: CollectionResult,
    generated_at: datetime,
    runtime_seconds: float,
    workspace: Path,
    hot_count: int,
    watch_count: int,
) -> dict[str, Any]:
    return {
        "generated_at": generated_at.isoformat(),
        "workspace": str(workspace),
        "runtime_seconds": round(runtime_seconds, 2),
        "collection_mode": collection.collection_mode,
        "collection_started_at": collection.collection_started_at.isoformat(),
        "collection_finished_at": collection.collection_finished_at.isoformat(),
        "collection_runtime_seconds": round(collection.runtime_seconds, 2),
        "candidate_pool_size": collection.candidate_pool_size,
        "collection_cycles": collection.collection_cycles,
        "source_batches_completed": collection.source_batches_completed,
        "structured_sources_used": collection.structured_sources_used,
        "stage2_web_sources_used": collection.stage2_web_sources_used,
        "stage2_web_source_hints": [item.to_dict() for item in collection.stage2_web_source_hints],
        "expanded_sources_used": collection.expanded_sources_used,
        "stage": "stage1_candidate_pool_ready",
        "selection_mode": "codex_stage2_only",
        "selection_status": "pending_codex_review",
        "final_selection_ready": False,
        "stage2_required_actions": [
            "Codex must add Stage 2 web findings into candidate_pool before final ranking.",
            "Codex must select hot_items and watch_items only after a unified quantitative and qualitative review.",
            "Codex must rewrite latest.txt and update latest.json before sending.",
        ],
        "requested_hot_count": hot_count,
        "requested_watch_count": watch_count,
        "candidate_pool": [item.to_dict() for item in candidate_pool],
        "hot_items": [],
        "watch_items": [],
    }


def dedupe_candidates(candidates: Iterable[Candidate]) -> list[Candidate]:
    best: dict[str, Candidate] = {}
    for candidate in candidates:
        key = candidate.story_key or build_story_key(candidate.title, candidate.entity)
        candidate.story_key = key
        current = best.get(key)
        score = candidate.heat_score + candidate.breakout_score + candidate.engagement_score
        if current is None:
            best[key] = candidate
            continue
        current_score = current.heat_score + current.breakout_score + current.engagement_score
        if score > current_score:
            best[key] = candidate
    return list(best.values())


def classify_candidate(title: str) -> str:
    lowered = title.lower()
    if any(keyword in lowered for keyword in ("lawsuit", "ban", "blocked", "copyright", "warning", "fake", "scam", "backlash")):
        return "controversy"
    if any(keyword in lowered for keyword in ("regulation", "regulator", "government", "policy", "eu", "senate", "bill")):
        return "regulation"
    if any(keyword in lowered for keyword in ("partnership", "partners", "funding", "raises", "raised", "acquires", "acquisition", "deal")):
        return "business"
    if any(keyword in lowered for keyword in ("interview", "says", "said", "warns", "predicts", "statement", "memo")):
        return "people"
    if any(keyword in lowered for keyword in ("demo", "viral", "showcase", "trailer", "video")):
        return "demo"
    if any(keyword in lowered for keyword in ("launch", "launched", "release", "released", "preview", "unveils", "announces", "rollout", "update")):
        return "product"
    return "general"


def extract_entity(title: str, source: str) -> str:
    title_lower = title.lower()
    for entity in ENTITY_WEIGHTS:
        if entity.lower() in title_lower:
            return entity
    source_lower = source.lower()
    for entity in ENTITY_WEIGHTS:
        if entity.lower() in source_lower:
            return entity
    return infer_entity_from_source(source)


def infer_entity_from_source(source: str) -> str:
    if source.startswith("X / @"):
        account = source.removeprefix("X / @")
        return {
            "sama": "Sam Altman",
            "OpenAI": "OpenAI",
            "AnthropicAI": "Anthropic",
            "googledeepmind": "Google DeepMind",
            "xai": "xAI",
        }.get(account, account)
    source_map = {
        "OpenAI News": "OpenAI",
        "Google AI Blog": "Google",
    }
    return source_map.get(source, source.split("/")[0].strip())


def is_low_audience_candidate(
    title: str,
    category: str,
    entity: str,
    *,
    source: str,
    source_type: str,
) -> bool:
    lowered = title.lower()
    source_lower = source.lower()
    technical_hits = sum(1 for keyword in TECHNICAL_EXCLUSION_KEYWORDS if keyword in lowered)
    audience_hits = sum(1 for keyword in GENERAL_AUDIENCE_KEYWORDS if keyword in lowered)
    strong_entity = entity in ENTITY_WEIGHTS and ENTITY_WEIGHTS.get(entity, 0) >= 24
    if any(keyword in source_lower for keyword in ACADEMIC_SOURCE_KEYWORDS):
        return True
    if source_type.startswith("reddit") and any(pattern in lowered for pattern in LOW_SIGNAL_REDDIT_PATTERNS):
        return True
    if category in {"product", "business", "people", "regulation", "controversy"}:
        return False
    if technical_hits >= 2 and audience_hits == 0 and not strong_entity:
        return True
    if "arxiv" in lowered and not strong_entity:
        return True
    return False


def looks_ai_related(title: str) -> bool:
    lowered = title.lower()
    return any(re.search(pattern, lowered) for pattern in AI_RELATED_PATTERNS)


def build_story_key(title: str, entity: str) -> str:
    normalized = re.sub(r"[^a-z0-9\s]", " ", title.lower())
    tokens = [token for token in normalized.split() if len(token) > 2 and token not in STOPWORDS]
    focus = tokens[:8]
    if entity:
        focus.insert(0, entity.lower().replace(" ", "-"))
    return "|".join(focus[:8]) or normalized.strip()


def extract_focus_phrase(title: str, entity: str) -> str:
    title = title.strip()
    parts = re.split(r"[:—\-|]", title)
    candidates = [part.strip() for part in parts if part.strip()]
    for candidate in candidates:
        if entity and entity.lower() in candidate.lower():
            continue
        if re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", candidate.lower()):
            continue
        candidate = localize_fragment(candidate)
        if 4 <= len(candidate) <= 64:
            return candidate
    if entity:
        stripped = re.sub(rf"(?i)^{re.escape(entity)}(?:'s)?\b", "", title).strip(" -:")
        stripped = re.sub(r"(?i)^(head of|head|chief|new|latest|report|says|said)\b", "", stripped).strip(" -:")
        stripped = localize_fragment(stripped)
        if 4 <= len(stripped) <= 64:
            return stripped
    match = re.search(r"\b([A-Z][A-Za-z0-9.+-]*(?:\s+[A-Z][A-Za-z0-9.+-]*){0,3})\b", title)
    if match:
        return localize_fragment(match.group(1))
    return localize_fragment(truncate_text(title, 32))


def localize_fragment(text: str) -> str:
    localized = f" {text} "
    for source, target in COMMON_LOCALIZATION_MAP.items():
        localized = re.sub(rf"(?i)\b{re.escape(source)}\b", target, localized)
    localized = re.sub(r"\s+", " ", localized).strip(" -:")
    return truncate_text(localized, 56)


def build_summary(item: Candidate, *, section: str) -> str:
    story_detail = extract_story_detail(item)
    if not story_detail:
        story_detail = rewrite_title_as_news(item.title, entity=item.entity)

    story_detail = normalize_sentence_end(story_detail)
    if section == "hot":
        return truncate_text(f"{story_detail} 这条消息在最近两小时里讨论度升得很快。", 110)
    if section == "watch":
        return truncate_text(f"{story_detail} 这条消息还没完全爆开，但已经有继续发酵的迹象。", 110)
    return truncate_text(f"{story_detail} 这条候选已经进入待复核候选池。", 110)


def extract_story_detail(item: Candidate) -> str:
    raw_text_candidates = [
        item.raw.get("summary", ""),
        item.raw.get("description", ""),
        item.raw.get("snippet", ""),
    ]
    for raw_text in raw_text_candidates:
        cleaned = clean_summary_seed(raw_text)
        if cleaned:
            return rewrite_title_as_news(cleaned, entity=item.entity)
    return ""


def clean_summary_seed(value: str) -> str:
    cleaned = html_to_text(value)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -:")
    cleaned = re.sub(r"^(By|Read more|Read the full story)\b.*$", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s*(Read more|Learn more|Continue reading)\.?$", "", cleaned, flags=re.I)
    return truncate_text(cleaned, 88).strip()


def rewrite_title_as_news(text: str, *, entity: str) -> str:
    localized = localize_fragment(text)
    localized = re.sub(r"\s+", " ", localized).strip(" -:")
    if not localized:
        return "这条新闻有了新进展"

    subject = entity or infer_entity_from_text(text) or "这条新闻"
    if subject != "这条新闻" and localized.lower().startswith(subject.lower()):
        sentence = localized
    else:
        sentence = f"{subject}{localized if localized.startswith(('发布', '宣布', '预览', '预告', '计划', '测试', '升级', '更新', '合作', '融资', '诉讼', '监管', '警告', '表示')) else '出现了新动态：' + localized}"

    sentence = re.sub(r"\s+", " ", sentence).strip(" -:")
    return truncate_text(sentence, 82)


def infer_entity_from_text(text: str) -> str:
    lowered = text.lower()
    for entity in ENTITY_WEIGHTS:
        if entity.lower() in lowered:
            return entity
    return ""


def normalize_sentence_end(text: str) -> str:
    stripped = text.strip()
    if not stripped:
        return ""
    if stripped[-1] in "。！？!?":
        return stripped
    return f"{stripped}。"


def clean_title(value: str) -> str:
    stripped = html_to_text(value)
    stripped = re.sub(r"\s+", " ", stripped).strip()
    stripped = re.sub(r"\s*-\s*(Reuters|TechCrunch|The Verge|Financial Times|Google News)$", "", stripped, flags=re.I)
    return stripped


def html_to_text(value: str) -> str:
    unescaped = html.unescape(value or "")
    without_tags = re.sub(r"<br\s*/?>", " ", unescaped, flags=re.I)
    without_tags = re.sub(r"<[^>]+>", " ", without_tags)
    return re.sub(r"\s+", " ", without_tags).strip()


def parse_rss_datetime(value: str) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    parsed = email.utils.parsedate_to_datetime(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def parse_iso_datetime(value: str) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    normalized = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def truncate_text(text: str, limit: int) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return text
    return text[: max(1, limit - 1)].rstrip() + "…"


def resolve_rss_timestamp(value: str) -> tuple[datetime, str]:
    if not value:
        return datetime.now(timezone.utc), "first_seen_at"
    return parse_rss_datetime(value), "published_at"


def resolve_iso_timestamp(value: str) -> tuple[datetime, str]:
    if not value:
        return datetime.now(timezone.utc), "first_seen_at"
    return parse_iso_datetime(value), "published_at"


def format_beijing_timestamp(value: datetime) -> str:
    return value.astimezone(BEIJING_TZ).strftime("%Y-%m-%d %H:%M (UTC+8)")


if __name__ == "__main__":
    raise SystemExit(main())
