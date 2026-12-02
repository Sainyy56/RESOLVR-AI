"""
Image accessibility remediation module.

Provides fixes for images missing alternative text.
"""

from html.parser import HTMLParser
from dataclasses import dataclass
from typing import Optional, Tuple
import re
from pathlib import PurePosixPath

from remediation.models import ChangeType
from remediation.utils.diff_utils import (
    generate_unified_diff as _generate_enhanced_unified_diff,
)


@dataclass
class ImageInfo:
    tag: str
    attributes: dict
    start_tag: str
    line_number: int


@dataclass
class ImageFix:
    original_html: str
    fixed_html: str
    explanation: str
    alt_added: bool = False
    change_type: ChangeType = ChangeType.ADD_ALT_ATTRIBUTE


class ImageHTMLParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.images: list[ImageInfo] = []

    def handle_starttag(self, tag: str, attrs: list):
        if tag.lower() == "img":
            attrs_dict = {k.lower(): v for k, v in attrs}
            self.images.append(
                ImageInfo(
                    tag="img",
                    attributes=attrs_dict,
                    start_tag=self.get_starttag_text() or self._build_tag(attrs_dict),
                    line_number=self.getpos()[0],
                )
            )

    def handle_startendtag(self, tag: str, attrs: list):
        self.handle_starttag(tag, attrs)

    def _build_tag(self, attrs: dict) -> str:
        if not attrs:
            return "<img>"
        parts = []
        for k in sorted(attrs.keys()):
            v = attrs[k]
            if v is None:
                parts.append(k)
            else:
                parts.append(f'{k}="{_escape_attr(str(v))}"')
        return f"<img {' '.join(parts)}>"


def has_alt_text(image: ImageInfo) -> Tuple[bool, str]:
    attrs = image.attributes
    if "alt" in attrs:
        return True, ""
    if attrs.get("aria-label"):
        return True, ""
    if attrs.get("aria-labelledby"):
        return True, ""
    # role="presentation" or aria-hidden may be intentional, but issue was raised as missing alt
    return False, "Image has no alt attribute"


def infer_alt_text(image: ImageInfo) -> str:
    attrs = image.attributes

    for key in ("aria-label", "title", "id", "name"):
        val = attrs.get(key)
        if val:
            readable = _to_readable(str(val))
            if readable:
                return readable

    src = attrs.get("src", "")
    if src:
        filename = PurePosixPath(src.split("?", 1)[0]).stem
        readable = _to_readable(filename)
        if readable and readable.lower() not in {"image", "img", "photo", "picture"}:
            return readable
        if readable:
            return readable

    return "Image"


def _to_readable(text: str) -> str:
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


def generate_image_fix(original_html: str, line_number: Optional[int] = None) -> ImageFix:
    parser = ImageHTMLParser()
    try:
        parser.feed(original_html)
    except Exception:
        return ImageFix(
            original_html=original_html,
            fixed_html=original_html,
            explanation="Could not parse HTML for image remediation",
            alt_added=False,
        )

    if not parser.images:
        return ImageFix(
            original_html=original_html,
            fixed_html=original_html,
            explanation="No image element found in HTML fragment",
            alt_added=False,
        )

    image = parser.images[0]
    has_alt, _ = has_alt_text(image)
    if has_alt:
        return ImageFix(
            original_html=original_html,
            fixed_html=original_html,
            explanation="Image already has alternative text",
            alt_added=False,
        )

    alt_text = infer_alt_text(image)
    fixed_html = _add_alt_to_img(original_html, alt_text)

    return ImageFix(
        original_html=original_html,
        fixed_html=fixed_html,
        explanation=f'Added alt="{alt_text}" to provide alternative text for the image',
        alt_added=fixed_html != original_html,
    )


def _add_alt_to_img(html: str, alt_text: str) -> str:
    # Add alt attribute to the first <img ...> tag
    def replacer(match: re.Match) -> str:
        tag = match.group(0)
        # If alt already present in some odd case, keep as-is
        if re.search(r"\balt\s*=", tag, re.IGNORECASE):
            return tag
        if tag.endswith("/>"):
            return tag[:-2] + f' alt="{_escape_attr(alt_text)}" />'
        if tag.endswith(">"):
            return tag[:-1] + f' alt="{_escape_attr(alt_text)}">'
        return tag

    new_html, count = re.subn(r"<img\b[^>]*?/?>", replacer, html, count=1, flags=re.IGNORECASE)
    return new_html if count else html


def generate_unified_diff(original_html: str, modified_html: str, file_path: str = "index.html") -> str:
    return _generate_enhanced_unified_diff(
        original_html,
        modified_html,
        file_path=file_path,
        context_lines=3,
    )
