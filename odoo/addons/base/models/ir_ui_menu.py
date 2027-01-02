# Part of Odoo. See LICENSE file for full copyright and licensing details.

import functools
from collections import defaultdict
from os.path import join as opj
import re

from odoo import api, fields, models
from odoo.fields import Domain
from odoo.http import request
from odoo.tools import BinaryBytes, file_open

from .ir_access import IN_SELECTION

MENU_ITEM_SEPARATOR = "/"
NUMBER_PARENS = re.compile(r"\(([0-9]+)\)")
# the field of the model that an action needs to read, by action type
MODEL_BY_ACTION_TYPE = {
    'ir.actions.act_window': 'res_model',
    'ir.actions.report': 'model',
    'ir.actions.server': 'model_name',
}


class IrUiMenu(models.Model):
    _name = 'ir.ui.menu'
    _description = 'Menu'
    _order = "sequence,id"
    _parent_store = True
    _allow_sudo_commands = False
    _clear_cache_name = 'stable'  # _load_menus_data() does not depend on users

    name = fields.Char(string='Menu', required=True, translate=True)
    active = fields.Boolean(default=True)
    sequence = fields.Integer(default=10)
    child_id = fields.One2many('ir.ui.menu', 'parent_id', string='Child IDs')
    parent_id = fields.Many2one('ir.ui.menu', string='Parent Menu', index=True, ondelete="set null")
    parent_path = fields.Char(index=True)
    group_ids = fields.Many2many('res.groups', 'ir_ui_menu_group_rel',
                                 'menu_id', 'gid', string='Groups',
                                 help="If you have groups, the visibility of this menu will be based on these groups. "\
                                      "If this field is empty, Odoo will compute visibility based on the related object's read access.")
    complete_name = fields.Char(string='Full Path', compute='_compute_complete_name', recursive=True)
    web_icon = fields.Char(string='Web Icon File')
    action = fields.Reference(selection=[('ir.actions.report', 'ir.actions.report'),
                                         ('ir.actions.act_window', 'ir.actions.act_window'),
                                         ('ir.actions.act_url', 'ir.actions.act_url'),
                                         ('ir.actions.server', 'ir.actions.server'),
                                         ('ir.actions.client', 'ir.actions.client')])

    web_icon_data = fields.Binary(string='Web Icon Image', attachment=True)

    @api.depends('name', 'parent_id.complete_name')
    def _compute_complete_name(self):
        for menu in self:
            menu.complete_name = menu._get_full_name()

    def _get_full_name(self, level=6):
        """ Return the full name of ``self`` (up to a certain level). """
        if level <= 0:
            return '...'
        if self.parent_id:
            return (self.parent_id._get_full_name(level - 1) or "") + MENU_ITEM_SEPARATOR + (self.name or "")
        else:
            return self.name

    def _read_image(self, path):
        if not path:
            return False
        path_info = path.split(',')
        icon_path = opj(path_info[0], path_info[1])
        try:
            with file_open(icon_path, 'rb', filter_ext=('.png', '.gif', '.ico', '.jfif', '.jpeg', '.jpg', '.svg', '.webp')) as f:
                return BinaryBytes(f.read())
        except FileNotFoundError:
            return False

    @api.model
    def _visible_menu_ids(self, debug=False):
        """ Return the ids of the menu items visible to the user. """
        self.browse().check_access('read')
        group_ids = set(self.env.user._get_group_ids())
        # "Technical Features" is a developer tool: it is only effective in debug
        # mode, and a light user has no technical menu at all.
        if not debug or not self.env.user._is_regular():
            group_ids.discard(self.env['ir.model.data']._xmlid_to_res_id('base.group_no_one', raise_if_not_found=False))

        company_ids = set(self.env.user._get_company_ids())

        # the menus with the user's groups and companies, which have an action
        # on a model the user can read, or a visible child
        menus = self._load_menus_data()
        children = defaultdict(list)
        for menu_id, (_menu, parent_id, menu_group_ids, _read_group_ids, menu_company_ids) in menus.items():
            if (
                (not menu_group_ids or not group_ids.isdisjoint(menu_group_ids))
                and (menu_company_ids is None or not company_ids.isdisjoint(menu_company_ids))
            ):
                children[parent_id].append(menu_id)

        visible_ids = set()

        def visit(menu_id):
            read_group_ids = menus[menu_id][3]
            visible = read_group_ids is not None and not any(map(group_ids.isdisjoint, read_group_ids))
            for child_id in children[menu_id]:
                visible = visit(child_id) or visible
            if visible:
                visible_ids.add(menu_id)
            return visible

        for root_id in children[False]:
            visit(root_id)
        return frozenset(visible_ids)

    def _filter_visible_menus(self):
        """ Filter `self` to only keep the menu items that should be visible in
            the menu hierarchy of the current user.
        """
        visible_ids = self._visible_menu_ids(request.session.debug if request else False)
        return self.filtered(lambda menu: menu.id in visible_ids)

    @api.depends('parent_id')
    def _compute_display_name(self):
        for menu in self:
            menu.display_name = menu._get_full_name()

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            if 'web_icon' in values:
                values['web_icon_data'] = self._compute_web_icon_data(values.get('web_icon'))
        return super().create(vals_list)

    def write(self, vals):
        if 'web_icon' in vals:
            vals['web_icon_data'] = self._compute_web_icon_data(vals.get('web_icon'))
        return super().write(vals)

    def _compute_web_icon_data(self, web_icon):
        """ Returns the image associated to ``web_icon``.

        :param str web_icon: a comma-separated value string for either:

          * an image icon: ``f"{module},{path}"``
          * a built icon: ``f"{icon_class},{icon_color},{background_color}"``

        The ``web_icon_data`` computed field uses :meth:`_read_image` for image
        web icons, and is ``False`` for built icons.
        """
        if web_icon and len(web_icon.split(',')) == 2:
            return self._read_image(web_icon)
        return False

    def copy(self, default=None):
        new_menus = super().copy(default=default)
        for new_menu in new_menus:
            match = NUMBER_PARENS.search(new_menu.name)
            if match:
                next_num = int(match.group(1)) + 1
                new_menu.name = NUMBER_PARENS.sub('(%d)' % next_num, new_menu.name)
            else:
                new_menu.name = new_menu.name + '(1)'
        return new_menus

    @api.model
    def get_user_roots(self):
        """ Return all root menu ids visible for the user.

        :return: the root menu ids
        :rtype: list(int)
        """
        return self.search([('parent_id', '=', False)])._filter_visible_menus()

    def _load_menus_company_domains(self) -> dict[str, list]:
        """ Return the menus that depend on the companies of the user, as a
        dict ``{menu xmlid: domain on res.company}``: such a menu is visible if
        one of the user's companies matches its domain. The domains are
        evaluated for all users at once in :meth:`_load_menus_data`, and the
        fields they use invalidate it (see ``res.company``). """
        return {}

    @api.model
    @api.ormcache('self.env.uid', 'self.env.lang')
    def load_menus_root(self):
        fields = ['name', 'sequence', 'parent_id', 'action', 'web_icon_data']
        menu_roots = self.get_user_roots()
        menu_roots_data = menu_roots.read(fields) if menu_roots else []

        menu_root = {
            'id': False,
            'name': 'root',
            'parent_id': [-1, ''],
            'children': menu_roots_data,
            'all_menu_ids': menu_roots.ids,
        }

        xmlids = menu_roots._get_menuitems_xmlids()
        for menu in menu_roots_data:
            menu['xmlid'] = xmlids.get(menu['id'], '')

        return menu_root

    @api.model
    def load_menus(self, debug):
        menus = self._load_menus_data()
        visible_ids = self._visible_menu_ids(request.session.debug if request else False)

        children_dict = defaultdict(list)  # {parent_id: []} / parent_id == False for root menus
        for menu_id, (_menu, parent_id, *_rest) in menus.items():
            if menu_id in visible_ids:
                children_dict[parent_id].append(menu_id)

        app_info = {}
        # recursively set app ids to related children
        def _set_app_id(menu_app_id, menu_id):
            app_info[menu_id] = menu_app_id
            for child_id in children_dict[menu_id]:
                _set_app_id(menu_app_id, child_id)

        for root_menu_id in children_dict[False]:
            _set_app_id(root_menu_id, root_menu_id)

        # Filter out menus not related to an app (+ keep root menu), it happens when
        # some parent menu are not visible for group.
        menus_dict = {
            menu_id: dict(menu, app_id=app_info[menu_id], children=children_dict[menu_id])
            for menu_id, (menu, *_rest) in menus.items()
            if menu_id in app_info
        }
        menus_dict['root'] = {
            'id': False,
            'name': 'root',
            'children': children_dict[False],
        }
        return menus_dict

    @api.model
    @api.ormcache('self.env.lang', cache='stable')
    def _load_menus_data(self) -> dict[int, tuple[dict, int, list[int], list[list[int]] | None, list[int] | None]]:
        """ Return all the menus, in order, for all the users: by id, the data
        of the menu for :meth:`load_menus`, its parent, its groups, the groups
        that can read the model of its action (see :meth:`_model_read_group_ids`)
        or ``None`` if it has no valid action, and the companies that see it
        (see :meth:`_load_menus_company_domains`) or ``None`` for all. """
        menus = self.sudo().search_fetch([], ['name', 'parent_id', 'action', 'web_icon', 'group_ids'])
        xmlids = menus._get_menuitems_xmlids()
        icon_attachments = self.env['ir.attachment'].sudo().search_fetch(
            domain=[
                ('res_model', '=', 'ir.ui.menu'),
                ('res_id', 'in', menus._ids),
                ('res_field', '=', 'web_icon_data'),
            ],
            field_names=['res_id', 'raw', 'mimetype'],
            order='res_id',
        )
        icon_attachments_res_id = {attachment.res_id: attachment for attachment in icon_attachments}

        # the existing actions, with their path prefetched
        action_ids_by_type = defaultdict(list)
        for action in filter(None, (menu.action for menu in menus)):
            action_ids_by_type[action._name].append(action.id)
        existing_actions = set()
        for model_name, action_ids in action_ids_by_type.items():
            actions = self.env[model_name].sudo().browse(action_ids).exists()
            actions.fetch(['path'])
            existing_actions.update(actions)

        companies = self.env['res.company'].sudo().with_context(active_test=False).search([])
        menu_company_ids = {
            menu_id: companies.filtered_domain(domain).ids
            for xmlid, domain in self._load_menus_company_domains().items()
            if (menu_id := self.env['ir.model.data']._xmlid_to_res_id(xmlid, raise_if_not_found=False))
        }

        model_read_group_ids = functools.cache(self._model_read_group_ids)
        result = {}
        for menu in menus:
            attachment = icon_attachments_res_id.get(menu.id)
            action = menu.action
            if action not in existing_actions:
                read_group_ids = None
            elif model_field := MODEL_BY_ACTION_TYPE.get(action._name):
                read_group_ids = model_read_group_ids(action[model_field])
            else:
                read_group_ids = []
            result[menu.id] = ({
                'id': menu.id,
                'name': menu.name,
                'action_model': action._name if action else False,
                'action_id': action.id if action else False,
                'action_path': action.path if action else False,
                'web_icon': menu.web_icon,
                'web_icon_data': attachment.raw.to_base64() if attachment else False,
                'web_icon_data_mimetype': attachment.mimetype if attachment else False,
                'xmlid': xmlids.get(menu.id, ""),
            }, menu.parent_id.id, menu.group_ids.ids, read_group_ids, menu_company_ids.get(menu.id))
        return result

    def _model_read_group_ids(self, model_name: str) -> list[list[int]]:
        """ Return the groups that can read the records of ``model_name``, as a
        list of groups for the model and each model of its ``_inherits``: a user
        can read if they have a group in each of them. The domains evaluated
        for the user are assumed not to deny the whole model. """
        model = self.env.get(model_name)
        if model is None:
            return [[]]
        group_ids = set()
        for access in self.env['ir.access']._get_all_access().get(model_name, ()):
            if access.operation not in IN_SELECTION['read']:
                continue
            denied = isinstance(access.domain, Domain) and access.domain.is_false()
            if not access.group_id and denied:
                return [[]]  # a global restriction denies everything
            if access.group_id and not denied:
                group_ids.add(access.group_id)
        result = [sorted(group_ids)]
        if model._check_inherits_access:
            for parent_model_name in model._inherits:
                result.extend(self._model_read_group_ids(parent_model_name))
        return result

    def _get_menuitems_xmlids(self):
        menuitems = self.env['ir.model.data'].sudo().search_fetch(
            [('res_id', 'in', self.ids), ('model', '=', 'ir.ui.menu')],
            ['res_id', 'complete_name'],
        )

        return {
            menu.res_id: menu.complete_name
            for menu in menuitems
        }
