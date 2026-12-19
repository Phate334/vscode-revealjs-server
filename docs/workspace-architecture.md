# Workspace architecture

See the [presentation format](collaborative-presentation-spec.md) and [account permissions](account-invite.md).

## State ownership

- A local folder is a real filesystem replica. Git, shell commands and external editors are valid inputs.
- Collaborative Markdown, HTML, CSS, YAML and JSON use path → Y.Text bindings. `runtime/` is a vendored static tree, not collaborative text.
- The Workspace domain owns the CRDT document, topology, assets, operations and snapshots. Auth, Project membership/invites and Presentation releases retain their existing modules.
- `structure_revision` covers topology and binary changes only. Text updates can change `content_hash` without changing this revision. Releases are identified by `release_id` and `content_hash`.
- Snapshot, Preview and Publish resolve the same current CRDT text under the workspace mutation lock. Topology controls which paths exist; orphan CRDT keys cannot create preview/release files.
- JSON snapshots include an encoded Yjs state for clone initialization. Asset downloads carry the snapshot's expected hash and fail if the asset has since changed. Publish captures asset bytes under the same lock.

## Versions and restore

Named versions contain original text, folders and embedded asset bytes in a private JSON file. The project records a checksum, author, timestamp, sequence and request ID. Downloads omit Yjs history and local configuration. Fixed previews and releases read the selected immutable source, independent of later edits.

Restore checks the confirmed draft hash under the mutation lock, retains unversioned work and stages the workspace and Yjs state at a new revision. One metadata write switches both paths. Existing sockets reconnect before editing. Reconnect compares offline text with the restored draft, even when the restored text matches the old baseline. Pending filesystem operations cannot automatically rebase across a restore.

## Local safety and recovery

`.presentation/` contains workspace metadata, `yjs-state.bin`, saved-disk text baselines, the synchronization baseline and `offline-journal.json`. Yjs updates are written atomically and synchronously before returning from the update callback. Autosave is a user preference; the extension never calls ordinary Save to establish synchronization correctness.

The extension restores Yjs and captures local changes before opening the socket. Disconnect keeps local bindings and persistence active. Local filesystem bursts use a debounced Local → Server rescan. Remote notifications use a separate Server → Local merge.

Remote text updates reach unopened files and clean editors through the filesystem. If an editor has unsaved changes, Yjs merges into its buffer and leaves saving to the user. Synced describes the shared draft. It does not imply every local buffer has been saved. Preview and Publish stop if the local scan or synchronization fails.

Topology and binary intent is journaled before advancing the local baseline. A successful HTTP receipt acknowledges only its matching entries. A revision mismatch fetches fresh state and retries non-conflicting operations; conflicting entries remain on disk. Unrelated pending operations can continue.

Remote projection only modifies known, unchanged paths that are not protected by local intent. Dotfiles, hidden directories and `node_modules/` are ignored at every level. Only collaborative text formats, JavaScript, PNG/JPEG/GIF/WebP/SVG, MP4/WebM, PDF, WOFF/WOFF2 and runtime LICENSE/VERSION files are shared. Other file types remain local. Directory deletion is non-recursive, so unknown or ignored children survive. Unsupported paths and symlinks stop synchronization with a diagnostic rather than disappearing during reconciliation.

`Presentation: Resolve Conflict` makes an explicit Keep Local / Use Remote choice. It stores a recovery copy before applying the selection. Binary conflicts open a comparison. Keep Local retries the displayed revision, Use Remote preserves a recovery copy, and Keep Both uploads a separate local copy alongside the team file.

Legacy workspaces are read without overwriting their files. Differences from the initial server snapshot are preserved as conflicts and must be explicitly resolved. Legacy journal entries without a safe baseline are retained for recovery.

Single-node PoC ceilings remain: local filesystem storage, process-local locks, full Yjs-state writes, base64 binary journal payloads and retained HTTP operation receipts. These are not a multi-process database transaction or an unlimited large-file synchronization design. Filesystem/metadata failure during a server command requires recovery; the protocol reports the known committed prefix and never claims batch atomicity.

## Onboarding and authentication

Open reuses the recorded folder after checking the server origin and project ID. New workspaces reserve an empty child directory, download the snapshot and write metadata last. Import leaves the source folder intact.

`presentation.serverUrl` is the server origin for new actions. Existing workspaces use their recorded origin. Sessions and refresh operations are isolated by origin; commands sign in and resume the original action when needed.

Preview sessions last ten minutes and are scoped to the project and selected version or live draft. The signed URL bootstraps an HttpOnly, path-scoped cookie, then redirects to remove the token from the URL. HTML, assets, runtime files and the preview fingerprint endpoint all require that session. Responses use `private, no-store`; preview polling stops when authorization expires. Release URLs remain immutable. The public slug points to the current release.

## Protocol v2

The extension requests `guard_reconnect` in hello and requires a matching server. It merges the initial server snapshot with local updates in a temporary Y.Doc. If both changed the same file, compare team, local and merged text before sending the batch. Escape keeps the workspace offline. The server rejects a stale decision with close code 4410. Only after the accepted snapshot arrives does the client resume live updates. Older clients without the flag use the original v2 handshake until a restore, after which a matching extension is required.

Client → WebSocket: `hello`, binary Yjs updates, `presence`, `ping`.

Server → WebSocket: `ready`, binary Yjs updates, `presence`, `workspace.operations`, `asset.changed`, `reconcile_required`, `pong`, protocol errors. The ready frame never advances the last-applied topology cursor. A ping/pong barrier can flush text before Publish/Snapshot actions.

Durable filesystem commands use `POST /api/projects/{id}/workspace/operations`:

```json
{
  "base_revision": 42,
  "operations": [
    {"id": "stable-retry-id-1", "kind": "mkdir", "path": "02-market"},
    {"id": "stable-retry-id-2", "kind": "create", "path": "02-market/slide.md", "content": "# Market"}
  ]
}
```

Commands support `mkdir`, `create`, `delete`, `rename`, `move` and `write` (existing non-collaborative text only). Stable operation IDs deduplicate retries; reusing an ID for a different request is rejected. IDs are durable HTTP receipts, not WebSocket acknowledgement waiters.

For deletes, renames and moves the extension sends `expected_text_hashes`, a map of affected collaborative paths to their last local disk SHA-256 hashes. The server checks the current text under the mutation lock and rejects stale operations with HTTP 409. Older clients that omit this field only receive the structure revision check.

A successful response contains `structure_revision` and ordered `results`. A rejected batch returns HTTP 409 with `detail.results` containing the committed prefix and `detail.failed` naming the first failed index. The suffix is not applied. Committed operations are broadcast to all connected clients. Binary PUT/GET remains HTTP with asset revisions and `asset.changed` notifications.
