#!/usr/bin/env python3
"""Unit tests for CoverCard topic routing, headline splitting, and frame-0 brightness gate."""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import apply_feedback_gate as gate  # noqa: E402
import cover_meta  # noqa: E402
import post_upload_audit as audit  # noqa: E402


@pytest.mark.parametrize(
    ("ep", "expected_topic", "expected_color"),
    [
        ({"id": "day01_two_pointers", "title": "Two Pointers", "subtitle": "Sorted array"}, "ARRAYS", "#22D3EE"),
        ({"id": "day20_reverse_linked_list", "title": "Reverse Linked List", "subtitle": "LC #206"}, "LINKED LIST", "#34D399"),
        ({"id": "day23_max_depth_tree", "title": "Max Depth of Binary Tree", "subtitle": "LeetCode #104"}, "TREES", "#FBBF24"),
        ({"id": "day25_number_of_islands", "title": "Number of Islands", "subtitle": "2D Grid DFS"}, "GRAPHS", "#C084FC"),
        ({"id": "day27_kth_largest_heap", "title": "Kth Largest Element", "subtitle": "Min-Heap"}, "HEAP", "#818CF8"),
        ({"id": "day29_climbing_stairs_dp", "title": "Climbing Stairs", "subtitle": "1D DP"}, "DP", "#FB7185"),
        ({"id": "day37_jump_game_greedy", "title": "Jump Game Greedy", "subtitle": "LeetCode #55"}, "GREEDY", "#FB923C"),
        ({"id": "day35_merge_intervals", "title": "Merge Intervals", "subtitle": "LC #56"}, "INTERVALS", "#FACC15"),
        ({"id": "day18_daily_temperatures", "title": "Daily Temperatures", "subtitle": "Monotonic Stack"}, "STACK", "#38BDF8"),
        ({"id": "day28_kadane_max_subarray", "title": "Kadane's Max Subarray", "subtitle": "Greedy / DP"}, "GREEDY", "#FB923C"),
    ],
)
def test_cover_topic_color_routing(ep: dict, expected_topic: str, expected_color: str):
    topic = cover_meta.resolve_cover_topic(ep)
    assert topic["key"] == expected_topic
    assert topic["accent"] == expected_color


def test_cover_headline_strips_day_prefix_and_balances_two_lines():
    raw = "Day 37/30: Jump Game Reach End (Greedy!)"
    cleaned = cover_meta.clean_cover_headline(raw)
    assert "day" not in cleaned.lower()
    assert cleaned == "Jump Game Reach End"

    split = cover_meta.split_headline_into_two_lines(cleaned)
    assert len(split["line1"]) >= 1
    assert len(split["line2"]) >= 1
    assert split["highlight"] in split["line2"]


def test_cover_leetcode_tag_extraction():
    assert cover_meta.extract_leetcode_tag({"title": "Max Depth", "subtitle": "DFS • LeetCode #104"}) == "LC #104"
    assert cover_meta.extract_leetcode_tag({"title": "Jump Game", "subtitle": "Greedy • LC #55"}) == "LC #55"
    assert cover_meta.extract_leetcode_tag({"title": "Two Pointers", "subtitle": "Pair Sum"}) is None


def test_frame0_brightness_gate_flags_dim_and_passes_bright_cover():
    # Dim faded frame (dark navy at ~20% opacity -> very low luminance & contrast)
    dim_frame = np.full((192, 108, 3), 8, dtype=np.uint8)
    dim_frame[80:110, 20:88] = 16
    res_dim = audit.evaluate_frame_brightness(dim_frame)
    assert res_dim["is_dim"] is True
    assert res_dim["mean_luma"] < audit.FRAME0_MIN_LUMA

    # Crisp high-contrast cover frame (rich navy + bright white headline + orange accent)
    bright_frame = np.full((192, 108, 3), (14, 26, 56), dtype=np.uint8)
    bright_frame[55:115, 16:92] = (245, 248, 255)
    bright_frame[30:44, 24:84] = (251, 146, 60)
    res_bright = audit.evaluate_frame_brightness(bright_frame)
    assert res_bright["is_dim"] is False
    assert res_bright["mean_luma"] >= audit.FRAME0_MIN_LUMA
    assert res_bright["contrast_std"] >= audit.FRAME0_MIN_CONTRAST_STD


def test_dim_frame_0_is_critical_regression_in_feedback_gate():
    now_str = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    reports = [
        {
            "episode": "day37",
            "timestamp_utc": now_str,
            "issues_found": [{"severity": "critical", "auto_rule": "dim_frame_0", "message": "luma=9.2"}],
        },
        {
            "episode": "day38",
            "timestamp_utc": now_str,
            "issues_found": [{"severity": "critical", "auto_rule": "dim_frame_0", "message": "luma=8.7"}],
        },
    ]
    analysis = gate.analyze_feedback_reports(reports, recurring_threshold=2)
    assert any(b["auto_rule"] == "dim_frame_0" for b in analysis["critical_blockers"])
