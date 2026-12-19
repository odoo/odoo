# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.fields import Domain
from odoo.addons.mail.tools.discuss import Store


class ResUsers(models.Model):
    _inherit = "res.users"

    is_in_call = fields.Boolean("Is in call", related="partner_id.is_in_call")

    @api.model_create_multi
    def create(self, vals_list):
        users = super().create(vals_list)
        self.env["discuss.channel"].search([("group_ids", "in", users.all_group_ids.ids)])._subscribe_users_automatically()
        return users

    def write(self, vals):
        res = super().write(vals)
        if "active" in vals and not vals["active"]:
            self._unsubscribe_from_non_public_channels(reset_role=True)
        if vals.get("group_ids"):
            # form: {'group_ids': [(3, 10), (3, 3), (4, 10), (4, 3)]} or {'group_ids': [(6, 0, [ids]}
            user_group_ids = [command[1] for command in vals["group_ids"] if command[0] == 4]
            user_group_ids += [id for command in vals["group_ids"] if command[0] == 6 for id in command[2]]
            user_group_ids = self.env['res.groups'].browse(user_group_ids).all_implied_ids._ids
            self.env["discuss.channel"].search([("group_ids", "in", user_group_ids)])._subscribe_users_automatically()
        return res

    @api.ondelete(at_uninstall=False)
    def _unsubscribe_from_non_public_channels(self, reset_role=False):
        """This method un-subscribes users from group restricted channels. Main purpose
        of this method is to prevent sending internal communication to archived / deleted users.
        """
        domain = [("partner_id", "in", self.partner_id.ids)]
        # sudo: discuss.channel.member - removing member of other users based on channel restrictions
        current_cm = self.env["discuss.channel.member"].sudo().search(domain)
        if reset_role:
            current_cm.filtered("channel_role").write({"channel_role": False})
        current_cm.filtered(
            lambda cm: (
                cm.channel_id.channel_type == "channel"
                and cm.channel_id.group_public_id
                and not (
                    cm.channel_id.group_public_id & (cm.partner_id.user_ids - self).all_group_ids
                )
            )
        ).unlink()

    def _get_channel_types_with_tab_by_role(self):
        """Return the `_types_showing_tab_when_pinned` whose tab the user gets from their role,
        pinned channel or not."""
        self.ensure_one()
        return []

    def _get_channel_types_with_tab(self):
        """Return the `_types_showing_tab_when_pinned` whose tab the user gets, from their role or
        from an active pinned channel."""
        self.ensure_one()
        by_role = self._get_channel_types_with_tab_by_role()
        to_check = [t for t in self.env["discuss.channel"]._types_showing_tab_when_pinned() if t not in by_role]
        if not to_check or self._is_public():
            return sorted(by_role)
        # sudo: discuss.channel - only the user's own channels, skip access rules for performance
        groups = self.env["discuss.channel"].sudo()._read_group(
            [
                ("channel_type", "in", to_check),
                ("channel_member_ids", "any", [("partner_id", "=", self.partner_id.id), ("is_pinned", "=", True)]),
            ],
            ["channel_type"],
        )
        return sorted(by_role + [channel_type for (channel_type,) in groups])

    def _store_init_fields(self, res: Store.FieldList):
        super()._store_init_fields(res)
        res.one(
            "res_users_settings_id",
            "_store_settings_fields",
            value=self.env["res.users.settings"]._find_or_create_for_user,
            version=False,
        )

    def _store_init_global_fields(self, res: Store.FieldList):
        super()._store_init_global_fields(res)
        # sudo: ir.config_parameter - reading hard-coded config params to check their existence, safe to
        # return whether the features are enabled
        get_bool = self.env["ir.config_parameter"].sudo().get_bool
        res.attr("hasGifPickerFeature", get_bool("discuss.use_klipy_api"))
        res.attr("hasMessageTranslationFeature", get_bool("mail.use_google_translate_api"))
        res.attr(
            "hasCannedResponses",
            self.env["mail.canned.response"].sudo().search_count(
                Domain("create_uid", "=", self.id)
                | Domain("group_ids", "in", self.all_group_ids.ids),
                limit=1,
            ) > 0,
        )
        res.attr(
            "channel_types_with_seen_infos",
            sorted(self.env["discuss.channel"]._types_allowing_seen_infos()),
        )
        res.attr("channel_types_with_tab", self._get_channel_types_with_tab())
