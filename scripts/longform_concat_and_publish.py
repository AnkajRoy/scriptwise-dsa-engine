#!/usr/bin/env python3
"""Concatenate parallel-rendered chapter MP4s via ffmpeg concat demuxer,
auto-generate YouTube chapter timestamps (00:00, ...) from exact durations,
and upload to YouTube ONLY with resumable=True (skips Instagram completely).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
RETRYABLE_STATUS_CODES = (500, 502, 503, 504)
UPLOAD_CHUNK_SIZE = 8 * 1024 * 1024  # 8 MB chunks for resumable long-form upload


def sanitize_youtube_text(text: str, max_len: int) -> str:
    cleaned = str(text or "")
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = cleaned.replace("->", "→").replace("<=", "≤").replace(">=", "≥")
    cleaned = cleaned.replace("<", "lt").replace(">", "gt")
    cleaned = _CONTROL_CHARS_RE.sub("", cleaned)
    cleaned = cleaned.strip()
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip()
    return cleaned


def resolve_youtube_privacy(publish_mode: str) -> str:
    mode = (publish_mode or "review").strip().lower()
    if mode == "auto":
        return "public"
    return "private"


def format_timestamp(seconds: float, use_hours: bool = False) -> str:
    total = max(0, int(round(seconds)))
    hrs, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if use_hours or hrs > 0:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def probe_mp4_duration(mp4_path: Path) -> float | None:
    ffprobe_bin = shutil.which("ffprobe")
    if not ffprobe_bin:
        return None
    try:
        out = subprocess.check_output(
            [
                ffprobe_bin,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(mp4_path),
            ],
            text=True,
        ).strip()
        return float(out)
    except Exception:  # noqa: BLE001
        return None


def build_chapter_timestamps(entries: list[dict[str, Any]]) -> tuple[str, float]:
    """Generate YouTube chapter timestamp block starting at 00:00 from exact durations."""
    total_sec = sum(float(e["durationSec"]) for e in entries)
    use_hours = total_sec >= 3600
    lines: list[str] = []
    elapsed = 0.0
    for idx, entry in enumerate(entries):
        ts = "00:00:00" if (idx == 0 and use_hours) else ("00:00" if idx == 0 else format_timestamp(elapsed, use_hours))
        title = sanitize_youtube_text(str(entry["title"]), 80).replace("\n", " ")
        lines.append(f"{ts} {title}")
        elapsed += float(entry["durationSec"])
    return "\n".join(lines), total_sec


def concat_chapters(chapter_mp4s: list[Path], output_mp4: Path) -> None:
    """Concatenate chapter MP4s losslessly using ffmpeg -f concat -c copy -movflags +faststart."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg is required on PATH to concatenate chapter MP4s.")
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    concat_list = output_mp4.parent / "concat_list.txt"
    lines = []
    for p in chapter_mp4s:
        escaped = str(p.resolve()).replace("'", "'\\''")
        lines.append(f"file '{escaped}'")
    concat_list.write_text("\n".join(lines) + "\n", encoding="utf-8")

    cmd = [
        ffmpeg_bin,
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(concat_list),
        "-c",
        "copy",
        "-movflags",
        "+faststart",
        str(output_mp4),
    ]
    print(f"[LONGFORM-CONCAT] Running: {' '.join(cmd)}", flush=True)
    subprocess.run(cmd, check=True)
    size_mb = output_mp4.stat().st_size / (1024 * 1024)
    print(f"[LONGFORM-CONCAT] Created {output_mp4} ({size_mb:.2f} MB).", flush=True)


def write_github_output(pairs: dict[str, str]) -> None:
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if not gh_out:
        return
    with open(gh_out, "a", encoding="utf-8") as fh:
        for key, value in pairs.items():
            fh.write(f"{key}={value}\n")


def upload_youtube_longform_resumable(
    video_path: Path,
    title: str,
    description: str,
    tags: list[str],
    category_id: str,
    privacy_status: str,
) -> dict[str, Any]:
    """Upload long-form 16:9 MP4 to YouTube ONLY using resumable=True chunked upload."""
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    client_id = os.environ.get("YOUTUBE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("YOUTUBE_REFRESH_TOKEN", "").strip()
    if not all([client_id, client_secret, refresh_token]):
        raise RuntimeError(
            "Missing YouTube credentials (YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET / YOUTUBE_REFRESH_TOKEN)."
        )

    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    youtube = build("youtube", "v3", credentials=creds, cache_discovery=False)

    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": category_id,
        },
        "status": {
            "privacyStatus": privacy_status,
            "selfDeclaredMadeForKids": False,
        },
    }
    media = MediaFileUpload(
        str(video_path),
        mimetype="video/mp4",
        chunksize=UPLOAD_CHUNK_SIZE,
        resumable=True,
    )
    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
    )

    print(
        f"[LONGFORM-YT] Starting resumable upload of {video_path.name} "
        f"(privacyStatus={privacy_status}, chunksize={UPLOAD_CHUNK_SIZE // (1024 * 1024)} MB, resumable=True)...",
        flush=True,
    )
    response = None
    retries = 0
    max_retries = 5
    while response is None:
        try:
            status, response = request.next_chunk()
            if status:
                print(f"[LONGFORM-YT] Upload progress: {int(status.progress() * 100)}%", flush=True)
            retries = 0
        except HttpError as exc:
            if exc.resp.status in RETRYABLE_STATUS_CODES and retries < max_retries:
                retries += 1
                delay = 2 ** retries
                print(
                    f"[LONGFORM-YT] Transient HTTP {exc.resp.status}; retrying chunk in {delay}s ({retries}/{max_retries})...",
                    file=sys.stderr,
                    flush=True,
                )
                time.sleep(delay)
                continue
            raise
    video_id = response.get("id")
    print(f"[LONGFORM-YT] Uploaded successfully: https://www.youtube.com/watch?v={video_id} ({privacy_status})", flush=True)
    return response


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Concatenate chapter MP4s, generate YouTube chapter timestamps, and upload resumable=True (YouTube only)."
    )
    parser.add_argument("--episode", required=True, help="Path to multi-chapter episode JSON")
    parser.add_argument("--chapters-dir", required=True, help="Directory holding chapter_<idx>.mp4 and meta_<idx>.json")
    parser.add_argument("--output", default="out/longform_final.mp4", help="Output concatenated MP4 path")
    parser.add_argument("--drive-file-id", default="", help="Optional Google Drive file ID to persist YT state")
    parser.add_argument("--dry-run", action="store_true", help="Concat and generate description without uploading")
    args = parser.parse_args()

    ep_path = Path(args.episode)
    chapters_dir = Path(args.chapters_dir)
    output_mp4 = Path(args.output)

    episode = json.loads(ep_path.read_text(encoding="utf-8"))
    chapters = episode.get("chapters") or []
    if not chapters:
        print("ERROR: Episode JSON has no 'chapters'.", file=sys.stderr, flush=True)
        return 1

    chapter_mp4s: list[Path] = []
    timestamp_entries: list[dict[str, Any]] = []
    for idx, ch in enumerate(chapters):
        padded = f"{idx:02d}"
        mp4_candidates = sorted(chapters_dir.rglob(f"chapter_{padded}.mp4"))
        if not mp4_candidates:
            print(f"ERROR: Missing rendered MP4 for chapter {padded} under {chapters_dir}", file=sys.stderr, flush=True)
            return 1
        mp4_path = mp4_candidates[0]
        chapter_mp4s.append(mp4_path)

        meta_candidates = sorted(chapters_dir.rglob(f"meta_{padded}.json"))
        if not meta_candidates:
            meta_candidates = sorted(mp4_path.parent.glob("meta.json"))
        meta = json.loads(meta_candidates[0].read_text(encoding="utf-8")) if meta_candidates else {}

        probed_dur = probe_mp4_duration(mp4_path)
        dur_sec = probed_dur if probed_dur is not None else float(meta.get("durationSec") or 0.0)
        timestamp_entries.append(
            {
                "index": idx,
                "title": str(meta.get("title") or ch.get("title") or f"Chapter {idx + 1}"),
                "durationSec": dur_sec,
            }
        )
        print(
            f"[LONGFORM-CONCAT] Chapter {padded}: {mp4_path.name} ({dur_sec:.2f}s) — {timestamp_entries[-1]['title']}",
            flush=True,
        )

    concat_chapters(chapter_mp4s, output_mp4)

    chapters_block, total_sec = build_chapter_timestamps(timestamp_entries)
    print(f"[LONGFORM-YT] Total duration: {total_sec:.2f}s ({format_timestamp(total_sec)})", flush=True)
    print(f"[LONGFORM-YT] Generated YouTube Chapters:\n{chapters_block}", flush=True)

    yt_meta = episode.get("youtube") or {}
    raw_title = str(yt_meta.get("title") or episode.get("title") or "ScriptWise DSA Deep Dive")
    title = sanitize_youtube_text(raw_title, 100)

    raw_desc = str(yt_meta.get("description") or episode.get("description") or "").strip()
    desc_parts = [p for p in (raw_desc, f"Chapters:\n{chapters_block}") if p]
    description = sanitize_youtube_text("\n\n".join(desc_parts), 4900)

    tags = list(yt_meta.get("tags") or episode.get("tags") or ["DSA", "Dynamic Programming", "ScriptWise"])
    category_id = str(yt_meta.get("categoryId") or "27")
    publish_mode = os.environ.get("PUBLISH_MODE", "review").strip().lower()
    privacy_status = resolve_youtube_privacy(publish_mode)

    desc_file = output_mp4.parent / "chapters_description.txt"
    desc_file.write_text(f"TITLE:\n{title}\n\nDESCRIPTION:\n{description}\n", encoding="utf-8")

    if args.dry_run:
        print(f"[LONGFORM-YT] Dry-run complete (privacy={privacy_status}, Instagram skipped).", flush=True)
        write_github_output({"youtube_done": "false", "total_duration_sec": f"{total_sec:.2f}"})
        return 0

    if bool(yt_meta.get("published")):
        print(
            f"[LONGFORM-YT] Episode '{episode.get('id')}' already published "
            f"(videoId={yt_meta.get('videoId')}); skipping re-upload.",
            flush=True,
        )
        write_github_output({"youtube_done": "true", "total_duration_sec": f"{total_sec:.2f}"})
        return 0

    if not all(
        os.environ.get(k, "").strip()
        for k in ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN")
    ):
        print("[LONGFORM-YT] YouTube credentials not configured; skipping upload.", flush=True)
        write_github_output({"youtube_done": "false", "total_duration_sec": f"{total_sec:.2f}"})
        return 0

    # Long-form uploads to YouTube ONLY (Instagram intentionally skipped).
    yt_resp = upload_youtube_longform_resumable(
        video_path=output_mp4,
        title=title,
        description=description,
        tags=tags,
        category_id=category_id,
        privacy_status=privacy_status,
    )
    yt_state = dict(yt_meta)
    yt_state["published"] = True
    yt_state["videoId"] = yt_resp.get("id")
    episode["youtube"] = yt_state
    ep_path.write_text(json.dumps(episode, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    drive_file_id = args.drive_file_id.strip()
    if drive_file_id and os.environ.get("GOOGLE_DRIVE_CREDENTIALS", "").strip():
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from longform_drive import update_drive_file_json

        update_drive_file_json(drive_file_id, ep_path)

    write_github_output({"youtube_done": "true", "total_duration_sec": f"{total_sec:.2f}"})
    print("[LONGFORM-YT] Done (Instagram skipped by design).", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
