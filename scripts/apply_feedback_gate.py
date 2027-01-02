#!/usr/bin/env python3
"""Pre-render feedback gate for ScriptWise Shorts & Reels.

Downloads the last 30 days of feedback_*.json reports from DRIVE_FEEDBACK_FOLDER_ID
(gracefully skipping if empty or inaccessible), identifies recurring issues (>=2 reports),
writes a regression checklist into GITHUB_STEP_SUMMARY, and blocks broken builds early
on critical regressions.
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import io
import json
import os
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

DEFAULT_FEEDBACK_FOLDER_ID = "12YKB_zl1iy41wm_WGFmvK5RkFRZrc9JW"
LOOKBACK_DAYS = 30
RECURRING_THRESHOLD = 2

CRITICAL_AUTO_RULES = frozenset(
    {
        "audio_clipping",
        "sync_drift_gt_0_25s",
        "sfx_before_3_5s",
        "blank_or_solid_frame",
        "frozen_frame",
        "invalid_video_spec",
        "dim_frame_0",
        "cover_not_baked",
    }
)


def filter_recent_reports(
    reports: list[dict[str, Any]],
    now_utc: dt.datetime | None = None,
    lookback_days: int = LOOKBACK_DAYS,
) -> list[dict[str, Any]]:
    now = now_utc or dt.datetime.now(dt.timezone.utc)
    cutoff = now - dt.timedelta(days=lookback_days)
    recent: list[dict[str, Any]] = []
    for rep in reports:
        raw_ts = str(rep.get("timestamp_utc") or "").strip()
        if not raw_ts:
            recent.append(rep)
            continue
        try:
            parsed = dt.datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=dt.timezone.utc)
            if parsed >= cutoff:
                recent.append(rep)
        except ValueError:
            recent.append(rep)
    return recent


def analyze_feedback_reports(
    reports: list[dict[str, Any]],
    recurring_threshold: int = RECURRING_THRESHOLD,
) -> dict[str, Any]:
    """Aggregate recent QA reports and detect recurring issues & critical regressions."""
    rule_counts: collections.Counter[str] = collections.Counter()
    rule_severity: dict[str, str] = {}
    rule_examples: dict[str, str] = {}
    rule_episodes: dict[str, list[str]] = collections.defaultdict(list)

    for rep in reports:
        ep = str(rep.get("episode") or "unknown")
        seen_in_rep: set[str] = set()
        for issue in rep.get("issues_found") or []:
            rule = str(issue.get("auto_rule") or "").strip()
            if not rule or rule in seen_in_rep:
                continue
            seen_in_rep.add(rule)
            rule_counts[rule] += 1
            sev = str(issue.get("severity") or "warning").lower()
            if sev == "critical" or rule in CRITICAL_AUTO_RULES:
                rule_severity[rule] = "critical"
            else:
                rule_severity.setdefault(rule, sev)
            rule_examples.setdefault(rule, str(issue.get("message") or ""))
            rule_episodes[rule].append(ep)

    recurring: list[dict[str, Any]] = []
    critical_blockers: list[dict[str, Any]] = []
    for rule, count in rule_counts.most_common():
        if count >= recurring_threshold:
            entry = {
                "auto_rule": rule,
                "count": count,
                "severity": rule_severity.get(rule, "warning"),
                "episodes": rule_episodes[rule],
                "example": rule_examples.get(rule, ""),
            }
            recurring.append(entry)
            if entry["severity"] == "critical" or rule in CRITICAL_AUTO_RULES:
                critical_blockers.append(entry)

    return {
        "total_reports": len(reports),
        "recurring_issues": recurring,
        "critical_blockers": critical_blockers,
    }


def format_regression_checklist(analysis: dict[str, Any]) -> str:
    lines = ["### Pre-Render Feedback Gate — Regression Checklist"]
    lines.append(f"- Reports analyzed (last {LOOKBACK_DAYS} days): **{analysis['total_reports']}**")
    recurring = analysis["recurring_issues"]
    if not recurring:
        lines.append("- No recurring regressions detected across recent runs.")
        return "\n".join(lines) + "\n"

    for item in recurring:
        badge = "BLOCKING" if item["severity"] == "critical" else "WARN"
        eps = ", ".join(item["episodes"][:5])
        lines.append(
            f"- [{badge}] **`{item['auto_rule']}`** — seen in **{item['count']}** report(s) ({eps}): {item['example']}"
        )
    return "\n".join(lines) + "\n"


def fetch_feedback_reports_from_drive(folder_id: str, lookback_days: int = LOOKBACK_DAYS) -> list[dict[str, Any]]:
    from googleapiclient.http import MediaIoBaseDownload
    import gdrive_queue

    service = gdrive_queue.build_drive_service()
    query = f"'{folder_id}' in parents and trashed = false"
    listing = (
        service.files()
        .list(
            q=query,
            pageSize=100,
            orderBy="createdTime desc",
            fields="files(id, name, mimeType, createdTime)",
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
        )
        .execute()
    )
    files = [
        f
        for f in listing.get("files", [])
        if str(f.get("name") or "").lower().startswith("feedback_")
        and str(f.get("name") or "").lower().endswith(".json")
    ]
    if not files:
        return []

    reports: list[dict[str, Any]] = []
    for meta in files:
        request = service.files().get_media(fileId=meta["id"], supportsAllDrives=True)
        buf = io.BytesIO()
        downloader = MediaIoBaseDownload(buf, request)
        done = False
        while not done:
            _, done = downloader.next_chunk()
        try:
            reports.append(json.loads(buf.getvalue().decode("utf-8")))
        except json.JSONDecodeError:
            print(f"[GATE] Warning: skipping malformed JSON '{meta.get('name')}'", file=sys.stderr, flush=True)
    return filter_recent_reports(reports, lookback_days=lookback_days)


def load_local_reports(local_dir: Path, lookback_days: int = LOOKBACK_DAYS) -> list[dict[str, Any]]:
    reports: list[dict[str, Any]] = []
    for path in sorted(local_dir.glob("feedback_*.json")):
        try:
            reports.append(json.loads(path.read_text(encoding="utf-8")))
        except json.JSONDecodeError:
            print(f"[GATE] Warning: skipping malformed local report '{path.name}'", file=sys.stderr, flush=True)
    return filter_recent_reports(reports, lookback_days=lookback_days)


def main() -> int:
    parser = argparse.ArgumentParser(description="Pre-render QA feedback gate for ScriptWise Shorts.")
    parser.add_argument(
        "--feedback-folder-id",
        default=os.environ.get("DRIVE_FEEDBACK_FOLDER_ID") or DEFAULT_FEEDBACK_FOLDER_ID,
    )
    parser.add_argument("--local-dir", default=None, help="Optional local folder of feedback_*.json files (for tests/offline).")
    parser.add_argument("--lookback-days", type=int, default=LOOKBACK_DAYS)
    parser.add_argument("--recurring-threshold", type=int, default=RECURRING_THRESHOLD)
    parser.add_argument(
        "--warn-only",
        action="store_true",
        help="Log critical recurring regressions without returning exit code 1.",
    )
    args = parser.parse_args()

    reports: list[dict[str, Any]] = []
    if args.local_dir:
        local_path = Path(args.local_dir)
        if local_path.exists():
            reports = load_local_reports(local_path, lookback_days=args.lookback_days)
    elif os.environ.get("GOOGLE_DRIVE_CREDENTIALS", "").strip():
        try:
            reports = fetch_feedback_reports_from_drive(args.feedback_folder_id, lookback_days=args.lookback_days)
        except Exception as exc:  # noqa: BLE001
            print(
                f"[GATE] Feedback folder ({args.feedback_folder_id}) inaccessible or empty ({exc}); skipping gracefully.",
                flush=True,
            )
            return 0
    else:
        print("[GATE] GOOGLE_DRIVE_CREDENTIALS not set; skipping Drive feedback fetch.", flush=True)
        return 0

    analysis = analyze_feedback_reports(reports, recurring_threshold=args.recurring_threshold)
    summary_md = format_regression_checklist(analysis)
    print(summary_md, flush=True)

    gh_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if gh_summary:
        with open(gh_summary, "a", encoding="utf-8") as fh:
            fh.write("\n" + summary_md)

    blockers = analysis["critical_blockers"]
    if blockers and not args.warn_only:
        names = ", ".join(b["auto_rule"] for b in blockers)
        print(
            f"[GATE] BLOCKED: recurring critical regression(s) detected: {names}",
            file=sys.stderr,
            flush=True,
        )
        return 1

    print("[GATE] PASS: pre-render feedback gate cleared.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
