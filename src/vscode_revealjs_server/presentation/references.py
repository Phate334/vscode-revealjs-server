"""Static playback dependencies of a Reveal.js presentation."""

import posixpath
import re
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit

from vscode_revealjs_server.presentation.render import MD_LINK
from vscode_revealjs_server.projects.service import FsRejected, is_binary_rel


def _css_urls(css: str) -> list[str]:
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return re.findall(r"""(?:url\(\s*|@import\s+(?=['"]))['"]?([^'"\s)]+)""", css, re.I)


class _References(HTMLParser):
    def __init__(self, path: str):
        super().__init__()
        self.path = path
        self.urls: list[str] = []
        self.in_style = False

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if ("notes" in (fields.get("class") or "").split() or "data-notes" in fields
                or "data-separator-notes" in fields):
            raise FsRejected(f"{self.path}: remove speaker notes before publishing")
        self.in_style = tag == "style"
        for name, value in attrs:
            if not value:
                continue
            if name == "style":
                self.urls.extend(_css_urls(value))
            elif name in {"src", "href", "data-src", "poster", "data-background-image",
                          "data-background-video", "data-markdown"}:
                self.urls.append(value)

    def handle_endtag(self, tag):
        if tag == "style":
            self.in_style = False

    def handle_data(self, data):
        if self.in_style:
            self.urls.extend(_css_urls(data))


def dependencies(path: str, content: str) -> set[str]:
    if path.lower().endswith(".css"):
        urls = _css_urls(content)
    elif path.lower().endswith((".html", ".md")):
        if re.search(r"^\s*notes?:", content, re.I | re.M):
            raise FsRejected(f"{path}: remove speaker notes before publishing")
        if path.lower().endswith(".md"):
            content = re.sub(r"(?ms)^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?^ {0,3}\1[ \t]*$", "", content)
            content = re.sub(r"`[^`\n]*`", "", content)
        content = re.sub(r"<!--.*?-->", "", content, flags=re.S)
        parser = _References(path)
        parser.feed(content)
        parser.close()
        urls = parser.urls
        if path.lower().endswith(".md"):
            urls.extend(m["url"] for m in MD_LINK.finditer(content))
    else:
        return set()

    result = set()
    for url in urls:
        try:
            parsed = urlsplit(url)
        except ValueError as exc:
            raise FsRejected(f"{path}: invalid URL") from exc
        if parsed.scheme or parsed.netloc or not parsed.path:
            continue
        local = unquote(parsed.path)
        target = posixpath.normpath(posixpath.join(posixpath.dirname(path), local))
        # The bundled theme also lists legacy font formats alongside WOFF.
        if path.startswith("runtime/theme/fonts/") and target.endswith((".eot", ".ttf")):
            continue
        if (target.startswith(("/", "../")) or "\\" in local or posixpath.basename(target).lower() == "agents.md"
                or not (is_binary_rel(target) or target.lower().endswith((".css", ".js", ".md")))):
            raise FsRejected(f"{path}: unsupported public reference {url}")
        result.add(target)
    return result
