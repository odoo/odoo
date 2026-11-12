# Part of Odoo. See LICENSE file for full copyright and licensing details.

from markupsafe import Markup

from odoo import api, fields, models
from odoo.fields import Domain
from odoo.tools import html2plaintext


class DiscussChannel(models.Model):
    _inherit = "discuss.channel"

    lead_ids = fields.One2many(
        "crm.lead",
        "origin_channel_id",
        string="Leads",
        groups="sales_team.group_sale_salesman",
        help="The channel becomes accessible to the sales users who can read one of its leads.",
    )
    has_crm_lead = fields.Boolean(compute="_compute_has_crm_lead", store=True)
    _has_crm_lead_index = models.Index("(has_crm_lead) WHERE has_crm_lead IS TRUE")
    has_accessible_crm_lead = fields.Boolean(
        compute="_compute_has_accessible_crm_lead",
        search="_search_has_accessible_crm_lead",
        groups="sales_team.group_sale_salesman",
    )

    @api.depends("lead_ids")
    def _compute_has_crm_lead(self):
        for channel in self:
            channel.has_crm_lead = bool(channel.lead_ids)

    @api.depends("lead_ids.company_id", "lead_ids.user_id")
    @api.depends_context("uid", "allowed_company_ids")
    def _compute_has_accessible_crm_lead(self):
        leads = self.env["crm.lead"].sudo(False).search([("origin_channel_id", "in", self.ids)])
        for channel in self:
            channel.has_accessible_crm_lead = channel._origin in leads.origin_channel_id

    def _search_has_accessible_crm_lead(self, operator, value):
        if operator != "in":
            return NotImplemented
        query = self.env["crm.lead"].sudo(False)._search([("origin_channel_id", "!=", False)])
        # "has_crm_lead" lets the planner use its partial index before checking the leads.
        return Domain("has_crm_lead", "=", True) & Domain(
            "id", "in", query.subselect(query.table.origin_channel_id),
        )

    def execute_command_lead(self, *, body: str):
        self.ensure_one()
        lead_command = "/lead"
        if body.strip() == lead_command:
            msg = self.env._(
                "Create a new lead with: "
                "%(pre_start)s%(lead_command)s %(i_start)slead title%(i_end)s%(pre_end)s",
                lead_command=lead_command,
                pre_start=Markup("<pre>"),
                pre_end=Markup("</pre>"),
                i_start=Markup("<i>"),
                i_end=Markup("</i>"),
            )
            self.env.user._bus_send_transient_message(self, msg)
            return
        lead = self._convert_visitor_to_lead(self.env.user.partner_id, body)
        msg = Markup(
            '<div class="o_mail_notification" data-oe-type="create-lead">%s</div>',
        ) % self.env._("created a new lead: %s", lead._get_html_link())
        self.message_post(body=msg, message_type="notification")

    def _convert_visitor_to_lead(self, partner, key):
        """ Create a lead from channel /lead command
        :param partner: internal user partner (operator) that created the lead;
        :param key: operator input in chat ('/lead Lead about Product')
        """
        return self.env["crm.lead"].create(self._prepare_lead_create_values(partner, key))

    def _prepare_lead_create_values(self, partner, key):
        """Hook to prepare lead creation values from a discuss channel.

        :param partner: internal user partner (operator) that created the lead;
        :param key: operator input in chat ('/lead Lead about Product')
        """
        self.ensure_one()
        return {
            "description": self._get_channel_history(),
            "name": html2plaintext(key[5:]),  # remove the leading '/lead' part
            "origin_channel_id": self.id,
            "partner_id": False,
            "referred": partner.name,
            "team_id": False,
            "user_id": False,
        }

    def _types_allowing_lead_command(self):
        """Return channel types supporting lead command."""
        return []
