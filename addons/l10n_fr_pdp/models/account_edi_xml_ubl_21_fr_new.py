from odoo import _, api, models
from odoo.tools import html2plaintext
from odoo.tools.misc import NON_BREAKING_SPACE, formatLang

from odoo.addons.account_edi_ubl_cii.models.account_edi_common import EUROPEAN_ECONOMIC_AREA_COUNTRY_CODES, FloatFmt
from odoo.addons.account_edi_ubl_cii.tools.ubl_20_optional_fields import (
    PEPPOL_CREDIT_NOTE_OPTIONAL_FIELDS,
    PEPPOL_CREDIT_NOTE_OPTIONAL_LINE_FIELDS,
    PEPPOL_INVOICE_OPTIONAL_FIELDS,
    PEPPOL_INVOICE_OPTIONAL_LINE_FIELDS,
)

from .account_edi_xml_ubl_21_fr import (
    CPRO_CUSTOMIZATION_ID,
    CPRO_INVOICE_IDENTIFIER,
    PDP_CUSTOMIZATION_ID,
)


class AccountEdiXmlUbl21FrNew(models.AbstractModel):
    _name = "account.edi.xml.ubl_21_fr_new"
    _inherit = "account.edi.ubl_cen_en16931"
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

    def _export_document_node_constraints(self, vals):
        # EXTENDS account.edi.ubl_cen_en16931
        invoice = vals['invoice']
        constraints = super()._export_document_node_constraints(vals)

        for partner_type in ('supplier', 'customer'):
            partner = vals[partner_type]
            commercial_partner = partner.commercial_partner_id
            if commercial_partner.peppol_eas != '0225' or not commercial_partner.peppol_endpoint:
                constraints[f"ubl_21_fr_{partner_type}_pdp_identifier_required"] = self.env._("The following partner's PDP identifier is missing: %s", commercial_partner.display_name)
            id_type, id_value = commercial_partner._l10n_fr_pdp_get_base_identifier()
            if not id_type or not id_value:
                constraints[f"ubl_21_fr_{partner_type}_identifier_required"] = self.env._("The following partner's SIREN or SIRET is missing: %s", commercial_partner.display_name)

        if self._is_document(vals, 'credit_note') and not (invoice.reversed_entry_id.name or invoice.reversed_entry_id.invoice_date):
            constraints["ubl_21_fr_refund_invoice_reference"] = self.env._("You cannot create a Credit Note without an original invoice: %s", vals['invoice'].name)

        customer = vals['customer'].commercial_partner_id
        if self._pdp_is_b2g(customer) and not self._pdp_can_invoice_b2g(customer):
            cpro_module_name = self.env['ir.module.module'].sudo()._get('l10n_fr_facturx_chorus_pro').display_name
            constraints["ubl_21_fr_cpro_module_missing"] = self.env._("This partner is behind Chorus PRO. Please install the module '%s'", cpro_module_name)

        # [BR-FR-CPRO-02]
        document_id = vals['document_node'].get('cbc:ID', {}).get('_text') or ''
        if self._pdp_is_b2g(customer) and len(document_id) > 20:
            constraints["ubl_21_fr_cpro_len_id"] = self.env._("The invoice number must not exceed 20 characters: %s", document_id)

        billing_context = vals['document_node']['cbc:ProfileID']['_text']
        invoice_type_code = (
            vals['document_node']['cbc:InvoiceTypeCode']['_text']
            if self._is_document(vals, 'invoice', 'self_invoice')
            else vals['document_node']['cbc:CreditNoteTypeCode']['_text']
        )
        # [BR-FR-CO-07]-BT-9 Due date, if present, must not be before BT-2
        # Issue date, unless it's a down payment or the billing context is
        # B2/S2/M2 (already paid).
        if (
            invoice.invoice_date_due
            and invoice.invoice_date_due < invoice.invoice_date
            and not invoice._is_downpayment()
            and billing_context not in ('B2', 'S2', 'M2')
            and invoice_type_code not in (386, 500, 503)
        ):
            constraints['ubl_21_fr_due_date_before_issue_date'] = self.env._(
                "The due date (%(due_date)s) cannot be before the issue date (%(issue_date)s).",
                due_date=invoice.invoice_date_due, issue_date=invoice.invoice_date,
            )

        return constraints

    def _fill_document_values(self, vals):
        super()._fill_document_values(vals)
        self._ubl_add_tax_representative_party_node(vals)
        self._pdp_add_optional_nodes(vals)

    def _pdp_add_optional_nodes(self, vals):
        if self._is_document(vals, 'invoice', 'self_invoice'):
            self._ubl_add_optional_field_nodes(vals['document_node'], vals['invoice'], PEPPOL_INVOICE_OPTIONAL_FIELDS)
        elif self._is_document(vals, 'credit_note', 'self_credit_note'):
            self._ubl_add_optional_field_nodes(vals['document_node'], vals['invoice'], PEPPOL_CREDIT_NOTE_OPTIONAL_FIELDS)

    def _ubl_add_invoice_line_node(self, vals):
        # EXTENDS account.edi.ubl
        super()._ubl_add_invoice_line_node(vals)
        self._pdp_add_line_optional_nodes(vals, PEPPOL_INVOICE_OPTIONAL_LINE_FIELDS)

    def _ubl_add_credit_note_line_node(self, vals):
        # EXTENDS account.edi.ubl
        super()._ubl_add_credit_note_line_node(vals)
        self._pdp_add_line_optional_nodes(vals, PEPPOL_CREDIT_NOTE_OPTIONAL_LINE_FIELDS)

    def _pdp_add_line_optional_nodes(self, vals, optional_line_fields):
        record = vals['line_vals']['base_line']['record']
        if not isinstance(record, models.Model) or record._name != 'account.move.line':
            return

        self._ubl_add_optional_field_nodes(vals['line_node'], record, optional_line_fields)

    def _ubl_add_tax_representative_party_node(self, vals):
        # [BR-FR-CO-15] For Single Taxpayer Groups, report the group in cac:TaxRepresentativeParty (BG-11)
        if tax_unit := self._l10n_fr_pdp_get_company_tax_unit(vals['company']):
            vals['document_node']['cac:TaxRepresentativeParty'] = {
                'cac:PartyName': {
                    'cbc:Name': {'_text': tax_unit.name},
                },
                'cac:PostalAddress': self._ubl_get_partner_address_node(
                    vals, tax_unit.main_company_id.partner_id,
                ),
                'cac:PartyTaxScheme': {
                    'cbc:CompanyID': {'_text': tax_unit.vat},
                    'cac:TaxScheme': {'cbc:ID': {'_text': 'VAT'}},
                },
            }

    def _ubl_add_customization_id_node(self, vals):
        # EXTENDS account.edi.ubl
        super()._ubl_add_customization_id_node(vals)

        customer = vals['customer'].commercial_partner_id
        b2g = self._pdp_needs_b2g_fields(customer)

        vals['document_node']['cbc:CustomizationID'] = {'_text': CPRO_CUSTOMIZATION_ID if b2g else PDP_CUSTOMIZATION_ID}

    def _ubl_add_profile_id_node(self, vals):
        # EXTENDS account.edi.ubl
        super()._ubl_add_profile_id_node(vals)

        vals['document_node']['cbc:ProfileID'] = {'_text': self._l10n_fr_pdp_get_profile_id(vals)}

    def _ubl_add_tax_currency_code_node(self, vals):
        # EXTENDS account.edi.ubl
        super()._ubl_add_tax_currency_code_node(vals)
        self._ubl_add_tax_currency_code_node_company_currency_if_foreign_currency(vals)

    def _ubl_tax_totals_node_grouping_key(self, base_line, tax_data, vals, currency):
        # EXTENDS account.edi.ubl
        tax_total_keys = super()._ubl_tax_totals_node_grouping_key(base_line, tax_data, vals, currency)

        if (
            tax_total_keys['tax_total_key']
            and tax_total_keys['tax_total_key']['is_withholding']
        ):
            tax_total_keys['tax_total_key'] = None

        company_currency = vals['company'].currency_id
        if (
            tax_total_keys['tax_subtotal_key']
            and company_currency != vals['currency']
            and tax_total_keys['tax_subtotal_key']['currency'] == company_currency
        ):
            tax_total_keys['tax_subtotal_key'] = None

        return tax_total_keys

    def _ubl_get_tax_subtotal_node(self, vals, tax_subtotal):
        # EXTENDS account.edi.ubl
        # This override is a fix for the taxes engine.
        # Currently the taxes computation is not perfect for UBL and then,
        # produce discrepancies between the tax's base amount and the sum of base amount of lines.
        node = super()._ubl_get_tax_subtotal_node(vals, tax_subtotal)

        # [BR-S-08]/[BR-E-08]/[BR-Z-08]/... cac:TaxSubtotal -> cbc:TaxableAmount should be
        # computed based on the cbc:LineExtensionAmount of each line linked to the tax.
        # This applies to all tax category codes (S, E, Z, AE, etc.) as each has a
        # corresponding BR-*-08 schematron rule requiring this consistency.
        currency = tax_subtotal['currency']
        corresponding_line_node_amounts = [
            line_node['cbc:LineExtensionAmount']['_text']
            for tax_category_node in node['cac:TaxCategory']
            for line_key in ('cac:InvoiceLine', 'cac:CreditNoteLine')
            for line_node in vals['document_node'].get(line_key, [])
            for line_node_tax_category_node in line_node['cac:Item']['cac:ClassifiedTaxCategory']
            if (
                line_node_tax_category_node['cbc:ID']['_text'] == tax_category_node['cbc:ID']['_text']
                and line_node_tax_category_node['cbc:Percent']['_text'] == tax_category_node['cbc:Percent']['_text']
                and line_node_tax_category_node['_currency'] == tax_category_node['_currency']
            )
        ] + [
            -allowance_node['cbc:Amount']['_text']
            for tax_category_node in node['cac:TaxCategory']
            for allowance_node in vals['document_node']['cac:AllowanceCharge']
            if allowance_node['cbc:ChargeIndicator']['_text'] == 'false'
            for allowance_node_tax_category_node in allowance_node['cac:TaxCategory']
            if (
                allowance_node_tax_category_node['cbc:ID']['_text'] == tax_category_node['cbc:ID']['_text']
                and allowance_node_tax_category_node['cbc:Percent']['_text'] == tax_category_node['cbc:Percent']['_text']
                and allowance_node_tax_category_node['_currency'] == tax_category_node['_currency']
            )
        ] + [
            allowance_node['cbc:Amount']['_text']
            for tax_category_node in node['cac:TaxCategory']
            for allowance_node in vals['document_node']['cac:AllowanceCharge']
            if allowance_node['cbc:ChargeIndicator']['_text'] == 'true'
            for allowance_node_tax_category_node in allowance_node['cac:TaxCategory']
            if (
                allowance_node_tax_category_node['cbc:ID']['_text'] == tax_category_node['cbc:ID']['_text']
                and allowance_node_tax_category_node['cbc:Percent']['_text'] == tax_category_node['cbc:Percent']['_text']
                and allowance_node_tax_category_node['_currency'] == tax_category_node['_currency']
            )
        ]
        if corresponding_line_node_amounts:
            node['cbc:TaxableAmount'] = {
                '_text': FloatFmt(sum(corresponding_line_node_amounts), min_dp=currency.decimal_places),
                'currencyID': currency.name,
            }

        return node

    def _ubl_add_legal_monetary_total_payable_rounding_amount_node(self, vals):
        # EXTENDS account.edi.ubl
        super()._ubl_add_legal_monetary_total_payable_rounding_amount_node(vals)
        currency = vals['currency']
        node = vals['legal_monetary_total_node']

        if self._is_document(vals, 'invoice', 'credit_note', 'self_invoice', 'self_credit_note'):
            tax_withholding_amount = vals['_ubl_values']['tax_withholding_amount']

            # cac:WithholdingTaxTotal is not allowed: the withholding tax amount ends up in PayableRoundingAmount (as an unaccounted tax difference)
            # Move it to PrepaidAmount instead.
            if tax_withholding_amount:
                payable_rounding_amount_node = node['cbc:PayableRoundingAmount']
                payable_rounding_amount = (payable_rounding_amount_node['_text'] or 0.0) + tax_withholding_amount
                if currency.is_zero(payable_rounding_amount):
                    payable_rounding_amount_node['_text'] = None
                    payable_rounding_amount_node['currencyID'] = None
                else:
                    payable_rounding_amount_node['_text'] = FloatFmt(payable_rounding_amount, min_dp=currency.decimal_places)
                    payable_rounding_amount_node['currencyID'] = currency.name

    def _ubl_add_legal_monetary_total_prepaid_payable_amount_node(self, vals, in_foreign_currency=True):
        # EXTENDS account.edi.ubl
        super()._ubl_add_legal_monetary_total_prepaid_payable_amount_node(vals, in_foreign_currency=in_foreign_currency)
        currency = vals['currency_id'] if in_foreign_currency else vals['company_currency']
        node = vals['legal_monetary_total_node']

        if self._is_document(vals, 'invoice', 'credit_note', 'self_invoice', 'self_credit_note'):
            node['cbc:PrepaidAmount']['_text'] = FloatFmt(
                node['cbc:PrepaidAmount']['_text'] + vals['_ubl_values']['tax_withholding_amount'],
                min_dp=currency.decimal_places,
            )

    def _ubl_add_billing_reference_nodes(self, vals):
        # EXTENDS account.edi.ubl
        super()._ubl_add_billing_reference_nodes(vals)

        invoice = vals['invoice']
        document_node = vals['document_node']

        # Règles de gestion G1.52
        if self._is_document(vals, 'credit_note'):
            vals['document_node']['cac:BillingReference'] = {
                'cac:InvoiceDocumentReference': {
                    'cbc:ID': {'_text': invoice.reversed_entry_id.name},
                    'cbc:IssueDate': {'_text': invoice.reversed_entry_id.invoice_date},
                },
            }

        # Profile ID X4 - Final invoice with downpayments
        profile_id = self._l10n_fr_pdp_get_profile_id(vals)
        if profile_id in ('B4', 'S4', 'M4'):
            downpayment_moves = invoice.invoice_line_ids._get_downpayment_lines().move_id.filtered(lambda m: m != invoice)
            document_node['cac:BillingReference'] = []
            for downpayment_move in downpayment_moves:
                document_node['cac:BillingReference'].append({
                    'cac:InvoiceDocumentReference': {
                        'cbc:ID': {'_text': downpayment_move.name},
                        'cbc:IssueDate': {'_text': downpayment_move.invoice_date},
                        'cbc:DocumentTypeCode': {'_text': 386 if downpayment_move.move_type == 'out_invoice' else 503},  # downpayment invoice or downpayment credit note
                    },
                })

    def _ubl_get_note_nodes(self, vals):
        # EXTENDS account.edi.cen_en16931
        notes = super()._ubl_get_note_nodes(vals)

        if self._is_document(vals, 'invoice', 'self_invoice', 'credit_note', 'self_credit_note'):
            invoice = vals['invoice']
            self._pdp_add_withholding_tax_note(vals, notes)

            terms_and_condition = html2plaintext(invoice.narration) if invoice.narration else None
            if terms_and_condition:
                notes.append({'_text': terms_and_condition})

            # [BR-FR-05] Add mandatory notes with defaults if not already present
            for code, default_content in self._get_default_notes(vals).items():
                notes.append({
                    '_text': f"#{code}#{default_content}",
                })

            if self._pdp_needs_b2g_fields(vals['customer']):
                notes.append({'_text': '#ADN#B2G'})

        return notes

    def _pdp_add_withholding_tax_note(self, vals, notes):
        # Withholding tax amounts are not allowed.
        # It should be reported as a PrepaidAmount with an explanatory note.
        AccountTax = self.env['account.tax']
        currency = vals['currency']
        base_lines_aggregated_values = AccountTax._aggregate_base_lines_tax_details(
            vals['base_lines'],
            lambda base_line, tax_data: self._ubl_default_payable_amount_tax_withholding_grouping_key(base_line, tax_data, vals, currency),
        )
        values_per_grouping_key = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_values)
        tax_withholding_amount = -sum(
            values['tax_amount_currency']
            for grouping_key, values in values_per_grouping_key.items()
            if grouping_key
        )
        vals['_ubl_values']['tax_withholding_amount'] = tax_withholding_amount
        if not currency.is_zero(tax_withholding_amount):
            notes.append({'_text': self.env._(
                "The prepaid amount of %s corresponds to the withholding tax applied.",
                formatLang(self.env, tax_withholding_amount, currency_obj=currency).replace(NON_BREAKING_SPACE, ''),
            )})

    def _ubl_get_delivery_node_from_delivery_address(self, vals):
        # EXTENDS account.edi.ubl
        # Intracom delivery inside the European area: [BR-IC-11] requires an actual delivery date
        # or invoicing period when the VAT category is intra-community.
        node = super()._ubl_get_delivery_node_from_delivery_address(vals)

        if self._is_document(vals, 'invoice', 'self_invoice', 'credit_note', 'self_credit_note'):
            invoice = vals['invoice']
            customer = vals['customer']
            supplier = vals['supplier']
            if (
                customer.country_id.code in EUROPEAN_ECONOMIC_AREA_COUNTRY_CODES
                and supplier.country_id.code in EUROPEAN_ECONOMIC_AREA_COUNTRY_CODES
                and supplier.country_id != customer.country_id
            ):
                node['cbc:ActualDeliveryDate']['_text'] = invoice.invoice_date

        return node

    def _ubl_add_due_date_node(self, vals):
        # EXTENDS account.edi.ubl
        super()._ubl_add_due_date_node(vals)

        # [BR-FR-CO-09/BT-23] : Si le cadre de facturation (BT-23) est B2, S2 ou M2, alors la date d'échéance (BT-9) doit être renseignée et correspondre à la date de paiement.
        # For credit notes, this is handled in `_add_invoice_payment_means_nodes` instead, as `cac:PaymentMeans` is
        # not populated yet at this point.
        invoice = vals['invoice']
        if (
            self._l10n_fr_pdp_get_profile_id(vals) in ('B2', 'S2', 'M2')
            and not self._is_document(vals, 'credit_note')
        ):
            vals['document_node']['cbc:DueDate'] = {'_text': invoice._pdp_get_payment_date() or invoice.invoice_date}

    def _ubl_add_buyer_reference_node(self, vals):
        # EXTENDS account.edi.ubl
        super()._ubl_add_buyer_reference_node(vals)

        customer = vals['customer']
        invoice = vals['invoice']
        if (
            self._pdp_needs_b2g_fields(customer.commercial_partner_id)
            and invoice.buyer_reference
        ):
            buyer_reference = invoice.buyer_reference
        else:
            buyer_reference = customer.ref or customer.commercial_partner_id.ref

        if buyer_reference:
            vals['document_node']['cbc:BuyerReference'] = {'_text': buyer_reference}

    def _ubl_add_order_reference_node(self, vals):
        # EXTENDS account.edi.ubl
        super()._ubl_add_order_reference_node(vals)

        customer = vals['customer'].commercial_partner_id
        invoice = vals['invoice']
        if not self._pdp_needs_b2g_fields(customer):
            return

        if invoice.purchase_order_reference:
            vals['document_node']['cac:OrderReference'] = {
                'cbc:ID': {'_text': invoice.purchase_order_reference},
            }

    def _ubl_get_payment_means_payee_financial_account_institution_branch_node_from_partner_bank(self, vals, partner_bank):
        # EXTENDS account.edi.ubl
        node = super()._ubl_get_payment_means_payee_financial_account_institution_branch_node_from_partner_bank(vals, partner_bank)
        if node:
            node['cbc:ID']['schemeID'] = None
            node['cac:FinancialInstitution'] = None
        return node

    def _ubl_add_payment_means_nodes_all_invoices(self, vals):
        invoice = vals['invoice']
        nodes = vals['document_node']['cac:PaymentMeans']

        if invoice.move_type == 'out_invoice':
            if invoice.partner_bank_id:
                payment_means_code, payment_means_name = 30, 'credit transfer'
            else:
                payment_means_code, payment_means_name = 'ZZZ', 'mutually defined'
        else:
            payment_means_code, payment_means_name = 57, 'standing agreement'

        partner_bank = invoice.partner_bank_id
        payment_means_node = {
            'cbc:PaymentMeansCode': {
                '_text': payment_means_code,
                'name': payment_means_name,
            },
            'cbc:PaymentID': {'_text': invoice.payment_reference or invoice.name},
        }

        if partner_bank:
            payment_means_node['cac:PayeeFinancialAccount'] = self._ubl_get_payment_means_payee_financial_account_node_from_partner_bank(vals, partner_bank)
        else:
            payment_means_node['cac:PayeeFinancialAccount'] = None

        nodes.append(payment_means_node)

    def _ubl_add_payment_means_nodes(self, vals):
        # EXTENDS account.edi.ubl
        super()._ubl_add_payment_means_nodes(vals)

        if self._is_document(vals, 'invoice', 'credit_note', 'self_invoice', 'self_credit_note'):
            self._ubl_add_payment_means_nodes_all_invoices(vals)

        if not self._is_document(vals, 'credit_note', 'self_credit_note'):
            return

        profile_id = self._l10n_fr_pdp_get_profile_id(vals)
        # [BR-FR-CO-09/BT-23] : Si le cadre de facturation (BT-23) est B2, S2 ou M2, alors la date d'échéance (BT-9) doit être renseignée et correspondre à la date de paiement.
        if profile_id in ('B2', 'S2', 'M2'):
            invoice = vals['invoice']
            payment_due_date = invoice._pdp_get_payment_date() or invoice.invoice_date
            for node in vals['document_node']['cac:PaymentMeans']:
                node['cbc:PaymentDueDate'] = {'_text': payment_due_date}

    def _ubl_add_invoice_type_code_node(self, vals):
        # Override account_edi_ubl: [BR-FR-04] Downpayment code for invoice is 386
        invoice = vals['invoice']
        vals['document_node']['cbc:InvoiceTypeCode'] = {'_text': None}
        if self._is_document(vals, 'invoice') and invoice._is_downpayment():
            vals['document_node']['cbc:InvoiceTypeCode']['_text'] = 386
        else:
            super()._ubl_add_invoice_type_code_node(vals)

    def _ubl_add_credit_note_type_code_node(self, vals):
        # Override account_edi_ubl: [BR-FR-04] Downpayment code for credit note is 503
        invoice = vals['invoice']
        vals['document_node']['cbc:CreditNoteTypeCode'] = {'_text': None}
        if self._is_document(vals, 'credit_note') and invoice._is_downpayment():
            vals['document_node']['cbc:CreditNoteTypeCode']['_text'] = 503
        else:
            super()._ubl_add_credit_note_type_code_node(vals)

    def _ubl_get_partner_address_node(self, vals, partner):
        # EXTENDS account.edi.ubl
        node = super()._ubl_get_partner_address_node(vals, partner)
        node['cac:Country']['cbc:Name'] = None
        return node

    def _ubl_add_party_tax_scheme_nodes(self, vals):
        # EXTENDS account.edi.ubl
        super()._ubl_add_party_tax_scheme_nodes(vals)
        if not self._need_party_tax_scheme_nodes(vals):
            return
        self._ubl_add_party_tax_scheme_nodes_vat_gst(vals)

        partner = vals['party_vals']['partner']
        commercial_partner = partner.commercial_partner_id
        nodes = vals['party_node']['cac:PartyTaxScheme']
        if not nodes and commercial_partner.peppol_endpoint and commercial_partner.peppol_eas:
            # Fallback: TaxScheme based on partner's EAS/Endpoint (removed with multi-id)
            nodes.append({
                'cbc:CompanyID': {'_text': commercial_partner.peppol_endpoint},
                'cac:TaxScheme': {
                    'cbc:ID': {'_text': commercial_partner.peppol_eas},
                },
            })

    def _ubl_add_party_identification_nodes(self, vals):
        # EXTENDS account.edi.ubl
        super()._ubl_add_party_identification_nodes(vals)
        partner = vals['party_vals']['partner']
        commercial_partner = partner.commercial_partner_id

        id_type, party_id = commercial_partner._l10n_fr_pdp_get_base_identifier()
        if id_type == 'siret':
            party_id_scheme = "0009"
        else:  # id_type == 'siren'
            party_id_scheme = "0002"
        # [UBL-SR-16] Buyer identifier shall occur maximum once
        vals['party_node']['cac:PartyIdentification'] = [{
            'cbc:ID': {'_text': party_id, 'schemeID': party_id_scheme},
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
        # EXTENDS account.edi.ubl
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
        # EXTENDS account.edi.xml.ubl
        super()._ubl_add_accounting_supplier_party_tax_scheme_nodes(vals)
        partner = vals['party_vals']['partner']
        commercial_partner = partner.commercial_partner_id

        if (not commercial_partner.vat or commercial_partner.vat == '/') and commercial_partner.siret:
            vals['party_node']['cac:PartyTaxScheme'] = [{
                'cbc:CompanyID': {'_text': commercial_partner.siret},
                'cac:TaxScheme': {
                    'cbc:ID': {'_text': 'TAX'},
                },
            }]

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
            },
        }

    def _ubl_add_line_allowance_charge_nodes(self, vals):
        # EXTENDS account.edi.ubl
        super()._ubl_add_line_allowance_charge_nodes(vals)

        # Discount.
        self._ubl_add_line_allowance_charge_nodes_for_discount(vals)

        # Recycling contribution taxes.
        self._ubl_add_line_allowance_charge_nodes_for_recycling_contribution_taxes(vals)

        # Excise taxes.
        self._ubl_add_line_allowance_charge_nodes_for_excise_taxes(vals)

    # -------------------------------------------------------------------------
    # IMPORT
    # -------------------------------------------------------------------------

    def _import_invoice_ubl_cii(self, invoice, file_data, new=False):
        # EXTENDS account.edi.common
        return self._ubl_import_invoice(invoice, file_data, new=new)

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
        partner_create_values = super()._import_prepare_missing_customer_create_values(collected_values)
        customer_values = collected_values['customer_values']

        # Use the document's EndpointID as a fallback.
        if (peppol_eas := customer_values.get('peppol_eas')) and (peppol_endpoint := customer_values.get('peppol_endpoint')):
            partner_create_values['peppol_eas'] = peppol_eas
            partner_create_values['peppol_endpoint'] = peppol_endpoint

        # Create the partner with the sender identifier of the envelope, so that responses can be sent back.
        if (sender_eas := customer_values.get('sender_eas')) and (sender_endpoint := customer_values.get('sender_endpoint')):
            partner_create_values['peppol_eas'] = sender_eas
            partner_create_values['peppol_endpoint'] = sender_endpoint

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
                downpayments = self.env['account.move'].search([('payment_reference', 'in', [downpayment.text for downpayment in downpayments_names])])

                downpayment_lines = self.env['account.move.line']
                for downpayment in downpayments:
                    downpayment_lines |= downpayment.invoice_line_ids.copy({'quantity': -1 if downpayment.move_type == 'in_invoice' else 1})
                collected_values['downpayment_lines'] = downpayment_lines

                # logging
                formatted_amount = formatLang(self.env, prepaid_amount, currency_obj=currency)
                collected_values['logs'].append(_("A downpayment of %s was detected.", formatted_amount))
                for downpayment_name in downpayments_names:
                    if downpayment_name.text not in downpayments.mapped('payment_reference'):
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
