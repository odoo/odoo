"""Declarative UBL import: a format reads a document with its readers, as it builds one with its sections.

    BIS3 = UblFormat(..., readers=UBL_READERS)
    DIAN_UBL = UblFormat(..., readers={**UBL_READERS, 'customer': DianCustomerParty(), ...})

A reader reads one part of the document into the collected values of the import (see
account.edi.common._import_init_collected_values): the customer, the dates, the tax totals, the lines,
... What doesn't depend on the syntax of the document stays on the builder, shared with the CII import:
finding the partner, the currency, the products, the taxes and the accounts, writing the invoice and
fixing its amounts (the `_import_*` helpers of account.edi.common). InvoiceImport runs both, in order.

A format changes a part of the import by replacing its reader with a subclass, in its own file. A reader
the base readers don't have is run before the invoice is written: it adds values to write (e.g. the CUFE
of a DIAN document). Every reader may also act after the invoice is processed (`post_process`).

A module reading a node of the lines doesn't replace the 'lines' reader: it adds a line reader, run on
every line once the 'lines' reader read it. Line readers compose, like line sections.
"""
import re
from collections import defaultdict

from odoo import Command, fields
from odoo.tools import formatLang, frozendict, unique
from odoo.tools.float_utils import float_compare
from odoo.tools.partner_identifiers import get_tin_metadata_of_country

from odoo.addons.account_edi_ubl_cii.tools.ubl_20_optional_fields import (
    PEPPOL_CREDIT_NOTE_OPTIONAL_FIELDS,
    PEPPOL_CREDIT_NOTE_OPTIONAL_LINE_FIELDS,
    PEPPOL_INVOICE_OPTIONAL_FIELDS,
    PEPPOL_INVOICE_OPTIONAL_LINE_FIELDS,
)


class XmlImportContext:
    """ What a reader may read: the format, the Odoo builder providing data helpers, and the collected
    values of the import, which the readers fill.
    """

    def __init__(self, fmt, builder, values):
        self.format = fmt
        self.builder = builder
        self.values = values

    @property
    def env(self):
        return self.builder.env

    @property
    def tree(self):
        return self.values['tree']

    @property
    def invoice(self):
        return self.values['invoice']

    @property
    def order(self):
        """ The sale or purchase order an order document is imported into (see order_reading.py). """
        return self.values['order']

    @property
    def company(self):
        return self.values['company']

    @property
    def document_type(self):
        """ 'sale' or 'purchase', from the journal of the invoice. """
        return self.values['odoo_document_type']

    @property
    def sign(self):
        """ -1 for a credit note expressed as an invoice with negative amounts, else 1. """
        return self.values['file_document_sign']

    @property
    def currency(self):
        return self.values['currency_values']['currency']

    @property
    def to_write(self):
        return self.values['to_write']

    @property
    def logs(self):
        return self.values['logs']

    def reader(self, name):
        return self.format.readers[name]


class Reader:
    """ Reads one part of the document into `ictx.values`. """

    def read(self, ictx):
        raise NotImplementedError

    def post_process(self, ictx):
        """ Called once the invoice is written and processed. """


class ImportLine:
    """ A line of the imported document, read by the 'lines' reader (see InvoiceLines). """

    def __init__(self, values):
        self.values = values

    @property
    def tree(self):
        """ The line element: InvoiceLine, CreditNoteLine or DebitNoteLine. """
        return self.values['line_tree']

    @property
    def to_write(self):
        """ The values of the line read by the 'lines' reader: name, quantity, price_unit, discount, ... """
        return self.values['to_write']

    @property
    def create_values(self):
        """ Other values of the account.move.line, written as they are. """
        return self.values['create_values']


class LineReader:
    """ Reads one part of every line of the document, once the 'lines' reader read it. """

    def read(self, ictx, line):
        raise NotImplementedError


# -------------------------------------------------------------------------
# HEADER
# -------------------------------------------------------------------------

class DocumentSign(Reader):
    """ An Invoice or a CreditNote; a credit note may also be an Invoice with negative amounts: its
    quantities and amounts are then reverted.
    """

    def read(self, ictx):
        suffix_invoice_type, document_sign = self.amount_sign(ictx.tree)
        ictx.values['is_refund'] = suffix_invoice_type == 'refund'
        ictx.values['file_document_sign'] = document_sign or 1

    @staticmethod
    def amount_sign(tree):
        if tree.tag == '{urn:oasis:names:specification:ubl:schema:xsd:Invoice-2}Invoice':
            amount_node = tree.find('.//{*}LegalMonetaryTotal/{*}TaxInclusiveAmount')
            if amount_node is not None and float(amount_node.text) < 0:
                return 'refund', -1
            return 'invoice', 1
        if tree.tag == '{urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2}CreditNote':
            return 'refund', 1
        return None, None


class IssueDate(Reader):

    def read(self, ictx):
        if issue_date_str := ictx.tree.findtext('./{*}IssueDate'):
            ictx.to_write['invoice_date'] = fields.Date.from_string(issue_date_str)


class DueDate(Reader):

    def read(self, ictx):
        tree = ictx.tree
        due_date_str = tree.findtext('./{*}DueDate')
        if not due_date_str:
            due_date_str = tree.findtext('./{*}PaymentMeans/{*}PaymentDueDate')
        if due_date_str:
            ictx.to_write['invoice_date_due'] = fields.Date.from_string(due_date_str)


class Currency(Reader):

    def read(self, ictx):
        ictx.values['currency_values'] = {'currency_code': ictx.tree.findtext('.//{*}DocumentCurrencyCode')}


class Reference(Reader):
    """ The number of the document: the reference of a vendor bill, the number of an invoice in quick
    edit mode.
    """

    def read(self, ictx):
        if ref := ictx.tree.findtext('./{*}ID'):
            if ictx.document_type == 'sale' and ictx.invoice.quick_edit_mode:
                ictx.to_write['name'] = ref
            else:
                ictx.to_write['ref'] = ref


class InvoiceOrigin(Reader):
    """ The order reference, else the purchase order numbers found in the descriptions of the items. """

    def read(self, ictx):
        tree = ictx.tree
        builder = ictx.builder
        invoice_origin = tree.findtext('./{*}OrderReference/{*}ID')
        if not invoice_origin and builder.module_installed('purchase'):
            sequence = ictx.env['ir.sequence'].search([
                ('code', '=', 'purchase.order'),
                ('company_id', 'in', [ictx.company.id, False]),
            ], order='company_id', limit=1)
            if sequence:
                prefix, suffix = sequence._get_prefix_suffix()
                pattern = f'{prefix}\\d{{{sequence.padding}}}{suffix}'
                refs = re.findall(pattern, ' '.join([desc.text for desc in tree.findall('.//{*}Item/{*}Description') if desc.text]))
                invoice_origin = ' '.join(refs)
                ictx.values['file_data']['invoice_origin_from_description'] = bool(invoice_origin)

        if invoice_origin:
            ictx.to_write['invoice_origin'] = invoice_origin


class Narration(Reader):
    """ The notes of the document and of its payment terms (see account.edi.ubl._import_ubl_get_narration). """

    def read(self, ictx):
        if (narration := ictx.builder._import_ubl_get_narration(ictx.values)) is not None:
            ictx.to_write['narration'] = narration


class PaymentReference(Reader):

    def read(self, ictx):
        payment_references = [node.text for node in ictx.tree.findall('./{*}PaymentMeans/{*}PaymentID') if node.text]
        if payment_reference := ','.join(unique(payment_references)):
            ictx.to_write['payment_reference'] = payment_reference


class DeliveryDate(Reader):

    def read(self, ictx):
        if delivery_date_str := ictx.tree.findtext('.//{*}Delivery/{*}ActualDeliveryDate'):
            ictx.to_write['delivery_date'] = fields.Date.from_string(delivery_date_str)


class StudioFields(Reader):
    """ The Studio fields `x_studio_peppol_*` of a vendor bill (see tools/ubl_20_optional_fields.py). """

    def read(self, ictx):
        invoice = ictx.invoice
        if not invoice.is_purchase_document():
            return

        invoice_fields = {}
        if invoice.move_type == 'in_invoice':
            invoice_fields = PEPPOL_INVOICE_OPTIONAL_FIELDS
        elif invoice.move_type == 'in_refund':
            invoice_fields = PEPPOL_CREDIT_NOTE_OPTIONAL_FIELDS

        AccountMove = ictx.env['account.move']
        for field_name, config in invoice_fields.items():
            node_value = ictx.builder._find_value('.//' + '/'.join(config['path']), ictx.tree)
            field = AccountMove._fields.get(field_name)
            if not field or field.type not in config['supported_types'] or not node_value:
                continue
            ictx.to_write[field_name] = node_value


class Incoterm(Reader):
    """ The incoterm, when the document gives a single one. """

    def read(self, ictx):
        codes = self._codes(ictx)
        ictx.values['incoterm_values'] = incoterm_values = {'codes': codes}
        if len(codes) == 1:
            incoterm = ictx.env['account.incoterms'].search([('code', '=', next(iter(codes)))], limit=1)
        else:
            incoterm = None

        incoterm_values['incoterm'] = incoterm
        if incoterm:
            ictx.to_write['invoice_incoterm_id'] = incoterm.id

    def _codes(self, ictx):
        return {node.text for node in ictx.tree.findall('./{*}TransportExecutionTerms/{*}DeliveryTerms/{*}ID') if node.text}


class PrepaidAmount(Reader):

    def read(self, ictx):
        prepaid_amount = ictx.sign * float(ictx.tree.findtext('./{*}LegalMonetaryTotal/{*}PrepaidAmount') or 0.0)
        if ictx.currency.is_zero(prepaid_amount):
            return

        ictx.values['prepaid_amount'] = prepaid_amount
        formatted_prepaid_amount = formatLang(ictx.env, prepaid_amount, currency_obj=ictx.currency)
        ictx.logs.append(ictx.env._("A payment of %s was detected.", formatted_prepaid_amount))


# -------------------------------------------------------------------------
# PARTIES
# -------------------------------------------------------------------------

class PartnerBank(Reader):
    """ The bank accounts of the payee: they also help finding the partner. """

    def read(self, ictx):
        nodes = ictx.tree.findall("./{*}PaymentMeans/{*}PayeeFinancialAccount/{*}ID")
        ictx.values['partner_bank_values'] = {'account_numbers': {node.text for node in nodes}}


class CustomerParty(Reader):
    """ The partner of the invoice: the customer of an invoice, the supplier of a vendor bill. """

    def read(self, ictx):
        customer_values = ictx.values['customer_values'] = {}
        party_node = self._party_node(ictx)
        if party_node is None:
            return

        # Only take the CompanyID of a PartyTaxScheme using a VAT scheme (e.g. not the Peppol endpoint with its EAS)
        customer_values['vat'] = next((
            node.findtext('./{*}CompanyID')
            for node in party_node.iterfind('./{*}PartyTaxScheme')
            if (node.findtext('./{*}TaxScheme/{*}ID') or '').upper() in ('VAT', 'GST', 'NOT_EU_VAT', '63')
        ), None)
        for key, xpaths in (
            ('phone', [".//{*}Telephone"]),
            ('name', [
                ".//{*}RegistrationName",
                ".//{*}Name",
            ]),
            ('email', [".//{*}ElectronicMail"]),
            ('country_code', [".//{*}Country//{*}IdentificationCode"]),
            ('street', [".//{*}StreetName"]),
            ('street2', [".//{*}AdditionalStreetName"]),
            ('city', [".//{*}CityName"]),
            ('zip', [".//{*}PostalZone"]),
        ):
            customer_values[key] = None
            for xpath in xpaths:
                if (node := party_node.find(xpath)) is not None:
                    customer_values[key] = node.text
                    break

        # Routing endpoint (cbc:EndpointID schemeID="..."): feeds both routing_identifier
        # and additional_identifiers.
        ResPartner = ictx.env['res.partner']
        if (node := party_node.find(".//{*}EndpointID")) is not None and node.text:
            scheme, value = node.attrib.get('schemeID'), node.text.strip()
            customer_values['routing_scheme'] = scheme
            customer_values['routing_endpoint'] = value
            meta = ResPartner._get_all_identifiers_metadata_by_scheme().get(scheme)
            if meta and meta['key'] in ResPartner._get_all_additional_identifiers_metadata():
                customer_values.setdefault('additional_identifiers', {})[meta['key']] = value

        if not customer_values['vat'] and (country_code := customer_values.get('country_code')):
            vat_scheme = get_tin_metadata_of_country(country_code).get('scheme')
            if vat := party_node.findtext(f".//{{*}}PartyIdentification/{{*}}ID[@schemeID='{vat_scheme}']"):
                customer_values['vat'] = vat

    def _party_tag(self, ictx):
        return "AccountingCustomerParty" if ictx.document_type == 'sale' else "AccountingSupplierParty"

    def _party_node(self, ictx):
        return ictx.tree.find(f"./{{*}}{self._party_tag(ictx)}/{{*}}Party")

    def search_plan(self, ictx):
        """ The functions searching the partner, by priority (see res.partner._import_retrieve_customer). """
        ResPartner = ictx.env['res.partner']
        return [
            ResPartner._import_retrieve_customer_from_vat,
            ResPartner._import_retrieve_customer_from_additional_identifiers,
            ResPartner._import_retrieve_customer_from_routing_identifier,
            ResPartner._import_retrieve_customer_from_bank_account_number,
            ResPartner._import_retrieve_customer_from_email,
            ResPartner._import_retrieve_customer_from_phone,
            ResPartner._import_retrieve_customer_from_name,
        ]

    def partner_create_values(self, ictx, partner_create_values):
        """ The values of the partner created when none is found, given the default ones. """
        return partner_create_values


# -------------------------------------------------------------------------
# TAXES AND ALLOWANCES/CHARGES
# -------------------------------------------------------------------------

class TaxCategoryValues:
    """ The tax a TaxCategory designates (category code and percentage), among the ones of the tax totals:
    the single policy used by the line taxes and the document allowances/charges.
    """

    def tax_values(self, ictx, values, tax_category_tree):
        percentage = tax_category_tree.findtext('./{*}Percent')
        category_code = tax_category_tree.findtext('./{*}ID')

        if ictx.company.vat_disabled and category_code == 'O' and percentage is None:
            percentage = 0

        if percentage is None or category_code is None:
            return None

        percentage = float(percentage)
        tax_key = frozendict({
            'category_code': category_code,
            'percentage': percentage,
        })
        global_tax_values = values['tax_total_values'].get(tax_key)
        if not global_tax_values:
            return None

        return {
            'amount_type': global_tax_values['amount_type'],
            'type_tax_use': global_tax_values['type_tax_use'],
            'amount': global_tax_values['amount'],
            'ubl_cii_tax_category_code': global_tax_values['ubl_cii_tax_category_code'],
            '_tax_key': tax_key,
        }


class TaxTotals(Reader):
    """ The taxes of the document, by category and percentage, and their amounts. """

    def read(self, ictx):
        currency = ictx.currency
        taxes_values = ictx.values['tax_total_values'] = {}
        for subtotal_elem in ictx.tree.findall('./{*}TaxTotal/{*}TaxSubtotal'):
            amount_node = subtotal_elem.find('.//{*}TaxAmount')
            category_code = subtotal_elem.findtext('.//{*}TaxCategory/{*}ID')
            if amount_node is None or category_code is None:
                continue

            amount = amount_node.text

            if amount_node.get('currencyID') and amount_node.get('currencyID') != currency.name:
                continue

            percentage = subtotal_elem.findtext('.//{*}TaxCategory/{*}Percent')
            if percentage is None:
                percentage = subtotal_elem.findtext('.//{*}Percent')
            if ictx.company.vat_disabled and percentage is None and category_code == 'O':
                percentage = 0
            if percentage is None:
                continue

            percentage = float(percentage)
            tax_key = frozendict({
                'category_code': category_code,
                'percentage': percentage,
            })
            tax_values = taxes_values.setdefault(tax_key, {
                'amount_type': 'percent',
                'type_tax_use': ictx.document_type,
                'amount': percentage,
                'ubl_cii_tax_category_code': category_code,
                'tax_amount_currency': 0.0,
                'related_taxes_values': [],
            })
            tax_values['tax_amount_currency'] += ictx.sign * float(amount)


class AllowanceCharges(Reader):
    """ The document allowances and charges, with their tax. """

    def read(self, ictx):
        allowances = ictx.values['allowances'] = []
        charges = ictx.values['charges'] = []
        taxes_values = ictx.values['taxes_values'] = []
        tax_total_values = ictx.values['tax_total_values']

        for element in ictx.tree.iterfind('./{*}AllowanceCharge'):
            reason = element.findtext('./{*}AllowanceChargeReason')
            reason_code = element.findtext('./{*}AllowanceChargeReasonCode')
            charge_indicator = element.findtext('./{*}ChargeIndicator')
            amount_str = element.findtext('./{*}Amount')
            base_amount_str = element.findtext('./{*}BaseAmount')
            multiplier_factor_numeric_str = element.findtext('./{*}MultiplierFactorNumeric')
            percentage_str = element.findtext('./{*}TaxCategory/{*}Percent')
            category_code = element.findtext('./{*}TaxCategory/{*}ID')

            amount = float(amount_str) if amount_str else 0.0

            if not percentage_str:
                continue

            percentage = float(percentage_str)
            allowance_charge_values = {
                'amount': amount,
                'base_amount': float(base_amount_str) if base_amount_str else None,
                'reason': reason,
                'reason_code': reason_code,
                'multiplier_factor_numeric': float(multiplier_factor_numeric_str) if multiplier_factor_numeric_str else None,
                'tax_percentage': percentage,
                'charge_indicator': charge_indicator,
            }

            tax_category_tree = element.find('./{*}TaxCategory')
            tax_values = ictx.reader('tax_category').tax_values(ictx, ictx.values, tax_category_tree)
            if tax_values:
                allowance_charge_values['taxes_values'] = tax_values
                global_tax_values = tax_total_values.get(tax_values['_tax_key'])
                global_tax_values['related_taxes_values'].append(tax_values)

            if charge_indicator.lower() == 'true':
                charges.append(allowance_charge_values)
            else:
                allowances.append(allowance_charge_values)

            # Try to link the allowance / charge with a percentage tax.
            if not category_code:
                continue

            tax_key = frozendict({
                'category_code': category_code,
                'percentage': percentage,
            })
            allowance_charge_values['attempt_tax_values'] = tax_values = {
                'amount_type': 'percent',
                'type_tax_use': ictx.document_type,
                'ubl_cii_tax_category_code': category_code,
                'amount': percentage,
                '_tax_key': tax_key,
            }
            taxes_values.append(tax_values)


class UntaxedAmount(Reader):
    """ Once the invoice is written, a "Rounding" line makes its untaxed amount the one of the document
    (TaxExclusiveAmount and PayableRoundingAmount), when its taxes are complete.
    """

    def read(self, ictx):
        values = ictx.values
        if not values['are_taxes_complete']:
            return

        tax_exclusive_amount = self._tax_exclusive_amount(ictx)
        if tax_exclusive_amount is None:
            return

        currency = ictx.currency
        tax_exclusive_amount = ictx.sign * tax_exclusive_amount
        payable_rounding_amount = ictx.sign * self._payable_rounding_amount(ictx)
        expected_untaxed_amount = tax_exclusive_amount + payable_rounding_amount
        invoice = ictx.invoice
        difference = currency.round(expected_untaxed_amount - invoice.amount_untaxed)
        for line_values in values['lines_collected_values']:
            for charge in line_values['charges']:
                attempt_tax_values = charge.get('attempt_tax_values')
                if attempt_tax_values and attempt_tax_values.get('tax'):
                    difference -= charge['amount']
        if currency.is_zero(difference):
            return

        container = {'records': invoice}
        with (
            invoice._check_balanced(container),
            invoice._disable_discount_precision(),
            invoice._sync_dynamic_lines(container),
        ):
            invoice.invoice_line_ids = [
                Command.create({
                    'display_type': 'product',
                    'name': ictx.env._("Rounding"),
                    'quantity': 1,
                    'price_unit': difference,
                    'tax_ids': [],
                }),
            ]

    def _tax_exclusive_amount(self, ictx):
        """ The untaxed amount of the document as stated in the xml, None if it's not there. """
        tax_exclusive_amount_str = ictx.tree.findtext('./{*}LegalMonetaryTotal/{*}TaxExclusiveAmount')
        return float(tax_exclusive_amount_str) if tax_exclusive_amount_str else None

    def _payable_rounding_amount(self, ictx):
        """ The rounding amount of the document as stated in the xml. """
        return float(ictx.tree.findtext('./{*}LegalMonetaryTotal/{*}PayableRoundingAmount') or 0.0)


# -------------------------------------------------------------------------
# LINES
# -------------------------------------------------------------------------

# The vehicle identifiers of a line or of the document: VIN (fleet.vehicle.vin_sn) or license plate.
VEHICLE_PATHS = [
    # {
    #   'path_type': 'line' or 'move'
    #   'parent_node_path': 'path to the parent node',
    #   'condition': lambda parent_node, node, value: 'where parent_node = parent node, node = node containing VIN Number, value = identifier',
    #   'value_path': 'path to the node where the information is to be found',
    #   'identifier': 'to be used in condition to perform a check, inner tex of a node allowing to identify the node to read',
    #   'linked_field': the field to search in DB (vin_sn, license_plate),
    #   'pattern': if the value to search is not in a field specific to it (with other words like in a description)
    # }
    {'path_type': 'line', 'identifier': 'SerialNumber'},  # VIN in AdditionalItemProperty/Value with AdditionalItemProperty/Name == 'SerialNumber'
    {'path_type': 'line', 'identifier': 'VIN'},  # VIN in AdditionalItemProperty/Value with AdditionalItemProperty/Name == 'VIN'
    {'path_type': 'line', 'identifier': 'PlateNumber', 'linked_field': 'license_plate'},  # LICENSE PLATE in AdditionalItemProperty/Value with AdditionalItemProperty/Name == 'PlateNumber'
    {'path_type': 'line', 'identifier': 'LCPL-NO', 'linked_field': 'license_plate'},  # LICENSE PLATE in AdditionalItemProperty/Value with AdditionalItemProperty/Name == 'LCPL-NO'
    {
        # VIN in Item/Description
        'path_type': 'line',
        'parent_node_path': './{*}Item',
        'condition': lambda parent_node, node, value: True,
        'value_path': './{*}Description',
        'pattern': r'[A-Z0-9]{17}',
    },
    {
        # LICENSE PLATE in Item/Description
        'path_type': 'line',
        'parent_node_path': './{*}Item',
        'condition': lambda parent_node, node, value: True,
        'value_path': './{*}Description',
        'linked_field': 'license_plate',
        'pattern': r'[\dMQOTZ]-?[A-Z]{3}-?\d{3}',  # BE license plate format
    },
    {
        # VIN in AdditionalDocumentReference/ID with schemeID == 'AKG' (1 vin for the whole invoice)
        'path_type': 'move',
        'parent_node_path': './{*}AdditionalDocumentReference',
        'condition': lambda parent_node, node, value: node.get('schemeID') == 'AKG',
        'value_path': './{*}ID',
    },
    {
        # LICENSE PLATE in AdditionalDocumentReference/ID with schemeID == 'ABZ' (1 license plate for the whole invoice)
        'path_type': 'move',
        'parent_node_path': './{*}AdditionalDocumentReference',
        'condition': lambda parent_node, node, value: node.get('schemeID') == 'ABZ',
        'value_path': './{*}ID',
        'linked_field': 'license_plate',
    },
]


class InvoiceLines(Reader):
    """ The lines (InvoiceLine, CreditNoteLine, DebitNoteLine): name, quantity, price, discount, deferred
    dates, and what identifies their product, unit, vehicle and taxes. Each line has its own collected
    values: a copy of the document's with its `line_tree`, `to_write` and `create_values`. The line readers
    of the format then read each line.
    """
    LINE_XPATHS = ('./{*}InvoiceLine', './{*}CreditNoteLine', './{*}DebitNoteLine')

    def read(self, ictx):
        lines_collected_values = ictx.values['lines_collected_values'] = []
        for xpath in self.LINE_XPATHS:
            for line_tree in ictx.tree.iterfind(xpath):
                line_values = {
                    **ictx.values,
                    'line_tree': line_tree,
                    'to_write': {},
                    'create_values': {},
                }
                self._read_line(ictx, line_values)
                line = ImportLine(line_values)
                for line_reader in ictx.format.line_readers.values():
                    line_reader.read(ictx, line)
                lines_collected_values.append(line_values)

    def _read_line(self, ictx, line_values):
        # Extract information about allowance / charges.
        self._add_allowance_charges_values(ictx, line_values)

        # name / quantity / price_unit / discount/ deferred_start_date / deferred_end_date
        self._add_name(ictx, line_values)
        self._add_price_unit_quantity_discount(ictx, line_values)
        self._add_deferred_dates(ictx, line_values)

        # product / product_uom / taxes / accounts /vehicles
        self._add_product_values(ictx, line_values)
        self._add_product_uom_values(ictx, line_values)
        line_values['account_values'] = {}
        self._add_vehicle_values(ictx, line_values)
        self._add_taxes_values(ictx, line_values)

    def _add_allowance_charges_values(self, ictx, line_values):
        line_tree = line_values['line_tree']
        allowances = line_values['allowances'] = []
        charges = line_values['charges'] = []
        for allowance_charge_elem in line_tree.iterfind('./{*}AllowanceCharge'):
            charge_indicator = allowance_charge_elem.findtext('.//{*}ChargeIndicator')
            amount_str = allowance_charge_elem.findtext('.//{*}Amount')
            base_amount_str = allowance_charge_elem.findtext('.//{*}BaseAmount')
            reason = allowance_charge_elem.findtext('.//{*}AllowanceChargeReason')
            reason_code = allowance_charge_elem.findtext('.//{*}AllowanceChargeReasonCode')

            if not amount_str:
                continue

            allowance_charge_values = {
                'amount': float(amount_str),
                'base_amount': float(base_amount_str) if base_amount_str else None,
                'reason': reason,
                'reason_code': reason_code,
            }
            if charge_indicator.lower() == 'true':
                charges.append(allowance_charge_values)
            else:
                allowances.append(allowance_charge_values)

        allowance_elem = line_tree.find('./{*}Price/{*}AllowanceCharge')
        line_values['price_allowance_values'] = {}
        if allowance_elem is not None:
            charge_indicator = allowance_elem.findtext('./{*}ChargeIndicator') or 'false'
            amount_str = allowance_elem.findtext('./{*}Amount')
            base_amount_str = allowance_elem.findtext('./{*}BaseAmount')
            line_values['price_allowance_values'] = {
                'charge_indicator_sign': 1 if charge_indicator.lower() == 'true' else -1,
                'amount': float(amount_str) if amount_str else None,
                'base_amount': float(base_amount_str) if base_amount_str else None,
                'reason': allowance_elem.findtext('./{*}AllowanceChargeReason'),
                'reason_code': allowance_elem.findtext('./{*}AllowanceChargeReasonCode'),
            }

    def _add_name(self, ictx, line_values):
        """ In UBL, both Name and Description elements are optional. An item may contain multiple
        Description elements.
        """
        line_tree = line_values['line_tree']
        line_values['name'] = name = line_tree.findtext('.//{*}Item/{*}Name')
        description_parts = [
            description_elem.text
            for description_elem in line_tree.iterfind('.//{*}Item/{*}Description')
            if description_elem.text
        ]
        description = '\n'.join(description_parts)
        # Preserve both the item name and descriptions in case when no matching product is found,
        # so that importing the UBL document does not result in any information loss.
        # If a matching product is found, the product name part will be removed.
        # See account.edi.common._import_invoice_retrieve_products.
        # Some documents already repeat the item name at the start of the description: don't add it twice.
        if name and description.startswith(f"{name}\n"):
            name_to_write = description
        else:
            name_to_write = '\n'.join(filter(None, [name, description]))

        line_values['to_write']['name'] = name_to_write

    def _base_quantity(self, ictx, line_values):
        """ The quantity 'cbc:PriceAmount' is expressed for, or None when there is none.

        Some formats report 'cbc:PriceAmount' as the price of a single unit whatever
        'cbc:BaseQuantity' is: for those, it must not be used as a divisor.
        """
        base_quantity_str = line_values['line_tree'].findtext('./{*}Price/{*}BaseQuantity')
        return float(base_quantity_str) if base_quantity_str else None

    def _fix_price_unit_quantity_discount(self, ictx, quantity, discount, price_unit, line_extension_amount):
        """ The quantity, discount and price unit to write, given the ones computed from the document. """
        return quantity, discount, price_unit

    def _add_price_unit_quantity_discount(self, ictx, line_values):
        sign = ictx.sign
        line_tree = line_values['line_tree']
        currency = ictx.currency

        line_extension_amount_str = line_tree.findtext('.//{*}LineExtensionAmount')
        price_amount_str = line_tree.findtext('.//{*}Price/{*}PriceAmount')
        invoiced_quantity_str = (
            line_tree.findtext('.//{*}InvoicedQuantity')
            or line_tree.findtext('.//{*}CreditedQuantity')
        )
        line_extension_amount = line_extension_amount_str and float(line_extension_amount_str) * sign
        price_amount = price_amount_str and float(price_amount_str)
        invoiced_quantity = invoiced_quantity_str and float(invoiced_quantity_str) * sign
        base_quantity = self._base_quantity(ictx, line_values)

        total_allowances = sum(allowance['amount'] for allowance in line_values['allowances'])
        total_charges = sum(charge['amount'] for charge in line_values['charges'])
        price_allowance_values = line_values['price_allowance_values']
        price_allowance_base_amount = price_allowance_values.get('base_amount')
        price_allowance_amount = price_allowance_values.get('amount')
        if price_allowance_amount and (price_allowance_charge_indicator_sign := price_allowance_values.get('charge_indicator_sign')):
            price_allowance_amount *= price_allowance_charge_indicator_sign
        subtotal = (line_extension_amount or 0.0) + total_allowances - total_charges

        # Price level.
        # Define at the product level the price for which quantity and how many discount you get
        # by buying it
        if price_amount:
            price_quantity = base_quantity or 1.0
            if price_allowance_base_amount:
                price_discount_amount = price_allowance_base_amount - price_amount
                price_subtotal = price_allowance_base_amount
            elif price_allowance_amount:
                price_discount_amount = -price_allowance_amount
                price_subtotal = price_amount - price_allowance_amount
            else:
                price_discount_amount = 0.0
                price_subtotal = price_amount
        elif price_allowance_base_amount:
            price_subtotal = price_allowance_base_amount
            price_quantity = base_quantity or 1.0
            price_discount_amount = -(price_allowance_amount or 0.0)
        else:
            price_subtotal = 0.0
            price_quantity = 0.0
            price_discount_amount = 0.0

        # Line level.
        if (
            line_extension_amount is not None
            and not invoiced_quantity
        ):
            price_unit = subtotal
            quantity = 1.0
            discount_amount = total_allowances

            # Combine with the price level. Suppose:
            # line_extension_amount = 1000.0
            # price_subtotal = 1250.0
            # price_quantity = 5.0
            # price_discount_amount = 250.0
            # In that case, we want to compute:
            # price_unit = 250.0
            # quantity = 5.0
            # discount_amount = 250.0
            if not currency.is_zero(price_subtotal):
                quantity = subtotal * price_quantity / (price_subtotal - price_discount_amount)
                if quantity:
                    price_unit = (subtotal / quantity) + (price_discount_amount / price_quantity)
                else:
                    price_unit = price_amount
                discount_amount += price_discount_amount * quantity / price_quantity

        elif (
            line_extension_amount is not None
            and invoiced_quantity
        ):
            quantity = invoiced_quantity
            price_unit = subtotal / quantity
            discount_amount = total_allowances

            # Combine with the price level. Suppose:
            # line_extension_amount = 1200.0
            # quantity = 6
            # price_subtotal = 1250.0
            # price_quantity = 5.0
            # price_discount_amount = 50.0
            # In that case, we want to compute:
            # price_unit = 250.0
            # quantity = 6.0
            # discount_amount = 300.0
            if not currency.is_zero(price_subtotal):
                price_unit = price_subtotal / price_quantity
                discount_amount += price_discount_amount * quantity / price_quantity
        else:
            quantity = 0.0
            price_unit = 0.0
            discount_amount = total_allowances

            # Combine with the price level.
            if not currency.is_zero(price_subtotal):
                price_unit = price_subtotal / price_quantity
                quantity = price_quantity
                discount_amount += price_discount_amount

        # Extra charges.
        price_unit += total_charges / (quantity or 1.0)

        # Turn discount_amount to a percentage
        gross_subtotal = price_unit * quantity
        discount = (discount_amount * 100 / gross_subtotal) if gross_subtotal else 0.0

        quantity, discount, price_unit = self._fix_price_unit_quantity_discount(ictx, quantity, discount, price_unit, line_extension_amount)

        to_write = line_values['to_write']
        to_write['quantity'] = quantity
        to_write['price_unit'] = price_unit
        to_write['discount'] = discount

    def _add_deferred_dates(self, ictx, line_values):
        if not ictx.builder.module_installed('account_accountant'):
            return

        line_tree = line_values['line_tree']
        start_date_str = line_tree.findtext('./{*}InvoicePeriod/{*}StartDate')
        end_date_str = line_tree.findtext('./{*}InvoicePeriod/{*}EndDate')
        if start_date_str and end_date_str:
            to_write = line_values['to_write']
            if "deferred_start_date" in ictx.env["account.move.line"]._fields:
                # only checking the existence of the first of the enterprise fields
                to_write['deferred_start_date'] = fields.Date.from_string(start_date_str)
                to_write['deferred_end_date'] = fields.Date.from_string(end_date_str)

    def _add_product_values(self, ictx, line_values):
        line_tree = line_values['line_tree']
        partner = line_values.get('customer_values', {}).get('customer')
        sellers_item_id = line_tree.findtext('.//{*}Item/{*}SellersItemIdentification/{*}ID')
        buyers_item_id = line_tree.findtext('.//{*}Item/{*}BuyersItemIdentification/{*}ID')
        standard_item_id = line_tree.findtext('.//{*}Item/{*}StandardItemIdentification/{*}ID[@schemeID="0160"]')

        product_values = line_values['product_values'] = {
            'barcode': standard_item_id,
            'default_code': sellers_item_id or buyers_item_id,
            'name': line_tree.findtext('.//{*}Item/{*}Name'),
            'sellers_item_id': sellers_item_id,
            'buyers_item_id': buyers_item_id,
            'standard_item_id': standard_item_id,
            'vendor_partner_id': partner.commercial_partner_id.id if partner else None,
        }

        # CommodityClassification
        for commodity_tree in line_tree.findall('./{*}Item/{*}CommodityClassification/{*}ItemClassificationCode'):
            list_id = commodity_tree.attrib.get('listID')
            code = commodity_tree.text
            if not list_id or not code:
                continue

            if list_id == 'HS':
                product_values['intrastat_code'] = code
            elif list_id == 'TST':
                product_values['unspsc_code'] = code
            elif list_id == 'STI':
                product_values['l10n_ro_cpv_code'] = code
            elif list_id == 'CG':
                product_values['cg_item_classification_code'] = code

    def _add_product_uom_values(self, ictx, line_values):
        line_tree = line_values['line_tree']
        product_uom_values = line_values['product_uom_values'] = {}

        quantity_node = line_tree.find('.//{*}InvoicedQuantity')
        if quantity_node is None:
            quantity_node = line_tree.find('.//{*}CreditedQuantity')
        if quantity_node is not None:
            if uom_code := quantity_node.attrib.get('unitCode'):
                product_uom_values['uom_code'] = uom_code

    def _add_vehicle_values(self, ictx, line_values):
        default_parent_node_path = './{*}Item/{*}AdditionalItemProperty'
        default_value_path = './{*}Value'
        default_linked_field = 'vin_sn'

        def default_condition(parent_node, node, value):
            return parent_node.findtext('./{*}Name') == value

        results = defaultdict(set)  # {field (vin_sn|license_plate): {'AZERTYUIOP', 'POIUYTREZA'}}
        for path in VEHICLE_PATHS:
            local_tree = ictx.tree if path['path_type'] == 'move' else line_values['line_tree']
            parent_nodes = local_tree.findall(path.get('parent_node_path', default_parent_node_path))
            for parent_node in parent_nodes:
                value_node = parent_node.find(path.get('value_path', default_value_path))
                if value_node is None or not path.get('condition', default_condition)(parent_node, value_node, path.get('identifier', '')):
                    continue
                value = value_node.text
                if value is None:
                    continue
                if path.get('pattern'):
                    # we need to find the car identifier in the node
                    if candidates := re.findall(path['pattern'], value or ''):
                        results[path.get('linked_field', default_linked_field)].update(candidates)
                else:
                    # the car identifier is the full text of the node
                    results[path.get('linked_field', default_linked_field)].add(value)

        if not results or any(len(vals) != 1 for vals in results.values()):
            return

        line_values['vehicle_values'] = tuple((field, value.pop()) for field, value in results.items())

    def _charge_tax_values(self, ictx, line_values, charge):
        """ A fixed tax reported as a charge (AEO) of the line. """
        discount_precision_digits = ictx.env['decimal.precision'].precision_get('Discount')
        if (
            charge['reason_code'] != 'AEO'
            # Since a fixed tax is not affected by the discount, if the discount is 100.0,
            # we don't search for a matching tax since it will create a tax amount that is not expected
            # for the document.
            or not float_compare(line_values['to_write']['discount'], 100.0, precision_digits=discount_precision_digits)
        ):
            return None

        fixed_tax_amount = charge['amount'] / line_values['to_write']['quantity']
        charge['attempt_tax_values'] = tax_values = {
            'name': charge['reason'],
            'amount_type': 'fixed',
            'type_tax_use': ictx.document_type,
            'amount': fixed_tax_amount,
            'tax_amount_currency': fixed_tax_amount,
        }
        return tax_values

    def _add_taxes_values(self, ictx, line_values):
        line_tree = line_values['line_tree']
        taxes_values = line_values['taxes_values'] = []
        tax_total_values = line_values['tax_total_values']

        # Percentage taxes.
        for tax_category_tree in line_tree.findall('.//{*}Item/{*}ClassifiedTaxCategory'):
            tax_values = ictx.reader('tax_category').tax_values(ictx, line_values, tax_category_tree)
            if tax_values:
                taxes_values.append(tax_values)
                global_tax_values = tax_total_values.get(tax_values['_tax_key'])
                global_tax_values['related_taxes_values'].append(tax_values)

        # Fixed taxes.
        for charge in line_values['charges']:
            if tax_values := self._charge_tax_values(ictx, line_values, charge):
                taxes_values.append(tax_values)

    def optional_fields(self, ictx, line_values):
        """ The Studio fields `x_studio_peppol_*` of a vendor bill line (see
        account.edi.common._import_invoice_line_add_optional_fields).
        """
        invoice = ictx.invoice
        if not invoice.is_purchase_document():
            return {}

        line_fields = {}
        if invoice.move_type == 'in_invoice':
            line_fields = PEPPOL_INVOICE_OPTIONAL_LINE_FIELDS
        elif invoice.move_type == 'in_refund':
            line_fields = PEPPOL_CREDIT_NOTE_OPTIONAL_LINE_FIELDS

        vals = {}
        AccountMoveLine = ictx.env['account.move.line']
        for field_name, config in line_fields.items():
            node_value = ictx.builder._find_value('.//' + '/'.join(config.get('path')), line_values['line_tree'])
            field = AccountMoveLine._fields.get(field_name)
            if not field or field.type not in config['supported_types'] or not node_value:
                continue
            vals[field_name] = node_value
        return vals


# -------------------------------------------------------------------------
# PIPELINE
# -------------------------------------------------------------------------

class InvoiceImport:
    """ Imports a document into an invoice without lines: the readers of the format read the document,
    the helpers of account.edi.common (on the builder) find the records and write the invoice.
    """

    # The readers run by the pipeline itself; the others are run before the invoice is written.
    READERS = (
        'document_sign', 'partner_bank', 'customer', 'issue_date', 'due_date', 'currency', 'reference',
        'invoice_origin', 'narration', 'payment_reference', 'delivery_date', 'studio_fields', 'incoterm',
        'prepaid_amount', 'tax_totals', 'allowance_charges', 'lines', 'untaxed_amount',
    )

    def run(self, fmt, builder, invoice, file_data):
        values = builder._import_init_collected_values(invoice, file_data)
        ictx = XmlImportContext(fmt, builder, values)

        def read(*names):
            # A format may not read every part (e.g. a CII document has no incoterm).
            for name in names:
                if reader := fmt.readers.get(name):
                    reader.read(ictx)

        read('document_sign')
        builder._import_invoice_update_move_type(values)

        # Bank values are required for retrieving the partner via their bank account number
        read('partner_bank')

        # partner_id.
        read('customer')
        builder._import_retrieve_customer(values)
        builder._import_create_missing_customer(values)

        # invoice_date / invoice_date_due
        read('issue_date', 'due_date')

        # currency_id.
        read('currency')
        builder._import_invoice_add_currency(values)

        # partner_bank_id
        builder._import_retrieve_partner_bank(values)

        # ref / invoice_origin / narration / payment_reference / delivery_date / optional fields / invoice_incoterm_id
        read('reference', 'invoice_origin', 'narration', 'payment_reference', 'delivery_date', 'studio_fields', 'incoterm')

        # Prepaid / rounding amounts / Tax total values / allowance and charges.
        read('prepaid_amount', 'tax_totals', 'allowance_charges')

        # Invoice lines values.
        read('lines')
        builder._import_invoice_predict_values(values)
        builder._import_invoice_retrieve_products(values)
        builder._import_invoice_retrieve_product_uoms(values)
        builder._import_invoice_retrieve_accounts(values)
        builder._import_invoice_retrieve_analytic_distribution(values)
        builder._import_invoice_retrieve_taxes(values)
        builder._import_invoice_retrieve_vehicles(values)
        builder._import_invoice_add_base_lines(values)

        # The readers of the format, e.g. its own fields of the invoice.
        read(*(name for name, reader in fmt.readers.items() if name not in self.READERS and isinstance(reader, Reader)))

        # End the invoice.
        builder._import_invoice_write_collected_values(values)
        builder._import_invoice_fix_taxes_amounts(values)
        read('untaxed_amount')
        builder._import_invoice_post_processing(values)
        for reader in fmt.readers.values():
            if isinstance(reader, Reader):
                reader.post_process(ictx)


# The readers of a UBL invoice or credit note, as defined by UBL 2.1 and EN 16931.
UBL_READERS = {
    'document_sign': DocumentSign(),
    'partner_bank': PartnerBank(),
    'customer': CustomerParty(),
    'issue_date': IssueDate(),
    'due_date': DueDate(),
    'currency': Currency(),
    'reference': Reference(),
    'invoice_origin': InvoiceOrigin(),
    'narration': Narration(),
    'payment_reference': PaymentReference(),
    'delivery_date': DeliveryDate(),
    'studio_fields': StudioFields(),
    'incoterm': Incoterm(),
    'prepaid_amount': PrepaidAmount(),
    'tax_category': TaxCategoryValues(),
    'tax_totals': TaxTotals(),
    'allowance_charges': AllowanceCharges(),
    'lines': InvoiceLines(),
    'untaxed_amount': UntaxedAmount(),
}
