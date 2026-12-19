# Part of Odoo. See LICENSE file for full copyright and licensing details.

import re

# Removed by browsers (WHATWG URL parsing): tabs and newlines anywhere, leading controls and spaces
URL_IGNORED_CHARACTERS = re.compile(r"[\t\n\r]")
URL_IGNORED_PREFIX = re.compile(r"^[\x00-\x20]+")
# Characters that a link destination can only hold between `<` and `>` (CommonMark)
URL_CHARACTERS_TO_WRAP = re.compile(r"[ ()]")
# The scheme that a target needs to be an autolink (CommonMark)
AUTOLINK_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]{1,31}:")

# Markdown of the links and of their footnotes, by tag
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
    """Markdown link (`tag` "a") or image (`tag` "img").

    The target is made valid for Markdown (see `format_target`).
    """

    def __init__(self, target: str, label: str, tag: str) -> None:
        self.target = format_target(target)
        self.label = label
        self.tag = tag

    def render_autolink(self) -> str | None:
        """Return the link as an autolink, `<target>`, if it is labeled with its target, else None."""
        target = self.target
        if self.tag != "a" or not AUTOLINK_SCHEME.match(target):
            return None  # Without a scheme, or wrapped in `<...>` (see `format_target`)
        if self.label in (target, target.removesuffix("/")):
            return AUTOLINK_FORMAT.format(target=target)
        scheme, _, address = target.partition(":")
        if scheme.lower() == "mailto" and self.label == address:
            return AUTOLINK_FORMAT.format(target=address)  # An email autolink has no scheme
        return None

    def render(self, position: int | None = None) -> str:
        """Return the link's Markdown, where it appears in the text.

        :param position: number of the link's footnote, rendered as `[label][position]`
          (see `render_footnote`). If None, the link is rendered inline: `[label](target)`.
        """
        if position is None:
            return INLINE_FORMATS[self.tag].format(label=self.label, target=self.target)
        return FOOTNOTE_INLINE_FORMATS[self.tag].format(label=self.label, position=position)


def format_target(target: str) -> str:
    """Make `target` usable as a Markdown link destination, inline or in a footnote.

    Tabs and newlines are removed, as browsers do. `<` and `>` are percent-encoded. A target
    with spaces or parentheses is wrapped in `<...>` (CommonMark).
    """
    target = URL_IGNORED_CHARACTERS.sub("", target).strip()
    target = target.replace("<", "%3C").replace(">", "%3E")
    if URL_CHARACTERS_TO_WRAP.search(target):
        return f"<{target}>"
    return target


def match_scheme(target: str, schemes: tuple[str, ...]) -> str:
    """Return the scheme of `target` among `schemes` (lowercase), as a browser reads it, else ""."""
    target = URL_IGNORED_PREFIX.sub("", URL_IGNORED_CHARACTERS.sub("", target)).lower()
    return next((scheme for scheme in schemes if target.startswith(scheme)), "")


def render_footnote(position: int, target: str) -> str:
    """Return the footnote line that defines the target of the `[label][position]` links."""
    return FOOTNOTE_FOOTER_FORMAT.format(position=position, target=target)


def render_scheme_hint(scheme: str) -> str:
    """Return the hint that replaces a link to `scheme`, such as `[javascript]`."""
    return SCHEME_HINT_FORMAT.format(scheme=scheme.removesuffix(":"))
