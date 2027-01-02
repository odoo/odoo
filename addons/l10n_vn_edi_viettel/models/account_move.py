# Part of Odoo. See LICENSE file for full copyright and licensing details.

import base64
import textwrap
import uuid

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import BinaryBytes, float_round, float_repr
from odoo.addons.l10n_vn_edi_viettel.models.sinvoice_service import SInvoiceService

SINVOICE_BUYER_ID_TYPES = {
    'VN_CCCD': '1',
    'PASSPORT': '3',
}
SINVOICE_PAYMENT_STUDIO_FIELDS = {
    'x_studio_sinvoice_payment_method_name': 'paymentMethodName',
}
SINVOICE_ITEM_STUDIO_FIELDS = {
    'x_studio_sinvoice_batch_no': 'batchNo',
    'x_studio_sinvoice_exp_date': 'expDate',
}
# taxPercentage sent to SInvoice for the taxes of these groups, instead of their rate
SINVOICE_TAX_GROUP_PERCENTAGES = {
    'tax_group_KKKTT': -1,  # not declared and paid
    'tax_group_exemption': -2,  # not subject to VAT
    'tax_group_KTGTT': -4,
    'tax_group_KTPVDC': -5,
}


class AccountMove(models.Model):
    _inherit = 'account.move'

    # EDI values
    l10n_vn_edi_invoice_state = fields.Selection(
        string='SInvoice Status',
        selection=[
            ('ready_to_send', 'Ready to send'),
            ('sent', 'Sent'),
            # Set when we write on the payment status
            ('payment_state_to_update', 'Payment status to update'),
            ('adjusted', 'Adjusted'),
            ('replaced', 'Replaced'),
        ],
        copy=False,
        compute='_compute_l10n_vn_edi_invoice_state',
        store=True,
        readonly=True,
    )
    # This id is important when sending by batches in order to recognize individual invoices.
    l10n_vn_edi_invoice_transaction_id = fields.Char(
        string='SInvoice Transaction ID',
        help='Technical field to store the transaction ID if needed',
        export_string_translation=False,
        copy=False,
    )
    l10n_vn_edi_reservation_code = fields.Char(
        string='Secret Code',
        help='Secret code that can be used by a customer to lookup an invoice on SInvoice.',
        copy=False,
        readonly=True,
    )
    l10n_vn_edi_issue_date = fields.Datetime(
        string='Issue Date',
        help='Date of issue of the invoice on the e-invoicing system.',
        copy=False,
        readonly=True,
    )
    l10n_vn_edi_sinvoice_file = fields.Binary(
        string='SInvoice json File',
        copy=False,
        readonly=True,
        export_string_translation=False,
    )
    l10n_vn_edi_sinvoice_xml_file = fields.Binary(
        string='SInvoice xml File',
        copy=False,
        readonly=True,
        export_string_translation=False,
    )
    l10n_vn_edi_sinvoice_pdf_file = fields.Binary(
        string='SInvoice pdf File',
        copy=False,
        readonly=True,
        export_string_translation=False,
    )
    # Replacement/Adjustment fields
    l10n_vn_edi_agreement_document_name = fields.Char(
        string='Agreement Name',
        copy=False,
    )
    l10n_vn_edi_agreement_document_date = fields.Datetime(
        string='Agreement Date',
        copy=False,
    )
    l10n_vn_edi_adjustment_type = fields.Selection(
        string='Adjustment type',
        selection=[
            ('1', 'Money adjustment'),
            ('2', 'Information adjustment'),
        ],
        copy=False,
    )
    # Only used in case of replacement invoice.
    l10n_vn_edi_replacement_origin_id = fields.Many2one(
        comodel_name='account.move',
        string='Replacement of',
        copy=False,
        readonly=True,
        check_company=True,
        export_string_translation=False,
    )
    l10n_vn_edi_reversed_entry_invoice_number = fields.Char(
        string='Revered Entry SInvoice Number',  # Need string here to avoid same label warning
        related='reversed_entry_id.l10n_vn_invoice_number',
        export_string_translation=False,
    )

    @api.depends('l10n_vn_edi_invoice_state')
    def _compute_show_reset_to_draft_button(self):
        # EXTEND 'account'
        super()._compute_show_reset_to_draft_button()
        self.filtered(lambda m: m._l10n_vn_edi_is_sent()).show_reset_to_draft_button = False

    @api.depends('payment_state')
    def _compute_l10n_vn_edi_invoice_state(self):
        """ Automatically set the state to payment_state_to_update when the payment state is updated.

        This is a bit simplistic, as it can be wrongly set (for example, no need to send when going from in_payment to paid)
        But this shouldn't be an issue since the logic to send the update will check if anything need to change.
        """
        for invoice in self:
            if invoice.country_code == 'VN' and invoice.l10n_vn_edi_invoice_state == 'sent':
                invoice.l10n_vn_edi_invoice_state = 'payment_state_to_update'
            else:
                invoice.l10n_vn_edi_invoice_state = invoice.l10n_vn_edi_invoice_state

    def _get_fields_to_detach(self):
        # EXTENDS account
        fields_list = super()._get_fields_to_detach()
        fields_list.extend(['l10n_vn_edi_sinvoice_file', 'l10n_vn_edi_sinvoice_xml_file', 'l10n_vn_edi_sinvoice_pdf_file'])
        return fields_list

    def _l10n_vn_edi_fetch_invoice_xml_file_data(self):
        """
        Query sinvoice in order to fetch the xsl and xml data representation of the invoice.

        Returns a tuple of (file_dict, error_message).
        """
        self.ensure_one()
        if not self._l10n_vn_edi_is_sent():
            return {}, _("In order to download the invoice's XML file, you must first send it to SInvoice")

        access_token, error = self.company_id._l10n_vn_edi_get_access_token()
        if error:
            return {}, error

        with SInvoiceService(access_token=access_token, vat=self.company_id.vat, env=self.env) as sinvoice:
            zip_data, error = sinvoice.get_invoice_file(
                self.l10n_vn_symbol_id.invoice_template_code,
                self.l10n_vn_invoice_number,
                'ZIP',
            )
            if error:
                return {}, error
            if not (file_bytes := zip_data.get('fileToBytes')):
                return {}, _('XML file not yet available from Viettel.')
            xml_data, error = sinvoice.extract_xml_from_zip(base64.b64decode(file_bytes))
            if xml_data:
                xml_data['res_field'] = 'l10n_vn_edi_sinvoice_xml_file'
            return xml_data, error

    def _l10n_vn_edi_fetch_invoice_pdf_file_data(self):
        """
        Query sinvoice in order to fetch the pdf data representation of the invoice.

        Returns a tuple of (file_dict, error_message).
        """
        self.ensure_one()
        if not self._l10n_vn_edi_is_sent():
            return {}, _("In order to download the invoice's PDF file, you must first send it to SInvoice")

        access_token, error = self.company_id._l10n_vn_edi_get_access_token()
        if error:
            return {}, error

        with SInvoiceService(access_token=access_token, vat=self.company_id.vat, env=self.env) as sinvoice:
            file_data, error = sinvoice.get_invoice_file(
                self.l10n_vn_symbol_id.invoice_template_code,
                self.l10n_vn_invoice_number,
                'PDF',
            )
        if error:
            return {}, error
        return {
            'name': file_data['fileName'],
            'mimetype': 'application/pdf',
            'raw': base64.b64decode(file_data['fileToBytes']),
            'res_field': 'l10n_vn_edi_sinvoice_pdf_file',
        }, None

    def _l10n_vn_edi_fetch_invoice_files(self):
        """
        Fetches the SInvoice XML and PDF data from the SInvoice server if self is a sent invoice.
        The files are saved in the l10n_vn_edi_sinvoice_pdf_file and l10n_vn_edi_sinvoice_xml_file.
        """

        if self.l10n_vn_edi_invoice_state != 'sent':
            raise UserError(_("Please send the invoice to SInvoice before fetching the tax invoice files."))

        # A stored SInvoice file never changes; fetching it again would only attach a duplicate.
        xml_data, xml_error_message = {}, ''
        if not self.l10n_vn_edi_sinvoice_xml_file:
            xml_data, xml_error_message = self._l10n_vn_edi_fetch_invoice_xml_file_data()
        pdf_data, pdf_error_message = {}, ''
        if not self.l10n_vn_edi_sinvoice_pdf_file:
            pdf_data, pdf_error_message = self._l10n_vn_edi_fetch_invoice_pdf_file_data()

        # Not using _link_invoice_documents for these because it depends on _need_invoice_document and I can't get it to work
        # well while allowing users to download the files before sending.
        attachment_ids = []
        for file, error in [(xml_data, xml_error_message), (pdf_data, pdf_error_message)]:
            if error or not file:
                continue
            self.sudo()[file['res_field']] = BinaryBytes(file['raw'], filename=file['name'])
            attachment_ids.append(self[file['res_field']].attachment_id)

        if attachment_ids:
            if sinvoice_file := self.l10n_vn_edi_sinvoice_file:
                attachment_ids.append(sinvoice_file.attachment_id)

            # Log the new attachment in the chatter for reference. Make sure to add the JSON file.
            self.with_context(no_new_invoice=True).message_post(
                body=_('Invoice sent to SInvoice'),
                attachment_ids=attachment_ids,
            )

        if xml_error_message or pdf_error_message:
            return {
                'error_title': _('Error when receiving SInvoice files.'),
                'errors': [e for e in [xml_error_message, pdf_error_message] if e],
            }

    def action_l10n_vn_edi_update_payment_status(self):
        """ Send a request to update the payment status of the invoice. """

        invoices = self.filtered(lambda i: i.l10n_vn_edi_invoice_state == 'payment_state_to_update')
        if not invoices:
            return

        # == Lock ==
        self.env['res.company']._with_locked_records(invoices)

        for invoice in invoices:
            sinvoice_status = 'unpaid'

            # SInvoice will return a NOT_FOUND_DATA error if the status in Odoo matches the one on their side.
            # Because of that we wouldn't be able to differentiate a real issue (invoice on our side not matching theirs)
            # With simply a status already up to date. So we need to check the status first to see if we need to update.
            access_token, error = invoice.company_id._l10n_vn_edi_get_access_token()
            if error:
                raise UserError(error)

            with SInvoiceService(access_token=access_token, vat=invoice.company_id.vat, env=self.env) as sinvoice:
                invoice_lookup, error_message = sinvoice.lookup_invoice(invoice.l10n_vn_edi_invoice_transaction_id)
                if error_message:
                    raise UserError(error_message)

                if 'result' in invoice_lookup:
                    invoice_data = invoice_lookup['result'][0]
                    sinvoice_status = 'unpaid' if invoice_data['status'] == 'Chưa thanh toán' else 'paid'

                issue_date_ms = SInvoiceService.format_date(invoice.l10n_vn_edi_issue_date)
                template_code = invoice.l10n_vn_symbol_id.invoice_template_code

                if invoice.payment_state in {'in_payment', 'paid'} and sinvoice_status == 'unpaid':
                    _resp, error_message = sinvoice.update_payment_status(
                        invoice.l10n_vn_invoice_number, issue_date_ms, template_code
                    )
                elif invoice.payment_state not in {'in_payment', 'paid'} and sinvoice_status == 'paid':
                    _resp, error_message = sinvoice.cancel_payment_status(
                        invoice.l10n_vn_invoice_number, issue_date_ms
                    )
                else:
                    continue

            if error_message:
                raise UserError(error_message)

            # Revert back to the sent state as the status is up-to-date.
            invoice.l10n_vn_edi_invoice_state = 'sent'

            if self._can_commit():
                self.env.cr.commit()

    def _post(self, soft=True):
        # EXTEND 'account'
        posted = super()._post(soft=soft)

        # Ensure to tag the move as 'Ready to send' upon posting if it makes sense.
        posted.filtered(
            lambda invoice:
                invoice.country_code == 'VN'
                and invoice.is_sale_document()
                and not invoice._l10n_vn_edi_is_sent()
        ).l10n_vn_edi_invoice_state = 'ready_to_send'

        return posted

    # -------------------------------------------------------------------------
    # API METHODS
    # -------------------------------------------------------------------------

    def _l10n_vn_edi_check_invoice_configuration(self):
        """ Some checks that are used to avoid common errors before sending the invoice. """
        self.ensure_one()
        company = self.company_id
        commercial_partner = self.commercial_partner_id
        errors = []
        if not company._l10n_vn_edi_get_credentials_company():
            errors.append(_('SInvoice credentials are missing on company %s.', company.display_name))
        if not company.has_vat:
            errors.append(_('VAT number is missing on company %s.', company.display_name))
        company_phone = company.phone and SInvoiceService.format_phone_number(company.phone)
        if company_phone and not company_phone.isdecimal():
            errors.append(_('Phone number for company %s must only contain digits or +.', company.display_name))
        commercial_partner_phone = commercial_partner.phone and SInvoiceService.format_phone_number(commercial_partner.phone)
        if commercial_partner_phone and not commercial_partner_phone.isdecimal():
            errors.append(_('Phone number for partner %s must only contain digits or +.', commercial_partner.display_name))
        if not self.l10n_vn_symbol_id:
            errors.append(_('The invoice symbol must be provided.'))
        if self.l10n_vn_symbol_id and not self.l10n_vn_symbol_id.invoice_template_code:
            errors.append(_("The invoice symbol's template must be provided."))
        if self.move_type == 'out_refund' and (not self.reversed_entry_id or not self.reversed_entry_id._l10n_vn_edi_is_sent()):
            errors.append(_('You can only send a credit note linked to a previously sent invoice.'))
        if not company.street or not company.state_id or not company.country_id:
            errors.append(_('The street, state and country of company %s must be provided.', company.display_name))
        if self.company_currency_id.name != 'VND':
            vnd = self.env.ref('base.VND')
            rate = vnd.with_context(date=self.invoice_date or self.date).rate
            if not vnd.active or rate == 1:
                errors.append(_('Please make sure that the VND currency is enabled, and that the exchange rates are set.'))
        product_lines = self.invoice_line_ids.filtered(lambda line: line.display_type == 'product')
        if lines_with_wrong_taxes := product_lines.filtered(lambda line: len(line.tax_ids) != 1):
            errors.append(_(
                'Each invoice line must have exactly one tax. Please check the following lines: %s',
                ', '.join(line.name or line.product_id.display_name or '' for line in lines_with_wrong_taxes),
            ))
        return errors

    def _l10n_vn_edi_send_invoice(self, invoice_json_data):
        """ Send an invoice to the SInvoice system.

        Handles lookup on the system in order to ensure that the invoice was not sent successfully yet in case of
        timeout or other unforeseen error.
        """
        self.ensure_one()

        # == Lock ==
        self.env['res.company']._with_locked_records(self)

        access_token, error = self.company_id._l10n_vn_edi_get_access_token()
        if error:
            return [error]

        with SInvoiceService(access_token=access_token, vat=self.company_id.vat, env=self.env) as sinvoice:
            invoice_data = {}
            # If the request was sent but ended up failing, there is still the possibility that the invoice was saved
            # on their system (timeout, for example)
            if self.l10n_vn_edi_invoice_transaction_id:
                invoice_lookup, _error = sinvoice.lookup_invoice(self.l10n_vn_edi_invoice_transaction_id)
                if 'result' in invoice_lookup:
                    invoice_data = invoice_lookup['result'][0]
                # note: We do not catch errors on this endpoint for simplicity, as it should not be required.
            else:
                # We do not store the transaction id on the move right away so that we can avoid the above api call.
                # When sending for the first time, we'll get the id from the file data, which we generated earlier in the flow.
                self.l10n_vn_edi_invoice_transaction_id = invoice_json_data['generalInvoiceInfo']['transactionUuid']

            # if the above request did not return data, we can assume that the invoice has failed to be created, or was never sent
            if not invoice_data:
                invoice_data, error_message = sinvoice.create_invoice(invoice_json_data)
                if error_message:
                    return [error_message]

        self.write({
            'l10n_vn_edi_reservation_code': invoice_data.get('reservationCode'),
            'l10n_vn_invoice_number': invoice_data.get('invoiceNo'),
            'l10n_vn_edi_invoice_state': 'sent',
        })

        if self._can_commit():
            self.env.cr.commit()

    def _l10n_vn_edi_generate_invoice_json(self, draft=False):
        """ Return the dict of data that will be sent to the api in order to create the invoice.

        :param draft: when True, the data is only meant for a draft preview, so the move is left untouched.
        """
        # We leave the summarized information computation to SInvoice.
        self.ensure_one()
        if not draft:
            # This MUST match chronologically with the sequence they generate on their system, which is why it is set to now.
            self.l10n_vn_edi_issue_date = fields.Datetime.now()
        json_values = {}
        self._l10n_vn_edi_add_general_invoice_information(json_values)
        self._l10n_vn_edi_add_buyer_information(json_values)
        self._l10n_vn_edi_add_seller_information(json_values)
        self._l10n_vn_edi_add_payment_information(json_values)
        self._l10n_vn_edi_add_item_information(json_values)
        self._l10n_vn_edi_add_tax_breakdowns(json_values)
        return json_values

    def _l10n_vn_edi_add_general_invoice_information(self, json_values):
        """ General invoice information, such as the model number, invoice symbol, type, date of issues, ... """
        self.ensure_one()
        invoice_data = {
            'transactionUuid': str(uuid.uuid4()),
            'templateCode': self.l10n_vn_symbol_id.invoice_template_code,
            'invoiceSeries': self.l10n_vn_symbol_id.name,
            # This timestamp is important as it is used to check the chronological order of Invoice Numbers.
            # Since this xml is generated upon posting, just like the invoice number, using now() should keep that order
            # correct in most case.
            'invoiceIssuedDate': SInvoiceService.format_date(self.l10n_vn_edi_issue_date or fields.Datetime.now()),
            'currencyCode': self.currency_id.name,
            'adjustmentType': '1',  # 1 for original invoice, which is the case during first issuance.
            'paymentStatus': self.payment_state in {'in_payment', 'paid'},
            'cusGetInvoiceRight': True,  # Set to true, allowing the customer to see the invoice.
            'validation': 1,  # Set to 1, SInvoice will validate tax information while processing the invoice.
        }

        # When invoicing in a foreign currency, we need to provide the rate, or it will default to 1.
        if self.currency_id.name != 'VND':
            # Sinvoice only allow upto 2 decimal place for exchange rate
            if self.company_currency_id.name == 'VND':
                exchange_rate = 1 / self.invoice_currency_rate
            else:
                exchange_rate = self.env['res.currency']._get_conversion_rate(
                    from_currency=self.currency_id,
                    to_currency=self.env.ref('base.VND'),
                    company=self.company_id,
                    date=self.invoice_date or self.date,
                )
            invoice_data['exchangeRate'] = float_repr(float_round(exchange_rate, 2), 2)

        adjustment_origin_invoice = None
        if self.move_type == 'out_refund':  # Credit note are used to adjust an existing invoice
            adjustment_origin_invoice = self.reversed_entry_id
        elif self.l10n_vn_edi_replacement_origin_id:  # 'Reverse and create invoice' is used to issue a replacement invoice
            adjustment_origin_invoice = self.l10n_vn_edi_replacement_origin_id

        if adjustment_origin_invoice:
            invoice_data.update({
                'adjustmentType': '5' if self.move_type == 'out_refund' else '3',  # Adjustment or replacement
                'adjustmentInvoiceType': self.l10n_vn_edi_adjustment_type or '',
                'originalInvoiceId': adjustment_origin_invoice.l10n_vn_invoice_number,
                'originalInvoiceIssueDate': SInvoiceService.format_date(adjustment_origin_invoice.l10n_vn_edi_issue_date),
                'originalTemplateCode': adjustment_origin_invoice.l10n_vn_symbol_id.invoice_template_code,
                'additionalReferenceDesc': self.l10n_vn_edi_agreement_document_name,
                'additionalReferenceDate': SInvoiceService.format_date(self.l10n_vn_edi_agreement_document_date),
            })

        json_values['generalInvoiceInfo'] = invoice_data

    def _l10n_vn_edi_add_buyer_information(self, json_values):
        """ Create and return the buyer information for the current invoice. """
        self.ensure_one()

        commercial_partner_phone = self.commercial_partner_id.phone and SInvoiceService.format_phone_number(self.commercial_partner_id.phone)
        buyer_address = self.partner_id._display_address(without_name=True, separator=', ')
        buyer_information = {
            'buyerName': self.partner_id.name,
            'buyerLegalName': self.commercial_partner_id.name,
            'buyerTaxCode': self.commercial_partner_id.vat or '',
            'buyerAddressLine': buyer_address,
            'buyerPhoneNumber': commercial_partner_phone or '',
            'buyerEmail': self.commercial_partner_id.email or '',
            'buyerCityName': self.partner_id.city or self.partner_id.state_id.name,
            'buyerCountryCode': self.partner_id.country_id.code,
            'buyerNotGetInvoice': 0,  # Set to 1 to no send the invoice to the buyer.
        }

        if self.partner_bank_id:
            buyer_information.update({
                'buyerBankName': self.partner_bank_id.bank_name,
                'buyerBankAccount': self.partner_bank_id.account_number,
            })

        for identifier, id_type in SINVOICE_BUYER_ID_TYPES.items():
            if id_no := self.commercial_partner_id._get_additional_identifier(identifier):
                buyer_information.update({'buyerIdType': id_type, 'buyerIdNo': id_no})
                break
        if budget_code := self.commercial_partner_id._get_additional_identifier('VN_BUDGET_CODE'):
            buyer_information['buyerBudgetCode'] = budget_code
        # The company ID of a Vietnamese buyer is not a foreign organization ID, and the VAT is already sent as buyerTaxCode.
        partner = self.commercial_partner_id
        if partner.country_code != 'VN' and (identifier := partner._pick_preferred_identifier(
            partner._get_all_identifiers(enrich=True),
            filter_func=lambda key, value, metadata: metadata.get('category') == 'EN',
            sort_key=lambda key, value, metadata: metadata.get('sequence', 100),
        )):
            buyer_information['buyerForeignOrganizationId'] = identifier['value']
        json_values['buyerInfo'] = buyer_information

    def _l10n_vn_edi_add_seller_information(self, json_values):
        """ Create and return the seller information for the current invoice. """
        self.ensure_one()
        company_phone = self.company_id.phone and SInvoiceService.format_phone_number(self.company_id.phone)
        seller_address = self.company_id.partner_id._display_address(without_name=True, separator=', ')
        seller_information = {
            'sellerLegalName': self.company_id.name,
            'sellerTaxCode': self.company_id.vat,
            'sellerAddressLine': seller_address,
            'sellerPhoneNumber': company_phone or '',
            'sellerEmail': self.company_id.email or '',
            'sellerDistrictName': self.company_id.state_id.name,
            'sellerCountryCode': self.company_id.country_id.code,
            'sellerWebsite': self.company_id.website,
        }

        if self.partner_bank_id:
            seller_information.update({
                'sellerBankName': self.partner_bank_id.bank_name,
                'sellerBankAccount': self.partner_bank_id.account_number,
            })

            if self.partner_bank_id.proxy_type == 'merchant_id':
                seller_information.update({
                    'merchantCode': self.partner_bank_id.proxy_value,
                    'merchantName': self.company_id.name,
                    'merchantCity': self.company_id.city,
                })

        json_values['sellerInfo'] = seller_information

    def _l10n_vn_edi_add_payment_information(self, json_values):
        """ Create and return the payment information for the current invoice. Not fully supported. """
        self.ensure_one()
        json_values['payments'] = [{
            # We need to provide a value but when we send the invoice, we may not have this information.
            # According to VN laws, if the payment method has not been determined, we can fill in TM/CK.
            # TM is for bank transfer, CK is for cash payment.
            'paymentMethodName': 'TM/CK',
            **self._l10n_vn_edi_get_studio_values(self, SINVOICE_PAYMENT_STUDIO_FIELDS),
        }]

    def _l10n_vn_edi_get_tax_percentage(self, tax):
        """ Return the taxPercentage sent to SInvoice for the given tax: the SInvoice code of its tax group for the
        special cases (see SINVOICE_TAX_GROUP_PERCENTAGES), -2 (not subject to VAT) for lines without tax, else the
        tax rate (a 0% tax is sent as 0). """
        self.ensure_one()
        if not tax:
            return -2
        ChartTemplate = self.env['account.chart.template'].with_company(self.company_id)
        for tax_group_xmlid, tax_percentage in SINVOICE_TAX_GROUP_PERCENTAGES.items():
            if tax.tax_group_id == ChartTemplate.ref(tax_group_xmlid, raise_if_not_found=False):
                return tax_percentage
        return tax.amount

    def _l10n_vn_edi_add_item_information(self, json_values):
        """ Create and return the items information for the current invoice. """
        self.ensure_one()
        items_information = []
        code_map = {
            'product': 1,
            'line_note': 2,
            'discount': 3,
        }
        discount_lines = self.invoice_line_ids._get_discount_lines()
        downpayment_lines = self.invoice_line_ids._get_downpayment_lines()
        for line in self.invoice_line_ids.filtered(lambda ln: ln.display_type in code_map):
            # For credit notes amount, we send negative values (reduces the amount of the original invoice)
            sign = 1 if self.move_type == 'out_invoice' else -1
            item_name = line.with_context(display_default_code=False).label.replace('\n', ' ')
            item_information = {
                'itemCode': line.product_id.code or '',
                'itemName': textwrap.shorten(item_name, width=500, placeholder='...'),
                'unitName': line.product_uom_id.name or 'Units',
                'unitPrice': line.currency_id.round(line.price_unit * sign),
                'quantity': line.quantity,
                # This amount should be without discount applied.
                'itemTotalAmountWithoutTax': line.currency_id.round(line.price_unit * line.quantity),
                # In Vietnam a line always has exactly one tax (checked before sending).
                'taxPercentage': self._l10n_vn_edi_get_tax_percentage(line.tax_ids[:1]),
                'taxAmount': line.currency_id.round(line.price_total - line.price_subtotal),
                'discount': line.discount,
                'itemTotalAmountAfterDiscount': line.price_subtotal,
                'itemTotalAmountWithTax': line.price_total,
                'selection': code_map[line.display_type],
            }
            if (
                line in discount_lines
                or line in downpayment_lines  # Downpayment lines are considered the same as discount lines
            ):
                item_information.update({
                    'selection': code_map['discount'],
                    'isIncreaseItem': False,
                    'unitPrice': abs(item_information['unitPrice']),
                    'quantity': abs(item_information['quantity']),
                    'itemTotalAmountWithoutTax': abs(item_information['itemTotalAmountWithoutTax']),
                    'itemTotalAmountAfterDiscount': abs(item_information['itemTotalAmountAfterDiscount']),
                    'itemTotalAmountWithTax': abs(item_information['itemTotalAmountWithTax']),
                })
            if self.move_type == 'out_refund':
                item_information.update({
                    'adjustmentTaxAmount': item_information['taxAmount'],
                    'isIncreaseItem': False,
                })
            item_information.update(self._l10n_vn_edi_get_studio_values(line, SINVOICE_ITEM_STUDIO_FIELDS))
            if line.display_type == 'line_note':
                item_information = {'selection': item_information['selection'], 'itemName': item_information['itemName']}
            items_information.append(item_information)

        json_values['itemInfo'] = items_information

    def _l10n_vn_edi_add_tax_breakdowns(self, json_values):
        """ Create and return the tax breakdown of the current invoice. """
        self.ensure_one()

        def grouping_key_generator(base_line, tax_data):
            # Requirement is to generate a tax breakdown per taxPercentage
            return {'tax_percentage': self._l10n_vn_edi_get_tax_percentage(tax_data['tax'])}

        tax_breakdowns = []

        tax_details_grouped = self._prepare_invoice_aggregated_taxes(grouping_key_generator=grouping_key_generator)
        for tax_percentage, tax_percentage_values in tax_details_grouped['tax_details'].items():
            tax_breakdowns.append({
                'taxPercentage': tax_percentage['tax_percentage'],
                'taxableAmount': tax_percentage_values['base_amount_currency'],
                'taxAmount': tax_percentage_values['tax_amount_currency'],
                'taxableAmountPos': self.move_type == 'out_invoice',  # For adjustment invoice, the amount should be considered as negative.
                'taxAmountPos': self.move_type == 'out_invoice',  # Same
            })

        json_values['taxBreakdowns'] = tax_breakdowns

    def action_l10n_vn_edi_preview_draft(self):
        """ Post the PDF of a draft invoice generated by SInvoice in the chatter, to share with the customer before issuing it. """
        self.ensure_one()
        # Only posted Vietnamese sales documents that were not sent yet are ready to send.
        if self.state != 'posted' or self.l10n_vn_edi_invoice_state != 'ready_to_send':
            raise UserError(self.env._('Only posted invoices that are ready to be sent to SInvoice can be previewed.'))
        if errors := self._l10n_vn_edi_check_invoice_configuration():
            raise UserError('\n'.join(errors))

        access_token, error = self.company_id._l10n_vn_edi_get_access_token()
        if error:
            raise UserError(error)

        with SInvoiceService(access_token=access_token, vat=self.company_id.vat, env=self.env) as sinvoice:
            preview, error_message = sinvoice.create_invoice_draft_preview(self._l10n_vn_edi_generate_invoice_json(draft=True))
        if error_message:
            raise UserError(error_message)
        if not preview.get('fileToBytes'):
            raise UserError(self.env._('SInvoice returned an empty file for this draft invoice. Please try again later.'))

        self.message_post(
            body=self.env._(
                "Draft invoice from SInvoice, for review only. It is not issued or saved on SInvoice. "
                "To issue it, use Send > Send to SInvoice.",
            ),
            attachments=[(f'{self.name.replace("/", "_")}_hoa_don_nhap.pdf', base64.b64decode(preview['fileToBytes']))],
        )

    def l10n_vn_edi_fetch_files_with_tax_code(self):
        """ Fetch the tax code assigned by sinvoice for this invoice. """
        self.ensure_one()

        if not self.l10n_vn_invoice_number.startswith('C'):
            raise UserError(_("This invoice uses a symbol without the tax authority's code. There is no code to be fetched."))

        access_token, error = self.company_id._l10n_vn_edi_get_access_token()
        if error:
            raise UserError(error)

        with SInvoiceService(access_token=access_token, vat=self.company_id.vat, env=self.env) as sinvoice:
            invoice_lookup, error_message = sinvoice.lookup_invoice(self.l10n_vn_edi_invoice_transaction_id)
        if error_message:
            raise UserError(error_message)

        if 'result' in invoice_lookup:
            tax_code = invoice_lookup['result'][0]['codeOfTax']
            if not tax_code:
                raise UserError(_("The Code Of Tax is not available for this invoice. Please make sure it has been processed on SInvoice side."))
            self._l10n_vn_edi_fetch_invoice_files()

    # -------------------------------------------------------------------------
    # HELPERS
    # -------------------------------------------------------------------------

    def _l10n_vn_edi_is_sent(self):
        """ Small helper that returns true if self has been sent to sinvoice. """
        self.ensure_one()
        sent_statuses = {'sent', 'payment_state_to_update', 'adjusted', 'replaced'}
        return self.l10n_vn_edi_invoice_state in sent_statuses

    def _l10n_vn_edi_get_studio_values(self, record, studio_fields):
        """ SInvoice expects strings, so only the char, selection and date Studio fields are sent, dates as dd/mm/yyyy. """
        return {
            key: value.strftime('%d/%m/%Y') if field.type == 'date' else value
            for field_name, key in studio_fields.items()
            if (field := record._fields.get(field_name)) and field.type in ('char', 'selection', 'date') and (value := record[field_name])
        }

    def _get_invoice_files(self):
        invoice_files = super()._get_invoice_files()
        # we want the json file in the chatter for audit/... purposes.
        if json_file := self.l10n_vn_edi_sinvoice_file:
            invoice_files.append({'file': json_file, 'send': False, 'chatter': True})
        # we require these to be downloadable for a better UX. It was also said that the xml and pdf files are
        # important files that needs to be shared with the customer.
        for sinvoice_file in (self.l10n_vn_edi_sinvoice_xml_file, self.l10n_vn_edi_sinvoice_pdf_file):
            if sinvoice_file:
                invoice_files.append({'file': sinvoice_file, 'send': True, 'chatter': True})
        return invoice_files
