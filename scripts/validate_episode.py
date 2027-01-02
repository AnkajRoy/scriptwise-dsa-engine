#!/usr/bin/env python3
"""Strict pre-render validator for ScriptWise 9:16 Shorts episode JSON files.

Exits with code 1 and prints every missing/invalid field if any check fails,
preventing wasted Gemini TTS quota, Remotion renders, or broken uploads.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any


REQUIRED_TOP_LEVEL_KEYS = (
    "id",
    "dayLabel",
    "series",
    "handle",
    "title",
    "subtitle",
    "target",
    "array",
    "code",
    "outroRecipients",
    "steps",
    "youtube",
    "instagram",
)

REQUIRED_TOP_LEVEL_STRINGS = (
    "id",
    "dayLabel",
    "series",
    "handle",
    "title",
    "subtitle",
)

REQUIRED_STEP_KEYS = (
    "id",
    "scene",
    "phaseLabel",
    "title",
    "caption",
    "narration",
    "weight",
    "sfx",
    "activeLines",
)

REQUIRED_STEP_STRINGS = (
    "id",
    "scene",
    "phaseLabel",
    "title",
    "caption",
    "narration",
    "sfx",
)

KNOWN_SCENES = frozenset(
    {
        "hook",
        "question",
        "concept",
        "brute_force",
        "complexity_race",
        "optimal",
        "summary",
        "outro",
    }
)


def _is_non_empty_str(val: Any) -> bool:
    return isinstance(val, str) and val.strip() != ""


def _is_strict_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _is_finite_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val)


def _validate_complexity_bar(bar: Any, ctx: str, errors: list[str]) -> None:
    if not isinstance(bar, dict):
        errors.append(f"{ctx}: must be a JSON object")
        return

    if not _is_non_empty_str(bar.get("label")):
        errors.append(f"{ctx}.label: must be a non-empty string")

    # Schema A: {notation, displayOps, ratio, color, badge}
    a_issues: list[str] = []
    if not _is_non_empty_str(bar.get("notation")):
        a_issues.append("notation (non-empty str)")
    if not _is_non_empty_str(bar.get("displayOps")):
        a_issues.append("displayOps (non-empty str)")
    ratio = bar.get("ratio")
    if not (_is_finite_number(ratio) and 0.0 <= float(ratio) <= 1.0):
        a_issues.append("ratio (number in 0..1)")
    if not _is_non_empty_str(bar.get("color")):
        a_issues.append("color (non-empty str)")
    if not _is_non_empty_str(bar.get("badge")):
        a_issues.append("badge (non-empty str)")

    # Schema B (day11–day30): {value, detail, pct, tone}
    b_issues: list[str] = []
    if not _is_non_empty_str(bar.get("value")):
        b_issues.append("value (non-empty str)")
    if not _is_non_empty_str(bar.get("detail")):
        b_issues.append("detail (non-empty str)")
    pct = bar.get("pct")
    if not (_is_finite_number(pct) and 0.0 <= float(pct) <= 100.0):
        b_issues.append("pct (number in 0..100)")
    if not _is_non_empty_str(bar.get("tone")):
        b_issues.append("tone (non-empty str)")

    if a_issues and b_issues:
        errors.append(
            f"{ctx}: bar must match either "
            f"{{notation, displayOps, ratio, color, badge}} (missing/bad: {', '.join(a_issues)}) "
            f"OR {{value, detail, pct, tone}} (missing/bad: {', '.join(b_issues)})"
        )


def validate_episode(data: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["root: episode JSON must be an object"]

    # 1. Required top-level keys
    for key in REQUIRED_TOP_LEVEL_KEYS:
        if key not in data:
            errors.append(f"top-level '{key}': missing required key")

    for key in REQUIRED_TOP_LEVEL_STRINGS:
        if key in data and not _is_non_empty_str(data[key]):
            errors.append(f"top-level '{key}': must be a non-empty string")

    episode_array = data.get("array")
    if "array" in data:
        if not isinstance(episode_array, list) or len(episode_array) == 0:
            errors.append("top-level 'array': must be a non-empty list")

    # Code block
    code = data.get("code")
    code_line_count = 0
    if "code" in data:
        if not isinstance(code, dict):
            errors.append("code: must be an object with filename, language, and lines")
        else:
            if not _is_non_empty_str(code.get("filename")):
                errors.append("code.filename: missing or empty string")
            if not _is_non_empty_str(code.get("language")):
                errors.append("code.language: missing or empty string")
            lines = code.get("lines")
            if not isinstance(lines, list) or len(lines) == 0:
                errors.append("code.lines: must be a non-empty list")
            elif not all(isinstance(ln, str) for ln in lines):
                errors.append("code.lines: every line must be a string")
            else:
                code_line_count = len(lines)

    # outroRecipients
    if "outroRecipients" in data:
        recipients = data.get("outroRecipients")
        if not isinstance(recipients, list) or len(recipients) == 0:
            errors.append("outroRecipients: must be a non-empty list")

    # YouTube metadata + '->' check
    youtube = data.get("youtube")
    if "youtube" in data:
        if not isinstance(youtube, dict):
            errors.append("youtube: must be an object with title, description, tags, categoryId")
        else:
            for yk in ("title", "description"):
                val = youtube.get(yk)
                if not _is_non_empty_str(val):
                    errors.append(f"youtube.{yk}: missing or empty string")
                elif "->" in val:
                    errors.append(
                        f"youtube.{yk}: contains forbidden '->' (use '→' or 'to' instead)"
                    )
            tags = youtube.get("tags")
            if not isinstance(tags, list) or len(tags) == 0:
                errors.append("youtube.tags: must be a non-empty list")
            elif not all(_is_non_empty_str(t) for t in tags):
                errors.append("youtube.tags: every tag must be a non-empty string")
            cat_id = youtube.get("categoryId")
            if not (_is_non_empty_str(cat_id) or _is_strict_int(cat_id)):
                errors.append("youtube.categoryId: missing or invalid (expected non-empty string)")

    # Instagram metadata
    instagram = data.get("instagram")
    if "instagram" in data:
        if not isinstance(instagram, dict):
            errors.append("instagram: must be an object with caption")
        elif not _is_non_empty_str(instagram.get("caption")):
            errors.append("instagram.caption: missing or empty string")

    # 2–4. Steps validation
    steps = data.get("steps")
    if "steps" in data:
        if not isinstance(steps, list) or len(steps) == 0:
            errors.append("steps: must be a non-empty list")
        else:
            for idx, step in enumerate(steps):
                sctx = f"steps[{idx}]"
                if not isinstance(step, dict):
                    errors.append(f"{sctx}: must be a JSON object")
                    continue
                if _is_non_empty_str(step.get("id")):
                    sctx = f"steps[{idx}] ({step['id']})"

                # Required keys per step
                for sk in REQUIRED_STEP_KEYS:
                    if sk not in step:
                        errors.append(f"{sctx}.{sk}: missing required key")

                for sk in REQUIRED_STEP_STRINGS:
                    if sk in step and not _is_non_empty_str(step[sk]):
                        errors.append(f"{sctx}.{sk}: must be a non-empty string")

                if "weight" in step:
                    w = step["weight"]
                    if not (_is_finite_number(w) and float(w) > 0):
                        errors.append(f"{sctx}.weight: must be a positive number (got {w!r})")

                # activeLines check (all ints within 1..len(code.lines))
                if "activeLines" in step:
                    al = step["activeLines"]
                    if not isinstance(al, list):
                        errors.append(f"{sctx}.activeLines: must be a list of ints")
                    else:
                        for li, line_no in enumerate(al):
                            if not _is_strict_int(line_no):
                                errors.append(
                                    f"{sctx}.activeLines[{li}]: must be an int (got {line_no!r})"
                                )
                            elif code_line_count > 0 and not (1 <= line_no <= code_line_count):
                                errors.append(
                                    f"{sctx}.activeLines[{li}]: {line_no} out of range 1..{code_line_count}"
                                )

                # Effective array for pointer bounds check
                step_array = step.get("array")
                if step_array is not None:
                    if not isinstance(step_array, list) or len(step_array) == 0:
                        errors.append(f"{sctx}.array: must be a non-empty list when provided")
                        eff_array: list[Any] = []
                    else:
                        eff_array = step_array
                elif isinstance(episode_array, list):
                    eff_array = episode_array
                else:
                    eff_array = []

                # Pointer index / prevIndex bounds check
                pointers = step.get("pointers")
                if pointers is not None:
                    if not isinstance(pointers, list):
                        errors.append(f"{sctx}.pointers: must be a list")
                    else:
                        max_idx = len(eff_array) - 1
                        for pi, ptr in enumerate(pointers):
                            pctx = f"{sctx}.pointers[{pi}]"
                            if not isinstance(ptr, dict):
                                errors.append(f"{pctx}: must be a JSON object")
                                continue
                            if "index" not in ptr:
                                errors.append(f"{pctx}.index: missing required key")
                            elif not _is_strict_int(ptr["index"]):
                                errors.append(
                                    f"{pctx}.index: must be an int (got {ptr['index']!r})"
                                )
                            elif max_idx >= 0 and not (0 <= ptr["index"] <= max_idx):
                                errors.append(
                                    f"{pctx}.index: {ptr['index']} out of range 0..{max_idx}"
                                )

                            if "prevIndex" in ptr and ptr["prevIndex"] is not None:
                                if not _is_strict_int(ptr["prevIndex"]):
                                    errors.append(
                                        f"{pctx}.prevIndex: must be an int (got {ptr['prevIndex']!r})"
                                    )
                                elif max_idx >= 0 and not (0 <= ptr["prevIndex"] <= max_idx):
                                    errors.append(
                                        f"{pctx}.prevIndex: {ptr['prevIndex']} out of range 0..{max_idx}"
                                    )

                # Complexity race / complexity object validation
                has_comp_scene = step.get("scene") == "complexity_race"
                has_comp_obj = "complexity" in step and step.get("complexity") is not None
                if has_comp_scene or has_comp_obj:
                    comp = step.get("complexity")
                    if not isinstance(comp, dict):
                        errors.append(
                            f"{sctx}.complexity: required object for scene='complexity_race'"
                        )
                    else:
                        bars = comp.get("bars")
                        if not isinstance(bars, list) or len(bars) == 0:
                            errors.append(f"{sctx}.complexity.bars: must be a non-empty list")
                        else:
                            for bi, bar in enumerate(bars):
                                _validate_complexity_bar(
                                    bar, f"{sctx}.complexity.bars[{bi}]", errors
                                )

    return errors


def check_visual_narration_parity(data: dict[str, Any]) -> list[str]:
    """Return parity warnings when narration references dual/paired inputs or ComplexityRace bars lack ops text."""
    warnings: list[str] = []
    if not isinstance(data, dict):
        return warnings

    steps = data.get("steps") or []
    narration_blob = " ".join(str(s.get("narration") or "") for s in steps if isinstance(s, dict)).lower()
    desc_blob = str(((data.get("youtube") or {}).get("description") or "")).lower()
    combined = f"{data.get('id', '')} {data.get('title', '')} {narration_blob} {desc_blob}".lower()

    # Check dual linked-list merge parity
    mentions_dual_ll = any(k in narration_blob for k in ("two sorted", "do sorted")) or (
        bool(re.search(r"\bl1\b", narration_blob)) and bool(re.search(r"\bl2\b", narration_blob))
    )
    has_dual_ll_data = bool(data.get("list1") and data.get("list2")) or (
        "merge" in str(data.get("id", "")).lower() or "merge" in str(data.get("title", "")).lower()
    )
    if mentions_dual_ll and not has_dual_ll_data:
        warnings.append(
            "parity: narration references dual lists (l1/l2 or two sorted) without list1/list2 visual data"
        )

    # Check paired gas/cost parity
    mentions_gas_cost = bool(re.search(r"\bgas\b", narration_blob)) and bool(re.search(r"\bcost\b", narration_blob))
    has_explicit_gas_cost = bool(data.get("gas") and data.get("cost")) or bool(data.get("pairedArrays"))
    extractable_gas_cost = (
        ("gas =" in combined and "cost =" in combined)
        or ("gas equals" in combined and "cost equals" in combined)
        or "gas_station" in str(data.get("id", "")).lower()
    )
    if mentions_gas_cost and not (has_explicit_gas_cost or extractable_gas_cost):
        warnings.append(
            "parity: narration references gas & cost without explicit or parseable paired arrays"
        )

    # Check ComplexityRace bars have visible ops text
    for idx, step in enumerate(steps):
        if not isinstance(step, dict):
            continue
        if step.get("scene") == "complexity_race" or step.get("complexity"):
            comp = step.get("complexity") or {}
            for bi, bar in enumerate(comp.get("bars") or []):
                if not isinstance(bar, dict):
                    continue
                visible = any(
                    _is_non_empty_str(bar.get(k))
                    for k in ("displayOps", "detail", "notation", "value")
                )
                if not visible:
                    warnings.append(
                        f"parity: steps[{idx}].complexity.bars[{bi}] missing visible displayOps/detail/notation"
                    )
    return warnings


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Strictly validate a ScriptWise 9:16 Shorts episode JSON before TTS/render/publish."
    )
    parser.add_argument(
        "episode_pos",
        nargs="?",
        help="Path to episode JSON file",
    )
    parser.add_argument(
        "--episode",
        dest="episode_opt",
        help="Path to episode JSON file",
    )
    args = parser.parse_args()
    ep_str = args.episode_opt or args.episode_pos
    if not ep_str:
        print("[VALIDATE] ERROR: Please provide an episode JSON path (--episode <path>).", file=sys.stderr, flush=True)
        return 1

    ep_path = Path(ep_str)
    if not ep_path.exists():
        print(f"[VALIDATE] ERROR: Episode file not found: {ep_path}", file=sys.stderr, flush=True)
        return 1

    try:
        data = json.loads(ep_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"[VALIDATE] FAIL: Invalid JSON in {ep_path}: {exc}", file=sys.stderr, flush=True)
        return 1

    errors = validate_episode(data)
    if errors:
        print(f"[VALIDATE] FAIL ({len(errors)} error(s)) in {ep_path}:", file=sys.stderr, flush=True)
        for idx, err in enumerate(errors, start=1):
            print(f"  {idx}. {err}", file=sys.stderr, flush=True)
        return 1

    parity_warnings = check_visual_narration_parity(data)
    for pw in parity_warnings:
        print(f"[VALIDATE] PARITY WARNING: {pw}", flush=True)

    step_count = len(data.get("steps") or [])
    print(
        f"[VALIDATE] PASS: {ep_path} (id={data.get('id')}, steps={step_count}, "
        f"array_len={len(data.get('array') or [])}, code_lines={len((data.get('code') or {}).get('lines') or [])}, "
        f"parity_warnings={len(parity_warnings)})",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
