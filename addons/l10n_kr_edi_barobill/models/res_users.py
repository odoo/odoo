# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models


class ResUsers(models.Model):
    _inherit = 'res.users'

    l10n_kr_edi_barobill_id = fields.Char(
        string="Barobill ID",
        company_dependent=True,
        help="The login ID of this user on the company's Barobill account. "
             "Documents issued by this user use it instead of the company's Barobill ID.",
    )
    l10n_kr_edi_is_activated = fields.Boolean(compute='_compute_l10n_kr_edi_is_activated')

    @api.depends_context('company')
    def _compute_l10n_kr_edi_is_activated(self):
        self.l10n_kr_edi_is_activated = self.env.company._l10n_kr_edi_is_activated()
