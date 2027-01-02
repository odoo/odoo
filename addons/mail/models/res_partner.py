# Part of Odoo. See LICENSE file for full copyright and licensing details.

import re

from odoo import _, api, fields, models, tools
from odoo.fields import Domain
from odoo.tools.misc import limited_field_access_token
from odoo.addons.mail.tools.discuss import Store
from odoo.exceptions import AccessError


class ResPartner(models.Model):
    """ Update partner to add a field about notification preferences. Add a generic opt-out field that can be used
       to restrict usage of automatic email templates. """
    _name = 'res.partner'
    _inherit = ['mail.thread.blacklist', 'res.partner', 'mail.activity.mixin', 'discuss.call.log.mixin']
    _explanation = "Adds communication and activity management to contacts. It enables the chatter (message history), email blacklisting, and the ability to schedule activities."
    _mail_flat_thread = False
    _mail_post_access = 'read'

    # override to add and order tracking
    name = fields.Char(tracking=1)
    email = fields.Char(tracking=1)
    email_normalized = fields.Char(index='btree_not_null')
    phone = fields.Char(tracking=2)
    parent_id = fields.Many2one(tracking=3)
    user_id = fields.Many2one(tracking=4)
    vat = fields.Char(tracking=5)
    # tracked field used for chatter logging purposes
    # we need this to be readable inline as tracking messages use inline HTML nodes
    contact_address_inline = fields.Char(tracking=True)

    def _get_display_name_email(self):
        return self.email_normalized or super()._get_display_name_email()

    # pseudo computes

    def _get_needaction_count(self):
        """ compute the number of needaction of the current partner """
        self.ensure_one()
        self.env['mail.notification'].flush_model(['read_date', 'res_partner_id'])
        self.env.cr.execute("""
            SELECT count(*) as needaction_count
            FROM mail_notification R
            WHERE R.res_partner_id = %s AND R.read_date IS NULL""", (self.id,))
        return self.env.cr.dictfetchall()[0].get('needaction_count')

    # ------------------------------------------------------------
    # MESSAGING
    # ------------------------------------------------------------

    def _update_address(self, vals):
        if (
            not self.env.context.get('tracking_disable')
            and not self.env.context.get('mail_notrack')
            and any(fname in vals for fname in self._address_fields())
        ):
            self._track_prepare({'contact_address_inline'})
        return super()._update_address(vals)

    def _mail_get_partners(self, introspect_fields=False):
        return dict((partner.id, partner) for partner in self)

    @api.model
    def _get_call_log_partner_domain(self, partners):
        """ A contact is not about a partner through a field: it is that partner. """
        return Domain('id', 'in', partners.ids)

    @api.model
    def _get_call_log_partner_tiers(self):
        """ The tiers of partners a call was held with, in order: whoever attended it,
        then their commercial partners, then the other contacts of those. Void tiers
        are left out, and nothing is returned when no call is being logged. """
        partner_ids = self.env.context.get('log_channel_partner_ids')
        if not partner_ids:
            return []
        # keep archived contacts, since they still took part in the call
        # sudo: res.partner - only ids are read, to sort what the user's own search returns,
        # attendees of other companies included
        partners_sudo = self.sudo().with_context(active_test=False)
        attendees = partners_sudo.browse(partner_ids).exists()
        commercial_partners = attendees.commercial_partner_id - attendees
        commercial_contacts = partners_sudo.search(
            [('id', 'child_of', attendees.commercial_partner_id.ids)],
        )
        other_contacts = commercial_contacts - attendees - commercial_partners
        return [tier for tier in (attendees, commercial_partners, other_contacts) if tier]

    # ------------------------------------------------------------
    # ORM
    # ------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        # partner being created in a lot of use cases, by default consider creator
        # want to follow the record
        mail_create_nosubscribe = self.env.context.get('mail_create_nosubscribe', True)
        return super(ResPartner, self.with_context(mail_create_nosubscribe=mail_create_nosubscribe)).create(vals_list)

    @api.model
    def _get_view_cache_key(self, view_id=None, view_type='form', **options):
        """Add context variable force_email in the key as _get_view depends on it."""
        key = super()._get_view_cache_key(view_id, view_type, **options)
        return key + (self.env.context.get('force_email'),)

    @api.model
    def find_or_create(self, email, assert_valid_email=False):
        """ Override to use the email_normalized field. """
        if not email:
            raise ValueError(_('An email is required for find_or_create to work'))

        parsed_name, parsed_email_normalized = tools.parse_contact_from_email(email)
        if not parsed_email_normalized and assert_valid_email:
            raise ValueError(_('%(email)s is not recognized as a valid email. This is required to create a new customer.'))
        if parsed_email_normalized:
            partners = self.search([('email_normalized', '=', parsed_email_normalized)], limit=1)
            if partners:
                return partners

        # We don't want to call `super()` to avoid searching twice on the email
        # Especially when the search `email =ilike` cannot be as efficient as
        # a search on email_normalized with a btree index
        # If you want to override `find_or_create()` your module should depend on `mail`
        create_values = {self._rec_name: parsed_name or parsed_email_normalized}
        if parsed_email_normalized:  # otherwise keep default_email in context
            create_values['email'] = parsed_email_normalized
        return self.create(create_values)

    @api.model
    def _find_or_create_from_emails(self, emails, ban_emails=None,
                                    filter_found=None, additional_values=None,
                                    no_create=False, sort_key=None, sort_reverse=True):
        """ Based on a list of emails, find or (optionally) create partners.
        If an email is not unique (e.g. multi-email input), only the first found
        valid email in input is considered. Filter and sort options allow to
        tweak the way we link emails to partners (e.g. share partners only, ...).

        Optional additional values allow to customize the created partner. Data
        are given per normalized email as it the creation criterion.

        When an email is invalid but not void, it is used for search or create.
        It allows updating it afterwards e.g. with notifications resend which
        allows fixing typos / wrong emails.

        :param list emails: list of emails that can be formatted;
        :param list ban_emails: optional list of banished emails e.g. because
          it may interfere with master data like aliases;
        :param callable filter_found: if given, filters found partners based on emails;
        :param dict additional_values: additional values per normalized or
          raw invalid email given to partner creation. Typically used to
          propagate a company_id and customer information from related record.
          If email cannot be normalized, raw value is used as dict key instead;
        :param sort_key: an optional sorting key for sorting partners before
          finding one with matching email normalized. When several partners
          have the same email, users might want to give a preference based
          on e.g. company, being a customer or not, ... Default ordering is
          to use 'id ASC', which means older partners first as they are considered
          as more relevant compared to default 'complete_name';
        :param bool sort_reverse: given to sorted (see 'reverse' argument of sort);
        :param bool no_create: skip the 'create' part of 'find or create'. Allows
          to use tool as 'find and sort' without adding new partners in db;

        :return: res.partner records in a list, following order of emails. Using
          a list allows to to keep Falsy values when no match;
        :rtype: list
        """
        additional_values = additional_values or {}
        partners, tocreate_vals_list = self.env['res.partner'], []
        name_emails = [tools.parse_contact_from_email(email) for email in emails]

        # find valid emails_normalized, filtering out false / void values, and search
        # for existing partners based on those emails
        emails_normalized = {email_normalized
                             for _name, email_normalized in name_emails
                             if email_normalized and email_normalized not in (ban_emails or [])}
        # find partners for invalid (but not void) emails, aka either invalid email
        # either no email and a name that will be used as email
        names = {
            name.strip()
            for name, email_normalized in name_emails
            if not email_normalized and name.strip() and name.strip() not in (ban_emails or [])
        }
        if emails_normalized or names:
            domains = []
            if emails_normalized:
                domains.append([('email_normalized', 'in', list(emails_normalized))])
            if names:
                domains.append([('email', 'in', list(names))])
            partners += self.search(Domain.OR(domains), order='id ASC')
            if filter_found:
                partners = partners.filtered(filter_found)

        if not no_create:
            # create partners for valid email without any existing partner. Keep
            # only first found occurrence of each normalized email, aka: ('Norbert',
            # 'norbert@gmail.com'), ('Norbert With Surname', 'norbert@gmail.com')'
            # -> a single partner is created for email 'norbert@gmail.com'
            seen = set()
            notfound_emails = emails_normalized - set(partners.mapped('email_normalized'))
            notfound_name_emails = [
                name_email
                for name_email in name_emails
                if name_email[1] in notfound_emails and name_email[1] not in seen
                and not seen.add(name_email[1])
            ]
            tocreate_vals_list += [
                {
                    self._rec_name: name or email_normalized,
                    'email': email_normalized,
                    **additional_values.get(email_normalized, {}),
                }
                for name, email_normalized in notfound_name_emails
                if email_normalized not in (ban_emails or [])
            ]
            # create partners for invalid emails (aka name and not email_normalized)
            # without any existing partner
            tocreate_vals_list += [
                {
                    self._rec_name: name,
                    'email': name,
                    **additional_values.get(name, {}),
                }
                for name in names if name not in partners.mapped('email') and name not in (ban_emails or [])
            ]
            # create partners once, avoid current user being followers of those
            if tocreate_vals_list:
                partners += self.with_context(mail_create_nosubscribe=True).create(tocreate_vals_list)

        # sort partners (already ordered based on search)
        if sort_key:
            partners = partners.sorted(key=sort_key, reverse=sort_reverse)

        return [
            next(
                (partner for partner in partners
                    if (email_normalized and partner.email_normalized == email_normalized)
                    or (not email_normalized and email and partner.email == email)
                    or (not email_normalized and name and partner.name == name)
                ),
                self.env['res.partner']
            )
            for (name, email_normalized), email in zip(name_emails, emails)
        ]

    # ------------------------------------------------------------
    # DISCUSS
    # ------------------------------------------------------------

    def _get_mention_token(self):
        """Return a scoped limited access token that indicates the current partner
        can be mentioned in messages.

        :rtype: str
        """
        self.ensure_one()
        return limited_field_access_token(self, "id", scope="mail.message_mention")

    def _store_avatar_fields(self, res: Store.FieldList):
        res.attr(
            "avatar_128_access_token", lambda p: p._get_avatar_128_access_token(), version=False,
        )
        res.attr("write_date")

    def _store_im_status_fields(self, res: Store.FieldList):
        # sudo: res.users - can access IM status of accessible partners
        res.many("user_ids", "_store_im_status_fields", sudo=True)

    def _store_mention_fields(self, res: Store.FieldList):
        res.attr("mention_token", lambda p: p._get_mention_token(), version=False)

    def _store_avatar_card_fields(self, res: Store.FieldList):
        res.extend(["name", "partner_share"])
        self._store_avatar_fields(res)
        res.from_method("_store_im_status_fields", internal=True)
        # sudo: can access avatar card fields of user of accessible partner
        res.one("main_user_id", "_store_avatar_card_fields", sudo=True, version=False)
        if res.is_for_internal_users():
            res.extend(["email_normalized", "phone", "tz"])
            res.attr("email", predicate=lambda p: not p.email_normalized)

    def _store_partner_fields(self, res: Store.FieldList):
        res.extend(["active", "is_company", "name", "partner_share"])
        self._store_avatar_fields(res)
        res.from_method("_store_im_status_fields", internal=True)
        # sudo: to access portal user of another company in chatter
        res.one("main_user_id", "_store_main_user_fields", sudo=True, version=False)
        res.extend(["email_normalized", "tz"], internal=True)
        res.attr("email", predicate=lambda p: not p.email_normalized, internal=True)

    @api.readonly
    @api.model
    def get_mention_suggestions(self, search, limit=8, internal_users_only=False):
        """ Return 'limit'-first partners' such that the name or email matches a 'search' string.
            Prioritize partners that are also (internal) users, and then extend the research to all partners.
        """
        domain = self._get_mention_suggestions_domain(search)
        if internal_users_only:
            domain &= Domain("partner_share", "=", False)
        store = Store().add(
            self._search_mention_suggestions(domain, limit),
            lambda res: (
                res.from_method("_store_partner_fields"),
                res.from_method("_store_mention_fields"),
            ),
        )
        try:
            roles = self.env["res.role"].search([("name", "ilike", search)], limit=8)
            # Counts the role members: no write_date reflects it.
            store.add(
                roles,
                lambda res: (res.attr("active"), res.attr("name"), res.attr("user_ids_count", version=False)),
            )
        except AccessError:
            pass
        return store

    @api.model
    def _get_mention_suggestions_domain(self, search):
        return (Domain('name', 'ilike', search) | Domain('email', 'ilike', search)) & Domain('active', '=', True)

    @api.model
    def _search_mention_suggestions(self, domain, limit, extra_domain=None):
        domain = Domain(domain)
        domain_is_user = Domain('user_ids', '!=', False) & Domain('user_ids.active', '=', True) & domain
        priority_conditions = [
            domain_is_user & Domain('partner_share', '=', False),  # Search partners that are internal users
            domain_is_user,  # Search partners that are users
            domain,  # Search partners that are not users
        ]
        if extra_domain:
            priority_conditions.append(Domain(extra_domain))
        partners = self.env['res.partner']
        for domain in priority_conditions:
            remaining_limit = limit - len(partners)
            if remaining_limit <= 0:
                break
            # We are using _search to avoid the default order that is
            # automatically added by the search method. "Order by" makes the query
            # really slow.
            query = self._search(Domain('id', 'not in', partners.ids) & domain, limit=remaining_limit)
            partners |= self.browse(query)
        return partners
