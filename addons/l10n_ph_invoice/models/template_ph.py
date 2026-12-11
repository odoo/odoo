# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models

from odoo.addons.account.models.chart_template import template


class AccountChartTemplate(models.AbstractModel):
    _inherit = 'account.chart.template'

    @template("ph", "l10n_ph.discount.privilege")
    def _get_ph_discount_privileges(self):
        return {
            "l10n_ph_discount_privilege_pwd_20_vat_incl": {
                "name": "20% PWD Discount",
                "sequence": 1,
                "discount_type": "pwd",
                "discount_amount": 0.2,
                "fiscal_position_id": "l10n_ph_fiscal_position_discount_privileges",
                "account_id": "l10n_ph_account_401022",
            },
            "l10n_ph_discount_privilege_sc_20_vat_incl": {
                "name": "20% Senior Citizen Discount",
                "sequence": 2,
                "discount_type": "sc",
                "discount_amount": 0.2,
                "fiscal_position_id": "l10n_ph_fiscal_position_discount_privileges",
                "account_id": "l10n_ph_account_401021",
            },
            "l10n_ph_discount_privilege_sc_5": {
                "name": "5% Senior Citizen Discount",
                "sequence": 3,
                "discount_type": "special",
                "discount_amount": 0.05,
                "account_id": "l10n_ph_account_401021",
            },
            "l10n_ph_discount_privilege_naac_20": {
                "name": "20% NAAC",
                "sequence": 4,
                "discount_type": "special",
                "discount_amount": 0.2,
                "fiscal_position_id": "l10n_ph_fiscal_position_discount_privileges",
                "account_id": "l10n_ph_account_401020",
            },
            "l10n_ph_discount_privilege_mov_20": {
                "name": "20% MoV",
                "sequence": 5,
                "discount_type": "special",
                "discount_amount": 0.2,
                "fiscal_position_id": "l10n_ph_fiscal_position_discount_privileges",
                "account_id": "l10n_ph_account_401020",
            },
            "l10n_ph_discount_privilege_solo_parent_10": {
                "name": "10% Solo Parent",
                "sequence": 6,
                "discount_type": "special",
                "discount_amount": 0.1,
                "fiscal_position_id": "l10n_ph_fiscal_position_discount_privileges",
                "account_id": "l10n_ph_account_401020",
            },
        }
