# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, exceptions, fields, models, tools, _


class MailMessageSubtype(models.Model):
    """ Class holding subtype definition for messages. Subtypes allow to tune
        the follower subscription, allowing only some subtypes to be pushed
        on the Wall. """
    _name = 'mail.message.subtype'
    _description = 'Message Subtype'
    _order = 'sequence, id'
    _clear_cache_name = 'default'  # _get_auto_subscription_subtypes

    name = fields.Char(
        'Message Type', required=True, translate=True,
        help='Message subtype gives a more precise type on the message, '
             'especially for system notifications. For example, it can be '
             'a notification related to a new record (New), or to a stage '
             'change in a process (Stage change). Message subtypes allow to '
             'precisely tune the notifications the user want to receive on its wall.')
    description = fields.Text(
        'Description', translate=True, prefetch=True,
        help='Description that will be added in the message posted for this '
             'subtype. If void, the name will be added instead.')
    internal = fields.Boolean(
        'Internal Only',
        help='Messages with internal subtypes will be visible only by employees, aka members of base_user group')
    parent_id = fields.Many2one(
        'mail.message.subtype', string='Parent', ondelete='set null',
        help='Parent subtype, used for automatic subscription. This field is not '
             'correctly named. For example on a project, the parent_id of project '
             'subtypes refers to task-related subtypes.')
    relation_field = fields.Char(
        'Relation field',
        help='Field used to link the related model to the subtype model when '
             'using automatic subscription on a related document. The field '
             'is used to compute getattr(related_document.relation_field).')
    res_model = fields.Char('Model', help="Model the subtype applies to. If False, this subtype applies to all models.")
    default = fields.Boolean('Default', default=True, help="Activated by default when subscribing.")
    sequence = fields.Integer('Sequence', default=1, help="Used to order subtypes.")
    hidden = fields.Boolean('Hidden', help="Hide the subtype in the follower options")
    track_recipients = fields.Boolean('Track Recipients',
                                      help="Whether to display all the recipients or only the important ones.")

    @api.ormcache('model_name')
    def _get_auto_subscription_subtypes(self, model_name):
        """ Return data related to auto subscription based on subtype matching.
        Here model_name indicates child model (like a task) on which we want to
        make subtype matching based on its parents (like a project).

        Example with tasks and project :

         * generic: discussion, res_model = False
         * task: new, res_model = project.task
         * project: task_new, parent_id = new, res_model = project.project, field = project_id

        Returned data

          * child_ids: all subtypes that are generic or related to task (res_model = False or model_name)
          * def_ids: default subtypes ids (either generic or task specific)
          * all_int_ids: all internal-only subtypes ids (generic or task or project)
          * parent: dict(parent subtype id, child subtype id), i.e. {task_new.id: new.id}
          * relation: dict(parent_model, relation_fields), i.e. {'project.project': ['project_id']}
        """
        child_ids, def_ids = list(), list()
        all_int_ids = list()
        parent, relation = dict(), dict()
        subtypes = self.sudo().search([
            '|', '|', ('res_model', '=', False),
            ('res_model', '=', model_name),
            ('parent_id.res_model', '=', model_name)
        ])
        for subtype in subtypes:
            if not subtype.res_model or subtype.res_model == model_name:
                child_ids += subtype.ids
                if subtype.default:
                    def_ids += subtype.ids
            if subtype.relation_field:
                parent[subtype.id] = subtype.parent_id.id
                relation.setdefault(subtype.res_model, set()).add(subtype.relation_field)
            # required for backward compatibility
            if subtype.internal:
                all_int_ids += subtype.ids
        return child_ids, def_ids, all_int_ids, parent, relation

    @api.model
    def default_subtypes(self, model_name):
        """ Retrieve the default subtypes (all, internal, external) for the given model. """
        subtype_ids, internal_ids, external_ids = self._default_subtypes(model_name)
        return self.browse(subtype_ids), self.browse(internal_ids), self.browse(external_ids)

    @api.ormcache('self.env.uid', 'self.env.access_scope', 'self.env.su', 'model_name')
    def _default_subtypes(self, model_name):
        domain = [('default', '=', True),
                  '|', ('res_model', '=', model_name), ('res_model', '=', False)]
        subtypes = self.search(domain)
        internal = subtypes.filtered('internal')
        return subtypes.ids, internal.ids, (subtypes - internal).ids

    def write(self, vals):
        # Protect some master types against model change when they are used
        # as default in apps, in business flows, plans, ...
        protected = self.browse()
        model_info = self._get_model_info_by_xmlid()
        protected_fnames = {fname for required_values in model_info.values() for fname in required_values}
        if protected_fnames & vals.keys():
            for xml_id, required_values in model_info.items():
                subtype = self.env.ref(xml_id, raise_if_not_found=False)
                if not subtype or subtype not in self:
                    continue
                for fname in required_values:
                    # beware '' and False for void res_model
                    if fname in vals and (vals[fname] or False) != (required_values[fname] or False):
                        protected += subtype
                        continue
            if protected:
                raise exceptions.UserError(
                    _('You cannot modify %(subtype_names)s as their configuration are required in various apps.',
                      subtype_names=tools.format_list(self.env, protected.mapped('name'), style="standard"),
                ))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_protected(self):
        """ Prevent from removing master data, as defined by '_get_model_info_by_xmlid' """
        master_data = self.browse()
        for xml_id in self._get_model_info_by_xmlid():
            subtype = self.env.ref(xml_id, raise_if_not_found=False)
            if subtype and subtype in self:
                master_data += subtype
        if master_data:
            raise exceptions.UserError(
                _('You cannot delete %(subtype_names)s as they are required in various apps.',
                  subtype_names=tools.format_list(self.env, master_data.mapped('name'), style="standard"),
            ))

    @api.model
    def _get_model_info_by_xmlid(self):
        """ Get model info based on xml ids for master subtypes """
        return {
            # comment / note: generic master types for send a message / log a note
            'mail.mt_comment': {'internal': False, 'res_model': False},
            'mail.mt_note': {'internal': True, 'res_model': False},
            # activity log: less critical but helper anyway
            'mail.mt_activities': {'res_model': False},
        }
