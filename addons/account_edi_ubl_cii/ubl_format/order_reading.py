"""Import of a Peppol BIS Ordering 3 order (T01) into a sale or a purchase order, with the readers of its
format, as reading.py imports an invoice.

The base readers read what doesn't depend on the order model: its date, note, payment terms and currency.
The sale and purchase order formats add the readers of their partner and references, of the lines and of
the document allowances and charges, with the fields and taxes of their order model.

* Documentation of the Order transaction (T01): https://docs.peppol.eu/poacc/upgrade-3/syntax/Order/tree/
"""
import re

from markupsafe import Markup

from odoo import Command
from odoo.tools import float_compare, float_is_zero
from odoo.tools.partner_identifiers import get_tin_metadata_of_country

from odoo.addons.account_edi_ubl_cii.ubl_format.reading import (
    ImportLine,
    Reader,
    XmlImportContext,
)


class OrderImport:
    """ Fills an order from a document: the readers of the format, in their order, write their values in
    `ictx.to_write` and their lines in `ictx.values['order_lines']`, then the order is written.
    """

    def run(self, fmt, builder, order, file_data):
        if not order:
            return
        ictx = XmlImportContext(fmt, builder, {
            'tree': file_data['xml_tree'],
            'order': order,
            'company': order.company_id,
            'to_write': {},
            'order_lines': [],
            'logs': [],
        })
        readers = [reader for reader in fmt.readers.values() if isinstance(reader, Reader)]
        for reader in readers:
            reader.read(ictx)
        ictx.to_write['order_line'] = [Command.create(line_vals) for line_vals in ictx.values['order_lines']]

        order.write(ictx.to_write)
        env = builder.env
        order.message_post(body=Markup("<strong>%s</strong>") % env._("Format used to import the document: %s", builder._description))
        if logs := ictx.logs:
            order._create_activity_set_details(Markup("<ul>%s</ul>") % Markup().join(Markup("<li>%s</li>") % log for log in logs))
        for reader in readers:
            reader.post_process(ictx)


# -------------------------------------------------------------------------
# HEADER
# -------------------------------------------------------------------------

class OrderDate(Reader):

    def read(self, ictx):
        # FIXME: the first EndDate of the document is the end of its validity period (ValidityPeriod/EndDate)
        # when there is one, not the date of the order (IssueDate).
        ictx.to_write['date_order'] = ictx.tree.findtext('.//{*}EndDate') or ictx.tree.findtext('.//{*}IssueDate')


class OrderNote(Reader):

    def read(self, ictx):
        ictx.to_write['note'] = ictx.builder._import_description(ictx.tree, xpaths=['./{*}Note'])


class OrderPaymentTerm(Reader):
    """ The payment term of the order, found by its name (PaymentTerms/Note). """

    def read(self, ictx):
        payment_term = False
        if payment_term_name := ictx.builder._find_value('.//cac:PaymentTerms/cbc:Note', ictx.tree):
            PaymentTerm = ictx.env['account.payment.term']
            payment_term = PaymentTerm.search([
                *PaymentTerm._check_company_domain(ictx.company),
                ('name', '=', payment_term_name),
            ], limit=1)
        ictx.to_write['payment_term_id'] = payment_term


class OrderCurrency(Reader):

    def read(self, ictx):
        env = ictx.env
        currency = env.company.currency_id
        if (currency_name := ictx.tree.findtext('.//{*}DocumentCurrencyCode')) is not None:
            currency = currency.with_context(active_test=False).search([('name', '=', currency_name)], limit=1)
            if currency:
                if not currency.active:
                    ictx.logs.append(env._("The currency '%s' is not active.", currency.name))
            else:
                ictx.logs.append(env._(
                    "Could not retrieve currency: %s. Did you enable the multicurrency option and activate the currency?",
                    currency_name,
                ))
        ictx.to_write['currency_id'] = currency.id


class OrderParty(Reader):
    """ The partner of a party of the order (e.g. 'BuyerCustomer'), written in `field`, created when none is
    found and the document gives its name and VAT.
    """

    def __init__(self, role, field):
        self.role = role
        self.field = field

    def read(self, ictx):
        partner, logs = ictx.builder._import_partner(ictx.company, **self.partner_values(ictx))
        if partner:
            ictx.to_write[self.field] = partner.id
        ictx.logs.extend(logs)
        return partner

    def partner_values(self, ictx):
        """ The values identifying the partner, and its Peppol endpoint. """
        tree, role = ictx.tree, self.role

        def party_value(xpath):
            return ictx.builder._find_value(f'.//cac:{role}Party//{xpath}', tree)

        vat = party_value('cbc:CompanyID[string-length(text()) > 5]')
        country_code = party_value('cac:PostalAddress/cac:Country/cbc:IdentificationCode')
        if not vat and country_code and (vat_scheme := get_tin_metadata_of_country(country_code).get('scheme')):
            vat = party_value(f"cac:PartyIdentification/cbc:ID[@schemeID='{vat_scheme}']")

        partner_vals = {
            'vat': vat,
            'phone': party_value('cac:Contact/cbc:Telephone'),
            'email': party_value('cac:Contact/cbc:ElectronicMail'),
            'name': party_value('cac:PartyTaxScheme/cbc:RegistrationName')
                or party_value('cac:PartyLegalEntity/cbc:RegistrationName')
                or party_value('cac:PartyName/cbc:Name')
                or party_value('cac:Contact/cbc:Name'),
            'postal_address': {
                'country_code': country_code,
                'street': party_value('cac:PostalAddress/cbc:StreetName'),
                'additional_street': party_value('cac:PostalAddress/cbc:AdditionalStreetName'),
                'city': party_value('cac:PostalAddress/cbc:CityName'),
                'zip': party_value('cac:PostalAddress/cbc:PostalZone'),
                'state_code': party_value('cac:PostalAddress/cbc:CountrySubentityCode'),
            },
        }
        endpoint_node = tree.find(f'.//{{*}}{role}Party/{{*}}Party/{{*}}EndpointID')
        if endpoint_node is not None:
            ResPartner = ictx.env['res.partner']
            scheme = endpoint_node.attrib.get('schemeID')
            value = endpoint_node.text
            if scheme and value:
                meta = ResPartner._get_all_identifiers_metadata_by_scheme().get(scheme)
                # Skip an endpoint whose value is malformed.
                if not meta or ResPartner._validate_identifier(meta['key'], value)['valid']:
                    partner_vals['routing_scheme'] = scheme
                    partner_vals['routing_endpoint'] = value
                    if meta and meta['key'] in ResPartner._get_all_additional_identifiers_metadata():
                        partner_vals.setdefault('additional_identifiers', {})[meta['key']] = value
                elif partner_vals.get('vat') == value:
                    # VAT is malformed: clear that bogus vat
                    partner_vals['vat'] = None
        return partner_vals


class OrderText(Reader):
    """ The text of the node at `xpath`, written in `field`. """

    def __init__(self, xpath, field):
        self.xpath = xpath
        self.field = field

    def read(self, ictx):
        ictx.to_write[self.field] = ictx.tree.findtext(self.xpath)


# -------------------------------------------------------------------------
# LINES AND ALLOWANCES/CHARGES
# -------------------------------------------------------------------------

class OrderAllowanceCharges(Reader):
    """ The document allowances and charges, as order lines (see `_get_line_vals_list` of the order). """

    def __init__(self, tax_type):
        self.tax_type = tax_type

    def read(self, ictx):
        env = ictx.env
        AccountTax = env['account.tax']
        lines_vals = []
        for allow_el in ictx.tree.iterfind('./{*}AllowanceCharge'):
            name = allow_el.findtext('./{*}AllowanceChargeReason') or ""
            # Charge indicator factor: -1 for discount, 1 for charge
            charge_indicator = -1 if allow_el.findtext('./{*}ChargeIndicator').lower() == 'false' else 1
            amount = float(allow_el.findtext('./{*}Amount') or 0)
            base_amount = float(allow_el.findtext('./{*}BaseAmount') or 0)
            if base_amount:
                price_unit = base_amount * charge_indicator
                percentage = float(allow_el.findtext('./{*}MultiplierFactorNumeric') or 100)
                quantity = percentage / 100
            else:
                price_unit = amount * charge_indicator
                quantity = 1

            tax_ids = []
            for tax_percent_node in allow_el.iterfind('./{*}TaxCategory/{*}Percent'):
                tax_amount = float(tax_percent_node.text)
                tax = AccountTax.search([
                    *AccountTax._check_company_domain(ictx.company),
                    ('amount', '=', tax_amount),
                    ('amount_type', '=', 'percent'),
                    ('type_tax_use', '=', self.tax_type),
                ], limit=1)
                if tax:
                    tax_ids += tax.ids
                elif name:
                    ictx.logs.append(env._(
                        "Could not retrieve the tax: %(tax_percentage)s %% for line '%(line)s'.",
                        tax_percentage=tax_amount,
                        line=name,
                    ))
                else:
                    ictx.logs.append(env._("Could not retrieve the tax: %s for the document level allowance/charge.", tax_amount))

            lines_vals.append([name, quantity, price_unit, tax_ids])
        ictx.values['order_lines'] += ictx.values['order']._get_line_vals_list(lines_vals)


class OrderLineItems(Reader):
    """ The order lines (OrderLine/LineItem): product, unit, quantity, price, discount and taxes. The line
    readers of the format then read each line.

    The price, quantity and discount follow the calculation on line level of Peppol BIS
    (https://docs.peppol.eu/poacc/billing/3.0/bis/#_calculation_on_line_level):

        line_net_subtotal = (gross_unit_price - rebate) * (delivered_qty / basis_qty) - allow_charge_amount

    * net_unit_price = 'Price/PriceAmount' (mandatory)
    * gross_unit_price = 'Price/AllowanceCharge/BaseAmount' (optional)
    * basis_qty = 'Price/BaseQuantity' (optional)
    * delivered_qty = 'Quantity' (mandatory)
    * allow_charge_amount = the sum of the 'AllowanceCharge' of the line (optional)
    * line_net_subtotal = 'LineExtensionAmount' (mandatory)
    * rebate = 'Price/AllowanceCharge/Amount', the item price discount (optional):
      gross_unit_price - rebate = net_unit_price

    In Odoo:
    * price_unit = gross_unit_price / basis_qty = (net_unit_price + rebate) / basis_qty
    * quantity = delivered_qty
    * discount = 100 * (1 - line_net_subtotal / (delivered_qty * price_unit))

    The UBL rounding of the line net amount (each amount rounded to two decimals separately) is not
    reproduced.
    """
    LINE_XPATH = './{*}OrderLine/{*}LineItem'

    def __init__(self, tax_type):
        self.tax_type = tax_type

    def read(self, ictx):
        builder = ictx.builder.with_company(ictx.company)
        ictx = XmlImportContext(ictx.format, builder, ictx.values)
        lines_vals = []
        for line_tree in ictx.tree.iterfind(self.LINE_XPATH):
            line_vals = self._line_values(ictx, line_tree)
            if not line_vals.get('price_subtotal'):
                continue
            line_vals['tax_ids'] = self._taxes(ictx, line_vals)
            if not line_vals['product_uom_id']:
                line_vals.pop('product_uom_id')  # if no uom, pop it so it's inferred from the product_id
            self._add_charges(ictx, line_vals)
            self._adapt(ictx, line_tree, line_vals)

            line = ImportLine({'line_tree': line_tree, 'to_write': line_vals, 'create_values': {}})
            for line_reader in ictx.format.line_readers.values():
                line_reader.read(ictx, line)
            lines_vals.append({**line_vals, **line.create_values})

        # The products not found are logged after the taxes of every line.
        for line_vals in lines_vals:
            if not line_vals.get('product_id'):
                ictx.logs.append(ictx.env._("Could not retrieve the product named: %(name)s", name=line_vals['name']))
        ictx.values['order_lines'] += lines_vals

    def _product_values(self, ictx, line_tree):
        """ The values searching the product of the line (see product.product._retrieve_product). """
        find_value = ictx.builder._find_value
        return {
            'default_code': find_value('./cac:Item/cac:SellersItemIdentification/cbc:ID', line_tree),
            'name': find_value('./cac:Item/cbc:Name', line_tree),
            'barcode': find_value('./cac:Item/cac:StandardItemIdentification/cbc:ID', line_tree),
        }

    def _product(self, ictx, product_values):
        return ictx.env['product.product']._retrieve_product(**product_values)

    def _line_values(self, ictx, line_tree):
        env = ictx.env

        def find_float(xpath):
            node = line_tree.find(xpath)
            return None if node is None else float(node.text)

        basis_qty = float(ictx.builder._find_value('./cac:Price/cbc:BaseQuantity', line_tree) or 1) or 1.0
        gross_price_unit = find_float('./{*}Price/{*}AllowanceCharge/{*}BaseAmount')
        net_price_unit = find_float('./{*}Price/{*}PriceAmount')

        delivered_qty = 1
        product = self._product(ictx, self._product_values(ictx, line_tree))
        product_uom = env['uom.uom']
        quantity_node = line_tree.find('./{*}Quantity')
        if quantity_node is not None:
            delivered_qty = float(quantity_node.text)
            if unece_code := quantity_node.attrib.get('unitCode'):
                product_uom = env['uom.uom']._get_uom_from_unece_code(unece_code)
        if product and product_uom and not product_uom._has_common_reference(product.product_tmpl_id.uom_id):
            # uom incompatibility
            product_uom = env['uom.uom']

        price_subtotal = None
        line_total_amount_node = line_tree.find('./{*}LineExtensionAmount')
        if line_total_amount_node is not None and line_total_amount_node.text and line_total_amount_node.text.strip():
            price_subtotal = float(line_total_amount_node.text)

        quantity = delivered_qty

        # The item price discount: as no amount discount can be set on a line, it is a percentage.
        rebate = 0
        if (rebate_amount := find_float('./{*}Price/{*}AllowanceCharge/{*}Amount')) is not None:
            rebate = rebate_amount
        elif net_price_unit is not None and gross_price_unit is not None:
            rebate = gross_price_unit - net_price_unit

        # Charges are added to the price, allowances are turned into a discount.
        charges = []
        discount_amount = 0
        for allowance_charge_node in line_tree.iterfind('.//{*}AllowanceCharge'):
            charge_indicator = allowance_charge_node.findtext('./{*}ChargeIndicator') or 'false'
            amount = float(allowance_charge_node.findtext('./{*}Amount', default='0'))
            if charge_indicator.lower() == 'true':
                charges.append({
                    'amount': amount,
                    'line_quantity': quantity,
                    'reason': allowance_charge_node.findtext('./{*}AllowanceChargeReason', default=''),
                    'reason_code': allowance_charge_node.findtext('./{*}AllowanceChargeReasonCode', default=''),
                })
            else:
                discount_amount += amount

        charge_amount = sum(charge['amount'] for charge in charges)
        allow_charge_amount = discount_amount - charge_amount
        if gross_price_unit is not None:
            price_unit = gross_price_unit / basis_qty
        elif net_price_unit is not None:
            price_unit = (net_price_unit + rebate) / basis_qty
        elif price_subtotal is not None:
            price_unit = (price_subtotal + allow_charge_amount) / (delivered_qty or 1)
        else:
            price_unit = 0

        discount = 0
        currency = env.company.currency_id
        if not float_is_zero(delivered_qty * price_unit, currency.decimal_places) and price_subtotal is not None:
            inferred_discount = 100 * (1 - (price_subtotal - charge_amount) / currency.round(delivered_qty * price_unit))
            discount = inferred_discount if not float_is_zero(inferred_discount, currency.decimal_places) else 0.0

        # Some documents don't respect the equation above, e.g. a down payment as a line:
        #   * unit price = 0, qty = 0, but price_subtotal = -200
        #   * unit price = 0, qty = 1, but price_subtotal = -200
        #   * unit price = 1, qty = 0, but price_subtotal = -200
        # The line then follows the simple rules below.
        if (
            net_price_unit is not None
            and price_subtotal is not None
            and float_compare(price_subtotal, net_price_unit * (delivered_qty / basis_qty) - allow_charge_amount, currency.decimal_places)
        ):
            if net_price_unit == 0 and delivered_qty == 0:
                quantity = 1
                price_unit = price_subtotal
            elif net_price_unit == 0:
                price_unit = price_subtotal / delivered_qty
            elif delivered_qty == 0:
                quantity = price_subtotal / price_unit

        line_vals = {
            'product_id': product.id,
            'product_uom_id': product_uom.id,
            'price_unit': price_unit,
            'quantity': quantity,
            'discount': discount,
            'tax_nodes': self._tax_nodes(line_tree),  # see `_taxes`
            'charges': charges,  # see `_add_charges`
            'price_subtotal': price_subtotal,
        }
        name = ictx.builder._find_value(['./cac:Item/cbc:Description', './cac:Item/cbc:Name'], line_tree) or ''
        if product:
            name = re.sub(rf"^{re.escape(product.name)}($|\n)", "", name)
        if name:
            line_vals['name'] = name
        return line_vals

    def _tax_nodes(self, line_tree):
        tax_nodes = line_tree.findall('.//{*}Item/{*}ClassifiedTaxCategory/{*}Percent')
        if not tax_nodes:
            for elem in line_tree.findall('.//{*}TaxTotal'):
                percentage_nodes = elem.findall('.//{*}TaxSubtotal/{*}TaxCategory/{*}Percent')
                if not percentage_nodes:
                    percentage_nodes = elem.findall('.//{*}TaxSubtotal/{*}Percent')
                tax_nodes += percentage_nodes
        return tax_nodes

    def _line_label(self, ictx, line_vals):
        product = ictx.env['product.product'].browse(line_vals.get('product_id'))
        return ' '.join(filter(None, [product.name, line_vals.get('name')]))

    def _taxes(self, ictx, line_vals):
        """ The taxes of the line, by percentage. The amounts of the document are tax excluded: a tax not
        included in the price is searched first, else an included one, whose amount is added to the price.
        """
        env = ictx.env
        AccountTax = env['account.tax']
        order = ictx.values['order']
        taxes = []
        fpos_domain = [('fiscal_position_ids', '=', order.fiscal_position_id.id)]
        if order.fiscal_position_id.is_domestic:
            fpos_domain = ['|', ('fiscal_position_ids', '=', False)] + fpos_domain
        line_label = self._line_label(ictx, line_vals)
        for tax_node in line_vals.pop('tax_nodes'):
            amount = float(tax_node.text)
            domain = [
                *AccountTax._check_company_domain(ictx.company),
                ('amount_type', '=', 'percent'),
                ('type_tax_use', '=', self.tax_type),
                ('amount', '=', amount),
            ]
            for tax_domain in (
                domain + fpos_domain + [('price_include', '=', False)],
                domain + fpos_domain + [('price_include', '=', True)],
                domain + [('price_include', '=', False)],
                domain + [('price_include', '=', True)],
            ):
                if tax := AccountTax.search(tax_domain, limit=1):
                    break
            if not tax:
                ictx.logs.append(env._("Could not retrieve the tax: %(amount)s %% for line '%(line)s'.", amount=amount, line=line_label))
            else:
                taxes.append(tax.id)
                if tax.price_include:
                    line_vals['price_unit'] *= (1 + tax.amount / 100)
        return taxes

    def _fixed_tax(self, ictx, fixed_tax_vals):
        """ The fixed tax of an AEO charge, searched by:
        1. not price_include matching the name and the amount
        2. not price_include matching the amount
        3. price_include matching the name and the amount
        4. price_include matching the amount
        """
        AccountTax = ictx.env['account.tax']
        base_domain = [
            *AccountTax._check_company_domain(ictx.company),
            ('amount_type', '=', 'fixed'),
            ('amount', '=', fixed_tax_vals['amount']),
        ]
        for price_include in (False, True):
            for name in (fixed_tax_vals['reason'], False):
                domain = base_domain + [('price_include', '=', price_include)]
                if name:
                    domain.append(('name', '=', name))
                if tax := AccountTax.search(domain, limit=1):
                    return tax
        return AccountTax

    def _add_charges(self, ictx, line_vals):
        """ The charges of the line are added to its price. A charge 'AEO' was likely a fixed tax of a document
        exported by Odoo: the matching fixed tax is added to the line instead.
        """
        for charge in line_vals.pop('charges'):
            if not charge['line_quantity']:
                continue

            if charge['reason_code'] == 'AEO':
                # a 1 eur fixed tax on a line with quantity=2 will yield an AllowanceCharge with amount = 2
                charge_copy = charge.copy()
                charge_copy['amount'] /= charge_copy['line_quantity']
                if tax := self._fixed_tax(ictx, charge_copy):
                    line_vals['tax_ids'].append(tax.id)
                    if tax.price_include:
                        line_vals['price_unit'] += tax.amount
                    continue

            price_subtotal_before = line_vals['price_unit'] * charge['line_quantity'] * (1.0 - line_vals['discount'] / 100.0)
            price_subtotal_after = price_subtotal_before + charge['amount']
            line_vals['price_unit'] += charge['amount'] / charge['line_quantity']
            new_price_subtotal_before_discount = line_vals['price_unit'] * charge['line_quantity']
            line_vals['discount'] = (1 - (price_subtotal_after / new_price_subtotal_before_discount)) * 100.0

    def _adapt(self, ictx, line_tree, line_vals):
        """ Adapts the values of the line to the fields of the order line. """


# The readers of any order. The sale and purchase order formats add the others.
ORDER_READERS = {
    'date': OrderDate(),
    'note': OrderNote(),
    'payment_term': OrderPaymentTerm(),
    'currency': OrderCurrency(),
}
