"""The readers of a CrossIndustryInvoice (Factur-X / ZUGFeRD), as reading.py has the UBL ones.

They have the names of the UBL readers, so that InvoiceImport runs them in the same order. A CII document
has no Studio fields nor incoterm: CII_READERS has no 'studio_fields' nor 'incoterm' reader.
"""
from datetime import datetime

from odoo.tools import formatLang, frozendict

from odoo.addons.account_edi_ubl_cii.ubl_format import reading
from odoo.addons.account_edi_ubl_cii.ubl_format.reading import Reader

DEFAULT_CII_DATE_FORMAT = '%Y%m%d'

SETTLEMENT = './{*}SupplyChainTradeTransaction/{*}ApplicableHeaderTradeSettlement'


def parse_date(date_str):
    """ A udt:DateTimeString in the format 102 (CCYYMMDD). """
    return datetime.strptime(date_str.strip(), DEFAULT_CII_DATE_FORMAT)


def invoice_predictive(ictx, values):
    """ What predicts the product, the account or the tax of a line from its name and the partner. """
    partner = values.get('customer_values', {}).get('customer')
    return {
        'invoice': ictx.invoice,
        'name': values['to_write'].get('name'),
        'partner': partner or ictx.env['res.partner'],
    }


# -------------------------------------------------------------------------
# HEADER
# -------------------------------------------------------------------------

class CiiDocumentSign(reading.DocumentSign):
    """ An invoice (380) or a credit note (381); a credit note may also be an invoice with a negative
    grand total: its quantities and amounts are then reverted.
    """

    @staticmethod
    def amount_sign(tree):
        move_type_code = tree.find('.//{*}ExchangedDocument/{*}TypeCode')
        if move_type_code is None:
            return None, None
        if move_type_code.text in ['381', '261', '503']:
            return 'refund', 1
        if move_type_code.text in ['380', '386', '389', '527']:
            amount_node = tree.find('.//{*}SpecifiedTradeSettlementHeaderMonetarySummation/{*}GrandTotalAmount')
            if amount_node is not None and float(amount_node.text) < 0:
                return 'refund', -1
            return 'invoice', 1
        return None, None


class CiiIssueDate(Reader):

    def read(self, ictx):
        if issue_date_str := ictx.tree.findtext('./{*}ExchangedDocument/{*}IssueDateTime/{*}DateTimeString'):
            ictx.to_write['invoice_date'] = parse_date(issue_date_str)


class CiiDueDate(Reader):

    def read(self, ictx):
        if invoice_date_due_str := ictx.tree.findtext('.//{*}SpecifiedTradePaymentTerms/{*}DueDateDateTime/{*}DateTimeString'):
            ictx.to_write['invoice_date_due'] = parse_date(invoice_date_due_str)


class CiiCurrency(Reader):

    def read(self, ictx):
        ictx.values['currency_values'] = {'currency_code': ictx.tree.findtext('.//{*}InvoiceCurrencyCode')}


class CiiReference(Reader):
    """ The number of the document (BT-1): the reference of the invoice. """

    def read(self, ictx):
        if ref := ictx.tree.findtext('./{*}ExchangedDocument/{*}ID'):
            ictx.to_write['ref'] = ref


class CiiInvoiceOrigin(Reader):
    """ The purchase order reference (BT-13). """

    def read(self, ictx):
        if invoice_origin := ictx.tree.findtext('.//{*}BuyerOrderReferencedDocument/{*}IssuerAssignedID'):
            ictx.to_write['invoice_origin'] = invoice_origin


class CiiNarration(Reader):
    """ The notes (BG-1), each one prefixed by its subject code (BT-21). """

    def read(self, ictx):
        notes = []
        for node in ictx.tree.findall('./{*}ExchangedDocument/{*}IncludedNote'):
            note = ""
            if code := node.findtext('./{*}SubjectCode'):
                note += code + ": "
            if content := node.findtext('./{*}Content'):
                note += content
            if note:
                notes.append(note)

        if narration := ''.join(f'<p>{note}</p>' for note in notes):
            ictx.to_write['narration'] = narration


class CiiPaymentReference(Reader):

    def read(self, ictx):
        if payment_reference := ictx.tree.findtext('.//{*}ApplicableHeaderTradeSettlement/{*}PaymentReference'):
            ictx.to_write['payment_reference'] = payment_reference


class CiiDeliveryDate(Reader):

    def read(self, ictx):
        if delivery_date_str := ictx.tree.findtext('.//{*}ActualDeliverySupplyChainEvent/{*}OccurrenceDateTime/{*}DateTimeString'):
            ictx.to_write['delivery_date'] = parse_date(delivery_date_str)


class CiiPrepaidAmount(Reader):

    def read(self, ictx):
        prepaid_amount_str = ictx.tree.findtext('.//{*}SpecifiedTradeSettlementHeaderMonetarySummation/{*}TotalPrepaidAmount')
        prepaid_amount = ictx.sign * float(prepaid_amount_str or 0.0)
        if ictx.currency.is_zero(prepaid_amount):
            return

        ictx.values['prepaid_amount'] = prepaid_amount
        formatted_prepaid_amount = formatLang(ictx.env, prepaid_amount, currency_obj=ictx.currency)
        ictx.logs.append(ictx.env._("A payment of %s was detected.", formatted_prepaid_amount))


# -------------------------------------------------------------------------
# PARTIES
# -------------------------------------------------------------------------

class CiiPartnerBank(Reader):
    """ The accounts of the payee (BT-84): they also help finding the partner. """

    def read(self, ictx):
        account_numbers = set()
        for node in ictx.tree.findall('.//{*}SpecifiedTradeSettlementPaymentMeans/{*}PayeePartyCreditorFinancialAccount'):
            if account_number := node.findtext('./{*}IBANID') or node.findtext('./{*}ProprietaryID'):
                account_numbers.add(account_number)
        ictx.values['partner_bank_values'] = {'account_numbers': account_numbers}


class CiiTradeParty(reading.CustomerParty):
    """ The partner of the invoice: the buyer of an invoice, the seller of a vendor bill. """

    def read(self, ictx):
        customer_values = ictx.values['customer_values'] = {}
        party_node = self._party_node(ictx)
        if party_node is None:
            return

        for key, xpath in (
            ('name', "./{*}Name"),
            ('phone', ".//{*}TelephoneUniversalCommunication/{*}CompleteNumber"),
            ('email', ".//{*}EmailURIUniversalCommunication/{*}URIID"),
            ('zip', ".//{*}PostcodeCode"),
            ('street', ".//{*}LineOne"),
            ('street2', ".//{*}LineTwo"),
            ('city', ".//{*}CityName"),
            ('country_code', ".//{*}CountryID"),
            ('vat', './{*}SpecifiedTaxRegistration/{*}ID[@schemeID="VA"]'),
        ):
            customer_values[key] = None
            if (node := party_node.find(xpath)) is not None:
                customer_values[key] = node.text

        # Peppol EAS/Endpoint.
        if (node := party_node.find(".//{*}URIUniversalCommunication/{*}URIID")) is not None:
            customer_values['routing_endpoint'] = node.text
            if routing_scheme := node.attrib.get('schemeID'):
                customer_values['routing_scheme'] = routing_scheme

        # fallback to an unqualified tax registration only when no VA entry was found
        if not customer_values['vat']:
            nodes = [
                node for node in party_node.findall('./{*}SpecifiedTaxRegistration/{*}ID')
                if not node.attrib
            ]
            if nodes:
                customer_values['vat'] = nodes[0].text

    def _party_tag(self, ictx):
        return "BuyerTradeParty" if ictx.document_type == 'sale' else "SellerTradeParty"

    def _party_node(self, ictx):
        return ictx.tree.find(f".//{{*}}ApplicableHeaderTradeAgreement/{{*}}{self._party_tag(ictx)}")

    def search_plan(self, ictx):
        ResPartner = ictx.env['res.partner']
        return [
            ResPartner._import_retrieve_customer_from_vat,
            ResPartner._import_retrieve_customer_from_additional_identifiers,
            ResPartner._import_retrieve_customer_from_routing_identifier,
            ResPartner._import_retrieve_customer_from_email,
            ResPartner._import_retrieve_customer_from_phone,
            ResPartner._import_retrieve_customer_from_name,
        ]

    def partner_create_values(self, ictx, partner_create_values):
        """ The partner created when none is found also gets the electronic address of the party. """
        customer_values = ictx.values['customer_values']
        if (
            (routing_scheme := customer_values.get('routing_scheme'))
            and (routing_endpoint := customer_values.get('routing_endpoint'))
        ):
            partner_create_values['routing_scheme'] = routing_scheme
            partner_create_values['routing_endpoint'] = routing_endpoint
        return partner_create_values


# -------------------------------------------------------------------------
# TAXES AND ALLOWANCES/CHARGES
# -------------------------------------------------------------------------

class CiiTaxCategoryValues(reading.TaxCategoryValues):
    """ The tax a CategoryTradeTax or an ApplicableTradeTax designates (category code and percentage),
    among the ones of the tax totals.
    """

    def tax_values(self, ictx, values, tax_category_tree):
        percentage = tax_category_tree.findtext('./{*}RateApplicablePercent')
        category_code = tax_category_tree.findtext('./{*}CategoryCode')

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

        tax_values = {
            'amount_type': global_tax_values['amount_type'],
            'type_tax_use': global_tax_values['type_tax_use'],
            'amount': global_tax_values['amount'],
            'ubl_cii_tax_category_code': global_tax_values['ubl_cii_tax_category_code'],
            '_tax_key': tax_key,
        }
        if values.get('customer_values', {}).get('customer') and values['to_write'].get('name'):
            tax_values['invoice_predictive'] = invoice_predictive(ictx, values)
        return tax_values


class CiiTaxTotals(Reader):
    """ The VAT breakdown (BG-23): the taxes of the document, by category and rate, and their amounts. """

    def read(self, ictx):
        taxes_values = ictx.values['tax_total_values'] = {}
        for subtotal_elem in ictx.tree.findall('.//{*}ApplicableHeaderTradeSettlement/{*}ApplicableTradeTax'):
            amount = subtotal_elem.findtext('./{*}CalculatedAmount')
            category_code = subtotal_elem.findtext('./{*}CategoryCode')
            if amount is None or category_code is None:
                continue

            percentage = subtotal_elem.findtext('./{*}RateApplicablePercent')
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


class CiiAllowanceCharges(Reader):
    """ The document allowances (BG-20) and charges (BG-21), with their tax. """

    def read(self, ictx):
        allowances = ictx.values['allowances'] = []
        charges = ictx.values['charges'] = []
        tax_total_values = ictx.values['tax_total_values']

        for element in ictx.tree.iterfind(f'{SETTLEMENT}/{{*}}SpecifiedTradeAllowanceCharge'):
            reason = element.findtext('./{*}Reason')
            reason_code = element.findtext('./{*}ReasonCode')
            charge_indicator = element.findtext('./{*}ChargeIndicator/{*}Indicator')
            amount_str = element.findtext('./{*}ActualAmount')
            base_amount_str = element.findtext('./{*}BasisAmount')
            multiplier_factor_numeric_str = element.findtext('./{*}CalculationPercent')
            percentage_str = element.findtext('./{*}CategoryTradeTax/{*}RateApplicablePercent')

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

            tax_category_tree = element.find('./{*}CategoryTradeTax')
            tax_values = ictx.reader('tax_category').tax_values(ictx, ictx.values, tax_category_tree)
            if tax_values:
                allowance_charge_values['taxes_values'] = tax_values
                global_tax_values = tax_total_values.get(tax_values['_tax_key'])
                global_tax_values['related_taxes_values'].append(tax_values)

            if charge_indicator.lower() == 'true':
                charges.append(allowance_charge_values)
            else:
                allowances.append(allowance_charge_values)


class CiiUntaxedAmount(reading.UntaxedAmount):
    """ The untaxed amount of the document: TaxBasisTotalAmount (BT-109) and RoundingAmount (BT-114). """

    def _tax_exclusive_amount(self, ictx):
        tax_exclusive_amount_str = ictx.tree.findtext('.//{*}SpecifiedTradeSettlementHeaderMonetarySummation/{*}TaxBasisTotalAmount')
        return float(tax_exclusive_amount_str) if tax_exclusive_amount_str else None

    def _payable_rounding_amount(self, ictx):
        return float(ictx.tree.findtext('.//{*}SpecifiedTradeSettlementHeaderMonetarySummation/{*}RoundingAmount') or 0.0)


# -------------------------------------------------------------------------
# LINES
# -------------------------------------------------------------------------

class CiiInvoiceLines(reading.InvoiceLines):
    """ The lines (BG-25): name, quantity, price, discount, deferred dates, and what identifies their
    product, unit and taxes.
    """
    LINE_XPATHS = ('./{*}SupplyChainTradeTransaction/{*}IncludedSupplyChainTradeLineItem',)

    def _read_line(self, ictx, line_values):
        # allowance / charges of the line
        self._add_allowance_charges_values(ictx, line_values)

        # name / quantity / price_unit / discount / deferred_start_date / deferred_end_date
        self._add_name(ictx, line_values)
        self._add_price_unit_quantity_discount(ictx, line_values)
        self._add_deferred_dates(ictx, line_values)

        # product / product_uom / taxes
        self._add_product_values(ictx, line_values)
        self._add_product_uom_values(ictx, line_values)
        line_values['account_values'] = {'invoice_predictive': invoice_predictive(ictx, line_values)}
        self._add_taxes_values(ictx, line_values)

    def _add_allowance_charges_values(self, ictx, line_values):
        line_tree = line_values['line_tree']
        allowances = line_values['allowances'] = []
        charges = line_values['charges'] = []
        for allowance_charge_elem in line_tree.iterfind('.//{*}SpecifiedTradeAllowanceCharge'):
            charge_indicator = allowance_charge_elem.findtext('.//{*}ChargeIndicator/{*}Indicator')
            amount_str = allowance_charge_elem.findtext('.//{*}ActualAmount')
            base_amount_str = allowance_charge_elem.findtext('.//{*}BasisAmount')
            reason = allowance_charge_elem.findtext('.//{*}Reason')
            reason_code = allowance_charge_elem.findtext('.//{*}ReasonCode')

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

        allowance_elem = line_tree.find('.//{*}GrossPriceProductTradePrice/{*}AppliedTradeAllowanceCharge')
        line_values['price_allowance_values'] = {}
        if allowance_elem is not None:
            charge_indicator = allowance_elem.findtext('./{*}ChargeIndicator/{*}Indicator') or 'false'
            amount_str = allowance_elem.findtext('./{*}ActualAmount')
            base_amount_str = allowance_elem.findtext('./{*}BasisAmount')
            line_values['price_allowance_values'] = {
                'charge_indicator_sign': 1 if charge_indicator.lower() == 'true' else -1,
                'amount': float(amount_str) if amount_str else None,
                'base_amount': float(base_amount_str) if base_amount_str else None,
                'reason': allowance_elem.findtext('./{*}AllowanceChargeReason'),
                'reason_code': allowance_elem.findtext('./{*}AllowanceChargeReasonCode'),
            }

    def _add_name(self, ictx, line_values):
        line_tree = line_values['line_tree']
        name = line_values['name'] = (
            line_tree.findtext('.//{*}SpecifiedTradeProduct/{*}Description')
            or line_tree.findtext('.//{*}SpecifiedTradeProduct/{*}Name')
        )
        if name:
            line_values['to_write']['name'] = name

    def _add_price_unit_quantity_discount(self, ictx, line_values):
        line_tree = line_values['line_tree']
        currency = ictx.currency
        sign = ictx.sign

        line_total_amount_str = line_tree.findtext('.//{*}SpecifiedTradeSettlementLineMonetarySummation/{*}LineTotalAmount')
        price_amount_str = line_tree.findtext('.//{*}NetPriceProductTradePrice/{*}ChargeAmount')
        billed_quantity_str = line_tree.findtext('.//{*}BilledQuantity')
        base_quantity_str = (
            line_tree.findtext('.//{*}GrossPriceProductTradePrice/{*}BasisQuantity')
            or line_tree.findtext(".//{*}NetPriceProductTradePrice/{*}BasisQuantity")
        )

        line_total_amount = line_total_amount_str and float(line_total_amount_str) * sign
        price_amount = price_amount_str and float(price_amount_str)
        billed_quantity = billed_quantity_str and float(billed_quantity_str) * sign
        base_quantity = base_quantity_str and float(base_quantity_str)

        total_allowances = sum(allowance['amount'] for allowance in line_values['allowances'])
        total_charges = sum(charge['amount'] for charge in line_values['charges'])
        price_allowance_values = line_values.get('price_allowance_values', {})
        price_allowance_base_amount = price_allowance_values.get('base_amount')
        price_allowance_amount = price_allowance_values.get('amount')
        if price_allowance_amount and (price_allowance_charge_indicator_sign := price_allowance_values.get('charge_indicator_sign')):
            price_allowance_amount *= price_allowance_charge_indicator_sign
        subtotal = (line_total_amount or 0.0) + total_allowances - total_charges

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
                price_subtotal = price_amount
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
            line_total_amount is not None
            and not billed_quantity
        ):
            price_unit = subtotal
            quantity = 1.0
            discount_amount = total_allowances

            # Combine with the price level. Suppose:
            # line_total_amount = 1000.0
            # price_subtotal = 1250.0
            # price_quantity = 5.0
            # price_discount_amount = 250.0
            # In that case, we want to compute:
            # price_unit = 250.0
            # quantity = 5.0
            # discount_amount = 250.0
            if not currency.is_zero(price_subtotal):
                quantity = subtotal * price_quantity / price_subtotal
                if quantity:
                    price_unit = (subtotal / quantity) + (price_discount_amount / price_quantity)
                else:
                    price_unit = price_amount
                discount_amount += price_discount_amount * quantity / price_quantity

        elif (
            line_total_amount
            and billed_quantity
        ):
            quantity = billed_quantity
            price_unit = subtotal / quantity
            discount_amount = total_allowances

            # Combine with the price level. Suppose:
            # line_total_amount = 1200.0
            # quantity = 6
            # price_subtotal = 1250.0
            # price_quantity = 5.0
            # price_discount_amount = 50.0
            # In that case, we want to compute:
            # price_unit = 250.0
            # quantity = 6.0
            # discount_amount = 300.0
            if not currency.is_zero(price_subtotal):
                price_unit = (price_subtotal + price_discount_amount) / price_quantity
                line_price_discount_amount = price_discount_amount * quantity / price_quantity

                line_total_discount_amount = (price_unit * quantity) - subtotal
                rounding_tolerance = max(currency.rounding, 0.01) * abs(quantity) / price_quantity
                if price_discount_amount and currency.compare_amounts(abs(line_total_discount_amount - line_price_discount_amount), rounding_tolerance) <= 0:
                    line_price_discount_amount = line_total_discount_amount
                discount_amount += line_price_discount_amount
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

        # TODO remove this when France enforce stricter rules
        quantity, discount, price_unit = ictx.builder._import_fix_line_price_unit_quantity_discount(quantity, discount, price_unit, line_total_amount, currency)

        to_write = line_values['to_write']
        to_write['quantity'] = quantity
        to_write['price_unit'] = price_unit
        to_write['discount'] = discount

    def _add_deferred_dates(self, ictx, line_values):
        if not ictx.builder.module_installed('account_accountant'):
            return

        line_tree = line_values['line_tree']
        start_date_str = line_tree.findtext('.//{*}BillingSpecifiedPeriod/{*}StartDateTime/{*}DateTimeString')
        end_date_str = line_tree.findtext('.//{*}BillingSpecifiedPeriod/{*}EndDateTime/{*}DateTimeString')
        # only checking the existence of the first of the enterprise fields
        if start_date_str and end_date_str and 'deferred_start_date' in ictx.env['account.move.line']._fields:
            to_write = line_values['to_write']
            to_write['deferred_start_date'] = parse_date(start_date_str)
            to_write['deferred_end_date'] = parse_date(end_date_str)

    def _add_product_values(self, ictx, line_values):
        line_tree = line_values['line_tree']
        line_values['product_values'] = {
            'default_code': line_tree.findtext('.//{*}SpecifiedTradeProduct/{*}SellerAssignedID'),
            'name': line_tree.findtext('.//{*}SpecifiedTradeProduct/{*}Name'),
            'barcode': line_tree.findtext('.//{*}SpecifiedTradeProduct/{*}GlobalID[@schemeID="0160"]'),
            'invoice_predictive': invoice_predictive(ictx, line_values),
        }

    def _add_product_uom_values(self, ictx, line_values):
        product_uom_values = line_values['product_uom_values'] = {}
        quantity_node = line_values['line_tree'].find('.//{*}SpecifiedLineTradeDelivery/{*}BilledQuantity')
        if quantity_node is not None and (uom_code := quantity_node.attrib.get('unitCode')):
            product_uom_values['uom_code'] = uom_code

    def _charge_tax_values(self, ictx, line_values, charge):
        """ A recycling contribution (AEO) is a fixed tax of the line. """
        if charge['reason_code'] != 'AEO':
            return None

        fixed_tax_amount = charge['amount'] / line_values['to_write']['quantity']
        charge['attempt_tax_values'] = tax_values = {
            'name': charge['reason'],
            'amount_type': 'fixed',
            'type_tax_use': ictx.document_type,
            'amount': fixed_tax_amount,
            'tax_amount_currency': fixed_tax_amount,
        }
        if line_values.get('customer_values', {}).get('customer') and line_values['to_write'].get('name'):
            tax_values['invoice_predictive'] = invoice_predictive(ictx, line_values)
        return tax_values

    def _add_taxes_values(self, ictx, line_values):
        taxes_values = line_values['taxes_values'] = []
        tax_total_values = line_values['tax_total_values']

        # Percentage taxes.
        for tax_category_tree in line_values['line_tree'].findall('./{*}SpecifiedLineTradeSettlement/{*}ApplicableTradeTax'):
            if tax_values := ictx.reader('tax_category').tax_values(ictx, line_values, tax_category_tree):
                taxes_values.append(tax_values)
                tax_total_values.get(tax_values['_tax_key'])['related_taxes_values'].append(tax_values)

        # Fixed taxes.
        for charge in line_values['charges']:
            if tax_values := self._charge_tax_values(ictx, line_values, charge):
                taxes_values.append(tax_values)

    def optional_fields(self, ictx, line_values):
        """ A CII document has no Studio fields. """
        return {}


# The readers of a CrossIndustryInvoice, as defined by EN 16931 and Factur-X.
CII_READERS = {
    'document_sign': CiiDocumentSign(),
    'partner_bank': CiiPartnerBank(),
    'customer': CiiTradeParty(),
    'issue_date': CiiIssueDate(),
    'due_date': CiiDueDate(),
    'currency': CiiCurrency(),
    'reference': CiiReference(),
    'invoice_origin': CiiInvoiceOrigin(),
    'narration': CiiNarration(),
    'payment_reference': CiiPaymentReference(),
    'delivery_date': CiiDeliveryDate(),
    'prepaid_amount': CiiPrepaidAmount(),
    'tax_category': CiiTaxCategoryValues(),
    'tax_totals': CiiTaxTotals(),
    'allowance_charges': CiiAllowanceCharges(),
    'lines': CiiInvoiceLines(),
    'untaxed_amount': CiiUntaxedAmount(),
}
