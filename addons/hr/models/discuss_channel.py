# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class Channel(models.Model):
    _inherit = 'discuss.channel'

    subscription_department_ids = fields.Many2many(
        'hr.department', string='HR Departments',
        help='Automatically subscribe members of those departments to the channel.')

    @api.constrains('subscription_department_ids')
    def _constraint_subscription_department_ids_channel(self):
        failing_channels = self.sudo().filtered(lambda channel: channel.channel_type != 'channel' and channel.subscription_department_ids)
        if failing_channels:
            raise ValidationError(_("For %(channels)s, channel_type should be 'channel' to have the department auto-subscription.", channels=', '.join([ch.name for ch in failing_channels])))

    def _subscribe_users_automatically_get_members(self):
        """ Auto-subscribe members of a department to a channel """
        new_members = super(Channel, self)._subscribe_users_automatically_get_members()
        channels = self.filtered("subscription_department_ids")
        if not channels:
            return new_members
        employees = self.env["hr.employee"].search_fetch(
            [
                ("department_id", "child_of", channels.subscription_department_ids.ids),
                ("department_id.active", "=", True),
                ("user_id.partner_id.active", "=", True),
            ],
            field_names=["department_id", "user_id"],
        )
        partner_ids_by_department = defaultdict(set)
        for department, department_employees in employees.grouped("department_id").items():
            partner_ids = department_employees.user_id.partner_id.ids
            for department_id in department.parent_path.split("/")[:-1]:
                partner_ids_by_department[int(department_id)].update(partner_ids)
        for channel in channels:
            partner_ids = set(new_members[channel.id]).union(
                *(partner_ids_by_department[department_id] for department_id in channel.subscription_department_ids.ids),
            )
            new_members[channel.id] = list(partner_ids.difference(channel.channel_partner_ids.ids))
        return new_members

    def write(self, vals):
        res = super(Channel, self).write(vals)
        if vals.get('subscription_department_ids'):
            self._subscribe_users_automatically()
        return res
