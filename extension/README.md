# RevealJS Collaboration

VS Code client for the collaborative presentation server. You edit a real local folder; text merges through Yjs and stays on disk across restarts.

Set `presentation.serverUrl` and run **Presentation: Register** for the first server account. **Create Presentation** starts a deck. **Invite Editors** copies a seven-day link. Use **Accept Invitation** to register or sign in and join. **Open Presentation** reuses a verified local workspace.

Keep `.presentation/` for offline recovery. **Disconnect** keeps local editing available. Reconnecting offers a comparison when both sides changed the same document.

**Create Version** records the synchronized draft. **Version History** opens a private rehearsal or lets the owner restore or publish a version. **Download Presentation** exports independent files for local Git use. Use matching server and extension releases.
