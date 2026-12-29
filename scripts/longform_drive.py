#!/usr/bin/env python3
"""Google Drive helper for ScriptWise Longform queue (ScriptWise_Longform_Queue).

Completely separate from scripts/gdrive_queue.py so the 9:16 Shorts pipeline
remains untouched. Finds folders by name (with optional ID overrides via env).
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
from pathlib import Path
from typing import Any

DEFAULT_QUEUE_FOLDER_NAME = "ScriptWise_Longform_Queue"
DEFAULT_DONE_FOLDER_NAME = "ScriptWise_Longform_Done"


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


def find_folder_by_name(service: Any, folder_name: str) -> str | None:
    escaped = folder_name.replace("'", "\\'")
    query = (
        f"name = '{escaped}' and mimeType = 'application/vnd.google-apps.folder' "
        "and trashed = false"
    )
    results = (
        service.files()
        .list(
            q=query,
            pageSize=10,
            fields="files(id, name, parents)",
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
        )
        .execute()
    )
    files = results.get("files") or []
    return str(files[0]["id"]) if files else None


def find_or_create_folder(
    service: Any,
    folder_name: str,
    explicit_id: str | None = None,
    parent_id: str | None = None,
) -> str:
    if explicit_id:
        return explicit_id
    existing = find_folder_by_name(service, folder_name)
    if existing:
        return existing
    body: dict[str, Any] = {
        "name": folder_name,
        "mimeType": "application/vnd.google-apps.folder",
    }
    if parent_id:
        body["parents"] = [parent_id]
    created = (
        service.files()
        .create(body=body, fields="id, name", supportsAllDrives=True)
        .execute()
    )
    print(
        f"[LONGFORM-GDRIVE] Created folder '{created['name']}' (id={created['id']}).",
        flush=True,
    )
    return str(created["id"])


def build_chapter_matrix(episode: dict[str, Any]) -> list[dict[str, Any]]:
    chapters = episode.get("chapters") or []
    matrix: list[dict[str, Any]] = []
    for idx, ch in enumerate(chapters):
        matrix.append(
            {
                "index": idx,
                "padded_index": f"{idx:02d}",
                "id": str(ch.get("id") or f"chapter_{idx + 1}"),
                "title": str(ch.get("title") or f"Chapter {idx + 1}"),
            }
        )
    return matrix


def cmd_fetch(queue_folder_name: str, queue_folder_id: str, dest_dir: Path) -> int:
    from googleapiclient.http import MediaIoBaseDownload

    service = build_drive_service()
    resolved_queue_id = queue_folder_id or find_folder_by_name(service, queue_folder_name)
    if not resolved_queue_id:
        print(
            f"[LONGFORM-GDRIVE] Folder '{queue_folder_name}' not found on Drive (or not shared with service account).",
            flush=True,
        )
        write_github_output(
            {
                "found": "false",
                "episode_path": "",
                "drive_file_id": "",
                "queue_folder_id": "",
                "chapter_count": "0",
                "indices": "[]",
                "matrix": "[]",
            }
        )
        return 0

    query = f"'{resolved_queue_id}' in parents and trashed = false"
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
    all_files = results.get("files") or []
    json_files = [
        f
        for f in all_files
        if str(f.get("name", "")).lower().endswith(".json")
        or f.get("mimeType") == "application/json"
    ]
    print(
        f"[LONGFORM-GDRIVE] Polled '{queue_folder_name}' ({resolved_queue_id}): "
        f"{len(all_files)} total file(s), {len(json_files)} pending JSON episode(s).",
        flush=True,
    )
    for idx, item in enumerate(all_files, start=1):
        print(
            f"[LONGFORM-GDRIVE]   {idx}. {item.get('name')} (id={item.get('id')}, mimeType={item.get('mimeType')})",
            flush=True,
        )

    if not json_files:
        write_github_output(
            {
                "found": "false",
                "episode_path": "",
                "drive_file_id": "",
                "queue_folder_id": resolved_queue_id,
                "chapter_count": "0",
                "indices": "[]",
                "matrix": "[]",
            }
        )
        return 0

    chosen = json_files[0]
    file_id = str(chosen["id"])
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
    episode = json.loads(dest_path.read_text(encoding="utf-8"))
    matrix = build_chapter_matrix(episode)
    if not matrix:
        raise RuntimeError(f"Longform episode '{file_name}' contains no 'chapters' array.")
    indices = [m["index"] for m in matrix]

    print(
        f"[LONGFORM-GDRIVE] Downloaded '{file_name}' (id={file_id}) with {len(matrix)} chapter(s) -> {dest_path}",
        flush=True,
    )
    write_github_output(
        {
            "found": "true",
            "episode_path": str(dest_path),
            "drive_file_id": file_id,
            "drive_file_name": file_name,
            "queue_folder_id": resolved_queue_id,
            "chapter_count": str(len(matrix)),
            "indices": json.dumps(indices),
            "matrix": json.dumps(matrix, ensure_ascii=False),
        }
    )
    return 0


def cmd_matrix(episode_path: Path) -> int:
    """Emit chapter matrix JSON from a local episode file (used by workflow_dispatch)."""
    if not episode_path.exists():
        raise RuntimeError(f"Episode file not found: {episode_path}")
    episode = json.loads(episode_path.read_text(encoding="utf-8"))
    matrix = build_chapter_matrix(episode)
    if not matrix:
        raise RuntimeError(f"Longform episode '{episode_path}' contains no 'chapters' array.")
    indices = [m["index"] for m in matrix]
    print(
        f"[LONGFORM-GDRIVE] Prepared matrix for '{episode_path}' with {len(matrix)} chapter(s).",
        flush=True,
    )
    write_github_output(
        {
            "found": "true",
            "episode_path": str(episode_path),
            "chapter_count": str(len(matrix)),
            "indices": json.dumps(indices),
            "matrix": json.dumps(matrix, ensure_ascii=False),
        }
    )
    return 0


def update_drive_file_json(file_id: str, local_path: Path) -> None:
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
        f"[LONGFORM-GDRIVE] Updated '{updated.get('name')}' ({file_id}) in-place with publish state.",
        flush=True,
    )


def cmd_complete(
    file_id: str,
    queue_folder_id: str,
    done_folder_name: str,
    done_folder_id: str,
) -> int:
    service = build_drive_service()
    file_meta = (
        service.files()
        .get(fileId=file_id, fields="parents,name", supportsAllDrives=True)
        .execute()
    )
    current_parents = file_meta.get("parents") or ([queue_folder_id] if queue_folder_id else [])
    parent_for_done = None
    if current_parents:
        try:
            q_meta = (
                service.files()
                .get(fileId=current_parents[0], fields="parents", supportsAllDrives=True)
                .execute()
            )
            parent_for_done = (q_meta.get("parents") or [None])[0]
        except Exception:  # noqa: BLE001
            parent_for_done = None

    resolved_done_id = find_or_create_folder(
        service,
        done_folder_name,
        explicit_id=done_folder_id or None,
        parent_id=parent_for_done,
    )
    remove_parents = ",".join(current_parents)
    updated = (
        service.files()
        .update(
            fileId=file_id,
            addParents=resolved_done_id,
            removeParents=remove_parents,
            fields="id, name, parents",
            supportsAllDrives=True,
        )
        .execute()
    )
    print(
        f"[LONGFORM-GDRIVE] Moved '{updated.get('name')}' ({file_id}) to '{done_folder_name}' ({resolved_done_id}).",
        flush=True,
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Google Drive queue helper for ScriptWise Longform.")
    sub = parser.add_subparsers(dest="command", required=True)

    fetch_p = sub.add_parser("fetch", help="Poll ScriptWise_Longform_Queue and emit chapter matrix")
    fetch_p.add_argument(
        "--queue-folder-name",
        default=os.environ.get("LONGFORM_QUEUE_FOLDER_NAME", DEFAULT_QUEUE_FOLDER_NAME),
    )
    fetch_p.add_argument(
        "--queue-folder-id",
        default=os.environ.get("LONGFORM_QUEUE_FOLDER_ID", ""),
    )
    fetch_p.add_argument("--dest-dir", default="longform_queue")

    matrix_p = sub.add_parser("matrix", help="Emit chapter matrix from a local JSON file")
    matrix_p.add_argument("--episode", required=True)

    update_p = sub.add_parser("update", help="Update an existing Drive JSON file in-place")
    update_p.add_argument("--file-id", required=True)
    update_p.add_argument("--local-path", required=True)

    done_p = sub.add_parser("complete", help="Move finished JSON to ScriptWise_Longform_Done")
    done_p.add_argument("--file-id", required=True)
    done_p.add_argument("--queue-folder-id", default=os.environ.get("LONGFORM_QUEUE_FOLDER_ID", ""))
    done_p.add_argument(
        "--done-folder-name",
        default=os.environ.get("LONGFORM_DONE_FOLDER_NAME", DEFAULT_DONE_FOLDER_NAME),
    )
    done_p.add_argument("--done-folder-id", default=os.environ.get("LONGFORM_DONE_FOLDER_ID", ""))

    args = parser.parse_args()
    try:
        if args.command == "fetch":
            return cmd_fetch(args.queue_folder_name, args.queue_folder_id, Path(args.dest_dir))
        if args.command == "matrix":
            return cmd_matrix(Path(args.episode))
        if args.command == "update":
            update_drive_file_json(args.file_id, Path(args.local_path))
            return 0
        if args.command == "complete":
            return cmd_complete(
                args.file_id,
                args.queue_folder_id,
                args.done_folder_name,
                args.done_folder_id,
            )
    except Exception as exc:  # noqa: BLE001
        print(f"[LONGFORM-GDRIVE] ERROR: {exc}", file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
