# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import models


class IrUiMenu(models.Model):
    _inherit = 'ir.ui.menu'

    def _load_menus_blacklist(self):
        # EXTENDS 'base'
        res = super()._load_menus_blacklist()
        if (
            'CN' not in self.env.user.company_ids.account_fiscal_country_id.mapped('code')
            and (menu := self.env.ref('l10n_cn_edi_yunshui.l10n_cn_edi_document_menu', raise_if_not_found=False))
        ):
            res.append(menu.id)
        return res
