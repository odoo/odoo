# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import _, api, fields, models

TAX_TRANSACTION_CODE = [
    ('01', '01 To the Parties that is not VAT Collector (Regular Customers)'),
    ('02', '02 To the Treasurer'),
    ('03', '03 To other VAT Collectors other than the Treasurer'),
    ('04', '04 Other Value of VAT Imposition Base'),
    ('05', '05 Specified Amount (Article 9A Paragraph (1) VAT Law)'),
    ('06', '06 to individuals holding foreign passports'),
    ('07', '07 Deliveries that the VAT is not Collected'),
    ('08', '08 Deliveries that the VAT is Exempted'),
    ('09', '09 Deliveries of Assets (Article 16D of VAT Law)'),
    ('10', '10 Other deliveries'),
]


class AccountMove(models.Model):
    _inherit = 'account.move'

    l10n_id_qris_transaction_ids = fields.Many2many('l10n_id.qris.transaction', groups='account.group_account_invoice', copy=False)
    l10n_id_kode_transaksi = fields.Selection(
        selection=TAX_TRANSACTION_CODE,
        string='Transaction Type Code',
        help="A mandatory section in a Tax Invoice containing information on the supply of Taxable Goods (BKP) and/or Taxable Services (JKP).",
        readonly=False,
        compute="_compute_l10n_id_kode_transaksi",
        store=True,
    )
    l10n_id_need_kode_transaksi = fields.Boolean(compute='_compute_l10n_id_need_kode_transaksi')

    @api.depends('country_code', 'move_type', 'partner_id', 'fiscal_position_id', 'invoice_line_ids.tax_ids', 'reversed_entry_id')
    def _compute_l10n_id_kode_transaksi(self):
        """ Compute the transaction code only while it is empty, so a code chosen by the user is kept.
        The code is cleared on entries that are not taxed invoices, credit notes or bills, and on exports.
        A credit note takes the code of the invoice it reverses.
        """
        for move in self:
            if not move._l10n_id_has_kode_transaksi():
                move.l10n_id_kode_transaksi = False
            elif not move.l10n_id_kode_transaksi:
                move.l10n_id_kode_transaksi = (
                    move.reversed_entry_id.l10n_id_kode_transaksi
                    or move._l10n_id_get_kode_transaksi()
                )

    @api.depends('country_code', 'move_type', 'invoice_line_ids.tax_ids')
    def _compute_l10n_id_need_kode_transaksi(self):
        for move in self:
            move.l10n_id_need_kode_transaksi = move.is_sale_document() and move._l10n_id_has_kode_transaksi()

    def _l10n_id_has_kode_transaksi(self):
        """ Whether the entry is reported with a transaction code: taxed invoices, credit notes and bills, except exports
        (reported through the export declaration).
        """
        self.ensure_one()
        export_group = self.env['account.chart.template'].with_company(self.company_id).ref('l10n_id_tax_group_export', raise_if_not_found=False)
        return (
            self.country_code == 'ID'
            and self.is_invoice()
            and bool(self.invoice_line_ids.tax_ids)
            and not (export_group and export_group in self.invoice_line_ids.tax_ids.tax_group_id)
        )

    def _l10n_id_get_kode_transaksi(self):
        """ Return the transaction code based on the first tax of the entry, checked in this order:
        - 07 for not collected taxes and 08 for exempt taxes, checked first even if the partner has another code:
          exemption depends on the product sold, not on the partner.
        - The code set on the partner (e.g. 02, 03, 06,...).
        - On sales, 02 for the Pemungut PPN fiscal position or a VAT collector tax.
        - On sales, 06 for foreign partners identified by a passport.
        - 01 for VAT and STLG taxes, otherwise 04 (e.g. Other Value VAT taxes).
        """
        self.ensure_one()
        tax_group = self.invoice_line_ids.tax_ids[:1].tax_group_id
        partner = self.commercial_partner_id
        ChartTemplate = self.env['account.chart.template'].with_company(self.company_id)

        if tax_group == ChartTemplate.ref('l10n_id_tax_group_not_collected', raise_if_not_found=False):
            return '07'
        if tax_group == ChartTemplate.ref('l10n_id_tax_group_exempt', raise_if_not_found=False):
            return '08'
        if partner.l10n_id_kode_transaksi:
            return partner.l10n_id_kode_transaksi
        if self.is_sale_document():
            if (
                self.fiscal_position_id == ChartTemplate.ref('l10n_id_pemungut_ppn', raise_if_not_found=False)
                or tax_group == ChartTemplate.ref('l10n_id_tax_group_vat_collector', raise_if_not_found=False)
            ):
                return '02'
            if partner.country_id and partner.country_id.code != 'ID' and partner.l10n_id_buyer_document_type == 'Passport':
                return '06'
        if tax_group in (
            ChartTemplate.ref('l10n_id_tax_group_vat', raise_if_not_found=False),
            ChartTemplate.ref('l10n_id_tax_group_stlg', raise_if_not_found=False),
        ):
            return '01'
        return '04'

    def _generate_qr_code(self, silent_errors=False):
        """
        Adds information about which invoice is triggering the creation of the QR-Code, so that we can link both together.
        """
        # EXTENDS account
        # Once the invoice has been paid, no QR-Code is generated to avoid a second payment.
        if self.country_code == 'ID' and self.payment_state not in ('not_paid', 'partial'):
            return None
        return super(
            AccountMove,
            self.with_context(qris_model="account.move", qris_model_id=str(self.id)),
        )._generate_qr_code(silent_errors)

    def _l10n_id_cron_update_payment_status(self):
        """
        This cron will:
            - Get all invoices that are not paid, and have details about QRIS qr codes.
            - For each invoices, get information about the payment state of the QR using the API.
            - If the QR is not paid and it has been more than 30m, we discard that qr id (no longer valid)
            - If it is paid, we will register the payment on the invoices.
        """
        invoices = self.search([
            ('payment_state', 'in', ('not_paid', 'partial')),
            ('l10n_id_qris_transaction_ids', '!=', False)
        ])
        return invoices._l10n_id_update_payment_status()

    def action_l10n_id_update_payment_status(self):
        """
        This action will:
            - Get all invoices that are not paid, and have details about QRIS qr codes.
            - For each invoices, get information about the payment state of the QR using the API.
            - If the QR is not paid and it has been more than 30m, we discard that qr id (no longer valid)
            - If it is paid, we will register the payment on the invoices.
        """
        invoices = self.filtered_domain([
            ('payment_state', 'in', ('not_paid', 'partial')),
            ('l10n_id_qris_transaction_ids', '!=', False)
        ])
        return invoices._l10n_id_update_payment_status()

    def _l10n_id_update_payment_status(self):
        """ Starts by fetching the QR statuses for the invoices in self, then update said invoices based on the statuses """
        qr_statuses = self._l10n_id_get_qris_qr_statuses()
        return self._l10n_id_process_invoices(qr_statuses)

    def _l10n_id_get_qris_qr_statuses(self):
        """
        Query the API in order to get updated information on the status of each QR codes linked to the invoices in self.
        If the QR has been paid, only the paid information is returned.

        :return: a list with the format:
            {
                invoice: {
                    'paid': True,
                    'qr_statuses': [],
                },
                invoice: {
                    'paid': False,
                    'qr_statuses': [],
                }
            }
        """
        result = {}
        for invoice in self:
            result[invoice.id] = invoice.l10n_id_qris_transaction_ids._l10n_id_get_qris_qr_statuses()
        return result

    def _l10n_id_process_invoices(self, invoices_statuses):
        """
        Receives the list of invoices and their statuses, and update them using it.
        For paid invoices we will register the payment and log a note, while for unpaid ones we will discard expired
        QR data and keep the non-expired ones for the next run.
        """
        paid_invoice_ids = []
        paid_messages = {}
        for invoice in self:
            statuses = invoices_statuses.get(invoice.id)
            # Paid invoice: we simply prepare a message to notify of the payment with details if possible.
            if statuses['paid']:
                paid_status = statuses['qr_statuses'][0]
                if 'qris_payment_customername' in paid_status and 'qris_payment_methodby' in paid_status:
                    message = _(
                        "This invoice was paid by %(customer)s using QRIS with the payment method %(method)s.",
                        customer=paid_status['qris_payment_customername'],
                        method=paid_status['qris_payment_methodby'],
                    )
                else:
                    message = _("This invoice was paid using QRIS.")
                paid_invoice_ids.append(invoice.id)
                paid_messages[invoice.id] = message

        # The payment could be registered concurrently (webhook, cron or manual action), avoid registering it twice.
        paid_invoices = self.env['account.move'].browse(paid_invoice_ids).try_lock_for_update().filtered(lambda inv: inv.payment_state in ('not_paid', 'partial'))

        # Update paid invoices
        if paid_invoices:
            paid_invoices._message_log_batch(bodies=paid_messages)
            # Register the amount actually paid with the QR code
            payment_ids = []
            for invoice in paid_invoices:
                payment_ids += self.env['account.payment.register'].with_context(
                    active_model='account.move', active_ids=invoice.ids,
                ).create({'amount': invoices_statuses[invoice.id]['transaction'].qris_amount})._create_payments().ids
            payments = self.env['account.payment'].browse(payment_ids)
            return payments._get_records_action(name=self.env._("Payments"), context={'create': False})

    def _compute_tax_totals(self):
        """ OVERRIDE

        For invoices based on ID company as of January 2025, there is a separate tax base computation for the Other Value VAT tax group.
        Tax base is supposed to be 11/12 of original while tax amount is increased from 11% to 12% hence effectively
        maintaining 11% tax amount.

        We change tax totals section to display adjusted base amount on invoice PDF for the Other Value VAT tax group.

        To Prevent the Discrepancy we hide the base amount for 'Collected by VAT Collector' tax group.
        """
        super()._compute_tax_totals()
        for move in self.filtered(lambda m: m.is_sale_document()):
            # invoice might be coming from different companies, each tax group with unique XML ID
            other_value_vat_tax_group = self.env['account.chart.template'].with_company(move.company_id.id).ref("l10n_id_tax_group_other_value_vat", raise_if_not_found=False)
            vat_collector_tax_group = self.env['account.chart.template'].with_company(move.company_id.id).ref("l10n_id_tax_group_vat_collector", raise_if_not_found=False)

            # for every tax group component with the Other Value VAT tax group, we adjust the base amount and adjust the display to
            # show base amount
            # for every tax group component with collected-by-vat-collector tax group, we hide the base amount
            change_tax_base = False
            tax_totals = move.tax_totals
            uses_new_tax_base_computation = move.invoice_date and move.invoice_date >= fields.Date.to_date('2025-01-01')
            for subtotal in tax_totals["subtotals"]:
                for tax_group in subtotal["tax_groups"]:
                    if (
                        other_value_vat_tax_group
                        and uses_new_tax_base_computation
                        and tax_group["id"] == other_value_vat_tax_group.id
                    ):
                        tax_group.update({
                            "display_base_amount": tax_group["display_base_amount"] * (11 / 12),
                            "display_base_amount_currency": tax_group["display_base_amount_currency"] * (11 / 12),
                            "group_name": tax_group["group_name"] + " (on DPP)",
                        })
                        change_tax_base = True
                    if (
                        vat_collector_tax_group
                        and tax_group["id"] == vat_collector_tax_group.id
                    ):
                        tax_group.update({
                            "display_base_amount": False,
                            "display_base_amount_currency": False,
                        })
            if change_tax_base:
                tax_totals["same_tax_base"] = False
                move.tax_totals = tax_totals
