"""Serve the current collaborative workspace through private preview sessions."""

from __future__ import annotations

import mimetypes
from dataclasses import dataclass

from vscode_revealjs_server.presentation.render import rewrite_chapter_relative_urls
from vscode_revealjs_server.projects import versions
from vscode_revealjs_server.projects.service import FsRejected, project_service


@dataclass(frozen=True)
class PreviewBytes:
    body: bytes
    media_type: str


def guess_media(path: str) -> str:
    mt, _ = mimetypes.guess_type(path)
    if mt:
        return mt
    if path.endswith((".yaml", ".yml")):
        return "text/yaml; charset=utf-8"
    return "application/octet-stream"


def resolve_path(project_id: str, rel: str, version: str | None = None) -> PreviewBytes | None:
    """Resolve preview/{rel} from CRDT documents map or collaborative workspace/assets."""
    if not rel or ".." in rel.split("/") or rel.startswith(("/", "\\")):
        raise FsRejected(f"invalid preview path: {rel!r}")

    prefix = f"/preview/{project_id}"
    if version:
        prefix += f"/versions/{version}"
        source = versions.load(project_id, version, binary=True)
        payload = next((row["content"].encode() for row in source["files"] if row["path"] == rel), None)
        if payload is None:
            payload = next((row["data"] for row in source["assets"] if row["path"] == rel), None)
    else:
        payload = project_service.workspace_file(project_id, rel)
    if payload is None:
        return None
    if rel.lower().endswith(".md"):
        text = rewrite_chapter_relative_urls(payload.decode("utf-8"), rel, prefix)
        return PreviewBytes(text.encode("utf-8"), "text/markdown; charset=utf-8")
    return PreviewBytes(payload, guess_media(rel))

