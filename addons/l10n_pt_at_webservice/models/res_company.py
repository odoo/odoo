from odoo import models
from odoo.exceptions import UserError


class ResCompany(models.Model):
    _inherit = "res.company"

    def _l10n_pt_at_ws_environment(self, service_code):
        """
        Where the calls of this company to the AT webservice ``service_code`` go: ``'test'`` or ``'prod'``,
        or ``False`` when the webservice is offline (no active account), its codes then entered by hand.
        A branch uses the account of the root company holding its tax number.
        """
        self.ensure_one()
        # sudo: accounts are restricted to group_system, and a branch user may not read its root company.
        return self.env['l10n_pt.at.ws.account'].sudo()._l10n_pt_at_ws_find(self, service_code).environment or False

    def _l10n_pt_at_ws_request(self, service_code, operation, params):
        """
        Call an operation of the AT webservice ``service_code`` with the company's account for it, without
        raising: see ``l10n_pt.at.ws.account._l10n_pt_at_ws_request``. Without an account, the error is
        ``error_no_account``.
        """
        self.ensure_one()
        # sudo: the credentials are restricted to group_system, and a branch user may not read its root company.
        account = self.env['l10n_pt.at.ws.account'].sudo()._l10n_pt_at_ws_find(self, service_code)
        if not account:
            return self._l10n_pt_at_ws_no_account(service_code)
        return account._l10n_pt_at_ws_request(service_code, operation, params)

    def _l10n_pt_at_ws_call(self, service_code, operation, params, accept=()):
        """
        Call an operation of the AT webservice ``service_code`` with the company's account for it: see
        ``l10n_pt.at.ws.account._l10n_pt_at_ws_call``.

        :raises UserError: when the company has no account for the webservice, or the call fails
        """
        self.ensure_one()
        # sudo: the credentials are restricted to group_system, and a branch user may not read its root company.
        account = self.env['l10n_pt.at.ws.account'].sudo()._l10n_pt_at_ws_find(self, service_code)
        if not account:
            raise UserError(self.env['l10n_pt.at.ws.account']._l10n_pt_at_ws_error_message(self._l10n_pt_at_ws_no_account(service_code)))
        return account._l10n_pt_at_ws_call(service_code, operation, params, accept=accept)

    def _l10n_pt_at_ws_no_account(self, service_code):
        """The ``error_no_account`` answer: this company has no account for the webservice ``service_code``."""
        service = self.env['l10n_pt.at.ws.service'].search([('code', '=', service_code)], limit=1)
        return {'error': 'error_no_account', 'company': self.name, 'service': service.name or service_code}
