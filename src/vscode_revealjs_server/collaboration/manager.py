"""In-memory collaboration rooms: WebSocket fan-out + pycrdt Doc per project_id."""

from __future__ import annotations

import asyncio
import os
import shutil
import uuid
from pathlib import Path

from fastapi import WebSocket
from pycrdt import Doc
from starlette.websockets import WebSocketDisconnect, WebSocketState

from vscode_revealjs_server.collaboration import protocol as proto
from vscode_revealjs_server.projects import versions
from vscode_revealjs_server.projects.service import FsRejected, _atomic_write_bytes, is_collaborative_text_rel, project_service

_DATA_DIR = Path(os.environ.get("COLLAB_DATA_DIR", str(Path.cwd() / ".data" / "collaboration")))


class CollaborationRoom:
    def __init__(self, project_id: str) -> None:
        self.project_id = project_id
        self.clients: set[WebSocket] = set()
        self.epoch = (project_service._read_meta(project_id) or {}).get("restored_revision", 0)
        self.doc = Doc()
        # CRDT blob generation counter (not workspace topology revision).
        self.crdt_generation = 0
        self._load()

    def _blob_path(self, revision: int | None = None) -> Path:
        epoch = self.epoch if revision is None else revision
        suffix = f"-{epoch}" if epoch else ""
        return _DATA_DIR / f"{self.project_id}{suffix}.ydoc"

    def _load(self) -> None:
        path = self._blob_path()
        if path.is_file():
            blob = path.read_bytes()
            if blob:
                self.doc.apply_update(blob)
                self.crdt_generation = 1
        # Empty room + known project → seed from workspace slide.md so dual clients
        # do not both insert the same file (CRDT concat / duplicate text).
        if self.snapshot() is None:
            self._seed_from_project()

    def _seed_from_project(self) -> None:
        """Seed documents map from workspace text files; migrate legacy content key."""
        from pycrdt import Map, Text

        docs = self.doc.get("documents", type=Map)
        self._migrate_legacy_content(docs)

        seeded = False
        for rel in project_service.list_collaborative_text_paths(self.project_id):
            existing = docs.get(rel)
            if existing is not None and str(existing):
                continue
            body = project_service.read_workspace_text(self.project_id, rel)
            if body is None:
                continue
            if existing is None:
                ytext = Text()
                docs[rel] = ytext
            else:
                ytext = existing
            if body and not str(ytext):
                ytext.insert(0, body)
                seeded = True
            elif existing is None:
                seeded = True
        if seeded or list(docs.keys()):
            self.crdt_generation = max(self.crdt_generation, 1)
            if seeded:
                self._persist()

    def _migrate_legacy_content(self, docs: object) -> None:
        """Move single-file PoC Y.Text('content') into documents[slide_path]."""
        from pycrdt import Map, Text

        assert isinstance(docs, Map)
        if list(docs.keys()):
            return
        legacy = self.doc.get("content", type=Text)
        body = str(legacy)
        if not body:
            return
        slide = project_service.collaborative_slide_path(self.project_id) or "slide.md"
        ytext = Text()
        docs[slide] = ytext
        ytext.insert(0, body)
        self.crdt_generation = max(self.crdt_generation, 1)
        self._persist()

    def _persist(self) -> None:
        """Atomic merged-state blob (encodeStateAsUpdate / get_update); no update log (#6)."""
        _atomic_write_bytes(self._blob_path(), self.doc.get_update())

    def restore(self, version_id: str, expected: str, author: str) -> int:
        """Stage a new workspace and Yjs blob, then commit both via the metadata pointer."""
        from pycrdt import Map, Text

        pid = self.project_id
        with project_service._mut:
            source = versions.load(pid, version_id, binary=True)
            current = project_service.snapshot(pid)
            if current["content_hash"] != expected:
                raise FsRejected("Draft changed. Review the current draft before restoring.")
            if expected == source["content_hash"]:
                return self.epoch
            if not any(v["content_hash"] == expected for v in versions.history(pid)):
                versions.save(pid, "Before restore", author, uuid.uuid4().hex)
            meta = project_service._read_meta(pid)
            revision = meta["structure_revision"] + 1
            old, blob = project_service._workspace(pid), self._blob_path()
            target = old.parent / f"workspace-{revision}"
            # Only a failed, uncommitted attempt can occupy the next revision.
            if target.exists():
                shutil.rmtree(target)
            staged = Doc()
            staged.apply_update(self.doc.get_update())
            docs = staged.get("documents", type=Map)
            texts = {f["path"]: f["content"] for f in source["files"] if is_collaborative_text_rel(f["path"])}
            for key in list(docs.keys()):
                if key not in texts:
                    del docs[key]
            for key, content in texts.items():
                if key not in docs:
                    docs[key] = Text()
                text = docs[key]
                if str(text) != content:
                    text.clear()
                    if content:
                        text.insert(0, content)
            target.mkdir()
            try:
                for rel in source["directories"]:
                    (target / rel).mkdir(parents=True, exist_ok=True)
                for row in source["files"]:
                    (target / row["path"]).write_text(row["content"], encoding="utf-8")
                for row in source["assets"]:
                    (target / row["path"]).write_bytes(row["data"])
                _atomic_write_bytes(self._blob_path(revision), staged.get_update())
                assets = {row["path"]: {"revision": revision, "size": row["size"], "content_hash": row["content_hash"]}
                          for row in source["assets"]}
                meta.update(structure_revision=revision, restored_revision=revision, assets=assets, operation_receipts={})
                project_service._write_meta(meta)
            except Exception:
                shutil.rmtree(target, ignore_errors=True)
                self._blob_path(revision).unlink(missing_ok=True)
                raise
            self.doc = staged
            self.crdt_generation += 1
            self.epoch = revision
            shutil.rmtree(old, ignore_errors=True)
            blob.unlink(missing_ok=True)
            return revision

    def snapshot(self) -> bytes | None:
        update = self.doc.get_update()
        # empty yjs update is b"\x00\x00"
        if self.crdt_generation <= 0 or update == b"\x00\x00":
            return None
        return update

    def collaborative_texts(self) -> dict[str, str]:
        """All path → text currently in the documents map."""
        from pycrdt import Map

        if self.crdt_generation <= 0:
            return {}
        docs = self.doc.get("documents", type=Map)
        out: dict[str, str] = {}
        for key in docs.keys():
            if isinstance(key, str):
                out[key] = str(docs[key])
        return out

    def apply_fs_to_documents(self, operation: dict) -> bytes | None:
        """Keep documents map aligned with topology create/delete/rename; return yjs update."""
        from pycrdt import Map, Text


        kind = operation.get("kind")
        before = self.doc.get_state()
        docs = self.doc.get("documents", type=Map)
        changed = False

        if kind == "create":
            path = operation.get("path")
            if isinstance(path, str) and is_collaborative_text_rel(path):
                content = operation.get("content") or ""
                if not isinstance(content, str):
                    content = ""
                existing = docs.get(path)
                if existing is None:
                    ytext = Text()
                    docs[path] = ytext
                    if content:
                        ytext.insert(0, content)
                    changed = True

        elif kind == "delete":
            path = operation.get("path")
            if isinstance(path, str):
                for key in list(docs.keys()):
                    if key == path or key.startswith(path + "/"):
                        del docs[key]
                        changed = True
        elif kind in ("rename", "move"):
            frm = operation.get("from")
            to = operation.get("to")
            if isinstance(frm, str) and isinstance(to, str):
                keys = list(docs.keys())
                # File rename
                if frm in keys:
                    body = str(docs[frm])
                    del docs[frm]
                    if is_collaborative_text_rel(to):
                        ytext = Text()
                        docs[to] = ytext
                        if body:
                            ytext.insert(0, body)
                    changed = True
                else:
                    # Chapter directory rename: move prefixed keys
                    prefix = frm + "/"
                    for key in keys:
                        if isinstance(key, str) and key.startswith(prefix):
                            suffix = key[len(prefix) :]
                            new_key = f"{to}/{suffix}"
                            body = str(docs[key])
                            del docs[key]
                            if is_collaborative_text_rel(new_key):
                                ytext = Text()
                                docs[new_key] = ytext
                                if body:
                                    ytext.insert(0, body)
                            changed = True

        if not changed:
            return None
        self.crdt_generation += 1
        self._persist()
        return self.doc.get_update(before)

    async def apply_and_broadcast(self, update: bytes, sender: WebSocket) -> None:
        with project_service._mut:
            self.doc.apply_update(update)
            self.crdt_generation += 1
            self._persist()
        await self.broadcast(update, exclude=sender)

    async def presence(self) -> None:
        active = [{"username": ws.state.username, "path": ws.state.chapter}
                  for ws in self.clients if hasattr(ws.state, "chapter")]
        message = proto.encode({"type": "presence", "members": active})
        await self.broadcast(message, presence=True)

    async def broadcast(self, data: bytes | str, *, exclude: WebSocket | None = None, presence: bool = False) -> None:
        for client in tuple(self.clients):
            if client is exclude or (presence and not hasattr(client.state, "chapter")):
                continue
            if client.client_state != WebSocketState.CONNECTED:
                self.clients.discard(client)
                continue
            try:
                if isinstance(data, bytes):
                    await client.send_bytes(data)
                else:
                    await client.send_text(data)
            except Exception:
                self.clients.discard(client)


class CollaborationManager:
    def __init__(self) -> None:
        self._rooms: dict[str, CollaborationRoom] = {}
        # ponytail: one lock for all projects' fs ops. Ceiling: cross-project contention.
        # Upgrade: per-project lock or DB transaction.
        self._fs_lock = asyncio.Lock()
        project_service.collaborative_state = self.collaborative_state

    def room(self, project_id: str) -> CollaborationRoom:
        with project_service._mut:
            if project_id not in self._rooms:
                self._rooms[project_id] = CollaborationRoom(project_id)
            return self._rooms[project_id]

    def collaborative_state(self, project_id: str) -> tuple[dict[str, str], bytes | None]:
        with project_service._mut:
            room = self.room(project_id)
            return room.collaborative_texts(), room.snapshot()

    async def apply_operations(self, project_id: str, operations: list[dict], base: int) -> dict:
        """Commit a prefix in order. Return receipts plus the first failure; never hide partial success."""
        async with self._fs_lock:
            room = self.room(project_id)
            result: dict = {"results": [], "structure_revision": project_service.structure_revision(project_id)}
            updates: list[bytes] = []
            with project_service._mut:
                for index, operation in enumerate(operations):
                    before = project_service.structure_revision(project_id)
                    try:
                        revision, normalized = project_service.apply_fs_operation(
                            project_id, operation, base_revision=base,
                        )
                    except (FsRejected, OSError) as exc:
                        result["failed"] = {"index": index, "message": str(exc)}
                        break
                    result["results"].append({"structure_revision": revision, "operation": normalized})
                    # Replayed HTTP receipts must not reapply a rename/delete to the Y.Doc.
                    if project_service.structure_revision(project_id) != before:
                        update = room.apply_fs_to_documents(normalized)
                        if update is not None:
                            updates.append(update)
                    base = project_service.structure_revision(project_id) or 0
                result["structure_revision"] = project_service.structure_revision(project_id)
            for update in updates:
                await room.broadcast(update)
            if result["results"]:
                await room.broadcast(proto.encode({
                    "type": "workspace.operations", **result,
                }))
            return result

    async def handle(
        self,
        ws: WebSocket,
        project_id: str,
        *,
        can_write: bool,
    ) -> None:
        await ws.accept()
        room = self.room(project_id)
        try:
            raw = await ws.receive_text()
            msg = proto.decode(raw)
        except Exception:
            await ws.send_text(proto.encode(proto.error("bad_hello", "expected hello JSON")))
            await ws.close()
            return

        if msg.get("type") != proto.HELLO:
            await ws.send_text(proto.encode(proto.error("bad_hello", "first message must be hello")))
            await ws.close()
            return

        client_id = msg.get("client_id")
        if not client_id or not isinstance(client_id, str):
            await ws.send_text(proto.encode(proto.error("bad_hello", "client_id required")))
            await ws.close()
            return

        if msg.get("protocol_version") != proto.PROTOCOL_VERSION:
            await ws.send_text(proto.encode(proto.error("protocol_version", "upgrade to protocol v2")))
            await ws.close(code=4400)
            return
        last_known = msg.get("last_known_structure_revision")
        last_known_rev: int | None = None
        if isinstance(last_known, int) and not isinstance(last_known, bool):
            last_known_rev = last_known
        elif last_known is not None:
            await ws.send_text(
                proto.encode(proto.error("bad_hello", "last_known_structure_revision must be int"))
            )
            await ws.close()
            return

        if not project_service.can_read(project_id, ws.state.user_id):
            await ws.close(code=4403)
            return
        with project_service._mut:
            server_rev = project_service.structure_revision(project_id) or 0
            snap = room.snapshot()
            generation = room.crdt_generation
            epoch = room.epoch
        guarded = msg.get("guard_reconnect") is True and can_write and snap is not None
        if epoch and not guarded:
            await ws.close(code=4403, reason="Restore requires a current extension")
            return
        ready = proto.ready(structure_revision=server_rev, has_snapshot=snap is not None, can_write=can_write)
        await ws.send_text(proto.encode({**ready, "guard_reconnect": guarded, "restored_revision": epoch}))
        if snap is not None:
            await ws.send_bytes(snap)

        if guarded:
            # While the editor reviews its temporary merge, no live frames may enter that merge.
            try:
                update = await ws.receive_bytes()
            except WebSocketDisconnect:
                return
            if not project_service.can_read(project_id, ws.state.user_id):
                await ws.close(code=4403)
                return
            if epoch != room.epoch or (update and room.crdt_generation != generation):
                await ws.close(code=4410, reason="Shared text changed during reconnect")
                return
            # No await between the generation check and applying the update.
            if update:
                await room.apply_and_broadcast(update, sender=ws)
            with project_service._mut:
                accepted = room.snapshot()
            if epoch != room.epoch:
                await ws.close(code=4410)
                return
        if not project_service.can_read(project_id, ws.state.user_id):
            await ws.close(code=4403)
            return
        room.clients.add(ws)
        if guarded:
            try:
                await ws.send_bytes(accepted)
            except Exception:
                room.clients.discard(ws)
                raise
        # The ready frame never advances the client's last-applied structure cursor.
        server_rev = project_service.structure_revision(project_id) or 0
        # ponytail: reconnect gaps require a full snapshot until operations can be replayed.
        if last_known_rev is not None and server_rev > last_known_rev:
            await ws.send_text(
                proto.encode(
                    proto.reconcile_required(
                        structure_revision=server_rev,
                        reason="revision_gap",
                    )
                )
            )

        try:
            while True:
                message = await ws.receive()
                if message["type"] == "websocket.disconnect":
                    break
                if epoch != room.epoch or ws not in room.clients:
                    return
                if "bytes" in message and message["bytes"] is not None:
                    if not can_write:
                        await ws.send_text(
                            proto.encode(proto.error("forbidden", "write permission required"))
                        )
                        continue
                    await room.apply_and_broadcast(message["bytes"], sender=ws)
                    continue
                text = message.get("text")
                if text is None:
                    continue
                try:
                    control = proto.decode(text)
                except Exception:
                    await ws.send_text(proto.encode(proto.error("bad_message", "invalid JSON")))
                    continue
                ctype = control.get("type")
                if ctype == "presence":
                    chapter = control.get("path")
                    ws.state.chapter = chapter if isinstance(chapter, str) and len(chapter) <= 512 else ""
                    await room.presence()
                elif ctype == proto.PING:
                    await ws.send_text(proto.encode({**proto.pong(), "id": control.get("id")}))
                elif ctype == proto.HELLO:
                    await ws.send_text(proto.encode(proto.error("already_joined", "hello already sent")))
                else:
                    await ws.send_text(
                        proto.encode(proto.error("unknown_type", f"unsupported type: {ctype}"))
                    )
        except WebSocketDisconnect:
            pass
        finally:
            room.clients.discard(ws)
            if hasattr(ws.state, "chapter"):
                await room.presence()

    async def notify_asset_changed(
        self,
        project_id: str,
        *,
        path: str,
        revision: int,
        content_hash: str,
        size: int,
    ) -> None:
        """Notify every client, including the writer, without a second revision message."""
        room = self.room(project_id)
        await room.broadcast(proto.encode({
            "type": "asset.changed", "path": path, "revision": revision,
            "structure_revision": revision, "content_hash": content_hash, "size": size,
        }))


manager = CollaborationManager()
