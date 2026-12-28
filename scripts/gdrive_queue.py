#!/usr/bin/env python3
"""Poll ScriptWise_Queue on Google Drive for episode JSON files and move
completed files to ScriptWise_Done using GOOGLE_DRIVE_CREDENTIALS secret.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
from pathlib import Path
from typing import Any

DEFAULT_QUEUE_FOLDER_ID = "1kArqw8wLCbyF4wR3iYVD8qZiHdvw3lrm"
DEFAULT_DONE_FOLDER_ID = "1E4sHOMi3YuEFqJnLxJYQNYajAG9g359E"


def build_drive_service() -> Any:
    from google.oauth2 import service_account
    from googleapiclient.discovery import build

    raw_creds = os.environ.get("GOOGLE_DRIVE_CREDENTIALS", "").strip()
    if not raw_creds:
        raise RuntimeError("GOOGLE_DRIVE_CREDENTIALS environment variable is not set.")

    info = json.loads(raw_creds)
    creds = service_account.Credentials.from_service_account_info(
        info,
        scopes=["https://www.googleapis.com/auth/drive"],
    )
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def write_github_output(pairs: dict[str, str]) -> None:
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if not gh_out:
        return
    with open(gh_out, "a", encoding="utf-8") as fh:
        for key, value in pairs.items():
            fh.write(f"{key}={value}\n")


def cmd_fetch(queue_folder_id: str, dest_dir: Path) -> int:
    from googleapiclient.http import MediaIoBaseDownload

    service = build_drive_service()
    query = f"'{queue_folder_id}' in parents and trashed = false"
    results = (
        service.files()
        .list(
            q=query,
            pageSize=50,
            orderBy="createdTime asc",
            fields="files(id, name, mimeType, createdTime)",
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
        )
        .execute()
    )
    all_files = results.get("files", [])
    json_files = [
        f
        for f in all_files
        if str(f.get("name", "")).lower().endswith(".json")
        or f.get("mimeType") == "application/json"
    ]
    print(
        f"[GDRIVE] Polled ScriptWise_Queue ({queue_folder_id}): "
        f"{len(all_files)} total file(s) found, {len(json_files)} pending JSON episode(s).",
        flush=True,
    )
    if all_files:
        for idx, item in enumerate(all_files, start=1):
            print(
                f"[GDRIVE]   {idx}. {item.get('name')} (id={item.get('id')}, mimeType={item.get('mimeType')})",
                flush=True,
            )

    if not json_files:
        print("[GDRIVE] No pending JSON episodes found in ScriptWise_Queue.", flush=True)
        write_github_output(
            {
                "found": "false",
                "episode_path": "",
                "drive_file_id": "",
                "drive_files_found": str(len(json_files)),
            }
        )
        return 0

    chosen = json_files[0]
    file_id = chosen["id"]
    file_name = Path(chosen["name"]).name
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / file_name

    request = service.files().get_media(fileId=file_id, supportsAllDrives=True)
    buf = io.BytesIO()
    downloader = MediaIoBaseDownload(buf, request)
    done = False
    while not done:
        _, done = downloader.next_chunk()

    dest_path.write_bytes(buf.getvalue())
    print(f"[GDRIVE] Downloaded '{file_name}' (id={file_id}) -> {dest_path}", flush=True)
    write_github_output(
        {
            "found": "true",
            "episode_path": str(dest_path),
            "drive_file_id": file_id,
            "drive_file_name": file_name,
            "drive_files_found": str(len(json_files)),
        }
    )
    return 0


def update_drive_file_json(file_id: str, local_path: Path) -> None:
    """Overwrite an existing Google Drive JSON file in-place (preserving file ID)."""
    from googleapiclient.http import MediaFileUpload

    service = build_drive_service()
    media = MediaFileUpload(str(local_path), mimetype="application/json", resumable=False)
    updated = (
        service.files()
        .update(
            fileId=file_id,
            media_body=media,
            fields="id, name",
            supportsAllDrives=True,
        )
        .execute()
    )
    print(
        f"[GDRIVE] Updated '{updated.get('name')}' ({file_id}) in-place with publish state.",
        flush=True,
    )


def cmd_update(file_id: str, local_path: Path) -> int:
    update_drive_file_json(file_id, local_path)
    return 0


def cmd_complete(file_id: str, queue_folder_id: str, done_folder_id: str) -> int:
    service = build_drive_service()
    file_meta = (
        service.files()
        .get(fileId=file_id, fields="parents,name", supportsAllDrives=True)
        .execute()
    )
    parents = ",".join(file_meta.get("parents") or [queue_folder_id])
    updated = (
        service.files()
        .update(
            fileId=file_id,
            addParents=done_folder_id,
            removeParents=parents,
            fields="id, name, parents",
            supportsAllDrives=True,
        )
        .execute()
    )
    print(
        f"[GDRIVE] Moved '{updated.get('name')}' ({file_id}) "
        f"from ScriptWise_Queue to ScriptWise_Done ({done_folder_id}).",
        flush=True,
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Google Drive queue poller for ScriptWise.")
    sub = parser.add_subparsers(dest="command", required=True)

    fetch_p = sub.add_parser("fetch", help="Fetch oldest JSON episode from ScriptWise_Queue")
    fetch_p.add_argument(
        "--queue-folder-id",
        default=os.environ.get("GDRIVE_QUEUE_FOLDER_ID", DEFAULT_QUEUE_FOLDER_ID),
    )
    fetch_p.add_argument("--dest-dir", default="queue")

    update_p = sub.add_parser("update", help="Update an existing Drive JSON file in-place")
    update_p.add_argument("--file-id", required=True)
    update_p.add_argument("--local-path", required=True)

    done_p = sub.add_parser("complete", help="Move completed JSON file to ScriptWise_Done")
    done_p.add_argument("--file-id", required=True)
    done_p.add_argument(
        "--queue-folder-id",
        default=os.environ.get("GDRIVE_QUEUE_FOLDER_ID", DEFAULT_QUEUE_FOLDER_ID),
    )
    done_p.add_argument(
        "--done-folder-id",
        default=os.environ.get("GDRIVE_DONE_FOLDER_ID", DEFAULT_DONE_FOLDER_ID),
    )

    args = parser.parse_args()
    try:
        if args.command == "fetch":
            return cmd_fetch(args.queue_folder_id, Path(args.dest_dir))
        if args.command == "update":
            return cmd_update(args.file_id, Path(args.local_path))
        if args.command == "complete":
            return cmd_complete(args.file_id, args.queue_folder_id, args.done_folder_id)
    except Exception as exc:  # noqa: BLE001
        print(f"[GDRIVE] ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
