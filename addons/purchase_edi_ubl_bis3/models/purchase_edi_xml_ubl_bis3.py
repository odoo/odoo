from odoo import models

from odoo.addons.purchase_edi_ubl_bis3.tools import PURCHASE_ORDER


class PurchaseEdiXmlUbl_Bis3(models.AbstractModel):
    _name = 'purchase.edi.xml.ubl_bis3'
    _inherit = ['account.edi.ubl_order']
    _description = "Purchase UBL BIS Ordering 3.5"

    def _xml_format(self):
        return PURCHASE_ORDER
