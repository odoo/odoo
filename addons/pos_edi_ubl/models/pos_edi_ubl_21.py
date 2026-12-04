from odoo import models

from odoo.addons.pos_edi_ubl.tools.ubl_format import POS_UBL


class PosEdiXmlUBL21(models.AbstractModel):
    """ The UBL 2.1 document of a PoS order, exported by POS_UBL (see tools/ubl_format.py). """
    _name = 'pos.edi.xml.ubl_21'
    _description = 'PoS Order UBL 2.1 builder'
    _inherit = 'account.edi.ubl'

    def _xml_format(self):
        return POS_UBL

    def _export_pos_order(self, pos_order):
        """ The UBL document of `pos_order` and the errors preventing to send it. """
        fmt = self._xml_format()
        xml_content, ctx = self._xml_export(fmt, pos_order)
        return xml_content, {error for error in fmt.check(ctx).values() if error}
