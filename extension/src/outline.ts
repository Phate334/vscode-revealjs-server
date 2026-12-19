import * as fs from "node:fs";
import * as path from "node:path";
import { randomUUID } from "node:crypto";
import * as vscode from "vscode";
import type { CollaborationClient } from "./collaborationClient";
import { isCollaborativeTextPath } from "./textPaths";
import { localPath } from "./localState";

type Chapter = { rel: string; start: number; end: number; html: string };
type Item = { rel: string; title: string; line: number; chapter?: Chapter; pages?: Item[] };
const mime = "application/vnd.code.tree.presentationoutline";

// Only move complete, empty external Markdown sections. Leave custom markup intact.
function chapters(html: string): Chapter[] {
  const result: Chapter[] = [];
  const tags = /<!--[\s\S]*?-->|<(script|style|template)\b[^>]*>[\s\S]*?<\/\1\s*>|<section\b([^>]*)>\s*<\/section\s*>/gi;
  for (const match of html.matchAll(tags)) {
    const rel = match[2]?.match(/\sdata-markdown\s*=\s*["'](?:\.\/)?([\p{L}\p{N}_.-]+(?:\/[\p{L}\p{N}_.-]+)?\.md)["']/iu)?.[1];
    if (!rel || !isCollaborativeTextPath(rel)) continue;
    result.push({ rel, start: match.index!, end: match.index! + match[0].length, html: match[0] });
  }
  return result;
}

export class Outline implements vscode.TreeDataProvider<Item>, vscode.TreeDragAndDropController<Item> {
  readonly dragMimeTypes = [mime];
  readonly dropMimeTypes = [mime];
  private readonly changed = new vscode.EventEmitter<void>();
  readonly onDidChangeTreeData = this.changed.event;
  private readonly index: vscode.Uri;
  private readonly view: vscode.TreeView<Item>;
  private members: { username: string; path: string }[] = [];

  private timer?: ReturnType<typeof setTimeout>;
  private readonly subscriptions: vscode.Disposable[] = [];

  constructor(private root: vscode.Uri, private client: CollaborationClient) {
    this.index = vscode.Uri.joinPath(root, "index.html");
    this.view = vscode.window.createTreeView("presentationOutline", { treeDataProvider: this, dragAndDropController: this });
    const watcher = vscode.workspace.createFileSystemWatcher(new vscode.RelativePattern(root, "{index.html,*.md,*/*.md}"));
    const refresh = () => {
      if (this.timer) clearTimeout(this.timer);
      this.timer = setTimeout(() => this.changed.fire(), 120);
    };
    this.subscriptions.push(this.view, this.changed, watcher,
      watcher.onDidChange(refresh), watcher.onDidCreate(refresh), watcher.onDidDelete(refresh),
      vscode.workspace.onDidChangeTextDocument(e => { if (/\.(html|md)$/i.test(e.document.fileName)) refresh(); }),
      vscode.window.onDidChangeActiveTextEditor(() => this.focus()));
    client.onPresence = members => {
      this.members = members;
      this.view.description = members.length ? `${new Set(members.map(m => m.username)).size} online` : "Offline";
      refresh();
    };
    client.onConnected = () => this.focus();
    void vscode.commands.executeCommand("setContext", "presentation.workspace", true);
  }

  dispose(): void {
    if (this.timer) clearTimeout(this.timer);
    this.subscriptions.forEach(item => item.dispose());
    void vscode.commands.executeCommand("setContext", "presentation.workspace", false);
  }

  private focus(): void {
    const uri = vscode.window.activeTextEditor?.document.uri;
    const rel = uri && vscode.workspace.getWorkspaceFolder(uri)?.uri.fsPath === this.root.fsPath
      ? vscode.workspace.asRelativePath(uri, false) : "";
    this.client.focus(isCollaborativeTextPath(rel) && rel.endsWith(".md") ? rel : "");
  }

  private read(rel: string): string {
    const filename = localPath(this.root, rel);
    if (!fs.existsSync(filename) || !fs.statSync(filename).isFile()) return "";
    return this.client.documents.get(rel)?.toString() ?? fs.readFileSync(filename, "utf8");
  }

  getChildren(item?: Item): Item[] {
    if (item) return item.pages ?? [];
    const list = chapters(this.read("index.html"));
    const result = list.map((chapter, i): Item => {
      const rel = chapter.rel;
      const lines = this.read(rel).split(/\r?\n/);
      const pages: Item[] = [];
      let line = 0;
      for (let n = 0; n <= lines.length; n++) {
        if (n < lines.length && !/^---?$/.test(lines[n])) continue;
        const title = lines.slice(line, n).find(s => /^#+\s/.test(s))?.replace(/^#+\s+/, "") ?? `Slide ${pages.length + 1}`;
        pages.push({ rel, title, line });
        line = n + 1;
      }
      const title = fs.existsSync(localPath(this.root, rel)) ? pages[0].title : `Missing: ${rel}`;
      return { rel, title: `${i + 1}. ${title}`, line: 0, chapter, pages };
    });
    for (const rel of this.client.documents.keys()) {
      if (isCollaborativeTextPath(rel) && /^(?:[\p{L}\p{N}_.-]+\/)?slide\.md$/iu.test(rel) && !list.some(c => c.rel === rel) && fs.existsSync(localPath(this.root, rel))) {
        result.push({ rel, title: `Unlisted · ${rel}`, line: 0 });
      }
    }
    return result;
  }

  getTreeItem(item: Item): vscode.TreeItem {
    const tree = new vscode.TreeItem(item.title, (item.pages?.length ?? 0) > 1 ? vscode.TreeItemCollapsibleState.Collapsed : undefined);
    const uri = vscode.Uri.file(localPath(this.root, item.rel));
    tree.tooltip = item.rel;
    tree.description = [...new Set(this.members.filter(m => m.path === item.rel).map(m => m.username))].join(", ");
    tree.command = { command: "vscode.open", title: "Open Slide", arguments: [uri, { selection: new vscode.Range(item.line, 0, item.line, 0) }] };
    return tree;
  }

  handleDrag(items: readonly Item[], transfer: vscode.DataTransfer): void {
    if (items[0]?.chapter) transfer.set(mime, new vscode.DataTransferItem(items[0].chapter));
  }

  async handleDrop(target: Item | undefined, transfer: vscode.DataTransfer): Promise<void> {
    const source: Chapter | undefined = transfer.get(mime)?.value;
    if (!source || (target && !target.chapter)) return;
    const doc = await vscode.workspace.openTextDocument(this.index);
    const current = chapters(doc.getText());
    const find = (c: Chapter) => current.findIndex(row => row.start === c.start && row.html === c.html);
    const from = find(source), to = target?.chapter ? find(target.chapter) : current.length - 1;
    if (from < 0 || to < 0 || from === to) return;
    const edit = new vscode.WorkspaceEdit();
    edit.delete(this.index, new vscode.Range(doc.positionAt(source.start), doc.positionAt(source.end)));
    const offset = from < to ? current[to].end : current[to].start;
    edit.insert(this.index, doc.positionAt(offset), from < to ? "\n" + source.html : source.html + "\n");
    if (!await vscode.workspace.applyEdit(edit)) throw new Error("Chapter order changed. Retry the move.");
  }

  async add(): Promise<void> {
    const title = await vscode.window.showInputBox({ title: "Add Chapter", prompt: "Chapter title" });
    if (!title?.trim()) return;
    const doc = await vscode.workspace.openTextDocument(this.index);
    const last = chapters(doc.getText()).at(-1);
    if (!last) throw new Error("Add an external Markdown section to index.html first");
    const rel = `chapter-${randomUUID().slice(0, 8)}/slide.md`;
    const filename = localPath(this.root, rel);
    fs.mkdirSync(path.dirname(filename));
    fs.writeFileSync(filename, `# ${title.trim()}\n`, { flag: "wx" });
    const edit = new vscode.WorkspaceEdit();
    edit.insert(this.index, doc.positionAt(last.end), `\n      <section data-markdown="${rel}" data-separator="^\\n---\\n$" data-separator-vertical="^\\n--\\n$"></section>`);
    if (!await vscode.workspace.applyEdit(edit)) throw new Error(`Chapter created but not listed: ${rel}`);
    await vscode.window.showTextDocument(vscode.Uri.file(filename), { selection: new vscode.Range(1, 0, 1, 0) });
  }

  async image(): Promise<void> {
    const editor = vscode.window.activeTextEditor;
    if (!editor || !editor.document.fileName.endsWith(".md") || vscode.workspace.getWorkspaceFolder(editor.document.uri)?.uri.fsPath !== this.root.fsPath
      || !this.client.documents.has(vscode.workspace.asRelativePath(editor.document.uri, false))) throw new Error("Open a shared Markdown chapter first");
    const [image] = await vscode.window.showOpenDialog({ filters: { Images: ["png", "jpg", "jpeg", "webp", "svg", "gif"] } }) ?? [];
    if (!image) return;
    const name = path.basename(image.fsPath).replace(/[^\p{L}\p{N}_.-]/gu, "-").replace(/^\.+/, "");
    const rel = vscode.workspace.asRelativePath(editor.document.uri, false);
    const dest = localPath(this.root, path.posix.join(path.posix.dirname(rel), name));
    if (image.fsPath !== dest) fs.copyFileSync(image.fsPath, dest, fs.constants.COPYFILE_EXCL);
    const selection = editor.selection;
    const beforeHeading = selection.isEmpty && !selection.start.character && /^#+\s/.test(editor.document.lineAt(selection.start).text);
    if (!await editor.edit(edit => edit.replace(selection, `![](${name})${beforeHeading ? "\n" : ""}`))) throw new Error("Retry inserting the image");
  }
}
