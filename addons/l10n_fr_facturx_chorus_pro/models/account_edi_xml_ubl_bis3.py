from odoo import models

from odoo.addons.l10n_fr_facturx_chorus_pro.tools import CHORUS_PRO_RULES, CHORUS_PRO_SECTIONS


class AccountEdiXmlUbl_Bis3(models.AbstractModel):
    _inherit = 'account.edi.xml.ubl_bis3'

    """
    See Pagero documentation: https://www.pagero.com/onboarding/aife/aife-en#requirements
    Chorus Pro documentation: https://communaute.chorus-pro.gouv.fr/wp-content/uploads/2017/07/Specifications_Externes_Annexe_EDI_V4.22.pdf

    The Chorus Pro sections and rules are added to the BIS 3 format (see tools/ubl_format.py).
    """

    def _xml_format(self):
        fmt = super()._xml_format()
        return fmt.derive(
            code=fmt.code,
            sections=CHORUS_PRO_SECTIONS,
            rule_packs=(*fmt.rule_packs, CHORUS_PRO_RULES),
        )
