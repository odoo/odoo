from odoo import http
from odoo.fields import Domain
from odoo.http import request

from odoo.addons.account.controllers.portal import PortalAccount


class L10nPtPortalAccount(PortalAccount):

    def _l10n_pt_unissued_invoices_domain(self):
        """PT invoices not issued yet, hidden from the portal: opening one would issue it."""
        return (
            Domain('country_code', '=', 'PT')
            & Domain('move_type', 'in', ('out_invoice', 'out_refund', 'out_receipt'))
            & Domain('l10n_pt_document_number', '=', False)
        )

    def _get_invoices_domain(self, m_type=None):
        # EXTENDS account
        return super()._get_invoices_domain(m_type) & ~self._l10n_pt_unissued_invoices_domain()

    def _get_overdue_invoices_domain(self, partner_id=None):
        # EXTENDS account
        return Domain(super()._get_overdue_invoices_domain(partner_id)) & ~self._l10n_pt_unissued_invoices_domain()

    @http.route()
    def portal_my_invoice_detail(self, invoice_id, access_token=None, report_type=None, download=False, **kw):
        # EXTENDS account
        # sudo: only reads whether the invoice is an unissued PT one, before core checks the access token.
        invoice_sudo = request.env['account.move'].sudo().browse(invoice_id).exists()
        if (
            invoice_sudo.filtered_domain(self._l10n_pt_unissued_invoices_domain())
            and not request.env.user._is_internal()
        ):
            return request.redirect('/my')
        return super().portal_my_invoice_detail(invoice_id, access_token=access_token, report_type=report_type, download=download, **kw)
