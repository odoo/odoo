# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models

# The `discount_type` of a privilege => the key of the matching ID in the `additional_identifiers` of the customer
DISCOUNT_ID_KEYS = {
    "pwd": "PH_PWD_ID",
    "sc": "PH_SC_ID",
}


class AccountMove(models.Model):
    _inherit = "account.move"

    l10n_ph_has_discount_privilege = fields.Boolean(
        compute="_compute_l10n_ph_has_discount_privilege",
    )
    l10n_ph_id_discount_type = fields.Selection(
        selection=[("pwd", "PWD"), ("sc", "Senior Citizen")],
        compute="_compute_l10n_ph_id_discount_type",
        help="The discount privilege whose ID the invoice shows: the PWD one when a PWD discount is applied, "
             "else the Senior Citizen one when an SC discount is applied.",
    )
    l10n_ph_discount_id_no = fields.Char(
        string="PWD/SC ID No.",
        compute="_compute_l10n_ph_discount_id_no",
        inverse="_inverse_l10n_ph_discount_id_no",
        help="Identification number of the PWD or Senior Citizen entitled to the discount privilege. "
             "It is the one of the customer, and typing it records it on the customer.",
    )

    @api.depends("invoice_line_ids.l10n_ph_discount_privilege_id", "move_type")
    def _compute_l10n_ph_has_discount_privilege(self):
        for move in self:
            move.l10n_ph_has_discount_privilege = move.is_sale_document() and any(
                line.l10n_ph_discount_privilege_id
                for line in move.invoice_line_ids
                if line.display_type == "product"
            )

    @api.depends("partner_id", "invoice_line_ids.l10n_ph_discount_privilege_id.discount_type")
    def _compute_l10n_ph_id_discount_type(self):
        for move in self:
            applied_types = {
                line.l10n_ph_discount_privilege_id.discount_type
                for line in move.invoice_line_ids
                if line.display_type == "product"
            }
            move.l10n_ph_id_discount_type = next(
                (discount_type for discount_type in DISCOUNT_ID_KEYS if discount_type in applied_types),
                False,
            ) if move.partner_id else False

    def _l10n_ph_get_discount_id_no(self, discount_type):
        """ The ID of the customer for this `discount_type` (PWD or SC). """
        self.ensure_one()
        return self.partner_id._get_additional_identifier(DISCOUNT_ID_KEYS[discount_type]) or False

    @api.depends(
        "partner_id.additional_identifiers",
        "l10n_ph_id_discount_type",
    )
    def _compute_l10n_ph_discount_id_no(self):
        for move in self:
            discount_type = move.l10n_ph_id_discount_type
            move.l10n_ph_discount_id_no = discount_type and move._l10n_ph_get_discount_id_no(discount_type)

    def _inverse_l10n_ph_discount_id_no(self):
        """ The ID typed on the invoice is recorded on the customer, like the ones of its contact form.
        The customer is only written when the ID changed: the user may not be allowed to write on it. """
        for move in self:
            discount_type = move.l10n_ph_id_discount_type
            if not (discount_type and move.partner_id):
                continue
            id_no = move.l10n_ph_discount_id_no or False
            if id_no != move._l10n_ph_get_discount_id_no(discount_type):
                move.partner_id._set_additional_identifier(DISCOUNT_ID_KEYS[discount_type], id_no)

    def action_open_discount_privilege_wizard(self):
        self.ensure_one()
        wizard = self.env["l10n_ph.discount.privilege.wizard"].create(
            {"move_id": self.id},
        )
        return wizard._get_records_action(
            target="new",
            name=self.env._("Discount Privilege"),
        )

    def _l10n_ph_cas_get_invoice_report_values(self):
        """
        Add the privilege discount breakdown: the BIR invoice shows the
        privilege discount as a separate total line.

        The discount is the special discount amount of the privileged lines,
        i.e. the one reported to the EIS.

        The sales breakdown is shown before the discount as well, except for
        the VATable sales: the VAT shown next to them is computed on the
        discounted amount, which must thus remain the VATable sales. The
        breakdown then falls short of the gross sales by the discount
        granted on VATable sales, e.g. the special discounts keeping the VAT.
        """
        vals = super()._l10n_ph_cas_get_invoice_report_values()
        base_keys = {
            group_id: f"{key}_base"
            for key, group_id in self._l10n_ph_cas_get_tax_groups().items()
            if group_id and key != "vatable"
        }
        privilege_lines = self.invoice_line_ids.filtered(
            lambda line: line.display_type == "product" and line.l10n_ph_discount_privilege_id,
        )
        for line in privilege_lines:
            for group in line.tax_ids.flatten_taxes_hierarchy().tax_group_id:
                if group.id in base_keys:
                    vals[base_keys[group.id]] += line.l10n_ph_special_discount_amount

        privilege_labels = {"sc": "SC", "pwd": "PWD"}
        vals["privilege_label"] = "/".join(dict.fromkeys(
            # No short label exists for special discounts: use the privilege name
            privilege_labels.get(privilege.discount_type, privilege.name)
            for privilege in privilege_lines.l10n_ph_discount_privilege_id
        ))
        vals["privilege_discount"] = self.currency_id.round(
            sum(privilege_lines.mapped("l10n_ph_special_discount_amount")),
        )
        return vals
