import logging
from contextlib import contextmanager
from datetime import timedelta

import psycopg2

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import BinaryBytes

_logger = logging.getLogger(__name__)

PENDING_REQUEST_TIMEOUT = timedelta(minutes=15)


class PeppolMessageRequest(models.Model):
    _name = 'peppol.message.request'
    _description = 'Internal util to handle the request status'

    peppol_message_uuid = fields.Char(string='PEPPOL message ID', required=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    status = fields.Selection([
            ('pending', 'Pending'),
            ('done', 'Done'),
            ('error', 'Error'),
        ],
        default='pending',
    )
    xml_file = fields.Binary(string='Peppol Document', groups='base.group_system')
    xml_filename = fields.Char()
    error_reason = fields.Char(compute='_compute_error_reason', store=True, readonly=False)

    _peppol_message_uuid_unique = models.Constraint(
        'UNIQUE(peppol_message_uuid, company_id)',
        "A request already exists for this PEPPOL message.",
    )

    @api.autovacuum
    def _gc_done_requests(self):
        self.search([('status', '=', 'done')]).unlink()

    @api.depends('status')
    def _compute_error_reason(self):
        self.error_reason = False

    @contextmanager
    def _tracking_env(self):
        """
        The requests are written in their own transaction (committed on their own) so that they
        survive the one importing the documents being rolled back or killed.
        """
        if not self.env['account.move']._can_commit():
            # Superuser: any user fetching the documents (e.g. the journals' `button_fetch_in_einvoices`)
            yield self.sudo()
            return
        with self.pool.cursor() as cr:
            yield self.with_env(self.env(cr=cr)).sudo()

    @api.model
    def _set_message_request_status(self, peppol_message_uuids, status='pending', error_reason=False):
        """
        Set the status of the requests of the given message(s) for the current company,
        creating the missing ones, in a transaction of their own.

        :param peppol_message_uuids: a message UUID or a list of them
        """
        if isinstance(peppol_message_uuids, str):
            peppol_message_uuids = [peppol_message_uuids]
        if not peppol_message_uuids:
            return
        vals = {'status': status, 'error_reason': error_reason}
        try:
            with self._tracking_env() as model:
                message_requests = model.search([
                    ('peppol_message_uuid', 'in', peppol_message_uuids),
                    ('company_id', '=', model.env.company.id),
                ])
                message_requests.write(vals)
                missing_uuids = set(peppol_message_uuids) - set(message_requests.mapped('peppol_message_uuid'))
                model.create([{**vals, 'peppol_message_uuid': uuid} for uuid in missing_uuids])
        except psycopg2.Error as e:
            _logger.warning("Could not set the Peppol message requests %s to '%s': %s", peppol_message_uuids, status, e)

    @api.model
    def _set_message_request_xml_files(self, edi_user, messages):
        """
        Keep the documents retrieved by `get_document` on their requests, before importing them.

        :param edi_user: the edi user that retrieved the messages, to decrypt them
        :param messages: the `get_document` result, mapping the message UUIDs to their content
        """
        uuid_to_vals = {}
        for uuid, content in messages.items():
            try:
                uuid_to_vals[uuid] = {
                    'xml_file': BinaryBytes(edi_user._peppol_get_decoded_document(content)),
                    'xml_filename': f"{content.get('filename') or 'attachment'}.{edi_user._peppol_get_filetype(content)[0]}",
                }
            except Exception:
                _logger.warning("Could not decode the Peppol document %s", uuid, exc_info=True)
        if not uuid_to_vals:
            return
        try:
            with self._tracking_env() as model:
                for request in model.search([
                    ('peppol_message_uuid', 'in', list(uuid_to_vals)),
                    ('company_id', '=', model.env.company.id),
                ]):
                    request.write(uuid_to_vals[request.peppol_message_uuid])
        except psycopg2.Error as e:
            _logger.warning("Could not keep the Peppol documents %s: %s", list(uuid_to_vals), e)

    @api.model
    def _change_status(self):
        try:
            with self._tracking_env() as model:
                model.search([
                    ('status', '=', 'pending'),
                    ('write_date', '<', fields.Datetime.now() - PENDING_REQUEST_TIMEOUT),
                ]).write({
                    'status': 'error',
                    'error_reason': 'Timeout error',
                })
        except psycopg2.Error as e:
            _logger.warning("Could not flag the stale Peppol message requests: %s", e)

    def action_retry(self):
        """ Import again the messages of these requests in error, through the usual `_peppol_get_new_documents`:
        they were not acknowledged, so the proxy still returns them.
        """
        to_retry = self.filtered(lambda request: request.status == 'error')
        if not to_retry:
            raise UserError(self.env._("Only the requests in error can be retried."))
        EdiUser = self.env['account_edi_proxy_client.user']
        for company, company_requests in to_retry.grouped('company_id').items():
            EdiUser.search([
                ('company_id.account_peppol_proxy_state', '=', 'receiver'),
                ('company_id', '=', company.id),
                ('proxy_type', 'in', EdiUser._get_peppol_proxy_types()),
            ]).with_context(peppol_retry_message_uuids=company_requests.mapped('peppol_message_uuid'))._peppol_get_new_documents()
        return {'type': 'ir.actions.client', 'tag': 'reload'}
