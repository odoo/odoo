# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections.abc import Mapping
from dataclasses import dataclass, fields

from .constants import BEFORE_EOL


@dataclass(frozen=True)
class Options:
    """Conversion options, see README "Options"."""

    # Added before line breaks inside a paragraph: Markdown's hard break ("  "), or "" for plain newlines
    before_eol: str = BEFORE_EOL
    # Escape text that Markdown would read as syntax (see README "Escaping")
    escape_markdown: bool = True
    # Render <pre> as a fenced code block: if it holds code (None), always (True) or never (False)
    fence_pre: bool | None = None
    # Render images inline instead of with a footnote
    inline_images: bool = False
    # Render links inline instead of with a footnote
    inline_links: bool = False
    # Opening and closing marks of inline tags, overriding `InlineNode.MARKS` for the tags mapped
    inline_marks: Mapping[str, tuple[str, str]] | None = None
    # Render line breaks in table cells as <br> instead of spaces
    keep_cell_linebreaks: bool = False
    # Wrapped list item lines start at the line's indentation (CommonMark lazy continuation),
    # instead of being indented under the item
    lazy_list_wraps: bool = True
    # Wrap lines at this width
    line_width: int | None = None
    # Drop images
    strip_images: bool = False
    # Render links as their text, and drop images
    strip_links: bool = False

    @classmethod
    def from_value(cls, options: "Options | dict | None") -> "Options":
        """Return `options` as an `Options`, from an instance, a dict or None (defaults).

        In a dict, None values mean the default.

        :raises ValueError: if the dict has keys that are not options.
        """
        if isinstance(options, dict):
            if unknown_keys := options.keys() - {field.name for field in fields(cls)}:
                raise ValueError(f"Unknown html_to_md option(s): {', '.join(sorted(unknown_keys))}")
            return cls(**{key: value for key, value in options.items() if value is not None})
        return options or cls()
