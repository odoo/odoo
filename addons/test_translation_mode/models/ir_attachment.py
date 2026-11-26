from odoo import models
from odoo.tools.binary import BinaryBytes

from odoo.addons.test_translation_mode.tools.markers import (
    strip_markers_from_document,
    strip_markers_from_file,
)
from odoo.addons.test_translation_mode.tools.mode import in_translate_mode


class IrAttachment(models.Model):
    _inherit = 'ir.attachment'

    def _check_contents(self, values):
        # Never store markers in files, e.g. a document built from translated texts in translate mode.
        values = super()._check_contents(values)
        # The parent method sets the mimetype, and the content as a BinaryValue.
        raw = values.get('raw')
        if not raw:
            return values
        content, mimetype = raw.content, values['mimetype']
        # Text files in any mode, it is a cheap check. Zip files only in translate mode: unzipping every
        # uploaded file would cost too much.
        strip = strip_markers_from_document if in_translate_mode() else strip_markers_from_file
        stripped = strip(content, mimetype)
        if stripped is not None:
            values['raw'] = BinaryBytes(stripped)
        return values
