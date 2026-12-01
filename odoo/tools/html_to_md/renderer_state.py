# Part of Odoo. See LICENSE file for full copyright and licensing details.


class RendererState:
    """State shared by all nodes during one rendering.

    Footnotes are numbered in the order their targets are first reduced, which is the order
    of the first occurrences of their `[n]` markers in the text: children are reduced
    before their parent, and a link's marker follows its label. A target linked again
    reuses its number.

    This holds as long as every node keeps two rules:
    * Reduce children in the order their text is output. A node that moves content, e.g.
      text placed before a table, must reduce that content first.
    * Output the text of every child it reduced, exactly once. Otherwise, footnotes are
      added without a marker, or twice.
    """

    def __init__(self):
        self._footnote_numbers: dict[str, int] = {}

    @property
    def footnote_targets(self) -> list[str]:
        """The footnote targets, in the order of their numbers."""
        return list(self._footnote_numbers)

    def add_footnote(self, target: str) -> int:
        """Register a footnote for `target`, unless it has one, and return its number."""
        return self._footnote_numbers.setdefault(target, len(self._footnote_numbers) + 1)
