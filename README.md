# vscode-revealjs-server

Collaborative Reveal.js presentations. The FastAPI server holds the shared workspace. The VS Code extension edits a real local folder and stays in sync.

## Requirements

- Docker (Compose v2)
- VS Code 1.139+
- This repo’s [Releases](https://github.com/Phate334/vscode-revealjs-server/releases) and GHCR image (private packages need `docker login ghcr.io`)

## Start the server

Compose starts with no accounts. Register the first user from VS Code. Optional `AUTH_DEMO_USER` (`username:password`, comma-separated) only seeds users that do not exist yet; passwords are stored as hashes.

```bash
docker login ghcr.io   # if the package is private
docker compose pull
docker compose up -d
```

Health check: `http://127.0.0.1:8000/health`

The image is `ghcr.io/phate334/vscode-revealjs-server:<version>` (stable tags also include `:latest`). The Compose tag matches `pyproject.toml`. Optional: `AUTH_JWT_SECRET`, `AUTH_ACCESS_TTL_SEC`, `AUTH_REFRESH_TTL_SEC`. If `ENV` or `ENVIRONMENT` is `production` or `prod`, `AUTH_JWT_SECRET` must be set and must not be the dev default. Local Compose leaves those unset.

## Install the extension

Download the VSIX matching the Compose image from [Releases](https://github.com/Phate334/vscode-revealjs-server/releases), then install it:

```bash
code --install-extension "path/to/vscode-revealjs-collaboration-<version>.vsix"
```

Or in VS Code: **Extensions → … → Install from VSIX…**

## Use it

1. Set `presentation.serverUrl` (default `http://127.0.0.1:8000`). Run **Presentation: Register** for the first account. Later users can register through an [invitation](docs/account-invite.md).
2. Run **Create Presentation** or **Open Presentation**. Choose a local folder on first use. Owners share **Invite Editors** links. Recipients use **Accept Invitation** to sign in or register and join.
3. Edit the [presentation files](docs/collaborative-presentation-spec.md). Text syncs through Yjs even with Auto Save off. **Disconnect** keeps local editing and saving available.
4. Use **Synchronization Details**, **Retry Synchronization** or **Resolve Conflict** to review pending changes.
5. **Create Version** saves a named, private copy of the synchronized draft. **Download Presentation** exports the draft or a version to a new folder outside the collaborative workspace. It includes sources, assets and Reveal.js without a live connection. Use your local Git tools on that copy.
6. **Open Preview** follows the draft. **Version History** opens a fixed private preview for rehearsal. Preview sessions last ten minutes.
7. Owners can **Restore Draft** from history or **Publish** a version or the current draft. Restore saves unversioned changes, reconnects collaborators and leaves public playback unchanged. Publish copies the stable public URL.

Keep `.presentation/`: it holds durable text state and the offline journal. Keep private files outside the workspace or in a hidden folder such as `.private/`. All supported files, including unreferenced Markdown and JSON, are shared with project members.

## URLs

| URL | Meaning |
|-----|---------|
| `/preview/{project_id}/` | Private mutable preview; requires a preview session |
| `/releases/{release_id}/` | Immutable self-contained release |
| `/presentations/{slug}/` | The project’s current release |

See [workspace architecture](docs/workspace-architecture.md) for synchronization and preview access.
