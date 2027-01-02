import re

from lxml import etree, html

from odoo import api, fields, models, modules
from odoo.exceptions import AccessError, UserError
from odoo.fields import Command


class Tutorial(models.Model):
    """ A tutorial guides the users through an app at their own pace: it goes
    through fields and buttons (its steps) of some views, the successive steps
    of a view making a chapter. For instance, Sales: the New button of the list
    of the quotations, then the form of a quotation (partner_id, order_line,
    order_line.label, ..., action_quotation_send). It runs for the
    internal users who started it (on a trial database, for all of them), one
    per module at a time.
    """
    _name = 'web_tutorial.tutorial'
    _description = "Tutorial"
    _order = "sequence, title, id"
    _rec_name = 'title'

    active = fields.Boolean(default=True)
    end_message = fields.Text(
        default=lambda self: self.env._("Good job! You went through all steps of this tutorial."), translate=True,
    )
    expand_messages = fields.Boolean(
        help="Whether the tooltips of the steps are always open, without the pointer, for everyone",
    )
    group_ids = fields.Many2many("res.groups", string="Groups")
    key = fields.Char(
        copy=False,
        help="Starts the tutorial from a link with ?tutorial=<key>; the xmlid of a tutorial defined in data",
    )
    sequence = fields.Integer(default=1000)
    starting_menu_id = fields.Many2one(
        'ir.ui.menu', string="Starting Menu", compute='_compute_starting_menu_id', store=True, readonly=False,
        index='btree_not_null',
        domain=[('action', 'like', 'ir.actions.act_window,')],
        help="Where the tutorial starts, in its app: the menu opening the action of its first step by default",
    )
    starting_action_id = fields.Many2one(
        'ir.actions.act_window', string="Starting Action", compute='_compute_starting_action_id', store=True,
    )
    step_ids = fields.One2many("web_tutorial.step", "tutorial_id", string="Steps", copy=True)
    title = fields.Char(required=True, translate=True)

    _key_uniq = models.Constraint('unique(key)', "A tutorial is started from a link by its key, unique.")

    @api.depends('step_ids.action_id')
    def _compute_starting_menu_id(self):
        for tutorial in self:
            action = tutorial.step_ids[:1].action_id
            if not tutorial.starting_menu_id and action:
                tutorial.starting_menu_id = self.env['ir.ui.menu'].search(
                    [('action', '=', f'{action._name},{action.id}')], limit=1,
                )

    @api.depends('starting_menu_id.action', 'step_ids.action_id')
    def _compute_starting_action_id(self):
        for tutorial in self:
            action = tutorial.starting_menu_id.sudo().action
            is_window_action = action and action._name == 'ir.actions.act_window'
            tutorial.starting_action_id = action if is_window_action else tutorial.step_ids[:1].action_id

    def action_open_editor(self):
        """ Open the tutorial in the tutorial editor, on its starting view """
        self.ensure_one()
        self.check_access('write')
        if not self.starting_action_id:
            raise UserError(self.env._("Set the starting menu of the tutorial “%s” first: it's edited from it.", self.title))
        return {
            'type': 'ir.actions.client',
            'tag': 'web_tutorial.open_editor',
            'params': {'tutorial_id': self.id},
        }

    def get_editor_data(self):
        """ Return the tutorial for the tutorial editor: its starting view, its
        steps labelled as in the editor, and the generic buttons """
        self.ensure_one()
        self.check_access('write')
        archs = {}
        return {
            'generic_buttons': self.env['web_tutorial.step']._get_generic_button_options(),
            'id': self.id,
            'starting_view': self._get_starting_view(),
            'steps': [
                {**step._get_step_data(archs), 'label': step._get_editor_label(archs)}
                for step in self.step_ids
            ],
            'title': self.title,
        }

    def export_xml_file(self):
        """ Download the tutorial as the data of a module, its records referring to the ones of the data by xmlid """
        self.ensure_one()
        missing = []
        messages = []

        def get_ref(record):
            xmlid = record.get_external_id()[record.id]
            if not xmlid:
                missing.append(record.display_name)
            return xmlid

        tutorial_xmlid = (self.key or '').rpartition('.')[2] or re.sub(r'\W', '_', self.title.lower(), flags=re.ASCII)
        odoo_el = etree.Element('odoo')
        tutorial_el = etree.SubElement(odoo_el, 'record', {'id': tutorial_xmlid, 'model': self._name})
        etree.SubElement(tutorial_el, 'field', {'name': 'title'}).text = self.title
        if not self.active:
            etree.SubElement(tutorial_el, 'field', {'name': 'active', 'eval': 'False'})
        etree.SubElement(tutorial_el, 'field', {'name': 'sequence'}).text = str(self.sequence)
        if self.group_ids:
            links = ", ".join(f"Command.link(ref('{get_ref(group)}'))" for group in self.group_ids)
            etree.SubElement(tutorial_el, 'field', {'name': 'group_ids', 'eval': f'[{links}]'})
        if self.starting_menu_id:
            etree.SubElement(tutorial_el, 'field', {'name': 'starting_menu_id', 'ref': get_ref(self.starting_menu_id)})
        if self.expand_messages:
            etree.SubElement(tutorial_el, 'field', {'name': 'expand_messages', 'eval': 'True'})
        if self.end_message:
            etree.SubElement(tutorial_el, 'field', {'name': 'end_message'}).text = self.end_message

        for index, step in enumerate(self.step_ids, start=1):
            step_el = etree.SubElement(odoo_el, 'record', {
                'id': f'{tutorial_xmlid}_step_{index}', 'model': 'web_tutorial.step',
            })
            etree.SubElement(step_el, 'field', {'name': 'tutorial_id', 'ref': tutorial_xmlid})
            if step.action_id:
                etree.SubElement(step_el, 'field', {'name': 'action_id', 'ref': get_ref(step.action_id)})
            else:
                etree.SubElement(step_el, 'field', {'name': 'model_id', 'ref': get_ref(step.model_id)})
            if step.view_types:
                etree.SubElement(step_el, 'field', {'name': 'view_types'}).text = step.view_types
            etree.SubElement(step_el, 'field', {'name': 'sequence'}).text = str(index * 10)
            etree.SubElement(step_el, 'field', {'name': 'type'}).text = step.type
            if step.name:
                etree.SubElement(step_el, 'field', {'name': 'name'}).text = step.name
            if step.skippable:
                etree.SubElement(step_el, 'field', {'name': 'skippable', 'eval': 'True'})
            messages.append((etree.SubElement(step_el, 'field', {'name': 'message', 'type': 'html'}), step.message))

        if missing:
            raise UserError(self.env._(
                "The tutorial refers to records without xmlid, defined in no module: %s", ", ".join(missing),
            ))
        etree.indent(odoo_el, space='    ')
        for message_el, message in messages:
            for fragment in html.fragments_fromstring(message or ''):
                if isinstance(fragment, str):
                    message_el.text = fragment
                else:
                    message_el.append(fragment)
        attachment = self.env['ir.attachment'].create({
            'raw': etree.tostring(odoo_el, pretty_print=True, xml_declaration=True, encoding='utf-8'),
            'name': f'{tutorial_xmlid}.xml',
            'mimetype': 'application/xml',
            'res_model': self._name,
            'res_id': self.id,
        })
        return {'type': 'ir.actions.act_url', 'url': f'/web/content/{attachment.id}?download=true'}

    def save_editor_steps(self, steps):
        """ Save the steps of the tutorial editor, in their order: written (or
        created, without id), kept as is when sent with their id alone, the
        others deleted

        :param list steps: dicts with ``key`` (the step in the editor), ``id``
            if saved, and its ``action_id``, ``message``, ``name``,
            ``res_model``, ``skippable``, ``type`` and ``view_types`` (a list)
        :return: the ids of the steps by key
        """
        self.ensure_one()
        self.check_access('write')
        written = [step for step in steps if 'type' in step]
        models = self.env['ir.model'].search([('model', 'in', [step['res_model'] for step in written])])
        model_ids = {model.model: model.id for model in models}
        kept_ids = {step['id'] for step in steps if step.get('id')}
        commands = [Command.delete(step.id) for step in self.step_ids if step.id not in kept_ids]
        for sequence, step in enumerate(steps, 1):
            values = {'sequence': sequence}
            if 'type' in step:
                values.update({
                    'action_id': step['action_id'],
                    'message': step['message'],
                    'model_id': model_ids.get(step['res_model']),
                    'name': step['name'],
                    'skippable': step['skippable'],
                    'type': step['type'],
                    'view_types': ','.join(step['view_types']),
                })
            commands.append(Command.update(step['id'], values) if step.get('id') else Command.create(values))
        self.step_ids = commands
        return dict(zip((step['key'] for step in steps), self.step_ids.sorted('sequence').ids))

    def action_restart(self):
        """ Play the tutorial from scratch for the current user, from its
        starting action """
        self.ensure_one()
        self._check_accessible()
        self._ensure_user_progress().write({
            'done': False, 'done_step_ids': [Command.clear()], 'played_date': fields.Datetime.now(),
        })
        return self._get_start_client_action()

    @api.model
    def start_from_key(self, key, expand_messages=False):
        """ Play the tutorial of the key (from a link with ?tutorial=<key>)
        for the current user: going on from their progress, from scratch once
        finished or skipped; with the tooltips of its steps open for them if
        asked (?expand_messages=1)

        :return: the action starting it in the web client (see
            ``_get_start_client_action``); none if the user can't play it, or
            no tutorial has the key
        """
        if not key or not self.env.user._is_internal():
            return False
        tutorial = self.search([('key', '=', key)], limit=1)
        if not tutorial or not tutorial._is_accessible():
            return False
        progress = tutorial._ensure_user_progress()
        values = {'expand_messages': bool(expand_messages), 'played_date': fields.Datetime.now()}
        if progress.done:
            values.update(done=False, done_step_ids=[Command.clear()])
        progress.write(values)
        return tutorial._get_start_client_action()

    @api.model
    def _load_records(self, data_list, update=False):
        """ Give the tutorials defined in data their xmlid as key, by default """
        for data in data_list:
            if data.get('xml_id'):
                data['values'].setdefault('key', data['xml_id'])
        return super()._load_records(data_list, update)

    @api.model
    def get_running_tutorials(self):
        """ Return the tutorials the current user can play, one per module
        (each of the ones made in the UI, without module): the one they
        started last among the ones they didn't finish; on a trial database,
        all the modules' ones they didn't finish, started or not, the first
        by sequence for a module without a started one """
        if not self._can_run():
            return []
        tutorials = []
        running_modules = set()
        progresses = self._get_user_progresses()
        progress_by_tutorial = {progress.tutorial_id.id: progress for progress in progresses}
        candidates = self._get_started_tutorials(progresses)
        if self.env['ir.config_parameter'].sudo().get_str('database.expiration_reason') == 'trial':
            finished_tutorials = progresses.filtered('done').tutorial_id
            candidates |= self.search([('id', 'not in', finished_tutorials.ids)])
        tutorial_modules = candidates._get_modules()
        for tutorial in candidates:
            module = tutorial_modules[tutorial.id]
            if module in running_modules or not tutorial._is_accessible():
                continue
            tutorials.append(tutorial._get_tutorial_data(progress_by_tutorial.get(tutorial.id, progresses.browse())))
            if module:
                running_modules.add(module)
        return tutorials

    def mark_done(self):
        """ End the tutorials the current user can play: finished or skipped """
        if self.env.user._is_internal():
            for tutorial in self.filtered(lambda tutorial: tutorial._is_accessible()):
                tutorial._ensure_user_progress().done = True

    def mark_steps_done(self, step_ids):
        """ Mark the steps of the tutorial as done by the current user

        :param step_ids: the ids of steps of the tutorial
        """
        self.ensure_one()
        if self.env.user._is_internal() and self._is_accessible() and (steps := self._get_steps(step_ids)):
            self._ensure_user_progress().done_step_ids = [Command.link(step.id) for step in steps]

    def mark_steps_undone(self, step_ids):
        """ Mark the steps of the tutorial as not done by the current user

        :param step_ids: the ids of steps of the tutorial
        """
        self.ensure_one()
        if self.env.user._is_internal() and self._is_accessible() and (steps := self._get_steps(step_ids)):
            self._ensure_user_progress().done_step_ids = [Command.unlink(step.id) for step in steps]

    def _can_run(self):
        """ Whether tutorials run for the current user, never during the tests
        (not to interfere with their tours) """
        user = self.env.user
        return bool(user and user._is_internal() and not modules.module.current_test)

    def _check_accessible(self):
        """ Raise if the current user can't play the tutorial """
        if not self._is_accessible():
            raise AccessError(self.env._("You can't play the tutorial “%s”.", self.title))

    def _ensure_user_progress(self):
        """ The progress of the current user in the tutorial, created if they
        have none yet """
        self.ensure_one()
        return self._get_user_progress() or self.env['web_tutorial.progress'].create({
            'tutorial_id': self.id, 'user_id': self.env.user.id,
        })

    def _get_modules(self):
        """ Return the module of each tutorial by id, from its external id
        (an empty string if none) """
        return {tutorial_id: xmlid.partition('.')[0] for tutorial_id, xmlid in self.get_external_id().items()}

    def _get_start_client_action(self):
        """ The action starting the tutorial in the web client, without
        reloading it: running the tutorials of the current user (among which
        it is), then opening its starting action in the app of its menu """
        return {
            'type': 'ir.actions.client',
            'tag': 'web_tutorial.start',
            'params': {**self._get_starting_view(), 'running_tutorials': self.get_running_tutorials()},
        }

    @api.model
    def _get_started_tutorials(self, progresses):
        """ The tutorials the current user started and didn't finish, from the
        last started, but the archived ones

        :param progresses: the progresses of the user (see
            ``_get_user_progresses``)
        """
        started_progresses = progresses.filtered(lambda progress: progress.played_date and not progress.done)
        started_tutorials = started_progresses.sorted('played_date', reverse=True).tutorial_id
        return started_tutorials.filtered('active')

    def _get_starting_view(self):
        """ Return where the tutorial starts in the web client: its starting
        action, and the menu opening it (to open it in the app of the menu),
        its starting menu if any; none without starting action. The app is
        given too, the menu being hidden to the users without its groups """
        action = self._get_starting_action()
        menu = self.starting_menu_id or (
            action and self.env['ir.ui.menu'].search([('action', '=', f'{action._name},{action.id}')], limit=1)
        )
        return {
            'action_id': action.id,
            'app_id': int(menu.sudo().parent_path.split('/')[0]) if menu else False,
            'menu_id': menu.id if menu else False,
        }

    def _get_starting_action(self):
        """ The action the tutorial starts from: the one of its starting menu,
        the one of its first step without """
        self.ensure_one()
        return self.starting_action_id

    def _get_steps(self, step_ids):
        """ The steps of the tutorial among the ids sent by the client """
        self.ensure_one()
        if not isinstance(step_ids, list):
            return self.env['web_tutorial.step']
        return self.step_ids.filtered(lambda step: step.id in step_ids)

    def _get_tutorial_data(self, progress):
        """ Return the tutorial for the client, which must be accessible to
        the current user, with its steps and their progress in it (if any)
        """
        self.ensure_one()
        archs = {}
        return {
            'done_steps': progress.done_step_ids.ids,
            'end_message': self.end_message,
            'expand_messages': self.expand_messages,
            'id': self.id,
            'steps': [step._get_step_data(archs) for step in self.step_ids],
            'title': self.title,
            'user_expand_messages': progress.expand_messages,
        }

    def _get_user_progress(self):
        """ The progress of the current user in the tutorial, if any """
        self.ensure_one()
        return self.env['web_tutorial.progress'].search([
            ('tutorial_id', '=', self.id), ('user_id', '=', self.env.user.id),
        ])

    @api.model
    def _get_user_progresses(self):
        """ The progress of the current user in each tutorial they started """
        return self.env['web_tutorial.progress'].search([('user_id', '=', self.env.user.id)])

    def _is_accessible(self):
        """ Whether the current user can play the tutorial: it isn't archived,
        they are in its groups, if any, and can open its starting action (its
        groups, if any, and reading its model) """
        self.ensure_one()
        if not self.active or (self.group_ids and not self.group_ids & self.env.user.all_group_ids):
            return False
        action = self._get_starting_action().sudo()
        if not action:
            return False
        if action.group_ids and not action.group_ids & self.env.user.all_group_ids:
            return False
        return action.res_model in self.env and self.env[action.res_model].has_access('read')
