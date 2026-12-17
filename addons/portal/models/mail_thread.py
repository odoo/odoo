# Part of Odoo. See LICENSE file for full copyright and licensing details.

import hashlib
import hmac

from odoo import api, models, _
from odoo.addons.portal.utils import get_portal_partner, validate_thread_with_hash_pid, validate_thread_with_token


class MailThread(models.AbstractModel):
    _inherit = 'mail.thread'

    _mail_post_token_field = 'access_token' # token field for external posts, to be overridden

    def _notify_get_recipients_groups(self, message, model_description):
        groups = super()._notify_get_recipients_groups(message, model_description)
        if not self:
            return groups

        portal_enabled = isinstance(self, self.env.registry['portal.mixin'])
        if not portal_enabled:
            return groups

        customer = self._mail_get_partners(introspect_fields=False)[self.id]
        if customer:
            # sudo: mail.thread - user posting with read access should be able to create token when
            # notifying other customers that need it
            access_token = self.sudo()._portal_ensure_token()
            params = {}
            if access_token:
                params['access_token'] = access_token
            if sign_token := self._sign_token(customer.id):
                params['pid'] = customer.id
                params['hash'] = sign_token
            # sudo: mail.thread - user posting with read access should be able to get/create signup
            # token when notifying other customers that need it
            params.update(customer.sudo().signup_get_auth_param()[customer.id])
            access_link = self._notify_get_action_link('view', **params)

            new_group = [
                ('portal_customer', lambda pdata: pdata['id'] == customer.id, {
                    'active': True,
                    'button_access': {
                        'url': access_link,
                    },
                    'has_button_access': True,
                })
            ]
        else:
            new_group = []

        # enable portal users that should have access through portal (if not access rights
        # will do their duty)
        portal_group = next(group for group in groups if group[0] == 'portal')
        portal_group[2]['active'] = True
        portal_group[2]['has_button_access'] = True

        return new_group + groups

    def _sign_token(self, pid):
        """Generate a secure hash for this record with the email of the recipient with whom the record have been shared.

        This is used to determine who is opening the link
        to be able for the recipient to post messages on the document's portal view.
        """
        self.ensure_one()
        # check token field exists
        if self._mail_post_token_field not in self._fields:
            raise NotImplementedError(_(
                "Model %(model_name)s does not support token signature, as it does not have %(field_name)s field.",
                model_name=self._name,
                field_name=self._mail_post_token_field
            ))
        # no token, no signature, easing further checks
        if not self[self._mail_post_token_field]:
            return ''
        # sign token
        return self._build_sign_token((self.env.cr.dbname, self[self._mail_post_token_field], pid))

    @api.model
    def _build_sign_token(self, token):
        secret = self.env["ir.config_parameter"].sudo().get_str("database.secret")
        return hmac.new(secret.encode('utf-8'), repr(token).encode('utf-8'), hashlib.sha256).hexdigest()

    def _portal_get_parent_hash_token(self, pid):
        """ Overridden in models which have M2o 'parent' field and can be shared on
        either an individual basis or indirectly in a group via the M2o record.

        :return: False or logical parent's _sign_token() result
        """
        return False

    @api.model
    def _get_allowed_access_params(self):
        return super()._get_allowed_access_params() | {'hash', 'pid', 'token'}

    @api.model
    def _get_thread_with_access(self, thread_id, *, hash=None, pid=None, token=None, **kwargs):
        if thread := super()._get_thread_with_access(thread_id, hash=hash, pid=pid, token=token, **kwargs):
            return thread
        thread = self.browse(thread_id).sudo()
        if validate_thread_with_hash_pid(thread, hash, pid) or validate_thread_with_token(thread, token):
            return thread
        return self.browse()

    @api.model
    def _filter_messages_with_update_access(self, messages, *, hash=None, pid=None, token=None, **kwargs):
        """ Public users holding access parameters (token or hash / pid) can
        update messages authored by the partner they give access to. """
        valid = super()._filter_messages_with_update_access(messages, hash=hash, pid=pid, token=token, **kwargs)
        if not self.env.user._is_public() or not (token or (hash and pid)):
            return valid
        for res_id, thread_messages in (messages - valid).filtered("res_id").grouped("res_id").items():
            # sudo: mail.thread - access parameters are validated against the thread
            if partner := get_portal_partner(self.browse(res_id).sudo(), hash, pid, token):
                # sudo: mail.message - checking authorship of readable messages
                valid |= thread_messages.filtered(lambda message: message.sudo().author_id == partner)
        return valid
