# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools.view_validation import get_expression_field_names


class IrHub(models.Model):
    """ A hub gathers the actions related to the records of a model, e.g. the
    tasks, the sales orders or the timesheets of a project. When one of them is
    opened for a record, the web client shows the other ones as tabs, to switch
    between them while staying on that record.
    """
    _name = 'ir.hub'
    _description = 'Hub'
    _order = 'name, id'
    _allow_sudo_commands = False
    _clear_cache_name = 'default'  # self._get_hub_models() depends on the hubs
    _clear_cache_on_fields = {'model_id'}

    name = fields.Char(required=True, translate=True)
    model_id = fields.Many2one(
        'ir.model', string='Model', required=True, ondelete='cascade',
        help="Model of the record the hub is opened for",
    )
    # stored: the users reading the hubs can't read ir.model
    res_model = fields.Char(string='Model Name', related='model_id.model', store=True, readonly=True)
    item_ids = fields.One2many('ir.hub.item', 'hub_id', string='Items')
    copy_hub_user_settings = fields.Boolean(
        string='Copy User Settings', default=True,
        help="When a record of the hub's model is duplicated, copy the hub settings (pinned "
             "items, tabs visibility) of all users for that record to its copy.",
    )

    _unique_model_id = models.Constraint(
        'UNIQUE(model_id)',
        "A model can only have one hub.",
    )

    @api.model
    @api.ormcache()
    def _get_hub_models(self):
        """ Return the names of the models having a hub. """
        return frozenset(self.sudo().search([]).mapped('res_model'))


class IrHubItem(models.Model):
    """ An entry of a hub: what it opens for the hub's record, either an action
    (with the record as ``active_id``) or a method of the hub's model returning
    an action, and to whom and for which records it is shown.
    """
    _name = 'ir.hub.item'
    _description = 'Hub Item'
    _order = 'sequence, id'
    _allow_sudo_commands = False

    hub_id = fields.Many2one('ir.hub', string='Hub', required=True, index=True, ondelete='cascade')
    sequence = fields.Integer(default=10)
    name = fields.Char(translate=True)
    # exactly one of action_id or python_method is set
    action_id = fields.Many2one('ir.actions.actions', string='Action', ondelete='cascade')
    python_method = fields.Char(help="Method of the hub's model, called on the hub's record, returning an action")
    res_model = fields.Char(
        string='Model',
        help="Model of the records opened by the python method. The item is only visible to the "
             "users who can read it, as for the model of the action of an item with an action.",
    )
    context = fields.Char(default='{}')
    group_ids = fields.Many2many(
        'res.groups', string='Groups',
        help="Groups that can see the item, on top of the access to its action. "
             "Leave empty to allow everybody.",
    )
    is_allowed = fields.Boolean(
        compute='_compute_is_allowed',
        help="Whether the current user can see the item: the user must belong to one of the "
             "groups of the item and of its action (if any), and be able to read the model of "
             "the item and of its action (if any).",
    )
    invisible = fields.Char(
        help="Python expression on the fields of the hub's record, hiding the item for the "
             "records where it is true, e.g. 'not allow_billable'.",
    )

    _check_action_or_python_method = models.Constraint(
        'CHECK((action_id IS NULL) != (python_method IS NULL))',
        "A hub item must have either an action or a python method, but not both.",
    )
    _check_python_method_requires_name = models.Constraint(
        'CHECK(python_method IS NULL OR name IS NOT NULL)',
        "A hub item with a python method must have a name.",
    )
    _check_python_method_requires_res_model = models.Constraint(
        'CHECK(python_method IS NULL OR res_model IS NOT NULL)',
        "A hub item with a python method must have a model.",
    )
    _unique_action = models.Constraint(
        'UNIQUE(hub_id, action_id)',
        "An action can only be used by one item of a hub.",
    )
    _unique_python_method = models.Constraint(
        'UNIQUE(hub_id, python_method)',
        "A python method can only be used by one item of a hub.",
    )
    _check_python_method_is_action = models.Constraint(
        "CHECK(python_method IS NULL OR python_method LIKE 'action\\_%')",
        "The python method of a hub item must be an action method (action_*).",
    )

    @api.constrains('invisible', 'hub_id')
    def _check_invisible(self):
        """ The invisible expression is evaluated on the fields of the hub's
        record: it must be valid and use fields of the hub's model, as the
        modifiers of the views (see ``ir.ui.view._validate_expression``).
        """
        for item in self.filtered('invisible'):
            try:
                fnames = get_expression_field_names(item.invisible)
            except (SyntaxError, ValueError, AttributeError) as e:
                raise ValidationError(self.env._(
                    "The invisible expression of the hub item %(item)s is invalid: %(error)s",
                    item=item.display_name, error=e,
                )) from e
            unknown_names = sorted(fnames - set(self.env[item.hub_id.res_model]._fields))
            if unknown_names:
                raise ValidationError(self.env._(
                    "The invisible expression of the hub item %(item)s uses names that are not "
                    "fields of %(model)s: %(names)s",
                    item=item.display_name, model=item.hub_id.res_model, names=", ".join(unknown_names),
                ))

    @api.depends('name', 'action_id.name')
    def _compute_display_name(self):
        for item in self:
            # the user might not have access to the action
            item.display_name = item.name or item.action_id.sudo().name

    @api.depends_context('uid')
    @api.depends('group_ids', 'res_model', 'action_id')
    def _compute_is_allowed(self):
        user_groups = self.env.user.all_group_ids

        def has_groups(record):
            groups = record.group_ids if 'group_ids' in record._fields else None
            return not groups or bool(groups & user_groups)

        def can_read(model_name):
            return not model_name or (model_name in self.env and self.env[model_name].has_access('read'))

        def is_allowed(item):
            if not has_groups(item) or not can_read(item.res_model):
                return False
            if item.action_id:
                # the user might not have access to the action
                action = item.action_id.sudo()
                action = self.env[action.type].sudo().browse(action.id)
                if not has_groups(action):
                    return False
                if 'res_model' in action._fields and not can_read(action.res_model):
                    return False
            return True

        for item in self:
            item.is_allowed = is_allowed(item)
