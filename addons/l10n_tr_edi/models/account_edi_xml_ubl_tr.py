from collections import defaultdict

from lxml import etree
from num2words import num2words

from odoo import Command, api, models
from odoo.exceptions import UserError

from odoo.tools import float_compare, float_round, frozendict, html2plaintext

from odoo.addons.account_edi_ubl_cii.models.account_edi_ubl import AccountEdiUBL
from odoo.addons.l10n_tr_edi.const import GIB_RETURN_INVOICE_TYPES
from odoo.addons.l10n_tr_edi.tools.clean_node_dict import clean_node_dict
from odoo.addons.l10n_tr_edi.tools.ubl_tr_invoice import TrInvoice


class AccountEdiXmlUblTr(models.AbstractModel):
    _name = "account.edi.xml.ubl.tr"
    _inherit = 'account.edi.xml.ubl_21'
    _description = "UBL-TR 1.2"

    # -------------------------------------------------------------------------
    # EXPORT
    # -------------------------------------------------------------------------

    def _export_invoice(self, invoice):
        # EXTENDS account.edi.xml.ubl_21
        # _export_invoice normally cleans up the xml to remove empty nodes.
        # However, in the TR UBL version, we always want the Shipment with ID empty node, due to it being required.
        # We'll replace the empty value by a dummy one so that the node doesn't get cleaned up and remove its content after the file generation.
        xml, errors = super()._export_invoice(invoice)
        xml_root = etree.fromstring(xml)
        shipment_id_elements = xml_root.findall('.//cac:Shipment//cbc:ID', namespaces=xml_root.nsmap)
        for element in shipment_id_elements:
            if element.text == 'NO_ID':
                element.text = ''
        return etree.tostring(xml_root, xml_declaration=True, encoding='UTF-8'), errors

    def _export_invoice_filename(self, invoice):
        # EXTENDS account_edi_ubl_cii
        if not invoice.name or invoice.name == "/":
            return "draft.xml"
        suffix = "einvoice" if invoice.state == "posted" else "draft"
        return "%s_%s.xml" % (invoice.name.replace("/", "_"), suffix)

    def _get_tax_category_code(self, customer, supplier, tax):
        # OVERRIDES account.edi.ubl_21
        if tax and tax.amount < 0:  # This is a withholding
            return '9015'
        if tax and tax.tax_group_id == self.env['account.chart.template'].ref('tr_tax_group_stamp', raise_if_not_found=False):
            return '1047'
        return '0015'

    def _add_invoice_currency_vals(self, vals):
        # EXTENDS account.edi.xml.ubl_21
        super()._add_invoice_currency_vals(vals)
        vals['currency_dp'] = 2  # Force 2 decimal places everywhere

    # -------------------------------------------------------------------------
    # EXPORT: TEMPLATES
    # -------------------------------------------------------------------------

    def _add_invoice_header_nodes(self, document_node, vals):
        super()._add_invoice_header_nodes(document_node, vals)
        # The UBL-TR invoice header is only for out_invoice and out_refund type
        if vals['document_type'] not in {'invoice', 'credit_note'}:
            return

        invoice = vals['invoice']

        # Check the customer status if it hasn't been done before as it's needed for profile_id
        if invoice.partner_id.l10n_tr_edi_customer_status == 'not_checked':
            invoice.partner_id.with_company(invoice.company_id)._l10n_tr_edi_fetch_customer_status()

        if invoice._l10n_tr_edi_check_negative_lines():
            raise UserError(self.env._("A Turkish e-Invoice cannot contain a negative quantity or a negative price on its lines."))

        invoice_id = invoice._l10n_tr_edi_get_gib_invoice_number()

        document_node.update({
            'cbc:CustomizationID': {'_text': 'TR1.2'},
            'cbc:ProfileID': {'_text': self._get_tr_profile_id(invoice)},
            'cbc:ID': {'_text': invoice_id},
            'cbc:CopyIndicator': {'_text': 'false'},
            'cbc:UUID': {'_text': invoice.l10n_tr_edi_uuid},
            'cbc:DueDate': None,
            'cbc:InvoiceTypeCode': {'_text': 'ISTISNA' if invoice.l10n_tr_is_export_invoice else invoice.l10n_tr_gib_invoice_type},
            'cbc:PricingCurrencyCode': {'_text': invoice.currency_id.name.upper()}
                if vals['currency_id'] != vals['company_currency_id'] else None,
            'cbc:LineCountNumeric': {'_text': len(vals['base_lines'])},
            'cbc:BuyerReference': None,  # Nilvera will reject any <BuyerReference> tag, so remove it
            'cbc:Note': [
                {
                    '_text': html2plaintext(line.name, include_references=False),
                }
                for line in invoice.line_ids.filtered(
                    lambda line: line.display_type == 'line_note' and line.name
                )
            ],
        })

        document_node['cac:OrderReference']['cbc:IssueDate'] = {'_text': invoice.invoice_date}

        if invoice.state == 'draft' and (not invoice.name or invoice.name == '/'):
            prefix = invoice._l10n_tr_edi_get_series_prefix()
            document_node['cac:OrderReference']['cbc:ID'] = {'_text': prefix}
            document_node['cbc:ID'] = {'_text': prefix}

        document_node['cac:AdditionalDocumentReference'] = self._get_additional_document_reference_vals(invoice)
        document_node['cbc:Note'].append(
            {'_text': self._l10n_tr_get_amount_integer_partn_text_note(invoice.amount_total_signed, self.env.ref('base.TRY')), 'note_attrs': {}}
        )
        if vals['invoice'].currency_id.name != 'TRY':
            document_node['cbc:Note'].append({'_text': self._l10n_tr_get_amount_integer_partn_text_note(invoice.amount_total, vals['invoice'].currency_id), 'note_attrs': {}})
            document_node['cbc:Note'].append({'_text': f'KUR : {self._l10n_tr_get_currency_conversion_rate(invoice):.6f} TL'})

        if invoice.move_type == "out_refund":
            # For credit notes, we need to add cac:BillingReference (i.e. reference to the original invoice)
            self._l10n_tr_add_billing_reference_node(document_node, vals)

    def _get_additional_document_reference_vals(self, invoice):
        if invoice.partner_id.l10n_tr_edi_customer_status != 'earchive':
            return []

        additional_document_vals = []
        additional_ref_data = [('SEND_TYPE', 'ELEKTRONIK')]
        # Append e-commerce related cac:AdditionalDocumentReference nodes (website, payment,
        # delivery) if "Sales Type" is set to 'Website Sale', regardless of whether it
        # originated from an online store or was selected manually.
        if invoice.l10n_tr_sales_type == 'website':
            ecom_data, ecom_errors = self._l10n_tr_get_ecommerce_sale_additional_reference_data(invoice)
            if ecom_errors:
                raise UserError(
                    self.env._(
                        "The e-Archive XML cannot be generated yet.\n"
                        "- %(errors)s",
                        errors="\n- ".join(ecom_errors)
                    )
                )
            additional_ref_data.extend(ecom_data)

        additional_document_vals.extend([
            {
                'cbc:ID': {'_text': value},
                'cbc:IssueDate': {'_text': invoice.invoice_date},
                'cbc:DocumentTypeCode': {'_text': code},
            }
            for code, value in additional_ref_data
        ])
        return additional_document_vals

    def _l10n_tr_get_ecommerce_sale_additional_reference_data(self, invoice):
        ecom_errors = []
        ecom_data = []

        # Website Data
        if 'website_id' in invoice._fields and invoice.website_id:
            website = invoice.website_id.domain
            if not website:
                ecom_errors.append(self.env._("Please configure a domain name in Website Settings."))
        else:
            website = invoice.company_id.website
            if not website:
                ecom_errors.append(self.env._("Add your e-commerce website information in Company Settings → Website, then try again."))

        if website:
            ecom_data.extend([
                ('IS_INTERNET', '.'),
                ('INT_WEBSITE', website),
            ])

        # Payment Data
        sale_order = invoice.line_ids.sale_line_ids.order_id[:1] if 'sale_line_ids' in invoice.line_ids._fields else False
        transaction_ids = (
            sale_order and sale_order.transaction_ids
            or 'transaction_ids' in invoice._fields and invoice.transaction_ids
        )
        transaction = transaction_ids.filtered(lambda t: t.state in ('done', 'authorized'))[:1]
        payment = invoice.matched_payment_ids[:1]
        if transaction:
            provider = transaction.provider_id
        elif payment:
            provider = payment.payment_method_line_id.payment_provider_id \
                        if 'payment_provider_id' in payment.payment_method_line_id._fields \
                        else False

        if pay := transaction or payment:
            if pay.payment_method_code == 'wire_transfer':
                pm_code = 'EFT/HAVALE'
            elif provider and provider.code not in ('custom', 'demo', 'none'):
                pm_code = 'ODEMEARACISI'
            elif 'card' in pay.payment_method_code:
                pm_code = 'KREDIKARTI/BANKAKARTI'
            else:
                pm_code = 'DIGER'

            if provider:
                ecom_data.append(('INT_PAYMENT_AGENT_NAME', provider.name))
            ecom_data.extend([
                ('INT_PAYMENT_METHOD', pm_code),
                ('INT_PAYMENTDATE', pay.create_date.strftime('%d.%m.%Y')),
            ])

        return ecom_data, ecom_errors

    @api.model
    def _l10n_tr_add_billing_reference_node(self, document_node, vals):
        invoice = vals['invoice']
        if not invoice.reversed_entry_id and not invoice.ref:
            raise UserError(
                self.env._(
                    "The credit note must be linked to the original invoice, or include the invoice reference in the reference field."
                )
            )
        _, parts = invoice._get_sequence_format_param(invoice.reversed_entry_id.name or invoice.ref)
        prefix, year, number = parts['prefix1'][:3], parts['year'], str(parts['seq']).zfill(9)
        reverese_entry_id = f"{prefix.upper()}{year}{number}"
        document_node['cac:BillingReference'] = {
            "cac:InvoiceDocumentReference": {
                'cbc:ID': {'_text': reverese_entry_id},
                'cbc:IssueDate': {'_text': invoice.reversed_entry_id.invoice_date or invoice.l10n_tr_original_invoice_date},
                'cbc:DocumentTypeCode': {'_text': "İADE"},
                'cbc:DocumentDescription': {'_text': "İade Edilen Fatura"},
            },
        }

    @api.model
    def _l10n_tr_get_amount_integer_partn_text_note(self, amount, currency):
        amount_integer_part, amount_decimal_part = divmod(abs(amount), 1)
        amount_decimal_part = round(amount_decimal_part * 100)

        text_i = num2words(amount_integer_part, lang="tr") or 'Sifir'
        text_d = num2words(amount_decimal_part, lang="tr") or 'Sifir'
        return f'YALNIZ : {text_i} {currency.name} {text_d} {currency.with_context(lang="tr_TR").currency_subunit_label}'.upper()

    def _add_invoice_accounting_customer_party_nodes(self, document_node, vals):
        """Extend invoice accounting customer party nodes for TR e-Invoicing.

        For export invoice, the AccountingCustomerParty is set to the static
        Turkish Ministry of Customs and Trade node.

        :param document_node: dict representing the invoice XML structure to modify.
        :param vals: dict containing invoice-related values, including 'invoice'.
        """
        super()._add_invoice_accounting_customer_party_nodes(document_node, vals)
        if vals['invoice'].l10n_tr_is_export_invoice:
            document_node['cac:AccountingCustomerParty'] = {'cac:Party': self._get_ministry_party_node()}

    @api.model
    def _add_invoice_buyer_customer_party_nodes(self, document_node, vals):
        """Adds BuyerCustomerParty node for TR e-Invoicing.

        For export invoices, a buyer party node is created based on the customer,
        and the PartyIdentification values are updated to indicate an export customer.

        For public sector invoices, a buyer party node is created based on the public sector partner.

        :param document_node: dict representing the invoice XML structure to modify.
        :param vals: dict containing invoice-related values, including 'invoice'.
        """
        buyer_party_node = False
        if vals['invoice'].l10n_tr_is_export_invoice:
            buyer_party_node = self._get_party_node({**vals, 'partner': vals['customer'], 'role': 'buyer'})
            buyer_party_node['cac:PartyIdentification'] = [{'cbc:ID': {
                '_text': 'EXPORT',
                'schemeID': 'PARTYTYPE',
                },
            }]

        elif vals['invoice'].l10n_tr_gib_invoice_scenario == 'KAMU' and vals['invoice'].l10n_tr_public_spending_unit_id:
            buyer_party_node = self._get_party_node({**vals, 'partner': vals['invoice'].l10n_tr_public_spending_unit_id, 'role': 'buyer'})

        document_node['cac:BuyerCustomerParty'] = {'cac:Party': buyer_party_node} if buyer_party_node else None

    def _add_invoice_delivery_nodes(self, document_node, vals):
        super()._add_invoice_delivery_nodes(document_node, vals)
        invoice = vals['invoice']
        if 'picking_ids' in invoice._fields and invoice.picking_ids:
            document_node['cac:Delivery']['cbc:ID'] = {'_text': invoice.picking_ids[0].name}
            document_node['cac:Delivery']['cbc:ActualDeliveryDate'] = {'_text': invoice.delivery_date}
        else:
            document_node['cac:Delivery'] = None

    def _l10n_tr_get_currency_conversion_rate(self, invoice):
        """Return the exchange rate: 1 [invoice currency] = X TRY, rounded to 6 decimals."""
        company_currency_to_try_rate = self.env['res.currency']._get_conversion_rate(
            invoice.company_id.currency_id,
            self.env.ref('base.TRY'),
            invoice.company_id,
            invoice.invoice_date
            )

        return float_round(company_currency_to_try_rate / invoice.invoice_currency_rate, 6)

    def _add_invoice_payment_means_nodes(self, document_node, vals):
        # EXTENDS account.edi.xml.ubl_21
        # Credit notes carry no payment means, except KAMU (public) returns: GİB requires them to bear the payee IBAN.
        if vals['document_type'] == 'credit_note' and vals['invoice'].l10n_tr_gib_invoice_scenario != 'KAMU':
            return
        super()._add_invoice_payment_means_nodes(document_node, vals)
        payment_means_node = document_node['cac:PaymentMeans']
        payment_means_node['cbc:InstructionID'] = None
        payment_means_node['cbc:PaymentID'] = None

    def _add_invoice_exchange_rate_nodes(self, document_node, vals):
        invoice = vals['invoice']

        if vals['currency_name'] != 'TRY':
            document_node['cac:PricingExchangeRate'] = {
                'cbc:SourceCurrencyCode': {'_text': vals['currency_name']},
                'cbc:TargetCurrencyCode': {'_text': 'TRY'},
                'cbc:CalculationRate': {'_text': self._l10n_tr_get_currency_conversion_rate(invoice)},
                'cbc:Date': {'_text': invoice.invoice_date},
            }

    def _l10n_tr_get_total_invoice_discount_amount(self, vals):
        invoice = vals['invoice']
        invoice_lines = invoice.invoice_line_ids.filtered(lambda line: line.display_type not in {'line_note', 'line_section'})
        return sum(
            line.currency_id.round(line.price_unit * line.quantity * (line.discount / 100))
            for line in invoice_lines
        )

    def _add_document_allowance_charge_nodes(self, document_node, vals):
        super()._add_document_allowance_charge_nodes(document_node, vals)
        for node in document_node['cac:AllowanceCharge']:
            node['cbc:AllowanceChargeReasonCode'] = None

        total_discount_amount = self._l10n_tr_get_total_invoice_discount_amount(vals)
        if total_discount_amount:
            document_node['cac:AllowanceCharge'].append({
                'cbc:ChargeIndicator': {'_text': 'false'},
                'cbc:AllowanceChargeReason': {'_text': "Discount"},
                'cbc:Amount': {
                    '_text': self.format_float(total_discount_amount, vals['currency_dp']),
                    'currencyID': vals['currency_name'],
                },
            })

    def _add_document_line_tax_total_nodes(self, line_node, vals):
        """Adds tax total nodes to a document line.

        For Turkish withholding invoices TEVKIFAT, this method
        delegates to add_withholding_document_line_tax_total_nodes.
        Otherwise, it falls back to the default behavior.

        :param line_node: XML node representing the invoice line.
        :param vals: Dictionary containing the invoice data.
        :return: Updated XML line node with tax total information.
        """
        if vals['invoice'].l10n_tr_gib_invoice_type == 'TEVKIFAT':
            return self._add_withholding_document_line_tax_total_nodes(line_node, vals)
        if vals['invoice'].l10n_tr_gib_invoice_type == 'TEVKIFATIADE':
            return self._add_withholding_return_document_line_tax_total_nodes(line_node, vals)
        return super()._add_document_line_tax_total_nodes(line_node, vals)

    def _l10n_tr_get_issuer_party_line_codes(self, move_line):
        return {
            'cac:PartyIdentification': [
                {'cbc:ID': {'_text': move_line.l10n_tr_customer_line_code, 'schemeID': 'ALICIDIBSATIRKOD'}},
                {'cbc:ID': {'_text': move_line.l10n_tr_seller_line_code, 'schemeID': 'SATICIDIBSATIRKOD'}},
            ],
            'cac:PostalAddress': {
                'cbc:CitySubdivisionName': {'_text': move_line.move_id.partner_id.city},
                'cbc:CityName': {'_text': move_line.move_id.partner_id.state_id.with_context(lang='tr_TR').name},
                'cac:Country': {
                    'cbc:Name': {'_text': move_line.move_id.partner_id.country_id.with_context(lang='tr_TR').name},
                },
            },
        }

    def _add_invoice_line_delivery_nodes(self, line_node, vals):
        """Add delivery information to an invoice line node for export invoices.

        For export invoice, it builds the cac:Delivery section of the
        UBL TR XML for invoice lines. The delivery node includes
        address, incoterms, shipment, and customs-related details.

        :param line_node: dict representing the invoice line XML structure to update.
        :param vals: dict containing invoice line data.
        """
        move_line = vals['base_line']['record']
        if move_line.move_id.l10n_tr_is_export_invoice:
            line_node['cac:Delivery'] = {
                'cac:DeliveryAddress': {
                    'cbc:StreetName': {'_text': move_line.move_id.partner_id.street},
                    'cbc:CitySubdivisionName': {'_text': move_line.move_id.partner_id.city},
                    'cbc:CityName': {'_text': move_line.move_id.partner_id.state_id.with_context(lang='tr_TR').name},
                    'cbc:PostalZone': {'_text': move_line.move_id.partner_id.zip},
                    'cac:Country': {'cbc:Name': {'_text': move_line.move_id.partner_id.country_id.with_context(lang='tr_TR').name}},
                },
                'cac:DeliveryTerms': {
                    'cbc:ID': {'_text': move_line.move_id.invoice_incoterm_id.code, 'schemeID': 'INCOTERMS'},
                },
                'cac:Shipment': {
                    'cbc:ID': {'_text': 'NO_ID'},
                    'cac:GoodsItem': {'cbc:RequiredCustomsID': {'_text': move_line.l10n_tr_ctsp_number or move_line.product_id.l10n_tr_ctsp_number}},
                    'cac:ShipmentStage': {'cbc:TransportModeCode': {'_text': move_line.move_id.l10n_tr_shipping_type}},
                },
            }

        if move_line.move_id.l10n_tr_exemption_code_id.code == 702:
            line_node['cac:Delivery'] = {
                'cac:Shipment': {
                    'cbc:ID': {'_text': 'NO_ID'},
                    'cac:GoodsItem': {
                        'cbc:RequiredCustomsID': {
                            '_text': move_line.l10n_tr_ctsp_number or move_line.product_id.l10n_tr_ctsp_number,
                        },
                    },
                    'cac:TransportHandlingUnit': {
                        'cac:CustomsDeclaration': {
                            'cbc:ID': {'_text': 'NO_ID'},
                            'cac:IssuerParty': self._l10n_tr_get_issuer_party_line_codes(move_line),
                        },
                    },
                },
            }

    def _add_invoice_tax_total_nodes(self, document_node, vals):
        """Adds tax total nodes to the invoice document.

        For Turkish withholding invoices ('TEVKIFAT'), this method
        delegates to `_add_withholding_document_tax_total_nodes`.
        Otherwise, it uses the default tax total behavior.

        :param document_node: XML node representing the full invoice document.
        :param vals: Dictionary containing the invoice data.
        :return: lxml.etree.Element or similar XML node representing the updated invoice document.

        """
        if vals['invoice'].l10n_tr_gib_invoice_type == 'TEVKIFAT':
            return self._add_withholding_document_tax_total_nodes(document_node, vals)
        if vals['invoice'].l10n_tr_gib_invoice_type == 'TEVKIFATIADE':
            return self._add_withholding_return_document_tax_total_nodes(document_node, vals)
        return super()._add_document_tax_total_nodes(document_node, vals)

    def _add_withholding_document_tax_total_nodes(self, line_node, vals):
        """Extends the aggregation of tax details to include Turkish (TR) withholding-specific amounts
        for an invoice line.

        This method performs the following:
            - Aggregates tax details across all base lines.
            - Adds two fields per grouping key:
                - tr_total_taxed_amount: Total tax amount used in the withholding tax line.
                - tr_total_taxed_residual_amount: Total tax amount after withholding, shown in the tax line.
            - Splits aggregated tax details into normal taxes and withholding taxes.
            - Updates `line_node` with:
                - 'cac:TaxTotal' for normal taxes
                - 'cac:WithholdingTaxTotal' for withholding taxes (if the document is an invoice)

        If there is a 20% tax and 18% is withheld on ₺10:
            - tr_total_taxed_amount = ₺2
            - tr_total_taxed_residual_amount = ₺0.2

        :param line_node: XML node representing the invoice line to be updated.
        :param vals: Dictionary containing invoice data and base lines.
        """
        base_lines_aggregated_tax_details = self.env['account.tax']._aggregate_base_lines_tax_details(vals['base_lines'], self.tax_grouping_function)
        aggregated_tax_details = self.env['account.tax']._aggregate_base_lines_aggregated_values(base_lines_aggregated_tax_details)

        for base_line, aggregated_values in base_lines_aggregated_tax_details:
            for grouping_key in aggregated_values:
                taxes_data = base_line.get('tax_details', {}).get('taxes_data', [])
                rounding = base_line.get('record').currency_id.rounding

                # Sum of positive tax amounts (with rounding check)
                total_taxed_amount = sum(
                    tax_line['tax_amount']
                    for tax_line in taxes_data
                    if float_compare(tax_line['tax_amount'], 0, precision_rounding=rounding) > 0
                )

                # Sum of all tax amounts
                total_residual_amount = sum(tax_line['tax_amount'] for tax_line in taxes_data)

                # Update values_per_grouping_key
                group_vals = aggregated_tax_details[grouping_key]
                group_vals['tr_total_taxed_amount'] = group_vals.get('tr_total_taxed_amount', 0.0) + total_taxed_amount
                group_vals['tr_total_taxed_residual_amount'] = group_vals.get('tr_total_taxed_residual_amount', 0.0) + total_residual_amount

        aggregated_tax_details_by_withholding_tax = {'tax': defaultdict(dict), 'withholding_tax': defaultdict(dict)}

        for grouping_key, values in aggregated_tax_details.items():
            if grouping_key:
                key = 'withholding_tax' if (l10n_tr_tax_withheld := grouping_key['l10n_tr_tax_withheld']) else 'tax'
                aggregated_tax_details_by_withholding_tax[key][l10n_tr_tax_withheld][grouping_key] = values

        line_node['cac:TaxTotal'] = [
            self._get_withholding_tax_total_node({**vals, 'aggregated_tax_details': tax_details, 'role': 'line'})
            for tax_details in aggregated_tax_details_by_withholding_tax['tax'].values()
        ]
        if vals['document_type'] == 'invoice':
            line_node['cac:WithholdingTaxTotal'] = [
                self._get_withholding_tax_total_node({**vals, 'aggregated_tax_details': tax_details, 'role': 'line', 'withholding': True, 'sign': -1})
                for tax_details in aggregated_tax_details_by_withholding_tax['withholding_tax'].values()
            ]

    def _add_withholding_return_document_tax_total_nodes(self, document_node, vals):
        tax_subtotals_per_currency = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: 0)))
        for base_line in vals["base_lines"]:
            line = base_line["record"]
            taxes_data = base_line.get("tax_details", {}).get("taxes_data", [])
            total_taxed_amount = sum(tax_line["tax_amount"] for tax_line in taxes_data)

            percent_return = (
                line.l10n_tr_original_quantity
                and line.quantity * 100 / line.l10n_tr_original_quantity
            ) or 0
            tax_subtotals_per_currency[line.currency_id][percent_return][
                "taxable_amount"
            ] += line.l10n_tr_original_tax_without_withholding
            tax_subtotals_per_currency[line.currency_id][percent_return][
                "tax_amount"
            ] += total_taxed_amount

        tax_totals = []
        for currency_id, subtotal_aggregates in tax_subtotals_per_currency.items():
            currency_name = currency_id.name
            precision = currency_id.decimal_places
            tax_amount = 0
            tax_subtotals = []
            for sequence, (percent_return, subtotal) in enumerate(subtotal_aggregates.items(), start=1):
                tax_amount += subtotal["tax_amount"]
                tax_subtotals.append(
                    {
                        "cbc:TaxableAmount": {
                            "_text": self.format_float(
                                subtotal["taxable_amount"],
                                precision,
                            ),
                            "currencyID": currency_name,
                        },
                        "cbc:TaxAmount": {
                            "_text": self.format_float(
                                subtotal["tax_amount"],
                                precision,
                            ),
                            "currencyID": currency_name,
                        },
                        "cbc:CalculationSequenceNumeric": {
                            "_text": sequence,
                        },
                        "cbc:Percent": {
                            "_text": percent_return,
                        },
                        "cac:TaxCategory": {
                            "cac:TaxScheme": {
                                "cbc:Name": {
                                    "_text": "Gerçek Usulde KDV",
                                },
                                "cbc:TaxTypeCode": {
                                    "_text": "0015",
                                },
                            },
                        },
                    },
                )
            tax_totals.append({
                "cbc:TaxAmount": {
                    '_text': self.format_float(tax_amount, precision),
                    'currencyID': currency_name,
                },
                "cac:TaxSubtotal": tax_subtotals,
            })

        document_node["cac:TaxTotal"] = tax_totals

    def _add_withholding_document_line_tax_total_nodes(self, line_node, vals):
        """Extend aggregation of line tax details to include Turkish (TR) withholding-specific amounts.

        For each tax grouping key, this method adds two fields:
            - tr_total_taxed_amount: The total tax amount applied to the line before withholding.
            - tr_total_taxed_residual_amount: The remaining tax amount after withholding.

        If there is a 20% tax and 18% is withheld on ₺10:
            - tr_total_taxed_amount = ₺2
            - tr_total_taxed_residual_amount = ₺0.2

        :param line_node: The invoice line node containing tax details.
        :param vals: Tax values used to compute withholding amounts.
        """
        encountered_groups = set()
        base_line = vals['base_line']
        tax_details = base_line['tax_details']
        taxes_data = tax_details['taxes_data']
        aggregated_tax_details = self.env['account.tax']._aggregate_base_line_tax_details(base_line, self.tax_grouping_function)

        for tax_data in taxes_data:
            grouping_key = self.tax_grouping_function(base_line, tax_data)
            if isinstance(grouping_key, dict):
                grouping_key = frozendict(grouping_key)
            already_accounted = grouping_key in encountered_groups
            encountered_groups.add(grouping_key)
            if not already_accounted:
                taxes_data = base_line.get('tax_details', {}).get('taxes_data', [])
                rounding = base_line.get('record').currency_id.rounding

                total_taxed_amount = sum(tax_line['tax_amount'] for tax_line in taxes_data if float_compare(tax_line['tax_amount'], 0, precision_rounding=rounding) > 0)
                total_residual_amount = sum(tax_line['tax_amount'] for tax_line in taxes_data)

                group_vals = aggregated_tax_details[grouping_key]
                group_vals['tr_total_taxed_amount'] = group_vals.get('tr_total_taxed_amount', 0.0) + total_taxed_amount
                group_vals['tr_total_taxed_residual_amount'] = group_vals.get('tr_total_taxed_residual_amount', 0.0) + total_residual_amount

        aggregated_tax_details_by_withholding_tax = {'tax': defaultdict(dict), 'withholding_tax': defaultdict(dict)}

        for grouping_key, values in aggregated_tax_details.items():
            if grouping_key:
                key = 'withholding_tax' if (l10n_tr_tax_withheld := grouping_key['l10n_tr_tax_withheld']) else 'tax'
                aggregated_tax_details_by_withholding_tax[key][l10n_tr_tax_withheld][grouping_key] = values

        line_node['cac:TaxTotal'] = [
            self._get_withholding_tax_total_node({**vals, 'aggregated_tax_details': tax_details, 'role': 'line'})
            for tax_details in aggregated_tax_details_by_withholding_tax['tax'].values()
        ]
        if vals['document_type'] == 'invoice':
            line_node['cac:WithholdingTaxTotal'] = [
                self._get_withholding_tax_total_node({**vals, 'aggregated_tax_details': tax_details, 'role': 'line', 'withholding': True, 'sign': -1})
                for tax_details in aggregated_tax_details_by_withholding_tax['withholding_tax'].values()
            ]

    def _add_withholding_return_document_line_tax_total_nodes(self, line_node, vals):
        base_line = vals["base_line"]
        line = base_line["record"]
        currency_name = line.currency_id.name
        precision = line.currency_id.decimal_places
        percent_return = (
            line.l10n_tr_original_quantity
            and line.quantity * 100 / line.l10n_tr_original_quantity
        ) or 0

        taxes_data = base_line.get("tax_details", {}).get("taxes_data", [])
        total_taxed_amount = sum(tax_line["tax_amount"] for tax_line in taxes_data)
        line_node["cac:TaxTotal"] = [
            {
                "cbc:TaxAmount": {
                    "_text": self.format_float(total_taxed_amount, precision),
                    "currencyID": currency_name,
                },
                "cac:TaxSubtotal": {
                    "cbc:TaxableAmount": {
                        "_text": self.format_float(
                            line.l10n_tr_original_tax_without_withholding,
                            precision,
                        ),
                        "currencyID": currency_name,
                    },
                    "cbc:TaxAmount": {
                        "_text": self.format_float(
                            total_taxed_amount,
                            precision,
                        ),
                        "currencyID": currency_name,
                    },
                    "cbc:CalculationSequenceNumeric": {
                        "_text": 1,
                    },
                    "cbc:Percent": {
                        "_text": percent_return,
                    },
                    "cac:TaxCategory": {
                        "cac:TaxScheme": {
                            "cbc:Name": {
                                "_text": "Gerçek Usulde KDV",
                            },
                            "cbc:TaxTypeCode": {
                                "_text": "0015",
                            },
                        },
                    },
                },
            },
        ]

    def _get_address_node(self, vals):
        partner = vals['partner']

        return {
            'cbc:StreetName': {'_text': ' '.join(s for s in [partner.street, partner.street2] if s)},
            'cbc:CitySubdivisionName': {'_text': partner.city},
            'cbc:CityName': {'_text': partner.state_id.name},
            'cbc:PostalZone': {'_text': partner.zip},
            'cac:Country': {
                'cbc:IdentificationCode': {'_text': partner.country_id.code},
                'cbc:Name': {'_text': partner.country_id.with_context(lang='tr_TR').name},
            }
        }

    def _get_invoice_line_node(self, vals):
        """Generate the invoice line XML node dictionary.

        Extends the base line node by adding delivery-specific nodes.
        Uses context to skip TR reason code processing.

        :param vals: dict with invoice line data.
        :return: invoice line node dict ready for XML rendering.
        """
        line_node = super(AccountEdiXmlUblTr, self.with_context(skip_tr_reason_code=True))._get_invoice_line_node(vals)
        self._add_invoice_line_delivery_nodes(line_node, vals)
        return line_node

    def _get_invoice_node(self, vals):
        """Generate and clean the invoice XML node dictionary.

        Extends the base invoice node by adding buyer/customer party nodes
        and removing child nodes not defined in the template while keeping UBL attributes.

        :param vals: dict with invoice data.
        :return: cleaned invoice node dict for XML rendering.
        """
        document_node = super()._get_invoice_node(vals)
        self._add_invoice_buyer_customer_party_nodes(document_node, vals)
        return clean_node_dict(document_node, self._get_document_template({'document_node': document_node, 'document_type': 'invoice'}))

    def _get_document_template(self, vals):
        """Determines the document template to use based on the provided values.

        If the document is a Turkish invoice (CustomizationID 'TR1.2' and document_type 'invoice'),
        it returns the `TrInvoice` template. Otherwise, it falls back to the default implementation.

        :param vals: Dictionary containing document data, including 'document_node' and 'document_type'.
        :return: Document template class to be used for generating the document.
        """
        if vals['document_node']['cbc:CustomizationID']['_text'] == 'TR1.2' and vals['document_type'] in {'invoice', 'credit_note'}:
            return TrInvoice
        return super()._get_document_template(vals)

    def _get_document_nsmap(self, vals):
        res = super()._get_document_nsmap(vals)
        if vals["document_type"] == "credit_note":
            res[None] = "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
        return res

    def _get_tags_for_document_type(self, vals):
        res = super()._get_tags_for_document_type(vals)
        if vals["document_type"] == "credit_note":
            res.update({
                "document_type_code": 'cbc:InvoiceTypeCode',
                "document_line": 'cac:InvoiceLine',
                "line_quantity": 'cbc:InvoicedQuantity',
            })
        return res

    @api.model
    def _get_ministry_party_node(self):
        """Return the fixed ministry (party) information required for TR e-invoicing.

        This method provides identification, address, tax, and naming
        details of the Turkish Ministry of Customs and Trade.

        :return: dict containing ministry party node.
        """
        return {
            'cac:PartyIdentification': {
                'cbc:ID': {
                    '_text': '1460415308',
                    'schemeID': 'VKN',
                },
            },
            'cac:PartyName': {
                'cbc:Name': {'_text': 'Gümrük ve Ticaret Bakanlığı Gümrükler Genel Müdürlüğü- Bilgi İşlem Dairesi Başkanlığı'},
            },
            'cac:PostalAddress': {
                'cbc:CitySubdivisionName': {'_text': 'Ulus'},
                'cbc:CityName': {'_text': 'Ankara'},
                'cac:Country': {'cbc:Name': {'_text': 'Türkiye'}},
            },
            'cac:PartyTaxScheme': {
                'cac:TaxScheme': {'cbc:Name': {'_text': 'Ulus'}},
            },
        }

    def _get_party_node(self, vals):
        partner = vals['partner']
        commercial_partner = partner.commercial_partner_id

        party_node = {
            'cac:PartyIdentification': self._get_party_identification_node_list(partner),
            'cac:PartyName': {
                'cbc:Name': {'_text': partner.display_name}
            },
            'cac:PostalAddress': self._get_address_node(vals),
            'cac:PartyTaxScheme': {
                'cac:TaxScheme': {
                    'cbc:Name': {
                        '_text': partner.l10n_tr_tax_office_id.name,
                    }
                }
            },
            'cac:PartyLegalEntity': {
                'cbc:RegistrationName': {'_text': commercial_partner.name},
                'cbc:CompanyID': {'_text': commercial_partner.vat},
            },
            'cac:Contact': {
                'cbc:ID': {'_text': partner.id},
                'cbc:Name': {'_text': partner.name},
                'cbc:Telephone': {'_text': partner.phone},
                'cbc:ElectronicMail': {'_text': partner.email},
            }
        }
        if not partner.is_company:
            name_parts = partner.name.split(' ', 1)
            party_node['cac:Person'] = {
                'cbc:FirstName': {'_text': name_parts[0]},
                # If no family name is present, use a zero-width space (U+200B) to ensure the XML tag is rendered. This is required by Nilvera.
                'cbc:FamilyName': {'_text': name_parts[1] if len(name_parts) > 1 else '\u200B'},
            }
        return party_node

    def _get_party_identification_node_list(self, partner):
        nodes = [
            {
                'cbc:ID': {
                    '_text': partner.vat,
                    'schemeID': 'VKN' if partner.is_company else 'TCKN',
                },
            },
        ]
        for key, scheme_id in [('TR_MERSIS', 'MERSISNO'), ('TR_TICARET_SICIL', 'TICARETSICILNO'), ('TR_SUBE', 'SUBENO')]:
            if value := partner._get_additional_identifier(key):
                nodes.append({'cbc:ID': {'_text': value, 'schemeID': scheme_id}})
        return nodes

    def _get_tax_category_node(self, vals):
        """Overrides UBL 21 to returns the tax category node for a line or invoice, including TR-specific fields.

        - For lines with Turkish withholding (`l10n_tr_tax_withheld`), returns a minimal
        TaxScheme node with the tax name and type code.
        - For other lines, it extends the default tax category node to include:
            - `cbc:TaxExemptionReasonCode`: The TR tax exemption code.
            - `cbc:TaxExemptionReason`: The localized TR tax exemption name.
        These fields are only added if a TR exemption is set and the context does not skip it.

        :param vals: Dictionary containing: grouping_key & invoice record.
        :return: dict representing the XML structure of the tax category node.
        """
        grouping_key = vals['grouping_key']
        if grouping_key.get('l10n_tr_tax_withheld'):
            return {
                'cac:TaxScheme': {
                    'cbc:Name': {'_text': grouping_key['name']},
                    'cbc:TaxTypeCode': {'_text': grouping_key['tax_type_code']},
                },
            }
        tax_scheme_name = {
            '9015': 'KDV Tevkifatı',
            '1047': 'Damga V.',
        }.get(grouping_key['tax_category_code'], 'Gerçek Usulde KDV')
        tax_category_node = {
            'cac:TaxScheme': {
                'cbc:Name': {'_text': tax_scheme_name},
                'cbc:TaxTypeCode': {'_text': grouping_key['tax_category_code']}
            }
        }
        tax_invoice_exemption = self._l10n_tr_get_exemption_code(vals)
        if self.env.context.get('skip_tr_reason_code') or not tax_invoice_exemption:
            return tax_category_node
        tax_category_node.update({
            'cbc:TaxExemptionReasonCode': {'_text': tax_invoice_exemption.code},
            'cbc:TaxExemptionReason': {'_text': tax_invoice_exemption.with_context(lang='tr_TR').name},
        })
        return tax_category_node

    def _l10n_tr_get_exemption_code(self, vals):
        """Return the tax exemption code to apply at invoice level.

        For SATIŞ invoices, the exemption must come from the grouped line data
        each line can define its own exemption reason. For all other invoice
        types, the exemption set on the invoice is used.

        :param vals: Dict containing the invoice and grouping information.
        :return: The exemption code record to apply.
        """
        invoice = vals["invoice"]
        if invoice.l10n_tr_gib_invoice_type == 'SATIS' and (exemption_reason := vals.get('grouping_key')['tax_exemption_reason']):
            return exemption_reason
        if invoice.l10n_tr_gib_invoice_type in {'TEVKIFAT', 'TEVKIFATIADE'}:
            return self.env['l10n_tr_edi.tax.code']
        return invoice.l10n_tr_exemption_code_id

    def _get_tax_exemption_reason(self, customer, supplier, tax):
        """Determine the exemption reason for the given tax.

        The special export tax 0% VAT must use its dedicated exemption code.
        When this tax is detected, the method returns that predefined exemption
        reason.

        :param customer: Customer partner.
        :param supplier: Supplier partner.
        :param tax: Tax record being exported.
        :return: Dict with the exemption code and record, or the default result.
        """
        if tax == self.env['account.chart.template'].ref('tr_s_0_ex', raise_if_not_found=False) and (exemption_351 := self.env.ref("l10n_tr_edi.tax_code_351", raise_if_not_found=False)):
            return {
                'tax_exemption_reason_code': exemption_351.code,
                'tax_exemption_reason': exemption_351,
            }
        return super()._get_tax_exemption_reason(customer, supplier, tax)

    def _get_tax_subtotal_node(self, vals):
        # EXTENDS account.edi.xml.ubl_21
        tax_subtotal_node = super()._get_tax_subtotal_node(vals)
        tax_subtotal_node['cac:TaxCategory']['cbc:Percent'] = None
        return tax_subtotal_node

    def _get_tax_total_node(self, vals):
        # EXTENDS account.edi.xml.ubl_21
        tax_total_node = super()._get_tax_total_node(vals)
        # super() builds the subtotals without their position
        for sequence, tax_subtotal_node in enumerate(tax_total_node['cac:TaxSubtotal'], start=1):
            tax_subtotal_node['cbc:CalculationSequenceNumeric'] = {'_text': sequence}
        return tax_total_node

    @api.model
    def _get_tr_profile_id(self, invoice):
        """Determine the TR profile ID for the given invoice.

        - If the customer is an e-invoice user and the invoice has a
          l10n_tr_gib_invoice_scenario, return that scenario.
        - If the invoice is marked as an export invoice, return "IHRACAT".
        - Otherwise:
            • Return "TEMELFATURA" if the customer is an e-invoice user.
            • Return "EARSIVFATURA" for e-archive invoices.

        :param invoice: account.move record (the invoice).
        :return: str, TR profile ID to be used in e-invoicing.
        """
        if invoice.l10n_tr_is_export_invoice:
            return 'IHRACAT'
        if (is_einvoice := invoice.l10n_tr_edi_customer_status == 'einvoice') and invoice.l10n_tr_gib_invoice_scenario:
            return invoice.l10n_tr_gib_invoice_scenario
        return 'TEMELFATURA' if is_einvoice else 'EARSIVFATURA'

    @api.model
    def _get_withholding_tax_total_node(self, vals):
        """Build the TaxTotal node for withholding taxes in TR e-Invoicing.

        This method calculates total and subtotal withholding tax amounts.

        :param vals: dict containing tax details, currency info, and related data.
        :return: dict representing the withholding tax total node.
        """
        aggregated_tax_details = vals['aggregated_tax_details']
        currency_suffix = vals['currency_suffix']
        currency_name = vals['currency_name']
        precision = vals['currency_dp']
        sign = vals.get('sign', 1)
        is_withholding = vals.get('withholding')

        def get_tax_amount_total():
            """Compute total tax amount depending on whether it is withholding."""
            if is_withholding:
                return sum(
                    details[f'tax_amount{currency_suffix}']
                    for grouping_key, details in aggregated_tax_details.items()
                    if grouping_key
                )
            return sum(
                values['tr_total_taxed_residual_amount']
                for grouping_key, values in aggregated_tax_details.items()
                if grouping_key
            )

        def get_total_tax_subtotal_amount(details):
            """Compute the total taxable amount depending on whether it is withholding."""
            return details['tr_total_taxed_amount'] if is_withholding else details.get(f'base_amount{currency_suffix}', 0)

        return {
            'cbc:TaxAmount': {
                '_text': self.format_float(sign * get_tax_amount_total(), precision),
                'currencyID': currency_name,
            },
            'cac:TaxSubtotal': [
                {
                    'cbc:TaxableAmount': {
                        '_text': self.format_float(get_total_tax_subtotal_amount(details), precision),
                        'currencyID': currency_name,
                    },
                    'cbc:TaxAmount': {
                        '_text': self.format_float(sign * details[f'tax_amount{currency_suffix}'], precision),
                        'currencyID': currency_name,
                    },
                    'cbc:Percent': {
                        # The percentatge can't be a float as it is expected to return as an integer
                        '_text': grouping_key['percent_withheld'] if is_withholding else grouping_key['amount'],
                    },
                    'cbc:CalculationSequenceNumeric': {'_text': sequence},
                    'cac:TaxCategory': self._get_tax_category_node({**vals, 'grouping_key': grouping_key}),
                }
                for sequence, (grouping_key, details) in enumerate(
                    ((grouping_key, details) for grouping_key, details in aggregated_tax_details.items() if grouping_key),
                    start=1,
                )
            ],
        }

    def _add_invoice_monetary_total_nodes(self, document_node, vals):
        # EXTENDS account.edi.xml.ubl_21
        super()._add_invoice_monetary_total_nodes(document_node, vals)
        invoice = vals['invoice']

        monetary_total_tag = 'cac:LegalMonetaryTotal' if vals['document_type'] in {'invoice', 'credit_note'} else 'cac:RequestedMonetaryTotal'
        monetary_total_node = document_node[monetary_total_tag]

        # allowance_total_amount needs to have a value even if 0.0 otherwise it's blank in the Nilvera PDF.
        total_allowance_amount = self._l10n_tr_get_total_invoice_discount_amount(vals)
        monetary_total_node['cbc:AllowanceTotalAmount'] = {
            '_text': self.format_float(total_allowance_amount, vals['currency_dp']),
            'currencyID': vals['currency_name'],
        }

        # <cbc:PrepaidAmount> tag is not supported by Nilvera. so it is removed and <cbc:PayableAmount> holds the
        # amount_total so that the total invoice amount (in invoice currency) is preserved.
        monetary_total_node['cbc:PrepaidAmount'] = None
        monetary_total_node['cbc:PayableAmount'] = {
            '_text': self.format_float(invoice.amount_total, vals['currency_dp']),
            'currencyID': vals['currency_name'],
        }
        # For invoices registered as Export, the payable amount is set to the total amount
        # without tax, as required by Turkish e-invoicing regulations.
        if invoice.l10n_tr_gib_invoice_type == "IHRACKAYITLI":
            document_node["cac:LegalMonetaryTotal"]["cbc:PayableAmount"]["_text"] = document_node["cac:LegalMonetaryTotal"]["cbc:TaxExclusiveAmount"]["_text"]

    def _add_document_line_allowance_charge_nodes(self, line_node, vals):
        # EXTENDS account.edi.xml.ubl_21
        super()._add_document_line_allowance_charge_nodes(line_node, vals)
        for allowance_charge_node in line_node['cac:AllowanceCharge']:
            allowance_charge_node['cbc:AllowanceChargeReasonCode'] = None
            discount_percentage = vals.get('discount_amount') / vals.get('gross_subtotal') if vals.get('gross_subtotal') else 0
            allowance_charge_node['cbc:MultiplierFactorNumeric'] = {
            '_text': self.format_float(discount_percentage, vals['currency_dp']),
            }

    def _add_document_line_item_nodes(self, line_node, vals):
        super()._add_document_line_item_nodes(line_node, vals)
        if line_node.get('cac:Item', {}).get('cac:StandardItemIdentification'):
            line_node['cac:Item']['cac:StandardItemIdentification'] = None

    def _add_invoice_line_item_nodes(self, line_node, vals):
        # EXTENDS account.edi.xml.ubl_20
        # Without a product, the first line of the label is the item name and the next lines its description.
        super()._add_invoice_line_item_nodes(line_node, vals)
        line = vals['base_line']['record']
        if vals['base_line']['product_id'] or not line or not line.name:
            return
        name, _separator, description = line.name.partition('\n')
        item_node = line_node['cac:Item']
        item_node['cbc:Name']['_text'] = name.strip() or item_node['cbc:Name']['_text']
        item_node['cbc:Description']['_text'] = ' '.join(description.split()) or None

    def _export_invoice_constraints(self, invoice, vals):
        constraints = super()._export_invoice_constraints(invoice, vals)
        if invoice.state == 'draft' and invoice.l10n_tr_is_export_invoice:
            constraints['ubl20_invoice_name_required'] = False
        return constraints

    def _add_document_line_tax_category_nodes(self, line_node, vals):
        # No InvoiceLine/Item/ClassifiedTaxCategory in Turkey
        pass

    def _add_invoice_line_period_nodes(self, line_node, vals):
        # Start and End Dates on Invoice Lines is not allowed in Turkey
        pass

    @api.model
    def tax_grouping_function(self, base_line, tax_data):
        """Build a grouping key for tax aggregation, extended for Turkish (TR) withholding taxes.

        This method extends the default tax grouping logic to include TR-specific
        withholding details. It constructs a grouping key for each tax line and
        appends withholding-related fields when applicable.

        The withholding reason is taken from the invoice itself, and only applies to the
        withheld portion of the VAT, i.e. the taxes reported under the 9015 category.
        For invoices of type TEVKIFAT, the following fields are then added to the
        grouping key:
            - l10n_tr_tax_withheld: The ID of the withholding reason.
            - percent_withheld: The percentage of tax to be withheld (as an integer).
            - name: The localized name of the withholding reason (in Turkish).
            - tax_type_code: The code of the withholding reason.

        :param dict base_line: The base invoice line containing the record and tax details.
        :param dict tax_data: The dictionary containing the tax and its computed values.
        :return: The grouping key dictionary for this tax line, including TR withholding details if applicable.
        """
        invoice = base_line["record"].move_id
        supplier = invoice.company_id.partner_id.commercial_partner_id
        customer = invoice.partner_id
        tax = tax_data["tax"]

        grouping_key = {
            "tax_category_code": self._get_tax_category_code(customer.commercial_partner_id, supplier, tax),
            **self._get_tax_exemption_reason(customer.commercial_partner_id, supplier, tax),
            "amount": tax.amount if tax else 0.0,
            "amount_type": tax.amount_type if tax else "percent",
            "l10n_tr_tax_withheld": False,  # Needed to read back when splitting line into cac:TaxTotal + cac:WithholdingTaxTotal
        }

        withholding_code = invoice.l10n_tr_exemption_code_id
        if invoice.l10n_tr_gib_invoice_type == "TEVKIFAT" and withholding_code and grouping_key["tax_category_code"] == "9015":
            grouping_key.update({
                "l10n_tr_tax_withheld": withholding_code.id,
                "percent_withheld": int(withholding_code.percentage * 100),
                "name": withholding_code.with_context(lang="tr_TR").name,
                "tax_type_code": withholding_code.code,
            })

        return grouping_key

    # -------------------------------------------------------------------------
    # IMPORT
    # -------------------------------------------------------------------------

    def _import_invoice_ubl_cii(self, invoice, file_data, new=False):
        # OVERRIDE account.edi.ubl
        # TODO: port the UBL-TR import to the new UBL import (_ubl_import_invoice). Until then, skip it and keep the
        # legacy import of account.edi.common, which calls the overrides of _import_fill_invoice below.
        return super(AccountEdiUBL, self)._import_invoice_ubl_cii(invoice, file_data, new=new)

    def _import_retrieve_partner_vals(self, tree, role):
        # EXTENDS account.edi.xml.ubl_20
        partner_vals = super()._import_retrieve_partner_vals(tree, role)

        # if parent class didn't find a name the customer is most likely an individual
        first_name = self._find_value(f'.//cac:{role}Party/cac:Party/cac:Person/cbc:FirstName', tree) or ""
        family_name = self._find_value(f'.//cac:{role}Party/cac:Party/cac:Person/cbc:FamilyName', tree) or ""
        partner_vals['name'] = f"{first_name} {family_name}".strip()

        vat = self._find_value(f".//cac:{role}Party/cac:Party/cac:PartyIdentification/cbc:ID[@schemeID='VKN' or @schemeID='TCKN']", tree)
        if vat:
            partner_vals['vat'] = vat

        return partner_vals

    def _import_document_allowance_charges(self, tree, record, tax_type, qty_factor=1):
        # EXTENDS account.edi.xml.ubl_20
        # UBL-TR does not use document-level allowance/charge nodes as global discounts.
        # In practice, the AllowanceCharge found at the document root reflects the sum of
        # line-level discounts, so importing it as a separate global discount would duplicate it.
        return [], []

    def _get_import_document_amount_sign(self, tree):
        # EXTENDS account.edi.xml.ubl_20
        move_type, qty_factor = super()._get_import_document_amount_sign(tree)

        invoice_type_code = tree.findtext('.//{*}InvoiceTypeCode')
        if invoice_type_code in GIB_RETURN_INVOICE_TYPES:
            return 'refund', qty_factor

        return move_type, qty_factor

    def _import_lines(self, record, tree, xpath, document_type=False, tax_type=False, qty_factor=1):
        # EXTENDS account_edi_common
        # In UBL-TR (GİB e-Fatura guide), IADE and TEVKIFATIADE refunds are <Invoice> documents with
        # cac:InvoiceLine lines, see tests/test_files/refund/refund_iade.xml.
        if xpath == './{*}CreditNoteLine' and etree.QName(tree).localname == 'Invoice':
            xpath = './{*}InvoiceLine'
            document_type = {'in_refund': 'in_invoice', 'out_refund': 'out_invoice'}.get(document_type, document_type)
        return super()._import_lines(record, tree, xpath, document_type=document_type, tax_type=tax_type, qty_factor=qty_factor)

    def _retrieve_line_vals(self, record, tree, document_type=False, qty_factor=1):
        # EXTENDS account.edi.common
        # Without a matching product, the label is the item name followed by the item description.
        line_vals = super()._retrieve_line_vals(record, tree, document_type, qty_factor)
        if not line_vals['product_id']:
            item_name = (tree.findtext('./{*}Item/{*}Name') or '').strip()
            description = (tree.findtext('./{*}Item/{*}Description') or '').strip()
            if item_name and description and item_name != description:
                line_vals['name'] = f'{item_name}\n{description}'
        return line_vals

    def _l10n_tr_match_refund_reversed_entry(self, invoice, tree):
        if not invoice.is_refund():
            return

        order_reference = tree.findtext('./{*}OrderReference/{*}ID')
        if not order_reference:
            return

        invoice_type = 'in_invoice' if invoice.move_type == 'in_refund' else 'out_invoice'

        # If more than one move has the same ref, avoid guessing and let the user link it manually.
        original_moves = self.env['account.move'].search([
            ('ref', '=', order_reference),
            ('company_id', '=', invoice.company_id.id),
            ('move_type', '=', invoice_type),
        ], limit=2)

        if len(original_moves) == 1:
            invoice.reversed_entry_id = original_moves.id

    def _import_fill_invoice(self, invoice, tree, qty_factor):
        # EXTENDS account.edi.xml.ubl_20
        logs = super()._import_fill_invoice(invoice, tree, qty_factor)
        note_lines = [
            Command.create({
                'display_type': 'line_note',
                'name': note.text,
            })
            for note in tree.findall('./{*}Note')
            if note.text
        ]

        scenario = self._find_value(".//cbc:ProfileID", tree)
        if scenario not in {key for key, _ in self.env['account.move']._fields['l10n_tr_gib_invoice_scenario'].selection}:
            scenario = False
        invoice_type = self._find_value(".//cbc:InvoiceTypeCode", tree)
        if invoice_type not in {key for key, _ in self.env['account.move']._fields['l10n_tr_gib_invoice_type'].selection}:
            invoice_type = False
        shipping_type = self._find_value(
            "./cac:InvoiceLine/cac:Delivery/cac:Shipment/cac:ShipmentStage/cbc:TransportModeCode", tree,
        )
        if shipping_type not in {key for key, _ in self.env['account.move']._fields['l10n_tr_shipping_type'].selection}:
            shipping_type = False

        uuid = self._find_value('./cbc:UUID', tree)
        invoice.write({
            'l10n_tr_edi_uuid': uuid,
            'l10n_tr_gib_invoice_scenario': scenario,
            'l10n_tr_gib_invoice_type': invoice_type,
            'l10n_tr_is_export_invoice': self._find_value(".//cbc:ProfileID", tree) == 'IHRACAT',
            'l10n_tr_shipping_type': shipping_type,
            # The base import also puts document-level notes in the narration; they are
            # imported as note lines instead, so keep only the PaymentTerms notes.
            'narration': self._import_description(tree, xpaths=['./{*}PaymentTerms/{*}Note']),
            'invoice_line_ids': note_lines,
        })

        exemption_code = self._find_value("./cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:TaxExemptionReasonCode", tree)
        if exemption_code and (invoice.l10n_tr_is_export_invoice or invoice.l10n_tr_gib_invoice_type in {'ISTISNA', 'IHRACKAYITLI'}):
            if code := invoice.l10n_tr_available_exemption_code_ids.filtered(
                lambda tax_code: str(tax_code.code) == exemption_code,
            ):
                invoice.l10n_tr_exemption_code_id = code[:1]
            else:
                logs.append(
                    self.env._(
                        "The GİB exemption reason %s could not be found.",
                        exemption_code,
                    )
                )

        self._l10n_tr_match_refund_reversed_entry(invoice, tree)

        if channel := invoice.env.context.get('l10n_tr_edi_received_document'):
            # Received from the company's provider, so already accepted by the GİB. The channel it came from is
            # its type, whatever the partner's GİB status says.
            invoice._l10n_tr_edi_set_document_state(
                'accepted', invoice.company_id.l10n_tr_edi_provider, document_type=channel,
            )
        elif uuid:
            # Like the documents fetched from a provider, an imported document was already issued: never send it
            # again. No provider holds it.
            invoice._l10n_tr_edi_set_document_state(
                'accepted', False, document_type='earchive' if self._find_value('.//cbc:ProfileID', tree) == 'EARSIVFATURA' else 'einvoice',
            )
        if (
            invoice.l10n_tr_gib_invoice_scenario == 'TICARIFATURA'
            and invoice.move_type in {'in_invoice', 'out_invoice'}
            and invoice.l10n_tr_edi_send_status == 'succeed'
        ):
            try:
                # Don't want to block the import in case status retrieval fails
                invoice.l10n_tr_action_fetch_ticarifatura_response()
            except UserError as e:
                logs.append(self.env._("Failed to fetch TICARIFATURA response: %s", str(e)))

        return logs
