# Part of Odoo. See LICENSE file for full copyright and licensing details.

import re
from functools import lru_cache

import lxml.etree

# Horizontal alignment of an element, from its inline style, its `text-*` classes (Odoo,
# Bootstrap) or its `align` attribute. `start` and `end` depend on the direction of the text.
ALIGNMENTS = {"center", "end", "left", "right", "start"}
LOGICAL_ALIGNMENTS = {"ltr": {"start": "left", "end": "right"}, "rtl": {"start": "right", "end": "left"}}
DIRECTIONS = {"ltr", "rtl"}
# `display` values that lay an element out as a block
BLOCK_DISPLAYS = {"block", "flex", "flow-root", "grid", "list-item", "table", "table-row"}
# A length in pixels, the unit of `width`/`height` attributes and of `px` in styles
PIXEL_LENGTH = re.compile(r"\s*(\d*\.?\d+)\s*(?:px)?\s*")


@lru_cache(maxsize=256)
def parse_style(style: str | None) -> dict[str, str]:
    """Return the declarations of a `style` attribute, as lowercase property -> value.

    The last declaration of a property wins, as in CSS. `!important` is dropped. The result
    is cached, as emails repeat the same styles on many elements. Don't modify it.
    """
    declarations = {}
    for declaration in (style or "").lower().split(";"):
        prop, colon, value = declaration.partition(":")
        if colon:
            declarations[prop.strip()] = value.replace("!important", "").strip()
    return declarations


def get_alignment(element: lxml.etree._Element, direction: str = "ltr") -> str | None:
    """Return the horizontal alignment of `element` ("left", "right" or "center"), if any.

    As in CSS, its inline style wins over its classes, which win over its `align` attribute.
    `start` and `end` follow `direction` ("ltr" or "rtl").
    """
    style = element.get("style")
    alignment = style and parse_style(style).get("text-align")
    if alignment not in ALIGNMENTS:
        classes = (element.get("class") or "").split()
        class_alignments = (token.removeprefix("text-") for token in classes if token.startswith("text-"))
        alignment = next((name for name in class_alignments if name in ALIGNMENTS), None)
    if alignment is None:
        alignment = (element.get("align") or "").strip().lower()
    if alignment not in ALIGNMENTS:
        return None
    return LOGICAL_ALIGNMENTS[direction].get(alignment, alignment)


def get_direction(element: lxml.etree._Element) -> str | None:
    """Return the direction of the text that `element` sets ("ltr" or "rtl"), if any.

    As in CSS, its `direction` style wins over its `dir` attribute. `dir="auto"` sets none, so
    the inherited direction applies.
    """
    style, dir_attribute = element.get("style"), element.get("dir")
    if style and (direction := parse_style(style).get("direction")) in DIRECTIONS:
        return direction
    if dir_attribute and (direction := dir_attribute.strip().lower()) in DIRECTIONS:
        return direction
    return None


def is_hidden(element: lxml.etree._Element) -> bool:
    """Return whether `element` is hidden, by its `hidden` attribute or `display: none`."""
    if element.get("hidden") is not None:
        return True
    style = element.get("style")
    return bool(style) and parse_style(style).get("display") == "none"


def is_tiny(element: lxml.etree._Element) -> bool:
    """Return whether `element` is at most 1 pixel wide or high, as tracking pixels are."""
    declarations = parse_style(element.get("style"))
    for prop in ("width", "height"):
        value = declarations.get(prop) or element.get(prop)
        if value and (match := PIXEL_LENGTH.fullmatch(value)) and float(match[1]) <= 1:
            return True
    return False


def has_block_display(element: lxml.etree._Element) -> bool:
    """Return whether the inline style of `element` lays it out as a block."""
    style = element.get("style")
    return bool(style) and parse_style(style).get("display") in BLOCK_DISPLAYS
