#!/usr/bin/env python3
"""Daily Growth Analytics Agent for ScriptWise (@stackbyankaj).

Pulls published Instagram Reels and YouTube Shorts / 16:9 long-form performance
metrics using existing repository secrets (gracefully skipping any metric
lacking API permission — never crashes the workflow).

Computes a composite distribution-weighted engagement score:
  weighted_raw = 4 * saves + 4 * shares + 3 * comments + 1 * likes
  normalized_score = (weighted_raw / views) * 100   (when views > 0)

Writes growth_report_<YYYY-MM-DD>.json to DRIVE_FEEDBACK_FOLDER_ID
(default: 12YKB_zl1iy41wm_WGFmvK5RkFRZrc9JW), prunes ONLY growth_report_*.json
files older than 30 days, and prints a clean Markdown report to
GITHUB_STEP_SUMMARY.
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import io
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import requests

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

DEFAULT_FEEDBACK_FOLDER_ID = "12YKB_zl1iy41wm_WGFmvK5RkFRZrc9JW"
IG_GRAPH_BASE = "https://graph.facebook.com/v22.0"
RETENTION_DAYS = 30

# Composite engagement score weights emphasizing IG/YT distribution signals
WEIGHT_SAVES = 4.0
WEIGHT_SHARES = 4.0
WEIGHT_COMMENTS = 3.0
WEIGHT_LIKES = 1.0

# Verified channel baseline (Jan 2, 2027)
CHANNEL_BASELINE = {
    "as_of_utc": "2027-01-02",
    "ig_followers": 79,
    "ig_30d_views": 16700,
    "ig_follow_conversion_pct": 0.47,
    "yt_ypp_deadline": "2027-02-01",
}

# Topic cluster -> matching 16:9 long-form deep dive CTA & Related Video ID mapping
TOPIC_LONGFORM_CTA_MAP: dict[str, dict[str, str]] = {
    "dp": {
        "cluster_label": "Dynamic Programming",
        "longform_title": "DP Masterclass (1D & 2D Grids, Memoization → Tabulation)",
        "cta_line": "Want the full DP pattern blueprint? Watch the 16:9 DP Masterclass on YouTube.",
        "env_key": "YT_LONGFORM_DP_ID",
    },
    "binary_search": {
        "cluster_label": "Binary Search",
        "longform_title": "Binary Search Mastery (Rotated Arrays & Answer Space)",
        "cta_line": "Stop getting off-by-one bugs in Binary Search — watch the 16:9 deep dive on YouTube.",
        "env_key": "YT_LONGFORM_BINARY_SEARCH_ID",
    },
    "trees": {
        "cluster_label": "Trees & BST",
        "longform_title": "Trees Deep Dive (DFS, BFS Level Order & BST Validation)",
        "cta_line": "Confused by recursion in trees? Check the full Trees visual breakdown on YouTube.",
        "env_key": "YT_LONGFORM_TREES_ID",
    },
    "graphs": {
        "cluster_label": "Graphs & Grids",
        "longform_title": "Graphs & Grid Flood-Fill Deep Dive (BFS/DFS Patterns)",
        "cta_line": "Struggling with graph traversals? Watch the 16:9 Graphs deep dive on YouTube.",
        "env_key": "YT_LONGFORM_GRAPHS_ID",
    },
    "linked_list": {
        "cluster_label": "Linked Lists",
        "longform_title": "Linked List Pointer Patterns (Dummy Node, Reverse & Cycle)",
        "cta_line": "Stop losing pointers in interviews — watch the Linked Lists deep dive on YouTube.",
        "env_key": "YT_LONGFORM_LINKED_LIST_ID",
    },
    "stack": {
        "cluster_label": "Stack & Monotonic Stack",
        "longform_title": "Stack & Monotonic Stack Interview Patterns",
        "cta_line": "Master Monotonic Stack end-to-end in our 16:9 YouTube deep dive.",
        "env_key": "YT_LONGFORM_STACK_ID",
    },
    "heap": {
        "cluster_label": "Heap & Priority Queue",
        "longform_title": "Top-K & Min/Max Heap Patterns Deep Dive",
        "cta_line": "See all Top-K heap variations visually in our 16:9 YouTube guide.",
        "env_key": "YT_LONGFORM_HEAP_ID",
    },
    "intervals": {
        "cluster_label": "Intervals & Sorting",
        "longform_title": "Merge Intervals & Sweep-Line Patterns Deep Dive",
        "cta_line": "Full interval overlap cheat sheet inside our 16:9 YouTube deep dive.",
        "env_key": "YT_LONGFORM_INTERVALS_ID",
    },
    "greedy": {
        "cluster_label": "Greedy Algorithms",
        "longform_title": "Greedy Intuition & Proof Patterns (Jump Game, Gas Station)",
        "cta_line": "Want to know WHEN greedy actually works? Watch the 16:9 Greedy breakdown on YouTube.",
        "env_key": "YT_LONGFORM_GREEDY_ID",
    },
    "arrays_two_pointers": {
        "cluster_label": "Arrays & Two Pointers",
        "longform_title": "Arrays, Sliding Window & Two Pointers Complete Roadmap",
        "cta_line": "Lock in all array interview patterns with our 16:9 YouTube deep dive.",
        "env_key": "YT_LONGFORM_ARRAYS_ID",
    },
    "general_dsa": {
        "cluster_label": "DSA Core Patterns",
        "longform_title": "ScriptWise DSA Pattern Masterclass (16:9 YouTube Deep Dive)",
        "cta_line": "Watch the matching 16:9 DSA pattern deep dive on YouTube for full intuition.",
        "env_key": "YT_LONGFORM_GENERAL_ID",
    },
}

_GROWTH_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})\.json$", re.IGNORECASE)
_ISO_DURATION_RE = re.compile(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")


def _safe_int(val: Any) -> int:
    try:
        return max(0, int(round(float(val))))
    except (TypeError, ValueError):
        return 0


def parse_iso8601_duration_sec(duration_str: str) -> int:
    """Convert YouTube ISO-8601 duration (e.g. 'PT1M12S') to seconds."""
    m = _ISO_DURATION_RE.match((duration_str or "").strip().upper())
    if not m:
        return 0
    hours = int(m.group(1) or 0)
    minutes = int(m.group(2) or 0)
    seconds = int(m.group(3) or 0)
    return hours * 3600 + minutes * 60 + seconds


def classify_topic_cluster(title: str, caption: str = "", item_id: str = "") -> str:
    """Classify a Reel, Short, long-form video, or episode JSON into a DSA topic cluster."""
    hay = f"{item_id} {title} {caption}".lower()
    if any(k in hay for k in ("climbing_stairs", "climbing stairs", "house_robber", "house robber", "coin_change", "coin change", "increasing_subsequence", "increasing subsequence", "knapsack", "memoization", "tabulation", "dynamic programming", " dp ")):
        return "dp"
    if re.search(r"\bdp\b|\blis\b", hay):
        return "dp"
    if any(k in hay for k in ("binary_search", "binary search", "rotated sorted", "search in rotated", "lower bound", "upper bound", "koko", "peak element", "bisect", "answer space")):
        return "binary_search"
    if any(k in hay for k in ("tree", "bst", "max_depth", "max depth", "level_order", "level order", "trie", "binary tree")):
        return "trees"
    if any(k in hay for k in ("island", "graph", "grid_graph", "flood", "dijkstra", "topological", "course schedule", "bfs", "dfs")):
        return "graphs"
    if any(k in hay for k in ("linked_list", "linked list", "cycle_detection", "cycle detection", "merge_two_sorted", "merge two sorted", "dummy node", "reverse list")):
        return "linked_list"
    if any(k in hay for k in ("stack", "parenthes", "daily_temp", "daily temp", "histogram", "monotonic")):
        return "stack"
    if any(k in hay for k in ("heap", "kth_largest", "kth largest", "priority queue", "priority_queue", "top_k", "top k")):
        return "heap"
    if any(k in hay for k in ("interval", "meeting room", "sweep line")):
        return "intervals"
    if any(k in hay for k in ("greedy", "jump_game", "jump game", "gas_station", "gas station", "candy", "lemonade")):
        return "greedy"
    if any(k in hay for k in ("two pointer", "two_pointer", "sliding window", "sliding_window", "kadane", "trapping rain", "rain water", "product except", "sort colors", "move zeroes", "subarray", "array")):
        return "arrays_two_pointers"
    return "general_dsa"


def get_longform_cta_for_cluster(
    cluster: str,
    longform_id_map: dict[str, str] | None = None,
) -> dict[str, str | None]:
    """Return cluster's matching 16:9 long-form metadata + resolved YouTube video ID/URL if configured."""
    base = dict(TOPIC_LONGFORM_CTA_MAP.get(cluster, TOPIC_LONGFORM_CTA_MAP["general_dsa"]))
    env_key = base["env_key"]

    resolved_id: str | None = None
    if longform_id_map and longform_id_map.get(cluster):
        resolved_id = str(longform_id_map[cluster]).strip() or None
    if not resolved_id:
        raw_map = os.environ.get("YT_LONGFORM_IDS_JSON", "").strip()
        if raw_map:
            try:
                parsed = json.loads(raw_map)
                if isinstance(parsed, dict) and parsed.get(cluster):
                    resolved_id = str(parsed[cluster]).strip() or None
            except json.JSONDecodeError:
                pass
    if not resolved_id:
        env_val = os.environ.get(env_key, "").strip()
        if env_val:
            resolved_id = env_val

    base["video_id"] = resolved_id
    base["video_url"] = f"https://youtube.com/watch?v={resolved_id}" if resolved_id else None
    base["related_video_reminder"] = (
        f"Link Related Video → `{resolved_id}` ({base['video_url']})"
        if resolved_id
        else f"Set `{env_key}` (or pair matching 16:9 video in YouTube Studio → Related Video)"
    )
    return base


def extract_longform_id_map(items: list[dict[str, Any]]) -> dict[str, str]:
    """Map each topic cluster to the top-viewed 16:9 YouTube long-form video ID discovered in items."""
    best: dict[str, tuple[int, str]] = {}
    for item in items:
        if item.get("platform") != "youtube" or item.get("format") != "longform_16x9":
            continue
        vid = str(item.get("id") or "").strip()
        if not vid:
            continue
        cluster = item.get("topic_cluster") or classify_topic_cluster(
            str(item.get("title") or ""), str(item.get("caption") or ""), vid
        )
        views = _safe_int(item.get("views"))
        if cluster not in best or views > best[cluster][0]:
            best[cluster] = (views, vid)
    return {k: v[1] for k, v in best.items()}


def compute_composite_score(metrics: dict[str, Any]) -> dict[str, float]:
    """Compute distribution-weighted composite engagement score and per-1K-view rates.

    Weights: saves (4x), shares (4x), comments (3x), likes (1x).
    Normalized per 100 views when views > 0, plus saves_per_1k_views and sends_per_1k_views.
    """
    views = _safe_int(metrics.get("views") if metrics.get("views") is not None else metrics.get("plays") if metrics.get("plays") is not None else metrics.get("viewCount"))
    reach = _safe_int(metrics.get("reach"))
    likes = _safe_int(metrics.get("likes") if metrics.get("likes") is not None else metrics.get("likeCount"))
    comments = _safe_int(metrics.get("comments") if metrics.get("comments") is not None else metrics.get("commentCount"))
    shares = _safe_int(metrics.get("shares"))
    saves = _safe_int(metrics.get("saves") if metrics.get("saves") is not None else metrics.get("saved"))

    raw_score = (
        WEIGHT_SAVES * saves
        + WEIGHT_SHARES * shares
        + WEIGHT_COMMENTS * comments
        + WEIGHT_LIKES * likes
    )
    if views > 0:
        normalized_score = (raw_score / views) * 100.0
        save_rate_pct = (saves / views) * 100.0
        share_rate_pct = (shares / views) * 100.0
        saves_per_1k_views = (saves / views) * 1000.0
        sends_per_1k_views = (shares / views) * 1000.0
    else:
        normalized_score = 0.0
        save_rate_pct = 0.0
        share_rate_pct = 0.0
        saves_per_1k_views = 0.0
        sends_per_1k_views = 0.0

    return {
        "views": views,
        "reach": reach,
        "likes": likes,
        "comments": comments,
        "shares": shares,
        "saves": saves,
        "raw_score": round(raw_score, 2),
        "normalized_score": round(normalized_score, 3),
        "save_rate_pct": round(save_rate_pct, 3),
        "share_rate_pct": round(share_rate_pct, 3),
        "saves_per_1k_views": round(saves_per_1k_views, 2),
        "sends_per_1k_views": round(sends_per_1k_views, 2),
    }


def enrich_and_score_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    scored: list[dict[str, Any]] = []
    for raw in items:
        item = dict(raw)
        score_data = compute_composite_score(item)
        item.update(score_data)
        if not item.get("topic_cluster"):
            item["topic_cluster"] = classify_topic_cluster(
                str(item.get("title") or ""),
                str(item.get("caption") or ""),
                str(item.get("id") or ""),
            )
        scored.append(item)
    return scored


def rank_performers(
    items: list[dict[str, Any]],
    top_n: int = 3,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (top_performers, bottom_performers) sorted by composite normalized score."""
    if not items:
        return [], []
    scored = enrich_and_score_items(items)
    ordered = sorted(
        scored,
        key=lambda x: (x["normalized_score"], x["raw_score"], x["views"]),
        reverse=True,
    )
    if len(ordered) <= 1:
        return ordered[:top_n], []
    top = ordered[:top_n]
    if len(ordered) >= 2 * top_n:
        bottom = list(reversed(ordered[-top_n:]))
    else:
        top_ids = {id(x) for x in top}
        tail = [x for x in ordered if id(x) not in top_ids]
        bottom = list(reversed(tail))
    return top, bottom


def aggregate_pattern_performance(
    items: list[dict[str, Any]],
    longform_id_map: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Aggregate average weighted score, totals, and per-1K rates per DSA topic cluster."""
    scored = enrich_and_score_items(items)
    id_map = longform_id_map if longform_id_map is not None else extract_longform_id_map(scored)
    groups: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for item in scored:
        groups[item["topic_cluster"]].append(item)

    summary: list[dict[str, Any]] = []
    for cluster, rows in groups.items():
        avg_norm = sum(r["normalized_score"] for r in rows) / len(rows)
        tot_views = sum(r["views"] for r in rows)
        tot_saves = sum(r["saves"] for r in rows)
        tot_shares = sum(r["shares"] for r in rows)
        cta = get_longform_cta_for_cluster(cluster, longform_id_map=id_map)
        summary.append(
            {
                "topic_cluster": cluster,
                "cluster_label": cta["cluster_label"],
                "matching_longform_video_id": cta["video_id"],
                "matching_longform_title": cta["longform_title"],
                "count": len(rows),
                "total_views": tot_views,
                "total_saves": tot_saves,
                "total_shares": tot_shares,
                "total_comments": sum(r["comments"] for r in rows),
                "total_likes": sum(r["likes"] for r in rows),
                "saves_per_1k_views": round((tot_saves / tot_views) * 1000.0, 2) if tot_views > 0 else 0.0,
                "sends_per_1k_views": round((tot_shares / tot_views) * 1000.0, 2) if tot_views > 0 else 0.0,
                "avg_normalized_score": round(avg_norm, 3),
            }
        )
    summary.sort(key=lambda r: (r["avg_normalized_score"], r["total_views"]), reverse=True)
    return summary


def build_recommendations_and_hook_rules(
    top_items: list[dict[str, Any]],
    bottom_items: list[dict[str, Any]],
    pattern_summary: list[dict[str, Any]],
    ig_meta: dict[str, Any],
) -> tuple[list[str], list[str]]:
    """Generate actionable next-topic recommendations and retention hook rules."""
    topic_recs: list[str] = []
    if pattern_summary:
        best = pattern_summary[0]
        cta = get_longform_cta_for_cluster(best["topic_cluster"])
        topic_recs.append(
            f"Double down on '{best['cluster_label']}' (avg weighted score {best['avg_normalized_score']:.2f}/100 views across {best['count']} post(s)) "
            f"and pin/link '{cta['longform_title']}' to drive YouTube watch hours before 2027-02-01."
        )
    if len(pattern_summary) >= 2:
        runner_up = pattern_summary[1]
        topic_recs.append(
            f"Pair '{runner_up['cluster_label']}' with high-save cheat-sheet summary cards (score {runner_up['avg_normalized_score']:.2f}/100 views)."
        )
    if bottom_items:
        weakest_cluster = bottom_items[0].get("topic_cluster", "general_dsa")
        weakest_label = get_longform_cta_for_cluster(weakest_cluster)["cluster_label"]
        topic_recs.append(
            f"Reframe '{weakest_label}' posts with a mistake/contrast hook and explicit visual diff instead of starting with a series counter."
        )
    if not topic_recs:
        topic_recs.append(
            "Collect live IG/YT metrics after the next published episode; prioritize high-save 7-part pattern breakdowns linking to 16:9 YouTube deep dives."
        )

    followers = ig_meta.get("followers_count")
    if isinstance(followers, int) and followers > 0:
        conv_note = (
            f"IG follower count is {followers} (baseline {CHANNEL_BASELINE['ig_followers']} on {CHANNEL_BASELINE['as_of_utc']}). "
            "Push Save/Share prompts in Summary/Outro to lift follow conversion above 0.5%."
        )
        topic_recs.append(conv_note)

    hook_rules = [
        "Never open s1_hook with 'Day X of' or a series number; lead with the problem tension in <= 26 words.",
        "Always include a curiosity, mistake, question, or contrast cue in s1_hook (e.g. 'why', 'galti', 'trap', 'vs', '?').",
        "Place a plain-language QUESTION step (scene='question' or phaseLabel='QUESTION') immediately after s1_hook.",
        "Close Summary/Outro with an explicit Save, Share, or Comment prompt (4x/4x/3x weighted distribution signals).",
        "Cross-link matching 16:9 YouTube deep dive inside description/pinned comment to accelerate watch hours before Feb 1, 2027.",
    ]
    return topic_recs, hook_rules


def find_expired_growth_reports(
    files: list[dict[str, Any]],
    now_utc: dt.datetime,
    retention_days: int = RETENTION_DAYS,
) -> list[dict[str, Any]]:
    """Return ONLY growth_report_*.json entries strictly older than retention_days."""
    cutoff = now_utc - dt.timedelta(days=retention_days)
    expired: list[dict[str, Any]] = []
    for f in files:
        name = str(f.get("name") or "")
        low = name.lower()
        if not low.startswith("growth_report_") or not low.endswith(".json"):
            continue
        file_dt: dt.datetime | None = None
        m = _GROWTH_DATE_RE.search(name)
        if m:
            try:
                file_dt = dt.datetime.strptime(m.group(1), "%Y-%m-%d").replace(tzinfo=dt.timezone.utc)
            except ValueError:
                file_dt = None
        if file_dt is None and f.get("createdTime"):
            try:
                raw_ts = str(f["createdTime"]).replace("Z", "+00:00")
                file_dt = dt.datetime.fromisoformat(raw_ts)
                if file_dt.tzinfo is None:
                    file_dt = file_dt.replace(tzinfo=dt.timezone.utc)
            except ValueError:
                file_dt = None
        if file_dt is not None and file_dt < cutoff:
            expired.append(f)
    return expired


def fetch_instagram_metrics(
    ig_user_id: str,
    ig_access_token: str,
    limit: int = 25,
) -> tuple[list[dict[str, Any]], dict[str, Any], list[str]]:
    """Fetch Instagram Reels/media metrics gracefully without raising on permission gaps."""
    items: list[dict[str, Any]] = []
    meta: dict[str, Any] = {"available": False, "followers_count": None, "media_count": None}
    skipped: list[str] = []

    if not ig_user_id or not ig_access_token:
        skipped.append("instagram: IG_USER_ID or IG_ACCESS_TOKEN not configured")
        return items, meta, skipped

    # Profile info (follower count)
    try:
        prof_resp = requests.get(
            f"{IG_GRAPH_BASE}/{ig_user_id}",
            params={
                "fields": "username,followers_count,media_count",
                "access_token": ig_access_token,
            },
            timeout=20,
        )
        if prof_resp.status_code == 200:
            pdata = prof_resp.json()
            meta["available"] = True
            meta["username"] = pdata.get("username")
            if pdata.get("followers_count") is not None:
                meta["followers_count"] = _safe_int(pdata.get("followers_count"))
            if pdata.get("media_count") is not None:
                meta["media_count"] = _safe_int(pdata.get("media_count"))
        else:
            skipped.append(f"instagram.profile: HTTP {prof_resp.status_code}")
    except Exception as exc:  # noqa: BLE001
        skipped.append(f"instagram.profile: {exc}")

    # Media list
    try:
        media_resp = requests.get(
            f"{IG_GRAPH_BASE}/{ig_user_id}/media",
            params={
                "fields": "id,caption,media_type,media_product_type,timestamp,permalink,like_count,comments_count",
                "limit": str(limit),
                "access_token": ig_access_token,
            },
            timeout=25,
        )
        if media_resp.status_code != 200:
            skipped.append(f"instagram.media: HTTP {media_resp.status_code}")
            return items, meta, skipped
        media_list = media_resp.json().get("data") or []
    except Exception as exc:  # noqa: BLE001
        skipped.append(f"instagram.media: {exc}")
        return items, meta, skipped

    meta["available"] = True
    insights_metric_sets = (
        "views,reach,likes,comments,shares,saved",
        "plays,reach,likes,comments,shares,saved",
        "reach,likes,comments,shares,saved",
    )
    insights_skipped_once = False

    for m in media_list:
        mid = str(m.get("id") or "")
        caption = str(m.get("caption") or "")
        first_line = caption.splitlines()[0].strip()[:90] if caption else f"IG Media {mid}"
        ins_vals: dict[str, int] = {}

        if mid:
            for metric_csv in insights_metric_sets:
                try:
                    ir = requests.get(
                        f"{IG_GRAPH_BASE}/{mid}/insights",
                        params={"metric": metric_csv, "access_token": ig_access_token},
                        timeout=15,
                    )
                    if ir.status_code == 200:
                        for row in ir.json().get("data") or []:
                            name = str(row.get("name") or "")
                            values = row.get("values") or []
                            if values:
                                ins_vals[name] = _safe_int(values[0].get("value"))
                        break
                    if ir.status_code in (400, 403):
                        continue
                except Exception as exc:  # noqa: BLE001
                    if not insights_skipped_once:
                        skipped.append(f"instagram.insights: {exc}")
                        insights_skipped_once = True
                    break
            else:
                if not insights_skipped_once:
                    skipped.append("instagram.insights: permission/metric unavailable on token (using public likes/comments fallback)")
                    insights_skipped_once = True

        views = ins_vals.get("views") if "views" in ins_vals else ins_vals.get("plays", 0)
        likes = ins_vals.get("likes") if "likes" in ins_vals else _safe_int(m.get("like_count"))
        comments = ins_vals.get("comments") if "comments" in ins_vals else _safe_int(m.get("comments_count"))
        items.append(
            {
                "platform": "instagram",
                "format": str(m.get("media_product_type") or m.get("media_type") or "REEL").lower(),
                "id": mid,
                "title": first_line,
                "caption": caption[:400],
                "url": m.get("permalink"),
                "published_at": m.get("timestamp"),
                "views": views,
                "reach": ins_vals.get("reach", 0),
                "likes": likes,
                "comments": comments,
                "shares": ins_vals.get("shares", 0),
                "saves": ins_vals.get("saved", 0),
            }
        )

    return items, meta, skipped


def fetch_youtube_metrics(
    client_id: str,
    client_secret: str,
    refresh_token: str,
    max_results: int = 30,
) -> tuple[list[dict[str, Any]], dict[str, Any], list[str]]:
    """Fetch YouTube Shorts & 16:9 long-form stats gracefully without failing on scope limits."""
    items: list[dict[str, Any]] = []
    meta: dict[str, Any] = {
        "available": False,
        "subscriber_count": None,
        "channel_view_count": None,
        "shorts_count": 0,
        "longform_count": 0,
    }
    skipped: list[str] = []

    if not all([client_id, client_secret, refresh_token]):
        skipped.append("youtube: YOUTUBE_CLIENT_ID / CLIENT_SECRET / REFRESH_TOKEN not configured")
        return items, meta, skipped

    try:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        creds = Credentials(
            token=None,
            refresh_token=refresh_token,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=client_id,
            client_secret=client_secret,
        )
        youtube = build("youtube", "v3", credentials=creds, cache_discovery=False)

        ch_resp = youtube.channels().list(mine=True, part="contentDetails,statistics").execute()
        channels = ch_resp.get("items") or []
        if not channels:
            skipped.append("youtube.channels: no channel returned for token")
            return items, meta, skipped

        ch = channels[0]
        meta["available"] = True
        ch_stats = ch.get("statistics") or {}
        if ch_stats.get("subscriberCount") is not None:
            meta["subscriber_count"] = _safe_int(ch_stats.get("subscriberCount"))
        if ch_stats.get("viewCount") is not None:
            meta["channel_view_count"] = _safe_int(ch_stats.get("viewCount"))

        uploads_id = ((ch.get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads")
        if not uploads_id:
            skipped.append("youtube.uploads: missing uploads playlist ID")
            return items, meta, skipped

        pl_resp = youtube.playlistItems().list(
            playlistId=uploads_id,
            part="contentDetails",
            maxResults=min(50, max(1, max_results)),
        ).execute()
        video_ids = [
            str((it.get("contentDetails") or {}).get("videoId") or "")
            for it in (pl_resp.get("items") or [])
        ]
        video_ids = [vid for vid in video_ids if vid]
        if not video_ids:
            return items, meta, skipped

        v_resp = youtube.videos().list(
            id=",".join(video_ids[:50]),
            part="snippet,contentDetails,statistics",
        ).execute()

        for v in v_resp.get("items") or []:
            vid = str(v.get("id") or "")
            snip = v.get("snippet") or {}
            stats = v.get("statistics") or {}
            cd = v.get("contentDetails") or {}
            title = str(snip.get("title") or "")
            desc = str(snip.get("description") or "")
            dur_sec = parse_iso8601_duration_sec(str(cd.get("duration") or ""))
            is_short = (0 < dur_sec <= 61) or ("#shorts" in title.lower()) or ("#shorts" in desc.lower())
            if is_short:
                meta["shorts_count"] += 1
            else:
                meta["longform_count"] += 1
            items.append(
                {
                    "platform": "youtube",
                    "format": "short" if is_short else "longform_16x9",
                    "id": vid,
                    "title": title,
                    "caption": desc[:300],
                    "url": f"https://youtube.com/shorts/{vid}" if is_short else f"https://youtube.com/watch?v={vid}",
                    "published_at": snip.get("publishedAt"),
                    "duration_sec": dur_sec,
                    "views": _safe_int(stats.get("viewCount")),
                    "reach": 0,
                    "likes": _safe_int(stats.get("likeCount")),
                    "comments": _safe_int(stats.get("commentCount")),
                    "shares": 0,
                    "saves": 0,
                }
            )
    except Exception as exc:  # noqa: BLE001
        skipped.append(f"youtube: permission/API unavailable ({type(exc).__name__}: {exc})")

    return items, meta, skipped


def fetch_previous_growth_report_from_drive(folder_id: str) -> dict[str, Any] | None:
    """Fetch the most recent growth_report_*.json from Drive to compute follower delta."""
    from googleapiclient.http import MediaIoBaseDownload
    import gdrive_queue

    service = gdrive_queue.build_drive_service()
    query = f"'{folder_id}' in parents and trashed = false"
    listing = (
        service.files()
        .list(
            q=query,
            pageSize=50,
            orderBy="createdTime desc",
            fields="files(id, name, createdTime)",
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
        )
        .execute()
    )
    candidates = [
        f
        for f in listing.get("files", [])
        if str(f.get("name") or "").lower().startswith("growth_report_")
        and str(f.get("name") or "").lower().endswith(".json")
    ]
    if not candidates:
        return None
    latest = sorted(candidates, key=lambda x: str(x.get("name") or ""), reverse=True)[0]
    req = service.files().get_media(fileId=latest["id"], supportsAllDrives=True)
    buf = io.BytesIO()
    downloader = MediaIoBaseDownload(buf, req)
    done = False
    while not done:
        _, done = downloader.next_chunk()
    return json.loads(buf.getvalue().decode("utf-8"))


def upload_and_prune_growth_reports(
    report_path: Path,
    remote_name: str,
    folder_id: str,
    retention_days: int = RETENTION_DAYS,
) -> tuple[str | None, int]:
    """Upload growth_report_<YYYY-MM-DD>.json and prune ONLY growth_report_*.json > 30 days."""
    from googleapiclient.http import MediaFileUpload
    import gdrive_queue

    service = gdrive_queue.build_drive_service()
    media = MediaFileUpload(str(report_path), mimetype="application/json", resumable=False)
    created = (
        service.files()
        .create(
            body={"name": remote_name, "parents": [folder_id]},
            media_body=media,
            fields="id, name",
            supportsAllDrives=True,
        )
        .execute()
    )
    uploaded_id = created.get("id")
    print(f"[GROWTH] Uploaded '{remote_name}' (id={uploaded_id}) to ScriptWise_Feedback ({folder_id}).", flush=True)

    query = f"'{folder_id}' in parents and trashed = false"
    listing = (
        service.files()
        .list(
            q=query,
            pageSize=100,
            fields="files(id, name, createdTime)",
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
        )
        .execute()
    )
    expired = find_expired_growth_reports(
        listing.get("files", []),
        now_utc=dt.datetime.now(dt.timezone.utc),
        retention_days=retention_days,
    )
    pruned = 0
    for old in expired:
        try:
            service.files().delete(fileId=old["id"], supportsAllDrives=True).execute()
            pruned += 1
            print(f"[GROWTH] Pruned expired growth report: {old.get('name')} ({old.get('id')})", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"[GROWTH] Warning: failed to prune {old.get('name')}: {exc}", file=sys.stderr, flush=True)
    return uploaded_id, pruned


def build_growth_report(
    ig_items: list[dict[str, Any]],
    ig_meta: dict[str, Any],
    yt_items: list[dict[str, Any]],
    yt_meta: dict[str, Any],
    skipped_metrics: list[str],
    previous_report: dict[str, Any] | None = None,
    now_utc: dt.datetime | None = None,
) -> dict[str, Any]:
    now = now_utc or dt.datetime.now(dt.timezone.utc)
    all_items = enrich_and_score_items(ig_items + yt_items)
    longform_video_map = extract_longform_id_map(all_items)
    top_3, bottom_3 = rank_performers(all_items, top_n=3)
    patterns = aggregate_pattern_performance(all_items, longform_id_map=longform_video_map)
    topic_recs, hook_rules = build_recommendations_and_hook_rules(top_3, bottom_3, patterns, ig_meta)

    cur_followers = ig_meta.get("followers_count")
    prev_followers = None
    if isinstance(previous_report, dict):
        prev_followers = ((previous_report.get("channel_summary") or {}).get("instagram") or {}).get("followers_count")
    if prev_followers is None:
        prev_followers = CHANNEL_BASELINE["ig_followers"]
    follower_delta = (cur_followers - prev_followers) if isinstance(cur_followers, int) else None

    total_views = sum(x["views"] for x in all_items)
    total_saves = sum(x["saves"] for x in all_items)
    total_shares = sum(x["shares"] for x in all_items)
    saves_per_1k = round((total_saves / total_views) * 1000.0, 2) if total_views > 0 else 0.0
    sends_per_1k = round((total_shares / total_views) * 1000.0, 2) if total_views > 0 else 0.0
    avg_score = round(sum(x["normalized_score"] for x in all_items) / len(all_items), 3) if all_items else 0.0

    # Build resolved Related Video pairing map for core clusters (DP, Binary Search, Greedy, Trees, Linked List)
    core_clusters = ("dp", "binary_search", "greedy", "trees", "linked_list")
    related_video_reminders = {
        c: get_longform_cta_for_cluster(c, longform_id_map=longform_video_map)
        for c in core_clusters
    }
    resolved_longform_map = {
        c: info["video_id"]
        for c, info in related_video_reminders.items()
        if info.get("video_id")
    }
    for k, v in longform_video_map.items():
        resolved_longform_map.setdefault(k, v)

    return {
        "report_type": "growth_intel",
        "date_utc": now.strftime("%Y-%m-%d"),
        "timestamp_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "weights": {
            "saves": WEIGHT_SAVES,
            "shares": WEIGHT_SHARES,
            "comments": WEIGHT_COMMENTS,
            "likes": WEIGHT_LIKES,
        },
        "baseline": CHANNEL_BASELINE,
        "channel_summary": {
            "instagram": {
                **ig_meta,
                "follower_delta": follower_delta,
                "previous_followers_ref": prev_followers,
                "posts_fetched": len(ig_items),
            },
            "youtube": {
                **yt_meta,
                "videos_fetched": len(yt_items),
            },
            "combined_posts_analyzed": len(all_items),
            "combined_views": total_views,
            "total_saves": total_saves,
            "total_shares": total_shares,
            "saves_per_1k_views": saves_per_1k,
            "sends_per_1k_views": sends_per_1k,
            "avg_weighted_score_per_100_views": avg_score,
        },
        "longform_video_map": resolved_longform_map,
        "related_video_reminders": related_video_reminders,
        "top_performers": top_3,
        "bottom_performers": bottom_3,
        "pattern_performance": patterns,
        "next_topic_recommendations": topic_recs,
        "hook_rules": hook_rules,
        "skipped_metrics": skipped_metrics,
        "items": all_items,
    }


def format_growth_summary_md(report: dict[str, Any]) -> str:
    cs = report.get("channel_summary") or {}
    ig = cs.get("instagram") or {}
    yt = cs.get("youtube") or {}
    lines = [
        f"### Daily Growth Intelligence — `{report.get('date_utc')}`",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Posts analyzed | **{cs.get('combined_posts_analyzed', 0)}** (IG: {ig.get('posts_fetched', 0)}, YT: {yt.get('videos_fetched', 0)} — Shorts: {yt.get('shorts_count', 0)}, 16:9: {yt.get('longform_count', 0)}) |",
        f"| IG Followers | **{ig.get('followers_count') if ig.get('followers_count') is not None else 'n/a'}** (delta: {ig.get('follower_delta') if ig.get('follower_delta') is not None else 'n/a'} vs {ig.get('previous_followers_ref')}) |",
        f"| Combined Views | **{cs.get('combined_views', 0):,}** |",
        f"| Saves / 1K Views | **{cs.get('saves_per_1k_views', 0.0):.2f}** ({cs.get('total_saves', 0)} saves) |",
        f"| Sends / 1K Views | **{cs.get('sends_per_1k_views', 0.0):.2f}** ({cs.get('total_shares', 0)} shares) |",
        f"| Avg Weighted Score (per 100 views) | **{cs.get('avg_weighted_score_per_100_views', 0.0):.2f}** (4×Saves + 4×Shares + 3×Comments + 1×Likes) |",
    ]

    top = report.get("top_performers") or []
    if top:
        lines.extend(
            [
                "",
                "#### Top 3 Winning Patterns",
                "| Platform | Topic | Title | Views | Saves/1K | Sends/1K | Comments | Likes | Score/100v |",
                "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for row in top:
            title_safe = str(row.get("title") or "")[:48].replace("|", "/")
            lines.append(
                f"| {row.get('platform')} | `{row.get('topic_cluster')}` | {title_safe} | {row.get('views', 0):,} | {row.get('saves_per_1k_views', 0.0):.1f} | {row.get('sends_per_1k_views', 0.0):.1f} | {row.get('comments', 0)} | {row.get('likes', 0)} | **{row.get('normalized_score', 0):.2f}** |"
            )

    bottom = report.get("bottom_performers") or []
    if bottom:
        lines.extend(
            [
                "",
                "#### Bottom 3 Underperformers",
                "| Platform | Topic | Title | Views | Saves/1K | Sends/1K | Comments | Likes | Score/100v |",
                "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for row in bottom:
            title_safe = str(row.get("title") or "")[:48].replace("|", "/")
            lines.append(
                f"| {row.get('platform')} | `{row.get('topic_cluster')}` | {title_safe} | {row.get('views', 0):,} | {row.get('saves_per_1k_views', 0.0):.1f} | {row.get('sends_per_1k_views', 0.0):.1f} | {row.get('comments', 0)} | {row.get('likes', 0)} | {row.get('normalized_score', 0):.2f} |"
            )

    rel_map = report.get("related_video_reminders") or {}
    if rel_map:
        lines.extend(
            [
                "",
                "#### YouTube 16:9 Related Video Mapping (pre-Feb 1, 2027)",
                "| Topic Cluster | Long-Form 16:9 Deep Dive | Video ID / Env Key |",
                "| --- | --- | --- |",
            ]
        )
        for cluster, info in rel_map.items():
            id_cell = f"`{info['video_id']}`" if info.get("video_id") else f"set `{info.get('env_key')}`"
            lines.append(f"| `{cluster}` | {info.get('longform_title')} | {id_cell} |")

    recs = report.get("next_topic_recommendations") or []
    if recs:
        lines.extend(["", "#### Next Topic Recommendations"])
        for r in recs:
            lines.append(f"- {r}")

    rules = report.get("hook_rules") or []
    if rules:
        lines.extend(["", "#### Active Hook & Retention Rules"])
        for hr in rules:
            lines.append(f"- {hr}")

    skipped = report.get("skipped_metrics") or []
    if skipped:
        lines.extend(["", "#### Skipped Metrics / API Notes"])
        for sk in skipped:
            lines.append(f"- {sk}")

    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Daily Growth Analytics Agent for ScriptWise (@stackbyankaj).")
    parser.add_argument(
        "--feedback-folder-id",
        default=os.environ.get("DRIVE_FEEDBACK_FOLDER_ID") or DEFAULT_FEEDBACK_FOLDER_ID,
    )
    parser.add_argument("--output", default=None, help="Optional local output path for growth report JSON.")
    parser.add_argument("--retention-days", type=int, default=RETENTION_DAYS)
    parser.add_argument("--limit", type=int, default=25, help="Max posts/videos to fetch per platform.")
    parser.add_argument("--skip-ig", action="store_true")
    parser.add_argument("--skip-yt", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="Skip Google Drive upload and pruning.")
    args = parser.parse_args()

    now_utc = dt.datetime.now(dt.timezone.utc)
    skipped_metrics: list[str] = []

    if args.skip_ig:
        ig_items, ig_meta = [], {"available": False, "followers_count": None, "media_count": None}
        skipped_metrics.append("instagram: skipped via --skip-ig")
    else:
        ig_items, ig_meta, ig_skipped = fetch_instagram_metrics(
            os.environ.get("IG_USER_ID", "").strip(),
            os.environ.get("IG_ACCESS_TOKEN", "").strip(),
            limit=args.limit,
        )
        skipped_metrics.extend(ig_skipped)

    if args.skip_yt:
        yt_items, yt_meta = [], {"available": False, "subscriber_count": None, "channel_view_count": None, "shorts_count": 0, "longform_count": 0}
        skipped_metrics.append("youtube: skipped via --skip-yt")
    else:
        yt_items, yt_meta, yt_skipped = fetch_youtube_metrics(
            os.environ.get("YOUTUBE_CLIENT_ID", "").strip(),
            os.environ.get("YOUTUBE_CLIENT_SECRET", "").strip(),
            os.environ.get("YOUTUBE_REFRESH_TOKEN", "").strip(),
            max_results=args.limit,
        )
        skipped_metrics.extend(yt_skipped)

    previous_report: dict[str, Any] | None = None
    if not args.dry_run and os.environ.get("GOOGLE_DRIVE_CREDENTIALS", "").strip():
        try:
            previous_report = fetch_previous_growth_report_from_drive(args.feedback_folder_id)
        except Exception as exc:  # noqa: BLE001
            skipped_metrics.append(f"drive.previous_growth_report: {exc}")

    report = build_growth_report(
        ig_items=ig_items,
        ig_meta=ig_meta,
        yt_items=yt_items,
        yt_meta=yt_meta,
        skipped_metrics=skipped_metrics,
        previous_report=previous_report,
        now_utc=now_utc,
    )

    date_str = now_utc.strftime("%Y-%m-%d")
    remote_name = f"growth_report_{date_str}.json"
    out_path = Path(args.output) if args.output else Path("out") / remote_name
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    summary_md = format_growth_summary_md(report)
    print(summary_md, flush=True)

    gh_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if gh_summary:
        with open(gh_summary, "a", encoding="utf-8") as fh:
            fh.write("\n" + summary_md)

    if not args.dry_run:
        if os.environ.get("GOOGLE_DRIVE_CREDENTIALS", "").strip():
            try:
                upload_and_prune_growth_reports(
                    report_path=out_path,
                    remote_name=remote_name,
                    folder_id=args.feedback_folder_id,
                    retention_days=args.retention_days,
                )
            except Exception as exc:  # noqa: BLE001
                print(
                    f"[GROWTH] Warning: Drive upload/prune skipped ({exc}). "
                    f"Ensure ScriptWise_Feedback ({args.feedback_folder_id}) is shared with the service account.",
                    file=sys.stderr,
                    flush=True,
                )
        else:
            print("[GROWTH] GOOGLE_DRIVE_CREDENTIALS not set; skipping Drive upload.", flush=True)
    else:
        print(f"[GROWTH] Dry-run complete. Report saved locally to {out_path}", flush=True)

    # Always exit 0 so missing optional API scopes never break the daily intelligence loop
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
