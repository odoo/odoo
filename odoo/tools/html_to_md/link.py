# Part of Odoo. See LICENSE file for full copyright and licensing details.

import re

# Removed by browsers (WHATWG URL parsing): tabs and newlines anywhere, leading controls and spaces
URL_IGNORED_CHARACTERS = re.compile(r"[\t\n\r]")
URL_IGNORED_PREFIX = re.compile(r"^[\x00-\x20]+")
URL_CHARACTERS_TO_WRAP = re.compile(r"[ ()]")
# The scheme that a target needs to be an autolink (CommonMark)
AUTOLINK_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]{1,31}:")

AUTOLINK_FORMAT = "<{target}>"
INLINE_FORMATS = {
    "a": "[{label}]({target})",
    "img": "![{label}]({target})",
}
FOOTNOTE_INLINE_FORMATS = {
    "a": "[{label}][{position}]",
    "img": "![{label}][{position}]",
}
FOOTNOTE_FOOTER_FORMAT = "[{position}]: {target}"
SCHEME_HINT_FORMAT = "[{scheme}]"


class Link:
    def __init__(self, target: str, label: str, tag: str) -> None:
        self.target = format_target(target)
        self.label = label
        self.tag = tag

    def render_autolink(self) -> str | None:
        """Render a link whose label is its target as an autolink, `<target>`, which needs no
        footnote; return None for other links.

        The target may end with a `/` that the label doesn't. The label of an email address
        is the address of its `mailto:` target.
        """
        target = self.target
        if self.tag != "a" or target.startswith("<") or not AUTOLINK_SCHEME.match(target):
            return None  # A wrapped target, with spaces or parentheses, can't be an autolink
        if self.label in (target, target.removesuffix("/")):
            return AUTOLINK_FORMAT.format(target=target)
        if target.lower().startswith("mailto:") and self.label == target[len("mailto:"):]:
            return AUTOLINK_FORMAT.format(target=self.label)
        return None

    def render(self, position: int | None = None) -> str:
        """Render the link where it appears in the text.

        :param position: Number of the link's footnote, rendered as `[label][POSITION]`
          (see `render_footnote`). If None, the link is rendered inline: `[label](target)`.
        """
        if position is None:
            return INLINE_FORMATS[self.tag].format(label=self.label, target=self.target)
        return FOOTNOTE_INLINE_FORMATS[self.tag].format(label=self.label, position=position)


def format_target(target: str) -> str:
    """Make `target` usable as a Markdown link destination, inline or in a footnote.

    Tabs and newlines are removed as browsers do, `<` and `>` are percent-encoded, and the
    target is wrapped in `<...>` if it contains spaces or parentheses (CommonMark).
    """
    target = URL_IGNORED_CHARACTERS.sub("", target).strip()
    target = target.replace("<", "%3C").replace(">", "%3E")
    if URL_CHARACTERS_TO_WRAP.search(target):
        return f"<{target}>"
    return target


def match_scheme(target: str, schemes: tuple[str, ...]) -> str:
    """Return which of `schemes` (lowercase) a browser would read `target` as using, or ""."""
    target = URL_IGNORED_PREFIX.sub("", URL_IGNORED_CHARACTERS.sub("", target)).lower()
    return next((scheme for scheme in schemes if target.startswith(scheme)), "")


def render_footnote(position: int, target: str) -> str:
    """Render the footnote line defining the target of `[label][POSITION]` links."""
    return FOOTNOTE_FOOTER_FORMAT.format(position=position, target=target)


def render_scheme_hint(scheme: str) -> str:
    """Render the hint replacing a link to `scheme`, e.g. `[javascript]`.

    It has no matching definition, so Markdown renderers show it as plain text.
    """
    return SCHEME_HINT_FORMAT.format(scheme=scheme.removesuffix(":"))
