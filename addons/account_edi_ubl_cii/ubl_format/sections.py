"""Sections shared by the EN 16931 UBL formats (Peppol BIS Billing 3.0 and the national CIUS).

Each section gathers what is spread today over account.edi.ubl and its EN 16931, PINT and PINT EU
layers for one part of the document. A format selecting a section gets all of its behaviour, a
format specialising it subclasses it in its own file.
"""
from odoo import models
from odoo.tools import formatLang, frozendict, html2plaintext
from odoo.tools.misc import NON_BREAKING_SPACE

from odoo.addons.account_edi_ubl_cii.models.account_edi_common import (
    EUROPEAN_ECONOMIC_AREA_COUNTRY_CODES,
    GST_COUNTRY_CODES,
    FloatFmt,
)
from odoo.addons.account_edi_ubl_cii.tools.partner_identifiers import (
    ISO_6523_ICD_CODELIST,
    normalize_vat_for_ubl,
)
from odoo.addons.account_edi_ubl_cii.tools.ubl_20_optional_fields import (
    PEPPOL_CREDIT_NOTE_OPTIONAL_FIELDS,
    PEPPOL_CREDIT_NOTE_OPTIONAL_LINE_FIELDS,
    PEPPOL_INVOICE_OPTIONAL_FIELDS,
    PEPPOL_INVOICE_OPTIONAL_LINE_FIELDS,
)
from odoo.addons.account_edi_ubl_cii.ubl_format.core import (
    Preparation,
    Section,
    UblFormat,
)
from odoo.addons.account_edi_ubl_cii.ubl_format.reading import UBL_READERS
from odoo.addons.account_edi_ubl_cii.ubl_format.rules import (
    EN16931_RULES,
    IBR_RULES,
    REQUIRED_FIELDS,
)

# -------------------------------------------------------------------------
# EXPORT VALUES
# -------------------------------------------------------------------------


class PintPreparation(Preparation):
    """ The export values, with the base lines adapted to PINT: the emptying taxes as lines of their
    own, the amounts rounded as exported.
    """

    def prepare(self, builder, invoice):
        vals = super().prepare(builder, invoice)
        self._adapt_base_lines(builder, vals)
        return vals

    def _adapt_base_lines(self, builder, vals):
        AccountTax = builder.env['account.tax']
        company = vals['company']

        # Emptying taxes (e.g. deposits on bottles) are exported as lines of their own.
        vals['base_lines'] = builder._ubl_turn_emptying_taxes_as_new_base_lines(vals['base_lines'], company, vals)

        # Round the raw amounts excluding taxes at 6 digits, in both currencies.
        for round_function in (
            AccountTax._round_raw_total_excluded,
            AccountTax._add_and_round_raw_gross_total_excluded_and_discount,
            AccountTax._round_raw_gross_total_excluded_and_discount,
        ):
            round_function(vals['base_lines'], company)
            round_function(vals['base_lines'], company, in_foreign_currency=False)


class En16931Preparation(PintPreparation):
    """ The export values, with the base lines adapted to EN 16931. """

    def _adapt_base_lines(self, builder, vals):
        # [BR-27] The item net price (BT-146) shall not be negative.
        builder._ubl_turn_base_lines_price_unit_as_always_positive(vals)
        super()._adapt_base_lines(builder, vals)


# -------------------------------------------------------------------------
# SHARED VALUES
# -------------------------------------------------------------------------


def withholding_amount(ctx):
    """ The amount of the withholding taxes, in the invoice currency, as a positive amount.

    No WithholdingTaxTotal in EN 16931: the withheld amount is reported as a note (BT-22) and added to
    the paid amount (BT-113). Computed once per export.
    """
    def compute():
        AccountTax = ctx.env['account.tax']
        tax_categories = ctx.section('tax_category')

        def grouping_function(base_line, tax_data):
            if not tax_data:
                return None
            key = tax_categories.key(ctx, base_line, tax_data, ctx.currency)
            return key and key['is_withholding']

        aggregated = AccountTax._aggregate_base_lines_tax_details(ctx.vals['base_lines'], grouping_function)
        return -sum(
            values['tax_amount_currency']
            for is_withholding, values in AccountTax._aggregate_base_lines_aggregated_values(aggregated).items()
            if is_withholding
        )

    return ctx.memo('withholding_amount', compute)


def add_studio_nodes(record, node, optional_fields):
    """ Fills `node` with the Studio fields `x_studio_peppol_*` of `record`, at the path of their
    configuration (see tools/ubl_20_optional_fields.py).
    """
    for field_name, config in optional_fields.items():
        if field_name not in record._fields or not record[field_name]:
            continue
        sub_node = node
        for tag in config['path']:
            if tag not in sub_node:
                sub_node[tag] = {}
            sub_node = sub_node[tag]
        sub_node.update(config['attrs'](record))


# -------------------------------------------------------------------------
# HEADER
# -------------------------------------------------------------------------

class CustomizationId(Section):
    """ Specification identifier (BT-24), read from the format. """

    def build(self, ctx):
        kind = ctx.kind
        ctx.document_node['cbc:CustomizationID'] = {
            '_text': ctx.format.customization_id(kind.process),
        }


class ProfileId(Section):
    """ Business process type (BT-23), read from the format. """

    def build(self, ctx):
        kind = ctx.kind
        ctx.document_node['cbc:ProfileID'] = {
            '_text': ctx.format.profile_id(kind.process),
        }


class TaxCurrencyCode(Section):
    """ VAT accounting currency code (BT-6): the company currency, when the invoice is in another one.

    [ibr-077]/[BR-CL-05] Must differ from the invoice currency code (BT-5) when provided.
    """

    def build(self, ctx):
        company_currency = ctx.company.currency_id
        ctx.document_node['cbc:TaxCurrencyCode'] = {
            '_text': company_currency.name if ctx.currency != company_currency else None,
        }


class CompanyTaxCurrencyCode(Section):
    """ VAT accounting currency code (BT-6): always the company currency. """

    def build(self, ctx):
        ctx.document_node['cbc:TaxCurrencyCode'] = {'_text': ctx.company.currency_id.name}


class NoTaxCurrencyCode(Section):
    """ No VAT accounting currency code (BT-6): the CIUS only reports VAT in the invoice currency. """

    def build(self, ctx):
        ctx.document_node['cbc:TaxCurrencyCode'] = {'_text': None}


class BuyerReference(Section):
    """ Buyer reference (BT-10): the customer's reference. """

    def build(self, ctx):
        customer = ctx.customer
        ctx.document_node['cbc:BuyerReference'] = {
            '_text': customer.ref or customer.commercial_partner_id.ref or None,
        }


class Header(Section):
    """ Invoice number (BT-1), issue date (BT-2), payment due date (BT-9), type code (BT-3) and
    currency code (BT-5).
    """

    def build(self, ctx):
        kind = ctx.kind
        invoice = ctx.invoice
        node = ctx.document_node
        node.update({
            'cbc:UBLVersionID': {'_text': None},
            'cbc:ID': {'_text': self._document_id(ctx)},
            'cbc:CopyIndicator': {'_text': None},
            'cbc:IssueDate': {'_text': invoice.invoice_date},
            'cbc:IssueTime': {'_text': None},
            'cbc:DocumentCurrencyCode': {'_text': ctx.currency.name},
        })
        if kind.is_credit_note:
            node['cbc:CreditNoteTypeCode'] = {'_text': kind.type_code}
        else:
            node['cbc:DueDate'] = {'_text': invoice.invoice_date_due}
            node['cbc:InvoiceTypeCode'] = {'_text': kind.type_code}

    def _document_id(self, ctx):
        """ Invoice number (BT-1). """
        return ctx.invoice.name


class Notes(Section):
    """ Invoice note (BT-22), at most once ([ibr-sr-51]): the withheld amount, then the terms and
    conditions of the invoice.
    """

    def build(self, ctx):
        notes = []
        currency = ctx.currency
        tax_withholding_amount = withholding_amount(ctx)
        if not currency.is_zero(tax_withholding_amount):
            notes.append(ctx.env._(
                "The prepaid amount of %s corresponds to the withholding tax applied.",
                formatLang(ctx.env, tax_withholding_amount, currency_obj=currency).replace(NON_BREAKING_SPACE, ''),
            ))
        if terms_and_conditions := ctx.invoice.narration and html2plaintext(ctx.invoice.narration):
            notes.append(terms_and_conditions)
        ctx.document_node['cbc:Note'] = {'_text': ' '.join(notes) if notes else None}


class InvoicePeriod(Section):
    """ Invoicing period (BG-14): not reported, Odoo has none on the invoice. See the line period (BG-26). """

    def build(self, ctx):
        ctx.document_node['cac:InvoicePeriod'] = {}


class OrderReference(Section):
    """ Purchase order reference (BT-13) and sales order reference (BT-14). """

    def build(self, ctx):
        invoice = ctx.invoice
        # The purchase order is not tracked: the buyer converts its RFQ into a PO after the seller
        # confirmed it. Its reference is the invoice's 'ref', else the invoice number: the ID is mandatory.
        sales_order_names = (
            set(invoice.invoice_line_ids.sale_line_ids.order_id.mapped('name'))
            if ctx.builder.module_installed('sale') else None
        )
        ctx.document_node['cac:OrderReference'] = {
            'cbc:ID': {'_text': invoice.ref or invoice.name},
            'cbc:SalesOrderID': {'_text': ",".join(sales_order_names) if sales_order_names else None},
        }


class BillingReference(Section):
    """ Preceding invoice reference (BG-3, BT-25) of a credit note: the invoices it is reconciled with. """

    def build(self, ctx):
        nodes = ctx.document_node['cac:BillingReference'] = []
        if not ctx.kind.is_credit_note:
            return

        receivable_lines = ctx.invoice.line_ids.filtered(lambda line: line.account_id.account_type == 'asset_receivable')
        for name in receivable_lines.matched_credit_ids.credit_move_id.move_id.mapped('name'):
            if name and name != '/':
                nodes.append(self._invoice_reference_node(name))

    @staticmethod
    def _invoice_reference_node(name):
        return {'cac:InvoiceDocumentReference': {'cbc:ID': {'_text': name}}}


# -------------------------------------------------------------------------
# PARTIES
# -------------------------------------------------------------------------

def partner_address_node(partner, capped=True):
    """ A postal address (BG-5, BG-8, BG-12, BG-15).

    [BR-FR-MAP-17/BR-FR-MAP-19] EN 16931 caps the address lines to 255 characters, the post code to 10.
    """
    # FIXME: BR-FR-MAP-17/19 are rules of the French flux 1 (the extract sent to the PPF), not EN 16931
    # ones, yet every EN 16931 format caps. Find the actual source of these caps, or drop them.
    def cap(value, size):
        return value[:size] if capped and isinstance(value, str) else value

    return {
        'cbc:StreetName': {'_text': cap(partner.street, 255)},
        'cbc:AdditionalStreetName': {'_text': cap(partner.street2, 255)},
        'cbc:CityName': {'_text': cap(partner.city, 255)},
        'cbc:PostalZone': {'_text': cap(partner.zip, 10)},
        'cbc:CountrySubentity': {'_text': cap(partner.state_id.name, 255)},
        'cbc:CountrySubentityCode': None,
        'cac:Country': {
            'cbc:IdentificationCode': {'_text': partner.country_id.code},
            'cbc:Name': None,
        },
    }


def party_name_node(partner):
    """ The name of a party. A contact or invoice address may have no name: use its company's. """
    name = partner.display_name if partner.name else partner.commercial_partner_id.display_name
    return {'cbc:Name': {'_text': name}}


class Party(Section):
    """ A party of the document (BG-4 Seller, BG-7 Buyer).

    :param role:    'supplier' or 'customer': the partner (ctx.supplier / ctx.customer) and the node
                    (cac:AccountingSupplierParty / cac:AccountingCustomerParty).
    """
    NODES = {
        'supplier': 'cac:AccountingSupplierParty',
        'customer': 'cac:AccountingCustomerParty',
    }

    def __init__(self, role):
        self.role = role

    def build(self, ctx):
        partner = ctx.supplier if self.role == 'supplier' else ctx.customer
        ctx.document_node[self.NODES[self.role]] = {
            'cac:Party': {
                'cbc:EndpointID': self._endpoint_node(ctx, partner),
                'cac:PartyIdentification': self._identification_nodes(ctx, partner),
                'cac:PartyName': self._name_node(ctx, partner),
                'cac:PostalAddress': self._address_node(ctx, partner),
                'cac:PartyTaxScheme': self._tax_scheme_nodes(ctx, partner) + self._national_tax_scheme_nodes(ctx, partner),
                'cac:PartyLegalEntity': self._legal_entity_nodes(ctx, partner),
                'cac:Contact': self._contact_node(ctx, partner),
            },
        }

    def _address_node(self, ctx, partner):
        """ Postal address (BG-5, BG-8). """
        return partner_address_node(partner)

    def _endpoint_node(self, ctx, partner):
        """ Electronic address (BT-34, BT-49): the partner's Peppol routing identifier. """
        identifier_vals = partner._get_preferred_routing_identifier_vals()
        if not identifier_vals:
            return {'_text': None, 'schemeID': None}
        return {
            '_text': ctx.env['res.partner']._validate_identifier_by_scheme(identifier_vals['scheme'], identifier_vals['value']).get('value'),
            'schemeID': identifier_vals['scheme'],
        }

    def _identification_nodes(self, ctx, partner):
        """ Seller identifier (BT-29), buyer identifier (BT-46). """
        commercial_partner = partner.commercial_partner_id
        country_code = commercial_partner.country_code
        nodes = []
        if country_code == 'BE' and (be_en := commercial_partner._get_additional_identifier('BE_EN')):
            nodes.append({'cbc:ID': {'_text': be_en, 'schemeID': '0208'}})
        # TODO: [DK-R-013] belongs to a DK rule pack of BIS 3.0.
        if not nodes and commercial_partner.ref and country_code != 'DK':
            nodes.append({'cbc:ID': {'_text': commercial_partner.ref, 'schemeID': None}})
        return nodes

    def _name_node(self, ctx, partner):
        """ Trading name (BT-28, BT-45). """
        return party_name_node(partner)

    def _need_tax_scheme_nodes(self, ctx):
        """ [BR-O-03]/[BR-O-04]/[BR-O-05] No VAT identifier with the "Not subject to VAT" category. """
        return not (
            'ubl_cii_tax_category_code' in ctx.env['account.tax']._fields
            and any(
                tax_data['tax'].ubl_cii_tax_category_code == 'O'
                for base_line in ctx.vals['base_lines']
                for tax_data in base_line['tax_details']['taxes_data']
            )
        )

    def _tax_scheme_nodes(self, ctx, partner):
        """ VAT identifier (BT-31, BT-48). """
        if not self._need_tax_scheme_nodes(ctx):
            return []

        commercial_partner = partner.commercial_partner_id
        if identifier_vals := commercial_partner._get_preferred_tax_identifier_vals():
            if identifier_vals.get('scheme'):
                company_id = ctx.env['res.partner']._validate_identifier_by_scheme(identifier_vals['scheme'], identifier_vals['value']).get('value')
            else:
                company_id = normalize_vat_for_ubl(commercial_partner.country_code, identifier_vals['value'])
            return [{
                'cbc:CompanyID': {'_text': company_id},
                'cac:TaxScheme': {'cbc:ID': {'_text': 'GST' if identifier_vals.get('category') == 'GST' else 'VAT'}},
            }]

        if commercial_partner.routing_scheme and commercial_partner.routing_endpoint:
            return [{
                'cbc:CompanyID': {'_text': commercial_partner.routing_endpoint},
                'cac:TaxScheme': {'cbc:ID': {'_text': commercial_partner.routing_scheme}},
            }]
        return []

    def _national_tax_scheme_nodes(self, ctx, partner):
        """ Tax registrations a country requires next to the VAT identifier. """
        return []

    def _legal_entity_nodes(self, ctx, partner):
        """ Legal registration name and identifier (BT-27/BT-30, BT-44/BT-47). """
        commercial_partner = partner.commercial_partner_id
        identifier_vals = commercial_partner._get_preferred_legal_entity_identifier_vals()
        scheme, value = (identifier_vals.get('scheme'), identifier_vals['value']) if identifier_vals else (None, None)
        return [{
            'cbc:RegistrationName': {'_text': commercial_partner.name},
            'cbc:CompanyID': {
                '_text': ctx.env['res.partner']._validate_identifier_by_scheme(scheme, value).get('value') if scheme and value else value,
                'schemeID': scheme if scheme in ISO_6523_ICD_CODELIST else None,
            },
        }]

    def _contact_node(self, ctx, partner):
        """ Contact (BG-6, BG-9). """
        return {
            'cbc:ID': {'_text': None},
            'cbc:Name': {'_text': partner.name},
            'cbc:Telephone': {'_text': partner.phone},
            'cbc:ElectronicMail': {'_text': partner.email},
        }


class SupplierParty(Party):

    def __init__(self):
        super().__init__('supplier')

    def _national_tax_scheme_nodes(self, ctx, partner):
        # TODO: [NO-R-002] and [SE-R-005] belong to the NO and SE rule packs of BIS 3.0.
        country_code = partner.commercial_partner_id.country_code
        company_id = {'NO': "Foretaksregisteret", 'SE': "GODKÄND FÖR F-SKATT"}.get(country_code)
        if not company_id:
            return []
        return [{
            'cbc:CompanyID': {'_text': company_id},
            'cac:TaxScheme': {'cbc:ID': {'_text': "TAX"}},
        }]


class CustomerParty(Party):

    def __init__(self):
        super().__init__('customer')


# -------------------------------------------------------------------------
# DELIVERY
# -------------------------------------------------------------------------

class Delivery(Section):
    """ Deliver to information (BG-13), at most once ([ibr-107]): the delivery address of the invoice. """

    def build(self, ctx):
        partner = ctx.vals.get('delivery')
        ctx.document_node['cac:Delivery'] = self._delivery_node(ctx, partner) if partner else None

    def _delivery_node(self, ctx, partner):
        gln = partner.global_location_number
        return {
            'cbc:ActualDeliveryDate': {'_text': self._actual_delivery_date(ctx)},
            'cac:DeliveryLocation': {
                # Deliver to location identifier (BT-71): the Global Location Number.
                'cbc:ID': {'_text': gln, 'schemeID': '0088'} if gln else None,
                'cac:Address': self._address_node(ctx, partner),
            },
            # Deliver to party name (BT-70).
            'cac:DeliveryParty': {'cac:PartyName': party_name_node(partner)},
        }

    def _address_node(self, ctx, partner):
        """ Deliver to address (BG-15). """
        return partner_address_node(partner)

    def _actual_delivery_date(self, ctx):
        """ Actual delivery date (BT-72).

        [BR-IC-11] An intra-community supply has an actual delivery date or an invoicing period (BG-14):
        the invoice date, between two countries of the European Economic Area.
        """
        supplier_country = ctx.supplier.country_id
        customer_country = ctx.customer.country_id
        if (
            supplier_country.code in EUROPEAN_ECONOMIC_AREA_COUNTRY_CODES
            and customer_country.code in EUROPEAN_ECONOMIC_AREA_COUNTRY_CODES
            and supplier_country != customer_country
        ):
            return ctx.invoice.invoice_date
        return ctx.invoice.delivery_date or None


# -------------------------------------------------------------------------
# LINES
# -------------------------------------------------------------------------

class Lines(Section):
    """ Invoice lines (BG-25): cac:InvoiceLine or cac:CreditNoteLine, depending on the document kind. """
    item_name_max_length = 255

    def build(self, ctx, filter_function=None):
        kind = ctx.kind
        node_key = 'cac:CreditNoteLine' if kind.is_credit_note else 'cac:InvoiceLine'
        ctx.document_node[node_key] = [
            ctx.add_line(self._line_node(ctx, base_line, index), base_line, index)
            for index, base_line in enumerate(self._base_lines(ctx, filter_function), start=1)
        ]

    def _base_lines(self, ctx, filter_function=None):
        """ The base lines reported as lines. Early payment discounts and global discounts are document
        allowances/charges (BG-20/BG-21), cash rounding is PayableRoundingAmount (BT-114).
        """
        builder = ctx.builder
        return [
            base_line
            for base_line in ctx.vals['base_lines']
            if not (
                builder._ubl_is_early_payment_base_line(base_line)
                or builder._ubl_is_global_discount_base_line(base_line)
                or builder._ubl_is_cash_rounding_base_line(base_line)
            )
            and (not filter_function or filter_function(base_line))
        ]

    def _line_node(self, ctx, base_line, index):
        allowance_charge_nodes = self._allowance_charge_nodes(ctx, base_line)
        line_node = {
            'cbc:ID': {'_text': index},
            self._quantity_tag(ctx): {
                '_text': base_line['quantity'],
                'unitCode': base_line['product_uom_id']._get_unece_code(),
            },
            'cbc:LineExtensionAmount': self._line_extension_amount_node(ctx, base_line, allowance_charge_nodes),
            'cac:InvoicePeriod': self._period_nodes(ctx, base_line),
            'cac:PricingReference': {},
            'cac:AllowanceCharge': allowance_charge_nodes,
            'cac:TaxTotal': [],
            'cac:Item': self._item_node(ctx, base_line),
            'cac:Price': self._price_node(ctx, base_line),
        }
        self._add_optional_nodes(ctx, base_line, line_node)
        return line_node

    def _quantity_tag(self, ctx):
        return 'cbc:CreditedQuantity' if ctx.kind.is_credit_note else 'cbc:InvoicedQuantity'

    # Amounts ----------------------------------------------------------------

    def _line_extension_amount_node(self, ctx, base_line, allowance_charge_nodes):
        """ Invoice line net amount (BT-131): the gross amount, minus allowances, plus charges. """
        currency = base_line['currency_id']
        amount = currency.round(base_line['tax_details']['raw_gross_total_excluded_currency'])
        for node in allowance_charge_nodes:
            sign = 1 if node['cbc:ChargeIndicator']['_text'] == 'true' else -1
            amount += sign * node['cbc:Amount']['_text']
        return {
            '_text': FloatFmt(amount, min_dp=currency.decimal_places),
            'currencyID': currency.name,
        }

    def _price_node(self, ctx, base_line):
        """ Item net price (BT-146), before the line discount. """
        AccountTax = ctx.env['account.tax']
        currency = base_line['currency_id']
        raw_gross_total_excluded = AccountTax._get_gross_total_without_tax(
            base_line=base_line,
            company=ctx.company,
            in_foreign_currency=True,
        )
        raw_gross_price_unit = AccountTax._get_price_unit_without_tax(
            base_line=base_line,
            company=ctx.company,
            raw_gross_total_excluded=raw_gross_total_excluded,
            in_foreign_currency=True,
        )
        return {
            'cbc:PriceAmount': {
                '_text': FloatFmt(raw_gross_price_unit, min_dp=1, max_dp=10),
                'currencyID': currency.name,
            },
        }

    # Allowances / charges ---------------------------------------------------

    def _allowance_charge_nodes(self, ctx, base_line):
        """ Line allowances (BG-27) and charges (BG-28): the discount, then the fixed taxes. """
        return self._discount_nodes(ctx, base_line) + self._fixed_tax_nodes(ctx, base_line)

    def _discount_nodes(self, ctx, base_line):
        currency = base_line['currency_id']
        tax_details = base_line['tax_details']
        discount_amount = tax_details['discount_amount_currency']
        if currency.is_zero(discount_amount):
            return []
        return [self._discount_node(ctx, {
            'currency': currency,
            'percent': base_line['discount'],
            'is_charge': discount_amount < 0.0,
            'amount': discount_amount,
            'base_amount': tax_details['gross_total_excluded_currency'],
        })]

    def _fixed_tax_nodes(self, ctx, base_line):
        """ The recycling contributions and excises, reported as charges rather than VAT. """
        builder = ctx.builder
        currency = base_line['currency_id']
        tax_details = base_line['tax_details']
        nodes = []
        for tax_data in tax_details['taxes_data']:
            if builder._ubl_is_recycling_contribution_tax(tax_data):
                nodes.append(self._recycling_contribution_node(ctx, tax_data, currency))
        for tax_data in tax_details['taxes_data']:
            if builder._ubl_is_excise_tax(tax_data):
                nodes.append(self._excise_node(ctx, tax_data, currency))
        return nodes

    def _discount_node(self, ctx, discount_values):
        currency = discount_values['currency']
        is_charge = discount_values['is_charge']
        return {
            '_currency': currency,
            'cbc:ChargeIndicator': {'_text': 'true' if is_charge else 'false'},
            'cbc:MultiplierFactorNumeric': {'_text': abs(discount_values['percent'])},
            'cbc:AllowanceChargeReasonCode': {'_text': 'ADK' if is_charge else '95'},
            'cbc:AllowanceChargeReason': {'_text': ctx.env._("Charge") if is_charge else ctx.env._("Discount")},
            'cbc:Amount': {
                '_text': FloatFmt(abs(discount_values['amount']), max_dp=currency.decimal_places),
                'currencyID': currency.name,
            },
            'cbc:BaseAmount': {
                '_text': FloatFmt(abs(discount_values['base_amount']), max_dp=currency.decimal_places),
                'currencyID': currency.name,
            },
        }

    def _recycling_contribution_node(self, ctx, tax_data, currency):
        tax = tax_data['tax']
        is_charge = tax_data['tax_amount'] > 0.0
        charge_reason_code = 'CAV' if 'bebat' in tax.name.lower() else 'AEO'
        return {
            '_currency': currency,
            'cbc:ChargeIndicator': {'_text': 'true' if is_charge else 'false'},
            'cbc:AllowanceChargeReasonCode': {'_text': charge_reason_code if is_charge else '100'},
            'cbc:AllowanceChargeReason': {'_text': tax.name},
            'cbc:Amount': {
                '_text': FloatFmt(abs(tax_data['tax_amount_currency']), max_dp=currency.decimal_places),
                'currencyID': currency.name,
            },
        }

    def _excise_node(self, ctx, tax_data, currency):
        tax = tax_data['tax']
        is_charge = tax_data['tax_amount'] > 0.0
        return {
            '_currency': currency,
            'cbc:ChargeIndicator': {'_text': 'true' if is_charge else 'false'},
            'cbc:AllowanceChargeReason': {'_text': tax.name},
            'cbc:Amount': {
                '_text': FloatFmt(abs(tax_data['tax_amount_currency']), max_dp=currency.decimal_places),
                'currencyID': currency.name,
            },
        }

    # Period -----------------------------------------------------------------

    def _period_nodes(self, ctx, base_line):
        """ Invoice line period (BG-26): the deferred revenue/expense dates. """
        if not (base_line.get('deferred_start_date') or base_line.get('deferred_end_date')):
            return []
        return [{
            'cbc:StartDate': {'_text': base_line['deferred_start_date']},
            'cbc:EndDate': {'_text': base_line['deferred_end_date']},
        }]

    # Item -------------------------------------------------------------------

    def _item_node(self, ctx, base_line):
        return {
            **self._item_name_description_nodes(ctx, base_line),
            **self._item_identification_nodes(ctx, base_line),
            'cac:AdditionalItemProperty': self._item_additional_property_nodes(ctx, base_line),
            'cac:CommodityClassification': self._item_commodity_classification_nodes(ctx, base_line),
            'cac:ClassifiedTaxCategory': self._item_classified_tax_category_nodes(ctx, base_line),
        }

    def _item_name_description_nodes(self, ctx, base_line):
        """ Item name (BT-153) and description (BT-154).

        [BR-FR-MAP-17] EN 16931 caps the item name to 255 characters.
        """
        # FIXME: same as partner_address_node: BR-FR-MAP-17 is a rule of the French flux 1, not EN 16931.
        line_name = name = base_line.get('name', '')
        description = None
        if product := base_line['product_id']:
            name = product.name
            description = line_name
        elif base_line.get('_removed_tax_data'):
            # Emptying tax extra line.
            name = base_line['_removed_tax_data']['tax'].name

        if isinstance(name, str) and self.item_name_max_length:
            name = name[:self.item_name_max_length]
        return {
            'cbc:Description': {'_text': description} if description else None,
            'cbc:Name': {'_text': name} if name else None,
        }

    def _item_identification_nodes(self, ctx, base_line):
        """ Item seller's (BT-155) and standard (BT-157) identifiers. """
        product = base_line['product_id']
        return {
            'cac:BuyersItemIdentification': {},
            'cac:SellersItemIdentification': {'cbc:ID': {'_text': product.default_code}} if product.default_code else None,
            'cac:StandardItemIdentification': {
                'cbc:ID': {'_text': product.barcode, 'schemeID': '0160'},  # GTIN
            } if product.barcode else None,
        }

    def _item_additional_property_nodes(self, ctx, base_line):
        """ Item attributes (BG-32): the product's variant values, the vehicle's plate number. """
        nodes = [
            {
                'cbc:Name': {'_text': value.attribute_id.name},
                'cbc:Value': {'_text': value.name},
            }
            for value in base_line['product_id'].product_template_attribute_value_ids
        ]
        if 'fleet.vehicle' in ctx.env and base_line.get('vehicle_id'):
            nodes.append({
                'cbc:Name': {'_text': 'PlateNumber'},
                'cbc:Value': {'_text': base_line['vehicle_id'].license_plate},
            })
        return nodes

    def _item_commodity_classification_nodes(self, ctx, base_line):
        """ Item classification identifiers (BT-158). """
        builder = ctx.builder
        product = base_line['product_id']
        nodes = []

        def classification_node(code, list_id):
            return {'cbc:ItemClassificationCode': {'_text': code, 'listID': list_id, 'listVersionID': None}}

        if builder.module_installed('account_intrastat') and product.intrastat_code_id.code:
            nodes.append(classification_node(product.intrastat_code_id.code, 'HS'))
        if builder.module_installed('product_unspsc') and product.unspsc_code_id.code:
            nodes.append(classification_node(product.unspsc_code_id.code, 'TST'))
        # TODO: the CPV (RO) and CG (HR) codes belong to the RO and HR formats.
        if builder.module_installed('l10n_ro_edi') and product.cpv_code_id.code:
            nodes.append(classification_node(product.cpv_code_id.code, 'STI'))
        if builder.module_installed('l10n_hr_edi'):
            cg_code = base_line.get('cg_item_classification_code') or product.l10n_hr_kpd_category_id
            if cg_code.name:
                nodes.append(classification_node(cg_code.name, 'CG'))
        return nodes

    def _item_classified_tax_category_nodes(self, ctx, base_line):
        """ Invoiced item VAT category (BT-151) and rate (BT-152), from the format's tax categories. """
        currency = base_line['currency_id']
        tax_categories = ctx.section('tax_category')

        def grouping_function(base_line, tax_data):
            key = tax_categories.key(ctx, base_line, tax_data, currency)
            if not key or key['is_withholding']:
                return None
            return key

        aggregated_values = ctx.env['account.tax']._aggregate_base_line_tax_details(base_line, grouping_function)
        return [
            self._classified_tax_category_node(ctx, tax_category)
            for tax_category in aggregated_values
            if tax_category
        ]

    def _classified_tax_category_node(self, ctx, tax_category):
        """ One ClassifiedTaxCategory, from a key of the format's tax categories. """
        return {
            '_currency': tax_category['currency'],
            'cbc:ID': {'_text': tax_category['tax_category_code']},
            'cbc:Name': {'_text': None},
            'cbc:Percent': {'_text': tax_category['percent']},
            'cbc:TaxExemptionReasonCode': {'_text': None},
            'cbc:TaxExemptionReason': {'_text': None},
            'cac:TaxScheme': {'cbc:ID': {'_text': tax_category['scheme_id']}},
        }

    # Optional fields --------------------------------------------------------

    def _add_optional_nodes(self, ctx, base_line, line_node):
        """ Nodes filled from the Studio fields `x_studio_peppol_*` of the journal item. """
        record = base_line['record']
        if not isinstance(record, models.Model) or record._name != 'account.move.line':
            return
        optional_fields = PEPPOL_CREDIT_NOTE_OPTIONAL_LINE_FIELDS if ctx.kind.is_credit_note else PEPPOL_INVOICE_OPTIONAL_LINE_FIELDS
        add_studio_nodes(record, line_node, optional_fields)


class LinesWithoutDiscountReason(Lines):
    """ Lines whose discount (BG-27) only gives its amount: no reason, percentage nor base amount. """

    def _discount_node(self, ctx, discount_values):
        node = super()._discount_node(ctx, discount_values)
        node['cbc:AllowanceChargeReason'] = None
        node['cbc:MultiplierFactorNumeric'] = None
        node['cbc:BaseAmount'] = None
        return node


# -------------------------------------------------------------------------
# PAYMENT MEANS
# -------------------------------------------------------------------------

class PaymentMeans(Section):
    """ Payment instructions (BG-16). """

    def build(self, ctx):
        invoice = ctx.invoice
        nodes = ctx.document_node['cac:PaymentMeans'] = []
        nodes.append(self._payment_means_node(ctx, invoice))
        self._set_direct_debit(ctx, invoice, nodes)

    def _payment_means_code_node(self, ctx, code, name):
        return {'_text': code, 'name': name}

    def _payment_means_code(self, ctx, invoice):
        """ Payment means type code (BT-81) and text (BT-82). """
        if invoice.move_type == 'out_invoice':
            if invoice.partner_bank_id:
                code, name = 30, 'credit transfer'
            else:
                code, name = 'ZZZ', 'mutually defined'
        else:
            code, name = 57, 'standing agreement'

        # [DK] Code 30 is not allowed in Denmark: 1 ("unknown"), as it can't be deduced from the invoice.
        # TODO: DK-R-005 is triggered by the seller's country, not the customer's: move it to a DK rule pack.
        if ctx.customer.commercial_partner_id.country_code == 'DK':
            code, name = 1, 'unknown'
        return code, name

    def _payment_means_node(self, ctx, invoice):
        code, name = self._payment_means_code(ctx, invoice)
        partner_bank = invoice.partner_bank_id
        return {
            'cbc:PaymentMeansCode': self._payment_means_code_node(ctx, code, name),
            'cbc:PaymentID': {'_text': invoice.payment_reference or invoice.name},
            'cac:PayeeFinancialAccount': self._payee_financial_account_node(ctx, partner_bank) if partner_bank else None,
        }

    def _payee_financial_account_node(self, ctx, partner_bank):
        return {
            'cbc:ID': {'_text': partner_bank.sanitized_account_number},
            'cac:FinancialInstitutionBranch': {
                'cbc:ID': {'_text': partner_bank.bank_bic},
            } if partner_bank.bank_bic else None,
        }

    def _set_direct_debit(self, ctx, invoice, nodes):
        """ SEPA direct debit (code 59) when the customer has a usable mandate.

        [BR-DE-30]/[BR-DE-31] The group "DIRECT DEBIT" (BG-19) needs the bank assigned creditor
        identifier (BT-90) and the debited account identifier (BT-91).
        """
        if not (
            ctx.builder.module_installed('account_sepa_direct_debit')
            and (sdd_mandate := invoice._get_usable_mandate(mandate_type='sepa'))
            and sdd_mandate.partner_bank_id.account_number
            and sdd_mandate.company_id.sdd_creditor_identifier
        ):
            return

        ctx.document_node['cac:AccountingSupplierParty']['cac:Party']['cac:PartyIdentification'].append({
            'cbc:ID': {'_text': sdd_mandate.company_id.sdd_creditor_identifier, 'schemeID': 'SEPA'},
        })
        for node in nodes:
            node['cbc:PaymentMeansCode'] = self._payment_means_code_node(ctx, 59, 'sepa direct debit')
            node['cac:PaymentMandate'] = {
                'cbc:ID': {'_text': sdd_mandate.name},
                'cac:PayerFinancialAccount': {
                    'cbc:ID': {'_text': sdd_mandate.partner_bank_id.sanitized_account_number},
                },
            }
            node['cac:PayeeFinancialAccount'] = None


class PaymentTerms(Section):
    """ Payment terms (BT-20): the note of the invoice's payment term. """

    def build(self, ctx):
        nodes = ctx.document_node['cac:PaymentTerms'] = []
        payment_term = ctx.invoice.invoice_payment_term_id
        if note := payment_term.note and html2plaintext(payment_term.note):
            nodes.append({'cbc:Note': {'_text': note}})


# -------------------------------------------------------------------------
# DOCUMENT ALLOWANCES / CHARGES
# -------------------------------------------------------------------------

class DocumentAllowanceCharges(Section):
    """ Document level allowances (BG-20) and charges (BG-21): the early payment discount and the
    global discount, one per VAT category.
    """

    def build(self, ctx):
        ctx.document_node['cac:AllowanceCharge'] = [
            *self._nodes(ctx, self._early_payment_key, self._early_payment_node),
            *self._nodes(ctx, self._global_discount_key, self._global_discount_node),
        ]

    def _nodes(self, ctx, grouping_key, node_function):
        AccountTax = ctx.env['account.tax']
        currency = ctx.currency
        aggregated = AccountTax._aggregate_base_lines_tax_details(
            base_lines=ctx.vals['base_lines'],
            grouping_function=lambda base_line, tax_data: grouping_key(ctx, base_line, tax_data, currency),
        )
        return [
            node_function(ctx, tax_category, values['total_excluded_currency'])
            for tax_category, values in AccountTax._aggregate_base_lines_aggregated_values(aggregated).items()
            if tax_category
        ]

    # Grouping keys ----------------------------------------------------------

    def _tax_category_key(self, ctx, base_line, tax_data, currency):
        key = ctx.section('tax_category').key(ctx, base_line, tax_data, currency)
        if not key or key['is_withholding']:
            return None
        return key

    def _early_payment_key(self, ctx, base_line, tax_data, currency):
        if not ctx.builder._ubl_is_early_payment_base_line(base_line):
            return None
        key = self._tax_category_key(ctx, base_line, tax_data, currency)
        # Don't group the positive and negative lines together: the grouping key of 18.0 to 18.3.
        if key and key['tax_category_code'] == 'E' and tax_data and tax_data['tax']:
            key['tax_exemption_reason'] = None
        return key

    def _global_discount_key(self, ctx, base_line, tax_data, currency):
        if not ctx.builder._ubl_is_global_discount_base_line(base_line):
            return None
        return self._tax_category_key(ctx, base_line, tax_data, currency)

    # Nodes ------------------------------------------------------------------

    def _early_payment_node(self, ctx, tax_category, amount):
        currency = ctx.currency
        is_charge = amount > 0.0
        return {
            '_currency': currency,
            'cbc:ChargeIndicator': {'_text': 'true' if is_charge else 'false'},
            'cbc:AllowanceChargeReasonCode': {'_text': 'ZZZ' if is_charge else '64'},
            'cbc:AllowanceChargeReason': {'_text': ctx.env._("Conditional cash/payment discount")},
            'cbc:Amount': {
                '_text': currency.round(abs(amount)),
                'currencyID': currency.name,
            },
            'cac:TaxCategory': [self._tax_category_node(ctx, tax_category)],
        }

    def _global_discount_node(self, ctx, tax_category, amount):
        currency = ctx.currency
        is_charge = amount > 0.0
        return {
            '_currency': currency,
            'cbc:ChargeIndicator': {'_text': 'true' if is_charge else 'false'},
            'cbc:AllowanceChargeReasonCode': {'_text': 'ADK' if is_charge else '95'},
            'cbc:AllowanceChargeReason': {'_text': ctx.env._("General upsell") if is_charge else ctx.env._("General discount")},
            'cbc:Amount': {
                '_text': FloatFmt(abs(amount), max_dp=currency.decimal_places),
                'currencyID': currency.name,
            },
            'cac:TaxCategory': [self._tax_category_node(ctx, tax_category)],
        }

    def _tax_category_node(self, ctx, tax_category):
        """ Document level allowance/charge VAT category (BT-95, BT-96, BT-102, BT-103). """
        return {
            '_currency': tax_category['currency'],
            'cbc:ID': {'_text': tax_category['tax_category_code']},
            'cbc:Percent': {'_text': tax_category['percent']},
            'cac:TaxScheme': {
                'cbc:ID': {'_text': tax_category['scheme_id']},
            },
        }


# -------------------------------------------------------------------------
# TAXES
# -------------------------------------------------------------------------

class TaxCategories:
    """ Maps a tax to its VAT category (BT-118, BT-151, BT-95, BT-102): the single source used by the
    lines, the document allowances/charges and the VAT breakdown.
    """

    def key(self, ctx, base_line, tax_data, currency):
        """ The tax category of `tax_data` on `base_line`, None when it is not reported as a VAT category.

        :param ctx:         The XmlContext.
        :param base_line:   A base line (see '_prepare_base_line_for_taxes_computation').
        :param tax_data:    One of base_line['tax_details']['taxes_data'], None for a line without tax.
        :param currency:    The currency the amounts grouped under this key are expressed in.
        """
        builder = ctx.builder

        # Cash rounding goes to PayableRoundingAmount (BT-114), recycling contributions and excises
        # to line allowances/charges: none of them is a VAT category.
        if (
            builder._ubl_is_cash_rounding_base_line(base_line)
            or builder._ubl_is_recycling_contribution_tax(tax_data)
            or builder._ubl_is_excise_tax(tax_data)
            or (tax_data and tax_data['tax'].amount_type != 'percent')
        ):
            return None

        customer = ctx.customer.commercial_partner_id
        supplier = ctx.supplier
        scheme_id = 'GST' if supplier.commercial_partner_id.country_id.code in GST_COUNTRY_CODES else 'VAT'
        tax = tax_data['tax'] if tax_data else ctx.env['account.tax']

        if builder._ubl_is_reverse_charge_tax(tax_data):
            # Reverse-charge taxes with +100/-100% repartition lines are used in vendor bills.
            # In self-billed invoices, they are reported from the seller's perspective, as 0% taxes.
            return {
                'tax_category_code': builder._get_tax_category_code(customer, supplier, tax),
                **builder._get_tax_exemption_reason(customer, supplier, tax),
                'percent': 0.0,
                'scheme_id': scheme_id,
                'is_withholding': False,
                'currency': currency,
            }

        if not tax_data:
            return {
                'tax_category_code': builder._get_tax_category_code(customer, supplier, tax),
                **builder._get_tax_exemption_reason(customer, supplier, tax),
                'percent': 0.0,
                'scheme_id': scheme_id,
                'is_withholding': False,
                'currency': currency,
            }

        tax_category_code = builder._get_tax_category_code(customer, supplier, tax)
        return {
            'tax_category_code': tax_category_code,
            **builder.with_context(tax_exemption_reason_invoice=ctx.invoice)._get_tax_exemption_reason(customer, supplier, tax),
            # [BR-O-05]/[BR-O-06]/[BR-O-07] No VAT rate with the "Not subject to VAT" category.
            'percent': None if tax_category_code == 'O' else (tax.amount if not tax.has_negative_factor else 0.0),
            'scheme_id': scheme_id,
            'is_withholding': tax.amount < 0.0,
            'currency': currency,
        }


class TaxTotal(Section):
    """ TaxTotal (BG-23 VAT breakdown, BT-110) and, in multi-currency, the total in the VAT
    accounting currency (BT-111).

    The breakdown is computed first (`compute`) and rendered after (`build`): the values don't
    depend on any node except the line net amounts, read for [BR-S-08] and friends.

    :param tax_currency_total:  Whether to add the second TaxTotal in the company currency (BT-111)
                                when the invoice is in a foreign currency.
    """

    def __init__(self, tax_currency_total=True):
        self.tax_currency_total = tax_currency_total

    def grouping_keys(self, ctx, base_line, tax_data, currency):
        tax_category_key = ctx.section('tax_category').key(ctx, base_line, tax_data, currency)
        if not tax_category_key:
            return {'tax_category_key': None, 'tax_subtotal_key': None, 'tax_total_key': None}

        if tax_category_key['tax_category_code'] == 'E' and not tax_category_key.get('tax_exemption_reason'):
            if reason := self._default_exemption_reason(ctx):
                tax_category_key['tax_exemption_reason'] = reason

        tax_subtotal_key = {
            'currency': tax_category_key['currency'],
            'is_withholding': tax_category_key['is_withholding'],
            'tax_category_code': tax_category_key['tax_category_code'],
            'scheme_id': tax_category_key['scheme_id'],
            'percent': tax_category_key['percent'],
        }
        tax_total_key = {
            'is_withholding': tax_category_key['is_withholding'],
            'currency': currency,
        }

        # No WithholdingTaxTotal: withholding taxes are reported in PrepaidAmount (BT-113).
        if tax_total_key['is_withholding']:
            tax_total_key = None

        company_currency = ctx.company.currency_id
        if company_currency != ctx.currency and currency == company_currency:
            # [PEPPOL-EN16931-R054] The TaxTotal in the VAT accounting currency has no TaxSubtotal.
            tax_subtotal_key = None
            if not self.tax_currency_total:
                tax_total_key = None

        return {
            'tax_category_key': tax_category_key,
            'tax_subtotal_key': tax_subtotal_key,
            'tax_total_key': tax_total_key,
        }

    def _default_exemption_reason(self, ctx):
        """ [BR-E-10] A VAT breakdown with the "Exempt from VAT" category has an exemption reason. """
        return ctx.env._("Exempt from tax")

    def compute(self, ctx):
        """ The VAT breakdown: {'cac:TaxTotal' | 'cac:WithholdingTaxTotal': {total_key: total_values}},
        each total having its 'subtotals', each subtotal its 'tax_categories'.
        """
        AccountTax = ctx.env['account.tax']
        company_currency = ctx.company.currency_id
        currency = ctx.currency

        iter_currency = [(currency, '_currency')]
        if currency != company_currency:
            iter_currency.append((company_currency, ''))

        # The 3 levels of keys come from the same call: compute them once per (tax, currency).
        # /!\ Even without tax, a base line gets a key for a 0% tax.
        base_lines = [
            {
                **base_line,
                '_tax_totals_keys': {
                    (tax_data['tax'] if tax_data else None, sub_currency): self.grouping_keys(ctx, base_line, tax_data, sub_currency)
                    for sub_currency, _suffix in iter_currency
                    for tax_data in base_line['tax_details']['taxes_data'] or [None]
                },
            }
            for base_line in ctx.vals['base_lines']
        ]

        def aggregate(sub_currency, level_keys):
            def grouping_function(base_line, tax_data):
                keys = base_line['_tax_totals_keys'][(tax_data or {}).get('tax'), sub_currency]
                if level_keys == ('tax_total_key',):
                    return keys['tax_total_key']
                return {k: keys[k] for k in level_keys}

            aggregated = AccountTax._aggregate_base_lines_tax_details(base_lines, grouping_function)
            return AccountTax._aggregate_base_lines_aggregated_values(aggregated)

        def target(tax_total_key):
            return ('cac:WithholdingTaxTotal', -1) if tax_total_key['is_withholding'] else ('cac:TaxTotal', 1)

        breakdown = {'cac:TaxTotal': {}, 'cac:WithholdingTaxTotal': {}}
        for sub_currency, suffix in iter_currency:
            for tax_total_key, values in aggregate(sub_currency, ('tax_total_key',)).items():
                if not tax_total_key:
                    continue
                target_key, sign = target(tax_total_key)
                breakdown[target_key][frozendict(tax_total_key)] = {
                    **tax_total_key,
                    'amount': sign * values[f'tax_amount{suffix}'],
                    'subtotals': {},
                }

            for keys, values in aggregate(sub_currency, ('tax_total_key', 'tax_subtotal_key')).items():
                if not keys or not keys['tax_total_key'] or not keys['tax_subtotal_key']:
                    continue
                target_key, sign = target(keys['tax_total_key'])
                tax_total_values = breakdown[target_key][frozendict(keys['tax_total_key'])]
                tax_total_values['subtotals'][frozendict(keys['tax_subtotal_key'])] = {
                    **keys['tax_subtotal_key'],
                    'base_amount': values[f'base_amount{suffix}'],
                    'tax_amount': sign * values[f'tax_amount{suffix}'],
                    'tax_categories': {},
                }

            for keys, values in aggregate(sub_currency, ('tax_total_key', 'tax_subtotal_key', 'tax_category_key')).items():
                if not keys or not keys['tax_total_key'] or not keys['tax_subtotal_key'] or not keys['tax_category_key']:
                    continue
                target_key, sign = target(keys['tax_total_key'])
                tax_total_values = breakdown[target_key][frozendict(keys['tax_total_key'])]
                tax_subtotal_values = tax_total_values['subtotals'][frozendict(keys['tax_subtotal_key'])]
                tax_subtotal_values['tax_categories'][frozendict(keys['tax_category_key'])] = {
                    **keys['tax_category_key'],
                    'base_amount': values[f'base_amount{suffix}'],
                    'tax_amount': sign * values[f'tax_amount{suffix}'],
                }
        return breakdown

    def build(self, ctx):
        for node_key, tax_totals in self.compute(ctx).items():
            ctx.document_node[node_key] = [
                self._tax_total_node(ctx, tax_total)
                for tax_total in tax_totals.values()
            ]

    def _tax_total_node(self, ctx, tax_total):
        currency = tax_total['currency']
        return {
            '_currency': currency,
            'cbc:TaxAmount': {
                '_text': FloatFmt(tax_total['amount'], min_dp=currency.decimal_places),
                'currencyID': currency.name,
            },
            'cac:TaxSubtotal': [
                self._tax_subtotal_node(ctx, tax_subtotal)
                for tax_subtotal in tax_total['subtotals'].values()
            ],
        }

    def _tax_subtotal_node(self, ctx, tax_subtotal):
        currency = tax_subtotal['currency']
        tax_category_nodes = [
            self._tax_category_node(ctx, tax_category)
            for tax_category in tax_subtotal['tax_categories'].values()
        ]
        # [BR-S-08]/[BR-E-08]/[BR-Z-08]/... The taxable amount is the sum of the line net amounts and
        # document allowances/charges of its category: sum the rendered amounts rather than the taxes
        # engine's base, which can differ by rounding.
        taxable_amounts = self._taxable_amounts_from_nodes(ctx, tax_category_nodes)
        return {
            '_currency': currency,
            'cbc:TaxableAmount': {
                '_text': FloatFmt(
                    sum(taxable_amounts) if taxable_amounts else tax_subtotal['base_amount'],
                    min_dp=currency.decimal_places,
                ),
                'currencyID': currency.name,
            },
            'cbc:TaxAmount': {
                '_text': FloatFmt(tax_subtotal['tax_amount'], min_dp=currency.decimal_places),
                'currencyID': currency.name,
            },
            'cbc:Percent': {'_text': None},
            'cac:TaxCategory': tax_category_nodes,
        }

    def _tax_category_node(self, ctx, tax_category):
        return {
            '_currency': tax_category['currency'],
            'cbc:ID': {'_text': tax_category['tax_category_code']},
            'cbc:Name': {'_text': None},
            'cbc:Percent': {'_text': tax_category['percent']},
            'cbc:TaxExemptionReasonCode': {'_text': tax_category.get('tax_exemption_reason_code')},
            'cbc:TaxExemptionReason': {'_text': tax_category.get('tax_exemption_reason')},
            'cac:TaxScheme': {
                'cbc:ID': {'_text': tax_category['scheme_id']},
            },
        }

    def _taxable_amounts_from_nodes(self, ctx, tax_category_nodes):
        def same_category(node_1, node_2):
            return (
                node_1['cbc:ID']['_text'] == node_2['cbc:ID']['_text']
                and node_1['cbc:Percent']['_text'] == node_2['cbc:Percent']['_text']
                and node_1['_currency'] == node_2['_currency']
            )

        document_node = ctx.document_node
        amounts = [
            line_node['cbc:LineExtensionAmount']['_text']
            for tax_category_node in tax_category_nodes
            for line_key in ('cac:InvoiceLine', 'cac:CreditNoteLine')
            for line_node in document_node.get(line_key, [])
            for line_tax_category_node in line_node['cac:Item']['cac:ClassifiedTaxCategory']
            if same_category(line_tax_category_node, tax_category_node)
        ]
        for is_charge, sign in (('false', -1), ('true', 1)):
            amounts += [
                sign * allowance_node['cbc:Amount']['_text']
                for tax_category_node in tax_category_nodes
                for allowance_node in document_node['cac:AllowanceCharge']
                if allowance_node['cbc:ChargeIndicator']['_text'] == is_charge
                for allowance_tax_category_node in allowance_node['cac:TaxCategory']
                if same_category(allowance_tax_category_node, tax_category_node)
            ]
        return amounts


# -------------------------------------------------------------------------
# TOTALS
# -------------------------------------------------------------------------

class LegalMonetaryTotal(Section):
    """ Document totals (BG-22), summed from the rendered lines, allowances/charges and VAT totals so
    that [BR-CO-10] to [BR-CO-16] hold on the document as written.
    """

    def build(self, ctx):
        document_node = ctx.document_node
        currency = ctx.currency

        def amount_node(amount):
            return {'_text': FloatFmt(amount, min_dp=currency.decimal_places), 'currencyID': currency.name}

        # Sum of Invoice line net amount (BT-106).
        line_extension_amount = sum(
            line_node['cbc:LineExtensionAmount']['_text']
            for line_key in ('cac:InvoiceLine', 'cac:CreditNoteLine')
            for line_node in document_node.get(line_key, [])
        )

        # Invoice total amount without VAT (BT-109), sum of allowances (BT-107) and charges (BT-108).
        tax_exclusive_amount = line_extension_amount
        total_allowance = total_charge = 0.0
        for allowance_charge_node in document_node['cac:AllowanceCharge']:
            amount = allowance_charge_node['cbc:Amount']['_text']
            if allowance_charge_node['cbc:ChargeIndicator']['_text'] == 'true':
                tax_exclusive_amount += amount
                total_charge += amount
            else:
                tax_exclusive_amount -= amount
                total_allowance += amount

        # Invoice total amount with VAT (BT-112).
        tax_amount = sum(
            node['cbc:TaxAmount']['_text']
            for node in document_node['cac:TaxTotal']
            if node['_currency'] == currency
        ) + sum(
            -node['cbc:TaxAmount']['_text']
            for node in document_node['cac:WithholdingTaxTotal']
            if node['_currency'] == currency
        )
        tax_inclusive_amount = tax_exclusive_amount + tax_amount

        payable_rounding_amount = self._payable_rounding_amount(ctx, tax_inclusive_amount)
        invoice = ctx.invoice
        document_node['cac:LegalMonetaryTotal'] = {
            'cbc:LineExtensionAmount': amount_node(line_extension_amount),
            'cbc:TaxExclusiveAmount': amount_node(tax_exclusive_amount),
            'cbc:TaxInclusiveAmount': amount_node(tax_inclusive_amount),
            'cbc:AllowanceTotalAmount': amount_node(total_allowance) if total_allowance else None,
            'cbc:ChargeTotalAmount': amount_node(total_charge) if total_charge else None,
            # Paid amount (BT-113), withheld taxes included.
            'cbc:PrepaidAmount': amount_node(invoice.amount_total - invoice.amount_residual + withholding_amount(ctx)),
            # Rounding amount (BT-114).
            'cbc:PayableRoundingAmount': (
                {'_text': None, 'currencyID': None}
                if currency.is_zero(payable_rounding_amount)
                else amount_node(payable_rounding_amount)
            ),
            # Amount due for payment (BT-115).
            'cbc:PayableAmount': amount_node(invoice.amount_residual),
        }

    def _payable_rounding_amount(self, ctx, tax_inclusive_amount):
        """ The difference between the invoice total and the total with VAT (BT-112): the cash rounding,
        which is no line, and the withheld taxes, which are in the paid amount (BT-113).
        """
        AccountTax = ctx.env['account.tax']
        currency = ctx.currency
        aggregated = AccountTax._aggregate_base_lines_tax_details(ctx.vals['base_lines'], lambda base_line, tax_data: True)
        expected_tax_inclusive_amount = sum(
            values['total_excluded_currency'] + values['tax_amount_currency']
            for values in AccountTax._aggregate_base_lines_aggregated_values(aggregated).values()
        )
        payable_rounding_amount = expected_tax_inclusive_amount - tax_inclusive_amount
        if currency.is_zero(payable_rounding_amount):
            payable_rounding_amount = 0.0
        return payable_rounding_amount + withholding_amount(ctx)


# -------------------------------------------------------------------------
# STUDIO FIELDS
# -------------------------------------------------------------------------

class StudioFields(Section):
    """ Nodes filled from the Studio fields `x_studio_peppol_*` of the invoice. Built last: a field
    may complete a node built by another section.
    """

    def build(self, ctx):
        optional_fields = PEPPOL_CREDIT_NOTE_OPTIONAL_FIELDS if ctx.kind.is_credit_note else PEPPOL_INVOICE_OPTIONAL_FIELDS
        add_studio_nodes(ctx.invoice, ctx.document_node, optional_fields)


# -------------------------------------------------------------------------
# BASE FORMAT
# -------------------------------------------------------------------------

# The EN 16931 UBL document, without any CIUS: every format derives from it.
#
# The sections are built in this order, each one reading the nodes built before it: the tax totals
# read the lines and the allowances/charges, the monetary total reads all of them. A section added
# by a derived format is built last; overriding a section keeps its place.
EN16931_UBL = UblFormat(
    code='en16931_ubl',
    customization_ids={},
    profile_ids={
        'billing': 'urn:fdc:peppol.eu:2017:poacc:billing:01:1.0',
        'selfbilling': 'urn:fdc:peppol.eu:2017:poacc:selfbilling:01:1.0',
    },
    sections={
        'customization_id': CustomizationId(),
        'profile_id': ProfileId(),
        'header': Header(),
        'notes': Notes(),
        'tax_currency_code': TaxCurrencyCode(),
        'buyer_reference': BuyerReference(),
        'invoice_period': InvoicePeriod(),
        'order_reference': OrderReference(),
        'billing_reference': BillingReference(),
        'supplier_party': SupplierParty(),
        'customer_party': CustomerParty(),
        'delivery': Delivery(),
        'payment_means': PaymentMeans(),
        'payment_terms': PaymentTerms(),
        'allowance_charges': DocumentAllowanceCharges(),
        'lines': Lines(),
        'tax_category': TaxCategories(),
        'tax_total': TaxTotal(),
        'monetary_total': LegalMonetaryTotal(),
        'studio_fields': StudioFields(),
    },
    rule_packs=(REQUIRED_FIELDS, EN16931_RULES, IBR_RULES),
    preparation=En16931Preparation(),
    readers=UBL_READERS,
)
