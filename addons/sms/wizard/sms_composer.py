# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json

from ast import literal_eval
from uuid import uuid4

from odoo import _, api, fields, models
from odoo.addons.mail.tools.discuss import Store
from odoo.addons.sms.tools.sms_tools import sms_content_to_rendered_html
from odoo.exceptions import UserError
from odoo.tools import html2plaintext, plaintext2html


class SmsComposer(models.TransientModel):
    _name = 'sms.composer'
    _description = 'Send SMS Wizard'

    @api.model
    def default_get(self, fields):
        result = super().default_get(fields)

        scheduled_message_id = result.get('mail_scheduled_message_id') or self.env.context.get('default_mail_scheduled_message_id')
        if scheduled_message_id:
            scheduled_message = self.env['mail.scheduled.message'].browse(scheduled_message_id)
            notification_parameters = json.loads(scheduled_message.notification_parameters or '{}')
            values = {
                'composition_mode': 'comment',
                'mail_scheduled_message_id': scheduled_message.id,
                'number_field_name': notification_parameters.get('number_field', False),
                'res_id': scheduled_message.res_id,
                'res_model': scheduled_message.model,
                'scheduled_date': scheduled_message.scheduled_date,
            }
            if sms_numbers := notification_parameters.get('sms_numbers'):
                values['recipient_single_number_itf'] = sms_numbers[0]
        else:
            values = {
                'res_model': result.get('res_model') or self.env.context.get('active_model'),
            }
            # use active_id(s) only when no document is given through defaults
            if not result.get('res_ids') and not result.get('res_id'):
                active_ids = self.env.context.get('active_ids') or []
                if len(active_ids) > 1:
                    values['res_ids'] = repr(active_ids)
                elif active_id := self.env.context.get('active_id'):
                    values['res_id'] = active_id

        for field, value in values.items():
            if not fields or field in fields:
                result[field] = value

        return result

    # documents
    composition_mode = fields.Selection([
        ('numbers', 'Send to numbers'),
        ('comment', 'Post on a document'),
        ('mass', 'Send SMS in batch')], string='Composition Mode',
        compute='_compute_composition_mode', precompute=True, readonly=False, required=True, store=True)
    res_model = fields.Char('Document Model Name')
    res_model_description = fields.Char('Document Model Description', compute='_compute_res_model_description')
    res_id = fields.Integer('Document ID')
    res_ids = fields.Char('Document IDs')
    res_ids_count = fields.Integer(
        'Visible records count', compute='_compute_res_ids_count', compute_sudo=False,
        help='Number of recipients that will receive the SMS if sent in mass mode, without applying the Active Domain value')
    comment_single_recipient = fields.Boolean(
        'Single Mode', compute='_compute_comment_single_recipient', compute_sudo=False,
        help='Indicates if the SMS composer targets a single specific recipient')
    # options for comment and mass mode
    mass_keep_log = fields.Boolean('Keep a note on document', default=True)
    mass_force_send = fields.Boolean('Send directly', default=False)
    use_exclusion_list = fields.Boolean(
        'Use Exclusion List', default=True, copy=False,
        help='Prevent sending messages to blacklisted contacts. Disable only when absolutely necessary.')
    sms_type = fields.Selection([
        ('marketing', 'Marketing'),
        ('alert', 'Alert'),
    ])
    # recipients
    recipient_valid_count = fields.Integer('# Valid recipients', compute='_compute_recipients', compute_sudo=False)
    recipient_invalid_count = fields.Integer('# Invalid recipients', compute='_compute_recipients', compute_sudo=False)
    recipient_single_description = fields.Text('Recipients (Partners)', compute='_compute_recipient_single_non_stored', compute_sudo=False)
    recipient_single_number = fields.Char('Stored Recipient Number', compute='_compute_recipient_single_non_stored', compute_sudo=False)
    recipient_single_number_itf = fields.Char(
        'Recipient Number', compute='_compute_recipient_single_stored',
        readonly=False, compute_sudo=False, store=True,
        help='Phone number of the recipient. If changed, it will be recorded on recipient\'s profile.')
    recipient_single_valid = fields.Boolean("Is valid", compute='_compute_recipient_single_valid', compute_sudo=False)
    number_field_name = fields.Char('Number Field')
    numbers = fields.Char('Recipients (Numbers)')
    sanitized_numbers = fields.Char('Sanitized Number', compute='_compute_sanitized_numbers', compute_sudo=False)
    # content
    template_id = fields.Many2one('sms.template', string='Use Template', domain="[('model', '=', res_model)]")
    body = fields.Text(
        'Message', compute='_compute_body',
        precompute=True, readonly=False, store=True, required=True)
    scheduled_date = fields.Char(
        'Scheduled Date',
        compute='_compute_scheduled_date', readonly=False, store=True, compute_sudo=False)
    mail_scheduled_message_id = fields.Many2one(
        'mail.scheduled.message',
        string='Scheduled Message'
    )
    template_name = fields.Char(string='Template Name')

    @api.depends('res_ids_count')
    @api.depends_context('sms_composition_mode')
    def _compute_composition_mode(self):
        for composer in self:
            if self.env.context.get('sms_composition_mode') == 'guess' or not composer.composition_mode:
                if composer.res_ids_count > 1:
                    composer.composition_mode = 'mass'
                else:
                    composer.composition_mode = 'comment'

    @api.depends('res_model')
    def _compute_res_model_description(self):
        self.res_model_description = False
        for composer in self.filtered('res_model'):
            composer.res_model_description = self.env['ir.model']._get(composer.res_model).display_name

    @api.depends('res_model', 'res_id', 'res_ids')
    def _compute_res_ids_count(self):
        for composer in self:
            composer.res_ids_count = len(literal_eval(composer.res_ids)) if composer.res_ids else 0

    @api.depends('res_id', 'composition_mode')
    def _compute_comment_single_recipient(self):
        for composer in self:
            composer.comment_single_recipient = bool(composer.res_id and composer.composition_mode == 'comment')

    @api.depends('res_model', 'res_id', 'res_ids', 'composition_mode', 'number_field_name', 'sanitized_numbers')
    def _compute_recipients(self):
        for composer in self:
            composer.recipient_valid_count = 0
            composer.recipient_invalid_count = 0

            if composer.composition_mode not in ('comment', 'mass') or not composer.res_model:
                continue

            records = composer._get_records()
            if records:
                res = records._phone_get_recipients_info(force_field=composer.number_field_name, partner_fallback=not composer.comment_single_recipient)
                composer.recipient_valid_count = len([rid for rid, rvalues in res.items() if rvalues['sanitized']])
                composer.recipient_invalid_count = len([rid for rid, rvalues in res.items() if not rvalues['sanitized']])
            else:
                composer.recipient_invalid_count = 0 if (
                    composer.sanitized_numbers or composer.composition_mode == 'mass'
                ) else 1

    @api.depends('res_model', 'number_field_name')
    def _compute_recipient_single_stored(self):
        for composer in self:
            records = composer._get_records()
            if not records or not composer.comment_single_recipient:
                composer.recipient_single_number_itf = ''
                continue
            records.ensure_one()
            # If the composer was opened with a specific field use that, otherwise get the partner's
            res = records._phone_get_recipients_info(force_field=composer.number_field_name, partner_fallback=not composer.number_field_name)
            if not composer.recipient_single_number_itf:
                composer.recipient_single_number_itf = res[records.id]['sanitized'] or res[records.id]['number'] or ''
            if not composer.number_field_name:
                composer.number_field_name = res[records.id]['field_store']

    @api.depends('res_model', 'number_field_name')
    def _compute_recipient_single_non_stored(self):
        for composer in self:
            records = composer._get_records()
            if not records or not composer.comment_single_recipient:
                composer.recipient_single_description = False
                composer.recipient_single_number = ''
                continue
            records.ensure_one()
            res = records._phone_get_recipients_info(force_field=composer.number_field_name, partner_fallback=True)
            composer.recipient_single_description = res[records.id]['partner'].name or records._mail_get_partners()[records[0].id].display_name
            composer.recipient_single_number = res[records.id]['sanitized'] or res[records.id]['number'] or ''

    @api.depends('recipient_single_number', 'recipient_single_number_itf')
    def _compute_recipient_single_valid(self):
        for composer in self:
            value = composer.recipient_single_number_itf or composer.recipient_single_number
            if value:
                records = composer._get_records()
                composer.recipient_single_valid = bool(records._phone_format(number=value)) if len(records) == 1 else False
            else:
                composer.recipient_single_valid = False

    @api.depends('numbers', 'res_model', 'res_id')
    def _compute_sanitized_numbers(self):
        for composer in self:
            if composer.numbers:
                record = composer._get_records() if composer.res_model and composer.res_id else self.env.user
                numbers = [number.strip() for number in composer.numbers.split(',')]
                sanitized_numbers = [record._phone_format(number=number) for number in numbers]
                invalid_numbers = [number for sanitized, number in zip(sanitized_numbers, numbers) if not sanitized]
                if invalid_numbers:
                    raise UserError(_('Following numbers are not correctly encoded: %s', repr(invalid_numbers)))
                composer.sanitized_numbers = ','.join(sanitized_numbers)
            else:
                composer.sanitized_numbers = False

    @api.depends('composition_mode', 'res_model', 'res_id', 'template_id', 'mail_scheduled_message_id')
    def _compute_body(self):
        for record in self:
            if record.mail_scheduled_message_id:
                record.body = html2plaintext(record.mail_scheduled_message_id.body)
            elif record.template_id and record.composition_mode == 'comment' and record.res_id:
                additional_context = record._get_additional_render_context().get('body', {})
                record.body = record.template_id._render_field('body', [record.res_id], compute_lang=True, add_context=additional_context)[record.res_id]
            elif record.template_id:
                record.body = record.template_id.body

    @api.depends('composition_mode', 'res_model', 'res_ids', 'template_id', 'mail_scheduled_message_id')
    def _compute_scheduled_date(self):
        for composer in self:
            if composer.mail_scheduled_message_id:
                composer.scheduled_date = composer.mail_scheduled_message_id.scheduled_date
            else:
                composer.scheduled_date = False

    def open_template_creation_wizard(self):
        self.ensure_one()
        return {
            'context': {'dialog_size': 'medium'},
            'name': _('Create an SMS Template'),
            'res_id': self.id,
            'res_model': 'sms.composer',
            'target': 'new',
            'type': 'ir.actions.act_window',
            'view_id': self.env.ref('sms.sms_composer_view_form_template_save').id,
            'view_mode': 'form',
        }

    # ------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------

    def action_create_sms_template(self):
        self.ensure_one()

        if not self.template_name:
            raise UserError(_("Please provide a name for the template."))

        model_id = self.env['ir.model']._get_id(self.res_model)
        if not model_id:
            raise UserError(_("Impossible to determine the model for the template."))

        template = self.env['sms.template'].create({
            'name': self.template_name,
            'body': self.body,
            'model_id': model_id,
        })

        self.template_id = template.id

        return {
            'type': 'ir.actions.act_window',
            'res_model': 'sms.composer',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
            'context': {**self.env.context, 'default_model': self.res_model},
        }

    def action_schedule_message(self):
        self.ensure_one()

        scheduled_msg = self._action_schedule_message()

        if self._get_records() and scheduled_msg:
            store = Store()
            store.add(
                self._get_records(),
                '_store_thread_fields',
                as_thread=True,
                fields_params={
                    'request_list': ['scheduledMessages'],
                    'scheduledMessages': True,
                }
            )
            return store.get_client_action(next_action={'type': 'ir.actions.act_window_close'})

        return {'type': 'ir.actions.act_window_close'}

    def _prepare_schedule_message_post_values(self):
        self.ensure_one()

        return {
            'attachment_ids': [],
            'author_id': self.env.user.partner_id.id,
            'body': plaintext2html(self.body),
            'composition_comment_option': False,
            'is_note': False,
            'model': self.res_model,
            'notification_parameters': json.dumps(self._prepare_schedule_message_notification_parameters()),
            'partner_ids': [],
            'res_id': self.res_id,
            'scheduled_date': self.scheduled_date,
            'send_method': 'sms',
        }

    def _prepare_schedule_message_notification_parameters(self):
        """ Recipient of the scheduled SMS, as given to '_message_sms' by "Send"
        (see '_action_send_sms_comment_single'). """
        self.ensure_one()
        whitelist = self.env['mail.scheduled.message']._sms_notification_parameters_whitelist()
        return {
            key: value
            for key, value in self._action_send_sms_comment_prepare_values().items()
            if key in whitelist and value
        }

    def _action_schedule_message(self):
        self.ensure_one()

        if not self.res_model or not isinstance(self.env[self.res_model], self.env['mail.thread'].__class__):
            raise UserError(_("Scheduling messages is only supported on mail.thread models."))

        if self.composition_mode != 'comment' or not self.comment_single_recipient:
            raise UserError(_("A message can only be scheduled in comment mode"))

        if not self.scheduled_date:
            raise UserError(_("A scheduled date is needed to schedule a message"))

        if not self.recipient_single_valid:
            raise UserError(_('Invalid recipient number. Please update it.'))

        self._set_recipient_single_number(self._get_records())
        vals = self._prepare_schedule_message_post_values()

        if self.mail_scheduled_message_id:
            vals.pop('model', False)
            vals.pop('res_id', False)
            self.mail_scheduled_message_id.write(vals)
            return self.mail_scheduled_message_id

        return self.env['mail.scheduled.message'].create(vals)

    def action_send_sms(self):
        if self.composition_mode in ('numbers', 'comment'):
            if self.comment_single_recipient and not self.recipient_single_valid:
                raise UserError(_('Invalid recipient number. Please update it.'))
            elif not self.comment_single_recipient and self.recipient_invalid_count:
                raise UserError(_('%s invalid recipients', self.recipient_invalid_count))
        self._action_send_sms()
        return False

    def action_send_sms_mass_now(self):
        if not self.mass_force_send:
            self.write({'mass_force_send': True})
        return self.action_send_sms()

    def _action_send_sms(self):
        records = self._get_records()
        if self.composition_mode == 'numbers':
            return self._action_send_sms_numbers()
        elif self.composition_mode == 'comment':
            if records is None or not isinstance(records, self.pool['mail.thread']):
                return self._action_send_sms_numbers()
            if self.comment_single_recipient:
                return self._action_send_sms_comment_single(records)
            else:
                return self._action_send_sms_comment(records)
        else:
            return self._action_send_sms_mass(records)

    def _action_send_sms_numbers(self):
        sms_values = [
            {
                'body': self.body,
                'number': number
            } for number in (
                self.sanitized_numbers.split(',') if self.sanitized_numbers else [self.recipient_single_number_itf or self.recipient_single_number or '']
            )
        ]
        sms_su = self.env['sms.sms'].sudo().create(sms_values)
        sms_su.send()
        return sms_su

    def _action_send_sms_comment_single(self, records=None):
        # If we have a recipient_single_original number, it's possible this number has been corrected in the popup
        # if invalid. As a consequence, the test cannot be based on recipient_invalid_count, which count is based
        # on the numbers in the database.
        records = records if records is not None else self._get_records()
        records.ensure_one()
        self._set_recipient_single_number(records)
        return self._action_send_sms_comment(records=records)

    def _set_recipient_single_number(self, record):
        """ Use the number of the composer: save it on the number field of the
        record when it was changed, or send to it directly if there is no such
        field. """
        if not self.number_field_name or self.number_field_name not in record:
            self.numbers = self.recipient_single_number_itf or self.recipient_single_number
        elif self.recipient_single_number_itf and self.recipient_single_number_itf != self.recipient_single_number:
            record.write({self.number_field_name: self.recipient_single_number_itf})

    def _action_send_sms_comment(self, records=None):
        records = records if records is not None else self._get_records()

        messages = self.env['mail.message']
        all_bodies = self._prepare_body_values(records)

        for record in records:
            message_sms_vals = self._action_send_sms_comment_prepare_values()
            message_sms_vals
            messages += self._action_send_sms_comment_record(
                record=record,
                body=all_bodies[record.id],
                **message_sms_vals,
            )
        return messages

    def _action_send_sms_comment_prepare_values(self):
        return {
            'number_field': self.number_field_name,
            # posting in batch (res_ids, e.g. server actions) uses the queue unless
            # asked to send directly, so that the SMS are only sent once the
            # transaction is committed
            'put_in_queue': not self.comment_single_recipient and not self.mass_force_send,
            'sms_numbers': self.sanitized_numbers.split(',') if self.sanitized_numbers else None,
            'sms_type': self.sms_type,
            'subtype_id': self.env['ir.model.data']._xmlid_to_res_id('mail.mt_note'),
        }

    def _action_send_sms_comment_record(self, record, body, **kwargs):
        return record._message_sms(
            body=body,
            **kwargs,
        )

    def _action_send_sms_mass(self, records=None):
        records = records if records is not None else self._get_records()

        sms_record_values_filtered = self._filter_out_and_handle_revoked_sms_values(self._prepare_mass_sms_values(records))
        records_filtered = records.filtered(lambda record: record.id in sms_record_values_filtered)
        if self.mass_keep_log and sms_record_values_filtered and isinstance(records_filtered, self.pool['mail.thread']):
            log_values = self._prepare_mass_log_values(records_filtered, sms_record_values_filtered)
            mail_messages = records_filtered._message_log_batch(**log_values)
            for idx, record in enumerate(records_filtered):
                sms_record_values_filtered[record.id]['mail_message_id'] = mail_messages[idx].id
        sms_all = self._prepare_mass_sms(records_filtered, sms_record_values_filtered)

        if sms_all and self.mass_force_send:
            sms_all.filtered(lambda sms: sms.state == 'outgoing').send(raise_exception=False)
            return self.env['sms.sms'].sudo().search([('id', 'in', sms_all.ids)])
        return sms_all

    # ------------------------------------------------------------
    # Mass mode specific
    # ------------------------------------------------------------

    def _filter_out_and_handle_revoked_sms_values(self, sms_values_all):
        """Meant to be overridden to filter out and handle sms that must not be sent.

        :param dict sms_values_all: sms values by res_id
        :returns: filtered sms_vals_all
        :rtype: dict
        """
        return sms_values_all

    def _get_blacklist_record_ids(self, records, recipients_info):
        """ Get a list of blacklisted records. Those will be directly canceled
        with the right error code. """
        if self.use_exclusion_list:
            bl_numbers = self.env['phone.blacklist'].sudo().search([]).mapped('number')
            return [r.id for r in records if recipients_info[r.id]['sanitized'] in bl_numbers]
        return []

    def _get_optout_record_ids(self, records, recipients_info):
        """ Compute opt-outed contacts, not necessarily blacklisted. Void by default
        as no opt-out mechanism exist in SMS, see SMS Marketing. """
        return []

    def _get_done_record_ids(self, records, recipients_info):
        """ Get a list of already-done records. Order of record set is used to
        spot duplicates so pay attention to it if necessary. """
        done_ids, done = [], []
        for record in records:
            sanitized = recipients_info[record.id]['sanitized']
            if sanitized in done:
                done_ids.append(record.id)
            else:
                done.append(sanitized)
        return done_ids

    def _prepare_recipient_values(self, records):
        recipients_info = records._phone_get_recipients_info(force_field=self.number_field_name)
        return recipients_info

    def _prepare_body_values(self, records):
        additional_context = self._get_additional_render_context().get('body', {})
        if self.template_id and self.body == self.template_id.body:
            all_bodies = self.template_id._render_field('body', records.ids, compute_lang=True, add_context=additional_context)
        else:
            all_bodies = self.env['mail.render.mixin']._render_template(self.body, records._name, records.ids, add_context=additional_context)
        return all_bodies

    def _prepare_mass_sms_values(self, records):
        all_bodies = self._prepare_body_values(records)
        all_recipients = self._prepare_recipient_values(records)
        blacklist_ids = self._get_blacklist_record_ids(records, all_recipients)
        optout_ids = self._get_optout_record_ids(records, all_recipients)
        done_ids = self._get_done_record_ids(records, all_recipients)

        result = {}
        for record in records:
            recipients = all_recipients[record.id]
            sanitized = recipients['sanitized']
            if sanitized and record.id in blacklist_ids:
                state = 'canceled'
                failure_type = 'sms_blacklist'
            elif sanitized and record.id in optout_ids:
                state = 'canceled'
                failure_type = 'sms_optout'
            elif sanitized and record.id in done_ids:
                state = 'canceled'
                failure_type = 'sms_duplicate'
            elif not sanitized:
                state = 'canceled'
                failure_type = 'sms_number_format' if recipients['number'] else 'sms_number_missing'
            else:
                state = 'outgoing'
                failure_type = False

            result[record.id] = {
                'body': all_bodies[record.id],
                'failure_type': failure_type,
                'number': sanitized if sanitized else recipients['number'],
                'partner_id': recipients['partner'].id,
                'state': state,
                'uuid': uuid4().hex,
                'sms_type': self.sms_type,
            }
        return result

    def _prepare_mass_sms(self, records, sms_record_values):
        sms_create_vals = [sms_record_values[record.id] for record in records]
        return self.env['sms.sms'].sudo().create(sms_create_vals)

    def _prepare_log_body_values(self, sms_records_values):
        result = {}
        for record_id, sms_values in sms_records_values.items():
            result[record_id] = sms_content_to_rendered_html(sms_values['body'])
        return result

    def _prepare_mass_log_values(self, records, sms_records_values):
        return {
            'bodies': self._prepare_log_body_values(sms_records_values),
            'message_type': 'sms',
        }

    # ------------------------------------------------------------
    # Render
    # ------------------------------------------------------------

    def _get_additional_render_context(self):
        """
        Return a dict associating fields with their relevant render context if any.

        e.g. {'body': {'additional_value': self.env.context.get('additional_value')}}
        """
        return {}

    # ------------------------------------------------------------
    # Tools
    # ------------------------------------------------------------

    def _get_composer_values(self, composition_mode, res_model, res_id, body, template_id):
        result = {}
        if composition_mode == 'comment':
            if not body and template_id and res_id:
                template = self.env['sms.template'].browse(template_id)
                additional_context = self._get_additional_render_context().get('body', {})
                result['body'] = template._render_template(template.body, res_model, [res_id], add_context=additional_context)[res_id]
            elif template_id:
                template = self.env['sms.template'].browse(template_id)
                result['body'] = template.body
        else:
            if not body and template_id:
                template = self.env['sms.template'].browse(template_id)
                result['body'] = template.body
        return result

    def _get_records(self):
        if not self.res_model:
            return None
        if self.res_ids:
            records = self.env[self.res_model].browse(literal_eval(self.res_ids))
        elif self.res_id:
            records = self.env[self.res_model].browse(self.res_id)
        else:
            records = self.env[self.res_model]

        records = records.with_context(mail_notify_author=True)
        return records
