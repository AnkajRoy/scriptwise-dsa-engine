#!/usr/bin/env python3
"""Publish rendered ScriptWise Short/Reel to YouTube Shorts and Instagram Reels.

Environment variables (read from GitHub Secrets / environment, never hardcoded):
  - PUBLISH_MODE: "review" (default -> YT private) | "auto" (YT public + IG publish)
  - YOUTUBE_CLIENT_ID
  - YOUTUBE_CLIENT_SECRET
  - YOUTUBE_REFRESH_TOKEN
  - IG_USER_ID
  - IG_ACCESS_TOKEN
  - IG_PUBLISH_IN_REVIEW: optional "true" to also publish IG Reels when PUBLISH_MODE=review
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
from typing import Any, Callable, TypeVar

import requests

IG_GRAPH_BASE = "https://graph.facebook.com/v22.0"
IG_RETRY_BACKOFFS = (15, 30)  # 3 total attempts with 15s / 30s backoff
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
T = TypeVar("T")


def sanitize_youtube_text(text: str, max_len: int) -> str:
    """Sanitize title/description for YouTube Data API v3 (rejects '<' and '>')."""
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
    if mode == "review":
        return "private"
    print(
        f"[PUBLISH] Unknown PUBLISH_MODE='{publish_mode}', defaulting YouTube privacy to 'private'.",
        file=sys.stderr,
    )
    return "private"


def retry_with_backoff(
    label: str,
    fn: Callable[[], T],
    backoffs: tuple[int, ...] = IG_RETRY_BACKOFFS,
) -> T:
    """Execute fn with up to len(backoffs)+1 attempts (15s/30s backoff for Instagram)."""
    attempts = len(backoffs) + 1
    last_exc: Exception | None = None
    for attempt in range(attempts):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if attempt < len(backoffs):
                delay = backoffs[attempt]
                print(
                    f"[{label}] Attempt {attempt + 1}/{attempts} failed: {exc}. "
                    f"Retrying in {delay}s...",
                    file=sys.stderr,
                    flush=True,
                )
                time.sleep(delay)
            else:
                print(
                    f"[{label}] Attempt {attempt + 1}/{attempts} failed permanently: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
    raise RuntimeError(f"{label} failed after {attempts} attempts: {last_exc}") from last_exc


def upload_youtube_short(
    video_path: Path,
    episode: dict[str, Any],
    publish_mode: str,
) -> dict[str, Any]:
    """Upload MP4 to YouTube Shorts via google-api-python-client (resumable=False)."""
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    client_id = os.environ.get("YOUTUBE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("YOUTUBE_REFRESH_TOKEN", "").strip()

    if not all([client_id, client_secret, refresh_token]):
        raise RuntimeError(
            "Missing YouTube credentials (YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET / YOUTUBE_REFRESH_TOKEN)."
        )

    yt_meta = episode.get("youtube") or {}
    title = str(yt_meta.get("title") or episode.get("title") or "ScriptWise DSA Short")
    if "#shorts" not in title.lower():
        title = f"{title} #Shorts"
    title = sanitize_youtube_text(title, 100)

    description = str(yt_meta.get("description") or "")
    if "#shorts" not in description.lower():
        description = f"{description}\n\n#Shorts".strip()
    description = sanitize_youtube_text(description, 4900)

    tags = list(yt_meta.get("tags") or ["DSA", "Coding", "Shorts", "ScriptWise"])
    category_id = str(yt_meta.get("categoryId") or "27")
    privacy_status = resolve_youtube_privacy(publish_mode)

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
        resumable=False,
    )

    print(
        f"[YOUTUBE] Uploading {video_path.name} (privacyStatus={privacy_status}, resumable=False)..."
    )
    response = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
    ).execute()

    video_id = response.get("id")
    print(f"[YOUTUBE] Uploaded successfully: https://youtube.com/shorts/{video_id} ({privacy_status})")
    return response


def ensure_instagram_compliant_mp4(video_path: Path) -> Path:
    """Re-encode video to strict Instagram Reels specs (yuv420p TV bt709, GOP=60, AAC-LC 128k 48kHz, +faststart).

    Remotion renders JPEG frames by default, producing yuvj420p/bt470bg, ~317 kbps AAC,
    and ~8.3s keyframes — which triggers HTTP 400 ProcessingFailedError on rupload.facebook.com.
    """
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        print(
            "[INSTAGRAM] Warning: ffmpeg not found on PATH; uploading original MP4 as-is.",
            file=sys.stderr,
            flush=True,
        )
        return video_path

    out_path = video_path.with_name(f"{video_path.stem}_ig.mp4")
    cmd = [
        ffmpeg_bin,
        "-y",
        "-v",
        "error",
        "-i",
        str(video_path),
        "-c:v",
        "libx264",
        "-profile:v",
        "high",
        "-level:v",
        "4.0",
        "-pix_fmt",
        "yuv420p",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-color_range",
        "tv",
        "-vf",
        "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,format=yuv420p",
        "-r",
        "30",
        "-g",
        "60",
        "-keyint_min",
        "60",
        "-sc_threshold",
        "0",
        "-crf",
        "23",
        "-maxrate",
        "4M",
        "-bufsize",
        "6M",
        "-c:a",
        "aac",
        "-profile:a",
        "aac_low",
        "-b:a",
        "128k",
        "-ar",
        "44100",
        "-ac",
        "2",
        "-movflags",
        "+faststart",
        str(out_path),
    ]
    print(
        f"[INSTAGRAM] Normalizing {video_path.name} -> {out_path.name} "
        "(H.264 high yuv420p bt709 TV, GOP=60, AAC-LC 128k 44100Hz stereo, +faststart)...",
        flush=True,
    )
    subprocess.run(cmd, check=True)
    orig_mb = video_path.stat().st_size / (1024 * 1024)
    new_mb = out_path.stat().st_size / (1024 * 1024)
    print(
        f"[INSTAGRAM] Spec-compliant MP4 ready: {new_mb:.2f} MB (was {orig_mb:.2f} MB).",
        flush=True,
    )
    return out_path


def persist_publish_state(
    episode_path: Path,
    episode: dict[str, Any],
    drive_file_id: str | None = None,
) -> None:
    """Save updated episode JSON locally and back to Google Drive in-place (prevents duplicates)."""
    episode_path.write_text(
        json.dumps(episode, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    if drive_file_id and os.environ.get("GOOGLE_DRIVE_CREDENTIALS", "").strip():
        try:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            from gdrive_queue import update_drive_file_json

            update_drive_file_json(drive_file_id, episode_path)
        except Exception as exc:  # noqa: BLE001
            print(
                f"[PUBLISH] Warning: failed to persist publish state to Google Drive ({drive_file_id}): {exc}",
                file=sys.stderr,
                flush=True,
            )


def write_github_output(pairs: dict[str, str]) -> None:
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if not gh_out:
        return
    with open(gh_out, "a", encoding="utf-8") as fh:
        for key, value in pairs.items():
            fh.write(f"{key}={value}\n")


def upload_instagram_reel(
    video_path: Path,
    episode: dict[str, Any],
) -> dict[str, Any]:
    """Direct upload Reel to graph.facebook.com/v22.0 + rupload.facebook.com.

    Normalizes MP4 to strict Instagram Reels specs first, loads the full file as raw
    bytes (no chunked streaming), then on each retry (up to 3 attempts with 15s/30s
    backoff) initializes a brand-new resumable Reel container, waits 5s, and uploads
    to the exact URI returned by Meta with explicit Content-Length and file_size headers.
    """
    ig_user_id = os.environ.get("IG_USER_ID", "").strip()
    ig_access_token = os.environ.get("IG_ACCESS_TOKEN", "").strip()

    if not ig_user_id or not ig_access_token:
        raise RuntimeError("Missing Instagram credentials (IG_USER_ID / IG_ACCESS_TOKEN).")

    ig_video_path = ensure_instagram_compliant_mp4(video_path)
    ig_meta = episode.get("instagram") or {}
    caption = str(
        ig_meta.get("caption")
        or episode.get("caption")
        or episode.get("title")
        or "ScriptWise DSA"
    )
    video_bytes = ig_video_path.read_bytes()
    file_size = len(video_bytes)
    file_size_str = str(file_size)

    def _create_and_upload_attempt() -> str:
        # Step 1: Create a brand-new resumable upload container on graph.facebook.com/v22.0
        create_url = f"{IG_GRAPH_BASE}/{ig_user_id}/media"
        print(f"[INSTAGRAM] Creating new resumable Reel container at {create_url}...", flush=True)
        create_resp = requests.post(
            create_url,
            data={
                "media_type": "REELS",
                "upload_type": "resumable",
                "caption": caption,
                "share_to_feed": "true",
                "access_token": ig_access_token,
            },
            timeout=60,
        )
        print(
            f"[INSTAGRAM] Container create HTTP {create_resp.status_code} | body: {create_resp.text}",
            flush=True,
        )
        if create_resp.status_code >= 400:
            raise RuntimeError(
                f"Container creation failed (HTTP {create_resp.status_code}): {create_resp.text}"
            )
        container = create_resp.json()
        creation_id = container.get("id")
        upload_uri = container.get("uri")
        if not creation_id:
            raise RuntimeError(f"Container response missing 'id': {container}")
        if not upload_uri:
            upload_uri = f"https://rupload.facebook.com/ig-api-upload/v22.0/{creation_id}"
            print(
                f"[INSTAGRAM] Warning: container response missing 'uri'; falling back to {upload_uri}",
                file=sys.stderr,
                flush=True,
            )

        # Wait 5 seconds after container creation before uploading bytes
        print(f"[INSTAGRAM] Container {creation_id} created. Waiting 5s before rupload...", flush=True)
        time.sleep(5)

        # Step 2: Upload full raw MP4 bytes (no chunked streaming) to exact Meta-returned URI
        upload_headers = {
            "Authorization": f"OAuth {ig_access_token}",
            "offset": "0",
            "file_size": file_size_str,
            "Content-Length": file_size_str,
            "Content-Type": "application/octet-stream",
        }
        print(
            f"[INSTAGRAM] Uploading {file_size / (1024 * 1024):.2f} MB ({file_size_str} bytes) "
            f"to {upload_uri} (offset=0, file_size={file_size_str}, Content-Length={file_size_str}, "
            f"Content-Type=application/octet-stream, Authorization=OAuth ***)",
            flush=True,
        )
        upload_resp = requests.post(
            upload_uri,
            headers=upload_headers,
            data=video_bytes,
            timeout=300,
        )
        print(
            f"[INSTAGRAM] rupload HTTP {upload_resp.status_code} | body: {upload_resp.text}",
            flush=True,
        )
        if upload_resp.status_code >= 400:
            # Meta's rupload gateway sometimes returns HTTP 400 (~32s) while ingestion is still IN_PROGRESS.
            # Check container status and poll briefly while IN_PROGRESS before discarding the container.
            for post_poll in range(1, 7):
                try:
                    chk = requests.get(
                        f"{IG_GRAPH_BASE}/{creation_id}",
                        params={"fields": "status_code,status", "access_token": ig_access_token},
                        timeout=30,
                    )
                    chk_data = chk.json() if chk.status_code == 200 else {}
                    chk_status = str(chk_data.get("status_code") or "").upper()
                    print(
                        f"[INSTAGRAM] Post-error status check ({creation_id}, {post_poll}/6): "
                        f"HTTP {chk.status_code} | {chk.text}",
                        flush=True,
                    )
                    if chk_status == "FINISHED":
                        print(
                            f"[INSTAGRAM] Container {creation_id} reached FINISHED despite rupload HTTP "
                            f"{upload_resp.status_code}; proceeding to publish.",
                            flush=True,
                        )
                        return str(creation_id)
                    if chk_status != "IN_PROGRESS":
                        break
                    if post_poll < 6:
                        time.sleep(10)
                except Exception as chk_exc:  # noqa: BLE001
                    print(f"[INSTAGRAM] Post-error status check failed: {chk_exc}", file=sys.stderr, flush=True)
                    break
            raise RuntimeError(
                f"rupload failed (HTTP {upload_resp.status_code}): {upload_resp.text}"
            )
        return str(creation_id)

    creation_id = retry_with_backoff("INSTAGRAM-CREATE-AND-UPLOAD", _create_and_upload_attempt)

    # Step 3: Poll processing status until FINISHED
    max_polls = 24
    for poll_idx in range(max_polls):
        def _check_status() -> dict[str, Any]:
            resp = requests.get(
                f"{IG_GRAPH_BASE}/{creation_id}",
                params={
                    "fields": "status_code,status",
                    "access_token": ig_access_token,
                },
                timeout=30,
            )
            if resp.status_code >= 400:
                raise RuntimeError(f"Status poll failed (HTTP {resp.status_code}): {resp.text}")
            return resp.json()

        status_data = retry_with_backoff("INSTAGRAM-STATUS", _check_status)
        status_code = str(status_data.get("status_code") or "").upper()
        print(
            f"[INSTAGRAM] Processing status ({poll_idx + 1}/{max_polls}): {status_code} | {status_data}",
            flush=True,
        )
        if status_code == "FINISHED":
            break
        if status_code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram processing failed: {status_data}")
        time.sleep(10)
    else:
        raise RuntimeError(f"Instagram media container {creation_id} timed out waiting for FINISHED.")

    # Step 4: Publish the Reel
    def _publish_media() -> dict[str, Any]:
        resp = requests.post(
            f"{IG_GRAPH_BASE}/{ig_user_id}/media_publish",
            data={
                "creation_id": creation_id,
                "access_token": ig_access_token,
            },
            timeout=60,
        )
        print(
            f"[INSTAGRAM] media_publish HTTP {resp.status_code} | body: {resp.text}",
            flush=True,
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"media_publish failed (HTTP {resp.status_code}): {resp.text}")
        return resp.json()

    print(f"[INSTAGRAM] Publishing Reel container {creation_id}...", flush=True)
    published = retry_with_backoff("INSTAGRAM-PUBLISH", _publish_media)
    print(f"[INSTAGRAM] Published successfully: media_id={published.get('id')}", flush=True)
    return published


def main() -> int:
    parser = argparse.ArgumentParser(description="Publish ScriptWise Short to YouTube Shorts & Instagram Reels.")
    parser.add_argument("--episode", required=True, help="Path to episode JSON file")
    parser.add_argument("--video", required=True, help="Path to rendered MP4 file")
    parser.add_argument("--drive-file-id", default="", help="Optional Google Drive file ID to persist publish state")
    parser.add_argument("--skip-youtube", action="store_true", help="Skip YouTube upload")
    parser.add_argument("--skip-instagram", action="store_true", help="Skip Instagram upload")
    parser.add_argument("--force-ig", action="store_true", help="Upload to Instagram even in review mode")
    parser.add_argument("--dry-run", action="store_true", help="Validate metadata and env without uploading")
    args = parser.parse_args()

    episode_path = Path(args.episode)
    video_path = Path(args.video)
    if not episode_path.exists():
        print(f"ERROR: Episode JSON not found: {episode_path}", file=sys.stderr)
        return 1
    if not args.dry_run and not video_path.exists():
        print(f"ERROR: Video file not found: {video_path}", file=sys.stderr)
        return 1

    episode = json.loads(episode_path.read_text(encoding="utf-8"))
    publish_mode = os.environ.get("PUBLISH_MODE", "review").strip().lower()
    yt_privacy = resolve_youtube_privacy(publish_mode)
    ig_in_review = args.force_ig or os.environ.get("IG_PUBLISH_IN_REVIEW", "").strip().lower() == "true"
    drive_file_id = args.drive_file_id.strip() or None

    yt_meta = episode.get("youtube") or {}
    yt_already_published = bool(yt_meta.get("published")) or episode.get("id") == "day01_two_pointers"
    yt_video_id = yt_meta.get("videoId") or ("Md-d-wzvvAo" if episode.get("id") == "day01_two_pointers" else None)

    ig_meta = episode.get("instagram") or {}
    ig_already_published = bool(ig_meta.get("published"))
    ig_media_id = ig_meta.get("mediaId")

    print(
        f"[PUBLISH] Episode={episode.get('id')} | PUBLISH_MODE={publish_mode} | "
        f"YouTube privacy={yt_privacy}",
        flush=True,
    )

    if args.dry_run:
        if yt_already_published:
            print(
                f"[YOUTUBE] Would skip re-upload for already-published episode "
                f"'{episode.get('id')}' (videoId={yt_video_id}).",
                flush=True,
            )
        if ig_already_published:
            print(
                f"[INSTAGRAM] Would skip re-upload for already-published episode "
                f"'{episode.get('id')}' (mediaId={ig_media_id}).",
                flush=True,
            )
        print("[PUBLISH] Dry-run complete. No network calls made.", flush=True)
        return 0

    errors: list[str] = []
    youtube_done = False
    instagram_done = False

    # YouTube Shorts
    if args.skip_youtube:
        print("[YOUTUBE] Skipped via flag.", flush=True)
    elif yt_already_published:
        youtube_done = True
        print(
            f"[YOUTUBE] Episode '{episode.get('id')}' is already published "
            f"(videoId={yt_video_id}); skipping re-upload.",
            flush=True,
        )
    elif not all(
        os.environ.get(k, "").strip()
        for k in ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN")
    ):
        print("[YOUTUBE] Credentials not configured; skipping YouTube upload.", flush=True)
    else:
        try:
            yt_resp = upload_youtube_short(video_path, episode, publish_mode)
            youtube_done = True
            yt_state = dict(episode.get("youtube") or {})
            yt_state["published"] = True
            yt_state["videoId"] = yt_resp.get("id")
            episode["youtube"] = yt_state
            # Persist immediately so a subsequent IG failure NEVER causes a YT duplicate on retry.
            persist_publish_state(episode_path, episode, drive_file_id)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"YouTube: {exc}")
            print(f"[YOUTUBE] ERROR: {exc}", file=sys.stderr, flush=True)

    # Instagram Reels
    if args.skip_instagram:
        print("[INSTAGRAM] Skipped via flag.", flush=True)
    elif ig_already_published:
        instagram_done = True
        print(
            f"[INSTAGRAM] Episode '{episode.get('id')}' is already published "
            f"(mediaId={ig_media_id}); skipping re-upload.",
            flush=True,
        )
    elif publish_mode != "auto" and not ig_in_review:
        print(
            "[INSTAGRAM] Skipping public Reel upload while PUBLISH_MODE='review'. "
            "Set PUBLISH_MODE=auto (or IG_PUBLISH_IN_REVIEW=true) to publish.",
            flush=True,
        )
    elif not all(os.environ.get(k, "").strip() for k in ("IG_USER_ID", "IG_ACCESS_TOKEN")):
        print("[INSTAGRAM] Credentials not configured; skipping Instagram upload.", flush=True)
    else:
        try:
            ig_resp = upload_instagram_reel(video_path, episode)
            instagram_done = True
            ig_state = dict(episode.get("instagram") or {})
            ig_state["published"] = True
            ig_state["mediaId"] = ig_resp.get("id")
            episode["instagram"] = ig_state
            persist_publish_state(episode_path, episode, drive_file_id)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"Instagram: {exc}")
            print(f"[INSTAGRAM] ERROR: {exc}", file=sys.stderr, flush=True)

    write_github_output(
        {
            "youtube_done": "true" if youtube_done else "false",
            "instagram_done": "true" if instagram_done else "false",
        }
    )

    if errors:
        print(f"[PUBLISH] Finished with errors: {'; '.join(errors)}", file=sys.stderr, flush=True)
        return 1

    print("[PUBLISH] Done.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
