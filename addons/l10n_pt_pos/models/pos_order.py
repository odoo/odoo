import base64

from markupsafe import Markup

from odoo import api, fields, models


class PosOrder(models.Model):
    _inherit = "pos.order"

    def _process_saved_order(self, draft):
        # A paid PT sale has its fiscal document (CIVA art. 29(1)(b)), whether or not the till asked for it.
        if not draft and self.state != 'cancel' and self._l10n_pt_needs_invoice():
            self.to_invoice = True
        return super()._process_saved_order(draft)

    def _l10n_pt_needs_invoice(self):
        """
        Whether the order is a PT sale, always invoiced. A deposit or a settlement (pos_settle_due) is no
        sale: it has no line, or lines that sell nothing.
        """
        self.ensure_one()
        lines = self.lines
        # The field and the method come from pos_settle_due, which this module does not depend on.
        if 'settled_invoice_id' in lines._fields:  # noqa: OLS03028
            lines = lines.filtered(lambda line: not line._is_settle_or_deposit())
        return self.country_code == 'PT' and bool(lines)

    def _generate_pos_order_invoice(self):
        # Orders invoiced together share their company, as core requires.
        if self[:1].country_code != 'PT':
            return super()._generate_pos_order_invoice()

        # A session can outlive its series (opened on 31 December): provide the series of each order's date.
        for config, orders in self.grouped(lambda o: o.session_id.config_id).items():
            for date in {fields.Date.context_today(order, order.date_order) for order in orders}:
                config._l10n_pt_pos_ensure_at_series(date)

        # The SAF-T has no customer-less document: the sale is to the generic final consumer.
        if customerless := self.filtered(lambda o: not o.partner_id):
            # Unlike `_l10n_pt_final_consumer`, this raises if the partner was deleted.
            customerless.partner_id = self.env.ref('l10n_pt_certification.pt_final_consumer')
        # The invoice is handed out at once: issue it when posted, before its payments are reconciled.
        return super(PosOrder, self.with_context(generate_pdf=False, l10n_pt_issue_automatically=True))._generate_pos_order_invoice()

    def _l10n_pt_is_anonymous(self):
        """Sold to nobody in particular: no customer, or the generic final consumer (NIF 999999990)."""
        final_consumer = self.env['res.partner']._l10n_pt_final_consumer()
        return all(not order.partner_id or order.partner_id == final_consumer for order in self)

    def _prepare_invoice_vals(self):
        vals = super()._prepare_invoice_vals()
        if self[:1].country_code == 'PT' and vals['move_type'] == 'out_invoice' and self._l10n_pt_is_anonymous():
            # An anonymous sale is a simplified invoice (FS, CIVA art. 40) within its cap. Above it, it stays an
            # FR to the generic final consumer: since DL 28/2019 a non-taxable buyer need not be identified,
            # whatever the amount (CIVA art. 36(5)(a)).
            limit = self.env['account.move']._l10n_pt_simplified_invoice_limit(self.lines)
            amount_eur = self.currency_id._convert(
                sum(self.mapped('amount_total')), self.env.ref('base.EUR'), self.company_id, vals['invoice_date'],
            )
            if amount_eur > limit:
                return vals
            # Both types are inbound documents, so the lines core prepared keep their signs.
            vals['move_type'] = 'out_receipt'
        return vals

    def l10n_pt_update_print_version(self):
        # The receipt is a print of the order's invoice, which has one Original, at the till or in the back office.
        self.ensure_one()
        # sudo: every print at the till counts, and a cashier may not write invoices.
        self.account_move.sudo()._l10n_pt_update_print_version()

    def l10n_pt_post_reprint_reason(self, reason):
        self.ensure_one()
        msg = self.env._("Reason for reprinting document %(name)s:", name=self.name) + Markup("<br/>") + (reason or "")
        self.message_post(body=msg)
        return True

    def l10n_pt_get_order_vals(self):
        self.ensure_one()
        invoice = self.account_move
        if not invoice:
            return {}
        return {
            'hash_short': invoice.l10n_pt_inalterable_hash_short,
            'atcud': invoice.l10n_pt_atcud,
            'document_identifier': invoice.l10n_pt_document_number,
            # A credit note names the invoice it corrects (CIVA art. 36(6))
            'reversed_document': invoice.reversed_entry_id.l10n_pt_document_number or False,
            'qr_code_image': self._l10n_pt_qr_code_image(invoice),
            'is_reprint': bool(invoice.l10n_pt_print_version),
            'document_type': invoice._l10n_pt_get_document_type_designation(),
            'training_mode': invoice.l10n_pt_at_series_id.training_series,
        }

    @api.model
    def _l10n_pt_qr_code_image(self, invoice):
        """The QR code of ``invoice``, as a data URI."""
        svg = invoice._l10n_pt_qr_code_svg()
        return svg and f"data:image/svg+xml;base64,{base64.b64encode(svg.encode()).decode()}"
