from odoo import models
from odoo.fields import Domain


class IrUiMenu(models.Model):
    _inherit = 'ir.ui.menu'

    def _search_display_name(self, operator, value):
        """ Search the menus by their path for the starting menu of a tutorial
        (e.g. "crm lead" for CRM/Leads): each word in the name of the menu or
        of one of its parents """
        if not self.env.context.get('web_tutorial_menu_search') or operator != 'ilike' or not isinstance(value, str):
            return super()._search_display_name(operator, value)
        domain = Domain.TRUE
        for word in value.replace('/', ' ').split():
            domain &= Domain('id', 'child_of', self.search([('name', 'ilike', word)]).ids)
        return domain
