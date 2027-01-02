#!/usr/bin/env python3
"""Unit tests for the Growth Intelligence Agent and Pre-Render Hook Optimizer Gate."""

from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import growth_intel_agent as growth  # noqa: E402
import script_optimizer_gate as opt  # noqa: E402


def test_composite_score_calculation_and_normalization():
    # raw = 4*10 (saves) + 4*5 (shares) + 3*4 (comments) + 1*20 (likes) = 40+20+12+20 = 92
    # normalized per 100 views at 1000 views = 9.2
    sc = growth.compute_composite_score(
        {"views": 1000, "reach": 850, "saves": 10, "shares": 5, "comments": 4, "likes": 20}
    )
    assert sc["raw_score"] == pytest.approx(92.0)
    assert sc["normalized_score"] == pytest.approx(9.2)
    assert sc["save_rate_pct"] == pytest.approx(1.0)
    assert sc["share_rate_pct"] == pytest.approx(0.5)

    # Zero views never divides by zero
    sc_zero = growth.compute_composite_score({"views": 0, "likes": 5, "saved": 2})
    assert sc_zero["raw_score"] == pytest.approx(13.0)
    assert sc_zero["normalized_score"] == 0.0

    # YouTube alternate field names (viewCount, likeCount, commentCount)
    sc_yt = growth.compute_composite_score({"viewCount": "500", "likeCount": "10", "commentCount": "5"})
    assert sc_yt["raw_score"] == pytest.approx(25.0)
    assert sc_yt["normalized_score"] == pytest.approx(5.0)


def test_top_and_bottom_pattern_ranking():
    items = [
        {"id": "1", "platform": "instagram", "title": "DP Climbing Stairs", "views": 1000, "saves": 30, "shares": 15, "comments": 5, "likes": 40},
        {"id": "2", "platform": "instagram", "title": "Merge Two Sorted Lists", "views": 1000, "saves": 22, "shares": 10, "comments": 4, "likes": 30},
        {"id": "3", "platform": "youtube", "title": "Gas Station Greedy", "views": 1000, "saves": 15, "shares": 8, "comments": 3, "likes": 25},
        {"id": "4", "platform": "youtube", "title": "Kadane Subarray", "views": 1000, "saves": 2, "shares": 1, "comments": 1, "likes": 8},
        {"id": "5", "platform": "instagram", "title": "Merge Intervals", "views": 1000, "saves": 1, "shares": 0, "comments": 1, "likes": 5},
        {"id": "6", "platform": "youtube", "title": "House Robber DP", "views": 1000, "saves": 0, "shares": 0, "comments": 0, "likes": 2},
    ]
    top, bottom = growth.rank_performers(items, top_n=3)
    assert [x["id"] for x in top] == ["1", "2", "3"]
    assert [x["id"] for x in bottom] == ["6", "5", "4"]

    patterns = growth.aggregate_pattern_performance(items)
    assert len(patterns) >= 4
    # Linked list & greedy beat arrays_two_pointers & intervals
    scores_by_cluster = {p["topic_cluster"]: p["avg_normalized_score"] for p in patterns}
    assert scores_by_cluster["linked_list"] > scores_by_cluster["arrays_two_pointers"]
    assert scores_by_cluster["greedy"] > scores_by_cluster["intervals"]


def test_growth_report_30_day_pruning_ignores_feedback_files():
    now = dt.datetime(2027, 1, 2, 12, 0, 0, tzinfo=dt.timezone.utc)
    files = [
        {"id": "1", "name": "growth_report_2026-11-20.json", "createdTime": "2026-11-20T04:00:00Z"},  # 43d old -> prune
        {"id": "2", "name": "growth_report_2026-12-01.json", "createdTime": "2026-12-01T04:00:00Z"},  # 32d old -> prune
        {"id": "3", "name": "growth_report_2026-12-20.json", "createdTime": "2026-12-20T04:00:00Z"},  # 13d old -> keep
        {"id": "4", "name": "growth_report_2027-01-02.json", "createdTime": "2027-01-02T04:00:00Z"},  # today -> keep
        {"id": "5", "name": "feedback_day01_2026-10-01.json", "createdTime": "2026-10-01T04:00:00Z"},  # NOT growth -> ignore
    ]
    expired = growth.find_expired_growth_reports(files, now_utc=now, retention_days=30)
    assert [f["id"] for f in expired] == ["1", "2"]


def test_graceful_fallback_without_credentials_or_drive_reports(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    ig_items, ig_meta, ig_skipped = growth.fetch_instagram_metrics("", "")
    assert ig_items == [] and ig_meta["available"] is False and len(ig_skipped) == 1

    yt_items, yt_meta, yt_skipped = growth.fetch_youtube_metrics("", "", "")
    assert yt_items == [] and yt_meta["available"] is False and len(yt_skipped) == 1

    report = growth.build_growth_report(
        ig_items, ig_meta, yt_items, yt_meta, ig_skipped + yt_skipped, previous_report=None
    )
    assert report["report_type"] == "growth_intel"
    assert len(report["next_topic_recommendations"]) >= 1
    assert len(report["hook_rules"]) >= 3
    md = growth.format_growth_summary_md(report)
    assert "Daily Growth Intelligence" in md
    assert "not configured" in md

    # Optimizer CLI also handles missing Drive reports gracefully and exits 0
    ep_path = tmp_path / "ep.json"
    ep_path.write_text(
        json.dumps(
            {
                "id": "day40_demo",
                "title": "Gas Station Greedy",
                "subtitle": "LeetCode #134",
                "steps": [
                    {"id": "s1_hook", "scene": "hook", "phaseLabel": "HOOK", "narration": "Why do 90% fail this loop question?", "caption": "Loop trap"},
                    {"id": "s2_question", "scene": "question", "phaseLabel": "QUESTION", "narration": "Find the valid start station.", "caption": "Find start"},
                    {"id": "s3_summary", "scene": "summary", "phaseLabel": "SUMMARY", "narration": "Save this greedy rule!", "caption": "Save it"},
                ],
                "youtube": {"description": "Full breakdown soon"},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["script_optimizer_gate.py", "--episode", str(ep_path), "--local-feedback-dir", str(tmp_path / "empty")],
    )
    assert opt.main() == 0


def test_optimizer_flags_hook_killers_missing_question_and_missing_cta():
    bad_ep = {
        "id": "day99_bad",
        "title": "Sliding Window Intro",
        "subtitle": "Arrays",
        "steps": [
            {
                "id": "s1_hook",
                "scene": "hook",
                "phaseLabel": "HOOK",
                "narration": "Day 99 of 30 today we are going to read a very long opening paragraph about an array problem with lots of extra filler words that slows down the viewer immediately before anything interesting happens.",
                "caption": "Intro",
            },
            {
                "id": "s2_brute",
                "scene": "brute_force",
                "phaseLabel": "BRUTE FORCE",
                "narration": "Check all pairs.",
                "caption": "Nested loops",
            },
            {
                "id": "s3_summary",
                "scene": "summary",
                "phaseLabel": "SUMMARY",
                "narration": "That is the algorithm.",
                "caption": "Done",
            },
        ],
        "youtube": {"description": "Simple walkthrough"},
    }
    res = opt.analyze_episode_retention(bad_ep)
    rules = {w["rule"] for w in res["warnings"]}
    assert "hook_starts_with_day_prefix" in rules
    assert "hook_too_long" in rules
    assert "hook_missing_cue" in rules
    assert "question_step_missing" in rules
    assert "missing_distribution_cta" in rules
    assert res["has_yt_longform_cta"] is False
    assert "YouTube" in res["longform_cta"]["cta_line"]


def test_optimizer_passes_clean_7_part_question_episode():
    good_ep = {
        "id": "day41_clean",
        "title": "Climbing Stairs DP",
        "subtitle": "Dynamic Programming • LeetCode #70",
        "steps": [
            {
                "id": "s1_hook",
                "scene": "hook",
                "phaseLabel": "HOOK",
                "narration": "Why do beginners get TLE on Climbing Stairs when the trick is just Fibonacci?",
                "caption": "Avoid TLE trap!",
            },
            {
                "id": "s2_question",
                "scene": "concept",
                "phaseLabel": "QUESTION",
                "narration": "Given n stairs, how many distinct ways to reach the top taking 1 or 2 steps?",
                "caption": "1 or 2 steps at a time",
            },
            {
                "id": "s3_summary",
                "scene": "summary",
                "phaseLabel": "SUMMARY",
                "narration": "Save this DP recurrence for interviews and share with a friend!",
                "caption": "Save & Share",
            },
            {
                "id": "s4_outro",
                "scene": "outro",
                "phaseLabel": "OUTRO",
                "narration": "Comment which DP problem you want next!",
                "caption": "Comment below",
            },
        ],
        "youtube": {"description": "Watch the full 16:9 DP Masterclass deep dive on YouTube."},
    }
    latest_growth = {
        "date_utc": "2027-01-02",
        "pattern_performance": [{"topic_cluster": "dp", "avg_normalized_score": 12.4}],
        "hook_rules": ["Keep hooks <= 26 words."],
    }
    res = opt.analyze_episode_retention(good_ep, latest_growth_report=latest_growth)
    assert res["warnings"] == []
    assert res["has_question_immediately"] is True
    assert res["has_distribution_cta"] is True
    assert res["has_yt_longform_cta"] is True
    assert res["topic_cluster"] == "dp"
    assert res["growth_context"]["cluster_status"] == "TOP WINNER CLUSTER"


def test_instagram_hashtag_cap_in_publish_and_optimizer():
    import publish as pub

    # <= 5 hashtags kept untouched
    ok_caption = "Master Dummy Node in 45s!\n#DSA #Python #LeetCode #Coding #Tech"
    cleaned_ok, orig_ok, kept_ok = pub.cap_instagram_hashtags(ok_caption)
    assert orig_ok == 5 and kept_ok == 5
    assert cleaned_ok == ok_caption

    # > 5 hashtags (including case-insensitive dup) trimmed cleanly to first 5 unique tags
    over_caption = "Save this trick!\n#DSA #dsa #Python #LeetCode #Coding #Interviews #Reels #Shorts"
    cleaned, orig, kept = pub.cap_instagram_hashtags(over_caption)
    assert orig == 8 and kept == 5
    assert pub.count_instagram_hashtags(cleaned) == 5
    assert "#DSA" in cleaned and "#Interviews" in cleaned
    assert "#Reels" not in cleaned and "#Shorts" not in cleaned

    # Optimizer flags >5 hashtags
    ep = {
        "id": "day42_tags",
        "title": "Binary Search on Rotated Array",
        "subtitle": "LeetCode #33",
        "instagram": {"caption": over_caption},
        "youtube": {"description": "Walkthrough"},
        "steps": [
            {"id": "s1_hook", "scene": "hook", "phaseLabel": "HOOK", "narration": "Why does standard binary search fail on rotated arrays?", "caption": "Rotated trap"},
            {"id": "s2_question", "scene": "question", "phaseLabel": "QUESTION", "narration": "Find target index in O(log n).", "caption": "Find target"},
            {"id": "s3_summary", "scene": "summary", "phaseLabel": "SUMMARY", "narration": "Save this rotated check!", "caption": "Save it"},
        ],
    }
    res = opt.analyze_episode_retention(ep)
    assert "ig_hashtags_exceed_cap" in {w["rule"] for w in res["warnings"]}
    assert res["ig_hashtag_count"] == 8
    assert res["topic_cluster"] == "binary_search"


def test_per_1k_rates_and_related_video_id_mapping(monkeypatch: pytest.MonkeyPatch):
    # Check rate-normalized saves_per_1k_views & sends_per_1k_views
    sc = growth.compute_composite_score({"views": 2500, "saves": 50, "shares": 25, "comments": 5, "likes": 100})
    assert sc["saves_per_1k_views"] == pytest.approx(20.0)
    assert sc["sends_per_1k_views"] == pytest.approx(10.0)

    # Zero-view safety
    sc0 = growth.compute_composite_score({"views": 0, "saves": 10, "shares": 5})
    assert sc0["saves_per_1k_views"] == 0.0
    assert sc0["sends_per_1k_views"] == 0.0

    # Binary search + Related Video ID extraction from real 16:9 YT item and env var
    monkeypatch.setenv("YT_LONGFORM_GREEDY_ID", "abc123greedy")
    yt_items = [
        {"platform": "youtube", "format": "longform_16x9", "id": "dpVid999", "title": "DP Masterclass", "views": 1200, "likes": 80, "comments": 10, "saves": 0, "shares": 0},
    ]
    ig_items = [
        {"platform": "instagram", "format": "reels", "id": "ig1", "title": "Climbing Stairs DP", "views": 1000, "likes": 40, "comments": 4, "saves": 30, "shares": 12},
        {"platform": "instagram", "format": "reels", "id": "ig2", "title": "Binary Search in Rotated Sorted Array", "views": 1000, "likes": 20, "comments": 2, "saves": 10, "shares": 5},
    ]
    report = growth.build_growth_report(ig_items, {"available": True, "followers_count": 82}, yt_items, {"available": True, "shorts_count": 0, "longform_count": 1}, [])
    assert report["channel_summary"]["saves_per_1k_views"] == pytest.approx(round((40 / 3200) * 1000.0, 2))
    assert report["channel_summary"]["sends_per_1k_views"] == pytest.approx(round((17 / 3200) * 1000.0, 2))
    assert report["longform_video_map"]["dp"] == "dpVid999"
    assert report["longform_video_map"]["greedy"] == "abc123greedy"
    assert "binary_search" in report["related_video_reminders"]
    assert "trees" in report["related_video_reminders"]
    assert "linked_list" in report["related_video_reminders"]

    md = growth.format_growth_summary_md(report)
    assert "Saves / 1K Views" in md
    assert "Sends / 1K Views" in md
    assert "dpVid999" in md
    assert "abc123greedy" in md

