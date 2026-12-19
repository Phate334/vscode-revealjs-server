"""Private, immutable presentation sources. No collaboration credentials or Yjs history."""

import base64
import hashlib
import json
import uuid

from .service import FsRejected, _atomic_write_bytes, _now, project_service


def bundle(snapshot: dict) -> dict:
    snapshot.pop("yjs_state")
    for asset in snapshot["assets"]:
        asset["data"] = base64.b64encode(asset["data"]).decode("ascii")
    return snapshot


def history(project_id: str) -> list[dict]:
    meta = project_service._read_meta(project_id)
    return meta.get("versions", []) if meta else []


def save(project_id: str, name: str, author: str, request_id: str) -> dict:
    with project_service._mut:
        meta = project_service._read_meta(project_id)
        if not meta or not name.strip():
            raise FsRejected("A presentation and version name are required")
        records = meta.setdefault("versions", [])
        for record in records:
            if record["request_id"] == request_id and record["author"] == author:
                return record
        snapshot = bundle(project_service.capture_workspace(project_id))
        payload = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")).encode()
        record = {
            "id": uuid.uuid4().hex, "number": len(records) + 1, "name": name.strip(),
            "author": author, "created_at": _now(), "request_id": request_id,
            "content_hash": snapshot["content_hash"], "sha256": hashlib.sha256(payload).hexdigest(),
        }
        path = project_service._project_dir(project_id) / "versions" / record["id"]
        _atomic_write_bytes(path, payload)
        records.append(record)
        try:
            project_service._write_meta(meta)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return record


def load(project_id: str, version_id: str, *, binary: bool = False) -> dict:
    record = next((v for v in history(project_id) if v["id"] == version_id), None)
    if not record:
        raise FsRejected("Version not found")
    path = project_service._project_dir(project_id) / "versions" / record["id"]
    if not path.is_file() or hashlib.sha256(payload := path.read_bytes()).hexdigest() != record["sha256"]:
        raise FsRejected("Version is missing or damaged")
    snapshot = json.loads(payload)
    if binary:
        for asset in snapshot["assets"]:
            asset["data"] = base64.b64decode(asset["data"], validate=True)
    return snapshot
