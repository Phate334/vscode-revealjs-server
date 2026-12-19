"""Rewrite chapter-relative asset URLs for preview and published Markdown."""

from __future__ import annotations

import posixpath
import re
from urllib.parse import urlsplit

MD_LINK = re.compile(r"""(?P<before>!?\[[^\]]*\]\()(?P<url>[^\s)]+)(?P<after>(?:\s+["'][^"']*["'])?\))""")
_HTML_ATTR = re.compile(
    r"""(?P<before>\b(?:src|href|poster|data-src|data-background-image|data-background-video)\s*=\s*(["']))(?P<url>[^"']+)(?P<after>\2)""",
    re.I,
)


def rewrite_chapter_relative_urls(text: str, path: str, prefix: str) -> str:
    """Reveal resolves Markdown assets against the page, so include the chapter path."""
    def rewrite(match: re.Match[str]) -> str:
        url = match["url"]
        try:
            parsed = urlsplit(url)
        except ValueError:
            return match[0]
        if parsed.scheme or not parsed.path or url.startswith("/"):
            return match[0]
        target = posixpath.normpath(posixpath.join(posixpath.dirname(path), parsed.path))
        if target == ".." or target.startswith("../"):
            return match[0]
        absolute = parsed._replace(path=f"{prefix}/{target}").geturl()
        return match["before"] + absolute + match["after"]

    return _HTML_ATTR.sub(rewrite, MD_LINK.sub(rewrite, text))
