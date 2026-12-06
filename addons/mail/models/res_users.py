# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict
import contextlib
from datetime import datetime, timedelta
from typing import NamedTuple

from babel.dates import format_skeleton, format_time

from odoo import _, api, Command, fields, models, modules, tools
from odoo.exceptions import UserError
from odoo.http import request
from odoo.tools import babel_locale_parse, email_normalize, format_date, get_lang, split_every
from odoo.tools.misc import limited_field_access_token
from odoo.addons.base.models.res_users import NO_GROUP_CHANGE_LOG
from odoo.addons.mail.tools.discuss import Store


class OutOfOfficePeriod(NamedTuple):
    """A period a user is out of office, in naive UTC: no ``start`` when in progress, no ``back``
    when the return is unknown. ``back_in_afternoon`` has no return time to show, and
    ``whole_day`` no start time: it starts with a whole day off."""
    start: datetime | bool
    back: datetime | bool
    back_in_afternoon: bool = False
    whole_day: bool = False


class ResUsers(models.Model):
    """ Update of res.users class
        - add a preference about sending emails about notifications
        - make a new user follow itself
        - add a welcome message
        - add suggestion preference
    """
    _name = "res.users"
    _inherit = ['mail.thread', 'mail.activity.mixin', 'res.users']
    _mail_post_access = 'read'

    name = fields.Char(tracking=1)
    email = fields.Char(tracking=2)
    phone = fields.Char(tracking=3)
    login = fields.Char(tracking=4)

    role_ids = fields.Many2many(
        "res.role",
        relation="res_role_res_users_rel",
        string="User Roles",
        help="Users are notified whenever one of their roles is @-mentioned in a conversation.",
    )
    can_edit_role = fields.Boolean(compute="_compute_can_edit_role")
    notification_type = fields.Selection([
        ('email', 'By Emails'),
        ('inbox', 'In Odoo')],
        'Notification', required=True, default='email',
        compute='_compute_notification_type', inverse='_inverse_notification_type', store=True,
        user_writeable=True,
        help="How notifications for document messages and system updates are delivered:\n"
             "- By email: Notifications are sent to your email address.\n"
             "- In Odoo: Notifications appear in your Odoo inbox.")
    presence_ids = fields.One2many("mail.presence", "user_id", groups="base.group_system")
    status_message = fields.Char("Status Message", size=100, copy=False, user_writeable=True)
    # OOO management
    out_of_office_from = fields.Datetime(user_writeable=True)
    out_of_office_to = fields.Datetime(user_writeable=True)
    out_of_office_message = fields.Html('Vacation Responder', user_writeable=True)
    is_out_of_office = fields.Boolean('Out of Office', compute='_compute_is_out_of_office')
    # sudo: res.users - can access presence of accessible user
    im_status = fields.Selection(
        [
            ("online", "Online"),
            ("away", "Away"),
            ("busy", "Do Not Disturb"),
            ("offline", "Offline"),
        ],
        "IM Status",
        compute="_compute_im_status",
        compute_sudo=True,
    )
    offline_since = fields.Datetime("Offline since", compute="_compute_im_status", compute_sudo=True)
    manual_im_status = fields.Selection(
        [("away", "Away"), ("busy", "Do Not Disturb"), ("offline", "Offline")],
        string="IM status manually set by the user",
    )

    outgoing_mail_server_id = fields.Many2one(
        "ir.mail_server",
        "Outgoing Mail Server",
        compute='_compute_outgoing_mail_server_id',
    )
    outgoing_mail_server_type = fields.Selection(
        [('default', 'Default')],
        "Outgoing Mail Server Type",
        compute='_compute_outgoing_mail_server_id',
        required=True,
        default='default',
    )
    has_external_mail_server = fields.Boolean(compute='_compute_has_external_mail_server', compute_sudo=True)

    def _compute_has_external_mail_server(self):
        self.has_external_mail_server = self.env['ir.config_parameter'].sudo().get_bool(
            'base_setup.default_external_email_server')

    _notification_type = models.Constraint(
        "CHECK (notification_type = 'email' OR NOT share)",
        'Only internal user can receive notifications in Odoo',
    )

    @api.depends('share', 'all_group_ids')
    def _compute_notification_type(self):
        # Because of the `group_ids` in the `api.depends`,
        # this code will be called for any change of group on a user,
        # even unrelated to the group_mail_notification_type_inbox or share flag.
        # e.g. if you add HR > Manager to a user, this method will be called.
        # It should therefore be written to be as performant as possible, and make the less change/write as possible
        # when it's not `mail.group_mail_notification_type_inbox` or `share` that are being changed.
        inbox_group_id = self.env['ir.model.data']._xmlid_to_res_id('mail.group_mail_notification_type_inbox')

        self.filtered_domain([
            ('group_ids', 'in', inbox_group_id), ('notification_type', '!=', 'inbox')
        ]).notification_type = 'inbox'
        self.filtered_domain([
            ('group_ids', 'not in', inbox_group_id), ('notification_type', '=', 'inbox')
        ]).notification_type = 'email'

        # Special case: internal users with inbox notifications converted to portal must be converted to email users
        new_portal_users = self.filtered_domain([('share', '=', True), ('notification_type', '=', 'inbox')])
        new_portal_users.notification_type = 'email'
        new_portal_users.with_context(no_group_change_log=NO_GROUP_CHANGE_LOG).group_ids = [Command.unlink(inbox_group_id)]  # noqa: OLS03019

    @api.depends('out_of_office_from', 'out_of_office_to')
    def _compute_is_out_of_office(self):
        """ Out-of-office is considered as activated once out_of_office_from is
        set in the past. "To" is not mandatory, as users could simply deactivate
        it when coming back if the leave timerange is unknown. """
        now = self.env.cr.now()
        todo = self.filtered(lambda u: u.out_of_office_from and u._is_internal())
        for user in todo:
            if user.out_of_office_to:
                user.is_out_of_office = (user.out_of_office_from <= now <= user.out_of_office_to)
            else:
                user.is_out_of_office = (user.out_of_office_from <= now)
        (self - todo).is_out_of_office = False

    @api.depends('out_of_office_from', 'out_of_office_to')
    @api.depends_context('formatted_display_name', 'tz')
    def _compute_display_name(self):
        super()._compute_display_name()
        if not self.env.context.get('formatted_display_name'):
            return
        for user in self:
            if out_of_office := user._get_out_of_office_text():
                user.display_name = f"{user.display_name or user.name} !!✈ {out_of_office}!!".strip()

    @api.depends("active", "manual_im_status", "presence_ids.status")
    def _compute_im_status(self):
        self.fetch(["active", "manual_im_status", "presence_ids"])
        for user in self:
            if not user.active:
                user.im_status = False
                user.offline_since = None
                continue
            user.im_status = (
                "offline"
                if user.presence_ids.status in ["offline", False]
                else user.manual_im_status or user.presence_ids.status
            )
            user.offline_since = user.presence_ids.last_poll if user.im_status == "offline" else None

    def _inverse_notification_type(self):
        inbox_group = self.env.ref('mail.group_mail_notification_type_inbox')
        inbox_users = self.filtered(lambda user: user.notification_type == 'inbox')

        # only write on users whose groups change, to avoid useless cache invalidations
        inbox_users.with_context(no_group_change_log=NO_GROUP_CHANGE_LOG).sudo().filtered(lambda user: inbox_group not in user.group_ids).write({"group_ids": [Command.link(inbox_group.id)]})
        (self - inbox_users).with_context(no_group_change_log=NO_GROUP_CHANGE_LOG).sudo().filtered(lambda user: inbox_group in user.group_ids).write({"group_ids": [Command.unlink(inbox_group.id)]})

    @api.depends_context("uid")
    def _compute_can_edit_role(self):
        self.can_edit_role = self.env["res.role"].sudo(False).has_access("write")

    @api.depends("email")
    @api.depends_context("uid")
    def _compute_outgoing_mail_server_id(self):
        if not (self.env.su or self.env.user.has_group('base.group_user')):
            self.outgoing_mail_server_id = False
            self.outgoing_mail_server_type = 'default'
            # compute only for the current user
            self = self.filtered(lambda u: u._origin == self.env.user).with_prefetch()  # noqa: PLW0642
        mail_servers = self.env['ir.mail_server'].sudo().search(fields.Domain.AND([
            [('from_filter', 'ilike', '_@_')],
            fields.Domain.OR([[
                ('from_filter', '=', user.email_normalized),
                ('smtp_user', '=', user.email),
                ('owner_user_id', '=', user._origin.id),
            ] for user in self]),
        ]))
        mail_servers = {m.owner_user_id: m for m in mail_servers}
        for user in self:
            server = mail_servers.get(user) or self.env['ir.mail_server']
            user.outgoing_mail_server_id = server.id
            type_options = self._fields['outgoing_mail_server_type']._selection
            user.outgoing_mail_server_type = (
                server.smtp_authentication
                if server.smtp_authentication in type_options
                else 'default'
            )

    @api.onchange('out_of_office_from')
    def _onchange_out_of_office_from(self):
        if not self.out_of_office_from:
            self.out_of_office_to = False

    # ------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):

        users = super().create(vals_list)

        # log a portal status change (manual tracking)
        log_portal_access = not self.env.context.get('mail_create_nolog') and not self.env.context.get('mail_notrack')
        if log_portal_access:
            for user in users:
                if user._is_portal():
                    body = user._get_portal_access_update_body(True)
                    user.message_post(
                        body=body,
                        message_type='tracking',
                        subtype_xmlid='mail.mt_note'
                    )
        return users

    def write(self, vals):
        log_portal_access = any(field in vals for field in ['active', 'group_ids']) \
            and not self.env.context.get('mail_create_nolog') and not self.env.context.get('mail_notrack')
        user_portal_access_dict = {
            user.id: user._is_portal() and user.active
            for user in self
        } if log_portal_access else {}

        previous_email_by_user = {}
        if vals.get('email'):
            previous_email_by_user = {
                user: user.email
                for user in self.filtered(lambda user: bool(user.email_normalized))
                if user.email_normalized != email_normalize(vals['email'])
            }
        if 'notification_type' in vals:
            user_notification_type_modified = self.filtered(lambda user: user.notification_type != vals['notification_type'])

        write_res = super().write(vals)

        # log a portal status change (manual tracking)
        if log_portal_access:
            for user in self:
                user_has_group = user._is_portal() and user.active
                portal_access_changed = user_has_group != user_portal_access_dict[user.id]
                if portal_access_changed:
                    body = user._get_portal_access_update_body(user_has_group)
                    user.message_post(
                        body=body,
                        message_type='tracking',
                        subtype_xmlid='mail.mt_note'
                    )

        if 'login' in vals:
            self._notify_security_setting_update(
                _("Security Update: Login Changed"),
                _("Your account login has been updated"),
            )
        if 'password' in vals:
            self._notify_security_setting_update(
                _("Security Update: Password Changed"),
                _("Your account password has been updated"),
            )
        if 'email' in vals:
            # when the email is modified, we want notify the previous address (and not the new one)
            for user, previous_email in previous_email_by_user.items():
                self._notify_security_setting_update(
                    _("Security Update: Email Changed"),
                    _(
                        "Your account email has been changed from %(old_email)s to %(new_email)s.",
                        old_email=previous_email,
                        new_email=user.email,
                    ),
                    mail_values={'email_to': previous_email},
                    suggest_password_reset=False,
                )
        if "notification_type" in vals:
            for user in user_notification_type_modified:
                Store(bus_channel=user).add(user, ["notification_type"])

        return write_res

    @api.ondelete(at_uninstall=False)
    def _archive_activity_plans(self):
        # without users, the plan would become visible to everyone
        self.env['mail.activity.plan'].sudo().search([
            ('user_ids', 'in', self.ids),
            ('user_ids', 'not any', [('id', 'not in', self.ids)]),
        ]).action_archive()

    def action_archive(self):
        activities_sudo = self.env['mail.activity'].sudo().search_fetch(
            [('user_id', 'in', self.ids)],
            ['res_model', 'role_id', 'create_uid', 'user_id'],
        )
        record_activities_sudo = activities_sudo.filtered('res_model')
        if personal_activities_sudo := activities_sudo - record_activities_sudo:
            personal_activities_sudo.unlink()
        to_unassign_sudo = record_activities_sudo.filtered(
            lambda a: a.role_id or not a.create_uid.active or a.create_uid in self)
        if to_unassign_sudo:
            to_unassign_sudo.user_id = False
        if to_reassign_sudo := (record_activities_sudo - to_unassign_sudo).grouped('create_uid'):
            for creator_sudo, activities_sudo in to_reassign_sudo.items():
                activities_sudo.user_id = creator_sudo
        return super().action_archive()

    # The goal here is to log group changes in the user's chatter for a nice UX. However this is
    # inherently insecure as administrators can always modify these messages. Therefore we must
    # also log these changes in a more secure manner.
    def _log_group_changes(self, vals, old_group_ids, editing_groups=None):
        # always log through super first since the function in base simply uses _logger and should not throw any (permission) exceptions
        super()._log_group_changes(vals, old_group_ids, editing_groups)
        user_logs = {}
        # In this case we use normal sets to make logic operations easier than using recordsets, however
        # this causes the cache to not prefetch all display names, therefore we do it manually here.
        self.group_ids.fetch(['display_name'])
        for user in self:
            old_groups = set(old_group_ids[user.id])
            new_groups = set(user.sudo().group_ids.ids)
            added = self.env['res.groups'].browse(new_groups - old_groups)
            removed = self.env['res.groups'].browse(old_groups - new_groups)
            if added or removed:
                user_logs[user.id] = self.env['ir.qweb']._render('mail.group_change_template', {
                    'added': sorted(added, key=lambda group: group.display_name.lower()),
                    'removed': sorted(removed, key=lambda group: group.display_name.lower()),
                })
        for user_logs_batch in split_every(1000, user_logs.items(), dict):
            self.browse(user_logs_batch.keys())._message_log_batch(user_logs_batch, message_type='tracking')

    def _notify_security_setting_update(self, subject, content, mail_values=None, **kwargs):
        """ This method is meant to be called whenever a sensitive update is done on the user's account.
        It will send an email to the concerned user warning him about this change and making some security suggestions.

        :param str subject: The subject of the sent email (e.g: 'Security Update: Password Changed')
        :param str content: The text to embed within the email template (e.g: 'Your password has been changed')
        :param kwargs: 'suggest_password_reset' key:
            Whether or not to suggest the end-user to reset
            his password in the email sent.
            Defaults to True. """

        mail_create_values = []
        for user in self:
            user_lang = user.lang or self.env.lang or 'en_US'
            body_html = self.env['mail.render.mixin'].with_context(lang=user_lang)._render_template(
                'mail.account_security_alert',
                model='res.users',
                res_ids=user.ids,
                engine='qweb_view',
                options={'post_process': True},
                add_context=user._notify_security_setting_update_prepare_values(content, **kwargs),
            )[user.id]

            body_html = self.env['mail.render.mixin']._render_encapsulate(
                'mail.mail_notification_light',
                body_html,
                add_context={
                    'model_description': _('Account'),
                },
                context_record=user,
            )

            vals = {
                'auto_delete': True,
                'body_html': body_html,
                'author_id': self.env.user.partner_id.id,
                'email_from': (
                    user.company_id.partner_id.email_formatted or
                    self.env.user.email_formatted or
                    self.env.ref('base.user_root').email_formatted
                ),
                'email_to': kwargs.get('force_email') or user.email_formatted,
                'subject': subject,
            }

            if mail_values:
                vals.update(mail_values)

            mail_create_values.append(vals)

        mails = self.env['mail.mail'].sudo().create(mail_create_values)
        with contextlib.suppress(Exception):
            mails.send()
        return mails

    def _notify_security_setting_update_prepare_values(self, content, **kwargs):
        """"Prepare rendering values for the 'mail.account_security_alert' qweb template."""
        reset_password_enabled = self.env['ir.config_parameter'].sudo().get_bool("auth_signup.reset_password")

        values = {
            'browser': False,
            'content': content,
            'event_datetime': fields.Datetime.now(),
            'ip_address': False,
            'location_address': False,
            'suggest_password_reset': kwargs.get('suggest_password_reset', True) and reset_password_enabled,
            'user': self,
            'useros': False,
        }
        if not request:
            return values

        city = request.geoip.city.name or False
        subdivisons = request.geoip.subdivisions
        region = subdivisons[0].iso_code if subdivisons and subdivisons[0].iso_code else False
        country = request.geoip.country_name or False
        if country:
            if region and city:
                values['location_address'] = _("Near %(city)s, %(region)s, %(country)s", city=city, region=region, country=country)
            elif region:
                values['location_address'] = _("Near %(region)s, %(country)s", region=region, country=country)
            else:
                values['location_address'] = _("In %(country)s", country=country)
        values['ip_address'] = request.httprequest.environ['REMOTE_ADDR']
        if request.httprequest.user_agent:
            if request.httprequest.user_agent.browser:
                values['browser'] = request.httprequest.user_agent.browser.capitalize()
            if request.httprequest.user_agent.platform:
                values['useros'] = request.httprequest.user_agent.platform.capitalize()
        return values

    def _get_portal_access_update_body(self, access_granted):
        body = _('Portal Access Granted') if access_granted else _('Portal Access Revoked')
        if self.partner_id.email:
            return '%s (%s)' % (body, self.partner_id.email)
        return body

    def _deactivate_portal_user(self, **post):
        """Blacklist the email of the user after deleting it.

        Log a note on the related partner so we know why it's archived.
        """
        current_user = self.env.user
        for user in self:
            user.partner_id._message_log(
                body=_('Archived because %(user_name)s (#%(user_id)s) deleted the portal account',
                       user_name=current_user.name, user_id=current_user.id)
            )

        if post.get('request_blacklist'):
            users_to_blacklist = [(user, user.email) for user in self.filtered(
                lambda user: tools.email_normalize(user.email))]
        else:
            users_to_blacklist = []

        super()._deactivate_portal_user(**post)

        for user, user_email in users_to_blacklist:
            self.env['mail.blacklist']._add(
                user_email,
                message=_('Blocked by deletion of portal account %(portal_user_name)s by %(user_name)s (#%(user_id)s)',
                          user_name=current_user.name, user_id=current_user.id,
                          portal_user_name=user.name)
            )

    # ------------------------------------------------------------
    # DISCUSS
    # ------------------------------------------------------------

    def _get_im_status_access_token(self):
        """Return a scoped access token for the `im_status` field. The token is used in
        `ir_websocket._prepare_subscribe_data` to grant access to presence channels.

        :rtype: str
        """
        self.ensure_one()
        return limited_field_access_token(self, "im_status", scope="mail.presence")

    def _get_im_status_version(self):
        """Version of `im_status`: the latest of the inputs that can change its value
        (presence poll, manual status write). Both only move forward, so the version does too."""
        self.ensure_one()
        # sudo: mail.presence - can read own presence.
        last_poll = self.sudo().presence_ids.last_poll
        return max(last_poll, self.write_date) if last_poll else self.write_date

    def _get_out_of_office_periods(self):
        """Return the periods the user is out of office, in progress or starting within six days.

        :rtype: list[OutOfOfficePeriod]
        """
        self.ensure_one()
        now = fields.Datetime.now()
        if (
            not self.out_of_office_from
            or not self._is_internal()
            or self.out_of_office_from > now + timedelta(days=6)
            or (self.out_of_office_to and self.out_of_office_to < now)
        ):
            return []
        return [OutOfOfficePeriod(self.out_of_office_from, self.out_of_office_to)]

    def _get_out_of_office_text(self):
        """Return when the user is back from the period in progress that ends last, else when the
        next period starts, in the language and timezone of the reader; empty when there is none.

        :rtype: str
        """
        self.ensure_one()
        now = fields.Datetime.now()
        periods = self._get_out_of_office_periods()
        if current := [p for p in periods if not p.whole_day and (not p.start or p.start <= now)]:
            period = max(current, key=lambda p: p.back or datetime.max)
        elif periods:
            period = min(periods, key=lambda p: p.start)
        else:
            return ""
        locale = babel_locale_parse(get_lang(self.env, self.env.user.lang).code)
        today = fields.Date.context_today(self)
        if current:
            if not period.back:
                return self.env._("Out of office")
            back_at = fields.Datetime.context_timestamp(self, period.back)
            if back_at.date() != today:
                # without the current year, as the web client shows it
                skeleton = "MMMd" if back_at.year == today.year else "yMMMd"
                return self.env._("Back on %(date)s", date=format_skeleton(skeleton, back_at.date(), locale=locale))
            if period.back_in_afternoon:
                return self.env._("Back in the afternoon")
            return self.env._("Back at %(time)s", time=format_time(back_at.time(), "short", locale=locale))
        start_at = fields.Datetime.context_timestamp(self, period.start)
        days = (start_at.date() - today).days
        weekday = format_date(self.env, start_at.date(), self.env.user.lang, "EEEE")
        if period.whole_day:
            if days <= 0:
                return self.env._("Out of office today")
            if days == 1:
                return self.env._("Out of office tomorrow")
            return self.env._("Out of office on %(weekday)s", weekday=weekday)
        time = format_time(start_at.time(), "short", locale=locale)
        if days <= 0:
            return self.env._("Out of office from %(time)s", time=time)
        if days == 1:
            return self.env._("Out of office tomorrow from %(time)s", time=time)
        return self.env._("Out of office on %(weekday)s from %(time)s", weekday=weekday, time=time)

    def _store_init_global_fields(self, res: Store.FieldList):
        xmlid_to_res_id = self.env["ir.model.data"]._xmlid_to_res_id
        # sudo: res.partner - exposing OdooBot data is considered acceptable
        odoobot = self.env.ref("base.partner_root").sudo()
        if not self._is_public():
            odoobot = odoobot.with_prefetch((odoobot + self.partner_id).ids)
        res.attr("action_discuss_id", xmlid_to_res_id("mail.action_discuss"))
        res.attr("emailActivityTypeId", xmlid_to_res_id("mail.mail_activity_data_email"))
        res.attr("hasLinkPreviewFeature", self.env["mail.link.preview"]._is_link_preview_enabled())
        res.attr("internalUserGroupId", self.env.ref("base.group_user").id)
        res.attr("mt_comment", xmlid_to_res_id("mail.mt_comment"))
        res.attr("mt_important_notification", xmlid_to_res_id("mail.mt_important_notification"))
        res.attr("mt_note", xmlid_to_res_id("mail.mt_note"))
        res.one("odoobot", "_store_partner_fields", value=odoobot)
        if not self._is_public():
            res.one("self_user", "_store_init_fields", value=self)
        if guest := self.env["mail.guest"]._get_guest_from_context():
            res.one(
                "self_guest",
                lambda res: (
                    res.from_method("_store_avatar_fields"),
                    res.from_method("_store_im_status_fields"),
                ),
                # sudo: mail.guest - guest can read its own init fields
                value=guest.sudo(),
            )

    def _store_init_fields(self, res: Store.FieldList):
        res.one(
            "partner_id",
            lambda res: (
                res.extend(["active", "name", "tz"]),
                res.one("main_user_id", ["partner_id"], version=False),
                res.from_method("_store_avatar_fields"),
            ),
        )
        res.attr("is_admin", lambda u: u._is_admin(), version=False)
        res.extend(["notification_type", "share", "signature", "status_message"])
        res.from_method("_store_im_status_fields")

    def _store_main_user_fields(self, res: Store.FieldList):
        res.extend(["active", "partner_id", "share"])
        res.attr("status_message", internal=True)
        res.from_method("_store_out_of_office_fields", internal=True)

    def _store_out_of_office_fields(self, res: Store.FieldList):
        # only for the users who set one, rather than False for everyone else
        for field_name in ("out_of_office_from", "out_of_office_to"):
            res.attr(field_name, predicate=lambda u: u.out_of_office_from and u._is_internal())

    def _store_im_status_fields(self, res: Store.FieldList):
        res.attr("im_status", version=lambda u: u._get_im_status_version())
        res.attr(
            "im_status_access_token", lambda p: p._get_im_status_access_token(), version=False,
        )
        res.one("partner_id", "_store_im_status_fields")

    def _store_manual_im_status_fields(self, res: Store.FieldList):
        res.attr("im_status", version=lambda u: u._get_im_status_version())

    def _store_user_fields(self, res: Store.FieldList):
        res.one("partner_id", "_store_partner_fields")

    @api.model
    @api.readonly
    def _get_activities_to_assign_count(self):
        """Activities targeting one of the current user's roles (including archived), not yet assigned to anyone."""
        role_ids = self.env.user.with_context(active_test=False).role_ids.ids
        return self.env['mail.activity'].search_count([
            ('user_id', '=', False),
            ('role_id', 'in', role_ids),
        ])

    @api.model
    def _get_activity_groups(self):
        search_limit = self.env['ir.config_parameter'].sudo().get_int('mail.activity.systray.limit') or 1000
        activities = self.env["mail.activity"].search(
            [("user_id", "=", self.env.uid)],
            order='id desc', limit=search_limit,
        )
        return self._divide_activities_in_groups(activities)

    def _divide_activities_in_groups(self, activities):
        """Group activities per model for the systray. Only the most urgent activity is kept per record."""
        user_company_ids = self.env.user.company_ids.ids
        is_all_user_companies_allowed = set(user_company_ids) == set(self.env.context.get('allowed_company_ids') or [])

        activities_model_groups = defaultdict(lambda: self.env["mail.activity"])
        activities_rec_groups = defaultdict(lambda: defaultdict(lambda: self.env["mail.activity"]))

        for activity in activities:
            if activity.res_model:
                activities_rec_groups[activity.res_model][activity.res_id] += activity
            else:
                activities_rec_groups["mail.activity"][activity.id] += activity
        for model_name, activities_by_record in activities_rec_groups.items():
            res_ids = [id_ for id_ in activities_by_record if id_]
            Model = self.env[model_name]
            has_model_access_right = Model.has_access('read')
            # also filters out non existing records (db cascade)
            existing = Model.browse(res_ids).exists()
            if has_model_access_right:
                allowed_records = existing._filtered_access('read')
            else:
                allowed_records = Model
            unallowed_records = Model.browse(res_ids) - allowed_records
            # We remove from not allowed records, records that the user has access to through others of his companies
            if has_model_access_right and unallowed_records and not is_all_user_companies_allowed:
                unallowed_records -= (unallowed_records & existing).with_context(
                    allowed_company_ids=user_company_ids)._filtered_access('read')
            for record_id, record_activities in activities_by_record.items():
                most_urgent = min(record_activities, key=lambda a: (a.date_deadline, a.id))
                if record_id in unallowed_records.ids:
                    activities_model_groups['mail.activity'] += most_urgent
                elif record_id in allowed_records.ids:
                    activities_model_groups[model_name] += most_urgent
                elif record_id:
                    continue

        model_ids = [self.env["ir.model"]._get_id(name) for name in activities_model_groups]
        self.env['ir.model'].sudo().browse(model_ids).fetch(['name'])

        return [
            self._format_activity_group(model_name, activities)
            for model_name, activities in activities_model_groups.items()
        ]

    def _format_activity_group(self, model_name, activities):
        Model = self.env[model_name]
        module = Model._original_module
        icon = (module and modules.module.get_module_icon(module)) or "/base/static/description/icon.png"
        model = self.env['ir.model']._get(model_name)
        states = activities.mapped('state')

        return {
            "id": model.id,
            "name": model.name if model_name != "mail.activity" else _("Other Activities"),
            "model": model_name,
            "type": "activity",
            "icon": icon,
            # activity more important than archived status, active_test is too broad
            "domain": [('active', 'in', [True, False])] if model_name != "mail.activity" and "active" in Model else [],
            "total_count": states.count('overdue') + states.count('today'),
            "today_count": states.count('today'),
            "overdue_count": states.count('overdue'),
            "planned_count": states.count('planned'),
            "view_type": getattr(Model, '_systray_view', 'list'),
            "activity_ids": activities.ids,
        }

    def _store_avatar_card_fields(self, res: Store.FieldList):
        res.attr("share")
        res.one("partner_id", "_store_avatar_card_fields")
        # Depends on the user groups: no write_date reflects it.
        res.attr("is_public", lambda u: u._is_public(), version=False)
        res.attr("status_message", internal=True)
        res.from_method("_store_out_of_office_fields", internal=True)
        res.from_method("_store_im_status_fields", internal=True)

    # ------------------------------------------------------------
    # Mail Servers
    # ------------------------------------------------------------

    @api.autovacuum
    def _gc_personal_mail_servers(self):
        """In case the user change their email, we need to delete the old personal servers."""
        self.env['ir.mail_server'].with_context(active_test=False) \
            .search([('owner_user_id', '!=', False)]) \
            .filtered(lambda s: s.owner_user_id.outgoing_mail_server_id != s or not s.active) \
            .unlink()

    @api.model
    def _get_mail_server_values(self, server_type):
        return {}

    @api.model
    def action_setup_outgoing_mail_server(self, server_type):
        """Configure the outgoing mail servers."""
        user = self.env.user
        if not user.has_external_mail_server:
            raise UserError(_('You are not allowed to create a personal mail server.'))

        if not user._is_internal():
            raise UserError(_('Only internal users can configure a personal mail server.'))

        existing_mail_server = self.env["ir.mail_server"].sudo() \
            .with_context(active_test=False).search([("owner_user_id", "=", user.id)])

        if server_type == 'default':
            # Use the default server
            if existing_mail_server:
                existing_mail_server.unlink()

            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "message": _("Switching back to the default server."),
                    "type": "warning",
                },
            }

        email = user.email
        if not email:
            raise UserError(_("Please set your email before connecting your mail server."))

        normalized_email = tools.email_normalize(email)
        if (
            not normalized_email
            or "@" not in normalized_email
            # Be sure it's well parsed by `ir.mail_server`
            or self.env["ir.mail_server"]._parse_from_filter(normalized_email)
            != [normalized_email]
        ):
            raise UserError(_("Wrong email address %s.", email))

        # Check that the user's email is not used by `mail.alias.domain` to avoid leaking the outgoing emails
        alias_domain = self.env["mail.alias.domain"].sudo().search([])
        cli_default_from = tools.config.get("email_from")
        match_from_filter = self.env["ir.mail_server"]._match_from_filter
        if (
            any(match_from_filter(e, normalized_email) for e in alias_domain.mapped("default_from_email"))
            or (cli_default_from and match_from_filter(cli_default_from, normalized_email))
        ):
            raise UserError(_("Your email address is used by an alias domain, and so you can not create a mail server for it."))

        if (
            server_type == user.outgoing_mail_server_type
            and user.outgoing_mail_server_id.from_filter == normalized_email
            and user.outgoing_mail_server_id.smtp_user == normalized_email
        ):
            # Re-connect the account
            return self._get_mail_server_setup_end_action(user.outgoing_mail_server_id)

        if existing_mail_server:
            existing_mail_server.unlink()

        values = {
            # Will be un-archived once logged in
            # Archived personal server will be deleted in GC CRON
            # to clean pending connection that didn't finish
            "active": False,
            "name": _("%s's outgoing email", user.name),
            "smtp_user": normalized_email,
            "smtp_pass": False,
            "from_filter": normalized_email,
            "smtp_port": 587,
            "smtp_encryption": "starttls",
            "owner_user_id": user.id,
            **self._get_mail_server_values(server_type),
        }
        smtp_server = self.env["ir.mail_server"].sudo().create(values)
        return self._get_mail_server_setup_end_action(smtp_server)

    @api.model
    def action_test_outgoing_mail_server(self):
        user = self.env.user
        if not user.has_external_mail_server:
            raise UserError(_('You are not allowed to test personal mail servers.'))

        if not user.has_group('base.group_user'):
            raise UserError(_('Only internal users can configure personal mail servers.'))

        server_sudo = user.outgoing_mail_server_id.sudo()
        if not server_sudo:
            raise UserError(_('No mail server configured'))
        server_sudo.test_smtp_connection()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'message': _('Connection Test Successful!'),
                'type': 'success',
            },
        }

    @api.model
    def _get_mail_server_setup_end_action(self, smtp_server):
        raise NotImplementedError()

    @api.model
    def _get_current_persona(self):
        if not self.env.user or self.env.user._is_public():
            return (self.env["res.users"], self.env["mail.guest"]._get_guest_from_context())
        return (self.env.user, self.env["mail.guest"])
