# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import date_utils


class MyInvoisDocumentSyncWizard(models.TransientModel):
    _name = 'myinvois.document.sync.wizard'
    _description = 'Sync Received Documents Wizard'

    # ------------------
    # Fields declaration
    # ------------------

    journal_id = fields.Many2one(
        comodel_name='account.journal',
        string='Journal',
        help='The journal of the bills created from the received documents. '
             'The documents received by the company of this journal are synced.',
        ui_domain="[('type', '=', 'purchase')]",
        required=True,
    )
    date_from = fields.Date(
        string='Sync From',
        help='The documents issued from this date are synced, up to 2 years back.',
        compute='_compute_date_from', store=True, readonly=False, required=True, precompute=True,
    )

    # --------------------------------
    # Compute, inverse, search methods
    # --------------------------------

    @api.depends('journal_id')
    def _compute_date_from(self):
        today = fields.Date.context_today(self.with_context(tz='Asia/Kuala_Lumpur'))
        for wizard in self:
            wizard.date_from = wizard.journal_id.company_id.l10n_my_edi_received_sync_date or date_utils.start_of(today, 'month')

    # --------------
    # Action methods
    # --------------

    def button_sync(self):
        """ Sync the first documents issued from the selected date. The cron syncs the others, and the ones of the next days. """
        self.ensure_one()
        # The journal can be set through RPC: it must be one the user has access to.
        self.journal_id.check_access('read')
        company = self.journal_id.company_id
        if not company._l10n_my_edi_enabled():
            raise UserError(self.env._("Please register for the E-Invoicing service in the settings first."))
        documents = self.env['myinvois.document']
        documents._myinvois_spread_received_documents_cron()
        company.sudo().write({
            'l10n_my_edi_default_import_journal_id': self.journal_id.id,
            'l10n_my_edi_received_sync_date': self.date_from,
            'l10n_my_edi_received_sync_page': 1,
        })

        result = documents._myinvois_search_received_documents(company)
        if 'error' in result:
            raise UserError(documents._myinvois_map_error(result['error']))
        new_documents, cancelled_documents = documents._myinvois_process_received_documents(company, result)

        message = self.env._(
            "%(count)s new documents were received on MyInvois. Create the bills of the ones you expect.",
            count=len(new_documents),
        ) if len(new_documents) > 1 else self.env._(
            "1 new document was received on MyInvois. Create its bill if you expect it.",
        ) if new_documents else self.env._("No new document was received on MyInvois.")
        if cancelled_documents:
            message += " " + self.env._(
                "Cancelled by their supplier since the last sync: %(documents)s. Check their bills.",
                documents=", ".join(cancelled_documents.mapped('name')),
            )
        if company in documents.sudo()._myinvois_get_companies_to_sync():
            message += " " + self.env._("There are more documents: they will be synced in the background.")
            documents._myinvois_continue_sync()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'info',
                'message': message,
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
