from odoo import _, api, models
from odoo.tools.misc import formatLang

from odoo.addons.account_edi_ubl_cii.models.account_edi_common import FloatFmt
from odoo.addons.account_edi_ubl_cii.tools.partner_identifiers import ISO_6523_ICD_CODELIST

PDP_CUSTOMIZATION_ID = 'urn:cen.eu:en16931:2017#conformant#urn.cpro.gouv.fr:1p0:extended-ctc-fr'  # Not accepted by SuperPDP due to missing validator

CPRO_CUSTOMIZATION_ID = 'urn:cen.eu:en16931:2017#conformant#urn.cpro.gouv.fr:1p0:extended-ctc-fr'
EN16931_CUSTOMIZATION_ID = 'urn:cen.eu:en16931:2017'
CPRO_INVOICE_IDENTIFIER = f'busdox-docid-qns::urn:oasis:names:specification:ubl:schema:xsd:Invoice-2::Invoice##{CPRO_CUSTOMIZATION_ID}::2.1'

PAID_STATES = frozenset({'in_payment', 'paid'})


class AccountEdiXmlUbl21Fr(models.AbstractModel):
    _name = "account.edi.xml.ubl_21_fr"
    _inherit = 'account.edi.xml.ubl_bis3'
    _description = "France UBL 2.1 E-Invoicing Format"

    @api.model
    def _pdp_can_invoice_b2g(self, customer):
        # We use fields added in this module for B2G
        return self.env['ir.module.module']._get('l10n_fr_facturx_chorus_pro').state == 'installed'

    @api.model
    def _pdp_is_b2g(self, customer):
        # We put the identifier for chorus pro invoices in `peppol_supported_documents`
        # to mark the partner as B2G / "behind Chorus Pro"
        return CPRO_INVOICE_IDENTIFIER in (customer.commercial_partner_id.peppol_supported_documents or [])

    @api.model
    def _pdp_needs_b2g_fields(self, customer):
        return self._pdp_can_invoice_b2g(customer) and self._pdp_is_b2g(customer)

    # -------------------------------------------------------------------------
    # EXPORT
    # -------------------------------------------------------------------------

    def _get_document_description(self):
        # Override account.edi.common
        return 'LISIBLE'

    def _export_invoice_filename(self, invoice):
        return f"{invoice.name.replace('/', '_')}_ubl_21_fr.xml"

    def _export_invoice_constraints(self, invoice, vals):
        # EXTENDS account.edi.xml.ubl_bis3
        constraints = super()._export_invoice_constraints(invoice, vals)

        for partner_type in ('supplier', 'customer'):
            partner = vals[partner_type]
            commercial_partner = partner.commercial_partner_id
            if commercial_partner.routing_scheme != '0225' or not commercial_partner.routing_endpoint:
                constraints[f"ubl_21_fr_{partner_type}_pdp_identifier_required"] = self.env._("The following partner's French e-invoicing identifier is missing: %s", commercial_partner.display_name)
            identifier_vals = commercial_partner._get_preferred_routing_identifier_vals()
            if not identifier_vals.get('scheme') or not identifier_vals.get('value'):
                constraints[f"ubl_21_fr_{partner_type}_siret_required"] = self.env._("The following partner's SIREN or SIRET is missing: %s", commercial_partner.display_name)

        if vals['document_type'] == 'credit_note' and not (invoice.reversed_entry_id.name or invoice.reversed_entry_id.invoice_date):
            constraints[f"ubl_21_fr_{partner_type}_refund_invoice_reference"] = self.env._("You cannot create a Credit Note without an original invoice: %s", vals['invoice'].name)

        customer = vals['customer'].commercial_partner_id
        if self._pdp_is_b2g(customer) and not self._pdp_can_invoice_b2g(customer):
            cpro_module_name = self.env['ir.module.module'].sudo()._get('l10n_fr_facturx_chorus_pro').display_name
            constraints["ubl_21_fr_cpro_module_missing"] = self.env._("This partner is behind Chorus PRO. Please install the module '%s'", cpro_module_name)
        # [BR-FR-CPRO-02]
        document_id = vals['document_node'].get('cbc:ID', {}).get('_text') or ''
        if self._pdp_is_b2g(customer) and len(document_id) > 20:
            constraints["ubl_21_fr_cpro_len_id"] = self.env._("The invoice number must not exceed 20 characters: %s", document_id)

        if vals.get('payee') and not vals.get('payee_bank'):
            constraints["ubl_21_fr_payee_bank_required"] = self.env._("The following payee has no bank account: %s", vals['payee'].display_name)

        return constraints

    def _get_invoice_node(self, vals):
        document_node = super()._get_invoice_node(vals)
        self._pdp_add_invoice_tax_representative_party_nodes(document_node, vals)
        return document_node

    def _add_invoice_header_nodes(self, document_node, vals):
        # EXTENDS account.edi.xml.ubl_bis3
        customer = vals['customer'].commercial_partner_id
        b2g = self._pdp_needs_b2g_fields(customer)

        invoice = vals['invoice']
        super()._add_invoice_header_nodes(document_node, vals)

        profile_id = self._l10n_fr_pdp_get_profile_id(vals)
        document_node.update({
            'cbc:CustomizationID': {'_text': CPRO_CUSTOMIZATION_ID if b2g else PDP_CUSTOMIZATION_ID},
            'cbc:ProfileID': {'_text': profile_id},
        })

        # [BR-FR-05] Add mandatory notes with defaults if not already present
        # Initialize / Listify 'cbc:Note'
        existing_note = document_node.get('cbc:Note')
        if not existing_note or not isinstance(document_node.get('cbc:Note'), list):
            document_node['cbc:Note'] = [existing_note] if existing_note else []
        # Add default notes
        for code, default_content in self._get_default_notes(vals).items():
            document_node['cbc:Note'].append({
                '_text': f"#{code}#{default_content}",
            })

        if b2g:
            document_node['cbc:Note'].append({
                '_text': "#ADN#B2G",
            })

        # [BR-FR-MAP-18] EN16931 caps the Note (BT-22) to 1024 characters.
        for note in document_node['cbc:Note']:
            if isinstance(note['_text'], str):
                note['_text'] = note['_text'][:1024]

        # Règles de gestion G1.52
        if vals['document_type'] == 'credit_note':
            document_node['cac:BillingReference'] = {
                'cac:InvoiceDocumentReference': {
                    'cbc:ID': {'_text': invoice.reversed_entry_id.name},
                    'cbc:IssueDate': {'_text': invoice.reversed_entry_id.invoice_date},
                }
            }

        # [BR-FR-CO-09/BT-23] : Si le cadre de facturation (BT-23) est B2, S2 ou M2, alors la date d'échéance (BT-9) doit être renseignée et correspondre à la date de paiement.
        # For credit notes, this is handled in `_add_invoice_payment_means_nodes` instead, as `cac:PaymentMeans` is
        # not populated yet at this point.
        if profile_id in ('B2', 'S2', 'M2') and vals['document_type'] != 'credit_note':
            document_node['cbc:DueDate'] = {'_text': invoice._pdp_get_payment_date() or invoice.invoice_date}

        # Profile ID X4 - Final invoice with downpayments
        if profile_id in ('B4', 'S4', 'M4'):
            downpayment_moves = invoice.invoice_line_ids._get_downpayment_lines().move_id.filtered(lambda m: m != invoice)
            document_node['cac:BillingReference'] = []
            for downpayment_move in downpayment_moves:
                document_node['cac:BillingReference'].append({
                    'cac:InvoiceDocumentReference': {
                        'cbc:ID': {'_text': downpayment_move.name},
                        'cbc:IssueDate': {'_text': downpayment_move.invoice_date},
                    },
                })

        # B2G
        if not b2g:
            return

        if invoice.buyer_reference:
            document_node['cbc:BuyerReference'] = {'_text': invoice.buyer_reference}

        if invoice.purchase_order_reference:
            document_node['cac:OrderReference'] = {
                'cbc:ID': {'_text': invoice.purchase_order_reference}
            }

    def _pdp_add_invoice_tax_representative_party_nodes(self, document_node, vals):
        # [BR-FR-CO-15] For Single Taxpayer Groups, report the group in cac:TaxRepresentativeParty (BG-11)
        if tax_unit := self._l10n_fr_pdp_get_company_tax_unit(vals['company']):
            address_node = self._get_address_node({'partner': tax_unit.main_company_id.partner_id})
            # [UBL-CR-323] A UBL invoice should not include the TaxRepresentativeParty PostalAddress Country Name
            address_node['cac:Country']['cbc:Name'] = None
            document_node['cac:TaxRepresentativeParty'] = {
                'cac:PartyName': {'cbc:Name': {'_text': tax_unit.name}},
                'cac:PostalAddress': address_node,
                'cac:PartyTaxScheme': {
                    'cbc:CompanyID': {'_text': tax_unit.vat},
                    'cac:TaxScheme': {'cbc:ID': {'_text': 'VAT'}},
                },
            }

    def _add_invoice_payment_means_nodes(self, document_node, vals):
        # EXTENDS account.edi.xml.ubl_bis3
        super()._add_invoice_payment_means_nodes(document_node, vals)

        if vals['document_type'] != 'credit_note':
            return

        profile_id = self._l10n_fr_pdp_get_profile_id(vals)
        # [BR-FR-CO-09/BT-23] : Si le cadre de facturation (BT-23) est B2, S2 ou M2, alors la date d'échéance (BT-9) doit être renseignée et correspondre à la date de paiement.
        if profile_id in ('B2', 'S2', 'M2'):
            invoice = vals['invoice']
            payment_due_date = invoice._pdp_get_payment_date() or invoice.invoice_date
            for node in document_node['cac:PaymentMeans']:
                node['cbc:PaymentDueDate'] = {'_text': payment_due_date}

    def _ubl_add_invoice_type_code_node(self, vals):
        # Override account_edi_ubl: [BR-FR-04] Downpayment code for invoice is 386
        super()._ubl_add_invoice_type_code_node(vals)
        code = vals['document_node']['cbc:InvoiceTypeCode']['_text']
        invoice = vals['invoice']
        if self._is_document(vals, 'invoice'):
            if invoice._is_downpayment():
                code = 386
            elif vals.get('payee_subrogation_note'):
                code = 393
        elif self._is_document(vals, 'self_invoice'):
            if vals.get('payee_subrogation_note'):
                code = 501
        vals['document_node']['cbc:InvoiceTypeCode']['_text'] = code

    def _ubl_add_credit_note_type_code_node(self, vals):
        # Override account_edi_ubl: [BR-FR-04] Downpayment code for credit note is 503
        super()._ubl_add_credit_note_type_code_node(vals)
        code = vals['document_node']['cbc:CreditNoteTypeCode']['_text']
        invoice = vals['invoice']
        if self._is_document(vals, 'credit_note'):
            if invoice._is_downpayment():
                code = 503
            elif vals.get('payee_subrogation_note'):
                code = 396
        elif self._is_document(vals, 'self_credit_note'):
            if vals.get('payee_subrogation_note'):
                code = 502
        vals['document_node']['cbc:CreditNoteTypeCode']['_text'] = code


    def _ubl_add_party_identification_nodes(self, vals):
        super()._ubl_add_party_identification_nodes(vals)
        partner = vals['party_vals']['partner']
        commercial_partner = partner.commercial_partner_id

        if identifier_vals := commercial_partner._get_preferred_legal_entity_identifier_vals():
            # [UBL-SR-16] Buyer identifier shall occur maximum once
            vals['party_node']['cac:PartyIdentification'] = [{
                'cbc:ID': {'_text': identifier_vals['value'], 'schemeID': identifier_vals['scheme']},
            }]

    def _ubl_add_accounting_supplier_party_identification_nodes(self, vals):
        # [CGI art. 256 C] [BR-FR-32] For Single Taxpayer Groups, report the group SIREN (BT-29) with scheme 0231
        super()._ubl_add_accounting_supplier_party_identification_nodes(vals)
        if tax_unit := self._l10n_fr_pdp_get_company_tax_unit(vals['company']):
            vals['party_node']['cac:PartyIdentification'].append({
                'cbc:ID': {
                    '_text': self._l10n_fr_pdp_get_siren_from_vat(tax_unit.vat),
                    'schemeID': '0231',
                },
            })

    def _ubl_add_party_legal_entity_nodes(self, vals):
        # EXTENDS account.edi.xml.ubl_bis3
        super()._ubl_add_party_legal_entity_nodes(vals)
        partner = vals['party_vals']['partner']
        commercial_partner = partner.commercial_partner_id

        vals['party_node']['cac:PartyLegalEntity'] = {
            'cbc:RegistrationName': {'_text': commercial_partner.name},
            'cbc:CompanyID': {
                '_text': commercial_partner._l10n_fr_pdp_get_siren(),
                'schemeID': '0002',
            },
        }

    def _ubl_add_accounting_supplier_party_tax_scheme_nodes(self, vals):
        # EXTENDS account.edi.xml.ubl_bis3
        super()._ubl_add_accounting_supplier_party_tax_scheme_nodes(vals)
        partner = vals['party_vals']['partner']
        commercial_partner = partner.commercial_partner_id
        siret = commercial_partner._get_additional_identifier('FR_SIRET')

        if (not commercial_partner.vat or commercial_partner.vat == '/') and siret:
            vals['party_node']['cac:PartyTaxScheme'] = [{
                'cbc:CompanyID': {'_text': siret},
                'cac:TaxScheme': {
                    'cbc:ID': {'_text': 'TAX'},
                },
            }]

    def _ubl_add_payee_party_identification_nodes(self, vals):
        # OVERRIDE account.edi.ubl
        # BT-60
        partner = vals['party_vals']['partner']
        nodes = vals['party_node']['cac:PartyIdentification'] = []
        metadata = partner._get_all_identifiers_metadata()
        for identifier in ('OTHER', 'FR_SIRET', 'EAN_GLN', 'DUNS'):  # Other first to override if necessary
            if value := partner._get_additional_identifier(identifier):
                nodes.append({
                    'cbc:ID': {
                        '_text': value,
                        'schemeID': metadata[identifier].get('scheme'),
                    },
                })
                break

    def _ubl_add_payee_party_legal_entity_nodes(self, vals):
        # OVERRIDE account.edi.ubl
        # BT-61
        partner = vals['party_vals']['partner']
        commercial_partner = partner.commercial_partner_id

        if siren := commercial_partner._l10n_fr_pdp_get_siren():
            scheme = '0002'
            value = siren
        else:
            identifier = commercial_partner._get_preferred_legal_entity_identifier_vals()
            scheme = identifier.get('scheme')
            value = identifier.get('value')
            if scheme not in ISO_6523_ICD_CODELIST:
                scheme = '0199'
                value = commercial_partner._get_additional_identifier('LEI')

        if value:
            vals['party_node']['cac:PartyLegalEntity'] = {
                'cbc:CompanyID': {
                    '_text': value,
                    'schemeID': scheme,
                },
            }

    def _get_invoice_export_payee_value(self, invoice):
        payee = super()._get_invoice_export_payee_value(invoice)
        if 'x_studio_l10n_fr_payee_id' in self.env['res.partner']._fields:
            payee = invoice.commercial_partner_id.x_studio_l10n_fr_payee_id
        return payee

    def _ubl_add_values_payee(self, vals, payee):
        super()._ubl_add_values_payee(vals, payee)
        if payee:
            vals['payee_bank'] = payee.bank_ids[:1]
            if 'x_studio_l10n_fr_subrogation_note' in payee._fields:
                vals['payee_subrogation_note'] = payee.x_studio_l10n_fr_subrogation_note

    invoice.partner_bank_id = partner_bank_id

    def _ubl_add_line_price_node(self, vals, in_foreign_currency=True):
        # OVERRIDE
        line_node = vals['line_node']
        base_line = vals['line_vals']['base_line']
        suffix = '_currency' if in_foreign_currency else ''
        currency = base_line['currency_id'] if in_foreign_currency else vals['company_currency']
        price_amount = base_line['tax_details'][f'raw_gross_price_unit{suffix}']

        line_node['cac:Price'] = {
            'cbc:PriceAmount': {
                '_text': FloatFmt(price_amount, min_dp=1, max_dp=6),
                'currencyID': currency.name,
            },
            'cac:AllowanceCharge': {
                "cbc:ChargeIndicator": [{
                    "_text": 'false',
                }],
                # Discount amount
                "cbc:Amount": [{
                    "_text": FloatFmt(0, min_dp=1, max_dp=6),
                    "currencyID": currency.name,
                }],
                # Pre-discount amount
                'cbc:BaseAmount': {
                    '_text': FloatFmt(price_amount, min_dp=1, max_dp=6),
                    'currencyID': currency.name,
                },
            }
        }

    def _import_ubl_invoice_add_customer_values(self, collected_values):
        invoice = collected_values['invoice']
        super()._import_ubl_invoice_add_customer_values(collected_values)
        party_tag = "AccountingCustomerParty" if collected_values['odoo_document_type'] == 'sale' else "AccountingSupplierParty"
        collected_values['customer_values']['siret'] = collected_values['tree'].findtext(
            f"./{{*}}{party_tag}/{{*}}Party/{{*}}PartyIdentification/{{*}}ID[@schemeID='0009']"
        )

        # The sender identifier of the envelope is the one to use to send responses back, unlike the endpoint
        # in the document (which may be a SIREN/SIRET). It is used to check the endpoint of the retrieved partner.
        if sender_identifier := collected_values['file_data'].get('peppol_sender_identifier'):
            peppol_eas, _sep, peppol_endpoint = sender_identifier.partition(':')
            if peppol_eas and peppol_endpoint and invoice.peppol_message_uuid:
                collected_values['customer_values'].update({
                    'sender_eas': peppol_eas,
                    'sender_endpoint': peppol_endpoint,
                })

    def _import_prepare_missing_customer_create_values(self, collected_values):
        # EXTENDS account_edi_ubl_cii
        # Create the partner with the sender identifier of the envelope, so that responses can be sent back.
        partner_create_values = super()._import_prepare_missing_customer_create_values(collected_values)
        customer_values = collected_values['customer_values']
        if (sender_eas := customer_values.get('sender_eas')) and (sender_endpoint := customer_values.get('sender_endpoint')):
            partner_create_values['routing_scheme'] = sender_eas
            partner_create_values['routing_endpoint'] = sender_endpoint
        return partner_create_values

    def _import_ubl_retrieve_customer_search_plan(self, collected_values):
        return [
            self.env['res.partner']._import_retrieve_customer_from_siret,
            *super()._import_ubl_retrieve_customer_search_plan(collected_values),
        ]

    def _import_ubl_invoice_add_prepaid_amount(self, collected_values):
        # imported invoice is a final invoice following downpayments.
        # We assume all billing references are references to downpayments.
        invoice = collected_values['invoice']
        currency = collected_values['currency_values']['currency']
        tree = collected_values['tree']
        if tree.findtext('./{*}ProfileID') in ('B4', 'S4', 'M4'):
            prepaid_amount = float(tree.findtext('./{*}LegalMonetaryTotal/{*}PrepaidAmount') or 0)
            collected_values['prepaid_amount'] = prepaid_amount
            if not invoice.currency_id.is_zero(prepaid_amount):
                downpayments_names = tree.findall('./{*}BillingReference/{*}InvoiceDocumentReference/{*}ID')
                # groups downpayments by ref to avoid a downpayment being duplicated in the db being substracted multiple times
                grouped_downpayments = self.env['account.move'].search([('ref', 'in', [downpayment.text for downpayment in downpayments_names])]).grouped('ref')

                downpayment_lines = self.env['account.move.line']
                for downpayments in grouped_downpayments.values():
                    downpayment = downpayments[0]
                    for line in downpayment.invoice_line_ids:
                        downpayment_lines |= line.copy({'quantity': -line.quantity if downpayment.move_type == 'in_invoice' else line.quantity})
                collected_values['downpayment_lines'] = downpayment_lines

                # logging
                formatted_amount = formatLang(self.env, prepaid_amount, currency_obj=currency)
                collected_values['logs'].append(_("A downpayment of %s was detected.", formatted_amount))
                for downpayment_name in downpayments_names:
                    if downpayment_name.text not in grouped_downpayments:
                        collected_values['logs'].append(_("Downpayment %s not found. Imported amounts will probably be incorrect.", downpayment_name.text))
        super()._import_ubl_invoice_add_prepaid_amount(collected_values)

    def _import_ubl_invoice_fix_untaxed_amount(self, collected_values):
        # Downpayments may be reported as a prepaid amount.
        # In this case, the final invoice untaxed amount, tax amount and total amount
        # correspond to the amounts without any downpayments made.
        # We need to add the downpayment lines as negative lines in the final invoice
        # because we already imported and accounted for the downpayments.
        super()._import_ubl_invoice_fix_untaxed_amount(collected_values)
        invoice = collected_values['invoice']
        if downpayment_lines := collected_values.get('downpayment_lines'):
            container = {'records': invoice}
            with (
                invoice._check_balanced(container),
                invoice._disable_discount_precision(),
                invoice._sync_dynamic_lines(container),
            ):
                downpayment_lines.move_id = invoice.id

    def _fix_price_unit_quantity_discount(self, quantity, discount, price_unit, line_extension_amount, currency):
        # EXTENDS account.edi.ubl
        # TODO: Remove this when french enforces stricter rules
        return self._import_fix_line_price_unit_quantity_discount(quantity, discount, price_unit, line_extension_amount, currency)
