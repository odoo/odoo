# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections.abc import Mapping
from dataclasses import dataclass, fields

from .constants import BEFORE_EOL


@dataclass(frozen=True)
class Options:
    """Conversion options, see README "Options"."""

    before_eol: str = BEFORE_EOL  # Appended before line breaks, Markdown's hard break
    escape_markdown: bool = True  # Escape text that Markdown would read as syntax (see README "Escaping")
    # Render <pre> as a fenced code block: if it holds code (None), always (True) or never (False)
    fence_pre: bool | None = None
    inline_images: bool = False  # Render images inline instead of with a footnote
    inline_links: bool = False  # Render links inline instead of with a footnote
    # Opening and closing marks of inline tags overriding `InlineNode.MARKS`
    inline_marks: Mapping[str, tuple[str, str]] | None = None
    keep_cell_linebreaks: bool = False  # Render line breaks in table cells as <br>, not spaces
    line_width: int | None = None  # Wrap lines at this width
    # Wrapped list item lines start at the line's indentation (CommonMark lazy continuation),
    # instead of being indented under the item
    lazy_list_wraps: bool = True
    strip_images: bool = False  # Don't render images
    strip_links: bool = False  # Render links (and images) as their text only

    @classmethod
    def from_value(cls, options: "Options | dict | None") -> "Options":
        """Return `options` as an `Options`, from an instance, a dict or None (defaults).

        In a dict, None values mean the default.

        :raises ValueError: if the dict has keys that are not options.
        """
        if isinstance(options, dict):
            values = {key: value for key, value in options.items() if value is not None}
            if unknown_keys := values.keys() - {field.name for field in fields(cls)}:
                raise ValueError(f"Unknown html_to_md option(s): {', '.join(sorted(unknown_keys))}")
            return cls(**values)
        return options or cls()
