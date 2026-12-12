from odoo import api, fields, models
from odoo.exceptions import AccessError


class ResUsers(models.Model):
    _inherit = "res.users"

    portauth_agent_id = fields.Char(
        string="PortAuth agent identity", copy=False, groups="base.group_system",
        help="Trusted credential subject for this account. Managed by administrators only.")

    @api.model_create_multi
    def create(self, vals_list):
        if any("portauth_agent_id" in vals for vals in vals_list) and not self.env.is_admin():
            raise AccessError("Only administrators may configure PortAuth agent identities.")
        return super().create(vals_list)

    def write(self, vals):
        if "portauth_agent_id" in vals and not self.env.is_admin():
            raise AccessError("Only administrators may configure PortAuth agent identities.")
        return super().write(vals)
