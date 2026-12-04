from odoo import models

from odoo.addons.l10n_fr_pdp.tools.cii_format import (
    PDP_CII_READERS,
    PDP_CII_RULES,
    PDP_CII_SECTIONS,
)


class AccountEdiXmlCii(models.AbstractModel):
    _inherit = 'account.edi.xml.cii'

    def _xml_format(self):
        # EXTENDS account_edi_ubl_cii: the Factur-X of a PDP company (see tools/cii_format.py).
        fmt = super()._xml_format()
        return fmt.derive(
            code=fmt.code,
            sections=PDP_CII_SECTIONS,
            rule_packs=(*fmt.rule_packs, PDP_CII_RULES),
            readers=PDP_CII_READERS,
        )
