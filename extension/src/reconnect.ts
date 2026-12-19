import * as vscode from "vscode";
import * as Y from "yjs";
import { atomicWrite, hash, localPath } from "./localState";
import type { Entry } from "./reconciliation";
import { isCollaborativeTextPath } from "./textPaths";

/** Stage the entire update off the live document. Cancel leaves local Yjs identities intact. */
export async function reviewReconnect(
  folder: vscode.Uri, local: Y.Doc, snapshot: Uint8Array, baseline: Record<string, Entry>,
  status: (label: string) => void, restored: boolean,
): Promise<Uint8Array | undefined> {
  const staged = new Y.Doc();
  try {
    Y.applyUpdate(staged, snapshot);
    const before = Y.encodeStateAsUpdate(staged);
    const vector = Y.encodeStateVector(staged);
    const docs = staged.getMap<Y.Text>("documents");
    const remote = new Map([...docs].map(([rel, text]) => [rel, text.toString()]));
    const mine = new Map([...local.getMap<Y.Text>("documents")].map(([rel, text]) => [rel, text.toString()]));
    Y.applyUpdate(staged, Y.encodeStateAsUpdate(local, vector));
    for (const [rel, theirs] of remote) {
      const ours = mine.get(rel);
      const text = docs.get(rel);
      if (!text || ours === undefined || !isCollaborativeTextPath(rel)) continue;
      const merged = text.toString();
      if (merged === theirs || (!restored && ours !== theirs && baseline[rel]?.hash === hash(theirs))) continue;
      let selected = theirs;
      if (ours !== theirs && (restored || baseline[rel]?.hash !== hash(ours))) {
        status("Conflict · Review offline edits");
        const copy = (content: string) => {
          const filename = localPath(folder, `.presentation/recovery/${hash(content)}/${rel}`, true);
          atomicWrite(filename, content);
          return vscode.Uri.file(filename);
        };
        const left = copy(theirs), right = copy(ours);
        const diff = (uri: vscode.Uri, label: string) =>
          vscode.commands.executeCommand("vscode.diff", left, uri, `${rel} · Team ↔ ${label}`);
        await diff(right, "Local");
        while (true) {
          const choice = await vscode.window.showQuickPick(
            ["Compare Local", "Compare Merge", "Use Remote", "Keep Local", "Use Merge"],
            { title: `${restored ? "Draft restored" : "Both edited"} ${rel} · Esc keeps this workspace offline` });
          if (!choice) return;
          if (choice === "Compare Local") await diff(right, "Local");
          else if (choice === "Compare Merge") await diff(copy(merged), "Merge");
          else {
            selected = choice === "Keep Local" ? ours : choice === "Use Merge" ? merged : theirs;
            break;
          }
        }
      }
      if (selected !== merged) {
        text.delete(0, text.length);
        text.insert(0, selected);
      }
    }
    if (Buffer.from(before).equals(Y.encodeStateAsUpdate(staged))) return new Uint8Array();
    return Y.encodeStateAsUpdate(staged, vector);
  } finally {
    staged.destroy();
  }
}
