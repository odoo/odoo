from odoo import models


class AccountEdiUBL(models.AbstractModel):
    _inherit = 'account.edi.ubl'

    def _import_ubl_invoice_optional_fields(self, collected_values):
        super()._import_ubl_invoice_optional_fields(collected_values)
        self._l10n_sk_import_original_bill(collected_values)

    def _l10n_sk_import_original_bill(self, collected_values):
        invoice = collected_values['invoice']
        if invoice.country_code != 'SK' or invoice.move_type != 'in_refund':
            return
        original_number = collected_values['tree'].findtext('./{*}BillingReference/{*}InvoiceDocumentReference/{*}ID')
        if not original_number:
            return
        to_write = collected_values['to_write']
        bills = self.env['account.move']
        if partner := self.env['res.partner'].browse(to_write.get('partner_id')):
            bills = bills.search([
                *bills._check_company_domain(collected_values['company']),
                ('commercial_partner_id', '=', partner.commercial_partner_id.id),
                ('move_type', '=', 'in_invoice'),
                ('ref', '=', original_number),
                ('state', '=', 'posted'),
            ], limit=2)
        if len(bills) == 1:
            to_write['reversed_entry_id'] = bills.id
        elif bills:
            collected_values['logs'].append(self.env._("The original invoice %s could not be linked: several vendor bills have this reference.", original_number))
        else:
            collected_values['logs'].append(self.env._("The original invoice %s could not be linked: no vendor bill with this reference was found.", original_number))
