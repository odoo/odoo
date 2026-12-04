from odoo import models

from odoo.addons.sale_edi_ubl.tools import SALE_ORDER


class SaleEdiXmlUbl_Bis3(models.AbstractModel):
    _name = 'sale.edi.xml.ubl_bis3'
    _inherit = ['account.edi.ubl_order']
    _description = "Sale BIS Ordering 3.5"

    def _xml_format(self):
        return SALE_ORDER
