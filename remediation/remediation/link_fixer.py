"""
Link accessibility remediation module.

Provides fixes for links missing accessible names.
"""

from html.parser import HTMLParser
from dataclasses import dataclass
from typing import Optional, Tuple
import re
from urllib.parse import urlparse

from remediation.models import ChangeType
from remediation.utils.diff_utils import (
    generate_unified_diff as _generate_enhanced_unified_diff,
)


@dataclass
class LinkInfo:
    tag: str
    attributes: dict
    text_content: str
    start_tag: str
    line_number: int


@dataclass
class LinkFix:
    original_html: str
    fixed_html: str
    explanation: str
    aria_label_added: bool = False
    change_type: ChangeType = ChangeType.ADD_ACCESSIBLE_NAME


class LinkHTMLParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links: list[LinkInfo] = []
        self._in_link = False
        self._current_attrs: dict = {}
        self._link_text = ""
        self._start_pos = (0, 0)

    def handle_starttag(self, tag: str, attrs: list):
        if tag.lower() == "a":
            self._in_link = True
            self._current_attrs = {k.lower(): v for k, v in attrs}
            self._link_text = ""
            self._start_pos = self.getpos()

    def handle_endtag(self, tag: str):
        if tag.lower() == "a" and self._in_link:
            self.links.append(
                LinkInfo(
                    tag="a",
                    attributes=self._current_attrs,
                    text_content=self._link_text.strip(),
                    start_tag=self._build_tag(self._current_attrs),
                    line_number=self._start_pos[0],
                )
            )
            self._in_link = False
            self._current_attrs = {}
            self._link_text = ""

    def handle_data(self, data: str):
        if self._in_link:
            self._link_text += data

    def handle_startendtag(self, tag: str, attrs: list):
        if tag.lower() == "a":
            attrs_dict = {k.lower(): v for k, v in attrs}
            self.links.append(
                LinkInfo(
                    tag="a",
                    attributes=attrs_dict,
                    text_content="",
                    start_tag=self._build_tag(attrs_dict),
                    line_number=self.getpos()[0],
                )
            )

    def _build_tag(self, attrs: dict) -> str:
        if not attrs:
            return "<a>"
        parts = []
        for k in sorted(attrs.keys()):
            v = attrs[k]
            if v is None:
                parts.append(k)
            else:
                parts.append(f'{k}="{_escape_attr(str(v))}"')
        return f"<a {' '.join(parts)}>"


def has_accessible_name(link: LinkInfo) -> Tuple[bool, str]:
    attrs = link.attributes
    if attrs.get("aria-label"):
        return True, ""
    if attrs.get("aria-labelledby"):
        return True, ""
    if link.text_content.strip():
        return True, ""
    # title can be used by some AT, but it's not a robust accessible name; treat as missing when issue reported
    return False, "Link has no accessible name"


def infer_link_label(link: LinkInfo) -> str:
    attrs = link.attributes

    for key in ("aria-label", "title", "id", "name"):
        val = attrs.get(key)
        if val:
            readable = _to_readable(str(val))
            if readable:
                return readable

    href = attrs.get("href", "")
    if href:
        parsed = urlparse(href)
        # Use last meaningful path segment or host
        segment = ""
        if parsed.path:
            parts = [p for p in parsed.path.split("/") if p]
            if parts:
                segment = parts[-1]
        if not segment and parsed.netloc:
            segment = parsed.netloc
        readable = _to_readable(segment or href)
        if readable:
            # Avoid overly generic labels where possible
            if readable.lower() in {"", "index", "home"}:
                return "Home"
            return readable

    classes = (attrs.get("class") or "").split()
    class_labels = {
        "icon-home": "Home",
        "home": "Home",
        "icon-search": "Search",
        "search": "Search",
        "icon-close": "Close",
        "close": "Close",
        "icon-menu": "Menu",
        "menu": "Menu",
        "icon-back": "Back",
        "back": "Back",
        "icon-next": "Next",
        "next": "Next",
        "icon-prev": "Previous",
        "prev": "Previous",
    }
    for cls in classes:
        if cls.lower() in class_labels:
            return class_labels[cls.lower()]

    return "Link"


def _to_readable(text: str) -> str:
    # strip common file extensions
    text = re.sub(r'\.(html?|php|aspx?)$', '', text, flags=re.IGNORECASE)
    text = re.sub(r'[_-]+', ' ', text)
    text = re.sub(r'([a-z])([A-Z])', r'\1 \2', text)
    text = re.sub(r'\s+', ' ', text).strip()
    if not text:
        return ""
    words = [w.capitalize() for w in text.split() if w]
    return " ".join(words)


def _escape_attr(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace('"', "&quot;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def generate_link_fix(original_html: str, line_number: Optional[int] = None) -> LinkFix:
    parser = LinkHTMLParser()
    try:
        parser.feed(original_html)
    except Exception:
        return LinkFix(
            original_html=original_html,
            fixed_html=original_html,
            explanation="Could not parse HTML for link remediation",
            aria_label_added=False,
        )

    if not parser.links:
        return LinkFix(
            original_html=original_html,
            fixed_html=original_html,
            explanation="No link element found in HTML fragment",
            aria_label_added=False,
        )

    link = parser.links[0]
    has_name, _ = has_accessible_name(link)
    if has_name:
        return LinkFix(
            original_html=original_html,
            fixed_html=original_html,
            explanation="Link already has an accessible name",
            aria_label_added=False,
        )

    label = infer_link_label(link)
    fixed_html = _add_aria_label_to_link(original_html, label)
    return LinkFix(
        original_html=original_html,
        fixed_html=fixed_html,
        explanation=f'Added aria-label="{label}" to provide an accessible name for the link',
        aria_label_added=fixed_html != original_html,
    )


def _add_aria_label_to_link(html: str, aria_label: str) -> str:
    def replacer(match: re.Match) -> str:
        tag = match.group(0)
        if re.search(r"\baria-label\s*=", tag, re.IGNORECASE):
            return tag
        if tag.endswith(">"):
            return tag[:-1] + f' aria-label="{_escape_attr(aria_label)}">'
        return tag

    new_html, count = re.subn(r"<a\b[^>]*>", replacer, html, count=1, flags=re.IGNORECASE)
    return new_html if count else html


def generate_unified_diff(original_html: str, modified_html: str, file_path: str = "index.html") -> str:
    return _generate_enhanced_unified_diff(
        original_html,
        modified_html,
        file_path=file_path,
        context_lines=3,
    )
