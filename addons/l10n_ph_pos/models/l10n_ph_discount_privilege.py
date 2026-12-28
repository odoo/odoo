# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models

from odoo.addons.l10n_ph_invoice.models.account_move import DISCOUNT_ID_KEYS


class L10nPhDiscountPrivilege(models.Model):
    _inherit = ["l10n_ph.discount.privilege", "pos.load.mixin"]
    _name = "l10n_ph.discount.privilege"

    l10n_ph_partner_identifier_code = fields.Char(
        string="Contact ID Code",
        compute="_compute_l10n_ph_partner_identifier_code",
        help="Additional identifier of the contact holding the ID number of this "
        "privilege's ID document. Empty for privileges without one.",
    )
    l10n_ph_id_type_label = fields.Char(
        string="ID Type",
        compute="_compute_l10n_ph_id_type_label",
        help="Name of the ID document presented for this privilege.",
    )

    @api.depends("discount_type")
    def _compute_l10n_ph_partner_identifier_code(self):
        for privilege in self:
            privilege.l10n_ph_partner_identifier_code = DISCOUNT_ID_KEYS.get(privilege.discount_type, False)

    @api.depends("discount_type", "name")
    @api.depends_context("lang")
    def _compute_l10n_ph_id_type_label(self):
        # Statutory privileges are named after their ID document (e.g.
        # "Senior Citizen ID"); non-statutory ("special") ones after themselves.
        Partner = self.env["res.partner"]
        identifiers_metadata = Partner._get_all_additional_identifiers_metadata()
        for privilege in self:
            metadata = identifiers_metadata.get(privilege.l10n_ph_partner_identifier_code, {})
            label = Partner._lazy_translate_additional_identifiers_metadata(metadata).get("label")
            privilege.l10n_ph_id_type_label = label or privilege.name

    @api.model
    def _load_pos_data_domain(self, data):
        return [("company_id", "in", data["pos.config"].company_id.ids)]

    @api.model
    def _load_pos_data_fields(self, config):
        return [
            "id",
            "name",
            "discount_type",
            "discount_amount",
            "l10n_ph_id_type_label",
            "l10n_ph_partner_identifier_code",
        ]

    def _l10n_ph_get_partner_id_number(self, partner):
        """ID number of this privilege's ID document on ``partner``'s
        additional identifiers, if any."""
        self.ensure_one()
        identifier_code = self.l10n_ph_partner_identifier_code
        return identifier_code and partner._get_additional_identifier(identifier_code)
