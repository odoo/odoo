from odoo import models

from odoo.addons.payment import utils as payment_utils


class PaymentProvider(models.Model):
    _inherit = "payment.provider"

    def _find_available_providers(self, *args, sale_order_id=None, report=None, **kwargs):
        providers = super()._find_available_providers(
            *args, sale_order_id=sale_order_id, report=report, **kwargs
        )
        if not sale_order_id:
            return providers
        sale_order = self.env["sale.order"].browse(sale_order_id)
        if sale_order._has_pending_payment_program_points():
            unfiltered_providers = providers
            providers = providers.filtered(
                lambda p: p.custom_mode not in p._get_pay_on_delivery_provider_codes()
            )
            payment_utils.add_to_report(
                report,
                unfiltered_providers - providers,
                available=False,
                reason=self.env._("incompatible with gift cards and eWallets"),
            )
        return providers
