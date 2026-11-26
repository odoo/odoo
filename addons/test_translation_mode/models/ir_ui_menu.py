import copy

from odoo import api, models

from odoo.addons.test_translation_mode.tools.mode import in_translate_mode


class IrUiMenu(models.Model):
    _inherit = 'ir.ui.menu'

    @api.model
    def load_menus(self, debug):
        # The result of super() is cached, so its names are never marked.
        # In translate mode, they are read again, which marks them (see tools/patches.py).
        menus = super().load_menus(debug)
        if not in_translate_mode():
            return menus
        # A copy: the cached result is shared by every call.
        menus = copy.deepcopy(menus)
        # The menus are by id, next to the 'root' entry. Their names are read again, to be marked.
        menu_dicts = [menu for menu_id, menu in menus.items() if isinstance(menu_id, int)]
        for menu, record in zip(menu_dicts, self.browse([menu['id'] for menu in menu_dicts])):
            menu['name'] = record.name
        return menus
