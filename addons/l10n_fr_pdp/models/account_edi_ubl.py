import re

from odoo import models
from odoo.tools import html_escape

ALLOWED_CODES = ["PMT", "AAB", "PMD", "TXD", "ACC", "AAI", "SUR", "ABL", "CUS", "BLU", "PAI"]
ALLOWED_CODES_PATTERN = re.compile(r"#(?:%s)#" % "|".join(ALLOWED_CODES))


class AccountEdiUBL(models.AbstractModel):
    _inherit = 'account.edi.ubl'

    def _import_ubl_get_narration(self, collected_values):
        # EXTENDS account_edi_ubl_cii
        # A PDP company drops the subject codes (#PMT#, ...) of the notes, and empties the narration when
        # the document has no note.
        if collected_values.get('company')._get_peppol_proxy_type() != 'pdp':
            return super()._import_ubl_get_narration(collected_values)

        return ''.join(
            f'<p>{html_escape(ALLOWED_CODES_PATTERN.sub("", note).strip())}</p>'
            for note in self._get_notes(collected_values)
        )
