# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging
from ast import literal_eval

from odoo import _, api, fields, models, tools
from odoo.exceptions import ValidationError, UserError
from odoo.fields import Command, Domain
from odoo.tools import BinaryBytes, SQL, email_normalize, unique
from odoo.tools.safe_eval import safe_eval, time

_logger = logging.getLogger(__name__)


class MailTemplate(models.Model):
    "Templates for sending email"
    _name = 'mail.template'
    _inherit = ['mail.render.mixin', 'template.reset.mixin']
    _description = 'Email Template'
    _order = 'user_id, name, id'

    _unrestricted_rendering = True

    @api.model
    def default_get(self, fields):
        res = super(MailTemplate, self).default_get(fields)
        if res.get('model'):
            res['model_id'] = self.env['ir.model']._get(res.pop('model')).id
        return res

    def _get_non_abstract_models_domain(self):
        registry = self.env.registry
        abstract_models = [model for model in registry if registry[model]._abstract]
        return [('model', 'not in', abstract_models)]

    # description
    name = fields.Char('Name', translate=True)
    description = fields.Text(
        'Template Description', translate=True,
        help="This field is used for internal description of the template's usage.")
    active = fields.Boolean(default=True)
    template_category = fields.Selection(
        [('base_template', 'Base Template'),
         ('hidden_template', 'Hidden Template'),
         ('custom_template', 'Custom Template')],
         compute="_compute_template_category", search="_search_template_category")
    model_id = fields.Many2one('ir.model', 'Applies to', ondelete='cascade', domain=_get_non_abstract_models_domain)
    model = fields.Char('Related Document Model', related='model_id.model', index=True, store=True, readonly=True)
    subject = fields.Char('Subject', translate=True, prefetch=True, help="Subject (placeholders may be used here)")
    email_from = fields.Char('Send From',
                             help="Sender address (placeholders may be used here). If not set, the sender is "
                                  "the user sending the email, or the record responsible (then its company) "
                                  "when sent automatically (e.g. scheduled actions, website). Use "
                                  "{{ user.email_formatted }} to always send as the current user.")
    user_id = fields.Many2one('res.users', string='Owner', ui_domain="[('share', '=', False)]")
    # recipients
    use_default_to = fields.Boolean(
        'Default Recipients',
        default=True,
        help="Default recipients of the record:\n"
             "- partner (using id on a partner or the partner_id field) OR\n"
             "- email (using email_from or email field)")
    email_to = fields.Char('To (Emails)', help="Comma-separated recipient addresses (placeholders may be used here)")
    partner_to = fields.Char('To (Partners)',
                             help="Comma-separated ids of recipient To partners (placeholders may be used here)")
    email_cc = fields.Char('Cc', help="Carbon copy recipients (placeholders may be used here)")
    partner_cc = fields.Char('Cc (Partners)',
                             help="Comma-separated ids of recipient Cc partners (placeholders may be used here)")
    reply_to = fields.Char('Reply To Address')
    # content
    body_html = fields.Html(
        'Body', render_engine='qweb', render_options={'post_process': True},
        prefetch=True, translate=True, sanitize='email_outgoing',
    )
    attachment_ids = fields.Many2many(
        'ir.attachment', 'email_template_attachment_rel',
        'email_template_id', 'attachment_id',
        string='Attachments',
        bypass_search_access=True,
    )
    report_template_ids = fields.Many2many(
        'ir.actions.report', relation='mail_template_ir_actions_report_rel',
        column1='mail_template_id',
        column2='ir_actions_report_id',
        string='Dynamic Reports',
        ui_domain="[('model', '=', model)]")
    email_layout_xmlid = fields.Char('Email Notification Layout', copy=False)
    email_layout_force_header = fields.Boolean('Force Header', default=False,
        help="If checked, the header will be always shown in the email body when this template is used with"
        "notification layout.")
    email_layout_force_footer = fields.Boolean('Force Footer', default=False,
        help="If checked, the footer will be always shown in the email body when this template is used with"
        "notification layout.")
    # options
    mail_server_id = fields.Many2one('ir.mail_server', 'Outgoing Mail Server', readonly=False, index='btree_not_null',
                                     help="Optional preferred server for outgoing mails. If not set, the highest "
                                          "priority one will be used.")
    scheduled_date = fields.Char('Scheduled Date', help="If set, the queue manager will send the email after the date. If not set, the email will be send as soon as possible. You can use dynamic expression.")
    auto_delete = fields.Boolean(
        'Auto Delete', default=True,
        help="This option permanently removes any track of email after it's been sent, including from the Technical menu in the Settings, in order to preserve storage space of your Odoo database.")
    # contextual action
    ref_ir_act_window = fields.Many2one('ir.actions.act_window', 'Sidebar action', readonly=True, copy=False,
                                        help="Sidebar action to make this template available on records "
                                             "of the related document model")

    # access
    can_write = fields.Boolean(compute='_compute_can_write',
                               help='The current user can edit the template.')
    is_template_editor = fields.Boolean(compute="_compute_is_template_editor")

    # view display
    has_dynamic_reports = fields.Boolean(compute='_compute_has_dynamic_reports')
    has_mail_server = fields.Boolean(compute='_compute_has_mail_server')

    @api.depends('model')
    def _compute_has_dynamic_reports(self):
        number_of_dynamic_reports_per_model = dict(
            self.env['ir.actions.report'].sudo()._read_group(
                domain=[('model', 'in', self.mapped('model'))],
                groupby=['model'],
                aggregates=['id:count'],
                having=[('__count', '>', 0)]))
        for template in self:
            template.has_dynamic_reports = template.model in number_of_dynamic_reports_per_model

    def _compute_has_mail_server(self):
        has_mail_server = bool(self.env['ir.mail_server'].sudo().search([], limit=1))
        for template in self:
            template.has_mail_server = has_mail_server

    # Overrides of mail.render.mixin
    @api.depends('model')
    def _compute_render_model(self):
        for template in self:
            template.render_model = template.model

    @api.depends_context('uid')
    def _compute_can_write(self):
        writable_templates = self._filtered_access('write')
        for template in self:
            template.can_write = template in writable_templates

    @api.depends_context('uid')
    def _compute_is_template_editor(self):
        self.is_template_editor = self.env.user.has_group('mail.group_mail_template_editor')

    @api.depends('active', 'description')
    def _compute_template_category(self):
        """ Base templates (or master templates) are active templates having
        a description and an XML ID. User defined templates (no xml id),
        templates without description or archived templates are not
        base templates anymore. """
        deactivated = self.filtered(lambda template: not template.active)
        if deactivated:
            deactivated.template_category = 'hidden_template'
        remaining = self - deactivated
        if remaining:
            templates_with_xmlid = {
                id_
                for id_, xids in remaining._get_external_ids().items()
                if any(not xid.startswith('__export__.') for xid in xids)
            }
            for template in remaining:
                if template.id in templates_with_xmlid and template.description:
                    template.template_category = 'base_template'
                elif template.id in templates_with_xmlid:
                    template.template_category = 'hidden_template'
                else:
                    template.template_category = 'custom_template'

    @api.model
    def _search_template_category(self, operator, value):
        if operator != 'in':
            return NotImplemented

        templates_with_xmlid = self.env['ir.model.data'].sudo()._search([
            ('model', '=', 'mail.template'),
            ('module', '!=', '__export__'),
        ]).subselect(SQL('res_id'))

        domain = Domain.FALSE

        if 'hidden_template' in value:
            domain |= Domain(['|', ('active', '=', False), '&', ('description', '=', False), ('id', 'in', templates_with_xmlid)])

        if 'base_template' in value:
            domain |= Domain([('active', '=', True), ('description', '!=', False), ('id', 'in', templates_with_xmlid)])

        if 'custom_template' in value:
            domain |= Domain([('active', '=', True), ('id', 'not in', templates_with_xmlid)])

        return domain

    @api.onchange("model")
    def _onchange_model(self):
        for template in self.filtered("model"):
            target = self.env[template.model]
            if hasattr(target, "_mail_template_default_values"):
                upd_values = target._mail_template_default_values()
                template.update(upd_values)

    # ------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------

    def _fix_attachment_ownership(self):
        for record in self:
            record.attachment_ids.write({'res_model': record._name, 'res_id': record.id})
        return self

    def _check_abstract_models(self, vals_list):
        model_names = self.sudo().env['ir.model'].browse(filter(None, (
            vals.get('model_id') for vals in vals_list
        ))).mapped('model')
        for model in model_names:
            if self.env[model]._abstract:
                raise ValidationError(_('You may not define a template on an abstract model: %s', model))

    def _check_can_be_rendered(self, fnames=None, render_options=None):
        dynamic_fnames = self._get_dynamic_field_names()

        for template in self:
            model = template.sudo().model_id.model
            if not model:
                return
            record = template.env[model].search([], limit=1)
            if not record:
                return

            fnames = fnames & dynamic_fnames if fnames else dynamic_fnames
            for fname in fnames:
                try:
                    template._render_field(fname, record.ids, options=render_options)
                except Exception as e:
                    _logger.exception("Error while checking if template can be rendered for field %s", fname)

                    error_details = str(e)

                    raise ValidationError(
                        _("Oops! We couldn't save your template due to an issue.\n\n"
                          "Error: %(error_details)s\n\n"
                          "Correct it and try again.",
                        error_details=error_details)
                    ) from e

    def _get_dynamic_field_names(self):
        return {
            'body_html',
            'email_cc',
            'email_from',
            'email_to',
            'lang',
            'partner_cc',
            'partner_to',
            'reply_to',
            'scheduled_date',
            'subject',
        }

    @api.model_create_multi
    def create(self, vals_list):
        self._check_abstract_models(vals_list)
        records = super().create(vals_list)
        records._check_can_be_rendered(fnames=None)
        records._fix_attachment_ownership()
        return records

    def write(self, vals):
        self._check_abstract_models([vals])
        super().write(vals)
        self._check_can_be_rendered(fnames=vals.keys() if {'model', 'model_id'}.isdisjoint(vals.keys()) else None)
        self._fix_attachment_ownership()
        return True

    def copy(self, default=None):
        default = default or {}
        copy_attachments = 'attachment_ids' not in default
        if copy_attachments:
            default['attachment_ids'] = False
        copies = super().copy(default=default)

        if copy_attachments:
            for copy, original in zip(copies, self):
                # copy attachments, to avoid ownership / ACLs issue
                # anyway filestore should keep a single reference to content
                if original.attachment_ids:
                    copy.write({
                        'attachment_ids': [
                            (4, att_copy.id) for att_copy in (
                                attachment.copy(default={'res_id': copy.id, 'res_model': original._name}) for attachment in original.attachment_ids
                            )
                        ]
                    })
        return copies

    @api.ondelete(at_uninstall=True)
    def unlink_action(self):
        self.ref_ir_act_window.unlink()

    def create_action(self):
        ActWindow = self.env['ir.actions.act_window']
        view = self.env.ref('mail.email_compose_message_wizard_form')
        for template in self:
            context = {
                'default_composition_mode': 'mass_mail',
                'default_model': template.model,
                'default_template_id' : template.id,
            }
            button_name = _('Send Mail (%s)', template.name)
            action = ActWindow.create({
                'name': button_name,
                'type': 'ir.actions.act_window',
                'res_model': 'mail.compose.message',
                'context': repr(context),
                'view_mode': 'form,list',
                'view_id': view.id,
                'target': 'new',
                'binding_model_id': template.model_id.id,
            })
            template.write({'ref_ir_act_window': action.id})

        return True

    def action_open_mail_preview(self):
        action = self.env.ref('mail.mail_template_preview_action')._get_action_dict()
        action.update({'name': _('Template Preview: "%(template_name)s"', template_name=self.name)})
        return action

    # ------------------------------------------------------------
    # MESSAGE/EMAIL VALUES GENERATION
    # ------------------------------------------------------------

    def _generate_template_attachments(self, res_ids, render_fields,
                                       render_results=None):
        """ Render attachments of template 'self', returning values for records
        given by 'res_ids'. Note that ``report_template_ids`` returns values for
        'attachments', as we have a list of tuple (report_name, binary value)
        for those reports. It is considered as being the job of callers to
        transform those attachments into valid ``ir.attachment`` records.

        :param list res_ids: list of record IDs on which template is rendered;
        :param list render_fields: list of fields to render on template which
          are specific to attachments, e.g. attachment_ids or report_template_ids;
        :param dict render_results: res_ids-based dictionary of render values.
          For each res_id, a dict of values based on render_fields is given

        :return: updated (or new) render_results;
        """
        self.ensure_one()
        if render_results is None:
            render_results = {}

        # remove empty res_ids
        res_ids = list(filter(None, res_ids))

        for res_id in res_ids:
            values = render_results.setdefault(res_id, {})

            # link template attachments directly
            if 'attachment_ids' in render_fields:
                values['attachment_ids'] = self.attachment_ids.ids

            # generate attachments (reports)
            if 'report_template_ids' in render_fields and self.report_template_ids:
                for report in self.report_template_ids:
                    # generate content
                    if report.report_type == 'qweb-html' or report.report_type.startswith('qweb-pdf'):
                        report_content, report_format = self.env['ir.actions.report']._render_qweb_pdf(report, [res_id])
                    else:
                        render_res = self.env['ir.actions.report']._render(report, [res_id])
                        if not render_res:
                            raise UserError(_('Unsupported report type %s found.', report.report_type))
                        report_content, report_format = render_res
                    report_content = BinaryBytes(report_content)
                    # generate name
                    if report.print_report_name:
                        report_name = safe_eval(
                            report.print_report_name,
                            {
                                'object': self.env[self.model].browse(res_id),
                                'time': time,
                            }
                        )
                    else:
                        report_name = _('Report')
                    extension = "." + report_format
                    if not report_name.endswith(extension):
                        report_name += extension
                    values.setdefault('attachments', []).append((report_name, report_content))
            elif 'report_template_ids' in render_fields:
                values['attachments'] = []

        # hook for attachments-specific computation, used currently only for accounting
        if hasattr(self.env[self.model], '_process_attachments_for_template_post'):
            records_attachments = self.env[self.model].browse(res_ids)._process_attachments_for_template_post(self)
            for res_id, additional_attachments in records_attachments.items():
                if not additional_attachments:
                    continue
                if additional_attachments.get('attachment_ids'):
                    render_results[res_id].setdefault('attachment_ids', []).extend(additional_attachments['attachment_ids'])
                if additional_attachments.get('attachments'):
                    render_results[res_id].setdefault('attachments', []).extend(additional_attachments['attachments'])

        return render_results

    def _generate_template_recipients(self, res_ids, render_fields,
                                      allow_suggested=False,
                                      find_or_create_partners=False,
                                      render_results=None):
        """ Render recipients of the template 'self', returning values for records
        given by 'res_ids'. Default values can be generated instead of the template
        values if requested by template (see 'use_default_to' field). Email fields
        ('email_cc', 'email_to') are transformed into partners if requested
        (finding or creating partners). 'partner_to' and 'partner_cc' fields are
        respectively transformed into 'partner_ids' and 'partner_cc_ids' field.

        Note: for performance reason, information from records are transferred to
        created partners no matter the company. For example, if we have a record of
        company A and one of B with the same email and no related partner, a partner
        will be created with company A or B but populated with information from the 2
        records. So some info might be leaked from one company to the other through
        the partner.

        :param list res_ids: list of record IDs on which template is rendered;
        :param list render_fields: list of fields to render on template which
          are specific to recipients, e.g. email_cc, email_to, partner_cc, partner_to);
        :param boolean allow_suggested: when computing default recipients,
          include suggested recipients in addition to minimal defaults;
        :param boolean find_or_create_partners: transform emails into partners
          (calling ``find_or_create`` on partner model);
        :param dict render_results: res_ids-based dictionary of render values.
          For each res_id, a dict of values based on render_fields is given;

        :return: updated (or new) render_results. It holds 'partner_ids' and 'partner_cc_ids' keys
          holding partners given by ``_message_get_default_recipients`` and/or
          generated based on 'partner_to' and 'partner_cc'. If ``find_or_create_partners`` is
          False emails are present, otherwise they are included as partners
          contained in ``partner_ids`` and ``partner_cc_ids``.
        """
        self.ensure_one()
        if render_results is None:
            render_results = {}
        res_ids = list(filter(None, res_ids))
        Model = self.env[self.model].with_prefetch(res_ids)

        # if using default recipients -> ``_message_get_default_recipients`` gives
        # values for email_to, email_cc and partner_ids; if using suggested recipients
        # -> ``_message_get_suggested_recipients_batch`` gives a list of potential
        # recipients (TODO: decide which API to keep)
        if self.use_default_to and self.model:
            if allow_suggested:
                suggested_recipients = Model.browse(res_ids)._message_get_suggested_recipients_batch(
                    reply_discussion=True, no_create=not find_or_create_partners,
                )
                for res_id, suggested_list in suggested_recipients.items():
                    for (recipient_type, field_partner, field_email) in (('to', 'partner_ids', 'email_to'),
                                                                         ('cc', 'partner_cc_ids', 'email_cc')):
                        pids = [r['partner_id'] for r in suggested_list if r['partner_id']
                                if r['recipient_type'] == recipient_type]
                        email_lst = [
                            tools.mail.formataddr(
                                (r['name'] or '', r['email'] or '')
                            ) for r in suggested_list if not r['partner_id'] and r['recipient_type'] == recipient_type
                        ]
                        render_results.setdefault(res_id, {})
                        render_results[res_id][field_partner] = pids
                        render_results[res_id][field_email] = ', '.join(email_lst)
            else:
                default_recipients = Model.browse(res_ids)._message_get_default_recipients()
                for res_id, recipients in default_recipients.items():
                    render_results.setdefault(res_id, {}).update(recipients)
        # render fields dynamically which generates recipients
        else:
            for field in set(render_fields) & {'email_cc', 'email_to', 'partner_to', 'partner_cc'}:
                generated_field_values = self._render_field(field, res_ids)
                for res_id in res_ids:
                    render_results.setdefault(res_id, {})[field] = generated_field_values[res_id]

        # create partners from emails if asked to
        if find_or_create_partners:
            email_to_res_ids = {}
            records_emails = {}
            emails_cc_by_res_id = {}
            for record in Model.browse(res_ids):
                record_values = render_results.setdefault(record.id, {})
                record_email_cc_lst = tools.email_split(record_values.pop('email_cc', ''))
                record_email_all_lst = tools.email_split(record_values.pop('email_to', '')) + record_email_cc_lst
                records_emails[record] = record_email_all_lst
                for mail in record_email_all_lst:
                    email_to_res_ids.setdefault(mail, []).append(record.id)
                emails_cc_by_res_id[record.id] = [email_normalize(e) for e in record_email_cc_lst]

            if hasattr(Model, '_partner_find_from_emails'):
                records_partners = Model.browse(res_ids)._partner_find_from_emails(records_emails)
            else:
                records_partners = self.env['mail.thread']._partner_find_from_emails(records_emails)
            all_partner = list(unique(pid for p in records_partners.values() for pid in p.ids))
            partner_by_email = {p.email_normalized: p for p in self.env['res.partner'].browse(all_partner)}
            for res_id, partners in records_partners.items():
                record_email_cc_lst = emails_cc_by_res_id[res_id]
                partners_cc_ids = [partner.id
                                   for email in record_email_cc_lst
                                   if (partner := partner_by_email.get(email)) in partners]
                render_results[res_id].setdefault('partner_cc_ids', []).extend(partners_cc_ids)
                partners_cc_ids_set = set(partners_cc_ids)
                render_results[res_id].setdefault('partner_ids', []).extend(
                    [partner.id for partner in partners if partner.id not in partners_cc_ids_set])

        # update 'partner_to' and 'partner_cc' rendered values to 'partner_ids' and 'partner_cc_ids'
        all_partner = {
            pid
            for record_values in render_results.values()
            for field in ('partner_to', 'partner_cc')
            for pid in self._parse_partner_list_ids(record_values.get(field, ''))
        }
        existing_pids = set()
        if all_partner:
            existing_pids = set(self.env['res.partner'].sudo().browse(list(all_partner)).exists().ids)
        for record_values in render_results.values():
            for src, dst in [('partner_to', 'partner_ids'), ('partner_cc', 'partner_cc_ids')]:
                partner = record_values.pop(src, '')
                if partner:
                    tpl_partner_ids = set(self._parse_partner_list_ids(partner)) & existing_pids
                    record_values.setdefault(dst, []).extend(tpl_partner_ids)

        return render_results

    def _generate_template_scheduled_date(self, res_ids, render_results=None):
        """ Render scheduled date based on template 'self'. Specific parsing is
        done to ensure value matches ORM expected value: UTC but without
        timezone set in value.

        :param list res_ids: list of record IDs on which template is rendered;
        :param dict render_results: res_ids-based dictionary of render values.
          For each res_id, a dict of values based on render_fields is given;

        :return: updated (or new) render_results;
        """
        self.ensure_one()
        if render_results is None:
            render_results = {}

        scheduled_dates = self._render_field('scheduled_date', res_ids)
        for res_id in res_ids:
            scheduled_date = self._process_scheduled_date(scheduled_dates.get(res_id))
            render_results.setdefault(res_id, {})['scheduled_date'] = scheduled_date

        return render_results

    def _generate_template_static_values(self, res_ids, render_fields, render_results=None):
        """ Return values based on template 'self'. Those are not rendered nor
        dynamic, just static values used for configuration of emails.

        :param list res_ids: list of record IDs on which template is rendered;
        :param list render_fields: list of fields to render, currently limited
          to a subset (i.e. auto_delete, mail_server_id, model, res_id);
        :param dict render_results: res_ids-based dictionary of render values.
          For each res_id, a dict of values based on render_fields is given;

        :return: updated (or new) render_results;
        """
        self.ensure_one()
        if render_results is None:
            render_results = {}

        for res_id in res_ids:
            values = render_results.setdefault(res_id, {})

            # technical settings
            if 'auto_delete' in render_fields:
                values['auto_delete'] = self.auto_delete
            if 'email_layout_xmlid' in render_fields:
                values['email_layout_xmlid'] = self.email_layout_xmlid
            if 'mail_server_id' in render_fields:
                values['mail_server_id'] = self.mail_server_id.id
            if 'model' in render_fields:
                values['model'] = self.model
            if 'res_id' in render_fields:
                values['res_id'] = res_id or False

        return render_results

    def _generate_template(self, res_ids, render_fields,
                           recipients_allow_suggested=False,
                           find_or_create_partners=False):
        """ Render values from template 'self' on records given by 'res_ids'.
        Those values are generally used to create a mail.mail or a mail.message.
        Model of records is the one defined on template.

        :param list res_ids: list of record IDs on which template is rendered;
        :param list render_fields: list of fields to render on template;

        # recipients generation

        :param boolean recipients_allow_suggested: when computing default
          recipients, include suggested recipients in addition to minimal
          defaults;
        :param boolean find_or_create_partners: transform emails into partners
          (see ``_generate_template_recipients``);

        :returns: a dict of (res_ids, values) where values contains all rendered
          fields asked in ``render_fields``. Asking for attachments adds an
          'attachments' key using the format [(report_name, data)] where data
          is a binary value. Asking for recipients adds a 'partner_ids' key.
          Note that 2many fields contain a list of IDs, not commands.
        """
        self.ensure_one()
        render_fields_set = set(render_fields)
        fields_specific = {
            'attachment_ids',  # attachments
            'email_cc',  # recipients
            'email_to',  # recipients
            'partner_to',  # recipients
            'partner_cc',  # recipients
            'report_template_ids',  # attachments
            'scheduled_date',  # specific
            # not rendered (static)
            'auto_delete',
            'email_layout_xmlid',
            'mail_server_id',
            'model',
            'res_id',
        }

        render_results = {}
        for (template, template_res_ids) in self._classify_per_lang(res_ids).values():
            # render fields not rendered by sub methods
            fields_torender = {
                field for field in render_fields_set
                if field not in fields_specific
            }
            for field in fields_torender:
                generated_field_values = template._render_field(
                    field, template_res_ids
                )
                for res_id, field_value in generated_field_values.items():
                    render_results.setdefault(res_id, {})[field] = field_value

            # render recipients
            if render_fields_set & {'email_cc', 'email_to', 'partner_to', 'partner_cc'}:
                template._generate_template_recipients(
                    template_res_ids, render_fields_set,
                    render_results=render_results,
                    allow_suggested=recipients_allow_suggested,
                    find_or_create_partners=find_or_create_partners
                )

            # render scheduled_date
            if 'scheduled_date' in render_fields_set:
                template._generate_template_scheduled_date(
                    template_res_ids,
                    render_results=render_results
            )

            # add values static for all res_ids
            template._generate_template_static_values(
                template_res_ids,
                render_fields_set,
                render_results=render_results
            )

            # generate attachments if requested
            if render_fields_set & {'attachment_ids', 'report_template_ids'}:
                template._generate_template_attachments(
                    template_res_ids,
                    render_fields_set,
                    render_results=render_results
                )

        return render_results

    @classmethod
    def _parse_partner_list_ids(cls, partner_list_ids):
        try:
            partner_list_ids = literal_eval(partner_list_ids or '[]')
        except (ValueError, SyntaxError):
            partner_list_ids = partner_list_ids.split(',')
        if not isinstance(partner_list_ids, (list, tuple)):
            partner_list_ids = [partner_list_ids]

        def to_id(v):
            if isinstance(v, str):
                v = v.strip()
            if not v:
                return None
            try:
                return int(v)
            except ValueError:
                return None
        return [pid for pto in partner_list_ids if (pid := to_id(pto))]

    # ------------------------------------------------------------
    # EMAIL
    # ------------------------------------------------------------

    def _send_check_access(self, res_ids):
        records = self.env[self.model].browse(res_ids)
        records.check_access('read')

    def send_mail(self, res_id, force_send=False, raise_exception=False, email_values=None,
                  email_layout_xmlid=False):
        """ Generates a new mail.mail. Template is rendered on record given by
        res_id and model coming from template.

        :param int res_id: id of the record to render the template (may be ``False`` if no record)
        :param bool force_send: send email immediately; otherwise use the mail
            queue (recommended);
        :param dict email_values: update generated mail with those values to further
            customize the mail;
        :param str email_layout_xmlid: optional notification layout to encapsulate the
            generated email;
        :returns: id of the mail.mail that was created """

        # Grant access to send_mail only if access to related document
        self.ensure_one()
        return self.send_mail_batch(
            [res_id],
            force_send=force_send,
            raise_exception=raise_exception,
            email_values=email_values,
            email_layout_xmlid=email_layout_xmlid
        )[0].id  # TDE CLEANME: return mail + api.returns ?

    def send_mail_batch(self, res_ids, force_send=False, raise_exception=False, email_values=None,
                  email_layout_xmlid=False):
        """ Generates new mail.mails. Batch version of 'send_mail'.'

        :param list res_ids: IDs of modelrecords on which template will be rendered

        :returns: newly created mail.mail
        """
        # Grant access to send_mail only if access to related document
        self.ensure_one()
        self._send_check_access([res_id for res_id in res_ids if res_id])
        email_values = self._prepare_custom_email_values(email_values)
        sending_email_layout_xmlid = email_layout_xmlid or self.email_layout_xmlid

        mails_sudo = self.env['mail.mail'].sudo()
        batch_size = self.env['ir.config_parameter'].sudo().get_int('mail.batch_size') or 50  # be sure to not have 0, as otherwise no iteration is done
        RecordModel = self.env[self.model].with_prefetch(res_ids)
        record_ir_model = self.env['ir.model']._get(self.model)

        for res_ids_chunk in tools.split_every(batch_size, res_ids):
            res_ids_values = self._generate_template(
                res_ids_chunk,
                ('attachment_ids',
                 'auto_delete',
                 'body_html',
                 'email_cc',
                 'email_from',
                 'email_to',
                 'mail_server_id',
                 'model',
                 'partner_to',
                 'partner_cc',
                 'reply_to',
                 'report_template_ids',
                 'res_id',
                 'scheduled_date',
                 'subject',
                )
            )
            values_list = [res_ids_values[res_id] for res_id in res_ids_chunk]

            # get record in batch to use the prefetch
            prefetch_ids = [res_id for res_id in res_ids_chunk if res_id]  # avoid browsing False
            records = RecordModel.browse(prefetch_ids)
            attachments_list = []

            # lang and company is used for rendering layout
            res_ids_langs, res_ids_companies = {}, {}
            if sending_email_layout_xmlid:
                if self.lang:
                    res_ids_langs = self._render_lang(res_ids_chunk)
                res_ids_companies = records._mail_get_companies(default=self.env.company)

            for res_id in res_ids_chunk:
                # special case: use empty record when res_id is False
                record = RecordModel.browse(res_id).with_prefetch(prefetch_ids)
                values = res_ids_values[record.id]
                values['recipient_ids'] = [(4, pid) for pid in (values.get('partner_ids') or [])]
                values['recipient_cc_ids'] = [(4, pid) for pid in (values.get('partner_cc_ids') or [])]
                values['attachment_ids'] = [(4, aid) for aid in (values.get('attachment_ids') or [])]
                values.update(email_values)

                # delegate attachments after creation due to ACL check
                attachments_list.append(values.pop('attachments', []))

                # void email_from: fallback on record default author (current
                # user, or record responsible for automated sending)
                if 'email_from' in values and not values.get('email_from'):
                    values.pop('email_from')
                    if record and 'author_id' not in values:
                        author = record._mail_get_default_author()[record.id]
                        values.update(author_id=author.id, email_from=author.email_formatted)

                # encapsulate body
                if not sending_email_layout_xmlid:
                    values['body'] = values['body_html']
                    continue

                lang = res_ids_langs.get(record.id) or self.env.lang
                company = res_ids_companies.get(record.id) or self.env.company
                model_lang = record_ir_model.with_context(lang=lang)
                self_lang = self.with_context(lang=lang)
                record_lang = record.with_context(lang=lang)

                values['body_html'] = self_lang._render_encapsulate(
                    sending_email_layout_xmlid,
                    values['body_html'],
                    add_context={
                        'company': company,
                        'model_description': model_lang.display_name,
                    },
                    context_record=record_lang,
                )
                values['body'] = values['body_html']

            mails = self.env['mail.mail'].sudo().create(values_list)

            # manage attachments
            for mail, attachments in zip(mails, attachments_list):
                if attachments:
                    attachments_values = [
                        (0, 0, {
                            'name': name,
                            'raw': content,
                            'type': 'binary',
                            'res_model': 'mail.message',
                            'res_id': mail.mail_message_id.id,
                        })
                        for (name, content) in attachments
                    ]
                    mail.with_context(default_type=None).write({'attachment_ids': attachments_values})

            mails_sudo += mails

        if force_send:
            mails_sudo.send(raise_exception=raise_exception)
        return mails_sudo

    def _prepare_custom_email_values(self, email_values):
        """Prepare the custom values for `mail.mail`."""
        mail_fields = self.env['mail.mail']._fields
        email_values = dict(email_values or {})
        # linking existing one2many records would steal them from their current parent
        invalid_keys = {
            key for key, value in email_values.items()
            if (value and key == 'model' and 'res_id' not in email_values)
            or (key in mail_fields and mail_fields[key].type == 'one2many')
        }
        if invalid_keys:
            _logger.warning("Removed invalid email values: %s", invalid_keys)
        for key in invalid_keys:
            del email_values[key]
        message_id = email_values.get('mail_message_id')
        if message_id:
            message = self.env['mail.message'].browse(message_id).exists()
            if not message or not message.has_access('write'):
                _logger.warning("Removed email values mail_message_id: no write access on %s", message_id)
                del email_values['mail_message_id']
        res_id = email_values.get('res_id')
        if res_id and not self._has_post_access(email_values.get('model') or self.model, res_id):
            _logger.warning("Removed email values model and res_id: no post access on %s", res_id)
            email_values.pop('model', None)
            del email_values['res_id']
        # check many2many fields
        for fname, commands in email_values.items():
            field = mail_fields.get(fname)
            if not field or field.type != 'many2many':
                continue
            if isinstance(commands, models.BaseModel):
                commands = commands.ids
            command_ids = []
            replace = False  # CLEAR / SET replace the current records (e.g. of an existing mail_message_id)
            for command in commands or ():
                if isinstance(command, int):
                    command_ids.append(command)
                elif command[0] == Command.LINK:
                    command_ids.append(command[1])
                elif command[0] == Command.CLEAR:
                    command_ids = []
                    replace = True
                elif command[0] == Command.SET:
                    command_ids = list(command[2])
                    replace = True
                elif field.comodel_name == 'ir.attachment' and command[0] == Command.CREATE:
                    command_ids.append(self.env['ir.attachment'].create(command[2]).id)
                else:
                    _logger.warning("Removed invalid command %s from email values %s", command[0], fname)
            if field.comodel_name == 'ir.attachment' and not self.env.su:
                attachments = self.env['ir.attachment'].browse(command_ids)._filtered_access('read')
                forbidden_ids = set(command_ids) - set(attachments.ids)
                if forbidden_ids:
                    _logger.warning("Removed inaccessible attachments %s from email values %s", forbidden_ids, fname)
                    command_ids = [id_ for id_ in command_ids if id_ not in forbidden_ids]
            email_values[fname] = [Command.set(command_ids)] if replace else [Command.link(id_) for id_ in command_ids]
        return email_values

    def _has_post_access(self, model_name, res_id):
        """Check if the current user can post a message on the given document."""
        if model_name not in self.env:
            return False
        document = self.env[model_name].browse(res_id).exists()
        if not document:
            return False
        for domain, operation in document.sudo()._mail_get_operation_for_mail_message_operation('create'):
            if document.sudo().filtered_domain(domain):
                return document.has_access(operation)
        return False

    # ----------------------------------------
    # MAIL RENDER INTERNALS
    # ----------------------------------------

    def _has_unsafe_expression_template_qweb(self, source, model, fname=None):
        if self._expression_is_default(source, model, fname):
            return False
        return super()._has_unsafe_expression_template_qweb(source, model, fname=fname)

    def _has_unsafe_expression_template_inline_template(self, source, model, fname=None):
        if self._expression_is_default(source, model, fname):
            return False
        return super()._has_unsafe_expression_template_inline_template(source, model, fname=fname)

    def _expression_is_default(self, source, model, fname):
        if not fname or not model:
            return False
        Model = self.env[model]
        model_defaults = hasattr(Model, '_mail_template_default_values') and Model._mail_template_default_values() or {}
        return source == model_defaults.get(fname)
