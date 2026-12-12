from odoo import models


class PosOrder(models.Model):
    _inherit = 'pos.order'

    def _update_sequence_number(self, session, values):
        # Indian B2C orders consume their fiscal counter only when paid.
        if session.company_id.country_code != 'IN':
            super()._update_sequence_number(session, values)

    def _process_order(self, order, existing_order):
        session = self.env['pos.session'].browse(order['session_id'])
        if session.company_id.country_code == 'IN':
            order['sequence_number'] = existing_order.sequence_number if existing_order else 0
        return super()._process_order(order, existing_order)

    def action_pos_order_paid(self):
        res = super().action_pos_order_paid()
        if self.company_id.country_code != 'IN' or self.sequence_number or self.to_invoice or self.refunded_order_id.to_invoice:
            return res
        sequence = (
            self.config_id.l10n_in_refund_sequence_id
            if self.is_refund_or_negative()
            else self.config_id.order_seq_id
        ).sudo()
        prefix, suffix = sequence._get_prefix_suffix()
        self.sequence_number = int(sequence.next_by_id().removeprefix(prefix).removesuffix(suffix))
        return res

    def _l10n_in_get_b2c_invoice_number(self):
        self.ensure_one()
        if self.company_id.country_code != 'IN' or self.sequence_number <= 0:
            return False
        return self.config_id._l10n_in_format_b2c_invoice_number(self.sequence_number, self.is_refund_or_negative())

    def _l10n_in_is_reversed_by_credit_note(self):
        return (
            len(self) == 1
            and self.company_id.country_code == 'IN'
            and self.sequence_number > 0
            and not self.is_refund_or_negative()
        )

    def _prepare_invoice_vals(self):
        vals = super()._prepare_invoice_vals()
        b2c_numbers = [number for order in self if (number := order._l10n_in_get_b2c_invoice_number())]
        if b2c_numbers:
            vals['invoice_origin'] = ', '.join(filter(None, [*b2c_numbers, vals.get('invoice_origin')]))
        return vals

    def _generate_pos_order_invoice(self):
        invoice = super()._generate_pos_order_invoice()
        for order in self:
            if not (b2c_number := order._l10n_in_get_b2c_invoice_number()):
                continue
            if reversal := order.reversed_move_ids[-1:]:
                body = self.env._(
                    'B2C invoice %(number)s is reversed by %(reversal)s and replaced by invoice %(invoice)s.',
                    number=b2c_number,
                    reversal=reversal._get_html_link(title=reversal.name),
                    invoice=invoice._get_html_link(title=invoice.name),
                )
            else:
                body = self.env._(
                    'B2C invoice %(number)s is replaced by invoice %(invoice)s and counted as cancelled in the GSTR-1 document summary.',
                    number=b2c_number,
                    invoice=invoice._get_html_link(title=invoice.name),
                )
            order.message_post(body=body)
        return invoice

    def _grouping_function(self, line):
        res = super()._grouping_function(line)  # Returns mappingproxy (immutable)
        if self.config_id.company_id.l10n_in_gst_registration_type:
            res = dict(res)  # Convert to mutable dict
            res['l10n_in_hsn_code'] = line.get('l10n_in_hsn_code', '')
            res['product_uom_id'] = line.get('product_uom_id', '')
        return res

    def _prepare_account_move_line_data(self, aggregate=True):
        lines = super()._prepare_account_move_line_data(aggregate)
        if aggregate:
            return lines

        for line in lines:
            move = line.get('account.move.line')
            meta = line.get('metadata')

            if self.config_id.company_id.l10n_in_gst_registration_type and meta:
                pos_line = meta.get('line') if meta else None
                if not pos_line:
                    continue
                move["l10n_in_hsn_code"] = pos_line.l10n_in_hsn_code
                move["product_uom_id"] = pos_line.product_uom_id.id

        return lines

    def _prepare_move_line_vals_from_base_line(self, base_line):
        values = super()._prepare_move_line_vals_from_base_line(base_line)
        if self.config_id.company_id.l10n_in_gst_registration_type:
            values["l10n_in_hsn_code"] = base_line.get("l10n_in_hsn_code", "")
            values["product_uom_id"] = base_line.get("product_uom_id", "").id
        return values
