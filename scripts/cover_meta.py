#!/usr/bin/env python3
"""Topic-color routing and headline formatting helpers for ScriptWise CoverCard."""

from __future__ import annotations

import re
from typing import Any

COVER_TOPIC_STYLES: dict[str, dict[str, str]] = {
    "ARRAYS": {"key": "ARRAYS", "accent": "#22D3EE", "icon": "[ ]"},
    "LINKED LIST": {"key": "LINKED LIST", "accent": "#34D399", "icon": "●→●"},
    "TREES": {"key": "TREES", "accent": "#FBBF24", "icon": "╱╲"},
    "GRAPHS": {"key": "GRAPHS", "accent": "#C084FC", "icon": "◈—◈"},
    "HEAP": {"key": "HEAP", "accent": "#818CF8", "icon": "▲"},
    "DP": {"key": "DP", "accent": "#FB7185", "icon": "dp[]"},
    "GREEDY": {"key": "GREEDY", "accent": "#FB923C", "icon": "⚡"},
    "INTERVALS": {"key": "INTERVALS", "accent": "#FACC15", "icon": "━═━"},
    "STACK": {"key": "STACK", "accent": "#38BDF8", "icon": "≡"},
}

_STOP_WORDS = frozenset({"of", "the", "a", "an", "in", "to", "and", "or", "for", "with"})


def resolve_cover_topic(episode: dict[str, Any]) -> dict[str, str]:
    """Map an episode dict to its color-coded CoverCard topic style."""
    hay = " ".join(
        str(episode.get(k) or "") for k in ("id", "title", "subtitle", "visualType")
    ).lower()

    if any(
        k in hay
        for k in (
            "greedy",
            "jump_game",
            "jump game",
            "gas_station",
            "gas station",
            "candy",
            "lemonade",
            "assign cookies",
        )
    ):
        return COVER_TOPIC_STYLES["GREEDY"]
    if "interval" in hay or "meeting room" in hay:
        return COVER_TOPIC_STYLES["INTERVALS"]
    if any(
        k in hay
        for k in (
            "island",
            "graph",
            "grid_graph",
            "flood",
            "dijkstra",
            "topological",
            "course schedule",
        )
    ):
        return COVER_TOPIC_STYLES["GRAPHS"]
    if any(
        k in hay
        for k in (
            "tree",
            "bst",
            "max_depth",
            "max depth",
            "level_order",
            "level order",
            "trie",
        )
    ):
        return COVER_TOPIC_STYLES["TREES"]
    if any(
        k in hay
        for k in (
            "heap",
            "kth_largest",
            "kth largest",
            "priority queue",
            "priority_queue",
        )
    ):
        return COVER_TOPIC_STYLES["HEAP"]
    if any(
        k in hay
        for k in (
            "linked_list",
            "linked list",
            "cycle_detection",
            "cycle detection",
            "merge_two_sorted",
            "merge two sorted",
        )
    ):
        return COVER_TOPIC_STYLES["LINKED LIST"]
    if "kadane" not in hay and (
        any(
            k in hay
            for k in (
                "climbing_stairs",
                "climbing stairs",
                "house_robber",
                "house robber",
                "coin_change",
                "coin change",
                "increasing_subsequence",
                "increasing subsequence",
                "knapsack",
            )
        )
        or re.search(r"\bdp\b", hay)
        or re.search(r"\blis\b", hay)
    ):
        return COVER_TOPIC_STYLES["DP"]
    if any(
        k in hay
        for k in (
            "stack",
            "parenthes",
            "daily_temp",
            "daily temp",
            "histogram",
        )
    ):
        return COVER_TOPIC_STYLES["STACK"]
    return COVER_TOPIC_STYLES["ARRAYS"]


def clean_cover_headline(raw_title: str) -> str:
    t = str(raw_title or "DSA Trick").strip()
    t = re.sub(r"^day\s*\d+\s*(?:/\s*\d+|of\s+\d+)?\s*[:\-•|]?\s*", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\s*\([^)]*\)\s*$", "", t).strip()
    return t or "DSA Pattern"


def split_headline_into_two_lines(headline: str) -> dict[str, Any]:
    words = [w for w in str(headline or "").split() if w]
    if len(words) <= 1:
        return {"line1": words, "line2": [], "highlight": words[0] if words else ""}
    if len(words) == 2:
        return {"line1": [words[0]], "line2": [words[1]], "highlight": words[1]}
    best_split = (len(words) + 1) // 2
    best_diff = 10**9
    for i in range(1, len(words)):
        diff = abs(len(" ".join(words[:i])) - len(" ".join(words[i:])))
        if diff < best_diff:
            best_diff = diff
            best_split = i
    line1 = words[:best_split]
    line2 = words[best_split:]
    highlight = line2[-1]
    for w in reversed(line2):
        clean = re.sub(r"[^a-z0-9]", "", w.lower())
        if len(clean) >= 2 and clean not in _STOP_WORDS:
            highlight = w
            break
    return {"line1": line1, "line2": line2, "highlight": highlight}


def extract_leetcode_tag(episode: dict[str, Any]) -> str | None:
    text = f"{episode.get('title', '')} {episode.get('subtitle', '')}"
    m = re.search(r"(?:leetcode|lc)\s*#?\s*(\d+)", text, flags=re.IGNORECASE)
    return f"LC #{m.group(1)}" if m else None


def resolve_cover_metadata(episode: dict[str, Any]) -> dict[str, Any]:
    topic = resolve_cover_topic(episode)
    clean_title = clean_cover_headline(str(episode.get("title") or ""))
    split = split_headline_into_two_lines(clean_title)
    return {
        "topic": topic,
        "leetcode_tag": extract_leetcode_tag(episode),
        "headline": clean_title,
        "line1": split["line1"],
        "line2": split["line2"],
        "highlight": split["highlight"],
    }
