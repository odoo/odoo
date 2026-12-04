from odoo import models

from odoo.addons.l10n_jo_edi.tools.ubl_format import tax_category_code
from odoo.addons.l10n_jo_edi_pos.tools.ubl_format import JO_POS_UBL


class PosEdiXmlUBL21Jo(models.AbstractModel):
    """ The JoFotara invoice of a PoS order, exported by JO_POS_UBL (see tools/ubl_format.py). """
    _name = 'pos.edi.xml.ubl_21.jo'
    _inherit = ['pos.edi.xml.ubl_21']
    _description = 'UBL 2.1 (JoFotara) for PoS Orders'

    def _xml_format(self):
        return JO_POS_UBL

    def _get_tax_category_code(self, customer, supplier, tax):
        # OVERRIDE account.edi.common
        return tax_category_code(tax)
