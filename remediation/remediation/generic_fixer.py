"""
Generic accessibility fixers for issue types that require context-aware changes.

Includes best-effort fixes for improper headings and insufficient color contrast.
"""

from dataclasses import dataclass
from typing import Optional, Any
import re

from remediation.models import ChangeType
from remediation.utils.diff_utils import (
    generate_unified_diff as _generate_enhanced_unified_diff,
)


@dataclass
class GenericFix:
    original_html: str
    fixed_html: str
    explanation: str
    change_type: ChangeType


def generate_heading_fix(
    original_html: str,
    context: Optional[dict] = None,
    suggested_fix: Optional[str] = None,
) -> Optional[GenericFix]:
    """Attempt to fix improper heading structure.

    Looks for a target heading level in context/suggested_fix and rewrites the
    first heading tag found in the snippet accordingly.
    """
    context = context or {}
    target = _extract_heading_level(context, suggested_fix)
    if target is None:
        return None

    match = re.search(r"<(h[1-6])(\b[^>]*)>(.*?)</\1>", original_html, re.IGNORECASE | re.DOTALL)
    if not match:
        # self-closing-ish or malformed; try simple open tag replace
        match = re.search(r"<(h[1-6])(\b[^>]*)>", original_html, re.IGNORECASE)
        if not match:
            return None
        current = match.group(1).lower()
        if int(current[1]) == target:
            return None
        new_tag = f"h{target}"
        fixed_html = (
            original_html[: match.start(1)]
            + new_tag
            + original_html[match.end(1) :]
        )
        return GenericFix(
            original_html=original_html,
            fixed_html=fixed_html,
            explanation=f"Adjusted heading level from <{current}> to <{new_tag}> for proper document structure",
            change_type=ChangeType.FIX_HEADING_LEVEL,
        )

    current = match.group(1).lower()
    if int(current[1]) == target:
        return None

    new_tag = f"h{target}"
    fixed_html = (
        original_html[: match.start(1)]
        + new_tag
        + original_html[match.end(1) : match.start(4) if False else match.end(1)]
    )
    # Replace closing tag too
    fixed_html = re.sub(
        rf"(<){re.escape(current)}(\b[^>]*>)(.*?)(</){re.escape(current)}(>)",
        rf"<{new_tag}\2\3</{new_tag}>",
        original_html,
        count=1,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if fixed_html == original_html:
        return None

    return GenericFix(
        original_html=original_html,
        fixed_html=fixed_html,
        explanation=f"Adjusted heading level from <{current}> to <{new_tag}> for proper document structure",
        change_type=ChangeType.FIX_HEADING_LEVEL,
    )


def _extract_heading_level(context: dict, suggested_fix: Optional[str]) -> Optional[int]:
    for key in ("correct_level", "target_level", "heading_level", "level"):
        val = context.get(key)
        level = _coerce_heading_level(val)
        if level:
            return level

    # look inside nested context hints
    for key in ("expected", "desired", "fix"):
        nested = context.get(key)
        if isinstance(nested, dict):
            for k in ("level", "heading_level", "correct_level"):
                level = _coerce_heading_level(nested.get(k))
                if level:
                    return level
        elif isinstance(nested, str):
            level = _coerce_heading_level(nested)
            if level:
                return level

    if suggested_fix:
        # e.g. "<h2>..." or "use h3"
        m = re.search(r"<h([1-6])\b", suggested_fix, re.IGNORECASE)
        if m:
            return int(m.group(1))
        m = re.search(r"\bh([1-6])\b", suggested_fix, re.IGNORECASE)
        if m:
            return int(m.group(1))

    return None


def _coerce_heading_level(value: Any) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, int) and 1 <= value <= 6:
        return value
    if isinstance(value, str):
        m = re.search(r"([1-6])", value)
        if m:
            level = int(m.group(1))
            if 1 <= level <= 6:
                return level
    return None


def generate_contrast_fix(
    original_html: str,
    context: Optional[dict] = None,
    suggested_fix: Optional[str] = None,
) -> Optional[GenericFix]:
    """Attempt to fix insufficient color contrast.

    This is context-dependent; applies a fix when explicit replacement HTML or
    style guidance is available.
    """
    context = context or {}

    # If an explicit fixed/modified HTML snippet is provided, use it.
    for key in ("fixed_html", "modified_html", "replacement_html"):
        val = context.get(key)
        if isinstance(val, str) and val.strip() and val != original_html:
            return GenericFix(
                original_html=original_html,
                fixed_html=val,
                explanation="Applied provided contrast remediation HTML",
                change_type=ChangeType.ADD_CONTRAST_STYLES,
            )

    # If suggested_fix looks like a full replacement snippet, use it.
    if suggested_fix and "<" in suggested_fix and ">" in suggested_fix:
        candidate = suggested_fix.strip()
        if candidate and candidate != original_html:
            return GenericFix(
                original_html=original_html,
                fixed_html=candidate,
                explanation="Applied suggested contrast remediation snippet",
                change_type=ChangeType.ADD_CONTRAST_STYLES,
            )

    # Apply inline style suggestions when available
    style_value = None
    for key in ("style", "contrast_style", "fixed_style", "style_patch"):
        val = context.get(key)
        if isinstance(val, str) and val.strip():
            style_value = val.strip().rstrip(";")
            break
    if style_value is None and isinstance(context.get("colors"), dict):
        colors = context["colors"]
        fg = colors.get("foreground") or colors.get("color")
        bg = colors.get("background") or colors.get("background_color")
        parts = []
        if fg:
            parts.append(f"color: {fg}")
        if bg:
            parts.append(f"background-color: {bg}")
        if parts:
            style_value = "; ".join(parts)

    if style_value:
        fixed_html = _apply_inline_style(original_html, style_value)
        if fixed_html != original_html:
            return GenericFix(
                original_html=original_html,
                fixed_html=fixed_html,
                explanation=f'Added/updated inline styles to improve color contrast ({style_value})',
                change_type=ChangeType.ADD_CONTRAST_STYLES,
            )

    return None


def _apply_inline_style(html: str, style_value: str) -> str:
    # Find first opening tag
    m = re.search(r"<([a-zA-Z0-9:-]+)(\b[^>]*)>", html)
    if not m:
        return html
    tag = m.group(0)
    attrs = m.group(2) or ""

    style_match = re.search(r'\bstyle\s*=\s*(["\'])(.*?)\1', tag, re.IGNORECASE)
    if style_match:
        quote = style_match.group(1)
        existing = style_match.group(2).strip()
        if existing and not existing.endswith(";"):
            existing += ";"
        merged = f"{existing} {style_value}".strip() if existing else style_value
        new_tag = tag[: style_match.start()] + f'style={quote}{merged}{quote}' + tag[style_match.end() :]
    else:
        if tag.endswith("/>"):
            new_tag = tag[:-2] + f' style="{style_value}" />'
        else:
            new_tag = tag[:-1] + f' style="{style_value}">'

    return html[: m.start()] + new_tag + html[m.end() :]


def generate_unified_diff(original_html: str, modified_html: str, file_path: str = "index.html") -> str:
    return _generate_enhanced_unified_diff(
        original_html,
        modified_html,
        file_path=file_path,
        context_lines=3,
    )
