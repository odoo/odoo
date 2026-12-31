# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models, tools


class IrUiMenu(models.Model):
    _inherit = 'ir.ui.menu'

    @api.model
    @tools.ormcache('frozenset(self.env.user.groups_id.ids)', 'debug')
    def _visible_menu_ids(self, debug=False):
        visible_ids = super()._visible_menu_ids(debug)
        # The website "Configuration" menu is restricted to administrators, which
        # also hides its submenus meant for designers (e.g. Blog, Forum). Show it
        # to designers, but only with the submenus explicitly granted to them.
        config_menu = self.env.ref('website.menu_website_global_configuration', raise_if_not_found=False)
        if (
            not config_menu
            or config_menu.id in visible_ids
            or not self.env.user.has_group('website.group_website_designer')
        ):
            return visible_ids
        designer_group = self.env.ref('website.group_website_designer')
        children = self.sudo().with_context(**{'ir.ui.menu.full_list': True}).search([
            ('parent_id', '=', config_menu.id),
        ])
        designer_children = children.filtered(
            lambda menu: menu.id in visible_ids and designer_group in menu.groups_id
        )
        if not designer_children:
            return visible_ids
        return (visible_ids - set(children.ids)) | {config_menu.id} | set(designer_children.ids)
