from lxml import etree

from odoo import models

from odoo.addons.l10n_hr_edi.tools import CIUS_HR


class AccountEdiXmlUBLHR(models.AbstractModel):
    _name = 'account.edi.xml.ubl_hr'
    _inherit = "account.edi.ubl"
    _description = "CIUS HR"

    def _xml_format(self):
        return CIUS_HR

    def _export_invoice_filename(self, invoice):
        return f"{invoice.name.replace('/', '_')}_ubl_hr.xml"

    # -------------------------------------------------------------------------
    # IMPORT
    # -------------------------------------------------------------------------

    def _retrieve_rejection_reference(self, attachment):
        string_to_find = b'Rejected</cbc:StatusReasonCode>'
        raw = bytes(attachment['raw'])
        if string_to_find in raw:
            tree = etree.fromstring(raw)
            reason_node = tree.findtext('.//{*}Response/{*}Status/{*}StatusReason')
            if "Electronic ID:" in reason_node:
                original_document_id = reason_node[reason_node.find("Electronic ID:") + 15:reason_node.find("Electronic ID:") + 22]
                return (original_document_id, reason_node)
            return 'not_found'
        return False
