#!/usr/bin/env python3
"""Pre-render Hook & Retention Optimizer Gate for ScriptWise Shorts & Reels.

Runs automatically right before audio generation/rendering alongside
apply_feedback_gate.py. Reads the latest growth_report_*.json and last 30 days
of feedback_*.json from DRIVE_FEEDBACK_FOLDER_ID (skips gracefully if empty or
inaccessible), checks every queued episode JSON for retention killers, and
prints actionable improvement notes + the matching 16:9 YouTube deep dive CTA
reminder into GITHUB_STEP_SUMMARY.

Warning-only (exit 0) for soft retention tips; critical technical regressions
remain enforced as hard-fails inside apply_feedback_gate.py.
"""

from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import apply_feedback_gate as feedback_gate  # noqa: E402
import growth_intel_agent as growth  # noqa: E402

DEFAULT_FEEDBACK_FOLDER_ID = "12YKB_zl1iy41wm_WGFmvK5RkFRZrc9JW"
LOOKBACK_DAYS = 30
MAX_HOOK_WORDS = 26

_DAY_PREFIX_RE = re.compile(r"^\s*day\s+\d+(?:\s*(?:of|/)\s*\d+)?\b", re.IGNORECASE)

_HOOK_CUE_RE = re.compile(
    r"(\?|\b("
    r"why|kyun|kaise|how|what|kya|when|kab|"
    r"mistake|galti|bug|wrong|trap|fail|fails|secret|trick|hack|"
    r"never|stop|don['’]t|dont|instead|lekin|but|however|"
    r"vs|versus|imagine|socho|shock|interview|actually|wait|"
    r"without|bina|faster|slower|most|90%"
    r")\b)",
    re.IGNORECASE,
)

_SAVE_SHARE_COMMENT_RE = re.compile(
    r"\b("
    r"save|bookmark|yaad|"
    r"share|bhejo|send|tag|friend|dost|"
    r"comment|batao|reply|likho|drop|quiz|answer"
    r")\b",
    re.IGNORECASE,
)

_YT_LONGFORM_MENTION_RE = re.compile(
    r"(full video|deep dive|masterclass|long[- ]form|complete guide|youtube\.com/watch|youtu\.be/|playlist)",
    re.IGNORECASE,
)

MAX_IG_HASHTAGS = 5
_IG_HASHTAG_RE = re.compile(r"(?<![\w/])#([A-Za-z0-9_]+)")


def count_instagram_hashtags(caption: str) -> int:
    return len(_IG_HASHTAG_RE.findall(caption or ""))


def _is_question_step(step: dict[str, Any]) -> bool:
    scene = str(step.get("scene") or "").strip().lower()
    phase = str(step.get("phaseLabel") or "").strip().upper()
    return scene == "question" or phase == "QUESTION"


def analyze_episode_retention(
    episode: dict[str, Any],
    latest_growth_report: dict[str, Any] | None = None,
    recent_feedback_reports: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Audit one episode JSON for hook/retention killers and return structured notes."""
    ep_id = str(episode.get("id") or "episode")
    title = str(episode.get("title") or "")
    subtitle = str(episode.get("subtitle") or "")
    steps = [s for s in (episode.get("steps") or []) if isinstance(s, dict)]

    warnings: list[dict[str, str]] = []
    passes: list[str] = []

    # 1. s1_hook checks
    hook_step = next((s for s in steps if str(s.get("id") or "") == "s1_hook"), None)
    if hook_step is None and steps:
        hook_step = steps[0]

    hook_narration = str((hook_step or {}).get("narration") or "").strip()
    hook_words = hook_narration.split()
    if not hook_narration:
        warnings.append({"rule": "hook_missing", "message": "Opening hook narration is empty."})
    else:
        if _DAY_PREFIX_RE.search(hook_narration):
            warnings.append(
                {
                    "rule": "hook_starts_with_day_prefix",
                    "message": f"s1_hook starts with 'Day X of' prefix ({' '.join(hook_words[:5])}...) — lead with tension/curiosity instead.",
                }
            )
        else:
            passes.append("s1_hook avoids 'Day X of' opening.")

        if len(hook_words) > MAX_HOOK_WORDS:
            warnings.append(
                {
                    "rule": "hook_too_long",
                    "message": f"s1_hook is {len(hook_words)} words (> {MAX_HOOK_WORDS} max) — trim to keep the first 3 seconds punchy.",
                }
            )
        else:
            passes.append(f"s1_hook length OK ({len(hook_words)}/{MAX_HOOK_WORDS} words).")

        if not _HOOK_CUE_RE.search(hook_narration):
            warnings.append(
                {
                    "rule": "hook_missing_cue",
                    "message": "s1_hook lacks a curiosity, mistake, question, or contrast cue (e.g. '?', 'why', 'galti', 'trap', 'vs').",
                }
            )
        else:
            passes.append("s1_hook contains a curiosity/mistake/question/contrast cue.")

    # 2. QUESTION step immediately after s1_hook
    has_question_immediately = len(steps) >= 2 and _is_question_step(steps[1])
    has_question_anywhere = any(_is_question_step(s) for s in steps)
    if has_question_immediately:
        passes.append(f"QUESTION step immediately follows s1_hook ({steps[1].get('id')}).")
    elif has_question_anywhere:
        warnings.append(
            {
                "rule": "question_step_misplaced",
                "message": "QUESTION step exists but is not placed immediately after s1_hook (expected index 1).",
            }
        )
    else:
        warnings.append(
            {
                "rule": "question_step_missing",
                "message": "Missing plain-language QUESTION step (scene='question' or phaseLabel='QUESTION') right after s1_hook.",
            }
        )

    # 3. Save / Share / Comment prompt in summary/outro
    tail_steps = [
        s
        for s in steps
        if str(s.get("scene") or "").strip().lower() in ("summary", "outro")
    ] or steps[-2:]
    tail_text = " ".join(
        f"{s.get('narration') or ''} {s.get('caption') or ''}" for s in tail_steps
    )
    if _SAVE_SHARE_COMMENT_RE.search(tail_text):
        passes.append("Summary/Outro includes a Save, Share, or Comment distribution CTA.")
    else:
        warnings.append(
            {
                "rule": "missing_distribution_cta",
                "message": "Summary/Outro lacks a Save, Share, or Comment prompt (4x/4x/3x weighted growth signals).",
            }
        )

    # 4. Instagram caption max-5 hashtag cap (IG 2026/2027 cap)
    ig_caption = str(((episode.get("instagram") or {}).get("caption") or ""))
    ig_hashtag_count = count_instagram_hashtags(ig_caption)
    if ig_hashtag_count > MAX_IG_HASHTAGS:
        warnings.append(
            {
                "rule": "ig_hashtags_exceed_cap",
                "message": f"Instagram caption has {ig_hashtag_count} hashtags (> {MAX_IG_HASHTAGS} cap) — publish.py will auto-trim extras.",
            }
        )
    elif ig_caption:
        passes.append(f"Instagram hashtag count OK ({ig_hashtag_count}/{MAX_IG_HASHTAGS} max).")

    # 5. Topic cluster & YouTube 16:9 Related Video mapping
    longform_id_map: dict[str, str] | None = None
    if isinstance(latest_growth_report, dict):
        raw_map = latest_growth_report.get("longform_video_map")
        if isinstance(raw_map, dict):
            longform_id_map = {str(k): str(v) for k, v in raw_map.items() if v}

    cluster = growth.classify_topic_cluster(title, subtitle, ep_id)
    cta_info = growth.get_longform_cta_for_cluster(cluster, longform_id_map=longform_id_map)
    yt_desc = str(((episode.get("youtube") or {}).get("description") or ""))
    has_yt_longform_cta = bool(_YT_LONGFORM_MENTION_RE.search(f"{yt_desc} {tail_text}"))

    # 6. Growth report context
    growth_context: dict[str, Any] = {"has_report": bool(latest_growth_report), "cluster_status": None, "hook_rules": []}
    if isinstance(latest_growth_report, dict):
        growth_context["date_utc"] = latest_growth_report.get("date_utc")
        growth_context["hook_rules"] = list(latest_growth_report.get("hook_rules") or [])
        patterns = latest_growth_report.get("pattern_performance") or []
        if patterns:
            if patterns[0].get("topic_cluster") == cluster:
                growth_context["cluster_status"] = "TOP WINNER CLUSTER"
            elif len(patterns) >= 2 and patterns[-1].get("topic_cluster") == cluster:
                growth_context["cluster_status"] = "UNDERPERFORMING CLUSTER — sharpen hook & visual contrast"

    # 7. Recent feedback recurring reminders
    recurring_qa_notes: list[str] = []
    if recent_feedback_reports:
        fb_analysis = feedback_gate.analyze_feedback_reports(recent_feedback_reports, recurring_threshold=2)
        for item in fb_analysis.get("recurring_issues") or []:
            recurring_qa_notes.append(
                f"{item['auto_rule']} ({item['count']}x): {item['example']}"
            )

    return {
        "episode_id": ep_id,
        "topic_cluster": cluster,
        "cluster_label": cta_info["cluster_label"],
        "longform_cta": cta_info,
        "has_yt_longform_cta": has_yt_longform_cta,
        "ig_hashtag_count": ig_hashtag_count,
        "hook_word_count": len(hook_words),
        "has_question_immediately": has_question_immediately,
        "has_distribution_cta": bool(_SAVE_SHARE_COMMENT_RE.search(tail_text)),
        "warnings": warnings,
        "passes": passes,
        "growth_context": growth_context,
        "recurring_qa_notes": recurring_qa_notes,
    }


def format_optimizer_summary_md(results: list[dict[str, Any]]) -> str:
    lines = ["### Pre-Render Hook & Retention Optimizer"]
    for res in results:
        status = "CLEAN" if not res["warnings"] else f"{len(res['warnings'])} tip(s)"
        lines.append(
            f"\n#### `{res['episode_id']}` — `{res['cluster_label']}` ({status})"
        )
        gc = res.get("growth_context") or {}
        if gc.get("has_report"):
            extra = f" | cluster status: **{gc['cluster_status']}**" if gc.get("cluster_status") else ""
            lines.append(f"- Latest growth report: `{gc.get('date_utc') or 'loaded'}`{extra}")
        for p in res["passes"]:
            lines.append(f"- [PASS] {p}")
        for w in res["warnings"]:
            lines.append(f"- [WARN] **`{w['rule']}`** — {w['message']}")
        cta = res["longform_cta"]
        yt_state = "already referenced" if res["has_yt_longform_cta"] else "consider adding to description/pinned comment"
        lines.append(
            f"- **YouTube 16:9 Related Video (pre-Feb 1, 2027):** **{cta['longform_title']}** ({yt_state}) — {cta['related_video_reminder']} — _{cta['cta_line']}_"
        )
        if res["recurring_qa_notes"]:
            lines.append("- **Recent QA reminders (non-blocking):** " + "; ".join(res["recurring_qa_notes"][:4]))
    return "\n".join(lines) + "\n"


def fetch_latest_growth_and_feedback_from_drive(
    folder_id: str,
    lookback_days: int = LOOKBACK_DAYS,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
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
            fields="files(id, name, createdTime)",
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
        )
        .execute()
    )
    all_files = listing.get("files", [])
    growth_files = sorted(
        [
            f
            for f in all_files
            if str(f.get("name") or "").lower().startswith("growth_report_")
            and str(f.get("name") or "").lower().endswith(".json")
        ],
        key=lambda x: str(x.get("name") or ""),
        reverse=True,
    )
    fb_files = [
        f
        for f in all_files
        if str(f.get("name") or "").lower().startswith("feedback_")
        and str(f.get("name") or "").lower().endswith(".json")
    ]

    def _download_json(meta: dict[str, Any]) -> dict[str, Any] | None:
        req = service.files().get_media(fileId=meta["id"], supportsAllDrives=True)
        buf = io.BytesIO()
        downloader = MediaIoBaseDownload(buf, req)
        done = False
        while not done:
            _, done = downloader.next_chunk()
        try:
            return json.loads(buf.getvalue().decode("utf-8"))
        except json.JSONDecodeError:
            return None

    latest_growth = _download_json(growth_files[0]) if growth_files else None
    fb_reports: list[dict[str, Any]] = []
    for meta in fb_files[:30]:
        parsed = _download_json(meta)
        if parsed is not None:
            fb_reports.append(parsed)
    return latest_growth, feedback_gate.filter_recent_reports(fb_reports, lookback_days=lookback_days)


def load_local_growth_and_feedback(
    local_dir: Path,
    lookback_days: int = LOOKBACK_DAYS,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    if not local_dir.exists():
        return None, []
    growth_paths = sorted(local_dir.glob("growth_report_*.json"), reverse=True)
    latest_growth: dict[str, Any] | None = None
    if growth_paths:
        try:
            latest_growth = json.loads(growth_paths[0].read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            latest_growth = None
    fb_reports = feedback_gate.load_local_reports(local_dir, lookback_days=lookback_days)
    return latest_growth, fb_reports


def main() -> int:
    parser = argparse.ArgumentParser(description="Pre-render Hook & Retention Optimizer Gate (warning-only).")
    parser.add_argument("--episode", default=None, help="Path to a single episode JSON file.")
    parser.add_argument("--queue-dir", default=None, help="Optional directory of episode JSON files to inspect.")
    parser.add_argument(
        "--feedback-folder-id",
        default=os.environ.get("DRIVE_FEEDBACK_FOLDER_ID") or DEFAULT_FEEDBACK_FOLDER_ID,
    )
    parser.add_argument("--local-feedback-dir", default=None, help="Optional local folder for growth_report_*.json & feedback_*.json.")
    parser.add_argument("--lookback-days", type=int, default=LOOKBACK_DAYS)
    args = parser.parse_args()

    episode_paths: list[Path] = []
    if args.episode:
        ep = Path(args.episode)
        if ep.exists():
            episode_paths.append(ep)
    if args.queue_dir:
        qd = Path(args.queue_dir)
        if qd.exists():
            episode_paths.extend(sorted(qd.glob("*.json")))

    if not episode_paths:
        print("[OPTIMIZER] No episode JSON provided/found; skipping gracefully.", flush=True)
        return 0

    latest_growth: dict[str, Any] | None = None
    recent_feedback: list[dict[str, Any]] = []
    if args.local_feedback_dir:
        latest_growth, recent_feedback = load_local_growth_and_feedback(
            Path(args.local_feedback_dir), lookback_days=args.lookback_days
        )
    elif os.environ.get("GOOGLE_DRIVE_CREDENTIALS", "").strip():
        try:
            latest_growth, recent_feedback = fetch_latest_growth_and_feedback_from_drive(
                args.feedback_folder_id, lookback_days=args.lookback_days
            )
        except Exception as exc:  # noqa: BLE001
            print(
                f"[OPTIMIZER] Feedback/growth folder ({args.feedback_folder_id}) unavailable ({exc}); continuing with local checks.",
                flush=True,
            )
    else:
        print("[OPTIMIZER] GOOGLE_DRIVE_CREDENTIALS not set; running local hook/retention checks only.", flush=True)

    results: list[dict[str, Any]] = []
    for path in episode_paths:
        try:
            ep_data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            print(f"[OPTIMIZER] Warning: skipping unreadable JSON '{path}': {exc}", file=sys.stderr, flush=True)
            continue
        results.append(analyze_episode_retention(ep_data, latest_growth, recent_feedback))

    summary_md = format_optimizer_summary_md(results)
    print(summary_md, flush=True)

    gh_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if gh_summary:
        with open(gh_summary, "a", encoding="utf-8") as fh:
            fh.write("\n" + summary_md)

    print("[OPTIMIZER] Complete (warning-only soft retention gate).", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
