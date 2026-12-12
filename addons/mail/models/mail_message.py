# Part of Odoo. See LICENSE file for full copyright and licensing details.
from __future__ import annotations

import contextlib
import logging
import re
import textwrap
import typing
from binascii import Error as binascii_error
from collections import defaultdict
from html import escape
from lxml import html
from typing import Self

from odoo import _, api, fields, models, modules, tools
from odoo.exceptions import AccessError, MissingError, UserError
from odoo.fields import Domain
from odoo.tools import clean_context, groupby, SQL
from odoo.tools.constants import IN_MAX
from odoo.tools.misc import OrderedSet
from odoo.addons.base.models.ir_attachment import allow_sudo_search, condition_values
from odoo.addons.mail.tools.discuss import Store

if typing.TYPE_CHECKING:
    from odoo.addons.mail.models.mail_followers import MailFollowers


_logger = logging.getLogger(__name__)
_image_dataurl = re.compile(r'(data:image/[a-z]+?);base64,([a-z0-9+/\n]{3,}=*)\n*([\'"])(?: data-filename="([^"]*)")?', re.I)

MAX_COMODELS_FOR_DOMAIN = 5
MAX_SEARCH_LIMIT = IN_MAX * 10
SHARE_DOMAIN = (
    Domain("message_type", "!=", "tracking")
    & Domain("is_internal", "=", False)
    & Domain("subtype_id.internal", "=", False)
)
# Supported `search_filter` values for `_message_fetch`.
# Keep in sync with `MESSAGE_SEARCH_FILTERS` in
# `addons/mail/static/src/core/common/search_message_input.js`.
MESSAGE_SEARCH_FILTERS = ("messages", "notes", "activities", "changes")


def exists_in_cache(records, *, hint_field=''):
    """Like Model.exists(), but checks the cache when possible and avoids a
    call to `Model.exists()`."""
    # see test_record_unlinked_orphan_activities
    # TODO once cache pollution is solved, move this into Model.fetch()
    try:
        if hint_field:
            records.sudo().mapped(hint_field)
            return records
        for field in records._fields.values():
            if (
                field.store and field.column_type
                and field.prefetch is True
                and records._has_field_access(field, 'read')
            ):
                records.sudo().mapped(field.name)
                return records
    except MissingError:
        pass
    return records.exists()


def _find_allowed_doc_ids(env, model_ids, operation):
    """Filter out communication records (messages, activities) that the user
    cannot read due to missing document access.

    :param model_ids: dictionary giving message IDs per model / document
        IDs, structured as::

            {
                'document_model_name': {
                    document_id_1: set(message IDs),
                    document_id_2: set(message IDs),
                },
                ...
            }

    :return: set of allowed message IDs to read, based on document check.
    :rtype: set
    """
    allowed_ids = set()
    for doc_model, doc_dict in model_ids.items():
        if doc_model not in env:
            continue
        documents = exists_in_cache(env[doc_model].browse(doc_dict))
        for document_domain, operation_res_ids in documents._mail_get_operation_for_mail_message_operation(operation):
            if not documents:
                break
            records = documents.sudo().filtered_domain(document_domain).with_env(env)
            documents -= records
            accessible_doc_ids = records._filtered_access(operation_res_ids)._ids
            for document_id in accessible_doc_ids:
                allowed_ids.update(doc_dict[document_id])
    return allowed_ids


class MailMessage(models.Model):
    """ Message model (from notifications to user input).

    Note:: State management / Error codes / Failure types summary

    * mail.notification

      * notification_status
        'ready', 'sent', 'bounce', 'exception', 'canceled'
      * notification_type
        'inbox', 'email', 'sms' (SMS addon), 'snail' (snailmail addon)
      * failure_type
        # generic
        unknown,
        # mail
        "mail_email_invalid", "mail_smtp", "mail_email_missing",
        "mail_from_invalid", "mail_from_missing",
        "mail_spam"
        # sms (SMS addon)
        'sms_number_missing', 'sms_number_format', 'sms_credit',
        'sms_server', 'sms_acc'
        # snailmail (snailmail addon)
        'sn_credit', 'sn_trial', 'sn_price', 'sn_fields',
        'sn_format', 'sn_error'

    * mail.mail

      * state
        'outgoing', 'sent', 'received', 'exception', 'cancel'
      * failure_reason: text

    * sms.sms (SMS addon)

      * state
        'outgoing', 'sent', 'error', 'canceled'
      * error_code
        'sms_number_missing', 'sms_number_format', 'sms_credit',
        'sms_server', 'sms_acc',
        # mass mode specific codes
        'sms_blacklist', 'sms_duplicate'

    * snailmail.letter (snailmail addon)

      * state
        'pending', 'sent', 'error', 'canceled'
      * error_code
        'CREDIT_ERROR', 'TRIAL_ERROR', 'NO_PRICE_AVAILABLE', 'FORMAT_ERROR',
        'UNKNOWN_ERROR',

    See ``mailing.trace`` model in mass_mailing application for mailing trace
    information.
    """
    _name = 'mail.message'
    _inherit = ["bus.listener.mixin"]
    _description = 'Message'
    _order = 'id desc'
    _rec_name = 'subject'
    _access_domain_heavy = True

    def _valid_field_parameter(self, field, name):
        return super()._valid_field_parameter(field, name) or name == 'allow_sudo_search'

    @api.model
    def default_get(self, fields):
        res = super().default_get(fields)
        missing_author = 'author_id' in fields and 'author_id' not in res
        missing_email_from = 'email_from' in fields and 'email_from' not in res
        if missing_author or missing_email_from:
            author_id, email_from = self.env['mail.thread']._message_compute_author(res.get('author_id'), res.get('email_from'))
            if missing_email_from:
                res['email_from'] = email_from
            if missing_author:
                res['author_id'] = author_id
        return res

    # content
    subject = fields.Char('Subject')
    date = fields.Datetime('Date', default=fields.Datetime.now, allow_sudo_search=True)
    body = fields.Html('Contents', default='', sanitize_style=True)
    preview = fields.Char(
        'Preview', compute='_compute_preview',
        help='The text-only beginning of the body used as email preview.')
    linked_message_ids = fields.Many2many("mail.message", compute="_compute_linked_message_ids", compute_sudo=True)
    message_link_preview_ids = fields.One2many(
        "mail.message.link.preview", "message_id", groups="base.group_erp_manager"
    )
    reaction_ids = fields.One2many(
        'mail.message.reaction', 'message_id', string="Reactions",
        groups="base.group_system")
    # Attachments are linked to a document through model / res_id and to the message through this field.
    attachment_ids = fields.Many2many(
        'ir.attachment', 'message_attachment_rel',
        'message_id', 'attachment_id',
        string='Attachments', bypass_search_access=True)
    parent_id = fields.Many2one(
        'mail.message', 'Parent Message', index='btree_not_null', ondelete='set null', allow_sudo_search=True)
    child_ids = fields.One2many('mail.message', 'parent_id', 'Child Messages', allow_sudo_search=True)
    # related document
    model = fields.Char('Related Document Model', allow_sudo_search=True)
    res_id = fields.Many2oneReference('Related Document ID', model_field='model', allow_sudo_search=True,
        ondelete=lambda s, model: 'cascade' if isinstance(model, s.env.registry['mail.thread']) else 'ignore',
    )
    res_access_read = fields.Boolean(
        groups=fields.NO_ACCESS,
        compute=lambda self: self._compute_res_access('read'),
        search=lambda self, operator, value: self._search_res_access('read', operator),
        compute_sudo=True,
        depends_context=('uid',))
    res_access_write = fields.Boolean(
        groups=fields.NO_ACCESS,
        compute=lambda self: self._compute_res_access('write'),
        search=lambda self, operator, value: self._search_res_access('write', operator),
        compute_sudo=True,
        depends_context=('uid',))
    res_access_create = fields.Boolean(
        groups=fields.NO_ACCESS,
        compute=lambda self: self._compute_res_access('create'),
        search=lambda self, operator, value: self._search_res_access('create', operator),
        compute_sudo=True,
        depends_context=('uid',))
    res_access_unlink = fields.Boolean(
        groups=fields.NO_ACCESS,
        compute=lambda self: self._compute_res_access('unlink'),
        search=lambda self, operator, value: self._search_res_access('unlink', operator),
        compute_sudo=True,
        depends_context=('uid',))
    record_name = fields.Char('Message Record Name', compute='_compute_record_name', store=False)
    record_model_name = fields.Char('Related Document Type', compute='_compute_record_model_name')
    # Char, not Reference: the web client can't group by reference fields
    record_ref = fields.Char(
        'Conversation', compute='_compute_record_ref', compute_sql='_compute_sql_record_ref', compute_sudo=False)
    record_alias_domain_id = fields.Many2one('mail.alias.domain', 'Alias Domain', ondelete='set null')
    record_company_id = fields.Many2one('res.company', 'Company', ondelete='set null', allow_sudo_search=True)
    # characteristics
    message_type = fields.Selection([
        ('email', 'Incoming Email'),
        ('comment', 'Comment'),
        ('email_outgoing', 'Outgoing Email'),
        ('notification', 'System notification'),
        # somehow generated by system but with specific meaning / computation
        ('auto_comment', 'Automated Targeted Notification'),
        ('out_of_office', 'Out-of-office Message'),
        ('user_notification', 'User Specific Notification'),
        ('tracking', 'Tracking'),
        ],
        'Type', required=True, default='comment',
        allow_sudo_search=True,
        help="Used to categorize message generator"
             "\n'email': generated by an incoming email e.g. mailgateway"
             "\n'comment': generated by user input e.g. through discuss or composer"
             "\n'email_outgoing': generated by a mailing"
             "\n'notification': generated by system e.g. tracking messages"
             "\n'auto_comment': generated by automated notification mechanism e.g. acknowledgment"
             "\n'user_notification': generated for a specific recipient"
        )
    subtype_id = fields.Many2one('mail.message.subtype', 'Subtype', ondelete='set null', index=True, allow_sudo_search=True)
    mail_activity_type_id = fields.Many2one(
        'mail.activity.type', 'Mail Activity Type',
        index='btree_not_null', ondelete='set null', allow_sudo_search=True)
    is_internal = fields.Boolean('Employee Only', help='Hide to public / portal users, independently from subtype configuration.')
    # origin
    email_from = fields.Char('From', help="Email address of the sender. This field is set when no matching partner is found and replaces the author_id field in the chatter.", allow_sudo_search=True)
    author_id = fields.Many2one(
        'res.partner', 'Author', index=True, ondelete='set null', allow_sudo_search=True,
        help="Author of the message. If not set, email_from may hold an email address that did not match any partner.")
    author_avatar = fields.Binary("Author's avatar", related='author_id.avatar_128', depends=['author_id'], readonly=False)
    author_guest_id = fields.Many2one(string="Guest", comodel_name='mail.guest')
    is_current_user_or_guest_author = fields.Boolean(compute='_compute_is_current_user_or_guest_author')
    # recipients: include inactive partners (they may have been archived after
    # the message was sent, but they should remain visible in the relation)
    partner_ids = fields.Many2many('res.partner', string='Recipients (To)', context={'active_test': False}, allow_sudo_search=True)
    partner_cc_ids = fields.Many2many('res.partner', relation='mail_message_res_partner_cc_rel',
                                      string='Recipients (Cc)', context={'active_test': False}, allow_sudo_search=True)
    # email recipients of incoming emails: comma separated list of emails (not necessarily normalized)
    incoming_email_to = fields.Text('Emails To')
    incoming_email_cc = fields.Char('Emails Cc')
    # email recipients of outgoing emails: comma separated list of emails (not necessarily normalized)
    outgoing_email_to = fields.Char('emails To')
    # list of partner having a notification. Caution: list may change over time because of notif gc cron.
    # mainly usefull for testing
    notified_partner_ids = fields.Many2many(
        'res.partner', 'mail_notification', string='Partners with Need Action',
        context={'active_test': False}, depends=['notification_ids'], copy=False)
    needaction = fields.Boolean(
        'Need Action', compute='_compute_needaction', search='_search_needaction', allow_sudo_search=True)
    has_error = fields.Boolean(
        'Has error', compute='_compute_has_error', search='_search_has_error', allow_sudo_search=True)
    # notifications
    notification_ids = fields.One2many(
        'mail.notification', 'mail_message_id', 'Notifications',
        allow_sudo_search=True,
        bypass_search_access=True, copy=False, depends=['notified_partner_ids'])
    # user interface
    bookmarked_partner_ids = fields.Many2many(
        'res.partner', 'mail_message_res_partner_bookmarked_rel', string='Bookmarked By',
        allow_sudo_search=True,
    )
    pinned_at = fields.Datetime('Pinned', help='Datetime at which the message has been pinned')
    is_bookmarked = fields.Boolean(
        "Bookmarked",
        compute="_compute_is_bookmarked",
        search="_search_is_bookmarked",
        help="Current user has bookmarked this message",
        allow_sudo_search=True,
    )
    # polls
    ended_poll_ids = fields.One2many('mail.poll', 'end_message_id')
    started_poll_ids = fields.One2many('mail.poll', 'start_message_id')
    has_poll = fields.Boolean(compute='_compute_has_poll', compute_sudo=True)
    # mail gateway
    reply_to_force_new = fields.Boolean(
        'No threading for answers',
        help='If true, answers do not go in the original document discussion thread. Instead, it will check for the reply_to in tracking message-id and redirected accordingly. This has an impact on the generated message-id.')
    message_id = fields.Char('Message-Id', help='Message unique identifier', index='btree', readonly=True, copy=False)
    reply_to = fields.Char('Reply-To', help='Reply email address. Setting the reply_to bypasses the automatic thread creation.', allow_sudo_search=True)
    mail_server_id = fields.Many2one('ir.mail_server', 'Outgoing mail server')
    # send notification information (for resend / reschedule)
    email_layout_xmlid = fields.Char('Layout', copy=False)  # xml id of layout
    email_add_signature = fields.Boolean(default=True)
    # `test_adv_activity`, `test_adv_activity_full`, `test_message_assignation_inbox`,...
    # By setting an inverse for mail.mail_message_id, the number of SQL queries done by `modified` is reduced.
    # 'mail.mail' inherits from `mail.message`: `_inherits = {'mail.message': 'mail_message_id'}`
    # Therefore, when changing a field on `mail.message`, this triggers the modification of the same field on `mail.mail`
    # By setting up the inverse one2many, we avoid to have to do a search to find the mails linked to the `mail.message`
    # as the cache value for this inverse one2many is up-to-date.
    # Besides for new messages, and messages never sending emails, there was no mail, and it was searching for nothing.
    mail_ids = fields.One2many('mail.mail', 'mail_message_id', string='Mails', groups="base.group_system")

    _model_res_id_idx = models.Index("(model, res_id)")
    _model_res_id_id_idx = models.Index("(model, res_id, id)")

    @api.depends('body')
    def _compute_preview(self):
        """ Returns an un-formatted version of the message body. Output is capped
        at 100 chars with a ' [...]' suffix if applicable. It is the longest
        known mail client preview length (Outlook 2013)."""
        for message in self:
            plaintext_ct = tools.mail.html_to_inner_content(message.body)
            message.preview = textwrap.shorten(plaintext_ct, 190)

    @api.depends_context("uid")
    @api.depends("body")
    def _compute_linked_message_ids(self):
        """ Compute the linked messages from the body of the message."""
        message_ids_by_message = defaultdict(list)
        for message in self:
            if tools.is_html_empty(message.body):
                continue
            str_ids = html.fromstring(message.body).xpath(
                "//a[contains(@class, 'o_message_redirect') and @data-oe-model='mail.message']/@data-oe-id",
            )
            for str_id in str_ids:
                with contextlib.suppress(ValueError, TypeError):
                    message_ids_by_message[message].append(int(str_id))
        mids = [mid for mids in message_ids_by_message.values() for mid in mids]
        if not mids:
            self.linked_message_ids = self.env["mail.message"]
            return
        # linked messages come from user input: never return messages the current user cannot access,
        # otherwise users could read any arbitrary message through this feature
        if self.env.user._is_public():
            # sudo: mail.message - public has no access, check access below
            linked_messages = self.sudo().search(Domain("id", "in", mids))._get_with_access()
        else:
            linked_messages = self.sudo(False).search(Domain("id", "in", mids))
        for message in self:
            message.linked_message_ids = linked_messages.filtered(
                lambda m, message=message: m.id in message_ids_by_message[message],
            )

    @api.depends('model', 'res_id')
    def _compute_record_name(self):
        free = self.filtered(lambda m: not m.model or not m.res_id or m.model not in self.env)
        free.record_name = False
        # sudo here, as it behaves like a m2o -> can read message, can read name_get
        for message, record in (self - free)._record_by_message().items():
            try:
                message.record_name = record.sudo().display_name
            except MissingError:
                message.record_name = False

    @api.depends('model')
    def _compute_record_model_name(self):
        for message in self:
            message.record_model_name = self.env['ir.model']._get(message.model).display_name

    @api.depends('model', 'res_id')
    def _compute_record_ref(self):
        for message in self:
            message.record_ref = message.model and message.res_id and f'{message.model},{message.res_id}'

    def _compute_sql_record_ref(self, table):
        return SQL("%s || ',' || %s", table.model, table.res_id)

    @api.depends('author_id', 'author_guest_id')
    @api.depends_context('guest', 'uid')
    def _compute_is_current_user_or_guest_author(self):
        user = self.env.user
        guest = self.env['mail.guest']._get_guest_from_context()
        for message in self:
            if not user._is_public() and (message.author_id and message.author_id == user.partner_id):
                message.is_current_user_or_guest_author = True
            elif message.author_guest_id and message.author_guest_id == guest:
                message.is_current_user_or_guest_author = True
            else:
                message.is_current_user_or_guest_author = False

    def _compute_needaction(self):
        """ Need action on a mail.message = notified on my channel """
        my_messages = self.env['mail.notification'].sudo().search([
            ('mail_message_id', 'in', self.ids),
            ('res_partner_id', '=', self.env.user.partner_id.id),
            ('read_date', '=', False)]).mapped('mail_message_id')
        for message in self:
            message.needaction = message in my_messages

    @api.model
    def _search_needaction(self, operator, operand):
        """ Search messages with an unread notification for the current user.

        Searching messages without need action is limited: it returns messages
        with a read notification for the current user, not messages without any
        notification for them. It is also slower, as only unread notifications
        are indexed (partial index on 'read_date'). """
        if operator not in ('in', 'not in'):
            return NotImplemented
        read_operator = '!=' if operator == 'not in' else '='
        notification_ids = self.env['mail.notification']._search([('res_partner_id', '=', self.env.user.partner_id.id), ('read_date', read_operator, False)])
        return [('notification_ids', 'in', notification_ids)]

    def _compute_has_error(self):
        error_from_notification = self.env['mail.notification'].sudo().search([
            ('mail_message_id', 'in', self.ids),
            ('notification_status', 'in', ('bounce', 'exception'))]).mapped('mail_message_id')
        for message in self:
            message.has_error = message in error_from_notification

    def _search_has_error(self, operator, operand):
        if operator != 'in':
            return NotImplemented
        return [('notification_ids.notification_status', 'in', ('bounce', 'exception'))]

    @api.depends("bookmarked_partner_ids")
    @api.depends_context("uid")
    def _compute_is_bookmarked(self):
        """ Compute if the message is bookmarked by the current user. """
        partner = self.env.user.partner_id
        bookmarked = (
            self.sudo()
            .with_context(active_test=False)
            .filtered(lambda msg: partner in msg.bookmarked_partner_ids and partner.active)
            .sudo(False)
        )
        for message in self:
            message.is_bookmarked = message in bookmarked

    @api.model
    def _search_is_bookmarked(self, operator, operand):
        if operator != 'in':
            return NotImplemented
        return [('bookmarked_partner_ids', 'in', self.env.user.partner_id.ids)]

    @api.depends('started_poll_ids', 'ended_poll_ids')
    def _compute_has_poll(self):
        for message in self:
            message.has_poll = message.started_poll_ids or message.ended_poll_ids
    # ------------------------------------------------------
    # CRUD / ORM
    # ------------------------------------------------------

    @api.model
    def _search(self, domain, offset=0, limit=None, order=None, *, bypass_access=False, **kwargs):
        """ Override that adds specific access rights of mail.message, to remove
        ids uid could not see according to our custom rules. Please refer to
        res_access fields for more details about those rules.
        """
        domain = Domain(domain).optimize(self)
        if self.env.su or bypass_access or domain.is_false():
            return super()._search(domain, offset, limit, order, bypass_access=True, **kwargs)
        if self.env.context.get('_generating_sql_for_fields'):
            raise ValueError("Cannot generate SQL for whole mail.message")
        if limit is None or 0 < len(condition_values(self, 'model', domain) or ()) <= MAX_COMODELS_FOR_DOMAIN or not allow_sudo_search(self, order):
            return super()._search(domain, offset, limit, order, bypass_access=bypass_access, **kwargs)

        if self._active_name and not kwargs.get('active_test', True):  # user set active_test=False
            domain &= Domain(self._active_name, 'in', [True, False])
        ordered = bool(order)
        # Fetch by small batches
        looping_offset = 0
        limit += offset
        result = []
        if not ordered:
            # By default, order by model to batch access checks.
            order = 'model nulls first, id'
        base_domain = domain.map_conditions(lambda c: c if allow_sudo_search(self, c.field_expr) else Domain.TRUE)
        if base_domain == domain:
            domain = Domain.TRUE
        while len(result) < limit:
            records = self.browse(super()._search(
                base_domain,
                offset=looping_offset,
                limit=IN_MAX,
                order=order,
                active_test=False,
                bypass_access=True,
            ))
            result.extend(records._filtered_access('read').filtered(domain)._ids)
            if len(records) < IN_MAX:
                # There are no more records
                break
            looping_offset += IN_MAX
        return self.browse(result[offset:limit])._as_query(ordered)

    def _get_read_group_order(self, dict_order, groupby, aggregates):
        order = super()._get_read_group_order(dict_order, groupby, aggregates)
        if groupby == ['record_ref'] and 'record_ref' not in dict_order:
            # most recently active conversations first
            order = f"date:max {dict_order.get('date', 'DESC')}, {order}"
        return order

    def _web_read_group_groupby_formatter(self, groupby_spec, values):
        """ Label conversation groups with their record name and type, and
        restrict them on (model, res_id) to benefit from its index. """
        if groupby_spec != 'record_ref':
            return super()._web_read_group_groupby_formatter(groupby_spec, values)
        res_ids_by_model = defaultdict(list)
        for value in filter(None, values):
            model, res_id = value.split(',')
            res_ids_by_model[model].append(int(res_id))

        labels = {}
        for model, res_ids in res_ids_by_model.items():
            if model not in self.env:
                continue
            # sudo: ir.model, and records named like a many2one: readable messages imply readable records
            description = self.env['ir.model'].sudo()._get(model).display_name
            records = self.env[model].sudo().with_context(formatted_display_name=False).browse(res_ids).exists()
            for record in records:
                labels[f'{model},{record.id}'] = f'{record.display_name} ({description})'

        def formatter_record_ref(value):
            if not value:
                return False, Domain('model', '=', False) | Domain('res_id', '=', False)
            model, res_id = value.split(',')
            return labels.get(value, value), Domain('model', '=', model) & Domain('res_id', '=', int(res_id))

        return formatter_record_ref

    def _compute_res_access(self, operation: str):
        assert self.env.su
        field_name = f'res_access_{operation}'

        if not self or not self.browse().sudo(False).has_access(operation):
            self[field_name] = False
            return

        # Non-employee see only messages with a subtype and not internal
        query = self.sudo()._search(self._get_search_domain_share() & Domain('id', 'in', self.ids))
        accessible_messages = self.sudo(False)._filter_accessible_from_query(query, operation)
        accessible_messages[field_name] = True
        (self - accessible_messages)[field_name] = False

    def _search_res_access(self, operation, domain_operator):
        assert self.env.su
        if domain_operator != 'in':
            return NotImplemented
        self = self.sudo(False)  # noqa: PLW0642
        domain = self.env.context.get('search_domain')
        if not isinstance(domain, Domain):
            domain = Domain.TRUE
        else:
            domain = domain.optimize_dynamic(self).map_conditions(lambda c: c if allow_sudo_search(self, c.field_expr) else Domain.TRUE)
        # Non-employee see only messages with a subtype and not internal
        share_domain = self._get_search_domain_share()
        domain = share_domain & domain

        # searching for all messages or a subset of models
        res_model_names = condition_values(self, 'model', domain) or ()
        if operation != 'read' or not (0 < len(res_model_names) <= MAX_COMODELS_FOR_DOMAIN):
            query = super()._search(domain, order='id', bypass_access=True)
            records = self.browse()._filter_accessible_from_query(query, operation)
            # [('id', 'any!', query_with_ids)] is optimized in sec_domain
            return Domain('id', 'any!', records._as_query(ordered=False))

        # search by model and res_id
        model_codomains = Domain.FALSE  # (model = a & res_id in ...) | (model = b & ...)
        env = self.with_context(active_test=False).env
        inverse_field = self.env.context.get('search_from_field')
        if self._fields['res_id'] not in self.env.registry.field_inverses.get(inverse_field, ()):
            inverse_field = None
        for res_model_name in res_model_names:
            if res_model_name not in env:
                continue
            comodel = env[res_model_name]
            codomain = Domain('model', '=', comodel._name)
            comodel_res_ids = condition_values(self, 'res_id', domain.map_conditions(
                lambda cond: codomain & cond if cond.field_expr == 'model' else cond
            ))
            # For each model, build a query with accessible comodel ids.
            # Start with a false domain and at each step:
            # 1. domain_operation is the remaining records
            # 2. update the remaining to remove currently handled records
            # 3. add to comodel_domain, the records with their access rule
            # Then: add known ids for simpler query and optimize with sudo
            # (because the rules are applied with sudo permissions) and search.
            comodel_domain = Domain.FALSE
            comodel_domain_remaining = Domain.TRUE
            only_read = bool(inverse_field)
            for domain_operation, doc_operation in comodel._mail_get_operation_for_mail_message_operation(operation):
                domain_operation, comodel_domain_remaining = (
                    comodel_domain_remaining & domain_operation,
                    comodel_domain_remaining & ~domain_operation,
                )
                comodel_rule = comodel._access_domain(doc_operation)
                if comodel_rule.is_false():
                    only_read = False
                    continue
                if doc_operation == 'read':
                    comodel_rule = Domain.TRUE  # covered by the search below
                else:
                    only_read = False
                comodel_domain |= (domain_operation & comodel_rule)
            if comodel_res_ids is not None:
                comodel_domain &= Domain('id', 'in', comodel_res_ids)
            if not (only_read and inverse_field.model_name == res_model_name):
                # if we only read and we have access
                comodel_domain &= comodel._access_domain('read')
            comodel = comodel.sudo()
            comodel_domain = comodel_domain.optimize_full(comodel)
            query = comodel._search(comodel_domain)
            if query.is_empty():
                continue
            if query.where_clause:
                codomain &= Domain('res_id', 'any!', query)
            model_codomains |= codomain

        partner = self.env.user.partner_id
        # The search domain is only used above to restrict the models and ids
        # to check: the caller already filters on it, repeating it here would
        # only duplicate its conditions in the final query.
        return share_domain & Domain.OR((
            Domain('author_id', '=', partner.id),
            Domain('create_uid', '=', self.env.uid),
            # force an IN condition with a list of values
            Domain('partner_ids', 'any!', partner._as_query()),
            Domain('partner_cc_ids', 'any!', partner._as_query()),
            Domain('notified_partner_ids', 'any!', partner._as_query()),
            # User_notification notified relevant partners, hence covered by
            # 'partner_ids' domain part (which is why it is ok to exclude them
            # complete from records-based domain).
            model_codomains & Domain('message_type', '!=', 'user_notification'),
        ))

    def _get_search_domain_share(self):
        if self.env.user._is_internal():
            return Domain.TRUE
        if self.env.user._is_public():
            return SHARE_DOMAIN & Domain('message_type', '!=', 'user_notification')
        return SHARE_DOMAIN

    def _filter_accessible_from_query(self, query: models.Query, operation: str) -> Self:
        """ Return the subset of ``self`` that satisfies the specific conditions
        for messages. Flush current recordset or the model on empty self.

        Access rules of mail.message:
            - read: if any
                - author_id == pid, uid is the author
                - create_uid == uid, uid is the creator
                - pid is in the recipients (partner_ids + partner_cc_ids)
                - pid has been notified (needaction)
                - uid has access on the related document
            - write: if any
                - author_id == pid, uid is the author
                - pid is in the recipients (partner_ids + partner_cc_ids)
                - pid has been notified (needaction)
                - uid has access on the related document
            - create: if any
                - no model, no res_id (private message)
                - is a user notification (private message)
                - pid in message_follower_ids if model, res_id
                - uid has access on the related document
            - unlink: if
                - uid has access on the related document

        Access on related document is custom custom per model. The rule only
        applies for messages that are not user notifications.

        Global restriction: non employee users cannot see internal messages (aka logs):
        'is_internal' flag on message, 'internal' flag on subtype.
        """
        assert query._model._name == self._name
        if query.is_empty():
            return self.browse()

        # Read the value of messages in order to determine their accessibility.
        # The values are put in 'messages_to_check', and entries are popped
        # once we know they are accessible. At the end, the remaining entries
        # are the invalid ones.
        if self:
            self.flush_recordset(['model', 'res_id', 'author_id', 'create_uid', 'parent_id', 'message_type', 'partner_ids', 'partner_cc_ids'])
        else:
            self.flush_model(['model', 'res_id', 'author_id', 'create_uid', 'parent_id', 'message_type', 'partner_ids', 'partner_cc_ids'])
        self.env['mail.notification'].flush_model(['mail_message_id', 'res_partner_id'])
        pid = self.env.user.partner_id.id

        # Non internal users see only non-private messages
        table = query.table
        if query.limit is None:
            query.limit = MAX_SEARCH_LIMIT
        if operation in ('read', 'write'):
            id_sql = table.id
            query.groupby = id_sql
            # notified: partner_ids or partner_cc_ids or needaction
            query.add_join('LEFT JOIN', 'partner_rel', 'mail_message_res_partner_rel',
                SQL('partner_rel.mail_message_id = %s AND partner_rel.res_partner_id = %s', id_sql, pid))
            query.add_join('LEFT JOIN', 'partner_cc_rel', 'mail_message_res_partner_cc_rel',
                SQL('partner_cc_rel.mail_message_id = %s AND partner_cc_rel.res_partner_id = %s', id_sql, pid))
            query.add_join('LEFT JOIN', 'needaction_rel', 'mail_notification',
                SQL('needaction_rel.mail_message_id = %s AND needaction_rel.res_partner_id = %s', id_sql, pid))
            sql = query.select(*(
                table[fname]
                for fname in ('id', 'model', 'res_id', 'author_id', 'parent_id', 'message_type', 'create_uid')
            ), SQL('bool_or(partner_rel.res_partner_id IS NOT NULL OR partner_cc_rel.res_partner_id IS NOT NULL '
                   'OR needaction_rel.res_partner_id IS NOT NULL) AS notified'))
        elif operation in ('create', 'unlink'):
            sql = query.select(*(
                table[fname]
                for fname in ('id', 'model', 'res_id', 'author_id', 'parent_id', 'message_type')
            ))
        else:
            raise ValueError(_('Wrong operation name (%s)', operation))
        # skip flush which is already done
        self.env.cr.execute(sql)
        messages_to_check = {
            values['id']: values
            for values in self.env.cr.dictfetchall()
        }
        if len(messages_to_check) == MAX_SEARCH_LIMIT:  # avoid out of memory
            raise UserError(self.env._(
                "Too many messages to be processed.\n"
                "Please apply additional filters to reduce the number of potential messages."
            ))
        accessible = self.browse(messages_to_check)
        if not messages_to_check:
            return accessible

        # Author condition (READ, WRITE, CREATE (private))
        if operation == 'read':
            uid = self.env.uid
            messages_to_check = {
                mid: message
                for mid, message in messages_to_check.items()
                if message['author_id'] != pid
                and message['create_uid'] != uid
            }
        elif operation == 'write':
            messages_to_check = {
                mid: message
                for mid, message in messages_to_check.items()
                if message['author_id'] != pid
            }
        elif operation == 'create':
            messages_to_check = {
                mid: message
                for mid, message in messages_to_check.items()
                if message['model'] and message['res_id']
                if message['message_type'] != 'user_notification'
            }

        if not messages_to_check:
            return accessible

        # Recipients condition, for read and write (partner_ids)
        # keep on top, useful for systray notifications
        if operation in ('read', 'write'):
            messages_to_check = {
                mid: message
                for mid, message in messages_to_check.items()
                if not message['notified']
            }
            if not messages_to_check:
                return accessible

        # CRUD: Access rights related to the document
        # {document_model_name: {document_id: message_ids}}
        model_docid_msgids = defaultdict(lambda: defaultdict(list))
        for mid, message in messages_to_check.items():
            if (
                (model := message['model'])
                and (res_id := message['res_id'])
                and message['message_type'] != 'user_notification'
            ):
                model_docid_msgids[model][res_id].append(mid)

        for mid in _find_allowed_doc_ids(self.env, model_docid_msgids, operation):
            messages_to_check.pop(mid)

        if not messages_to_check:
            return accessible

        # Parent condition, for create (check for received notifications for the created message parent)
        if operation == 'create':
            parent_ids_msg_ids = defaultdict(list)
            for mid, message in messages_to_check.items():
                if message.get('parent_id'):
                    parent_ids_msg_ids[message['parent_id']].append(mid)
            if parent_ids_msg_ids:
                query = SQL(
                    """ SELECT m.id, m.model, m.res_id
                          FROM mail_message m
                          JOIN (
                                SELECT mail_message_id
                                  FROM mail_message_res_partner_rel
                                 WHERE res_partner_id = %s
                                   AND mail_message_id = ANY (%s)
                                 UNION
                                SELECT mail_message_id
                                  FROM mail_message_res_partner_cc_rel
                                 WHERE res_partner_id = %s
                                   AND mail_message_id = ANY (%s)
                               ) notified ON notified.mail_message_id = m.id
                         WHERE m.message_type != 'user_notification' """,
                    pid, list(parent_ids_msg_ids), pid, list(parent_ids_msg_ids),
                )
                for parent_id, parent_model, parent_res_id in self.env.execute_query(query):
                    for mid in parent_ids_msg_ids[parent_id]:
                        message = messages_to_check[mid]
                        if (message["model"], message["res_id"]) == (parent_model, parent_res_id):
                            messages_to_check.pop(mid)

            if not messages_to_check:
                return accessible

        return accessible - self.browse(messages_to_check)

    def _make_access_error_message(self, operation, domain):
        if not domain.is_false():
            return AccessError(self.env._(
                "The requested operation cannot be completed due to security restrictions. "
                "Please contact your system administrator.\n\n"
                "(Document type: %(type)s, Operation: %(operation)s)\n\n"
                "Records: %(records)s, User: %(user)s",
                type=self._description,
                operation=operation,
                records=self.ids[:6],
                user=self.env.uid,
            ))
        return super()._make_access_error_message(operation, domain)

    def _get_with_access(self, mode="read", **kwargs):
        if not self:
            return self
        # access params are document-specific: check them for every model
        # sudo: mail.message - check parameters whatever actual user rights
        for res_model in set(self.sudo().mapped('model')) if kwargs else ():
            if invalid := (set(kwargs) - self.env[res_model or 'mail.thread']._get_allowed_access_params()):
                raise ValueError(f"Invalid parameters to _get_with_access: {invalid}")

        if self.env.user._is_admin():
            return self
        valid = self.sudo(False)._filtered_access(mode)
        # document-based access follows '_search_res_access': shared messages only, never private notifications
        # sudo: mail.message - filtering on fields only, access is checked below
        candidates = (self - valid).sudo().filtered_domain(
            Domain('model', '!=', False)
            & Domain('message_type', '!=', 'user_notification')
            & self._get_search_domain_share()
        )
        for res_model, model_messages in candidates.grouped('model').items():
            if res_ids := set(model_messages.filtered('res_id').mapped('res_id')):
                # note that this is still sequential (per document), currently ok
                # as mostly called on 1 message - batch only for specific public
                # access, where message count should be low
                threads_su = self.env[res_model].browse(res_ids).sudo().exists()
                messages_by_res_id = model_messages.grouped('res_id')
                for domain, access_mode in threads_su._mail_get_operation_for_mail_message_operation(mode):
                    matching_su = threads_su.filtered_domain(domain)
                    threads_su -= matching_su
                    for thread_su in matching_su:
                        if self.env[res_model]._get_thread_with_access(thread_su.id, mode=access_mode, **kwargs):
                            valid |= messages_by_res_id[thread_su.id]
        return self & valid  # keep caller env (sudo), as access is checked

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            if not (self.env.su or self.env.user.has_group('base.group_user')):
                values.pop('author_id', None)
                values.pop('email_from', None)
                self = self.with_context({k: v for k, v in self.env.context.items() if k not in ['default_author_id', 'default_email_from']})  # noqa: PLW0642
            if 'email_from' not in values:  # needed to compute reply_to
                _author_id, email_from = self.env['mail.thread']._message_compute_author(values.get('author_id'), email_from=None)
                values['email_from'] = email_from
            if not values.get('message_id'):
                values['message_id'] = self._get_message_id(values)
            if 'reply_to' not in values:
                values['reply_to'] = self._get_reply_to(values)

            if not values.get('attachment_ids', True):
                # pop empty values
                del values['attachment_ids']
            # extract base64 images
            if 'body' in values:
                Attachments = self.env['ir.attachment'].with_context(clean_context(self.env.context))
                data_to_url = {}
                def base64_to_boundary(match):
                    key = match.group(2)
                    if not data_to_url.get(key):
                        name = match.group(4) if match.group(4) else 'image%s' % len(data_to_url)
                        try:
                            attachment = Attachments.create({
                                'name': name,
                                'raw': match.group(2),
                                'res_model': values.get('model'),
                                'res_id': values.get('res_id'),
                            })
                        except binascii_error:
                            _logger.warning("Impossible to create an attachment out of badly formated base64 embedded image. Image has been removed.")
                            return match.group(3)  # group(3) is the url ending single/double quote matched by the regexp
                        else:
                            attachment.generate_access_token()
                            attachments = values.setdefault('attachment_ids', [])
                            attachments.append((4, attachment.id))
                            data_to_url[key] = ['/web/image/%s?access_token=%s' % (attachment.id, attachment.access_token), name, attachment.id]
                    # data-attachment-id helps identify image attachments that are already inserted in the body
                    # this is notably used to avoid displaying them twice in the chatter
                    return f'{data_to_url[key][0]}{match.group(3)} alt="{data_to_url[key][1]}" data-attachment-id="{data_to_url[key][2]}"'
                values['body'] = _image_dataurl.sub(base64_to_boundary, values['body'] or '')

        messages = super().create(vals_list)

        # link back attachments to records, to filter out attachments linked to
        # the same records as the message (considered as ok if message is ok)
        # and check rights on other documents
        attachments_tocheck = self.env['ir.attachment']
        doc_to_attachment_ids = defaultdict(set)
        if all(isinstance(command, int) or command[0] in (4, 6)
               for values in vals_list
               for command in values.get('attachment_ids', ())):
            for values in vals_list:
                message_attachment_ids = set()
                for command in values.get('attachment_ids', ()):
                    if isinstance(command, int):
                        message_attachment_ids.add(command)
                    elif command[0] == 6:
                        message_attachment_ids |= set(command[2])
                    else:  # command[0] == 4:
                        message_attachment_ids.add(command[1])
                if message_attachment_ids:
                    key = (values.get('model'), values.get('res_id'))
                    doc_to_attachment_ids[key] |= message_attachment_ids

            attachment_ids_all = {
                attachment_id
                for doc_attachment_ids in doc_to_attachment_ids
                for attachment_id in doc_attachment_ids
            }
            AttachmentSudo = self.env['ir.attachment'].sudo().with_prefetch(list(attachment_ids_all))
            for (model, res_id), doc_attachment_ids in doc_to_attachment_ids.items():
                # check only attachments belonging to another model, access already
                # checked on message for other attachments
                attachments_tocheck += AttachmentSudo.browse(doc_attachment_ids).filtered(
                    lambda att: att.res_model != model or att.res_id != res_id
                ).sudo(False)
        else:
            attachments_tocheck = messages.attachment_ids  # fallback on read if any unknown command
        if attachments_tocheck:
            attachments_tocheck.check_access('read')

        messages.filtered(lambda msg: msg._is_thread_message() and msg.message_type != 'user_notification')._invalidate_documents()

        return messages

    def write(self, vals):
        if not (self.env.su or self.env.user.has_group('base.group_user')):
            vals.pop('author_id', None)
            vals.pop('email_from', None)
        record_changed = {'message_type', 'model', 'res_id'} & vals.keys()
        if record_changed and not (self.env.su or self.env.user._is_system()):
            raise AccessError(_("Only administrators can modify 'model', 'res_id' and 'message_type' fields."))
        if record_changed:
            self._invalidate_documents()
        res = super().write(vals)
        if vals.get('attachment_ids'):
            self.attachment_ids.check_access('read')
        if 'notification_ids' in vals or record_changed:
            self._invalidate_documents()
        return res

    def unlink(self):
        messages_by_partner = defaultdict(lambda: self.env['mail.message'])
        partners_with_user = (self.partner_ids | self.partner_cc_ids).filtered('user_ids')
        for elem in self:
            for partner in (
                (elem.partner_ids | elem.partner_cc_ids) & partners_with_user | elem.notification_ids.author_id
            ):
                messages_by_partner[partner] |= elem
        # Notify front-end of messages deletion for partners having a user
        for partner, messages in messages_by_partner.items():
            partner._bus_send("mail.message/delete", {"message_ids": messages.ids})
        return super().unlink()

    def _delete_extra(self):
        # cascade-delete attachments that are directly attached to the message (should only happen
        # for mail.messages that act as parent for a standalone mail.mail record).
        yield from super()._delete_extra()
        ids = set(self._ids)
        yield self.attachment_ids.filtered(
            lambda attach: attach.res_model == 'mail.message' and (attach.res_id in ids or not attach.res_id)
        )

    def export_data(self, fields_to_export):
        if not (self.env.su or self.env.user._is_admin()):
            raise AccessError(_("Only administrators are allowed to export mail message"))

        return super().export_data(fields_to_export)

    # ------------------------------------------------------
    # ACTIONS
    # ----------------------------------------------------

    def action_open_document(self):
        """ Opens the related record based on the model and ID, highlighting
        the message in its chatter (or in its chat window for channels). """
        self.ensure_one()
        if self.model == 'discuss.channel':
            channel = self.env['discuss.channel'].browse(self.res_id)
            return (
                Store()
                .add(channel, "_store_open_chat_window_fields")
                .add(channel, {"highlightMessage": self.id})
                .get_client_action()
            )
        action = self.env[self.model].browse(self.res_id).get_record_default_action()
        action['context'] = {**action.get('context', {}), 'highlight_message_id': self.id}
        return action

    # ------------------------------------------------------
    # DISCUSS API
    # ------------------------------------------------------

    @api.model
    def mark_all_as_read(self, domain=None):
        # not really efficient method: it does one db request for the
        # search, and one for each message in the result set to mark as read the
        # current notifications from the relation.
        notif_domain = [
            ('res_partner_id', '=', self.env.user.partner_id.id),
            ('read_date', '=', False)]
        if domain:
            messages = self.search(domain)
            messages.set_message_done()
            return messages.ids

        notifications = self.env['mail.notification'].sudo().search_fetch(notif_domain, ['mail_message_id'])
        notifications.write({'read_date': self.env.cr.now()})

        self.env.user._bus_send(
            "mail.message/mark_as_read",
            {
                "message_ids": notifications.mail_message_id.ids,
                "needaction_inbox_counter": self.env.user.partner_id._get_needaction_count(),
            },
        )
        return notifications.mail_message_id.ids

    def set_message_done(self):
        """ Remove the needaction from messages for the current partner. """
        partner_id = self.env.user.partner_id
        notifications = self.env['mail.notification'].sudo().search_fetch([
            ('mail_message_id', 'in', self.ids),
            ('res_partner_id', '=', partner_id.id),
            ('read_date', '=', False),
        ], ['mail_message_id'])
        if not notifications:
            return
        notifications.write({'read_date': self.env.cr.now()})
        # notifies changes in messages through the bus.
        self.env.user._bus_send(
            "mail.message/mark_as_read",
            {
                "message_ids": notifications.mail_message_id.ids,
                "needaction_inbox_counter": self.env.user.partner_id._get_needaction_count(),
            },
        )

    def mark_as_unread(self):
        """Sets the needaction on the messages for the current partner"""
        notifications = self.env["mail.notification"].search([
            ("mail_message_id", "in", self.ids),
            ("res_partner_id", "=", self.env.user.partner_id.id),
            ("notification_type", "=", "inbox"),
        ])
        if not notifications:
            return
        notifications.write({"read_date": False})
        Store(
            self.env.user,
            notification_type="mail.message/mark_as_unread",
            notification_payload={"message_ids": notifications.mail_message_id.ids},
        ).add(notifications.mail_message_id, "_store_message_fields")

    @api.model
    def _message_fetch(
        self, domain, *, thread=None, search_term=None, search_filter=None, before=None,
        after=None, around=None, exclude_ids=None, limit=30,
    ):
        """Fetch the messages matching `domain` (and `thread`), newest first.

        Pages are relative to a reference message id: `before`/`after` (excluded) give the
        `limit` closest older/newer messages, `around` (included in the older half) gives half
        of `limit` on each side. `exclude_ids` are skipped.
        """
        res = {}
        domain = Domain(True if domain is None else domain)
        if exclude_ids:
            domain &= Domain("id", "not in", exclude_ids)
        if thread:
            domain &= (
                Domain("res_id", "=", thread.id)
                & Domain("model", "=", thread._name)
                & Domain("message_type", "!=", "user_notification")
            )
        is_filtered = search_filter in MESSAGE_SEARCH_FILTERS
        if is_filtered:
            def subtype_domain(xmlid):
                return Domain("subtype_id", "=", self.env["ir.model.data"]._xmlid_to_res_id(xmlid))
            if search_filter == "messages":
                domain &= (
                    subtype_domain("mail.mt_comment")
                    & Domain("message_type", "in", ("comment", "email"))
                )
            elif search_filter == "notes":
                domain &= (
                    subtype_domain("mail.mt_note")
                    & Domain("message_type", "=", "comment")
                )
            elif search_filter == "activities":
                domain &= subtype_domain("mail.mt_activities")
            else:  # changes
                domain &= Domain("message_type", "=", "tracking")
        if search_term:
            # we replace every space by a % to avoid hard spacing matching
            search_term = search_term.replace(" ", "%")
            attachment_domain = Domain("name", "ilike", search_term)
            if thread:
                attachment_domain &= (
                    Domain("res_model", "=", thread._name) & Domain("res_id", "=", thread.id)
                ) | Domain("res_model", "=", "mail.message")
            message_domain = Domain.OR([
                # any!: access to attachment is allowed if you have access to the parent model
                Domain("attachment_ids", "any!", attachment_domain),
                # any!: the author is shown on every message the user can read
                Domain("author_id", "any!", Domain("name", "ilike", search_term)),
                Domain("author_guest_id", "any!", Domain("name", "ilike", search_term)),
                [("body", "ilike", escape(search_term, quote=False))],
                [("subject", "ilike", search_term)],
                [("subtype_id.description", "ilike", search_term)],
            ])
            message_domain |= Domain("id", "in", self._message_fetch_poll_messages(domain, search_term).ids)
            domain &= message_domain
        if around is not None:
            messages_before = self.search(domain & Domain('id', '<=', around), limit=limit // 2, order="id DESC")
            messages_after = self.search(domain & Domain('id', '>', around), limit=limit // 2, order='id ASC')
            return {**res, "messages": (messages_after + messages_before).sorted('id', reverse=True)}
        if before:
            domain &= Domain('id', '<', before)
        if after is not None:
            domain &= Domain('id', '>', after)
        res["messages"] = self.search(domain, limit=limit, order="id ASC" if after is not None else "id DESC")
        if after is not None:
            res["messages"] = res["messages"].sorted('id', reverse=True)
        return res

    def _message_fetch_poll_messages(self, domain, search_term):
        # Avoid scanning all polls when there is no message domain to restrict the search.
        if domain == Domain.TRUE:
            return self.env["mail.message"]
        start_poll_domain = Domain.OR([
            [("poll_question", "ilike", search_term)],
            [("option_ids.option_label", "ilike", search_term)],
        ])
        end_poll_domain = Domain.OR([
            [("poll_question", "ilike", search_term)],
            [("winning_option_id.option_label", "ilike", search_term)],
        ])
        # sudo: mail.poll - polls of accessible messages; end matches are a subset of start ones
        start_poll_ids = self.env["mail.poll"].sudo().search(
            Domain.OR([
                [("start_message_id", "any", domain)],
                [("end_message_id", "any", domain)],
            ])
            & start_poll_domain,
        )
        end_poll_ids = start_poll_ids.filtered_domain(end_poll_domain)
        return start_poll_ids.start_message_id | end_poll_ids.end_message_id

    def _message_reaction(self, content, action, partner, guest, store: Store = None):
        self.ensure_one()
        # search for existing reaction
        domain = [
            ("message_id", "=", self.id),
            ("partner_id", "=", partner.id),
            ("guest_id", "=", guest.id),
        ]
        if content:
            domain.append(("content", "=", content))
        reaction = self.env["mail.message.reaction"].search(domain, limit=1)

        # create/unlink reaction if necessary
        if action == "add" and not reaction:
            create_values = {
                "message_id": self.id,
                "content": content,
                "partner_id": partner.id,
                "guest_id": guest.id,
            }
            self.env["mail.message.reaction"].create(create_values)
        if action == "remove" and reaction:
            content = reaction.content
            reaction.unlink()
        if store:
            # fill the store to use for non logged in portal users in mail_message_reaction()
            store.add(self, "_store_reaction_group_fields", fields_params={"content": content})
        # send the reaction group to bus for logged in users
        self._bus_send_reaction_group(content)

    def _bus_send_reaction_group(self, content):
        store = Store(bus_channel=self)
        store.add(self, "_store_reaction_group_fields", fields_params={"content": content})

    def _store_reaction_group_fields(self, res: Store.FieldList, *, content=None):
        """Build field list to group reactions by content for each message.

        This is an optimization to avoid sending all reactions individually,
        which does not scale. The group is described by the model
        MessageReactions in the JS side, and it is linked through the field
        reactions of the message model.

        When content is empty, all reactions are included. When content is
        given, only the reactions matching this content are included. This is
        useful to avoid re-sending all groups in flows where only one group is
        impacted, like when adding or removing a reaction.
        """
        # sudo: mail.message - reading reactions on accessible message is allowed
        messages_sudo = res.records.sudo()
        filter_content = content is not None
        if filter_content:
            group_domain = [("message_id", "in", messages_sudo.ids), ("content", "=", content)]
            reactions = messages_sudo.env["mail.message.reaction"].search_fetch(group_domain)
        else:
            reactions = messages_sudo.reaction_ids
        reactions_by_message = defaultdict(self.env["mail.message.reaction"].browse)
        reactions_by_message.update(reactions.grouped("message_id"))
        res.many(
            "reactions",
            [],
            mode="ADD" if filter_content else "REPLACE",
            predicate=lambda m: not filter_content or m in reactions_by_message,
            version=False,
            value=lambda m: [
                {
                    "content": content,
                    "count": len(reactions),
                    "guests": reactions.guest_id.ids,
                    "message": reactions.message_id.id,
                    "partners": reactions.partner_id.ids,
                    "sequence": min(reactions.ids),
                }
                for content, reactions in reactions_by_message[m].grouped("content").items()
            ],
        )
        if filter_content:
            res.many(
                "reactions",
                [],
                mode="DELETE",
                predicate=lambda m: m not in reactions_by_message,
                value=lambda m: {"message": m.id, "content": content},
                version=False,
            )
        res.many(
            "reaction_ids",
            lambda res: (
                res.one(
                    "partner_id",
                    "_store_avatar_fields",
                    dynamic_fields=lambda res, reaction: (
                        reaction.message_id._store_partner_name_dynamic_fields(res),
                    ),
                    only_data=True,
                ),
                res.one("guest_id", "_store_avatar_fields", only_data=True),
            ),
            only_data=True,
            predicate=lambda m: m in reactions_by_message,
            value=lambda m: reactions_by_message[m],
        )

    # ------------------------------------------------------
    # STORE / NOTIFICATIONS
    # ------------------------------------------------------

    def _store_message_fields(
        self,
        res: Store.FieldList,
        *,
        format_reply=True,
        chatter_fields=False,
        inbox_fields=False,
        followers: Store.LazyValue[MailFollowers] = None,
    ):
        """
        :param format_reply: if True, also get data about the parent message if it exists.
            Only makes sense for discuss channel.

        :param inbox_fields: if True, also add inbox fields: followers of the current target for
            each thread of each message as well as module icon and priority fields.
            Only applicable if ``res.target`` is a specific user.

        :param chatter_fields: forwarded to _store_attachment_fields

        :param followers: if given, use this pre-computed list of followers instead of fetching
            them. It lessen query count in some optimized use cases.
            Only applicable if ``inbox_fields`` is True.
        """
        # sudo: mail.message - reading attachments on accessible message is allowed
        res.many(
            "attachment_ids",
            "_store_attachment_fields",
            sort="id",
            dynamic_fields="_store_attachment_dynamic_fields",
            sudo=True,
            fields_params={"chatter_fields": chatter_fields},
        )
        # sudo: mail.message: access to author_guest_id is allowed
        res.one("author_guest_id", "_store_avatar_fields", sudo=True)
        # sudo: mail.message: access to author_id is allowed
        res.one(
            "author_id",
            lambda res: (
                res.attr("is_company"),
                res.one("main_user_id", ["partner_id", "share"], version=False),
                res.from_method("_store_avatar_fields"),
            ),
            dynamic_fields="_store_author_dynamic_fields",
            sudo=True,
        )
        res.extend(["body", "create_date", "date"])
        res.attr(
            "email_from",
            predicate=lambda m: res.is_for_internal_users()
            or (not m.author_id and not m.author_guest_id),
        )
        # keep "model" for iOS app
        res.extend(["incoming_email_cc", "incoming_email_to", "message_type", "model"])
        # sudo: res.partner: reading limited data of recipients is acceptable
        res.many(
            "partner_ids",
            lambda res: res.from_method("_store_avatar_fields"),
            dynamic_fields="_store_partner_name_dynamic_fields",
            sort="id",
            sudo=True,
        )
        res.many(
            "partner_cc_ids",
            lambda res: res.from_method("_store_avatar_fields"),
            dynamic_fields="_store_partner_name_dynamic_fields",
            predicate=lambda m: m.model != "discuss.channel",
            sort="id",
            sudo=True,
        )
        res.attr("pinned_at")
        res.from_method("_store_reaction_group_fields")
        res.attr(
            "reply_to",
            predicate=lambda m: res.is_for_internal_users()
            or (not m.author_id and not m.author_guest_id)
        )
        # keep "record_name" and "res_id" for iOS app
        res.extend(["record_name", "res_id"])
        # sudo - mail.poll: reading poll of accessible message is allowed.
        res.many(
            "started_poll_ids",
            "_store_poll_fields",
            fields_params={"with_start_message_id": False},
            predicate=lambda m: m.has_poll,
            sudo=True,
        )
        res.many("ended_poll_ids", "_store_poll_fields", predicate=lambda m: m.has_poll, sudo=True)
        res.attr("subject")
        # sudo: mail.message.subtype - reading subtype on accessible message is allowed
        res.one("subtype_id", ["description"], sudo=True)
        res.attr("write_date")
        self._store_linked_messages_fields(res)
        self._store_message_link_previews_fields(res)
        if res.is_for_internal_users():
            # sudo - mail.notification: internal users can access notifications.
            res.many(
                "notification_ids",
                "_store_notification_fields",
                sudo=True,
            )

        scheduled_dt_by_msg = defaultdict(bool)
        if self:
            schedulers = self.env["mail.message.schedule"].sudo().search([("mail_message_id", "in", self.ids)])
            for scheduler in schedulers:
                scheduled_dt_by_msg[scheduler.mail_message_id.id] = scheduler.scheduled_datetime
        record_by_message = self._record_by_message()
        records = record_by_message.values()
        non_channel_records = [record for record in records if record._name != "discuss.channel"]
        target_user = res.target_user()
        follower_by_record_and_partner = defaultdict(self.env["mail.followers"].browse)
        if target_user and inbox_fields and non_channel_records:
            if followers is None:
                domain = Domain.OR(
                    [("res_model", "=", model), ("res_id", "in", [r.id for r in records])]
                    for model, records in groupby(non_channel_records, key=lambda r: r._name)
                )
                domain &= Domain("partner_id", "=", target_user.partner_id.id)
                # sudo: mail.followers - reading followers of current partner
                followers = self.env["mail.followers"].sudo().search(domain)
            else:
                followers = followers.get(self.env)
            for follower in followers:
                follower_by_record_and_partner[
                    self.env[follower.res_model].browse(follower.res_id),
                    follower.partner_id,
                ] = follower
        res.one(
            "thread",
            lambda res: (
                # sudo: mail.thread - if mentionned in a non accessible thread, name is allowed
                res.attr("display_name", sudo=True, version=False),
                res.attr(
                    "has_mail_thread",
                    lambda t: isinstance(t, self.env.registry["mail.thread"]),
                    version=False,
                ),
                res.attr(
                    "module_icon",
                    lambda t: modules.module.get_module_icon(t._original_module),
                    predicate=lambda t: inbox_fields and t._original_module,
                    version=False,
                ),
                res.one(
                    "selfFollower",
                    ["is_active", "partner_id"],
                    predicate=lambda t: target_user
                    and inbox_fields
                    and t._name != "discuss.channel",
                    value=lambda t: follower_by_record_and_partner[t, target_user.partner_id],
                    version=False,
                ),
                res.attr(
                    "priority",
                    value=lambda t: t[t._priority_field],
                    predicate=lambda t: inbox_fields and hasattr(t, "_priority_field"),
                    sudo=True,
                    version=lambda t: t.write_date,
                ),
                res.attr(
                    "priority_definition",
                    predicate=lambda t: inbox_fields and hasattr(t, "_priority_field"),
                    value=lambda t: t.fields_get([t._priority_field], ["selection"])[t._priority_field]["selection"],
                    version=False,
                ),
            ),
            as_thread=True,
            value=record_by_message.get,
            version=lambda m: m.write_date,
        )
        if res.is_for_current_user():
            res.attr("is_bookmarked", version=False)

        def default_subject(message):
            if record := record_by_message.get(message):
                if hasattr(record, "_message_compute_subject"):
                    # sudo: if mentionned in a non accessible thread, user should be able to see the subject
                    return record.sudo()._message_compute_subject()
                return message.record_name
            return False

        res.attr("default_subject", default_subject, version=False)
        res.attr("scheduledDatetime", lambda m: scheduled_dt_by_msg[m], version=False)
        res.attr(
            "incoming_email_cc",
            lambda message: tools.mail.email_split_tuples(message.incoming_email_cc),
            predicate=lambda message: message.incoming_email_cc,
            version=lambda m: m.write_date,
        )
        res.attr(
            "incoming_email_to",
            lambda message: tools.mail.email_split_tuples(message.incoming_email_to),
            predicate=lambda message: message.incoming_email_to,
            version=lambda m: m.write_date,
        )
        if res.is_for_current_user():

            def needaction(message):
                # sudo: mail.message - checking whether there is a notification for the current user is acceptable
                return not message.env.user._is_public() and bool(
                    message.sudo().notification_ids.filtered(
                        lambda n: not n.read_date
                        and n.res_partner_id == message.env.user.partner_id,
                    ),
                )

            def needaction_done(message):
                # sudo: mail.message - checking whether there is a notification for the current user is acceptable
                return not message.env.user._is_public() and bool(
                    message.sudo().notification_ids.filtered(
                        lambda n: n.read_date
                        and n.res_partner_id == message.env.user.partner_id,
                    ),
                )

            res.attr("needaction", needaction, version=False)
            res.attr("needaction_done", needaction_done, version=False)

        # Add extras at the end to guarantee order in result. In particular, the parent message
        # needs to be after the current message (client code assuming the first received message is
        # the one just posted for example, and not the message being replied to).
        self._store_extra_fields(res, format_reply=format_reply)

    def _store_message_link_previews_fields(self, res: Store.FieldList):
        res.many(
            "message_link_preview_ids",
            "_store_message_link_preview_fields",
            value=lambda m: m.sudo().message_link_preview_ids.filtered(
                lambda message_link_preview: not message_link_preview.is_hidden,
            ),
            sort=lambda message_link_preview: (
                message_link_preview.sequence,
                message_link_preview.id,
            ),
        )

    def _store_author_dynamic_fields(self, res: Store.FieldList):
        self._store_partner_name_dynamic_fields(res)

    def _store_partner_name_dynamic_fields(self, res: Store.FieldList):
        res.attr("name")

    def _store_attachment_dynamic_fields(self, attachment_res: Store.FieldList):
        if attachment_res.is_for_current_user() and self.is_current_user_or_guest_author:
            attachment_res.from_method("_store_ownership_fields")

    def _store_linked_messages_fields(self, res: Store.FieldList):
        """Add the messages that are referenced by the current message's body to the given store.
        This method should only return message data that are not sensitive to be broadcasted to
        other users, as it doesn't check res.target by simplicity and the target might not
        necessarily have permission to read the linked messages."""
        rec_by_m = self.linked_message_ids._record_by_message()
        res.many(
            "linked_message_ids",
            lambda res: (
                res.extend(["model", "res_id"]),
                # sudo: mail.thread - reading record name of accessible message is acceptable
                res.one(
                    "thread",
                    lambda res: res.attr("display_name", version=False),
                    value=rec_by_m.get,
                    as_thread=True,
                    sudo=True,
                    version=lambda m: m.write_date,
                ),
            ),
            only_data=True,
        )

    def _store_extra_fields(self, res: Store.FieldList, *, format_reply):
        pass

    def _store_notification_fields(self, res: Store.FieldList):
        """Returns the current messages and their corresponding notifications in
        the format expected by the web client.

        Notifications hold the information about each recipient of a message: if
        the message was successfully sent or if an exception or bounce occurred.
        """
        res.extend(["author_id", "author_guest_id", "body", "date", "message_type"])
        res.many(
            "notification_ids",
            "_store_notification_fields",
            value=lambda m: m.notification_ids._filtered_for_web_client(),
        )
        res.one("thread", "_store_model_name_fields", as_thread=True, version=lambda m: m.write_date)

    def _notify_message_notification_update(self):
        """Send bus notifications to update status of notifications in the web
        client. Purpose is to send the updated status per author."""
        messages = self.env['mail.message']
        record_by_message = self._record_by_message()
        for message in self:
            # Check if user has access to the record before displaying a notification about it.
            # In case the user switches from one company to another, it might happen that they don't
            # have access to the record related to the notification. In this case, we skip it.
            # YTI FIXME: check allowed_company_ids if necessary
            if record := record_by_message.get(message):
                try:
                    if record.has_access('read'):
                        _dummy = record.display_name  # access anything to make sure record exists
                        messages += message
                except (MissingError):
                    # record has been removed from db without cascading notif -> avoid crash at least
                    continue
        messages_per_partner = defaultdict(lambda: self.env['mail.message'])
        for message in messages:
            if not self.env.user._is_public():
                messages_per_partner[self.env.user.partner_id] |= message
            if message.author_id and not any(user._is_public() for user in message.author_id.with_context(active_test=False).user_ids):
                messages_per_partner[message.author_id] |= message
        for partner, messages in messages_per_partner.items():
            if user := partner.main_user_id:
                store = Store(bus_channel=user)
                user_messages = messages.with_user(user)._filtered_access('read')
                store.add(user_messages, "_store_notification_fields")

    def _bus_channels(self):
        return self.env.user._bus_channels()

    # ------------------------------------------------------
    # TOOLS
    # ------------------------------------------------------

    def _filter_empty(self):
        """ Return subset of "void" messages """
        return self.filtered_domain(self._get_empty_domain()).filtered(
            lambda m: tools.is_html_empty(m.body)
        )

    def _get_empty_domain(self):
        """Return a domain matching messages considered empty."""
        return (
            Domain("attachment_ids", "=", False)
            & (
                Domain("body", "in", [False, ""])
                | Domain("body", "=like", '<span class="o-mail-Message-edited"%></span>')
            )
            & Domain("ended_poll_ids", "=", False)
            & Domain("started_poll_ids", "=", False)
            & Domain("subtype_id.description", "=", False)
        )

    @api.model
    def _get_reply_to(self, values):
        """ Return a specific reply_to for the document """
        author_id = values.get('author_id', self.default_get(['author_id']).get('author_id'))
        model = values.get('model', self.default_get(['model']).get('model'))
        res_id = values.get('res_id', self.default_get(['res_id']).get('res_id'))
        email_from = values.get('email_from')
        records = None
        if model and res_id and self.browse()._is_thread_message(thread=self.env[model].browse(res_id)):
            records = self.env[model].browse([res_id])
        else:
            records = self.env[model] if model else self.env['mail.thread']
        return records.sudo()._notify_get_reply_to(default=email_from, author_id=author_id)[res_id or False]  # False is key for 'norecord'

    @api.model
    def _get_message_id(self, values):
        model = values.get('model', self.default_get(['model']).get('model'))
        res_id = values.get('res_id', self.default_get(['res_id']).get('res_id'))
        if values.get('reply_to_force_new', False) is True:
            message_id = tools.mail.generate_tracking_message_id('reply_to')
        elif model and res_id and self.browse()._is_thread_message(thread=self.env[model].browse(res_id)):
            message_id = tools.mail.generate_tracking_message_id('%(res_id)s-%(model)s' % values)
        else:
            message_id = tools.mail.generate_tracking_message_id('private')
        return message_id

    def _is_thread_message(self, thread=None):
        """ Tool method to compute thread validity in notification methods.
        Thread message has a model and a res_id. """
        res_model = self.model if self else (thread and thread._name)
        res_id = self.res_id if self else (thread and thread.ids and thread.ids[0])
        return bool(res_id) if (res_model and res_model != 'mail.thread') else False

    def _invalidate_documents(self):
        """ Invalidate the cache of the documents followed by ``self``. """
        fnames = ['message_ids', 'message_needaction', 'message_needaction_counter']
        self.flush_recordset(['model', 'res_id'])
        # collect documents before invalidating: invalidating 'message_ids' also
        # drops its inverse 'mail.message.res_id' from cache, for all messages
        res_ids_by_model = defaultdict(set)
        for message in self:
            if message.model and message.model in self.pool and message.res_id:
                res_ids_by_model[message.model].add(message.res_id)
        for model_name, res_ids in res_ids_by_model.items():
            if to_invalidate := [f for f in fnames if f in self.env[model_name]._fields]:
                self.env[model_name].browse(res_ids).invalidate_recordset(to_invalidate)

    def _records_by_model_name(self):
        ids_by_model = defaultdict(OrderedSet)
        prefetch_ids_by_model = defaultdict(OrderedSet)
        prefetch_messages = self | self.browse(self._prefetch_ids)
        # prefetch read in sudo because we may have access to only part of the prefetch
        for message in prefetch_messages.sudo().filtered(lambda m: m.model and m.res_id):
            target = ids_by_model if message in self else prefetch_ids_by_model
            target[message.model].add(message.res_id)
        return {
            model_name: self.env[model_name].browse(ids)
            .with_prefetch(tuple(ids | prefetch_ids_by_model[model_name]))
            for model_name, ids in ids_by_model.items()
        }

    def _record_by_message(self):
        records_by_model_name = self._records_by_model_name()
        return {
            message: self.env[message.model].browse(message.res_id)
            .with_prefetch(records_by_model_name[message.model]._prefetch_ids)
            for message in self.filtered(lambda m: m.model and m.res_id)
        }


MailMessage._search_res_access.__override__ = False  # whitelist super()
