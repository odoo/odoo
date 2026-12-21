# Part of Odoo. See LICENSE file for full copyright and licensing details.
from __future__ import annotations

import ast
import collections
import contextlib
import datetime
import hmac
import ipaddress
import json
import logging
import time
from functools import wraps
from hashlib import sha256
from itertools import chain
from zoneinfo import ZoneInfo

from markupsafe import Markup
from passlib.context import CryptContext as _CryptContext

from odoo import _, api, fields, models, tools
from odoo.api import SUPERUSER_ID
from odoo.exceptions import AccessDenied, AccessError, UserError, ValidationError
from odoo.fields import Command, Domain
from odoo.http import request
from odoo.http.session import DEFAULT_LANG
from odoo.orm.environments import NO_ACCESS_SCOPE, Restriction
from odoo.tools import (
    SQL,
    api_key,
    email_domain_extract,
    frozendict,
    is_html_empty,
    reset_cached_properties,
    str2bool,
)
from odoo.tools.date_utils import all_timezones
from odoo.tools.sql import escape_like_value
from odoo.release import documentation_url


from odoo.addons.base.models.ir_access import CRUD_SELECTION

_logger = logging.getLogger(__name__)

NO_GROUP_CHANGE_LOG = object()


class CryptContext:
    def __init__(self, *args, **kwargs):
        self.__obj__ = _CryptContext(*args, **kwargs)

    def copy(self):
        """
            The copy method must create a new instance of the
            ``CryptContext`` wrapper with the same configuration
            as the original (``__obj__``).

            There are no need to manage the case where kwargs are
            passed to the ``copy`` method.

            It is necessary to load the original ``CryptContext`` in
            the new instance of the original ``CryptContext`` with ``load``
            to get the same configuration.
        """
        other_wrapper = CryptContext(_autoload=False)
        other_wrapper.__obj__.load(self.__obj__)
        return other_wrapper

    @property
    def hash(self):
        return self.__obj__.hash

    @property
    def identify(self):
        return self.__obj__.identify

    @property
    def verify(self):
        return self.__obj__.verify

    @property
    def verify_and_update(self):
        return self.__obj__.verify_and_update

    def schemes(self):
        return self.__obj__.schemes()

    def update(self, **kwargs):
        if kwargs.get("schemes"):
            assert isinstance(kwargs["schemes"], str) or all(isinstance(s, str) for s in kwargs["schemes"])
        return self.__obj__.update(**kwargs)


MIN_ROUNDS = 600_000
concat = chain.from_iterable

def _jsonable(o):
    try: json.dumps(o)
    except TypeError: return False
    else: return True

def check_identity(fn):
    """ Wrapped method should be an *action method* (called from a button
    type=object), and requires extra security to be executed. This decorator
    checks if the identity (password) has been checked in the last 10mn, and
    pops up an identity check wizard if not.

    Prevents access outside of interactive contexts (aka with a request)
    """
    @wraps(fn)
    def wrapped(self, *args, **kwargs):
        if not request:
            raise UserError(_("This method can only be accessed over HTTP"))

        if request.session.get('identity-check-last', 0) > time.time() - 10 * 60:
            # update identity-check-last like github?
            return fn(self, *args, **kwargs)

        w = self.sudo().env['res.users.identitycheck'].create({
            'request': json.dumps([
                { # strip non-jsonable keys (e.g. mapped to recordsets)
                    k: v for k, v in self.env.context.items()
                    if _jsonable(v)
                },
                self._name,
                self.ids,
                fn.__name__,
                args,
                kwargs
            ])
        })
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'res.users.identitycheck',
            'res_id': w.id,
            'name': _("Access Control"),
            'target': 'new',
            'views': [(False, 'form')],
            'context': {'dialog_size': 'medium'},
        }
    wrapped.__has_check_identity = True
    return wrapped

#----------------------------------------------------------
# Basic res.users
#----------------------------------------------------------


class ResUsersLog(models.Model):
    _name = 'res.users.log'
    _order = 'id desc'
    _description = 'Users Log'
    # Uses the magical fields `create_uid` and `create_date` for recording logins.
    # See `mail.presence` for more recent activity tracking purposes.

    create_uid = fields.Many2one('res.users', string='Created by', readonly=True, index=True)

    @api.autovacuum
    def _gc_user_logs(self):
        self.env.cr.execute("""
            DELETE FROM res_users_log log1 WHERE EXISTS (
                SELECT 1 FROM res_users_log log2
                WHERE log1.create_uid = log2.create_uid
                AND log1.create_date < log2.create_date
            )
        """)
        _logger.info("GC'd %d user log entries", self.env.cr.rowcount)


class ResUsers(models.Model):
    """ User class. A res.users record models an OpenERP user and is different
        from an employee.

        res.users class now inherits from res.partner. The partner model is
        used to store the data related to the partner: lang, name, address,
        avatar, ... The user model is now dedicated to technical data.
    """
    _name = 'res.users'
    _description = 'User'
    _explanation = "Represents a person who has access to the system. Users have login credentials, assigned groups for security permissions, and are linked to a partner record for contact information."
    _inherits = {'res.partner': 'partner_id'}
    _order = 'name, login'
    _allow_sudo_commands = False

    def _check_company_domain(self, companies):
        if not companies:
            return Domain.TRUE
        company_ids = companies if isinstance(companies, str) else models.to_record_ids(companies)
        return Domain('company_ids', 'in', company_ids)

    def _valid_field_parameter(self, field, name):
        # see `_has_field_access``
        return name == 'user_writeable' or super()._valid_field_parameter(field, name)

    def _default_groups(self):
        """Default groups for employees

        All the groups of the Default User Group
        """
        groups = self.env.ref('base.group_user')
        default_group = self.env.ref('base.default_user_group', raise_if_not_found=False)
        if default_group:
            groups += default_group.implied_ids
        return groups

    @api.model
    def _default_share(self):
        """ Value of ``share`` matching the default groups, so new users never
        keep a NULL ``share`` and the compute only assigns when their groups
        differ from the defaults. """
        user_group_id = self.env['ir.model.data']._xmlid_to_res_id('base.group_user', raise_if_not_found=False)
        default_groups = self._default_groups()
        return not (user_group_id and user_group_id in (default_groups.ids if default_groups else []))

    partner_id = fields.Many2one('res.partner', required=True, ondelete='restrict', bypass_search_access=True, index=True,
        string='Related Partner', help='Partner-related data of the user')
    login = fields.Char(required=True, help="Used to log into the system")
    password = fields.Char(
        compute='_compute_password', inverse='_set_password', copy=False,
        help="Keep empty if you don't want the user to be able to connect on the system.")
    new_password = fields.Char(string='Set Password',
        compute='_compute_password', inverse='_set_new_password',
        help="Specify a value only when creating a user or if you're "\
             "changing the user's password, otherwise leave empty. After "\
             "a change of password, the user has to login again.")
    api_key_ids = fields.One2many('res.users.apikeys', 'user_id', string="API Keys", user_writeable=True)
    signature = fields.Html(string="Email Signature", compute='_compute_signature', readonly=False, store=True, user_writeable=True, copy=False)
    active = fields.Boolean(default=True)
    active_partner = fields.Boolean(related='partner_id.active', readonly=True, string="Partner is Active")
    action_id = fields.Many2one('ir.actions.actions', string='Home Action',
        help="If specified, this action will be opened at log on for this user, in addition to the standard menu.")
    log_ids = fields.One2many('res.users.log', 'create_uid', string='User log entries')
    device_ids = fields.One2many('res.device', 'user_id', string='User devices')
    session_ids = fields.One2many('res.session', 'user_id', string='User sessions')
    login_date = fields.Datetime(related='log_ids.create_date', string='Latest Login', readonly=False)
    share = fields.Boolean(compute='_compute_share', compute_sudo=True, string='Share User', store=True,
         default=lambda s: s._default_share(),
         help="External user with limited access, created only for the purpose of sharing data.")
    companies_count = fields.Integer(compute='_compute_companies_count', string="Number of Companies")
    tz_offset = fields.Char(compute='_compute_tz_offset', string='Timezone offset')
    res_users_settings_ids = fields.One2many('res.users.settings', 'user_id')
    # Provide a target for relateds that is not a x2Many field.
    res_users_settings_id = fields.Many2one('res.users.settings', string="Settings", compute='_compute_res_users_settings_id', search='_search_res_users_settings_id')

    # Special behavior for this field: res.company.search() will only return the companies
    # available to the current user (should be the user's companies?), when the user_preference
    # context is set.
    company_id = fields.Many2one('res.company', string='Company', required=True,
        user_writeable=True,
        default=lambda self: self.env.company.id,
        help='The default company for this user.', context={'user_preference': True})
    company_ids = fields.Many2many('res.company', 'res_company_users_rel', 'user_id', 'cid',
        string='Companies', default=lambda self: self.env.company.ids)

    # overridden inherited fields to bypass access rights, in case you have
    # access to the user but not its corresponding partner
    name = fields.Char(related='partner_id.name', inherited=True, readonly=False, copy=True, user_writeable=True)
    email = fields.Char(related='partner_id.email', inherited=True, readonly=False, user_writeable=True)
    email_domain_placeholder = fields.Char(compute="_compute_email_domain_placeholder")
    phone = fields.Char(related='partner_id.phone', inherited=True, readonly=False, user_writeable=True)
    image_1920 = fields.Binary(related='partner_id.image_1920', inherited=True, readonly=False, user_writeable=True)
    lang = fields.Selection(related='partner_id.lang', inherited=True, readonly=False, user_writeable=True)
    tz = fields.Selection(related='partner_id.tz', inherited=True, readonly=False, user_writeable=True)

    group_ids = fields.Many2many('res.groups', 'res_groups_users_rel', 'uid', 'gid', string='Groups', default=lambda s: s._default_groups(), help="Groups explicitly assigned to the user")
    all_group_ids = fields.Many2many('res.groups', string="Groups and implied groups",
        compute='_compute_all_group_ids', compute_sudo=True, search='_search_all_group_ids')

    accesses_count = fields.Integer('# Access Rights', help='Number of access rights that apply to the current user',
                                    compute='_compute_accesses_count', compute_sudo=True)
    groups_count = fields.Integer('# Groups', help='Number of groups that apply to the current user',
                                  compute='_compute_accesses_count', compute_sudo=True)

    def _default_view_group_hierarchy(self):
        return self.env['res.groups']._get_view_group_hierarchy()

    view_group_hierarchy = fields.Json(string='Technical field for user group setting', store=False, copy=False, default=_default_view_group_hierarchy)
    role = fields.Selection([('light_user', 'Light'), ('regular_user', 'User'), ('group_system', 'Administrator')],
        compute='_compute_role', search='_search_role', readonly=False, string="Role")

    _login_key = models.Constraint("UNIQUE (login)",
        'You can not have two users with the same login!')

    def init(self):
        cr = self.env.cr

        # allow setting plaintext passwords via SQL and have them
        # automatically encrypted at startup: look for passwords which don't
        # match the "extended" MCF and pass those through passlib.
        # Alternative: iterate on *all* passwords and use CryptContext.identify
        cr.execute(r"""
        SELECT id, password FROM res_users
        WHERE password IS NOT NULL
          AND password !~ '^\$[^$]+\$[^$]+\$.'
        """)
        if self.env.cr.rowcount:
            ResUsers = self.sudo()
            for uid, pw in cr.fetchall():
                ResUsers.browse(uid).password = pw

    def _set_password(self):
        ctx = self._crypt_context()
        for user in self:
            self._set_encrypted_password(user.id, ctx.hash(user.password))

    def _set_encrypted_password(self, uid, pw):
        assert self._crypt_context().identify(pw) != 'plaintext'

        self.env.cr.execute(
            'UPDATE res_users SET password=%s WHERE id=%s',
            (pw, uid)
        )
        self.browse(uid).invalidate_recordset(['password'])

    def _rpc_api_keys_only(self):
        """ To be overridden if RPC access needs to be restricted to API keys, e.g. for 2FA """
        return False

    def _get_auth_methods(self):
        """ Return a list of authentication methods available to the user. """
        self.ensure_one()
        auth_methods = []
        if mfa_type := self._mfa_type():
            auth_methods.append(mfa_type)
        auth_methods.append('password')
        return auth_methods

    def _check_credentials(self, credential, env):
        """ Validates the current user's password.

        Override this method to plug additional authentication methods.

        Overrides should:

        * call ``super`` to delegate to parents for credentials-checking
        * catch :class:`~odoo.exceptions.AccessDenied` and perform their
          own checking
        * (re)raise :class:`~odoo.exceptions.AccessDenied` if the
          credentials are still invalid according to their own
          validation method
        * return the ``auth_info``

        Credentials are considered to be untrusted user input, for more
        information please check :meth:`authenticate`

        :returns: ``auth_info`` dictionary containing:

          - uid: the uid of the authenticated user
          - auth_method: which method was used during authentication
          - auth_detail: (optional) non-secret detail about the method used
          - mfa: whether mfa should be skipped or not, possible values:

            - enforce: enforce mfa no matter what (not yet implemented)
            - default: delegate to auth_totp
            - skip: skip mfa no matter what

          Examples:

          - ``{ 'uid': 20, 'auth_method': 'password',      'mfa': 'default' }``
          - ``{ 'uid': 17, 'auth_method': 'impersonation', 'mfa': 'enforce' }``
          - ``{ 'uid': 32, 'auth_method': 'passkey',       'mfa': 'skip', 'auth_detail': 'My YubiKey' }``
        :rtype: dict
        """
        if not (credential['type'] == 'password' and credential.get('password')):
            raise AccessDenied()

        env = env or {}
        interactive = env.get('interactive', True)

        if interactive or not self.env.user._rpc_api_keys_only():
            if 'interactive' not in env:
                _logger.warning(
                    "_check_credentials without 'interactive' env key, assuming interactive login. \
                    Check calls and overrides to ensure the 'interactive' key is properly set in \
                    all _check_credentials environments"
                )

            self.env.cr.execute(
                "SELECT COALESCE(password, '') FROM res_users WHERE id=%s",
                [self.env.user.id]
            )
            [hashed] = self.env.cr.fetchone()
            valid, replacement = self._crypt_context()\
                .verify_and_update(credential['password'], hashed)
            if replacement is not None:
                self._set_encrypted_password(self.env.user.id, replacement)
                if request and self == self.env.user:
                    self.env.flush_all()
                    self.env.transaction.invalidate_ormcache()
                    # update session token so the user does not get logged out
                    new_token = self.env.user._compute_session_token(request.session.sid)
                    request.session.session_token = new_token

            if valid:
                return {
                    'uid': self.env.user.id,
                    'auth_method': 'password',
                    'mfa': 'default',
                }

        if not interactive:
            # 'rpc' scope does not really exist, we basically require a global key (scope NULL)
            uid, apikey_id = self.env['res.users.apikeys']._authenticate(scope='rpc', key=credential['password'])
            if uid and uid == self.env.uid:
                return {
                    'uid': self.env.user.id,
                    'auth_method': 'apikey',
                    'apikey_id': apikey_id,
                    'mfa': 'default',
                }

            if self.env.user._rpc_api_keys_only():
                _logger.info(
                    "Invalid API key or password-based authentication attempted for a non-interactive (API) "
                    "context that requires API key authentication only."
                )

        raise AccessDenied()

    @api.depends_context('uid')
    def _compute_email_domain_placeholder(self):
        domain = email_domain_extract(self.env.user.email)
        self.email_domain_placeholder = _('e.g. %(placeholder)s', placeholder=f'email@{domain}') if domain else _('Email')

    def _compute_password(self):
        for user in self:
            user.password = ''
            user.new_password = ''

    def _set_new_password(self):
        for user in self:
            if not user.new_password:
                # Do not update the password if no value is provided, ignore silently.
                # For example web client submits False values for all empty fields.
                continue
            if user == self.env.user:
                # To change their own password, users must use the client-specific change password wizard,
                # so that the new password is immediately used for further RPC requests, otherwise the user
                # will face unexpected 'Access Denied' exceptions.
                raise UserError(_('Please use the change password wizard (in User Preferences or User menu) to change your own password.'))
            else:
                user.password = user.new_password

    @api.depends('all_group_ids')
    def _compute_role(self):
        group_system = self.env.ref('base.group_system', raise_if_not_found=False)
        group_user = self.env.ref('base.group_user', raise_if_not_found=False)

        for user in self:
            # A group is almost never held directly: ``base.group_user`` and the
            # light/regular tier both come from the application groups the user
            # is given, so the role is determined on the implied groups.
            all_groups = user.group_ids._origin.all_implied_ids
            user.role = (
                'group_system' if group_system and group_system in all_groups else
                'light_user' if group_user and group_user in all_groups and all_groups._is_light_groups() else
                'regular_user' if group_user and group_user in all_groups else
                False
            )

    @api.onchange('role')
    def _onchange_role(self):
        group_admin = self.env['res.groups'].new(origin=self.env.ref('base.group_system'))
        group_regular = self.env['res.groups'].new(origin=self.env.ref('base.group_user_regular'))
        group_user = self.env['res.groups'].new(origin=self.env.ref('base.group_user'))

        if self.role == 'regular_user':
            if group_regular not in self.all_group_ids:
                self.group_ids += group_regular
            self.group_ids -= group_admin
        elif self.role == 'group_system':
            self.group_ids += group_admin + group_user
        elif self.role == 'light_user':
            # If set to light user from portal or public user then add default groups
            if group_user not in self.all_group_ids:
                self.group_ids += self._default_groups()
            # Reduce all access to light user.
            self.group_ids = group_user + self.group_ids._origin._reduce_to_light_groups()

    def _search_role(self, operator, value):
        if operator != 'in':
            return NotImplemented

        group_definitions = self.env['res.groups']._get_group_definitions()
        light_group_ids = {group_definitions.get_id(xid) for xid in self.env['res.groups']._get_light_group_xmlids()}
        regular_group_ids = set(group_definitions.get_all_ids()) - light_group_ids

        is_system = Domain('all_group_ids', 'in', [self.env.ref('base.group_system').id])
        is_user_regular = Domain('all_group_ids', 'in', regular_group_ids)
        is_user = Domain('all_group_ids', 'in', [self.env.ref('base.group_user').id])
        domains_by_role = {
            'light_user': is_user & ~is_user_regular,
            'regular_user': is_user & is_user_regular & ~is_system,
            'group_system': is_system,
            False: ~is_user,
        }
        return Domain.OR([domains_by_role[v] for v in value if v in domains_by_role])

    @api.depends('group_ids.all_implied_ids')
    def _compute_all_group_ids(self):
        for user in self:
            user.all_group_ids = user.group_ids.all_implied_ids

    def _search_all_group_ids(self, operator, value):
        if operator in Domain.NEGATIVE_OPERATORS:
            return NotImplemented
        domain = Domain('group_ids.all_implied_ids', operator, value)
        if operator == 'in' and False in value:  # relation may be falsy
            domain |= Domain('group_ids', '=', False)
        return domain

    @api.depends('name')
    def _compute_signature(self):
        for user in self.filtered(lambda user: user.name and is_html_empty(user.signature)):
            user.signature = Markup('<div>%s</div>') % user['name']

    # To avoid a cache memory error, we do not use @api.depends('all_group_ids').
    # This update is made manually during group implying updates.
    @api.depends('group_ids')
    def _compute_share(self):
        user_group_id = self.env['ir.model.data']._xmlid_to_res_id('base.group_user')
        internal_users = self.filtered_domain([('all_group_ids', 'in', [user_group_id])])
        internal_users.filtered(lambda u: u.share).share = False
        (self - internal_users).filtered(lambda u: not u.share).share = True

    @api.model
    def _recompute_user_share(self):
        """ Recalculate ``res.users.share`` and ``res.partner.partner_share`` in bulk via SQL.

        Changes in group relations or group hierarchy invalidate the share status of users
        and their associated partners. Resolving this dependency through standard ORM
        recordsets requires loading every user of every modified group, which causes
        memory overhead and poor performance O(N).

        This method executes a direct bulk SQL update in set-based queries, followed
        by ORM cache invalidation to ensure consistency across the environment.
        """
        internal_group_ids = list(self.env['res.groups']._get_internal_group_ids())

        # Invalidating the ORM cache to force reloading of SQL data
        self.env['res.users'].invalidate_model(['share'])
        self.env['res.partner'].invalidate_model(['partner_share'])

        # Update res_users: share = False if the user belongs to at least one internal group
        self.env.cr.execute("""
            WITH _share AS (
                SELECT u.id, any_value(r.gid) is null as share
                FROM res_users u
                LEFT JOIN res_groups_users_rel r
                    ON r.uid = u.id AND r.gid = ANY(%s)
                GROUP BY u.id
            )
            UPDATE res_users u
            SET share = s.share
            FROM _share s
            WHERE s.id = u.id AND s.share IS DISTINCT FROM u.share
        """, [internal_group_ids])

        # Update res_partner: partner_share IS NOT TRUE if the partner is linked to at least one internal user.
        self.env.cr.execute("""
            WITH _share AS (
                SELECT p.id, any_value(u.id) IS NULL as partner_share
                    FROM res_partner p
                LEFT JOIN res_users u
                    ON u.partner_id = p.id
                    AND u.share IS NOT TRUE
                GROUP BY p.id
            )
            UPDATE res_partner p
            SET partner_share = s.partner_share
            FROM _share s
            WHERE s.id = p.id AND s.partner_share IS DISTINCT FROM p.partner_share
        """)

    @api.depends('company_id')
    def _compute_companies_count(self):
        self.companies_count = self.env['res.company'].sudo().search_count([])

    @api.depends('tz')
    def _compute_tz_offset(self):
        for user in self:
            user.tz_offset = datetime.datetime.now(ZoneInfo(user.tz or 'UTC')).strftime('%z')

    @api.depends('all_group_ids')
    def _compute_accesses_count(self):
        for user in self:
            groups = user.all_group_ids
            user.accesses_count = len(groups.access_ids)
            user.groups_count = len(groups)

    @api.depends('res_users_settings_ids')
    def _compute_res_users_settings_id(self):
        for user in self:
            user.res_users_settings_id = user.res_users_settings_ids and user.res_users_settings_ids[0]

    @api.model
    def _search_res_users_settings_id(self, operator, operand):
        return Domain('res_users_settings_ids', operator, operand)

    @api.onchange('login')
    def on_change_login(self):
        if self.login and tools.single_email_re.match(self.login):
            self.email = self.login

    @api.onchange('parent_id')
    def onchange_parent_id(self):
        return self.partner_id.onchange_parent_id()

    @api.constrains('company_id', 'company_ids', 'active')
    def _check_user_company(self):
        for user in self.filtered(lambda u: u.active):
            if user.company_id not in user.company_ids:
                raise ValidationError(
                    _('Company %(company_name)s is not in the allowed companies for user %(user_name)s (%(company_allowed)s).',
                      company_name=user.company_id.name,
                      user_name=user.name,
                      company_allowed=', '.join(user.mapped('company_ids.name')))
                )

    @api.constrains('action_id')
    def _check_action_id(self):
        action_open_website = self.env.ref('base.action_open_website', raise_if_not_found=False)
        if action_open_website and any(user.action_id.id == action_open_website.id for user in self):
            raise ValidationError(_('The "App Switcher" action cannot be selected as home action.'))
        # We use sudo() because  "Access rights" admins can't read action models
        for user in self.sudo():
            if user.action_id.type == "ir.actions.client":
                # Prevent using reload actions.
                action = self.env["ir.actions.client"].browse(user.action_id.id)  # magic
                if action.tag == "reload":
                    raise ValidationError(_('The "%s" action cannot be selected as home action.', action.name))

            elif user.action_id.type == "ir.actions.act_window":
                # Restrict actions that include 'active_id' in their context.
                action = self.env["ir.actions.act_window"].browse(user.action_id.id)  # magic
                if not action.context:
                    continue
                if "active_id" in action.context:
                    raise ValidationError(
                        _('The action "%s" cannot be set as the home action because it requires a record to be selected beforehand.', action.name)
                    )

    @api.constrains('email', 'share')
    def _check_email(self):
        for user in self:
            if user.share and len(tools.email_normalize_all(user.email)) > 1:
                raise ValidationError(_('The user cannot have more than one email address.'))

    @api.constrains('group_ids')
    def _check_disjoint_groups(self):
        """We check that no users are both portal and users (same with public).
           This could typically happen because of implied groups.
        """
        user_type_groups = self.env['res.groups']._get_user_type_groups()
        for user in self:
            disjoint_groups = user.all_group_ids & user_type_groups
            if len(disjoint_groups) > 1:
                raise ValidationError(_(
                    "User %(user)s cannot be at the same time in exclusive groups %(groups)s.",
                    user=repr(user.name),
                    groups=", ".join(repr(g.display_name) for g in disjoint_groups),
                ))

    @api.constrains('group_ids')
    def _check_at_least_one_administrator(self):
        if not self.env.registry._init_modules:
            return  # ignore the constraint when updating the module 'base'
        if not self.env.ref('base.group_system').user_ids:
            raise ValidationError(_("You must have at least an administrator user."))

    @api.model
    def _has_field_access(self, field, operation):
        # For writing a field, the user has elevated privileges (sudo or manager
        # group) or the field is marked as user_writeable. The records which the
        # user can change are protected by record rules.
        return super()._has_field_access(field, operation) and (
            operation != 'write'
            or getattr(field, 'user_writeable', False)
            or self.env.su
            or self.env.user.has_group('base.group_erp_manager')
        )

    @api.model_create_multi
    def create(self, vals_list):
        users = super().create(vals_list)
        setting_vals = []
        for user in users:
            if not user.sudo().res_users_settings_ids and user._is_internal():
                setting_vals.append({'user_id': user.id})
            # if partner is global we keep it that way
            if user.partner_id.company_id:
                user.partner_id.company_id = user.company_id
            user.partner_id.active = user.active
            # Generate employee initals as avatar for internal users without image
            if not user.image_1920 and not user.share and user.name:
                user.image_1920 = user.partner_id._avatar_generate_svg()

        if setting_vals:
            self.env['res.users.settings'].sudo().create(setting_vals)
        return users

    def write(self, vals):
        if vals.get('active') and SUPERUSER_ID in self._ids:
            raise UserError(_("You cannot activate the superuser."))
        if vals.get('active') == False and self.env.uid in self._ids:  # noqa: E712
            raise UserError(_("You cannot deactivate the user you're currently logged in as."))

        if vals.get('active'):
            # unarchive partners before unarchiving the users
            self.partner_id.action_unarchive()

        if 'company_id' in vals or 'company_ids' in vals:
            # Access cache depends on the company, clear it
            self.env.transaction.invalidate_access_cache()
            # reset before the call to super to ensure `_check_company` sees the right company
            self._reset_cached_properties()

        if 'group_ids' in vals:
            old_group_ids = {user.id: user.group_ids.ids for user in self.sudo()}

        res = super().write(vals)

        if 'group_ids' in vals and self.env.context.get('no_group_change_log') is not NO_GROUP_CHANGE_LOG:
            # After write to make sure permission check passes
            self._log_group_changes(vals, old_group_ids)

        if 'company_id' in vals:
            for user in self:
                # if partner is global we keep it that way
                if user.partner_id.company_id and user.partner_id.company_id.id != vals['company_id']:
                    user.partner_id.write({'company_id': user.company_id.id})

        if 'company_id' in vals or 'company_ids' in vals:
            # reset after the call to super to ensure the wrong value wasn't cached because of automations or hooks
            self.env.transaction.invalidate_access_cache()
            self._reset_cached_properties()
        elif 'tz' in vals:
            # also reset for changes of the time zone
            self._reset_cached_properties()

        if 'group_ids' in vals and any(self._ids):
            # clear caches linked to the users
            self.env.invalidate_all()
            # Record-access results are cached per (uid, companies), not per groups.
            self.env.transaction.invalidate_access_cache()
            self.env.transaction.invalidate_ormcache()

        # per-method / per-model caches have been removed so the various
        # clear_cache/clear_caches methods pretty much just end up calling
        # Transaction.invalidate_ormcache
        invalidation_fields = self._get_invalidation_fields()
        if not invalidation_fields.isdisjoint(vals) and any(self._ids):
            self.env.transaction.invalidate_ormcache()

        return res

    def _reset_cached_properties(self):
        # Reset lazy properties `company` & `companies` on all envs,
        # This is unlikely in a business code to change the company of a user and then do business stuff
        # but in case it happens this is handled.
        # e.g. `account_test_savepoint.py` `setup_company_data`, triggered by `test_account_invoice_report.py`
        for env in list(self.env.transaction.envs):
            if env.user in self:
                reset_cached_properties(env)

    @api.ondelete(at_uninstall=True)
    def _unlink_except_master_data(self):
        portal_user_template = self.env.ref('base.template_portal_user_id', False)
        public_user = self.env.ref('base.public_user', False)
        if SUPERUSER_ID in self.ids:
            raise UserError(_('You can not remove the admin user as it is used internally for resources created by Odoo (updates, module installation, ...)'))
        user_admin = self.env.ref('base.user_admin', raise_if_not_found=False)
        if user_admin and user_admin in self:
            raise UserError(_('You cannot delete the admin user because it is utilized in various places (such as security configurations,...). Instead, archive it.'))
        self.env.transaction.invalidate_ormcache()
        if portal_user_template and portal_user_template in self:
            raise UserError(_('Deleting the template users is not allowed. Deleting this profile will compromise critical functionalities.'))
        if public_user and public_user in self:
            raise UserError(_("Deleting the public user is not allowed. Deleting this profile will compromise critical functionalities."))

    @api.ondelete(at_uninstall=True)
    def _unlink_cascade_private_filters(self):
        # ondelete=cascade on m2m only drops the link entries, so a filter left without users is deleted here
        self.env['ir.filters'].sudo().with_context(active_test=False).search(
            [('user_ids', 'in', self.ids)]
        ).filtered(lambda f: f.user_ids <= self).unlink()

    @api.model
    def name_search(self, name='', domain=None, operator='ilike', limit=100):
        domain = Domain(domain or Domain.TRUE)
        # first search only by login, then the normal search
        if (
            name and not operator in Domain.NEGATIVE_OPERATORS
            and (user := self.search_fetch(Domain('login', '=', name) & domain, ['display_name']))
        ):
            return [(user.id, user.display_name)]
        return super().name_search(name, domain, operator, limit)

    @api.model
    def _search_display_name(self, operator, value):
        domain = super()._search_display_name(operator, value)
        if operator in ('in', 'ilike') and value:
            name_domain = [('login', 'in', [value] if isinstance(value, str) else value)]
            # avoid searching both by login and name because they reside in two different tables
            # doing so prevents from using indexes and introduces a performance issue
            if users := self.search(name_domain):
                domain = [('id', 'in', users.ids)]
        return domain

    def copy_data(self, default=None):
        default = dict(default or {})
        vals_list = super().copy_data(default=default)
        for user, vals in zip(self, vals_list):
            if ('name' not in default) and ('partner_id' not in default):
                vals['name'] = _("%s (copy)", user.name)
            if 'login' not in default:
                vals['login'] = _("%s (copy)", user.login)
            # explicitly empty, so that it is not computed from the name
            vals.setdefault('signature', False)
        return vals_list

    @api.model
    @api.ormcache('self.env.uid')
    def context_get(self):
        # use read() to not read other fields: this must work while modifying
        # the schema of models res.users or res.partner
        try:
            context = self.env.user.read(['lang', 'tz'], load=False)[0]
        except IndexError:
            # user not found, no context information
            return frozendict()
        context.pop('id')

        # ensure lang is set and available
        # context > request > company > english > any lang installed
        langs = [code for code, _ in self.env['res.lang'].get_installed()]
        lang = context.get('lang')
        if lang not in langs:
            lang = request.best_lang if request else None
            if lang not in langs:
                lang = self.env.user.with_context(prefetch_fields=False).company_id.partner_id.lang
                if lang not in langs:
                    lang = DEFAULT_LANG
                    if lang not in langs:
                        lang = langs[0] if langs else DEFAULT_LANG
        context['lang'] = lang

        # ensure uid is set
        context['uid'] = self.env.uid

        return frozendict(context)

    @api.ormcache('self.id')
    def _get_company_ids(self):
        # use search() instead of `self.company_ids` to avoid extra query for `active_test`
        domain = [('active', '=', True), ('user_ids', 'in', self.id)]
        return (self.company_id | self.env['res.company'].search(domain))._ids

    @api.model
    def action_get(self):
        return self.sudo().env.ref('base.action_res_users_my').read()[0]

    @api.model
    def _get_invalidation_fields(self):
        return {
            'group_ids', 'active', 'lang', 'tz', 'company_id', 'company_ids',
            *self._get_session_token_fields()
        }

    @api.model
    def _update_last_login(self):
        # only create new records to avoid any side-effect on concurrent transactions
        # extra records will be deleted by the periodical garbage collection
        self.env['res.users.log'].sudo().create({}) # populated by defaults

    @api.model
    def _get_login_domain(self, login):
        return Domain('login', '=', login)

    @api.model
    def _get_email_domain(self, email):
        return Domain('email', '=ilike', escape_like_value(email or ''))

    @api.model
    def _get_login_order(self):
        return self._order

    def _login(self, credential, user_agent_env):
        login = credential['login']
        ip = request.httprequest.environ['REMOTE_ADDR'] if request else 'n/a'
        try:
            with self._assert_can_auth(user=login):
                user = self.sudo().search(self._get_login_domain(login), order=self._get_login_order(), limit=1)
                if not user:
                    # ruff: noqa: TRY301
                    raise AccessDenied()
                user = user.with_user(user).sudo()
                auth_info = user._check_credentials(credential, user_agent_env)
                tz = None
                if request and (browser_tz := request.cookies.get('tz')):
                    # browsers report the CLDR name, a deprecated alias for some
                    # zones, which ZoneInfo resolves to the canonical one
                    with contextlib.suppress(KeyError, ValueError):
                        tz = ZoneInfo(browser_tz).key
                if tz in all_timezones and (not user.tz or not user.login_date) and user.tz != tz:
                    # first login or missing tz -> set tz to browser tz
                    user.tz = tz
                user._update_last_login()
        except AccessDenied:
            _logger.info("Login failed for login:%s from %s", login, ip)
            raise

        _logger.info("Login successful for login:%s from %s", login, ip)

        return auth_info

    def _log_group_changes(self, vals, old_group_ids, editing_groups=None):
        ip_addr = request.httprequest.remote_addr if request else 'n/a'
        for user in self:
            if editing_groups:
                _logger.info(
                    "Group change: user %d with IP %s changed groups of user %d who belonged to %s by editing res.groups %s with %s",
                    self.env.user.id, ip_addr, user.id, old_group_ids[user.id], editing_groups, vals['user_ids'],
                )
            else:
                _logger.info(
                    "Group change: user %d with IP %s changed groups of user %d who belonged to %s with changes %s",
                    self.env.user.id, ip_addr, user.id, old_group_ids[user.id], vals['group_ids'],
                )

    def authenticate(self, credential, user_agent_env):
        """Verifies and returns the user ID corresponding to the given
        ``credential``, or False if there was no matching user.

        :param dict credential: a dictionary where the `type` key defines the authentication method and
            additional keys are passed as required per authentication method.
            For example:
            - { 'type': 'password', 'login': 'username', 'password': '123456' }
            - { 'type': 'webauthn', 'webauthn_response': '{json data}' }
        :param dict user_agent_env: environment dictionary describing any
            relevant environment attributes
        :return: auth_info
        :rtype: dict
        """
        auth_info = self._login(credential, user_agent_env=user_agent_env)
        if user_agent_env and user_agent_env.get('base_location'):
            env = self.env(user=auth_info['uid'])
            if env.user.has_group('base.group_system'):
                # Successfully logged in as system user!
                # Attempt to guess the web base url...
                try:
                    base = user_agent_env['base_location']
                    ICP = env['ir.config_parameter']
                    if not ICP.get_bool('web.base.url.freeze'):
                        ICP.set_str('web.base.url', base)
                        _logger.info("web.base.url set to %s", base)
                except Exception:
                    _logger.exception("Failed to update web.base.url configuration parameter")
        return auth_info

    def _after_session_login(self):
        """Hook called after the user's HTTP session is fully authenticated."""

    @api.model
    @api.ormcache('uid', 'passwd')
    def _check_uid_passwd(self, uid, passwd):
        """Verifies that the given (uid, password) is authorized and
           raise an exception if it is not.

           :returns: the id of the API key that ``passwd`` is, if any: its
               restrictions must be applied to the environment of the user,
               see :meth:`ResUsersApikeys._get_access_scope`."""
        if not passwd:
            # empty passwords disallowed for obvious security reasons
            raise AccessDenied()

        with self._assert_can_auth(user=uid):
            user = self.with_user(uid).env.user
            if not user.active:
                raise AccessDenied()
            credential = {'login': user.login, 'password': passwd, 'type': 'password'}
            auth_info = user._check_credentials(credential, {'interactive': False})
            return auth_info.get('apikey_id')

    def _get_session_token_fields(self):
        return {'id', 'login', 'password', 'active'}

    def _get_session_token_query_params(self):
        database_secret = SQL("SELECT value FROM ir_config_parameter WHERE key='database.secret'")
        fields = SQL(", ").join(
            SQL.identifier(self._table, fname)
            for fname in sorted(self._get_session_token_fields())
            # To handle `auth_passkey_key_ids`,
            # which we want in the `_get_session_token_fields` list for the cache invalidation mechanism
            # but which we do not want here as it isn't an actual column in the res_users table.
            # Instead, the left join to that table is done with an override of `_get_session_token_query_params`.
            if not self._fields[fname].relational
        )
        return {
            "select": SQL("(%s) as database_secret, %s", database_secret, fields),
            "from": SQL("res_users"),
            "joins": SQL(""),
            "where": SQL("res_users.id = %s", self.id),
            "group_by": SQL("res_users.id"),
        }

    @api.ormcache('sid')
    def _compute_session_token(self, sid):
        """ Compute a session token given a session id and a user id """
        # retrieve the fields used to generate the session token
        field_values = self._session_token_get_values()
        return self._session_token_hash_compute(sid, field_values)

    def _session_token_get_values(self):
        self.env.cr.execute(SQL(
            "SELECT %(select)s FROM %(from)s %(joins)s WHERE %(where)s GROUP BY %(group_by)s",
            **self._get_session_token_query_params(),
        ))
        if self.env.cr.rowcount != 1:
            self.env.transaction.invalidate_ormcache()
            return False
        data_fields = self.env.cr.fetchone()
        # create tuple with column name and value, allowing for overrides to manipulate the values
        cr_description = self.env.cr.description
        return tuple((column.name, data_fields[index]) for index, column in enumerate(cr_description))

    def _session_token_hash_compute(self, sid, field_values):
        if not field_values:
            return False
        # Generate hmac key using the column name and its value, only if the value is not None
        # To avoid invalidating sessions when installing a new feature modifying the session token computation
        # while not still being used.
        key_tuple = tuple((k, v) for k, v in field_values if v is not None)
        # encode the key tuple to a bytestring
        key = str(key_tuple).encode()
        # hmac the session id
        data = sid.encode()
        h = hmac.new(key, data, sha256)
        # return the session token with a prefix version
        return h.hexdigest()

    def _legacy_session_token_hash_compute(self, sid):
        field_values = self._session_token_get_values()
        if not field_values:
            return False
        # generate hmac key
        key = ('%s' % (tuple(f[1] for f in field_values),)).encode()
        # hmac the session id
        data = sid.encode()
        h = hmac.new(key, data, sha256)
        # keep in the cache the token
        return h.hexdigest()

    @api.model
    def change_password(self, old_passwd, new_passwd):
        """Change current user password. Old password must be provided explicitly
        to prevent hijacking an existing user session, or for cases where the cleartext
        password is not used to authenticate requests.

        :return: True
        :raise: odoo.exceptions.AccessDenied when old password is wrong
        :raise: odoo.exceptions.UserError when new password is not set or empty
        """
        if not old_passwd:
            raise AccessDenied()

        # alternatively: use identitycheck wizard?
        credential = {'login': self.env.user.login, 'password': old_passwd, 'type': 'password'}
        self._check_credentials(credential, {'interactive': True})

        # use self.env.user here, because it has uid=SUPERUSER_ID
        self.env.user._change_password(new_passwd)
        return True

    def _change_password(self, new_passwd):
        new_passwd = new_passwd.strip()
        if not new_passwd:
            raise UserError(_("Setting empty passwords is not allowed for security reasons!"))

        self._log_change_password("Password")

        self.password = new_passwd

    def _log_change_password(self, description):
        ip = request.httprequest.environ['REMOTE_ADDR'] if request else 'n/a'
        _logger.info(
            "%s change for %r (#%d) by %r (#%d) from %s",
            description,
            self.login,
            self.id,
            self.env.user.login,
            self.env.user.id,
            ip,
        )

    def _deactivate_portal_user(self, **post):
        """Try to remove the current portal user.

        This is used to give the opportunity to portal users to de-activate their accounts.
        Indeed, as the portal users can easily create accounts, they will sometimes wish
        it removed because they don't use this Odoo portal anymore.

        Before this feature, they would have to contact the website or the support to get
        their account removed, which could be tedious.
        """
        non_portal_users = self.filtered(lambda user: not user.share)
        if non_portal_users:
            raise AccessDenied(_(
                'Only the portal users can delete their accounts. '
                'The user(s) %s can not be deleted.',
                ', '.join(non_portal_users.mapped('name')),
            ))

        ip = request.httprequest.environ['REMOTE_ADDR'] if request else 'n/a'

        res_users_deletion_values = []

        for user in self:
            _logger.info(
                'Account deletion asked for "%s" (#%i) from %s. '
                'Archive the user and remove login information.',
                user.login, user.id, ip,
            )

            user.write({
                'login': f'__deleted_user_{user.id}_{time.time()}',
                'password': '',
            })
            user.api_key_ids._remove()

            res_users_deletion_values.append({
                'user_id': user.id,
                'state': 'todo',
            })

        # Here we try to archive the user / partner, and then add the user in a deletion
        # queue, to remove it from the database. As the deletion might fail (if the
        # partner is related to an invoice e.g.) it's important to archive it here.
        try:
            # A user can not self-deactivate
            self.with_user(SUPERUSER_ID).action_archive()
        except Exception:
            pass
        try:
            self.partner_id.action_archive()
        except Exception:
            pass
        # Add users in the deletion queue
        self.env['res.users.deletion'].create(res_users_deletion_values)

    def preference_save(self):
        return {
            'type': 'ir.actions.client',
            'tag': 'reload_context',
        }

    @check_identity
    def action_change_password_wizard(self):
        return {
            'type': 'ir.actions.act_window',
            'target': 'new',
            'res_model': 'change.password.wizard',
            'view_mode': 'form',
            'name': 'Change Password',
            'context': {'active_ids': self.ids, 'active_model': 'res.users'}
        }

    @check_identity
    def preference_change_password(self):
        return {
            'type': 'ir.actions.act_window',
            'target': 'new',
            'res_model': 'change.password.own',
            'view_mode': 'form',
        }

    @check_identity
    def api_key_wizard(self):
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'res.users.apikeys.description',
            'name': 'Create API Key',
            'target': 'new',
            'views': [(False, 'form')],
        }

    @check_identity
    def action_revoke_all_devices(self):
        # self.env.user is sudo by default
        # Need sudo to bypass access error for removing the devices of portal user
        return (self.env.user if self.id == self.env.uid else self)._action_revoke_all_devices()

    def _action_revoke_all_devices(self):
        sessions = self.env["res.session"].search([("user_id", "=", self.id)])
        sessions.filtered(lambda d: not d.is_current)._revoke()
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    @api.readonly
    def has_groups(self, group_spec: str) -> bool:
        """ Return whether user ``self`` satisfies the given group restrictions
        ``group_spec``, i.e., whether it is member of at least one of the groups,
        and is not a member of any of the groups preceded by ``!``.

        Note that the group ``"base.group_no_one"`` is only effective in debug
        mode, just like method :meth:`~.has_group` does.

        :param str group_spec: comma-separated list of fully-qualified group
            external IDs, optionally preceded by ``!``.
            Example:``"base.group_user,base.group_portal,!base.group_system"``.
        """
        if group_spec == '.':
            return False

        positives = []
        negatives = []
        for group_ext_id in group_spec.split(','):
            assert group_ext_id == group_ext_id.strip(), "spaces detected in group definition"
            if group_ext_id.startswith('!'):
                negatives.append(group_ext_id[1:])
            else:
                positives.append(group_ext_id)

        # for the sake of performance, check negatives first
        if any(self.has_group(ext_id) for ext_id in negatives):
            return False
        if any(self.has_group(ext_id) for ext_id in positives):
            return True
        return not positives

    @api.readonly
    def has_group(self, group_ext_id: str) -> bool:
        """ Return whether user ``self`` belongs to the given group (given by its
        fully-qualified external ID).

        Note that the group ``"base.group_no_one"`` is only effective in debug
        mode: the method returns ``True`` if the user belongs to the group and
        the current request is in debug mode.
        """
        self.ensure_one()
        if not (self.env.su or self == self.env.user or self.env.user._has_group('base.group_user')):
            # this prevents RPC calls from non-internal users to retrieve
            # information about other users
            raise AccessError(_("You can ony call user.has_group() with your current user."))

        result = self._has_group(group_ext_id)
        if group_ext_id == 'base.group_no_one':
            result = result and bool(request and request.session.debug)
        return result

    def _has_group(self, group_ext_id: str) -> bool:
        """ Return whether user ``self`` belongs to the given group.

        :param str group_ext_id: external ID (XML ID) of the group.
           Must be provided in fully-qualified form (``module.ext_id``), as there
           is no implicit module to use..
        :return: True if user ``self`` is a member of the group with the
           given external ID (XML ID), else False.
        """
        group_id = self.env['res.groups']._get_group_definitions().get_id(group_ext_id)
        # for new record don't fill the ormcache
        return group_id in (self._get_group_ids() if self.id else self.all_group_ids._origin._ids)

    @api.ormcache('self.id', '(self.env.access_scope.add_groups, self.env.access_scope.drop_groups) if self.id == self.env.uid else None')
    def _get_group_ids(self):
        """ Return ``self``'s group ids (as a tuple), adjusted by the access
        scope of the environment (see :meth:`~odoo.models.BaseModel.with_group`)."""
        self.ensure_one()
        # `with_context({})` because this method is decorated with `@ormcache('self._ids')`,
        # it cannot depend on the context (e.g. `active_test`, `lang`, ...)
        group_ids = self.with_context({}).all_group_ids._ids
        # the adjustments only concern the user of the environment
        scope = self.env.access_scope if self.id == self.env.uid else NO_ACCESS_SCOPE
        if scope.add_groups or scope.drop_groups:
            group_ids = tuple(sorted(
                (set(group_ids) | scope.add_groups) - scope.drop_groups
            ))
        return group_ids

    def _get_effective_groups(self):
        """ Return the groups (and implied groups) of ``self`` as a recordset,
        adjusted by the access scope of the environment, like
        :meth:`_get_group_ids`.  Use it, not ``all_group_ids``, to decide what
        the current request is allowed to do: ``all_group_ids`` is the real
        membership of the user. """
        self.ensure_one()
        return self.env['res.groups'].browse(self._get_group_ids())

    def _action_show(self):
        """Directly access the form view"""
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'res.users',
            'context': {'create': False},
            'name': _('Users'),
            'view_mode': 'form',
            'views': [[self.env.ref('base.view_users_form').id, 'form']],
            'domain': [('id', 'in', self.ids)],
        }

    def action_show_groups(self):
        self.ensure_one()
        return {
            'name': _('Groups'),
            'view_mode': 'list,form',
            'res_model': 'res.groups',
            'type': 'ir.actions.act_window',
            'context': {'create': False, 'delete': False},
            'domain': [('id', 'in', self.all_group_ids.ids)],
            'target': 'current',
        }

    def action_show_accesses(self):
        self.ensure_one()
        return {
            'name': _('Access Rights'),
            'view_mode': 'list,form',
            'res_model': 'ir.access',
            'type': 'ir.actions.act_window',
            'context': {'create': False, 'delete': False},
            'domain': [('group_id', 'in', self.all_group_ids.ids)],
            'target': 'current',
        }

    def _is_internal(self):
        self.ensure_one()
        return self.sudo().has_group('base.group_user')

    def _is_regular(self):
        """ An internal user that is not a light one. """
        self.ensure_one()
        return self.sudo().role in ('regular_user', 'group_system')

    def _is_portal(self):
        self.ensure_one()
        return self.sudo().has_group('base.group_portal')

    def _is_public(self):
        self.ensure_one()
        return self.sudo().has_group('base.group_public')

    def _is_system(self):
        self.ensure_one()
        return self.sudo().has_group('base.group_system')

    def _is_admin(self):
        self.ensure_one()
        return self._is_superuser() or self.sudo().has_group('base.group_erp_manager')

    def _is_superuser(self):
        self.ensure_one()
        return self.id == SUPERUSER_ID

    @api.model
    def get_company_currency_id(self):
        return self.env.company.currency_id.id

    @api.ormcache(cache='stable')
    def _crypt_context(self):
        """ Passlib CryptContext instance used to encrypt and verify
        passwords. Can be overridden if technical, legal or political matters
        require different kdfs than the provided default.

        The work factor of the default KDF can be configured using the
        ``password.hashing.rounds`` ICP.
        """
        cfg = self.env['ir.config_parameter'].sudo()
        return CryptContext(
            # kdf which can be verified by the context. The default encryption
            # kdf is the first of the list
            ['pbkdf2_sha512', 'plaintext'],
            # deprecated algorithms are still verified as usual, but
            # ``needs_update`` will indicate that the stored hash should be
            # replaced by a more recent algorithm.
            deprecated=['auto'],
            pbkdf2_sha512__rounds=max(MIN_ROUNDS, cfg.get_int('password.hashing.rounds')),
        )

    @contextlib.contextmanager
    def _assert_can_auth(self, user=None):
        """ Checks that the current environment even allows the current auth
        request to happen.

        The baseline implementation is a simple linear login cooldown: after
        a number of failures trying to log-in, the user (by login) is put on
        cooldown. During the cooldown period, login *attempts* are ignored
        and logged.

        :param user: user id or login, for logging purpose

        .. warning::

            The login counter is not shared between workers and not
            specifically thread-safe, the feature exists mostly for
            rate-limiting on large number of login attempts (brute-forcing
            passwords) so that should not be much of an issue.

            For a more complex strategy (e.g. database or distribute storage)
            override this method. To simply change the cooldown criteria
            (configuration, ...) override _on_login_cooldown instead.

        .. note::

            This is a *context manager* so it can be called around the login
            procedure without having to call it itself.
        """
        # needs request for remote address
        if not request:
            yield
            return

        reg = self.env.registry
        failures_map = getattr(reg, '_login_failures', None)
        if failures_map is None:
            failures_map = reg._login_failures = collections.defaultdict(lambda : (0, datetime.datetime.min))

        source = request.httprequest.remote_addr
        (failures, previous) = failures_map[source]
        if self._on_login_cooldown(failures, previous):
            _logger.warning(
                "Login attempt ignored for %s (user %r) on %s: "
                "%d failures since last success, last failure at %s. "
                "You can configure the number of login failures before a "
                "user is put on cooldown as well as the duration in the "
                "System Parameters. Disable this feature by setting "
                "\"base.login_cooldown_after\" to 0.",
                source, user or "?", self.env.cr.dbname, failures, previous)
            if ipaddress.ip_address(source).is_private:
                message = ("The rate-limited IP address %s is classified as private "
                          "and *might* be a proxy. If your Odoo is behind a proxy, "
                          "it may be mis-configured. Check that you are running "
                          "Odoo in Proxy Mode and that the proxy is properly configured, see "
                          f"{documentation_url}/administration/install/deploy.html#https for details.")
                _logger.warning(message, source)
            raise AccessDenied(_("Too many login failures, please wait a bit before trying again."))

        try:
            yield
        except AccessDenied:
            (failures, __) = reg._login_failures[source]
            reg._login_failures[source] = (failures + 1, datetime.datetime.now())
            raise
        else:
            reg._login_failures.pop(source, None)

    def _on_login_cooldown(self, failures, previous):
        """ Decides whether the user trying to log in is currently
        "on cooldown" and not even allowed to attempt logging in.

        The default cooldown function simply puts the user on cooldown for
        <login_cooldown_duration> seconds after each failure following the
        <login_cooldown_after>th (0 to disable).

        Can be overridden to implement more complex backoff strategies, or
        e.g. wind down or reset the cooldown period as the previous failure
        recedes into the far past.

        :param int failures: number of recorded failures (since last success)
        :param previous: timestamp of previous failure
        :type previous:  datetime.datetime
        :returns: whether the user is currently in cooldown phase (true if cooldown, false if no cooldown and login can continue)
        :rtype: bool
        """
        cfg = self.env['ir.config_parameter'].sudo()
        min_failures = cfg.get_int('base.login_cooldown_after', 5)
        if min_failures == 0:
            return False

        delay = cfg.get_int('base.login_cooldown_duration') or 60
        return failures >= min_failures and (datetime.datetime.now() - previous) < datetime.timedelta(seconds=delay)

    def _register_hook(self):
        if hasattr(self, 'check_credentials'):
            _logger.warning("The check_credentials method of res.users has been renamed _check_credentials. One of your installed modules defines one, but it will not be called anymore.")

    def _mfa_type(self):
        """ If an MFA method is enabled, returns its type as a string. """
        return

    def _mfa_url(self):
        """ If an MFA method is enabled, returns the URL for its second step. """
        return


ResUsersPatchedInTest = ResUsers


class UsersMultiCompany(models.Model):
    _inherit = 'res.users'

    @api.model_create_multi
    def create(self, vals_list):
        users = super().create(vals_list)
        group_multi_company_id = self.env['ir.model.data']._xmlid_to_res_id(
            'base.group_multi_company', raise_if_not_found=False)
        if group_multi_company_id:
            for user in users:
                company_count = len(user.sudo().company_ids)
                if company_count <= 1 and group_multi_company_id in user.group_ids.ids:
                    user.write({'group_ids': [Command.unlink(group_multi_company_id)]})
                elif company_count > 1 and group_multi_company_id not in user.group_ids.ids:
                    user.write({'group_ids': [Command.link(group_multi_company_id)]})
        return users

    def write(self, vals):
        res = super().write(vals)
        if 'company_ids' not in vals:
            return res
        group_multi_company_id = self.env['ir.model.data']._xmlid_to_res_id(
            'base.group_multi_company', raise_if_not_found=False)
        if group_multi_company_id:
            for user in self:
                company_count = len(user.sudo().company_ids)
                if company_count <= 1 and group_multi_company_id in user.group_ids.ids:
                    user.write({'group_ids': [Command.unlink(group_multi_company_id)]})
                elif company_count > 1 and group_multi_company_id not in user.group_ids.ids:
                    user.write({'group_ids': [Command.link(group_multi_company_id)]})
        return res

    @api.model
    def new(self, values=None, origin=None, ref=None):
        if values is None:
            values = {}
        user = super().new(values=values, origin=origin, ref=ref)

        if origin:
            return user
        group_multi_company_id = self.env['ir.model.data']._xmlid_to_res_id(
            'base.group_multi_company', raise_if_not_found=False)
        if group_multi_company_id:
            company_count = len(user.sudo().company_ids)
            if company_count <= 1 and group_multi_company_id in user.group_ids.ids:
                user.update({'group_ids': [Command.unlink(group_multi_company_id)]})
            elif company_count > 1 and group_multi_company_id not in user.group_ids.ids:
                user.update({'group_ids': [Command.link(group_multi_company_id)]})
        return user


class ResUsersIdentitycheck(models.TransientModel):
    """ Wizard used to re-check the user's credentials (password) and eventually
    revoke access to his account to every device he has an active session on.

    Might be useful before the more security-sensitive operations, users might be
    leaving their computer unlocked & unattended. Re-checking credentials mitigates
    some of the risk of a third party using such an unattended device to manipulate
    the account.
    """
    _name = 'res.users.identitycheck'
    _description = "Password Check Wizard"

    request = fields.Char(readonly=True, groups=fields.NO_ACCESS)
    auth_method = fields.Selection([('password', 'Password')], default=lambda self: self._get_default_auth_method())
    password = fields.Char(store=False)

    def _get_default_auth_method(self):
        return 'password'

    def _check_identity(self):
        try:
            credential = {
                'login': self.env.user.login,
                'password': self.env.context.get('password'),
                'type': 'password',
            }
            self.create_uid._check_credentials(credential, {'interactive': True})
        except AccessDenied:
            raise UserError(_("Incorrect Password, try again or click on Forgot Password to reset your password."))

    def run_check(self):
        # The password must be in the context with the key name `'password'`
        assert request, "This method can only be accessed over HTTP"
        self._check_identity()

        request.session['identity-check-last'] = time.time()
        ctx, model, ids, method, args, kwargs = json.loads(self.sudo().request)
        method = getattr(self.env(context=ctx)[model].browse(ids), method)
        assert getattr(method, '__has_check_identity', False)
        return method(*args, **kwargs)

#----------------------------------------------------------
# change password wizard
#----------------------------------------------------------


class ChangePasswordWizard(models.TransientModel):
    """ A wizard to manage the change of users' passwords. """
    _name = 'change.password.wizard'
    _description = "Change Password Wizard"
    _transient_max_hours = 0.2

    def _default_user_ids(self):
        user_ids = self.env.context.get('active_model') == 'res.users' and self.env.context.get('active_ids') or []
        return [
            Command.create({'user_id': user.id, 'user_login': user.login})
            for user in self.env['res.users'].browse(user_ids)
        ]

    user_ids = fields.One2many('change.password.user', 'wizard_id', string='Users', default=_default_user_ids)

    def change_password_button(self):
        self.ensure_one()
        return self.user_ids.change_password_button()


class ChangePasswordUser(models.TransientModel):
    """ A model to configure users in the change password wizard. """
    _name = 'change.password.user'
    _description = 'User, Change Password Wizard'
    wizard_id = fields.Many2one('change.password.wizard', string='Wizard', required=True, ondelete='cascade')
    user_id = fields.Many2one('res.users', string='User', required=True, ondelete='cascade')
    user_login = fields.Char(string='User Login', readonly=True)
    new_passwd = fields.Char(string='New Password', default='')

    @check_identity
    def change_password_button(self):
        for line in self:
            if line.new_passwd:
                line.user_id._change_password(line.new_passwd)
        # don't keep temporary passwords in the database longer than necessary
        self.write({'new_passwd': False})
        if self.env.user in self.user_id:
            return {'type': 'ir.actions.client', 'tag': 'reload'}
        return {'type': 'ir.actions.act_window_close'}


class ChangePasswordOwn(models.TransientModel):
    _name = 'change.password.own'
    _description = "User, change own password wizard"
    _transient_max_hours = 0.1

    new_password = fields.Char(string="New Password")
    confirm_password = fields.Char(string="New Password (Confirmation)")

    @api.constrains('new_password', 'confirm_password')
    def _check_password_confirmation(self):
        for record in self:
            if record.confirm_password != record.new_password:
                raise ValidationError(_("The new password and its confirmation must be identical."))

    @check_identity
    def change_password(self):
        self.env.user._change_password(self.new_password)
        self.unlink()
        # reload to avoid a session expired error
        # would be great to update the session id in-place, but it seems dicey
        return {'type': 'ir.actions.client', 'tag': 'reload'}


INDEX_SIZE = 8  # in hex digits, so 4 bytes, or 20% of the key
assert api_key.TOKEN_LENGTH * 8 - INDEX_SIZE * 4 >= 128, \
    "the hidden part of the API key must have at least 128 bits of entropy"
KEY_CRYPT_CONTEXT = CryptContext(
    # default is 29000 rounds which is 25~50ms, which is probably unnecessary
    # given in this case all the keys are completely random data: dictionary
    # attacks on API keys isn't much of a concern
    ['pbkdf2_sha512'], pbkdf2_sha512__rounds=6000,
)
DEFAULT_PROGRAMMATIC_API_KEYS_LIMIT = 10  # programmatic API key creation is refused if the user already has at least this amount of API keys


class ResUsersApikeys(models.Model):
    _name = 'res.users.apikeys'
    _description = 'User API Key'
    _auto = False # so we can have a secret column
    _allow_sudo_commands = False

    name = fields.Char("Description", required=True, readonly=True)
    user_id = fields.Many2one('res.users', index=True, required=True, readonly=True, ondelete="cascade")
    scope = fields.Char("Scope", required=True, readonly=True)
    create_date = fields.Datetime("Creation Date", readonly=True)
    expiration_date = fields.Datetime("Expiration Date", readonly=True)
    index = fields.Char("Identifier", required=True, readonly=True,
        help="First characters of the key, used to identify it (e.g. in the server logs)")
    readonly = fields.Boolean("Readonly", compute='_compute_readonly', readonly=True)
    # kept apart from group_ids, so that deleting the groups of a key (e.g. when
    # their module is uninstalled) never lifts its limits
    group_limited = fields.Boolean("Limited to Groups", readonly=True)
    group_ids = fields.Many2many(
        'res.groups', string="Groups", readonly=True,
        help="Without groups, the key has the same access rights as its user. "
             "With groups, the key is limited to these groups (and the groups they imply), "
             "which must be a subset of the groups of its user.",
    )
    access_ids = fields.One2many(
        'res.users.apikeys.access', 'apikey_id', string="Restrictions", readonly=True,
        help="Restrictions added to the ones of the user when the key is used.",
    )

    def init(self):
        table = SQL.identifier(self._table)
        self.env.cr.execute(SQL("""
        CREATE TABLE IF NOT EXISTS %(table)s (
            id serial primary key,
            name varchar not null,
            user_id integer not null REFERENCES res_users(id) ON DELETE CASCADE,
            scope varchar,
            expiration_date timestamp without time zone,
            index varchar(%(index_size)s) not null CHECK (char_length(index) = %(index_size)s),
            key varchar not null,
            create_date timestamp without time zone DEFAULT (now() at time zone 'utc')
        )
        """, table=table, index_size=INDEX_SIZE))
        self.env.cr.execute(SQL(
            "ALTER TABLE %s ADD COLUMN IF NOT EXISTS group_limited boolean", table,
        ))

        index_name = self._table + "_user_id_index_idx"
        if len(index_name) > 63:
            # unique determinist index name
            index_name = self._table[:50] + "_idx_" + sha256(self._table.encode()).hexdigest()[:8]
        self.env.cr.execute(SQL(
            "CREATE INDEX IF NOT EXISTS %s ON %s (user_id, index)",
            SQL.identifier(index_name),
            table,
        ))
        # the ORM does not create the many2many tables of non-_auto models
        if self._fields['group_ids'].store:
            self._fields['group_ids'].update_db(self, {})

    @check_identity
    def remove(self):
        return self._remove()

    def _remove(self):
        """Use the remove() method to remove an API Key. This method implement logic,
        but won't check the identity (mainly used to remove trusted devices)"""
        if not self:
            return {'type': 'ir.actions.act_window_close'}
        if self.env.su or self.env.user._is_system() or self.mapped('user_id') == self.env.user:
            ip = request.httprequest.environ['REMOTE_ADDR'] if request else 'n/a'
            _logger.info("API key(s) removed: scope: <%s> for '%s' (#%s) from %s",
               self.mapped('scope'), self.env.user.login, self.env.uid, ip)
            self.sudo().unlink()
            self.env.transaction.invalidate_ormcache()
            return {'type': 'ir.actions.act_window_close'}
        raise AccessError(_("You can not remove API keys unless they're yours or you are a system user"))

    def _check_credentials(self, *, scope, key):
        """ Return the user of the key, or ``None`` if it is invalid or limited:
        a caller that only gets a user cannot apply the limits of the key, see
        :meth:`_authenticate`. """
        return _check_apikey_credentials(self.env.cr, scope=scope, key=key, table=self._table)

    def _authenticate(self, *, scope, key):
        """ Check an API key and return the pair ``(user_id, apikey_id)``, or
        ``(None, None)`` if the key is invalid.  The restrictions of the key
        must then be applied to the environment of the user, see
        :meth:`_get_access_scope`.
        """
        return _find_apikey(self.env.cr, scope=scope, key=key, table=self._table)

    # the 'groups' cache is invalidated when the groups or their implied groups change
    @api.model
    @api.ormcache('apikey_id', cache='groups')
    def _get_access_scope(self, apikey_id):
        """ Return the :class:`~odoo.orm.environments.AccessScope` that limits the
        access rights of the user of the given API key, to pass to
        ``request.update_env()`` or ``Environment()``.

        The groups of the key are applied with ``without_group()``, its
        restrictions with ``with_restriction()``.
        """
        if not apikey_id:
            return NO_ACCESS_SCOPE
        key = self.sudo().browse(apikey_id)
        env = key.env
        scope = NO_ACCESS_SCOPE
        if key.group_limited or key.group_ids:
            Groups = env['res.groups']
            all_ids = Groups._get_group_definitions().get_all_ids()
            allowed_ids = Groups._get_access_group_ids(key.group_ids, implied=True)
            scope = Groups.without_group(*(set(all_ids) - allowed_ids)).env.access_scope
        restrictions = []
        for access in key.access_ids:
            if access.model not in env.registry:
                continue  # its module is uninstalled
            try:
                domain = env['res.users.apikeys.access']._parse_domain(access.model, access.domain)
            except ValidationError:
                # fail closed if the domain is no longer valid, e.g. a field was removed
                _logger.warning("Invalid restriction %s of API key %s", access.id, apikey_id)
                domain = Domain.FALSE
            restrictions.append(Restriction(access.model, access.operation, domain))
        return scope._replace(restrictions=scope.restrictions + tuple(restrictions))

    def _check_expiration_date(self, date):
        # To be in a sudoed environment or to be an administrator
        # to create a persistent key (no expiration date) or
        # to exceed the maximum duration determined by the user's privileges.
        if self.env.su or self.env.user._is_system():
            return
        if not date:
            raise ValidationError(_("The API key must have an expiration date"))
        max_duration = max((group.api_key_duration for group in self.env.user._get_effective_groups()), default=0) or 1.0
        if date > datetime.datetime.now() + datetime.timedelta(days=max_duration):
            raise ValidationError(_("You cannot exceed %(duration)s days.", duration=max_duration))
        if date <= datetime.datetime.now():
            raise ValidationError(_("You cannot set an expiration date in the past."))

    @api.depends('index')
    def _compute_readonly(self):
        for record in self:
            record.readonly = record.index.startswith(api_key.READONLY_PREFIX)

    def _generate(self, scope, name, expiration_date, readonly=False, *, group_ids=(), access_vals_list=()):
        """Generates an api key.

        :param str scope: the scope of the key.
        :param str name: the name of the key, mainly intended to be displayed in the UI.
        :param datetime.datetime expiration_date: the expiration date of the key.
        :param bool readonly: whether the generated token be granted read/write or
            read-only accesses.
        :param group_ids: the groups the key is limited to (see field ``group_ids``)
        :param access_vals_list: the key's restrictions (see field ``access_ids``),
            as dicts with keys ``model`` (model name), ``operation`` and ``domain``
        :returns: the key.
        :rtype: str

        Note:
        This method must be called in sudo to use a duration
        greater than that allowed by the user's privileges.
        For a persistent key (infinite duration), no value for expiration date.
        """
        self._check_expiration_date(expiration_date)
        # no need to clear the LRU when *adding* a key, only when removing
        k = api_key.new_api_key(readonly=readonly)
        self.env.user.invalidate_recordset(['api_key_ids'])
        self.env.cr.execute(SQL("""
            INSERT INTO %s (name, user_id, scope, expiration_date, key, index)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            SQL.identifier(self._table),
            name, self.env.user.id, scope, expiration_date or None, KEY_CRYPT_CONTEXT.hash(k), k[:INDEX_SIZE]
        ))
        [apikey_id] = self.env.cr.fetchone()
        self.browse(apikey_id)._set_restrictions(group_ids, access_vals_list)

        ip = request.httprequest.environ['REMOTE_ADDR'] if request else 'n/a'
        _logger.info("%s generated: scope: <%s> for '%s' (#%s) from %s",
            self._description, scope, self.env.user.login, self.env.uid, ip)

        return k

    def _set_restrictions(self, group_ids, access_vals_list):
        """ Limit the access rights of the new API key ``self``, see fields
        ``group_ids`` and ``access_ids``.

        A key created from an environment whose access rights are already
        limited (e.g. a request authenticated with a key, or ``without_group()``)
        inherits the limits of the latter: a key cannot be more powerful than
        its creator.
        """
        self.ensure_one()
        scope = self.env.access_scope
        user = self.env.user.with_context({})
        # the groups of the key must be a subset of the groups of its user,
        # which are already limited by the environment
        user_group_ids = set(user.all_group_ids._ids) & set(user._get_group_ids())
        groups = self.env['res.groups'].browse(group_ids)
        if groups:
            if not set(groups._ids) <= user_group_ids:
                raise ValidationError(self.env._("The groups of an API key must be a subset of the groups of its user."))
        elif scope.drop_groups:
            # may be empty: the key then has no group at all
            groups = self.env['res.groups'].browse(user_group_ids)
        if groups or scope.drop_groups:
            self.sudo().write({'group_limited': True, 'group_ids': [Command.set(groups.ids)]})

        # restrictions can only reduce the access rights of the user, and nobody
        # can create them directly
        inherited = [
            {'model': model_name, 'operation': operations, 'domain': repr(list(domain))}
            for model_name, operations, domain in scope.restrictions
        ]
        self.env['res.users.apikeys.access'].sudo().create([
            {
                'apikey_id': self.id,
                'model': vals['model'],
                'operation': vals['operation'],
                'domain': vals.get('domain') or '[]',
            }
            for vals in (*access_vals_list, *inherited)
        ])
        # the key is read with raw SQL
        self.env.flush_all()

    def _ensure_can_manage_keys_programmatically(self):
        # Administrators would not be restricted by the ICP check alone,
        # as they could temporarily enable the setting via set_bool().
        # However, this is considered bad practice because it would create a time window
        # where anyone could manage API keys programmatically.
        # Additionally, the enable / call / restore process involves three distinct calls,
        # which is not atomic and prone to errors (e.g., server unavailability during restore),
        # potentially leaving the configuration enabled for all users.
        # To avoid this, an exception is made for Administrators.
        # However, if programmatic API key management were to be enabled by default,
        # this exception should be removed, as disabling the feature should be global.
        ICP = self.env['ir.config_parameter'].sudo()
        programmatic_api_keys_enabled = str2bool(ICP.get_bool('base.enable_programmatic_api_keys'), False)
        if not (self.env.su or self.env.user._is_system() or programmatic_api_keys_enabled):
            raise UserError(_("Programmatic API keys are not enabled"))

    @api.model
    def generate(self, key, scope, name, expiration_date, readonly=False):
        """
        Generate a new API key with an existing API key.
        The provided `key` must be an existing API key that belongs to the current user.
        Its scope must be compatible with `scope`.
        The `expiration_date` must be allowed for the user's group.

        To renew a key, generate the new one, store it, and then call `revoke` on the previous one.

        :param str key: an active API key belonging to the current user
        :param str scope: the scope of the key.
        :param str name: the name of the key, mainly intended to be displayed in the UI.
        :param str|datetime.datetime expiration_date: the expiration date of the key. String values
            may be either ISO 8601 dates (``"2026-12-30"``) or space-separated datetimes
            (``"2026-12-30 14:30:00"``).
        :param bool readonly: whether the generated token be granted read/write or
            read-only accesses.
        :returns: the key.
        :rtype: str
        """
        self._ensure_can_manage_keys_programmatically()

        with self.env['res.users']._assert_can_auth(user=key[:INDEX_SIZE]):
            if not isinstance(expiration_date, datetime.datetime):
                expiration_date = fields.Datetime.from_string(expiration_date)

            nb_keys = self.search_count([('user_id', '=', self.env.uid),
                                         '|', ('expiration_date', '=', False), ('expiration_date', '>=', self.env.cr.now())])
            try:
                ICP = self.env['ir.config_parameter'].sudo()
                nb_keys_limit = int(ICP.get_int('base.programmatic_api_keys_limit', DEFAULT_PROGRAMMATIC_API_KEYS_LIMIT))
            except ValueError:
                _logger.warning("Invalid value for 'base.programmatic_api_keys_limit', using default value.")
                nb_keys_limit = DEFAULT_PROGRAMMATIC_API_KEYS_LIMIT
            if nb_keys >= nb_keys_limit:
                raise UserError(_('Limit of %s API keys is reached for programmatic creation', nb_keys_limit))

            # A key can only generate credentials for its own scope.
            #
            # This is enforced in _check_credentials by validating scope usage,
            # and the validated scope is then reused when calling _generate.

            uid, _apikey_id = self.env['res.users.apikeys']._authenticate(scope=scope, key=key)
            if not uid or uid != self.env.uid:
                raise AccessDenied(_("The provided API key is invalid or does not belong to the current user."))
            new_key = self._generate(scope, name, expiration_date, readonly)
            _logger.info("%s %r generated from %r", self._description, new_key[:INDEX_SIZE], key[:INDEX_SIZE])

            return new_key

    @api.model
    def revoke(self, key):
        """
        Revoke an existing API key.
        If it exists, the `key` will be removed from the server.

        :param str key: the API key that has to be revoked
        """
        self._ensure_can_manage_keys_programmatically()
        assert key, "key required"
        with self.env['res.users']._assert_can_auth(user=key[:INDEX_SIZE]):
            self.env.cr.execute(SQL('''
                SELECT id, key
                FROM %(table)s
                WHERE
                    index = %(index)s
                    AND (
                        expiration_date IS NULL OR
                        expiration_date >= now() at time zone 'utc'
                    )
            ''', table=SQL.identifier(self._table), index=key[:INDEX_SIZE]))
            for key_id, current_key in self.env.cr.fetchall():
                if key and KEY_CRYPT_CONTEXT.verify(key, current_key):
                    self.env['res.users.apikeys'].browse(key_id)._remove()
                    return True
            raise AccessDenied(_("The provided API key is invalid."))

    @api.autovacuum
    def _gc_user_apikeys(self):
        self.env.cr.execute(SQL("""
            DELETE FROM %s
            WHERE
                expiration_date IS NOT NULL AND
                expiration_date < now() at time zone 'utc'
        """, SQL.identifier(self._table)))
        _logger.info("GC %r delete %d entries", self._name, self.env.cr.rowcount)


def _check_apikey_credentials(cr, *, scope, key, table='res_users_apikeys'):
    """
    Check an API key that is not limited: the caller only gets a user, so it
    cannot apply the limits of a key (see :func:`_find_apikey` and
    :meth:`ResUsersApikeys._get_access_scope`), which is then refused.

    :param odoo.sql_db.BaseCursor cr: database cursor
    :param str scope:                 scope of the API key
    :param str key:                   the API key to verify
    :param str|None table:            optional table name
    :returns:                         user_id if key is valid and not limited, None otherwise
    :rtype: int|None
    """
    user_id, apikey_id = _find_apikey(cr, scope=scope, key=key, table=table)
    if apikey_id and table == 'res_users_apikeys':
        cr.execute(SQL('''
            SELECT group_limited OR EXISTS (SELECT FROM res_users_apikeys_access WHERE apikey_id = %s)
            FROM res_users_apikeys WHERE id = %s
        ''', apikey_id, apikey_id))
        if cr.fetchone()[0]:
            # the caller only gets a user: it cannot apply the limits of the key
            return None
    return user_id


def _find_apikey(cr, *, scope, key, table='res_users_apikeys'):
    """
    Check an API key.

    :returns:                         pair (user_id, apikey_id) if key is valid, (None, None) otherwise
    :rtype: tuple
    """
    assert scope and key, "scope and key required"
    index = key[:INDEX_SIZE]
    cr.execute(SQL('''
        SELECT %(table)s.id, user_id, key
        FROM %(table)s INNER JOIN res_users u ON (u.id = user_id)
        WHERE
            u.active and index = %(index)s
            AND scope = %(scope)s
            AND (
                expiration_date IS NULL OR
                expiration_date >= now() at time zone 'utc'
            )
    ''',
    index=index, scope=scope, table=SQL.identifier(table)))
    for apikey_id, user_id, current_key in cr.fetchall():
        if key and KEY_CRYPT_CONTEXT.verify(key, current_key):
            return user_id, apikey_id
    return None, None


class ResUsersApikeysAccess(models.Model):
    """ A restriction of an API key, like an ir.access restriction that only
    applies to the requests authenticated with the key (see
    :meth:`~odoo.models.BaseModel.with_restriction`).  Restrictions cannot be
    modified: they are created with their key, and deleted with it.
    """
    _name = 'res.users.apikeys.access'
    _description = 'API Key Restriction'
    _order = 'apikey_id, id'
    _allow_sudo_commands = False

    apikey_id = fields.Many2one('res.users.apikeys', string="API Key", required=True, readonly=True, index=True, ondelete='cascade')
    # the name of the model, not a many2one to ir.model: the restriction must not
    # be deleted with the model when its module is uninstalled, otherwise the key
    # would get full access to the model once the module is installed again
    model = fields.Char(string="Model", required=True, readonly=True)
    operation = fields.Selection(list(CRUD_SELECTION.items()), required=True, readonly=True)
    domain = fields.Char(
        required=True, readonly=True, default="[]",
        help="The key can only perform the operations on the records matching this domain.",
    )

    def init(self):
        super().init()
        # res.users.apikeys is not an ordinary model (_auto=False), so the ORM
        # does not create this foreign key by itself
        self.pool.add_foreign_key(self._table, 'apikey_id', 'res_users_apikeys', 'id', 'cascade', self, 'base')

    @api.depends('model', 'operation')
    def _compute_display_name(self):
        # users cannot read ir.model, but its names are translated
        models = self.env['ir.model'].sudo().search_fetch([('model', 'in', self.mapped('model'))], ['model', 'name'])
        model_names = {model.model: model.name for model in models}
        for access in self:
            access.display_name = f"{model_names.get(access.model, access.model)} ({access.operation})"

    @api.constrains('model', 'domain')
    def _check_domain(self):
        # restrictions are created as superuser: check them with the access
        # rights of the user
        Access = self.sudo(False)
        for access in self:
            Access._parse_domain(access.model, access.domain)

    @api.model
    def _parse_domain(self, model_name, domain):
        """ Return the given restriction domain as a :class:`Domain`, or raise a
        :class:`ValidationError` if it is not allowed.

        Restrictions are written by users, but evaluated without the access
        rights of the user.  Their domain must therefore be a literal (no
        code), and only use stored fields of the model itself that the user can
        read (no path through related records): the restriction can then only
        depend on values the user can read anyway.
        """
        if model_name not in self.env:
            raise ValidationError(self.env._("Invalid model %s.", model_name))
        model = self.env[model_name]
        try:
            result = Domain(ast.literal_eval(domain))
            result.validate(model.sudo())
        except (ValueError, SyntaxError, TypeError) as e:
            raise ValidationError(self.env._("Invalid domain %(domain)s: %(error)s", domain=domain, error=e)) from e
        for condition in result.iter_conditions():
            field = model._fields.get(condition.field_expr)
            if (
                field is None
                or not field.store
                or field.type in ('one2many', 'many2many')
                or condition.operator in ('any', 'not any', 'any!', 'not any!', 'child_of', 'parent_of', 'access')
            ):
                raise ValidationError(self.env._(
                    "Invalid domain %(domain)s: an API key restriction can only compare stored fields "
                    "of the model itself, without related records.",
                    domain=domain,
                ))
            if field.relational and not all(
                value is False or isinstance(value, int)
                for value in (
                    condition.value
                    if isinstance(condition.value, (list, tuple, set, frozenset))
                    else (condition.value,)
                )
            ):
                # a name search would depend on records the user cannot read
                raise ValidationError(self.env._(
                    "Invalid domain %(domain)s: an API key restriction can only compare "
                    "a relational field with ids.",
                    domain=domain,
                ))
            if not model.has_field_access(field, 'read'):
                raise ValidationError(self.env._("You cannot restrict an API key on field %s.", field.name))
        return result


class ResUsersApikeysDescription(models.TransientModel):
    _name = 'res.users.apikeys.description'
    _description = 'API Key Description'

    def _selection_duration(self):
        # duration value is a string representing the number of days.
        durations = [
            ('1', '1 Day'),
            ('30', '1 Month'),
            ('365', '1 Year'),
        ]
        persistent_duration = ('0', 'Never')  # Magic value to detect an infinite duration
        if self.env.su or self.env.user._is_system():
            return durations + [persistent_duration]
        max_duration = max((group.api_key_duration for group in self.env.user._get_effective_groups()), default=0) or 1.0
        return list(filter(
            lambda duration: int(duration[0]) <= max_duration, durations
        ))

    def _default_duration(self):
        # Default to 1 month ('30') if that duration is available for the user's group,
        # otherwise fall back to the shortest available duration (the first option).
        selection = self._selection_duration()
        return '30' if '30' in dict(selection) else selection[0][0]

    name = fields.Char("Description", required=True)
    scope = fields.Selection(
        [('rpc', 'RPC')],
        help="""
        A token with scope 'A' can only be used for endpoints requiring a bearer token of scope 'A' and
        can't be used for endpoints requiring any other scope than 'A'.
        """,
        string='Scope',
        required=True,
        default='rpc',
    )
    available_scopes_count = fields.Integer(compute='_compute_available_scopes_count')
    duration = fields.Selection(
        selection='_selection_duration', string='Duration', required=True,
        default=_default_duration,
    )
    expiration_date = fields.Datetime('Expiration Date', compute='_compute_expiration_date', store=True, readonly=False)
    readonly = fields.Boolean("Readonly", help="Whether the generated token be granted read/write or read-only accesses.", default=False)
    group_ids = fields.Many2many(
        'res.groups', string="Groups",
        domain=lambda self: [('id', 'in', self.env.user._get_group_ids())],
        help="Leave empty to give the key the same access rights as you. "
             "Otherwise the key is limited to these groups (and the groups they imply).",
    )
    access_ids = fields.One2many(
        'res.users.apikeys.description.access', 'description_id', string="Restrictions",
        help="Restrictions added to your own ones when the key is used.",
    )

    @api.depends('duration')
    def _compute_expiration_date(self):
        for record in self:
            duration = int(record.duration)
            if duration >= 0:
                record.expiration_date = (
                    fields.Date.today() + datetime.timedelta(days=duration)
                    if int(record.duration)
                    else None
                )

    @api.depends('scope')
    def _compute_available_scopes_count(self):
        selection_values = self._fields['scope'].get_values(self.env)
        for record in self:
            record.available_scopes_count = len(selection_values)

    @api.onchange('expiration_date')
    def _onchange_expiration_date(self):
        try:
            self.env['res.users.apikeys']._check_expiration_date(self.expiration_date)
        except UserError as error:
            warning = {
                'type': 'notification',
                'title': _('The API key duration is not correct.'),
                'message': error.args[0]
            }
            return {'warning': warning}

    @api.model_create_multi
    def create(self, vals_list):
        res = super().create(vals_list)
        self.env['res.users.apikeys']._check_expiration_date(res.expiration_date)
        return res

    @check_identity
    def make_key(self):
        # only create keys for users who can delete their keys
        self.check_access_make_key()

        description = self.sudo()
        k = self.env['res.users.apikeys']._generate(
            description.scope,
            description.name,
            self.expiration_date,
            self.readonly,
            group_ids=self.group_ids.ids,
            access_vals_list=[line._get_access_values() for line in self.access_ids],
        )
        scope = description.scope
        base_url = ((request and request.httprequest.url_root) or "<Your URL>").rstrip('/')
        description.unlink()

        return {
            'type': 'ir.actions.act_window',
            'res_model': 'res.users.apikeys.show',
            'name': self.env._('Save your API Key'),
            'views': [(False, 'form')],
            'target': 'new',
            'context': {
                'default_key': k,
                'default_scope': scope,
                'default_base_url': base_url,
            },
        }

    def check_access_make_key(self):
        if not self.env.user._is_internal():
            raise AccessError(_("Only internal users can create API keys"))


class ResUsersApikeysDescriptionAccess(models.TransientModel):
    _name = 'res.users.apikeys.description.access'
    _description = 'API Key Restriction'

    description_id = fields.Many2one('res.users.apikeys.description', required=True, ondelete='cascade', index=True)
    # not a many2one to ir.model, as users cannot read ir.model
    model = fields.Selection(selection='_selection_model', string="Model", required=True)
    for_create = fields.Boolean("Create", default=True)
    for_read = fields.Boolean("Read", default=True)
    for_write = fields.Boolean("Update", default=True)
    for_unlink = fields.Boolean("Delete", default=True)
    domain = fields.Char(
        default="[]",
        help="The key can only perform the selected operations on the records matching this domain.",
    )

    @api.model
    def _selection_model(self):
        """ Return the models the current user can read, by name. """
        model_names = [
            model_name
            for model_name, model_class in self.env.registry.items()
            if not (model_class._abstract or model_class._transient)
            and self.env[model_name].has_access('read')
        ]
        # users cannot read ir.model, but its names are translated
        models = self.env['ir.model'].sudo().search_fetch([('model', 'in', model_names)], ['model', 'name'])
        return sorted(
            ((model.model, f"{model.name} ({model.model})") for model in models),
            key=lambda item: item[1],
        )

    def _get_access_values(self):
        """ Return the values of the restriction to create, see ``res.users.apikeys._generate()``. """
        self.ensure_one()
        operation = ''.join(
            letter
            for letter, enabled in (
                ('c', self.for_create), ('r', self.for_read), ('u', self.for_write), ('d', self.for_unlink),
            )
            if enabled
        )
        if not operation:
            raise UserError(self.env._("Select at least one operation for the restriction on %s.", self.model))
        return {'model': self.model, 'operation': operation, 'domain': self.domain}


class ResUsersApikeysShow(models.Model):
    _name = 'res.users.apikeys.show'
    _description = 'Show API Key'
    _auto = False  # no table
    _table_sql = SQL('(0)')

    # the field 'id' is necessary for the onchange that returns the value of 'key'
    id = fields.Id()
    key = fields.Char(readonly=True)
    scope = fields.Char(readonly=True)
    base_url = fields.Char(readonly=True)
