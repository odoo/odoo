import logging
from datetime import datetime, timedelta
from lxml import etree
from markupsafe import Markup

from odoo import api, models
from odoo.addons.account_edi_proxy_client.models.account_edi_proxy_user import AccountEdiProxyError
from odoo.exceptions import UserError, ValidationError
from odoo.tools import format_list

_logger = logging.getLogger(__name__)


class AccountEdiProxyClientUser(models.Model):
    _inherit = 'account_edi_proxy_client.user'

    def _peppol_get_duplicate_message_uuids(self, message_uuids):
        self.ensure_one()
        duplicate_message_uuids = set(
            self.env['account.peppol.response'].search([
                ('peppol_message_uuid', 'in', message_uuids),
                ('company_id', '=', self.company_id.id),
            ]).mapped('peppol_message_uuid')
        )
        return duplicate_message_uuids | super()._peppol_get_duplicate_message_uuids(message_uuids)

    def _peppol_get_new_response_vals(self, record, message, status):
        return {
            'peppol_message_uuid': message['message_uuid'],
            'response_code': status,
            'peppol_state': 'processing',
            'move_id': record.id,
        }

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
                endpoint=self._get_peppol_proxy_endpoint('1/send_response'),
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
            responses = self.env['account.peppol.response'].create([
                self._peppol_get_new_response_vals(record, message, status)
                for record, message in response_info.items()
                if message.get('message_uuid')
            ])

            unsent_records = reference_moves - reference_moves.browse([resp._get_linked_record().id for resp in responses])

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
            responses._log_message(sent_message)
            unsent_records._message_log_batch(
                bodies={
                    record.id: unsent_message + (Markup('<br/>') + error if (error := response_info.get(record, {}).get('error', {}).get('message')) else "")
                    for record in unsent_records
                },
            )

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

    def _peppol_process_new_messages(self, messages):
        self.ensure_one()
        processed_uuids = []
        other_messages = {}
        origin_message_uuids = [content['origin_message_uuid'] for content in messages.values()]
        origin_moves = self.env['account.move'].search([
            ('peppol_message_uuid', 'in', origin_message_uuids),
            ('company_id', '=', self.company_id.id),
        ]).grouped('peppol_message_uuid')
        for uuid, content in messages.items():
            if content['document_type'] == 'ApplicationResponse':
                decoded_document = self._peppol_get_decoded_document(content)
                blr_status, rejection_message = self._peppol_extract_response_info(decoded_document)
                move = origin_moves.get(content['origin_message_uuid'])
                if move and blr_status in self.env['account.peppol.response']._fields['response_code']._selection:
                    self.env['account.peppol.response'].create({
                        'peppol_message_uuid': uuid,
                        'response_code': blr_status,
                        'peppol_state': content['state'],
                        'move_id': move.id,
                    })
                    # We only really support the AB, AP and RE codes for now,
                    # which are the only mandatory codes to support in order to correctly handle PEPPOL Business Responses.
                    # We still store the others.
                    if content['state'] == 'done':
                        if blr_status == 'RE':
                            move._message_log(
                                body=self.env._(
                                    "The Peppol receiver of this document has rejected it with the following information:%(br)s%(rejection_message)s",
                                    br=Markup("<br/>"),
                                    rejection_message=rejection_message,
                                )
                            )
                        elif blr_status in {'AB', 'AP'}:
                            move._message_log(
                                body=self.env._(
                                    "The Peppol receiver of this document replied that he has received it.",
                                ) if blr_status == 'AB' else self.env._(
                                    "The Peppol receiver of this document replied that he has accepted it.",
                                ),
                            )
                processed_uuids.append(uuid)
            else:
                other_messages[uuid] = content

        other_uuids, moves = super()._peppol_process_new_messages(other_messages)
        return processed_uuids + other_uuids, moves

    def _peppol_post_process_new_messages(self, moves):
        super()._peppol_post_process_new_messages(moves)
        self._peppol_send_response(moves, 'AB')

    def _peppol_get_documents_for_status(self, batch_size):
        self.ensure_one()
        documents = super()._peppol_get_documents_for_status(batch_size)
        if len(documents) > batch_size:
            return documents

        edi_user_responses = self.env['account.peppol.response'].search(
            [
                ('peppol_state', '=', 'processing'),
                ('company_id', '=', self.company_id.id),
            ],
            limit=batch_size - len(documents) + 1,
        )
        return documents + list(edi_user_responses)

    def _peppol_process_messages_status(self, messages, uuid_to_record):
        self.ensure_one()
        processed_message_uuids = []
        other_messages = {}
        for uuid, content in messages.items():
            record = uuid_to_record[uuid]
            # In case of an error there is no 'document_type' in the content.
            if record._name != 'account.peppol.response' or 'document_type' in content and content['document_type'] != 'ApplicationResponse':
                other_messages[uuid] = content
                continue

            peppol_response = record
            if content.get('error'):
                if content['error'].get('code') == 702:
                    # "Peppol request not ready" error:
                    # thrown when the IAP is still processing the message
                    continue
                if content['error'].get('code') == 207:
                    peppol_response.peppol_state = 'not_serviced'
                else:
                    peppol_response.peppol_state = 'error'
                    peppol_response._log_message(
                        message=self.env._("Peppol business response error: %s", content['error'].get('data', {}).get('message') or content['error']['message']),
                    )
                processed_message_uuids.append(uuid)
                continue

            peppol_response.peppol_state = content['state']
            processed_message_uuids.append(uuid)
        return processed_message_uuids + super()._peppol_process_messages_status(other_messages, uuid_to_record)

    def _cron_peppol_auto_register_services(self):
        # The difference is to use _peppol_supported_document_types and not a module parameter to just send all services to IAP,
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
            if identifier not in self.env['res.company']._peppol_modules_document_types()['account_peppol_response']
        }
        failed = False
        for receiver in receivers:
            document_identifiers = supported_identifiers if receiver.company_id._peppol_can_handle_responses() else supported_identifiers_wo_responses
            try:
                iap_stored_services = receiver._call_peppol_proxy(
                    receiver._get_peppol_proxy_endpoint('2/get_services'),
                )
                if set(iap_stored_services['services']) == document_identifiers:
                    continue
                if doc_ids_to_remove := [doc_id for doc_id in iap_stored_services['services'] if doc_id not in document_identifiers]:
                    receiver._call_peppol_proxy(
                        receiver._get_peppol_proxy_endpoint('2/remove_services'),
                        params={'document_identifiers': doc_ids_to_remove},
                    )
                if doc_ids_to_add := [doc_id for doc_id in document_identifiers if doc_id not in iap_stored_services['services']]:
                    receiver._call_peppol_proxy(
                        receiver._get_peppol_proxy_endpoint('2/add_services'),
                        params={'document_identifiers': doc_ids_to_add},
                    )
            # Broad exception case, so as not to block execution of the rest of the _post_init hook.
            except (AccountEdiProxyError, UserError) as exception:
                _logger.error(
                    'Auto registration of peppol services for module: account_peppol_response failed on the user: %s, with exception: %s',
                    receiver.edi_identification, exception,
                )
                failed = True
        if failed:
            if registering_cron := self.env.ref('account_peppol_response.ir_cron_peppol_auto_register_services', raise_if_not_found=False):
                registering_cron._trigger(at=datetime.now() + timedelta(hours=4))
