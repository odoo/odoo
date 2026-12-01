from odoo import api, models
from odoo.exceptions import AccessError
from odoo.http import request


class IrUiMenu(models.Model):
    _inherit = 'ir.ui.menu'

    def _get_active_company(self):
        if cids := request and request.cookies.get('cids'):
            try:
                return self.with_context(allowed_company_ids=[int(cid) for cid in cids.split('-')]).env.company
            except (ValueError, AccessError):
                pass
        return self.env.company

    @api.model
    def load_menus(self, debug):
        # EXTENDS 'base'
        # Filtered after the cache rather than inz _load_menus_blacklist: load_menus is cached per
        # user, not per company, while the menu must follow the current company's E-Invoicing setting.
        menus = super().load_menus(debug)
        if self._get_active_company().l10n_pk_edi_enable:
            return menus
        fbr_menu = self.env.ref('l10n_pk_edi.menu_l10n_pk_edi', raise_if_not_found=False)
        if not fbr_menu or fbr_menu.id not in menus:
            return menus

        # Unlinking the menu from its parent hides its whole subtree.
        parent = menus[fbr_menu.parent_id.id]
        return {
            **menus,
            parent['id']: {**parent, 'children': [menu_id for menu_id in parent['children'] if menu_id != fbr_menu.id]},
        }
