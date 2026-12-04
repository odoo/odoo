"""Factur-X / ZUGFeRD: the UN/CEFACT Cross Industry Invoice (CII D16B) of EN 16931.

    FACTURX = CiiFormat(code='facturx', customization_ids={'billing': FACTURX_EXTENDED}, sections={...},
                        rule_packs=(CII_RULES,), readers=CII_READERS, ...)

A CII format is an XmlFormat with the CII namespaces: its sections, rule packs, readers, line sections
and line readers work as the UBL ones do. An invoice and a credit note are both a CrossIndustryInvoice,
told apart by their TypeCode (BT-3).
"""
from types import MappingProxyType

from odoo.tools import formatLang, html2plaintext
from odoo.tools.misc import NON_BREAKING_SPACE

from odoo.addons.account_edi_ubl_cii.models.account_edi_common import FloatFmt
from odoo.addons.account_edi_ubl_cii.tools import CrossIndustryInvoice
from odoo.addons.account_edi_ubl_cii.ubl_format.cii_reading import (
    CII_READERS,
    DEFAULT_CII_DATE_FORMAT,
)
from odoo.addons.account_edi_ubl_cii.ubl_format.core import (
    CREDIT_NOTE,
    INVOICE,
    Preparation,
    RulePack,
    Section,
    XmlFormat,
)

CII_NSMAP = MappingProxyType({
    'ram': "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
    'rsm': "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
    'udt': "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100",
    'qdt': "urn:un:unece:uncefact:data:standard:QualifiedDataType:100",
    'xsi': "http://www.w3.org/2001/XMLSchema-instance",
})

FACTURX_EXTENDED = "urn:cen.eu:en16931:2017#conformant#urn:factur-x.eu:1p0:extended"

# Incomplete, full list on https://service.unece.org/trade/untdid/d16b/tred/tred4461.htm
PAYMENT_MEAN_CODES = {
    'Payment to bank account': 42,
    'SEPA direct debit': 59,
}


class CiiFormat(XmlFormat):
    """ A format writing a CrossIndustryInvoice: the CII namespaces, without default namespace. """

    def nsmap(self, kind):
        return {
            **CII_NSMAP,
            **super().nsmap(kind),
        }


def date_time_node(date):
    """ A udt:DateTimeString in the format 102 (CCYYMMDD). """
    return {
        'udt:DateTimeString': {
            '_text': date.strftime(DEFAULT_CII_DATE_FORMAT),
            'format': "102",
        } if date else None,
    }


def trade_transaction(ctx):
    """ The rsm:SupplyChainTradeTransaction node, where the lines and the header trade nodes go. """
    return ctx.document_node.setdefault('rsm:SupplyChainTradeTransaction', {})


# -------------------------------------------------------------------------
# PREPARATION
# -------------------------------------------------------------------------

class CiiPreparation(Preparation):
    """ The parties, the currency, the base lines (cash rounding and early payment discount apart), the
    invoicing period or the delivery date.
    """

    def prepare(self, builder, invoice):
        invoice = invoice.with_context(lang=invoice.partner_id.lang)
        vals = {'invoice': invoice}
        builder._define_document_type(vals, 'invoice' if invoice.move_type == 'out_invoice' else 'credit_note')
        vals['currency'] = vals['currency_id'] = invoice.currency_id
        vals['company_currency'] = invoice.company_id.currency_id
        vals['supplier'] = invoice.company_id.partner_id
        vals['customer'] = invoice.partner_id
        vals['partner_shipping'] = invoice.partner_shipping_id or invoice.partner_id
        vals['company'] = invoice.company_id

        if invoice.is_purchase_document():
            vals['supplier'], vals['customer'] = vals['customer'], vals['supplier']
            vals['partner_shipping'] = vals['customer'].child_ids.filtered(lambda p: p.type == 'delivery')[:1] or vals['customer']

        vals['base_lines'], vals['tax_lines'] = invoice._get_rounded_base_and_tax_lines()

        builder._turn_price_unit_positive(vals)
        base_lines = vals['base_lines']
        vals['cash_rounding_base_lines'] = [base_line for base_line in base_lines if base_line['special_type'] == 'cash_rounding']
        vals['early_payment_discount_lines'] = [base_line for base_line in base_lines if base_line['special_type'] == 'early_payment']
        vals['base_lines'] = [base_line for base_line in base_lines if base_line['special_type'] not in ('cash_rounding', 'early_payment')]

        # [BR-IC-11] An intra-community supply needs a delivery date (BT-72) or an invoicing period (BG-14).
        # The invoicing period is only exported when every line has a start and an end date: it then goes from the
        # earliest start to the latest end, so that it contains every line period (PEPPOL-EN16931-R110/R111), and
        # the delivery date is not needed. The due date is never used: it is a payment deadline, not a period end.
        line_periods = [(base_line.get('deferred_start_date'), base_line.get('deferred_end_date')) for base_line in vals['base_lines']]
        if line_periods and all(start_date and end_date for start_date, end_date in line_periods):
            start_dates, end_dates = zip(*line_periods)
            vals['billing_start_date'] = min(start_dates)
            vals['billing_end_date'] = max(end_dates)
            vals['delivery_date'] = None
        else:
            vals['billing_start_date'] = vals['billing_end_date'] = None
            vals['delivery_date'] = invoice.delivery_date or invoice.invoice_date

        AccountTax = builder.env['account.tax']
        AccountTax._round_raw_total_excluded(vals['base_lines'], invoice.company_id)
        AccountTax._add_and_round_raw_gross_total_excluded_and_discount(vals['base_lines'], invoice.company_id)
        AccountTax._round_raw_gross_total_excluded_and_discount(vals['base_lines'], invoice.company_id)
        return vals


# -------------------------------------------------------------------------
# POLICIES
# -------------------------------------------------------------------------

class CiiTaxes:
    """ The VAT category of a tax (BT-118, BT-151): read by the notes, the lines and the VAT breakdown. """

    def is_recycling_contribution_tax(self, tax_data):
        return bool(tax_data) and tax_data['tax'].amount_type == 'fixed' and tax_data['tax'].include_base_amount

    def is_excise_tax(self, tax_data):
        return bool(tax_data) and tax_data['tax'].amount_type == 'code' and tax_data['tax'].include_base_amount

    def key(self, ctx, base_line, tax_data, currency):
        """ The tax category of `tax_data` on `base_line`, None when it is not a VAT category: a fixed
        or code tax, a recycling contribution, an excise.
        """
        builder = ctx.builder
        customer = ctx.customer
        supplier = ctx.supplier
        if tax_data and (
            tax_data['tax'].amount_type != 'percent'
            or self.is_recycling_contribution_tax(tax_data)
            or self.is_excise_tax(tax_data)
        ):
            return None
        if tax_data:
            tax = tax_data['tax']
            tax_category_code = builder._get_tax_category_code(customer.commercial_partner_id, supplier, tax)
            if tax_category_code == 'O':
                percent = None
            else:
                percent = tax.amount if not tax.has_negative_factor else 0.0
            return {
                'tax_category_code': tax_category_code,
                **builder.with_context(tax_exemption_reason_invoice=ctx.invoice)._get_tax_exemption_reason(customer.commercial_partner_id, supplier, tax),
                'percent': percent,
                'scheme_id': "VAT",
                'is_withholding': tax.amount < 0.0,
                'currency': currency,
            }
        no_tax = ctx.env['account.tax']
        return {
            'tax_category_code': builder._get_tax_category_code(customer.commercial_partner_id, supplier, no_tax),
            **builder._get_tax_exemption_reason(customer.commercial_partner_id, supplier, no_tax),
            'percent': 0.0,
            'scheme_id': "VAT",
            'is_withholding': False,
            'currency': currency,
        }

    def applicable_trade_tax_key(self, ctx, base_line, tax_data, currency):
        """ The tax category of an ApplicableTradeTax: the withholding taxes are not. """
        key = self.key(ctx, base_line, tax_data, currency)
        if not key or key['is_withholding']:
            return None
        return key


# -------------------------------------------------------------------------
# HEADER
# -------------------------------------------------------------------------

class CiiDocumentContext(Section):
    """ The specification identifier (BT-24). """

    def build(self, ctx):
        node = ctx.document_node.setdefault('rsm:ExchangedDocumentContext', {})
        node['ram:GuidelineSpecifiedDocumentContextParameter'] = {
            'ram:ID': {'_text': ctx.format.customization_id('billing')},
        }


class CiiExchangedDocument(Section):
    """ The invoice number (BT-1), type code (BT-3), issue date (BT-2) and notes (BG-1). """

    def build(self, ctx):
        invoice = ctx.invoice
        ctx.document_node['rsm:ExchangedDocument'] = {
            'ram:ID': {'_text': invoice.name},
            'ram:TypeCode': {'_text': self._type_code(ctx)},
            'ram:IssueDateTime': date_time_node(invoice.invoice_date),
            'ram:IncludedNote': self._note_nodes(ctx),
        }

    def _type_code(self, ctx):
        return str(ctx.kind.type_code)

    def _note_nodes(self, ctx):
        nodes = []
        if note := self._note(ctx):
            # [BR-FR-MAP-18] EN16931 caps the Note (BT-22) to 1024 characters.
            if isinstance(note, str):
                note = note[:1024]
            nodes.append({
                'ram:Content': {'_text': note},
            })
        for code, content in ctx.builder._get_default_notes(ctx.vals).items():
            # [BR-FR-MAP-18] EN16931 caps the Note (BT-22) to 1024 characters.
            if isinstance(content, str):
                content = content[:1024]
            nodes.append({
                'ram:Content': {'_text': content},
                'ram:SubjectCode': {'_text': code},
            })
        return nodes

    def _note(self, ctx):
        """ The withheld amount, then the terms and conditions. """
        AccountTax = ctx.env['account.tax']
        invoice = ctx.invoice
        currency = ctx.vals['currency_id']
        taxes = ctx.section('taxes')
        notes = []

        def grouping_function(base_line, tax_data):
            if not tax_data:
                return None
            tax_grouping_key = taxes.key(ctx, base_line, tax_data, currency)
            if not tax_grouping_key:
                return None
            return tax_grouping_key['is_withholding']

        base_lines_aggregated_values = AccountTax._aggregate_base_lines_tax_details(ctx.vals['base_lines'], grouping_function)
        values_per_grouping_key = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_values)
        tax_withholding_amount = 0.0
        for grouping_key, values in values_per_grouping_key.items():
            if grouping_key:
                tax_withholding_amount -= values['tax_amount_currency']

        if not currency.is_zero(tax_withholding_amount):
            notes.append(ctx.env._(
                "The prepaid amount of %s corresponds to the withholding tax applied.",
                formatLang(ctx.env, tax_withholding_amount, currency_obj=currency).replace(NON_BREAKING_SPACE, ''),
            ))

        if invoice.narration and (terms_and_conditions := html2plaintext(invoice.narration)):
            notes.append(terms_and_conditions)

        return ' '.join(notes) if notes else None


# -------------------------------------------------------------------------
# LINES
# -------------------------------------------------------------------------

class CiiLines(Section):
    """ The lines (BG-25): ram:IncludedSupplyChainTradeLineItem. """
    item_name_max_length = 255

    def build(self, ctx):
        trade_transaction(ctx)['ram:IncludedSupplyChainTradeLineItem'] = [
            ctx.add_line(self._line_node(ctx, base_line, line_idx), base_line, line_idx)
            for line_idx, base_line in enumerate(ctx.vals['base_lines'], start=1)
        ]

    def _line_node(self, ctx, base_line, line_idx):
        return {
            'ram:AssociatedDocumentLineDocument': {
                'ram:LineID': {'_text': line_idx},
            },
            'ram:SpecifiedTradeProduct': self._product_node(ctx, base_line),
            'ram:SpecifiedLineTradeAgreement': {
                'ram:GrossPriceProductTradePrice': self._gross_price_node(ctx, base_line),
                'ram:NetPriceProductTradePrice': self._net_price_node(ctx, base_line),
            },
            'ram:SpecifiedLineTradeDelivery': {
                'ram:BilledQuantity': {
                    'unitCode': base_line['product_uom_id']._get_unece_code(),
                    '_text': base_line['quantity'],
                },
            },
            'ram:SpecifiedLineTradeSettlement': self._settlement_node(ctx, base_line),
        }

    def _product_node(self, ctx, base_line):
        """ The item: its standard identifier (BT-157), seller's identifier (BT-155), name (BT-153) and
        description (BT-154).
        """
        product = base_line['product_id']
        description = base_line['name']
        name = product.name or description
        # [BR-FR-MAP-17] EN16931 caps the Item name (BT-153) to 255 characters.
        if isinstance(name, str):
            name = name[:self.item_name_max_length]
        return {
            'ram:GlobalID': {
                '_text': product.barcode,
                'schemeID': "0160",
            } if product.barcode else None,
            'ram:SellerAssignedID': {'_text': product.default_code} if product.default_code else None,
            'ram:Name': {'_text': name},
            'ram:Description': {
                '_text': description,
            } if product else None,
        }

    def _gross_price_node(self, ctx, base_line):
        """ The item gross price (BT-148) and its discount (BT-147). """
        return {
            'ram:ChargeAmount': {'_text': FloatFmt(base_line['tax_details']['raw_gross_price_unit_currency'], max_dp=2)},
            'ram:AppliedTradeAllowanceCharge': self._price_discount_node(ctx, base_line) if base_line.get('discount') else None,
        }

    def _price_discount_node(self, ctx, base_line):
        discount_percentage = abs(base_line['discount']) / 100.0
        return {
            'ram:ChargeIndicator': {
                'udt:Indicator': {'_text': 'false' if base_line['discount'] > 0 else 'true'},
            },
            'ram:ActualAmount': {
                '_text': FloatFmt(ctx.vals['currency_id'].round(base_line['tax_details']['raw_gross_price_unit_currency'] * discount_percentage), max_dp=2),
            },
        }

    def _net_price_node(self, ctx, base_line):
        """ The item net price (BT-146). """
        return {
            'ram:ChargeAmount': {
                '_text': FloatFmt(base_line['tax_details']['raw_total_excluded_currency'] / (base_line['quantity'] or 1.0), max_dp=2),
            },
        }

    def _settlement_node(self, ctx, base_line):
        allowance_charge_nodes = self._allowance_charge_nodes(ctx, base_line)
        return {
            'ram:ApplicableTradeTax': self._tax_nodes(ctx, base_line),
            'ram:BillingSpecifiedPeriod': {
                'ram:StartDateTime': date_time_node(base_line['deferred_start_date']) if base_line.get('deferred_start_date') else None,
                'ram:EndDateTime': date_time_node(base_line['deferred_end_date']) if base_line.get('deferred_end_date') else None,
            },
            'ram:SpecifiedTradeAllowanceCharge': allowance_charge_nodes,
            'ram:SpecifiedTradeSettlementLineMonetarySummation': self._monetary_summation_node(ctx, base_line, allowance_charge_nodes),
        }

    def _tax_nodes(self, ctx, base_line):
        """ The VAT category (BT-151) and rate (BT-152) of the line. """
        taxes = ctx.section('taxes')
        currency = ctx.vals['currency_id']
        aggregated_values = ctx.env['account.tax']._aggregate_base_line_tax_details(
            base_line=base_line,
            grouping_function=lambda base_line, tax_data: taxes.applicable_trade_tax_key(ctx, base_line, tax_data, currency),
        )
        return [
            {
                'ram:TypeCode': {'_text': "VAT"},
                'ram:CategoryCode': {'_text': grouping_key['tax_category_code']},
                'ram:RateApplicablePercent': {'_text': grouping_key['percent']},
            }
            for grouping_key in aggregated_values
            if grouping_key
        ]

    def _allowance_charge_nodes(self, ctx, base_line):
        """ The recycling contributions, then the excises, as line charges (BG-28) or allowances (BG-27). """
        taxes = ctx.section('taxes')
        currency = base_line['currency_id']
        taxes_data = base_line['tax_details']['taxes_data']
        nodes = [
            self._recycling_contribution_node(tax_data, currency)
            for tax_data in taxes_data
            if taxes.is_recycling_contribution_tax(tax_data)
        ]
        nodes += [
            self._excise_node(tax_data, currency)
            for tax_data in taxes_data
            if taxes.is_excise_tax(tax_data)
        ]
        return nodes

    def _recycling_contribution_node(self, tax_data, currency):
        tax = tax_data['tax']
        is_charge = tax_data['tax_amount'] * tax_data['base_amount'] > 0.0
        charge_reason_code = 'CAV' if 'bebat' in tax.name.lower() else 'AEO'
        return {
            'ram:ChargeIndicator': {
                'udt:Indicator': {'_text': 'true' if is_charge else 'false'},
            },
            'ram:ReasonCode': {'_text': charge_reason_code if is_charge else '100'},
            'ram:Reason': {'_text': tax.name},
            'ram:ActualAmount': {
                '_text': FloatFmt(tax_data['tax_amount_currency'], max_dp=currency.decimal_places),
            },
        }

    def _excise_node(self, tax_data, currency):
        return {
            'ram:ChargeIndicator': {
                'udt:Indicator': {'_text': 'true' if tax_data['tax_amount'] > 0.0 else 'false'},
            },
            'ram:Reason': {'_text': tax_data['tax'].name},
            'ram:ActualAmount': {
                '_text': FloatFmt(abs(tax_data['tax_amount_currency']), max_dp=currency.decimal_places),
            },
        }

    def _monetary_summation_node(self, ctx, base_line, allowance_charge_nodes):
        """ The line net amount (BT-131): the net total, plus the charges, minus the allowances. """
        currency = ctx.vals['currency_id']
        total_excluded = currency.round(base_line['tax_details']['raw_total_excluded_currency'])
        for node in allowance_charge_nodes:
            sign = 1 if node['ram:ChargeIndicator']['udt:Indicator']['_text'] == 'true' else -1
            total_excluded += sign * node['ram:ActualAmount']['_text']
        return {
            'ram:LineTotalAmount': {'_text': FloatFmt(total_excluded, max_dp=2)},
        }


# -------------------------------------------------------------------------
# AGREEMENT: BUYER REFERENCE, PARTIES, REFERENCED DOCUMENTS
# -------------------------------------------------------------------------

class CiiTradeParties:
    """ The trade parties: the seller (BG-4), the buyer (BG-7) and the ship-to party (BG-13). """

    def is_vat_void(self, vat):
        """ Whether `vat` is one of Odoo's conventional values meaning "not subject to VAT" (as opposed to a
        real, missing, or invalid VAT number).
        """
        from odoo.tools.partner_identifiers import is_identifier_void  # noqa: PLC0415
        return is_identifier_void(vat)

    def seller_node(self, ctx):
        invoice = ctx.invoice
        supplier = ctx.supplier
        commercial_partner = supplier.commercial_partner_id
        scheme_id = None
        legal_organization_val = False
        if siret := commercial_partner._get_additional_identifier('FR_SIRET'):
            scheme_id = "0002"
            legal_organization_val = siret[:9]
        supplier_vat = invoice.fiscal_position_id.foreign_vat or commercial_partner.vat
        tax_registrations = []
        if not self.is_vat_void(supplier_vat):
            tax_registrations.append({'scheme': 'VA', 'value': supplier_vat})
        if stnr := invoice.company_id._get_l10n_de_stnr():
            tax_registrations.append({'scheme': 'FC', 'value': stnr})
        return self.party_node(ctx, {
            'gln': supplier.global_location_number or (supplier.routing_endpoint if supplier.routing_scheme == '0088' else None),
            'name': supplier.name,
            'partner_specified_legal_organization': legal_organization_val,
            'partner_specified_legal_organization_scheme': scheme_id,
            'contact_values': {
                'name': supplier.name,
                'phone': supplier.phone,
                'email': supplier.email,
            },
            'address_values': self._address_values(supplier),
            'routing_scheme': supplier.routing_scheme,
            'routing_endpoint': supplier.routing_endpoint,
            'partner_tax_registrations': tax_registrations,
        })

    def buyer_node(self, ctx):
        customer = ctx.customer
        commercial_partner = customer.commercial_partner_id
        scheme_id = None
        legal_organization_val = False
        if siret := commercial_partner._get_additional_identifier('FR_SIRET'):
            scheme_id = "0002"
            legal_organization_val = siret[:9]
        tax_registrations = []
        if not self.is_vat_void(customer.vat):
            tax_registrations.append({'scheme': 'VA', 'value': customer.vat})
        return self.party_node(ctx, {
            'gln': customer.global_location_number or (customer.routing_endpoint if customer.routing_scheme == '0088' else None),
            'name': commercial_partner.name,
            'partner_specified_legal_organization': legal_organization_val,
            'partner_specified_legal_organization_scheme': scheme_id,
            'contact_values': {
                'name': customer.name or commercial_partner.name,
                'phone': customer.phone,
                'email': customer.email,
            },
            'address_values': self._address_values(customer),
            'routing_scheme': customer.routing_scheme,
            'routing_endpoint': customer.routing_endpoint,
            'partner_tax_registrations': tax_registrations,
        })

    def ship_to_node(self, ctx):
        partner_shipping = ctx.vals['partner_shipping']
        return self.party_node(ctx, {
            'gln': partner_shipping.global_location_number or None,
            'name': partner_shipping.name,
            'partner_specified_legal_organization': False,
            'partner_specified_legal_organization_scheme': None,
            'contact_values': {
                'name': partner_shipping.name,
                'phone': partner_shipping.phone,
                'email': partner_shipping.email,
            },
            'address_values': self._address_values(partner_shipping),
            'routing_scheme': False,
            'routing_endpoint': False,
            'partner_tax_registrations': [],
        })

    def _address_values(self, partner):
        return {
            'postcode': partner.zip,
            'line_one': partner.street,
            'line_two': partner.street2,
            'city': partner.city,
            'country_code': partner.country_id.code,
        }

    def party_node(self, ctx, partner_values):
        return {
            'ram:GlobalID': {
                'schemeID': '0088',
                '_text': partner_values['gln'],
            } if partner_values['gln'] else None,
            'ram:Name': {'_text': partner_values['name']},
            'ram:SpecifiedLegalOrganization': {
                'ram:ID': {
                    '_text': partner_values['partner_specified_legal_organization'],
                    'schemeID': partner_values['partner_specified_legal_organization_scheme'],
                },
            } if partner_values['partner_specified_legal_organization'] else None,
            'ram:DefinedTradeContact': self._contact_node(partner_values['contact_values']),
            'ram:PostalTradeAddress': self._address_node(partner_values['address_values']),
            'ram:URIUniversalCommunication': {
                'ram:URIID': {
                    'schemeID': partner_values['routing_scheme'],
                    '_text': partner_values['routing_endpoint'],
                },
            } if partner_values['routing_scheme'] and partner_values['routing_endpoint'] else None,
            'ram:SpecifiedTaxRegistration': [
                {
                    'ram:ID': {
                        '_text': tax_registration['value'],
                        'schemeID': tax_registration['scheme'],
                    },
                } for tax_registration in partner_values['partner_tax_registrations']
            ],
        }

    def _contact_node(self, contact_values):
        return {
            'ram:PersonName': {'_text': contact_values['name']},
            'ram:TelephoneUniversalCommunication': {
                'ram:CompleteNumber': {'_text': contact_values['phone']},
            } if contact_values['phone'] else None,
            'ram:EmailURIUniversalCommunication': {
                'ram:URIID': {'_text': contact_values['email']},
            } if contact_values['email'] else None,
        }

    def _address_node(self, address_values):
        postcode = address_values['postcode']
        # [BR-FR-MAP-17/BR-FR-MAP-19] EN16931 caps these address lines to 255 characters (postal code: 10).
        if isinstance(postcode, str):
            postcode = postcode[:10]
        return {
            'ram:PostcodeCode': {'_text': postcode},
            'ram:LineOne': {'_text': address_values['line_one']},
            'ram:LineTwo': {
                '_text': address_values['line_two'],
            } if address_values['line_two'] else None,
            'ram:CityName': {'_text': address_values['city']},
            'ram:CountryID': {'_text': address_values['country_code']},
        }


class CiiHeaderTradeAgreement(Section):
    """ The buyer reference (BT-10), the seller and the buyer, the purchase order (BT-13) and the contract
    (BT-12) references.
    """

    def build(self, ctx):
        invoice = ctx.invoice
        parties = ctx.section('parties')
        trade_transaction(ctx)['ram:ApplicableHeaderTradeAgreement'] = {
            'ram:BuyerReference': {
                '_text': invoice.buyer_reference
                if 'buyer_reference' in invoice._fields and invoice.buyer_reference
                else invoice.commercial_partner_id.ref,
            },
            'ram:SellerTradeParty': parties.seller_node(ctx),
            'ram:BuyerTradeParty': parties.buyer_node(ctx),
            'ram:BuyerOrderReferencedDocument': {
                'ram:IssuerAssignedID': {
                    '_text': invoice.purchase_order_reference
                    if 'purchase_order_reference' in invoice._fields and invoice.purchase_order_reference
                    else invoice.ref or invoice.name,
                },
            },
            'ram:ContractReferencedDocument': {
                'ram:IssuerAssignedID': {
                    '_text': invoice.contract_reference
                    if 'contract_reference' in invoice._fields and invoice.contract_reference
                    else '',
                },
            },
        }


class CiiHeaderTradeDelivery(Section):
    """ The ship-to party (BG-13) and the actual delivery date (BT-72). """

    def build(self, ctx):
        delivery_date = ctx.vals['delivery_date']
        trade_transaction(ctx)['ram:ApplicableHeaderTradeDelivery'] = {
            'ram:ShipToTradeParty': ctx.section('parties').ship_to_node(ctx),
            'ram:ActualDeliverySupplyChainEvent': {
                'ram:OccurrenceDateTime': date_time_node(delivery_date),
            } if delivery_date else None,
        }


# -------------------------------------------------------------------------
# SETTLEMENT
# -------------------------------------------------------------------------

class CiiHeaderTradeSettlement(Section):
    """ The payment reference (BT-83), the currency (BT-5), the payment means (BG-16), the VAT breakdown
    (BG-23), the invoicing period (BG-14), the payment terms (BT-20, BT-9) and the totals (BG-22).
    """

    def build(self, ctx):
        tax_details = self._tax_details(ctx)
        trade_transaction(ctx)['ram:ApplicableHeaderTradeSettlement'] = self._settlement_node(ctx, tax_details)

    def _settlement_node(self, ctx, tax_details):
        invoice = ctx.invoice
        return {
            'ram:PaymentReference': {'_text': invoice.payment_reference},
            'ram:InvoiceCurrencyCode': {'_text': ctx.vals['currency_id'].name},
            'ram:SpecifiedTradeSettlementPaymentMeans': self._payment_means_node(ctx),
            'ram:ApplicableTradeTax': self._tax_nodes(ctx, tax_details),
            'ram:BillingSpecifiedPeriod': self._billing_period_node(ctx),
            'ram:SpecifiedTradePaymentTerms': self._payment_terms_node(ctx),
            'ram:SpecifiedTradeSettlementHeaderMonetarySummation': self._monetary_summation_node(ctx, tax_details),
        }

    def _payment_means_node(self, ctx):
        invoice = ctx.invoice
        has_sepa_mandate = (
            ctx.builder.module_installed('account_sepa_direct_debit')
            and invoice.reconciled_payment_ids.mandate_id.filtered(lambda m: m.mandate_type == 'sepa')
        )
        partner_bank = invoice.partner_bank_id
        account_tag = 'ram:IBANID' if partner_bank.account_type == 'iban' else 'ram:ProprietaryID'
        return {
            'ram:TypeCode': {
                '_text': PAYMENT_MEAN_CODES['SEPA direct debit']
                if has_sepa_mandate
                else PAYMENT_MEAN_CODES['Payment to bank account'],
            },
            'ram:PayeePartyCreditorFinancialAccount': {
                account_tag: {'_text': partner_bank.sanitized_account_number},
            },
        }

    def _tax_details(self, ctx):
        """ The amounts per VAT category of the document. """
        AccountTax = ctx.env['account.tax']
        taxes = ctx.section('taxes')
        currency = ctx.vals['currency_id']
        base_lines_aggregated_tax_details = AccountTax._aggregate_base_lines_tax_details(
            base_lines=ctx.vals['base_lines'],
            grouping_function=lambda base_line, tax_data: taxes.applicable_trade_tax_key(ctx, base_line, tax_data, currency),
        )
        aggregated_tax_details = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_tax_details)
        return {grouping_key: values for grouping_key, values in aggregated_tax_details.items() if grouping_key}

    def _tax_nodes(self, ctx, tax_details):
        currency = ctx.vals['currency_id']
        nodes = []
        for grouping_key, values in tax_details.items():
            amount_currency = values['tax_amount_currency']
            nodes.append({
                'ram:CalculatedAmount': {
                    '_text': FloatFmt(amount_currency if not currency.is_zero(amount_currency) else 0.0, max_dp=2),
                },
                'ram:TypeCode': {'_text': "VAT"},
                'ram:ExemptionReason': {'_text': grouping_key['tax_exemption_reason']},
                'ram:BasisAmount': {'_text': FloatFmt(values['base_amount_currency'], max_dp=2)},
                'ram:CategoryCode': {'_text': grouping_key['tax_category_code']},
                'ram:ExemptionReasonCode': {'_text': grouping_key['tax_exemption_reason_code']},
                'ram:DueDateTypeCode': {'_text': 5},
                'ram:RateApplicablePercent': {'_text': grouping_key['percent']},
            })
        return nodes

    def _billing_period_node(self, ctx):
        start_date = ctx.vals['billing_start_date']
        end_date = ctx.vals['billing_end_date']
        return {
            'ram:StartDateTime': date_time_node(start_date) if start_date else None,
            'ram:EndDateTime': date_time_node(end_date) if end_date else None,
        }

    def _payment_terms_node(self, ctx):
        invoice = ctx.invoice
        payment_term = invoice.invoice_payment_term_id
        return {
            'ram:Description': {
                '_text': payment_term.name,
            } if payment_term else None,
            'ram:DueDateDateTime': date_time_node(invoice.invoice_date_due) if invoice.invoice_date_due else None,
            'ram:ApplicableTradePaymentDiscountTerms': {
                'ram:BasisPeriodMeasure': {
                    '_text': payment_term.discount_days,
                    'unitCode': 'DAY',
                },
                'ram:CalculationPercent': {
                    '_text': payment_term.discount_percentage,
                },
            } if payment_term.early_discount else None,
        }

    def _monetary_summation_node(self, ctx, tax_details):
        currency = ctx.vals['currency_id']
        base_amount = sum(values['base_amount_currency'] for values in tax_details.values())
        tax_amount = sum(values['tax_amount_currency'] for values in tax_details.values())
        node = {
            'ram:LineTotalAmount': {'_text': FloatFmt(base_amount, max_dp=2)},
            'ram:TaxBasisTotalAmount': {'_text': FloatFmt(base_amount, max_dp=2)},
            'ram:TaxTotalAmount': {
                'currencyID': currency.name,
                '_text': FloatFmt(tax_amount, max_dp=2),
            },
        }
        cash_rounding_amount = sum(
            base_line['tax_details']['total_excluded_currency']
            for base_line in ctx.vals['cash_rounding_base_lines']
        )
        if cash_rounding_amount:
            node['ram:RoundingAmount'] = {'_text': FloatFmt(cash_rounding_amount, max_dp=2)}
        rounding_amount = node.get('ram:RoundingAmount', {}).get('_text', 0.0)

        # [BR-CO-15] BT-112 (Grand total) = BT-109 (Tax basis total) + BT-110 (Tax total).
        grand_total = FloatFmt(node['ram:LineTotalAmount']['_text'] + node['ram:TaxTotalAmount']['_text'], max_dp=2)
        node['ram:GrandTotalAmount'] = {'_text': grand_total}
        # [BR-CO-16] is equivalent to: BT-113 (Prepaid) = BT-112 (Grand total) + BT-114 (Rounding) - BT-115 (Amount due).
        prepaid_amount = FloatFmt(grand_total + rounding_amount - ctx.invoice.amount_residual, max_dp=2)
        node['ram:TotalPrepaidAmount'] = {'_text': prepaid_amount}
        # [BR-CO-16] BT-115 (Amount due) = BT-112 (Grand total) - BT-113 (Prepaid) + BT-114 (Rounding).
        node['ram:DuePayableAmount'] = {'_text': FloatFmt(grand_total - prepaid_amount + rounding_amount, max_dp=2)}
        return node


# -------------------------------------------------------------------------
# RULES
# -------------------------------------------------------------------------

class CiiRules(RulePack):
    """ The required fields of a Factur-X invoice: the common ones of account.edi.common, the seller's
    payment instructions (BR-DE-1), postal address (BR-08/BR-09), identifier (BR-CO-26) and contact
    (BR-DE-6/BR-DE-7), the buyer's postal address (BR-10/BR-11), the IGIC rate of the Canary Islands.
    """
    name = 'CII'

    def check(self, ctx):
        builder = ctx.builder
        invoice = ctx.invoice
        supplier = ctx.supplier
        customer = ctx.customer
        constraints = builder._invoice_constraints_common(invoice)

        if invoice.move_type == 'out_invoice':
            constraints['seller_payment_instructions_1'] = builder._check_required_fields(invoice, 'partner_bank_id')
            constraints['seller_payment_instructions_2'] = builder._check_required_fields(
                invoice.partner_bank_id, 'sanitized_account_number',
                ctx.env._("The field 'Sanitized Account Number' is required on the Recipient Bank."),
            )
        constraints['seller_postal_address'] = builder._check_required_fields(supplier.commercial_partner_id, 'country_id')
        constraints['seller_identifier'] = builder._check_required_fields(supplier, ['vat'])
        constraints['seller_phone'] = builder._check_required_fields(supplier.commercial_partner_id, 'phone')
        constraints['seller_email'] = builder._check_required_fields(supplier, 'email')
        constraints['buyer_postal_address'] = builder._check_required_fields(customer.commercial_partner_id, 'country_id')

        if customer.country_id.code == 'ES' and customer.zip and customer.zip[:2] in ('35', '38'):
            for line in invoice.invoice_line_ids.filtered(lambda line: line.display_type not in ('line_note', 'line_section')):
                tax_rates = line.tax_ids.flatten_taxes_hierarchy().mapped('amount')
                if not any(rate > 0 for rate in tax_rates):
                    constraints['igic_tax_rate'] = ctx.env._(
                        "When the Canary Island General Indirect Tax (IGIC) applies, the tax rate on "
                        "each invoice line should be greater than 0.",
                    )
        return constraints


CII_RULES = CiiRules()


# -------------------------------------------------------------------------
# FORMAT
# -------------------------------------------------------------------------

FACTURX = CiiFormat(
    code='facturx',
    customization_ids={'billing': FACTURX_EXTENDED},
    profile_ids={},
    sections={
        'taxes': CiiTaxes(),
        'parties': CiiTradeParties(),
        'document_context': CiiDocumentContext(),
        'exchanged_document': CiiExchangedDocument(),
        'lines': CiiLines(),
        'agreement': CiiHeaderTradeAgreement(),
        'delivery': CiiHeaderTradeDelivery(),
        'settlement': CiiHeaderTradeSettlement(),
    },
    rule_packs=(CII_RULES,),
    kinds={kind.code: kind for kind in (INVOICE, CREDIT_NOTE)},
    preparation=CiiPreparation(),
    templates={'invoice': CrossIndustryInvoice, 'credit_note': CrossIndustryInvoice},
    readers=CII_READERS,
)
