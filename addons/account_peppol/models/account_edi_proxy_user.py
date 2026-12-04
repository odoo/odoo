# Part of Odoo. See LICENSE file for full copyright and licensing details.

import re
import logging
from datetime import datetime, timedelta
from lxml import etree
from markupsafe import Markup

from odoo import _, api, fields, models, modules, tools
from odoo.exceptions import UserError, ValidationError

from odoo.tools import format_list
from odoo.addons.account_edi_proxy_client.models.account_edi_proxy_user import AccountEdiProxyError
from odoo.addons.account_peppol.exceptions import get_peppol_error_message
from odoo.addons.account_peppol.tools.demo_utils import handle_demo
from odoo.addons.account_peppol.tools.peppol_iap_connector import PEPPOL_PROXY_URLS

_logger = logging.getLogger(__name__)
BATCH_SIZE = 50

REMOVE_EMBEDDED_DOCUMENT_BINARY_OBJECT_RE = re.compile(
    rb'(<(?P<tag>(?:[A-Za-z_][A-Za-z0-9_.-]*:)?EmbeddedDocumentBinaryObject)\b[^<>]*>)'
    rb'(?P<data>.*?)'
    rb'(</(?P=tag)\s*>)',
    re.DOTALL,
)


class Account_Edi_Proxy_ClientUser(models.Model):
    _inherit = 'account_edi_proxy_client.user'

    proxy_type = fields.Selection(selection_add=[('peppol', 'Peppol')], ondelete={'peppol': 'cascade'})

    # -------------------------------------------------------------------------
    # HELPER METHODS
    # -------------------------------------------------------------------------

    @api.model
    def _get_peppol_proxy_types(self):
        return ['peppol']

    def _get_proxy_urls(self):
        urls = super()._get_proxy_urls()
        urls['peppol'] = {
            **PEPPOL_PROXY_URLS,
            'demo': 'demo',
        }
        return urls

    def _get_peppol_proxy_endpoint(self, endpoint, proxy_type=None):
        """The `endpoint` should include the number; be like `2/participant_status`"""
        if not proxy_type:
            self.ensure_one()
            proxy_type = self.proxy_type
        return f"/api/{proxy_type}/{endpoint.lstrip('/')}"

    @handle_demo
    def _call_peppol_proxy(self, endpoint, params=None):
        def raise_with_id_client(msg):
            raise UserError(self.env._('%(msg)s (EDI Proxy User Id client "%(id_client)s")',
                msg=msg,
                id_client=self.id_client,
            ))

        self.ensure_one()
        peppol_proxy_types = self._get_peppol_proxy_types()
        if self.proxy_type not in peppol_proxy_types:
            proxy_type_map = dict(self._fields['proxy_type']._description_selection(self.env))
            proxy_types = [proxy_type_map[proxy_type] for proxy_type in peppol_proxy_types]
            raise_with_id_client(self.env._('EDI user should be of one of the following types: %s', format_list(self.env, proxy_types, 'or')))

        token_out_of_sync_error_message = self.env._(
            "Failed to connect to Peppol Access Point. This might happen if you restored a database from a backup or copied it without neutralization. "
            "To fix this, please go to Settings > Accounting > Peppol Settings and click on 'Reconnect this database'."
        )

        if self.is_token_out_of_sync:
            raise_with_id_client(token_out_of_sync_error_message)

        params = params or {}
        try:
            response = self._make_request(
                f"{self._get_server_url()}{endpoint}",
                params=params,
            )
        except AccountEdiProxyError as e:
            if (
                e.code == 'no_such_user'
                and not self.active
                and not self.company_id.account_edi_proxy_client_ids.filtered(lambda u: u.proxy_type == self.proxy_type)
            ):
                self.company_id.write({
                    'account_peppol_proxy_state': 'not_registered',
                    'account_peppol_migration_key': False,
                })
                # commit the above changes before raising below
                if not modules.module.current_test:
                    self.env.cr.commit()
                raise_with_id_client(self.env._('We could not find a user with this information on our server. Please check your information.'))

            elif e.code == 'invalid_signature':
                self._mark_connection_out_of_sync()
                if not tools.config['test_enable'] and not modules.module.current_test:
                    self.env.cr.commit()
                raise_with_id_client(token_out_of_sync_error_message)
            raise_with_id_client(e.message)

        if error_vals := response.get('error'):
            error_message = get_peppol_error_message(self.env, error_vals)
            raise_with_id_client(error_message)

        return response

    def _mark_connection_out_of_sync(self):
        self.ensure_one()
        if self.is_token_out_of_sync:
            return
        self.sudo().write({
            'is_token_out_of_sync': True,
            'refresh_token': None,
        })
        self.env.cr.flush()  # if token refreshed & commited in another transaction, crash before doing API call
        try:
            self._make_request(
                f'{self._get_server_url()}/api/peppol/1/mark_connection_out_of_sync',
                params={'token_desync_counter': self.token_sync_version},
                auth_type='asymmetric'
            )
        except AccountEdiProxyError as e:
            if e.code == 'connection_superseded':
                self._peppol_out_of_sync_disconnect_this_database()
                if not tools.config['test_enable'] and not modules.module.current_test:
                    self.env.cr.commit()
                raise UserError(_('This connection has been superseded by another database. Register again.'))
            raise

    def _peppol_out_of_sync_reconnect_this_database(self):
        self.ensure_one()
        assert self.is_token_out_of_sync
        self.token_sync_version += 1
        response = self._make_request(
            f'{self._get_server_url()}/api/peppol/1/resync_connection',
            params={'token_desync_counter': self.token_sync_version},
            auth_type='asymmetric'
        )
        if response.get('error'):
            if response['error'].get('code') == 'connection_superseded':
                self._peppol_out_of_sync_disconnect_this_database()
                if not tools.config['test_enable'] and not modules.module.current_test:
                    self.env.cr.commit()
            raise AccountEdiProxyError(
                response['error'].get('code', 'unknown_error'),
                response['error'].get('message', "An unknown error occurred while authenticating with IAP server.")
            )
        self.write({
            'refresh_token': response['refresh_token'],
            'is_token_out_of_sync': False,
        })

        # trigger participant status update after resync to confirm token & keep state in sync
        # but run async, since sync may confirm token server-side (thus increment token_sync_version)
        # yet fail before commit, leaving unrecoverable state
        self.env.ref('account_peppol.ir_cron_peppol_get_participant_status')._trigger()

    def _peppol_out_of_sync_disconnect_this_database(self):
        self.ensure_one()
        assert self.is_token_out_of_sync
        # delete this record and company's proxy state
        self.company_id._reset_peppol_configuration(soft=True)
        self.unlink()

    @api.model
    def _get_can_send_domain(self):
        return ('sender', 'smp_registration', 'receiver')

    # -------------------------------------------------------------------------
    # CRONS
    # -------------------------------------------------------------------------

    def _cron_peppol_get_new_documents(self):
        self.env['peppol.message.request']._change_status()
        edi_users = self.search([('company_id.account_peppol_proxy_state', '=', 'receiver'), ('proxy_type', 'in', self._get_peppol_proxy_types())])
        edi_users._peppol_get_new_documents(skip_no_journal=True)

    def _cron_peppol_get_message_status(self):
        edi_users = self.search([('company_id.account_peppol_proxy_state', 'in', self._get_can_send_domain()), ('proxy_type', 'in', self._get_peppol_proxy_types())])
        edi_users._peppol_get_message_status()

    def _cron_peppol_get_participant_status(self):
        edi_users = self.search([('proxy_type', 'in', self._get_peppol_proxy_types())])
        edi_users._peppol_get_participant_status()

        # throughout the registration process, we need to check the status more frequently
        if self.search_count([('company_id.account_peppol_proxy_state', '=', 'smp_registration')], limit=1):
            self.env.ref('account_peppol.ir_cron_peppol_get_participant_status')._trigger(at=fields.Datetime.now() + timedelta(hours=1))

    def _cron_peppol_webhook_keepalive(self):
        edi_users = self.search([('company_id.account_peppol_proxy_state', 'in', ['sender', 'receiver'])])
        edi_users._peppol_reset_webhook()

    def _cron_peppol_auto_register_services(self):
        # This cron is only useful for the upgrade from saas-19.3 to saas-19.4, as the Application Response
        # handling was added to account_peppol in saas-19.4. We thus need to update the services support for
        # all Peppol users upgrading to saas-19.4
        # The difference witht the install hook, is to use _peppol_supported_document_types and not a module parameter to just send all services to IAP,
        # which already does a filtering on existing document types. This way, there is no need to try to keep track of what
        # IAP knows about the Peppol user: we just send every services we want to support.
        receivers = self.search([
            ('proxy_type', '=', 'peppol'),
            ('company_id.account_peppol_proxy_state', '=', 'receiver'),
        ])
        supported_identifiers = set(self.env['res.company']._peppol_supported_document_types())
        supported_identifiers_wo_responses = {
            identifier
            for identifier in self.env['res.company']._peppol_supported_document_types()
            if identifier != 'urn:oasis:names:specification:ubl:schema:xsd:ApplicationResponse-2::ApplicationResponse##urn:fdc:peppol.eu:poacc:trns:invoice_response:3::2.1'
        }
        failed = False
        for receiver in receivers:
            document_identifiers = supported_identifiers if bool(receiver.company_id.peppol_purchase_journal_id) else supported_identifiers_wo_responses
            try:
                iap_stored_services = receiver._call_peppol_proxy(
                    receiver._get_peppol_proxy_endpoint('2/get_services'),
                )
                if set(iap_stored_services['services']) == document_identifiers:
                    continue
                if doc_ids_to_add := [doc_id for doc_id in document_identifiers if doc_id not in iap_stored_services['services']]:
                    receiver._call_peppol_proxy(
                        receiver._get_peppol_proxy_endpoint('2/add_services'),
                        params={'document_identifiers': doc_ids_to_add},
                    )
                if doc_ids_to_remove := [doc_id for doc_id in iap_stored_services['services'] if doc_id not in document_identifiers]:
                    receiver._call_peppol_proxy(
                        receiver._get_peppol_proxy_endpoint('2/remove_services'),
                        params={'document_identifiers': doc_ids_to_remove},
                    )
            # Broad exception case, so as not to block execution of the rest of the _post_init hook.
            except (AccountEdiProxyError, UserError) as exception:
                _logger.error(
                    'Auto registration of peppol services for module: account_peppol failed on the user: %s, with exception: %s',
                    receiver.edi_identification, exception,
                )
                failed = True
        if failed:
            if registering_cron := self.env.ref('account_peppol.ir_cron_peppol_auto_register_services', raise_if_not_found=False):
                registering_cron._trigger(at=datetime.now() + timedelta(hours=4))

    # -------------------------------------------------------------------------
    # BUSINESS ACTIONS
    # -------------------------------------------------------------------------

    def _get_proxy_identification(self, company, proxy_type):
        if proxy_type == 'peppol':
            if not company.partner_id.routing_identifier:
                raise UserError(
                    _("Please fill in the company's routing identification."))
            return company.partner_id.routing_identifier
        return super()._get_proxy_identification(company, proxy_type)

    @api.model
    def _peppol_extract_response_info(self, document):
        doc_tree = etree.fromstring(document)
        blr_status = doc_tree.find('{*}DocumentResponse/{*}Response/{*}ResponseCode').text
        clarifications = self.env['account.peppol.clarification'].search([])
        clarification_messages = {'OPStatusReason': [], 'OPStatusAction': [], 'other': []}
        for status in doc_tree.findall('.//{*}Response/{*}Status'):
            status_reason_code = status.find('{*}StatusReasonCode')
            status_reason = status.find('{*}StatusReason')

            if status_reason_code is not None and status_reason is not None:
                # It is not mandatory in Peppol to have both (the reason code and the reason name/description) but at least one is required
                if status_reason_code.attrib['listID'] in {'OPStatusReason', 'OPStatusAction'}:
                    clarification_messages[status_reason_code.attrib['listID']].append(status_reason.text)
            elif status_reason_code is not None:
                if status_reason_code.attrib['listID'] in {'OPStatusReason', 'OPStatusAction'}:
                    clarification = clarifications.filtered(lambda c: c.list_identifier == status_reason_code.attrib['listID'] and c.code == status_reason_code.text)
                    clarification_messages[status_reason_code.attrib['listID']].append(clarification.name if clarification else status_reason_code.text)
            else:
                clarification = clarifications.filtered(lambda c: status_reason in (c.name, c.description))
                clarification_messages[clarification.list_identifier if clarification else 'other'].append(status_reason.text)

        rejection_message = ''
        if clarification_messages['OPStatusReason']:
            rejection_message = Markup('<b>{title}</b><br>{reasons}').format(
                title=self.env._("Reasons:"),
                reasons=format_list(self.env, clarification_messages['OPStatusReason']),
            )
        if clarification_messages['OPStatusAction']:
            rejection_message += (Markup('<br/>') if rejection_message else '') + Markup('<b>{title}</b><br>{actions}').format(
                title=self.env._("Suggested actions:"),
                actions=format_list(self.env, clarification_messages['OPStatusAction']),
            )
        if clarification_messages['other']:
            rejection_message += (Markup('<br/>') if rejection_message else '') + Markup('<b>{title}</b><br>{other}').format(
                title=self.env._('Miscellaneous:'),
                other=format_list(self.env, clarification_messages['other']),
            )

        return blr_status, rejection_message

    def _peppol_import_response(self, uuid, content, decoded_document, origin_moves):
        blr_status, rejection_message = self._peppol_extract_response_info(decoded_document)
        origin_move = origin_moves.get(content['origin_message_uuid'])
        if origin_move and blr_status in self.env['account.peppol.response']._fields['response_code']._selection:
            self.env['account.peppol.response'].create({
                'peppol_message_uuid': uuid,
                'response_code': blr_status,
                'peppol_state': content['state'],
                'move_id': origin_move.id,
            })
            # We only really support the AB, AP and RE codes for now,
            # which are the only mandatory codes to support in order to correctly handle PEPPOL Business Responses.
            # We still store the others.
            if content['state'] == 'done':
                if blr_status == 'RE':
                    origin_move._message_log(
                        body=self.env._(
                            "The Peppol receiver of this document has rejected it with the following information:%(br)s%(rejection_message)s",
                            br=Markup("<br/>"),
                            rejection_message=rejection_message,
                        ),
                    )
                elif blr_status in {'AB', 'AP'}:
                    origin_move._message_log(
                        body=self.env._(
                            "The Peppol receiver of this document replied that he has received it.",
                        ) if blr_status == 'AB' else self.env._(
                            "The Peppol receiver of this document replied that he has accepted it.",
                        ),
                    )

    def _get_type_code(self, files_data):
        file_data = files_data[0]
        # Fallback to avoid issues with large EmbeddedDocumentBinaryObject
        if file_data['xml_tree'] is None:
            file_data['raw'] = REMOVE_EMBEDDED_DOCUMENT_BINARY_OBJECT_RE.sub(b'', file_data['raw'])
            file_data['xml_tree'] = self.env['account.move']._get_xml_tree(file_data)
        return (
            file_data['xml_tree'].findtext('.//{*}InvoiceTypeCode')
            or file_data['xml_tree'].findtext('.//{*}CreditNoteTypeCode')
            or file_data['xml_tree'].findtext('./{*}ExchangedDocument/{*}TypeCode')
        )

    def _peppol_import_invoice(self, attachment, peppol_state, uuid, journal=None):
        """Save new documents in an accounting journal, when one is specified on the company.

        :param attachment: the new document
        :param peppol_state: the state of the received Peppol document
        :param uuid: the UUID of the Peppol document
        :param journal: journal to use for the new move (otherwise the company's peppol journal will be used)
        :return: the created move (if any)
        """
        self.ensure_one()

        is_self_billed = False
        files_data = self.env['account.move']._to_files_data(attachment)
        try:
            # Self-billed invoices are invoices which your customer creates on your behalf and sends you via Peppol.
            # In this case, the invoice needs to be created as an out_invoice in a self-billing sale journal.
            # If no self-billing sale journal was found, the invoice will be created in a regular sale journal.
            # 389/527: Self-billing invoice; 261: Self-billing credit note
            type_code = self._get_type_code(files_data)
            is_self_billed = type_code in ['389', '527', '261']
        except Exception:
            _logger.exception("The Peppol XML file is invalid or empty for attachment ID %s", attachment.id)
        if not is_self_billed:
            journal = journal or self.company_id.peppol_purchase_journal_id
            move_type = 'in_invoice'
            if not journal:
                return {}

        else:
            sale_journal_domain = [
                *self.env['account.journal']._check_company_domain(self.company_id),
                ('type', '=', 'sale'),
            ]
            journal = (
                journal
                or self.env['account.journal'].search(
                    [
                        *sale_journal_domain,
                        ('is_self_billing', '=', True),
                    ],
                    limit=1,
                )
                or self.env['account.journal'].search(sale_journal_domain, limit=1)
            )
            move_type = 'out_invoice'
            if not journal:
                return {}
        partner_endpoint = self.env.context.get('peppol_sender_identifier')

        move = self.env['account.move'].create({
            'journal_id': journal.id,
            'move_type': move_type,
            'peppol_move_state': peppol_state,
            'peppol_message_uuid': uuid,
        })
        if 'is_in_extractable_state' in move._fields:
            move.is_in_extractable_state = False

        try:
            if not move._extend_with_attachments(files_data, new=True):
                move.message_post(
                    body=self.env._("There was an error while importing the bill, you can find attached the incoming XML"),
                )
            else:
                move._autopost_bill()
        except Exception as err:
            _logger.exception(
                "Unexpected error occurred during the import of bill with id %s (%s uuid: %s, attachment: %s, partner_endpoint: %s)",
                move.id, self.proxy_type, uuid, attachment.id, partner_endpoint,
            )
            move._message_log(
                body=Markup("%s<br/>%s") % (
                    self.env._(
                        "Error importing %(proxy_type)s document (UUID: %(uuid)s):",
                        proxy_type=dict(self._fields['proxy_type']._description_selection(self.env))[self.proxy_type],
                        uuid=uuid,
                    ),
                    str(err)
                ),
                attachment_ids=attachment.ids,
            )
        attachment.write({'res_model': 'account.move', 'res_id': move.id})
        return {'uuid': uuid, 'move': move}

    def _peppol_get_duplicate_message_uuids(self, message_uuids):
        self.ensure_one()
        return set(
            self.env['account.move'].search([
                ('peppol_message_uuid', 'in', message_uuids),
                ('company_id', '=', self.company_id.id),
            ])
            .mapped('peppol_message_uuid')
        )

    def _peppol_get_new_documents(self, skip_no_journal=False):
        # Context added to not break stable policy: useful to tweak on databases processing large invoices
        job_count = self.env.context.get('peppol_crons_job_count') or BATCH_SIZE
        need_retrigger = False
        # Retry specific messages only (see `peppol.message.request.action_retry`).
        retry_message_uuids = self.env.context.get('peppol_retry_message_uuids')
        params = {
            'domain': {
                'direction': 'incoming',
                'errors': False,
            },
            'limit': job_count,
        }
        if retry_message_uuids is not None:
            params['domain']['message_uuids'] = retry_message_uuids
            params['limit'] = max(job_count, len(retry_message_uuids))
        for edi_user in self:
            edi_user = edi_user.with_company(edi_user.company_id)
            if not edi_user.company_id.peppol_purchase_journal_id:
                msg = _('Please set a journal for Peppol invoices on %s before receiving documents.', edi_user.company_id.display_name)
                if skip_no_journal:
                    _logger.warning(msg)
                else:
                    raise UserError(msg)

            params['domain']['receiver_identifier'] = edi_user.edi_identification
            try:
                # request all messages that haven't been acknowledged
                messages = edi_user._call_peppol_proxy(
                    endpoint=edi_user._get_peppol_proxy_endpoint('1/get_all_documents'),
                    params=params,
                )
            except AccountEdiProxyError as e:
                _logger.error(
                    'Error while receiving the document from Peppol Proxy: %s', e.message)
                continue

            has_more = messages.get('has_more', False)
            if retry_message_uuids is not None:
                has_more = False
            message_request = edi_user.env['peppol.message.request']
            message_uuids = [
                message['uuid']
                for message in messages.get('messages', [])
                if retry_message_uuids is None or message['uuid'] in retry_message_uuids
            ]
            # remove the duplicates
            if duplicate_message_uuids := list(edi_user._peppol_get_duplicate_message_uuids(message_uuids)):
                message_uuids = list(set(message_uuids) - set(duplicate_message_uuids))
                # acknowledge the duplicates on IAP side.
                edi_user._call_peppol_proxy(
                    endpoint=edi_user._get_peppol_proxy_endpoint('1/ack'),
                    params={'message_uuids': duplicate_message_uuids},
                )
                _logger.info(
                    "Messages with UUID %s could not be imported because they are identified as duplicates",
                    ', '.join(duplicate_message_uuids)
                )
                message_request._set_message_request_status(duplicate_message_uuids, 'done')

            if not message_uuids:
                continue

            message_request._set_message_request_status(message_uuids, 'pending')

            need_retrigger = need_retrigger or has_more

            # retrieve attachments for filtered messages
            all_messages = edi_user._call_peppol_proxy(
                endpoint=edi_user._get_peppol_proxy_endpoint('1/get_document'),
                params={'message_uuids': message_uuids},
            )
            # The sender identifier is only returned by `get_all_documents`.
            uuid_to_sender = {message['uuid']: message.get('sender') for message in messages.get('messages', [])}
            for uuid, content in all_messages.items():
                content.setdefault('sender', uuid_to_sender.get(uuid))
            message_request._set_message_request_xml_files(edi_user, all_messages)

            processed_uuids, moves = edi_user._peppol_process_new_messages(all_messages)

            if not (modules.module.current_test or tools.config['test_enable']):
                self.env.cr.commit()
            message_request._set_message_request_status(processed_uuids, 'done')
            message_request._set_message_request_status(
                [uuid for uuid in all_messages if uuid not in processed_uuids],
                'error',
                'Import failed',
            )
            message_request._set_message_request_status(
                [uuid for uuid in message_uuids if uuid not in all_messages],
                'error',
                'Not returned by the proxy',
            )
            if processed_uuids:
                edi_user._call_peppol_proxy(
                    endpoint=edi_user._get_peppol_proxy_endpoint('1/ack'),
                    params={'message_uuids': processed_uuids},
                )
                edi_user._peppol_post_process_new_messages(moves)

        if need_retrigger:
            self.env.ref('account_peppol.ir_cron_peppol_get_new_documents')._trigger()

    def _peppol_get_filetype(self, content):
        return "xml", "application/xml"

    def _peppol_get_decoded_document(self, content):
        enc_key = content["enc_key"]
        document_content = content["document"]
        return self._decrypt_data(document_content, enc_key)

    def _peppol_process_new_messages(self, messages):
        self.ensure_one()
        processed_uuids = []
        moves = self.env['account.move']
        origin_message_uuids = [content['origin_message_uuid'] for content in messages.values()]
        origin_moves = self.env['account.move'].search([
            ('peppol_message_uuid', 'in', origin_message_uuids),
            ('company_id', '=', self.company_id.id),
        ]).grouped('peppol_message_uuid')
        for uuid, content in messages.items():
            fileextension, mimetype = self._peppol_get_filetype(content)
            decoded_document = self._peppol_get_decoded_document(content)
            if content['document_type'] == 'ApplicationResponse':
                self._peppol_import_response(uuid, content, decoded_document, origin_moves)
                processed_uuids.append(uuid)
            else:
                filename = content["filename"] or 'attachment'  # default to attachment, which should not usually happen
                attachment = self.env["ir.attachment"].create({
                    "name": f"{filename}.{fileextension}",
                    "raw": decoded_document,
                    "type": "binary",
                    "mimetype": mimetype,
                })
                try:
                    if uuid_move := self.with_context(peppol_sender_identifier=content.get('sender'))._peppol_import_invoice(attachment, content['state'], uuid):
                        # Only acknowledge when we saved the document somewhere
                        processed_uuids.append(uuid)
                        moves += uuid_move.get('move', self.env['account.move'])
                except Exception as e:  # noqa: BLE001
                    _logger.error('Error while processing the Peppol document with uuid %s: %s', uuid, e)
        return processed_uuids, moves

    def _peppol_post_process_new_messages(self, moves):
        self.ensure_one()
        if peppol_journal := self.company_id.peppol_purchase_journal_id:
            peppol_journal._notify_einvoices_received(moves)
        for partner in moves.partner_id.filtered(lambda partner: partner.peppol_verification_state in ('not_verified', False)):
            partner.button_account_peppol_check_partner_endpoint()

        self._peppol_send_response(moves, 'AB')

    def _peppol_get_message_status(self):
        # Context added to not break stable policy: useful to tweak on databases processing large invoices
        job_count = self.env.context.get('peppol_crons_job_count') or BATCH_SIZE
        need_retrigger = False
        for edi_user in self:
            edi_user = edi_user.with_company(edi_user.company_id)
            uuid_to_record = edi_user._peppol_get_documents_for_status(job_count + 1)
            if not uuid_to_record:
                continue
            if len(uuid_to_record) > job_count:
                need_retrigger = True
                uuid_to_record.popitem()

            messages_to_process = edi_user._call_peppol_proxy(
                endpoint=edi_user._get_peppol_proxy_endpoint('1/get_document'),
                params={'message_uuids': list(uuid_to_record)},
            )

            processed_message_uuids = edi_user._peppol_process_messages_status(messages_to_process, uuid_to_record)

            if processed_message_uuids:
                edi_user._call_peppol_proxy(
                    endpoint=edi_user._get_peppol_proxy_endpoint('1/ack'),
                    params={'message_uuids': processed_message_uuids},
                )
        if need_retrigger:
            self.env.ref('account_peppol.ir_cron_peppol_get_message_status')._trigger(
                fields.Datetime.add(fields.Datetime.now(), minutes=5),
            )

    def _peppol_get_documents_for_status(self, batch_size):
        self.ensure_one()
        uuid_to_record = {}
        edi_user_moves = self.env['account.move'].search(
            [
                ('peppol_move_state', '=', 'processing'),
                ('company_id', '=', self.company_id.id),
            ],
            limit=batch_size,
        )
        uuid_to_record.update(edi_user_moves.grouped('peppol_message_uuid'))
        if len(uuid_to_record) == batch_size:
            return uuid_to_record

        edi_user_responses = self.env['account.peppol.response'].search(
            [
                ('peppol_state', '=', 'processing'),
                ('company_id', '=', self.company_id.id),
            ],
            limit=batch_size - len(edi_user_moves),
        )
        uuid_to_record.update(edi_user_responses.grouped('peppol_message_uuid'))

        return uuid_to_record

    def _peppol_process_error_status(self, content, record):
        ''' Process the eventual errors sent by IAP.
            Returns True if the error is final, False if it has to be fetched again.
        '''
        if content['error'].get('code') == 702:
            # "Peppol request not ready" error:
            # thrown when the IAP is still processing the message
            return False
        if record._name == 'account.peppol.response':
            # In case of an error, IAP doesn't return the document_type, so we fall back on the record's name
            if content['error'].get('code') == 207:
                record.peppol_state = 'not_serviced'
            else:
                record.peppol_state = 'error'
                record.move_id._message_log(
                    body=self.env._("Peppol business response error: %s", content['error'].get('data', {}).get('message') or content['error']['message']),
                )
            return True

        # Invoice
        record.peppol_move_state = 'error'
        record._message_log(body=self._peppol_get_message_status_error_body(record, content['error']))
        return True

    def _peppol_process_messages_status(self, messages, uuid_to_record):
        self.ensure_one()
        processed_message_uuids = []
        for uuid, content in messages.items():
            record = uuid_to_record[uuid]
            if content.get('error'):
                if self._peppol_process_error_status(content, record):
                    processed_message_uuids.append(uuid)
                continue

            if content['document_type'] == 'ApplicationResponse':
                record.peppol_state = content['state']
            else:
                # Invoice
                record.peppol_move_state = content['state']
                record._message_log(body=self._peppol_get_message_status_update_body(record, content))
            processed_message_uuids.append(uuid)
        return processed_message_uuids

    def _peppol_get_message_status_error_body(self, move, error):
        self.ensure_one()
        return get_peppol_error_message(self.env, error, move)

    def _peppol_get_message_status_update_body(self, move, content):
        self.ensure_one()
        return self.env._('Peppol status update: %s', content['state'])

    def _peppol_process_participant_status(self, proxy_user):
        self.ensure_one()
        local_state = {
            'draft': 'not_registered',
            'sender': 'sender',
            'smp_registration': 'smp_registration',
            'receiver': 'receiver',
            'rejected': 'rejected',
        }.get(proxy_user.get('peppol_state'))

        if local_state == 'not_registered':
            self.sudo().company_id._reset_peppol_configuration()
            self.action_archive()
        elif local_state:
            self.company_id.account_peppol_proxy_state = local_state
        else:
            _logger.warning("Received unknown Peppol state '%s' for EDI proxy user id=%s", proxy_user.get('peppol_state'), self.id)

    def _peppol_send_response(self, reference_moves, status, clarifications=None):
        self.ensure_one()
        clarifications = clarifications or []
        reference_moves = reference_moves.filtered(lambda rm: rm.peppol_message_uuid and rm.peppol_can_send_response)
        if not reference_moves:
            return

        assert status in {'AB', 'AP', 'RE'}
        if status == 'RE' and (
            not clarifications
            or not any(clarification['list_identifier'] == 'OPStatusReason' for clarification in clarifications)
        ):
            raise ValidationError(self.env._('At least one reason must be given when rejecting a Peppol invoice.'))

        try:
            response = self._call_peppol_proxy(
                self._get_peppol_proxy_endpoint('1/send_response'),
                params={
                    'reference_uuids': reference_moves.mapped('peppol_message_uuid'),
                    'status': status,
                    'clarifications': clarifications,
                },
            )
        except UserError as e:
            log_message = self.env._(
                "An error occurred while responding to this invoice's expeditor.%(br)sStatus: %(status)s - %(error)s",
                br=Markup('<br/>'),
                status=status,
                error=str(e),
            )
            reference_moves._message_log_batch(
                bodies={move.id: log_message for move in reference_moves},
            )
        else:
            response_info = dict(zip(reference_moves, response.get('messages')))
            responses = self.env['account.peppol.response'].create([{
                    'peppol_message_uuid': message['message_uuid'],
                    'response_code': status,
                    'peppol_state': 'processing',
                    'move_id': move.id,
                }
                for move, message in response_info.items()
                if message.get('message_uuid')
            ])

            sent_moves = responses.move_id
            unsent_moves = reference_moves - sent_moves

            status_string = (
                self.env._('received') if status == 'AB'
                else self.env._('accepted') if status == 'AP'
                else self.env._('rejected')
            )
            sent_message = self.env._(
                "A Peppol response was sent to the Peppol Access Point declaring you %(status)s this document.",
                status=status_string,
            )
            unsent_message = self.env._(
                "A Peppol response declaring you %(status)s this document could not be sent to the Peppol Access Point.",
                status=status_string,
            )
            message_bodies = {
                **{move.id: sent_message for move in sent_moves},
                **{move.id: unsent_message + (Markup('<br/>') + error if (error := response_info.get(move, {}).get('error', {}).get('message')) else "") for move in unsent_moves},
            }
            reference_moves._message_log_batch(bodies=message_bodies)

    def _peppol_get_participant_status(self):
        for edi_user in self:
            edi_user = edi_user.with_company(edi_user.company_id)
            if edi_user.proxy_type not in self._get_peppol_proxy_types():
                continue
            try:
                endpoint = edi_user._get_peppol_proxy_endpoint('2/participant_status')
                proxy_user = edi_user._make_request(f"{edi_user._get_server_url()}{endpoint}")
            except AccountEdiProxyError as e:
                if e.code == 'client_gone':
                    # reset the connection if it was archived/deleted on IAP side
                    edi_user.sudo().company_id._reset_peppol_configuration()
                    edi_user.action_archive()
                else:
                    # don't auto-deregister users on any other errors to avoid settings client-side to states
                    # that are not recoverable without user action if an error on IAP side ever occurs
                    _logger.error('Error while updating Peppol participant status: %s', e)
                continue

            if 'error' in proxy_user:
                error_message = proxy_user['error'].get('message') or proxy_user['error'].get('data', {}).get('message')
                _logger.error('Error while updating Peppol participant status: %s', error_message)
                continue

            edi_user._peppol_process_participant_status(proxy_user)

    # -------------------------------------------------------------------------
    # BUSINESS ACTIONS
    # -------------------------------------------------------------------------

    def _get_peppol_supported_document_types(self):
        self.ensure_one()
        return self.company_id._peppol_supported_document_types()

    def _peppol_register_sender_as_receiver(self):
        self.ensure_one()
        company = self.company_id

        if company.account_peppol_proxy_state != 'sender':
            # a participant can only try registering as a receiver if they are currently a sender
            peppol_states = dict(self.env['ir.model.fields'].get_field_selection('res.company', 'account_peppol_proxy_state'))[company.account_peppol_proxy_state]  # handles translation correctly
            raise UserError(
                _('Cannot register a user with a %s application', peppol_states))

        edi_identification = self._get_proxy_identification(company, 'peppol')
        peppol_info = company._get_company_info_on_peppol(edi_identification)
        is_on_peppol, external_provider, error_msg = peppol_info['is_on_peppol'], peppol_info['external_provider'], peppol_info['error_msg']
        if is_on_peppol:
            company.peppol_external_provider = external_provider
            raise UserError(error_msg)

        self._call_peppol_proxy(
            endpoint=self._get_peppol_proxy_endpoint('1/register_sender_as_receiver'),
            params={
                'migration_key': company.sudo().account_peppol_migration_key,
                'supported_identifiers': list(self._get_peppol_supported_document_types())
            },
        )
        # once we sent the migration key over, we don't need it
        # but we need the field for future in case the user decided to migrate away from Odoo
        company.sudo().account_peppol_migration_key = False
        company.account_peppol_proxy_state = 'smp_registration'
        company.peppol_external_provider = None

        self.env.ref('account_peppol.ir_cron_peppol_get_participant_status')._trigger(at=fields.Datetime.now() + timedelta(hours=1))

    @handle_demo
    def _peppol_deregister_participant(self):
        self.ensure_one()

        proxy_state = None
        try:
            # call _make_request directly because _peppol_get_participant_status()
            # is cron-safe and swallows AccountEdiProxyError.
            endpoint = self._get_peppol_proxy_endpoint('2/participant_status')
            proxy_user = self._make_request(f"{self._get_server_url()}{endpoint}")
            proxy_state = proxy_user.get('peppol_state')
        except AccountEdiProxyError as e:
            # If user no longer exists on IAP side, don't try to fetch docs/statuses (they will fail).
            if e.code not in ['client_gone', 'no_such_user_found']:
                raise
        if proxy_state in ('sender', 'smp_registration', 'receiver'):
            # fetch all documents and message statuses before unlinking the edi user
            # so that the invoices are acknowledged
            self._cron_peppol_get_message_status()
            self._cron_peppol_get_new_documents()
            if not modules.module.current_test:
                self.env.cr.commit()

            self._call_peppol_proxy(endpoint=self._get_peppol_proxy_endpoint('1/cancel_peppol_registration'))

        self.company_id._reset_peppol_configuration()
        self.unlink()

    def _peppol_deregister_participant_to_sender(self):
        self.ensure_one()

        if self.company_id.account_peppol_proxy_state == 'receiver':
            # fetch all documents and message statuses before unlinking the edi user
            # so that the invoices are acknowledged
            self._cron_peppol_get_message_status()
            self._cron_peppol_get_new_documents()
            if not modules.module.current_test:
                self.env.cr.commit()

        self._call_peppol_proxy(endpoint=self._get_peppol_proxy_endpoint('1/unregister_to_sender'))
        self.company_id.account_peppol_proxy_state = 'sender'

    def _peppol_get_services(self):
        """Get information from the IAP regarding the Peppol services."""
        self.ensure_one()
        return self._call_peppol_proxy(self._get_peppol_proxy_endpoint('2/get_services'))

    @api.model
    def _generate_webhook_token(self, company):
        expiration = 30 * 24  # in 30 days
        msg = [company.id, company._get_peppol_webhook_endpoint()]
        payload = tools.hash_sign(self.sudo().env, 'account_peppol_webhook', msg, expiration_hours=expiration)
        return payload

    @api.model
    def _get_user_from_token(self, token: str, url: str):
        try:
            if not (payload := tools.verify_hash_signed(self.sudo().env, 'account_peppol_webhook', token)):
                return None
        except ValueError:
            return None
        else:
            id, endpoint = payload
            if not url.startswith(endpoint):
                return None
            company = self.env['res.company'].browse(id).exists()
            if company and company.account_peppol_edi_user:
                return company.account_peppol_edi_user

    def _peppol_reset_webhook(self):
        for edi_user in self:
            endpoint = edi_user._get_peppol_proxy_endpoint('2/set_webhook')
            edi_user._call_peppol_proxy(endpoint, params={'webhook_url': edi_user.company_id._get_peppol_webhook_endpoint(), 'token': self._generate_webhook_token(edi_user.company_id)})

    @api.model
    def _peppol_auto_deregister_services(self, module):
        """Unregister a set of document types for all recipient users.

        This function should be run in the uninstall hook of any module that extends the supported
        document types.

        :param module: Module from which this function is being called, allows us to determine which
            document types are no longer supported.
        """
        receivers = self.search([
            ('proxy_type', 'in', self._get_peppol_proxy_types()),
            ('company_id.account_peppol_proxy_state', '=', 'receiver'),
        ])
        unsupported_identifiers = list(self.env['res.company']._peppol_modules_document_types().get(module, {}))
        for receiver in receivers:
            try:
                receiver._call_peppol_proxy(
                    receiver._get_peppol_proxy_endpoint('2/remove_services'),
                    params={'document_identifiers': unsupported_identifiers},
                )
            except (AccountEdiProxyError, UserError) as exception:
                _logger.error(
                    'Auto deregistration of peppol services for module: %s failed on the user: %s, with exception: %s',
                    module, receiver.edi_identification, exception,
                )
