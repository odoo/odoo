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
        logs = collected_values['logs']
        original_numbers = sorted({
            node.text for node in collected_values['tree'].findall('./{*}BillingReference/{*}InvoiceDocumentReference/{*}ID') if node.text
        })
        if not original_numbers:
            logs.append(self.env._("This credit note could not be linked to a bill: the file does not mention the original invoice."))
            return
        if len(original_numbers) > 1:
            logs.append(self.env._("This credit note could not be linked to a bill: the file mentions several original invoices (%s).", ', '.join(original_numbers)))
            return

        to_write = collected_values['to_write']
        bills = self.env['account.move']
        if partner := self.env['res.partner'].browse(to_write.get('partner_id')):
            bills = bills.search([
                *bills._check_company_domain(collected_values['company']),
                ('commercial_partner_id', '=', partner.commercial_partner_id.id),
                ('move_type', '=', 'in_invoice'),
                ('ref', '=', original_numbers[0]),
                ('state', '=', 'posted'),
            ], limit=2)
        if len(bills) == 1:
            to_write['reversed_entry_id'] = bills.id
        elif bills:
            logs.append(self.env._("This credit note could not be linked to a bill: several posted bills of this vendor have the reference %s.", original_numbers[0]))
        else:
            logs.append(self.env._("This credit note could not be linked to a bill: no posted bill of this vendor has the reference %s.", original_numbers[0]))
