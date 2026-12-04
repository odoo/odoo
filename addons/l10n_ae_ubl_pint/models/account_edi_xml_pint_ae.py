from odoo import models

from odoo.addons.l10n_ae_ubl_pint.tools import PINT_AE
from odoo.addons.l10n_ae_ubl_pint.tools.ubl_format import base_line_record


class AccountEdiXmlPintAe(models.AbstractModel):
    """ United Arab Emirates implementation of Peppol International (PINT) Billing.

    * PINT: https://docs.peppol.eu/poac/pint/pint/
    * PINT AE: https://docs.peppol.eu/poac/ae/pint-ae/
    """
    _name = 'account.edi.xml.pint_ae'
    _inherit = "account.edi.ubl"
    _description = "UAE implementation of Peppol International (PINT) model for Billing"

    def _xml_format(self):
        return PINT_AE

    def _export_invoice_filename(self, invoice):
        # OVERRIDE account_edi_ubl_cii
        return f"{invoice.name.replace('/', '_')}_pint_ae.xml"

    def _get_document_type_code_node(self, invoice, invoice_data):
        """ Type code of the embedded PDF, the same as the document's own. """
        # EXTENDS account.edi.ubl
        is_commercial = invoice.l10n_ae_invoice_type == 'commercial'
        code = {
            'out_invoice': 480 if is_commercial else 380,
            'out_refund': 81 if is_commercial else 381,
            'in_invoice': 389,
            'in_refund': 261,
        }.get(invoice.move_type)
        return {'_text': code} if code else None

    # -------------------------------------------------------------------------
    # EXPORT: Collapsed sections
    # -------------------------------------------------------------------------

    def _l10n_ae_get_base_line_record(self, base_line):
        """ The journal item of a base line (see tools.ubl_format.base_line_record). """
        return base_line_record(base_line)

    def _l10n_ae_get_line_classification_key(self, line):
        """ The classification values an item carries once: lines differing in any of them are
        different items.
        """
        return (
            line.l10n_ae_item_type or '',
            line.l10n_ae_goods_service_type or '',
            line.l10n_ae_hs_code or '',
            line.l10n_ae_service_accounting_code or '',
        )

    def _ubl_get_collapsed_base_line_grouping_key(self, base_line):
        """ A collapsed section keeps one line per item classification rather than merging items
        that differ in it: the item type, goods type, HS code and service accounting code are all
        single per item (BTAE-13, BTAE-09, IBT-158 per classification, BTAE-17).
        """
        # EXTENDS account.edi.ubl
        return {
            **super()._ubl_get_collapsed_base_line_grouping_key(base_line),
            'l10n_ae_classification': self._l10n_ae_get_line_classification_key(self._l10n_ae_get_base_line_record(base_line)),
        }
