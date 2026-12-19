"""Freeze collaborative text, assets and the project runtime in an immutable release."""

from __future__ import annotations

import mimetypes
import shutil
import uuid
from pathlib import Path
from typing import Any

from vscode_revealjs_server.presentation.references import dependencies
from vscode_revealjs_server.presentation.render import rewrite_chapter_relative_urls
from vscode_revealjs_server.projects import versions
from vscode_revealjs_server.projects.service import (
    FsRejected,
    _now,
    project_service,
)


def publish(project_id: str, version_id: str | None = None) -> dict[str, Any]:
    """Snapshot collaborative state into a self-contained release dir; update slug."""
    cap = versions.load(project_id, version_id, binary=True) if version_id else project_service.capture_workspace(project_id)
    if cap is None:
        raise FsRejected("project not found")

    release_id = f"rel_{uuid.uuid4().hex[:12]}"
    final, staging = project_service.release_staging_paths(project_id, release_id)
    if final.exists():
        raise FsRejected("release id collision")
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True, exist_ok=False)

    asset_base = f"/releases/{release_id}"
    try:
        files = {row["path"]: row["content"] for row in cap["files"]}
        assets = {row["path"]: row["data"] for row in cap["assets"]}
        pending = {"index.html"}
        written = set()
        while pending:
            rel = pending.pop()
            if rel not in assets and rel not in files:
                raise FsRejected(f"Missing presentation file: {rel}")
            written.add(rel)
            dest = staging / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if rel in assets:
                dest.write_bytes(assets[rel])
            else:
                content = files[rel]
                pending.update(dependencies(rel, content) - written)
                if rel.lower().endswith(".md"):
                    content = rewrite_chapter_relative_urls(content, rel, asset_base)
                dest.write_text(content, encoding="utf-8")
        staging.rename(final)
    except Exception:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        raise

    record = {
        "id": release_id,
        "version_id": version_id,
        "created_at": _now(),
        "structure_revision": int(cap["structure_revision"]),
        "content_hash": cap["content_hash"],
    }
    try:
        return project_service.commit_release(project_id, record)
    except Exception:
        shutil.rmtree(final, ignore_errors=True)
        raise


def read_published(root: Path, rel: str) -> tuple[bytes, str] | None:
    """Read one file inside a self-contained release directory."""
    rel = (rel or "").strip().lstrip("/")
    if rel in ("", "."):
        rel = "index.html"
    if ".." in rel.split("/") or rel.startswith(("\\",)):
        raise FsRejected(f"invalid release path: {rel!r}")
    root_r = root.resolve()
    dest = (root_r / rel).resolve()
    try:
        dest.relative_to(root_r)
    except ValueError as e:
        raise FsRejected(f"invalid release path: {rel!r}") from e

    if not dest.is_file():
        return None
    media, _enc = mimetypes.guess_type(str(dest))
    if dest.suffix == ".html":
        media = "text/html; charset=utf-8"
    elif dest.suffix == ".md":
        media = "text/markdown; charset=utf-8"
    elif dest.suffix in (".css",):
        media = "text/css; charset=utf-8"
    elif dest.suffix == ".js":
        media = "text/javascript; charset=utf-8"
    return dest.read_bytes(), media or "application/octet-stream"
