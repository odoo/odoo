from odoo import fields, models


class AccountMove(models.Model):
    _inherit = 'account.move'

    l10n_do_purchase_type = fields.Selection(
        string="Purchase Type",
        help="Type of goods and services purchased, as expected on the DGII 606 report",
        selection=[
            ('1', "1 - Personnel Expenses"),
            ('2', "2 - Expenses for Work, Supplies and Services"),
            ('3', "3 - Rentals"),
            ('4', "4 - Fixed Asset Expenses"),
            ('5', "5 - Representation Expenses"),
            ('6', "6 - Other Admitted Deductions"),
            ('7', "7 - Financial Expenses"),
            ('8', "8 - Extraordinary Expenses"),
            ('9', "9 - Purchases and Expenses Part of the Cost of Sales"),
            ('10', "10 - Asset Acquisitions"),
            ('11', "11 - Insurance Expenses"),
        ],
        default='9',
    )
    l10n_do_payment_type = fields.Selection(
        string="Payment Type",
        help="Payment method, as expected on the DGII 606 report",
        selection=[
            ('1', "1 - Cash"),
            ('2', "2 - Check / Transfer / Deposit"),
            ('3', "3 - Credit / Debit Card"),
            ('4', "4 - Credit Purchase"),
            ('5', "5 - Barter"),
            ('6', "6 - Credit Notes"),
            ('7', "7 - Mixed"),
        ],
        default='2',
    )

    def _get_l10n_latam_documents_domain(self):
        self.ensure_one()
        domain = super()._get_l10n_latam_documents_domain()
        if self.country_code != 'DO' or not self.l10n_latam_use_documents:
            return domain
        if self.move_type == 'out_invoice' and not self.debit_origin_id:
            allowed_docs = [self.env.ref('l10n_do.ecf_31').id, self.env.ref('l10n_do.ecf_32').id] if self.partner_id._l10n_do_has_rnc() else [self.env.ref('l10n_do.ecf_32').id]
            domain.append(('id', 'in', allowed_docs))
        return domain

    def _l10n_do_get_ncf(self):
        """ NCF identifying the move on DGII reports: its fiscal document
        number, or its reference for moves without fiscal documents.
        Tolerates an empty recordset (e.g. the reversed entry of a move
        that is not a credit note), for which it returns ''.
        """
        if not self:
            return ''
        if self.l10n_latam_use_documents:
            number = (self.l10n_latam_document_number or '').strip()
            if not number:
                return ''
            prefix = self.l10n_latam_document_type_id.doc_code_prefix or ''
            has_ncf_prefix = len(number) >= 3 and number[0].upper() in ('B', 'E') and number[1:3].isdigit()
            if prefix and not has_ncf_prefix and not number.upper().startswith(prefix.upper()):
                return f'{prefix}{number}'
            return number
        return self.ref or ''
