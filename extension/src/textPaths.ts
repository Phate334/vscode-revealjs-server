/** Collaborative text path helpers (mirrors server is_collaborative_text_rel). */

const COLLAB_TEXT_EXT = new Set([".md", ".css", ".html", ".yaml", ".yml", ".json"]);
export function ignoredPath(rel: string): boolean {
  return rel.split("/").some((part) => part.startsWith(".") || part.toLowerCase() === "node_modules");
}

const BINARY_EXT = new Set([
  ".png",
  ".jpg",
  ".jpeg",
  ".gif",
  ".webp",
  ".svg",
  ".mp4",
  ".webm",
  ".pdf",
  ".woff",
  ".woff2",
]);

function suffix(rel: string): string {
  const i = rel.lastIndexOf(".");
  return i < 0 ? "" : rel.slice(i).toLowerCase();
}

export function isBinaryPath(rel: string): boolean {
  return BINARY_EXT.has(suffix(rel));
}

/** True when path should bind to Y.Text in the documents map. */
export function isCollaborativeTextPath(rel: string): boolean {
  return !ignoredPath(rel) && !rel.startsWith("runtime/") && COLLAB_TEXT_EXT.has(suffix(rel));
}

export function sharedFile(rel: string): boolean {
  return !ignoredPath(rel) && (isBinaryPath(rel) || COLLAB_TEXT_EXT.has(suffix(rel))
    || /\.js$/i.test(rel) || (rel.startsWith("runtime/") && /\/(LICENSE|VERSION)$/.test(rel)));
}
