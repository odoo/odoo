# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models

from odoo.addons.mail.tools.discuss import Store


class DiscussChannel(models.Model):
    _inherit = "discuss.channel"

    def execute_command_lead(self, *, body: str):
        super().execute_command_lead(body=body)
        if self.channel_type == "livechat" and body.strip() != "/lead":
            # show the new lead in the information panel
            Store(bus_channel=self.env.user).add(self, "_store_livechat_extra_fields")

    def _prepare_lead_create_values(self, partner, key):
        values = super()._prepare_lead_create_values(partner, key)
        if self.channel_type == "livechat":
            values["partner_id"] = self.livechat_customer_partner_ids[:1].id
            values["source_id"] = self.env["utm.mixin"]._utm_ref("utm.utm_source_livechat").id
            values["medium_id"] = self.env["utm.mixin"]._utm_ref("utm.utm_medium_website").id
        return values

    def _types_allowing_lead_command(self):
        return super()._types_allowing_lead_command() + ["livechat"]

    def _store_livechat_extra_fields(self, res: Store.FieldList):
        super()._store_livechat_extra_fields(res)
        if not self.env["crm.lead"].has_access("read"):
            return
        leads = self.env["crm.lead"].search_fetch(
            [("partner_id", "in", self.livechat_customer_partner_ids.ids)], ["name", "partner_id"],
        )
        res.many(
            "livechat_customer_partner_ids",
            lambda res: res.many(
                "opportunity_ids",
                ["name"],
                value=lambda partner: leads.filtered(lambda lead: lead.partner_id == partner),
            ),
            only_data=True,
        )
