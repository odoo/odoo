# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models
from odoo.fields import Domain


class Website(models.Model):
    _inherit = 'website'

    def _l10n_tw_edi_require_invoicing_info(self, order_sudo):
        """Return whether the customer must choose where to receive the e-invoice."""
        return self.company_id._is_ecpay_enabled() and not order_sudo.l10n_tw_edi_is_print

    def _get_breadcrumb_checkout_steps_domain(self, order_sudo):
        domain = super()._get_breadcrumb_checkout_steps_domain(order_sudo)
        if not self._l10n_tw_edi_require_invoicing_info(order_sudo):
            domain &= Domain('step_href', '!=', '/shop/l10n_tw_invoicing_info')
        return domain
