import json
import logging
import time
from datetime import timedelta

from odoo import Command, api, models, fields
from odoo.exceptions import UserError
from odoo.tools import OrderedSet
from odoo.addons.l10n_eg_edi_eta.lib.eta_client import ETAClient

_logger = logging.getLogger(__name__)

ETA_LIVE_MODES = ('preproduction', 'production')


class AccountJournal(models.Model):
    _inherit = 'account.journal'

    l10n_eg_branch_id = fields.Many2one('res.partner', string='Branch', copy=False,
                                        help="Address of the subdivision of the company.  You can just put the "
                                             "company partner if this is used for the main branch.")
    l10n_eg_activity_type_id = fields.Many2one('l10n_eg_edi.activity.type', 'Activity Code', copy=False,
                                               help='This is the activity type of the branch according to Egyptian Tax Authority')
    l10n_eg_branch_identifier = fields.Char('Branch ID', copy=False,
                                            help="This number can be found on the taxpayer profile on the eInvoicing portal. ")

    @api.depends('type', 'company_id.l10n_eg_edi_api_mode')
    def _compute_show_fetch_in_einvoices_button(self):
        # EXTENDS 'account'
        super()._compute_show_fetch_in_einvoices_button()
        self.filtered(
            lambda j: j.type == 'purchase' and j.company_id.l10n_eg_edi_api_mode in ETA_LIVE_MODES
        ).show_fetch_in_einvoices_button = True

    def button_fetch_in_einvoices(self):
        # EXTENDS 'account'
        super().button_fetch_in_einvoices()
        for journal in self.filtered(lambda j: j.company_id.l10n_eg_edi_api_mode in ETA_LIVE_MODES):
            journal._l10n_eg_edi_fetch_bills()

    @api.model
    def _cron_l10n_eg_edi_fetch_bills(self):
        journals = self.search([('type', '=', 'purchase'), ('company_id.l10n_eg_edi_api_mode', 'in', ETA_LIVE_MODES)])
        for company, company_journals in journals.grouped('company_id').items():
            try:
                company_journals[0]._l10n_eg_edi_fetch_bills()
            except UserError as e:
                _logger.warning("Could not fetch the ETA bills of company %s: %s", company.id, e)

    def _l10n_eg_edi_fetch_bills(self):
        """ Import the valid documents received on the ETA portal in the last 30 days as draft vendor bills. """
        self.ensure_one()
        company = self.company_id
        AccountMove = self.env['account.move'].with_company(company)
        is_production = company.l10n_eg_edi_api_mode == 'production'
        client = ETAClient(is_production=is_production)

        access_token, error_message = company._l10n_eg_edi_eta_get_access_token()
        if error_message:
            raise UserError(self.env._("Error occurred while fetching the ETA access token: %s", error_message))
        headers = AccountMove._l10n_eg_edi_prepare_headers(access_token)

        def parse_response(content):
            data = json.loads(content)
            if error := data.get('error'):
                # When rate limited, ETA sends the message next to the error instead of inside it.
                raise UserError(self.env._("Error from the ETA portal: %s", data.get('message') or error['message']))
            return data

        now = fields.Datetime.now()
        params = {
            'direction': 'Received',
            'status': 'Valid',
            'submissionDateFrom': (now - timedelta(days=30)).isoformat(),  # the longest period ETA allows
            'submissionDateTo': now.isoformat(),
        }
        uuids = OrderedSet()
        while params.get('continuationToken') != 'EndofResultSet':
            data = parse_response(client.search_documents(params, headers))
            uuids.update(document['uuid'] for document in data['result'])
            params['continuationToken'] = data['metadata']['continuationToken']
            time.sleep(2)  # ETA allows one search every 2 seconds

        known_uuids = AccountMove.search([
            ('l10n_eg_uuid', 'in', list(uuids)),
            ('company_id', '=', company.id),
        ]).mapped('l10n_eg_uuid')
        for uuid in uuids - set(known_uuids):
            content = client.get_document_raw(uuid, headers)
            document = parse_response(content)
            bill = AccountMove.create({
                'journal_id': self.id,
                'move_type': 'in_invoice',
                'document_tax_mode': 'tax_excluded',
                'l10n_eg_eta_submission_ids': [Command.create({
                    'eta_document_uuid': uuid,
                    'eta_document_longid': document['longId'],
                    'eta_submission_id': document['submissionUUID'],
                    'state': 'accepted' if is_production else 'test',
                })],
            })
            attachment = bill.env['ir.attachment'].create({
                'name': f'{uuid}.json',
                'raw': content,
                'mimetype': 'application/json',
                'res_model': bill._name,
                'res_id': bill.id,
            })
            bill.message_post(body=self.env._("This bill was fetched from the ETA portal."), attachment_ids=attachment.ids)
            # Commits, so the bills already fetched are kept if a later request fails.
            bill._extend_with_attachments(bill._to_files_data(attachment), new=True)
            time.sleep(0.5)  # ETA allows 2 documents per second
