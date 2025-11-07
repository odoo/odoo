from odoo import api, models
from odoo.exceptions import UserError, ValidationError

# The fields of an issued document's line that its print and its SAF-T (PT) line state.
L10N_PT_ISSUED_LINE_FIELDS = {
    'product_id', 'product_uom_id', 'quantity', 'price_unit', 'discount', 'l10n_pt_line_discount', 'tax_ids',
}

# Context value putting off the check of the lines' amounts, for a caller that makes it itself. An object: no RPC call can
# pass it.
DEFER_LINE_AMOUNT_CHECK = object()


class AccountMoveLine(models.Model):
    _name = 'account.move.line'
    _inherit = ['account.move.line', 'l10n_pt.priced.line.mixin']

    def _l10n_pt_get_document(self):
        self.ensure_one()
        return self.move_id

    @api.model_create_multi
    def create(self, vals_list):
        given_vals_list = [dict(vals) for vals in vals_list]
        lines = super().create(vals_list)
        # Core only refuses the lines that change the total: a note would still change what the document states.
        if issued := lines.filtered(
            lambda line: line.display_type in ('product', 'line_section', 'line_subsection', 'line_note'),
        ).move_id._l10n_pt_issued():
            raise UserError(self.env._(
                "You cannot add lines to an issued Portuguese document: %(documents)s.",
                documents=issued.mapped('l10n_pt_document_number'),
            ))
        lines._l10n_pt_keep_given_discounts(given_vals_list)
        lines._l10n_pt_name_product_in_label()
        return lines

    def write(self, vals):
        # EXTENDS account
        # Core locks a signed entry's amounts, accounts, labels and taxes; what the lines of an issued document sell
        # cannot change either (Despacho 8632/2014 1.11).
        if locked_fields := L10N_PT_ISSUED_LINE_FIELDS & vals.keys():
            move_model = self.env['account.move']
            if changed := self.filtered(lambda line: (
                line.display_type == 'product'
                and line.move_id.l10n_pt_document_number
                and line.move_id._l10n_pt_country_ok()
                and any(move_model._field_will_change(line, vals, field_name) for field_name in locked_fields)
            )):
                raise UserError(self.env._(
                    "The lines of an issued Portuguese document cannot be changed (%(fields)s): %(documents)s.",
                    fields=[field['string'] for field in self.fields_get(locked_fields).values()],
                    documents=changed.move_id.mapped('l10n_pt_document_number'),
                ))
        res = super().write(vals)
        if {'name', 'product_id'} & vals.keys():
            self._l10n_pt_name_product_in_label()
        return res

    def _l10n_pt_is_labelled(self):
        # EXTENDS l10n_pt_certification
        self.ensure_one()
        return (
            self.display_type == 'product'
            and bool(self.product_id)
            and self.move_id._l10n_pt_country_ok()
        )

    def _l10n_pt_get_label_lang(self):
        # EXTENDS l10n_pt_certification
        # As `_compute_name`: the customer's language.
        self.ensure_one()
        return self.move_id.partner_id.lang or self.partner_id.lang or self.env.lang

    def _compute_name(self):
        # EXTENDS account
        # Product names follow the invoice's company, whichever is active.
        pt_lines = self.filtered(lambda line: line.move_id and line.move_id._l10n_pt_country_ok())
        super(AccountMoveLine, (self - pt_lines).with_context(l10n_pt_frozen_product_name=False))._compute_name()
        super(AccountMoveLine, pt_lines.with_context(l10n_pt_frozen_product_name=True))._compute_name()

    def _reconcile_plan(self, reconciliation_plan):
        # EXTENDS account
        # A PT invoice is only settled once issued: the receipt and the SAF-T (PT) reference its document number.
        def flatten(plan):
            for item in plan:
                if isinstance(item, (list, tuple)):
                    yield from flatten(item)
                else:
                    yield item

        amls = self.browse().union(*flatten(reconciliation_plan))
        amls.move_id.filtered(lambda m: m.move_type in ('out_invoice', 'out_receipt'))._l10n_pt_ensure_issued(
            self.env._("A payment or reconciliation"),
        )
        return super()._reconcile_plan(reconciliation_plan)

    @api.constrains('price_total')
    def _check_l10n_pt_zero_negative_lines(self):
        """PT requirement: no line totals 0 or less. Received documents (vendor bills) are recorded as they are."""
        if self.env.context.get('l10n_pt_defer_line_amount_check') is DEFER_LINE_AMOUNT_CHECK:
            return
        if non_positive_lines := self._l10n_pt_get_non_positive_lines():
            if any(line.price_total < 0.0 for line in non_positive_lines):
                raise ValidationError(self.env._("You cannot create an invoice with negative lines on it. "
                                        "To add a discount, add a Line Discount or a Global Discount."))
            raise ValidationError(self.env._("Invoice lines with an amount of 0 are not allowed."))

    def _l10n_pt_get_non_positive_lines(self):
        return self.filtered(
            lambda line: line.display_type == 'product'
            and line.move_id._l10n_pt_country_ok()
            and line.price_total <= 0.0,
        )
