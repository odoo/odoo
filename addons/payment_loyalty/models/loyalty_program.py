# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models

from odoo.addons.payment_loyalty import const


class LoyaltyProgram(models.Model):
    _inherit = "loyalty.program"

    @api.model_create_multi
    def create(self, vals_list):
        programs = super().create(vals_list)
        programs._publish_payment_providers()
        return programs

    def _publish_payment_providers(self):
        """Enable and publish the payment providers of the gift card and eWallet programs, and add
        their payment methods to the bank journals.

        The cards of the programs can then pay from the payment forms and the payment registration
        wizard without configuration.

        :return: None
        """
        for program in self.filtered(lambda p: p.program_type in const.PROVIDER_CODES):
            domain = [("code", "=", program.program_type)]
            if program.company_id:
                domain.append(("company_id", "=", program.company_id.id))
            providers = self.env["payment.provider"].sudo().search(domain)
            providers.write({"is_live": True, "is_published": True})
            for provider in providers:
                # `account` adds electronic payment methods to new journals, not to existing ones.
                # Read the journal first: its computation can itself create the line.
                if provider.journal_id:
                    provider._ensure_payment_method_line()
