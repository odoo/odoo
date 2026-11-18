from odoo import models


class ResCompany(models.Model):
    _inherit = "res.company"

    def _l10n_pt_get_nif(self):
        """The company's tax number; a branch without one uses its root company's."""
        self.ensure_one()
        return self.partner_id._l10n_pt_get_vat() or self.root_id.partner_id._l10n_pt_get_vat()

    def _l10n_pt_at_ws_environment(self, service_code):
        """``'test'`` or ``'prod'``, or ``False`` when neither the company nor its root has an active account."""
        self.ensure_one()
        # sudo: accounts are restricted to group_system, and a branch user may not read its root company.
        return self.env['l10n_pt.at.ws.account'].sudo()._l10n_pt_at_ws_find(self, service_code).environment or False

    def _l10n_pt_at_ws_request(self, service_code, operation, params):
        """Same as the account's ``_l10n_pt_at_ws_request``; ``error_no_account`` when the company has none."""
        self.ensure_one()
        # sudo: the credentials are restricted to group_system, and a branch user may not read its root company.
        account = self.env['l10n_pt.at.ws.account'].sudo()._l10n_pt_at_ws_find(self, service_code)
        if not account:
            return self._l10n_pt_at_ws_no_account(service_code)
        return account._l10n_pt_at_ws_request(service_code, operation, params)

    def _l10n_pt_at_ws_call(self, service_code, operation, params, accept=()):
        """Same as ``_l10n_pt_at_ws_request``, but raise a UserError on failure."""
        answer = self._l10n_pt_at_ws_request(service_code, operation, params)
        return self.env['l10n_pt.at.ws.account']._l10n_pt_at_ws_check_answer(service_code, operation, answer, accept=accept)

    def _l10n_pt_at_ws_no_account(self, service_code):
        service = self.env['l10n_pt.at.ws.service'].search([('code', '=', service_code)], limit=1)
        # sudo: a branch user may not read its root company, whose series it may use.
        return {'error': 'error_no_account', 'company': self.sudo().name, 'service': service.name or service_code}
