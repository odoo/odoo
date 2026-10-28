import logging
import re
from collections import defaultdict

from lxml import etree

from odoo import Command, _, api, fields, models
from odoo.fields import Domain
from odoo.tools import formatLang, frozendict, html2plaintext, html_escape, unique
from odoo.tools.float_utils import float_compare
from odoo.tools.partner_identifiers import get_tin_metadata_of_country

from odoo.addons.account.tools import dict_to_xml
from odoo.addons.account_edi_ubl_cii.models.account_edi_common import (
    GST_COUNTRY_CODES,
    FloatFmt,
    SUPPORTED_FILE_TYPES,
)
from odoo.addons.account_edi_ubl_cii.tools import CreditNote, DebitNote, Invoice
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

_logger = logging.getLogger(__name__)


class AccountEdiUBL(models.AbstractModel):
    _name = "account.edi.ubl"
    _inherit = 'account.edi.common'
    _description = "Base helpers for UBL"

    # -------------------------------------------------------------------------
    # OLD LAYER MESS TO CLEAN UP IN MASTER
    # -------------------------------------------------------------------------

    def _import_invoice_ubl_cii(self, invoice, file_data, new=False):
        if invoice.invoice_line_ids:
            return invoice._reason_cannot_decode_has_invoice_lines()
        return self._ubl_import_invoice(invoice, file_data, new=new)

    def _add_invoice_config_vals(self, vals):
        # Bridges account_move_send.py's _postprocess_invoice_ubl_xml, which builds its own
        # minimal {'invoice': invoice} vals and expects this method (only ever defined on the
        # sibling account.edi.xml.ubl_20 branch, and bridged onto the modern vals shape by
        # account.edi.xml.ubl_bis3's own override) to populate it - reuse the same
        # _init_invoice_export_values this hierarchy already uses for its own normal export, so
        # _get_document_nsmap below (and _get_document_type_code_node) have what they need.
        vals.update(self._init_invoice_export_values(vals['invoice']))

    def _get_document_nsmap(self, vals):
        # Needed by account_move_send.py's _postprocess_invoice_ubl_xml.
        return {
            None: {
                'invoice': "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
                'self_invoice': "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
                'credit_note': "urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2",
                'self_credit_note': "urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2",
            }[self._get_document_type(vals)],
            'cac': "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
            'cbc': "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
            'ext': "urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2",
        }

    def _get_document_type_code_node(self, invoice, invoice_data):
        """Returns the `DocumentTypeCode` node tag"""
        # To be overriden by custom format if required
        pass

    # -------------------------------------------------------------------------
    # BASE LINES HELPERS
    # -------------------------------------------------------------------------

    def _ubl_is_recycling_contribution_tax(self, tax_data):
        """ Indicate if the 'tax_data' passed as parameter is a recycling contribution tax.

        :param tax_data:    One of the tax data in base_line['tax_details']['taxes_data'].
        :return:            True if tax_data['tax'] is a recycling contribution tax, False otherwise.
        """
        if not tax_data:
            return False

        tax = tax_data['tax']
        return tax.amount_type == 'fixed' and tax.include_base_amount

    def _ubl_is_excise_tax(self, tax_data):
        """ Indicate if the 'tax_data' passed as parameter is an excise tax.

        :param tax_data:    One of the tax data in base_line['tax_details']['taxes_data'].
        :return:            True if tax_data['tax'] is an excise tax, False otherwise.
        """
        if not tax_data:
            return False

        tax = tax_data['tax']
        return tax.amount_type == 'code' and tax.include_base_amount

    def _ubl_is_reverse_charge_tax(self, tax_data):
        """ Indicate if the 'tax_data' passed as parameter is an intracommunity reverse charge purchase tax.

        :param tax_data:    One of the tax data in base_line['tax_details']['taxes_data'].
        :return:            True if tax_data['tax'] is an intracommunity reverse charge purchase tax, False otherwise.
        """
        if not tax_data:
            return False

        tax = tax_data['tax']
        return tax.amount_type == 'percent' and tax.has_negative_factor

    def _ubl_is_early_payment_base_line(self, base_line):
        """ Indicate if the 'base_line' passed as parameter has been generated by an 'mixed' early payment.

        :param      base_line: A base line (see '_prepare_base_line_for_taxes_computation').
        :return:    True if the 'base_line' is a 'mixed' early payment line, False otherwise.
        """
        return base_line['special_type'] == 'early_payment'

    def _ubl_is_global_discount_base_line(self, base_line):
        """ Indicate if the 'base_line' passed as parameter is a global discount line.

        :param      base_line: A base line (see '_prepare_base_line_for_taxes_computation').
        :return:    True if the 'base_line' is a global discount line, False otherwise.
        """
        return base_line['special_type'] == 'global_discount'

    def _ubl_is_cash_rounding_base_line(self, base_line):
        """ Indicate if the 'base_line' passed as parameter has been generated by a cash rounding method.

        :param      base_line: A base line (see '_prepare_base_line_for_taxes_computation').
        :return:    True if the 'base_line' is a cash rounding line, False otherwise.
        """
        return base_line['special_type'] == 'cash_rounding'

    def _ubl_should_export_early_payment_discount_as_line(self, vals):
        """ Indicate if the early payment discount lines are exported as lines, or as document level allowances/charges.

        :param vals:    Some custom data.
        :return:        True to export them as lines, False as allowances/charges.
        """
        return True

    def _ubl_should_export_global_discount_as_line(self, vals):
        """ Indicate if the global discount lines are exported as lines, or as document level allowances/charges.

        :param vals:    Some custom data.
        :return:        True to export them as lines, False as allowances/charges.
        """
        return True

    def _ubl_should_export_cash_rounding_as_line(self, vals):
        """ Indicate if the cash rounding lines are exported as lines, or in PayableRoundingAmount.

        :param vals:    Some custom data.
        :return:        True to export them as lines, False in PayableRoundingAmount.
        """
        return True

    def _ubl_export_early_payment_discount_as(self, vals, base_line):
        """ Indicate how the early payment discount lines are exported.

        :param vals:    Some custom data.
        :return:
            'lines': Exported as invoice lines.
            'allowances_charges': Exported as allowances/charges at the document level.
        """
        return 'lines' if self._ubl_should_export_early_payment_discount_as_line(vals) else 'allowances_charges'

    def _ubl_export_global_discount_lines_as(self, vals, base_line):
        """ Indicate how the global discount lines are exported.

        :param vals:    Some custom data.
        :return:
            'lines': Exported as invoice lines.
            'allowances_charges': Exported as allowances/charges at the document level.
        """
        return 'lines' if self._ubl_should_export_global_discount_as_line(vals) else 'allowances_charges'

    def _ubl_export_cash_rounding_as(self, vals, base_line):
        """ Indicate how the cash rounding lines are exported.

        :param vals:    Some custom data.
        :return:
            'lines': Exported as invoice lines.
            'payable_rounding_amount': Exported as PayableRoundingAmount at the document level.
        """
        return 'lines' if self._ubl_should_export_cash_rounding_as_line(vals) else 'payable_rounding_amount'

    def _ubl_export_tax_data_as(self, vals, base_line, tax_data):
        """ Indicate how the taxes are exported.

        :param vals:    Some custom data.
        :return:
            'tax': Exported as tax.
            'allowances_charges': Exported as allowances/charges at the document level.
        """
        if (
            tax_data['tax'].amount_type != 'percent'
            or self._ubl_is_recycling_contribution_tax(tax_data)
            or self._ubl_is_excise_tax(tax_data)
        ):
            return 'allowances_charges'
        return 'tax'

    def _ubl_default_tax_category_grouping_key(self, base_line, tax_data, vals, currency):
        """ Give the values about the tax category for a given tax.

        :param base_line:   A base line (see '_prepare_base_line_for_taxes_computation').
        :param tax_data:    One of the tax data in base_line['tax_details']['taxes_data'].
        :param vals:        Some custom data.
        :param currency:    The currency for which the grouping key is expressed.
        :return:            A dictionary that could be used as a grouping key for the taxes helpers.
        """
        customer = vals['customer']
        supplier = vals['supplier']
        if (
            tax_data
            and self._ubl_export_tax_data_as(vals, base_line, tax_data) != 'tax'
        ) or (
            self._ubl_is_cash_rounding_base_line(base_line)
            and self._ubl_export_cash_rounding_as(vals, base_line) == 'payable_rounding_amount'
        ):
            return
        else:
            supplier_country_code = supplier.commercial_partner_id.country_id.code
            if supplier_country_code in GST_COUNTRY_CODES:
                scheme_id = 'GST'
            else:
                scheme_id = 'VAT'
            if self._ubl_is_reverse_charge_tax(tax_data):
                # Reverse-charge taxes with +100/-100% repartition lines are used in vendor bills.
                # In self-billed invoices, we report them from the seller's perspective, as 0% taxes.
                tax = tax_data['tax']

                return {
                    'tax_category_code': self._get_tax_category_code(customer.commercial_partner_id, supplier, tax),
                    **self._get_tax_exemption_reason(customer.commercial_partner_id, supplier, tax),
                    'percent': 0.0,
                    'scheme_id': scheme_id,
                    'is_withholding': False,
                    'currency': currency,
                }
            elif tax_data:
                tax = tax_data['tax']
                tax_category_code = self._get_tax_category_code(customer.commercial_partner_id, supplier, tax)
                if tax_category_code == 'O':
                    # [BR-O-05] An Invoice line (BG-25) where the VAT category code (BT-151) is
                    # "Not subject to VAT" shall not contain an Invoiced item VAT rate (BT-152).
                    # [BR-O-06] A Document level allowance (BG-20) where VAT category code (BT-95) is
                    # "Not subject to VAT" shall not contain a Document level allowance VAT rate (BT-96).
                    # [BR-O-07] A Document level charge (BG-21) where the VAT category code (BT-102) is
                    # "Not subject to VAT" shall not contain a Document level charge VAT rate (BT-103).
                    percent = None
                else:
                    percent = tax.amount if not tax.has_negative_factor else 0.0
                return {
                    'tax_category_code': tax_category_code,
                    **self.with_context(tax_exemption_reason_invoice=vals.get('invoice'))._get_tax_exemption_reason(customer.commercial_partner_id, supplier, tax),
                    'percent': percent,
                    'scheme_id': scheme_id,
                    'is_withholding': tax.amount < 0.0,
                    'currency': currency,
                }
            else:
                return {
                    'tax_category_code': self._get_tax_category_code(customer.commercial_partner_id, supplier, self.env['account.tax']),
                    **self._get_tax_exemption_reason(customer.commercial_partner_id, supplier, self.env['account.tax']),
                    'percent': 0.0,
                    'scheme_id': scheme_id,
                    'is_withholding': False,
                    'currency': currency,
                }

    def _ubl_default_tax_subtotal_tax_category_grouping_key(self, tax_grouping_key, vals):
        """ Give the values about how taxes are grouped together in TaxTotal -> TaxSubtotal -> TaxCategory
        (or WithholdingTaxTotal depending on 'is_withholding').

        :param tax_grouping_key:            The grouping key returned by '_ubl_default_tax_category_grouping_key'.
        :param vals:                        Some custom data.
        :return:                            A dictionary that could be used as a grouping key for the taxes helpers.
        """
        return dict(tax_grouping_key)

    def _ubl_default_tax_subtotal_grouping_key(self, tax_category_grouping_key, vals):
        """ Give the values about how taxes are grouped together in TaxTotal -> TaxSubtotal
        (or WithholdingTaxTotal depending on 'is_withholding').

        :param tax_category_grouping_key:   The grouping key returned by '_ubl_default_tax_subtotal_tax_category_grouping_key'.
        :param vals:                        Some custom data.
        :return:                            A dictionary that could be used as a grouping key for the taxes helpers.
        """
        return dict(tax_category_grouping_key)

    def _ubl_default_tax_total_grouping_key(self, tax_subtotal_grouping_key, vals):
        """ Give the values about how taxes are grouped together in TaxTotal
        (or WithholdingTaxTotal depending on 'is_withholding').

        :param tax_subtotal_grouping_key:   The grouping key returned by '_ubl_default_tax_subtotal_grouping_key'.
        :param vals:                        Some custom data.
        :return:                            A dictionary that could be used as a grouping key for the taxes helpers.
        """
        return {
            'is_withholding': tax_subtotal_grouping_key['is_withholding'],
            'currency': tax_subtotal_grouping_key['currency'],
        }

    def _ubl_default_allowance_charge_early_payment_grouping_key(self, base_line, tax_data, vals, currency):
        """ Give the grouping key when generating the allowance/charge from an early payment discount.

        :param base_line:   A base line (see '_prepare_base_line_for_taxes_computation').
        :param tax_data:    One of the tax data in base_line['tax_details']['taxes_data'].
        :param vals:        Some custom data.
        :param currency:    The currency for which the grouping key is expressed.
        :return:            A dictionary that could be used as a grouping key for the taxes helpers.
        """
        if (
            not self._ubl_is_early_payment_base_line(base_line)
            or self._ubl_export_early_payment_discount_as(vals, base_line) != 'allowances_charges'
        ):
            return

        tax_grouping_key = self._ubl_default_tax_category_grouping_key(base_line, tax_data, vals, currency)
        if not tax_grouping_key or tax_grouping_key['is_withholding']:
            return

        # We do not want to group the positive and negative lines together;
        # the following changes the grouping key to be like in 18.0 to 18.3.
        if tax_grouping_key['tax_category_code'] == 'E' and tax_data and tax_data['tax']:
            tax_grouping_key['tax_exemption_reason'] = None

        return tax_grouping_key

    def _ubl_default_allowance_charge_global_discount_grouping_key(self, base_line, tax_data, vals, currency):
        """ Give the grouping key when generating the allowance/charge from a global discount line.

        :param base_line:   A base line (see '_prepare_base_line_for_taxes_computation').
        :param tax_data:    One of the tax data in base_line['tax_details']['taxes_data'].
        :param vals:        Some custom data.
        :param currency:    The currency for which the grouping key is expressed.
        :return:            A dictionary that could be used as a grouping key for the taxes helpers.
        """
        if (
            not self._ubl_is_global_discount_base_line(base_line)
            or self._ubl_export_global_discount_lines_as(vals, base_line) != 'allowances_charges'
        ):
            return

        tax_grouping_key = self._ubl_default_tax_category_grouping_key(base_line, tax_data, vals, currency)
        if not tax_grouping_key or tax_grouping_key['is_withholding']:
            return
        return tax_grouping_key

    def _ubl_default_base_line_item_classified_tax_category_grouping_key(self, base_line, tax_data, vals, currency):
        """ Give the grouping key when computing taxes for Item -> ClassifiedTaxCategory.

        :param base_line:   A base line (see '_prepare_base_line_for_taxes_computation').
        :param tax_data:    One of the tax data in base_line['tax_details']['taxes_data'].
        :param vals:        Some custom data.
        :param currency:    The currency for which the grouping key is expressed.
        :return:            A dictionary that could be used as a grouping key for the taxes helpers.
        """
        tax_grouping_key = self._ubl_default_tax_category_grouping_key(base_line, tax_data, vals, currency)
        if not tax_grouping_key or tax_grouping_key['is_withholding']:
            return
        return tax_grouping_key

    def _ubl_turn_base_lines_price_unit_as_always_positive(self, vals):
        """ Helper to make sure the base_lines don't contain any negative price_unit.

        :param vals: Some custom data.
        """
        for base_line in vals['base_lines']:
            if base_line['price_unit'] < 0.0:
                base_line['quantity'] *= -1
                base_line['price_unit'] *= -1

    def _ubl_turn_emptying_taxes_as_new_base_lines(self, base_lines, company, vals):
        """ Extract emptying taxes such as "Vidanges" on bottles from the current base lines and turn them into
        additional base lines.

        :param base_lines:  The original 'base_lines' of the document.
        :param company:     The company owning the 'base_lines'.
        :param vals:        Some custom data.
        """
        AccountTax = self.env['account.tax']

        def exclude_function(base_line, tax_data):
            if not tax_data:
                return

            tax = tax_data['tax']
            return tax.amount_type in ('fixed', 'code') and not tax.include_base_amount

        new_base_lines = AccountTax._dispatch_taxes_into_new_base_lines(base_lines, company, exclude_function)

        def aggregate_function(target_base_line, base_line):
            target_base_line.setdefault('_aggregated_quantity', 0.0)
            target_base_line['_aggregated_quantity'] += base_line['quantity']

        def grouping_function(base_line):
            return {'tax': base_line['_removed_tax_data']['tax']}

        extra_base_lines = AccountTax._turn_removed_taxes_into_new_base_lines(
            base_lines=new_base_lines,
            company=company,
            grouping_function=grouping_function,
            aggregate_function=aggregate_function,
        )

        # Restore back the values per quantity.
        for base_line in extra_base_lines:
            base_line['quantity'] = base_line['_aggregated_quantity']
            if base_line['_aggregated_quantity']:
                base_line['price_unit'] /= base_line['_aggregated_quantity']
            base_line['product_id'] = self.env['product.product']

        return new_base_lines + extra_base_lines

    # -------------------------------------------------------------------------
    # EXPORT: Collecting data
    # -------------------------------------------------------------------------

    def _ubl_add_values_company(self, vals, company):
        vals['company'] = company

    def _ubl_add_values_currency(self, vals, currency):
        vals['currency'] = currency

    def _ubl_add_values_supplier(self, vals, supplier):
        vals['supplier'] = supplier

    def _ubl_add_values_customer(self, vals, customer):
        vals['customer'] = customer

    def _ubl_add_values_delivery(self, vals, delivery):
        vals['delivery'] = delivery

    # -------------------------------------------------------------------------
    # EXPORT: Building nodes
    # -------------------------------------------------------------------------

    def _ubl_add_line_id_node(self, vals):
        vals['line_node']['cbc:ID'] = {'_text': vals['line_vals']['index']}

    def _ubl_add_line_note_nodes(self, vals):
        vals['line_node']['cbc:Note'] = []

    def _ubl_add_line_quantity_node(self, vals):
        base_line = vals['line_vals']['base_line']
        vals['line_node']['cbc:Quantity'] = {
            '_text': base_line['quantity'],
            'unitCode': base_line['product_uom_id']._get_unece_code(),
        }

    def _ubl_add_line_invoiced_quantity_node(self, vals):
        base_line = vals['line_vals']['base_line']
        vals['line_node']['cbc:InvoicedQuantity'] = {
            '_text': base_line['quantity'],
            'unitCode': base_line['product_uom_id']._get_unece_code(),
        }

    def _ubl_add_line_credited_quantity_node(self, vals):
        base_line = vals['line_vals']['base_line']
        vals['line_node']['cbc:CreditedQuantity'] = {
            '_text': base_line['quantity'],
            'unitCode': base_line['product_uom_id']._get_unece_code(),
        }

    def _ubl_add_line_debited_quantity_node(self, vals):
        base_line = vals['line_vals']['base_line']
        vals['line_node']['cbc:DebitedQuantity'] = {
            '_text': base_line['quantity'],
            'unitCode': base_line['product_uom_id']._get_unece_code(),
        }

    def _ubl_add_line_item_name_description_nodes(self, vals):
        item_node = vals['item_node']
        base_line = vals['line_vals']['base_line']

        line_name = name = base_line.get('name', '')  # Regular business line.
        description = None
        if product := base_line['product_id']:
            name = product.name
            description = line_name
        elif base_line.get('_removed_tax_data'):
            # Emptying tax extra line.
            name = base_line['_removed_tax_data']['tax'].name

        if description:
            item_node['cbc:Description'] = {'_text': description}
        else:
            item_node['cbc:Description'] = None

        if name:
            item_node['cbc:Name'] = {'_text': name}
        else:
            item_node['cbc:Name'] = None

    def _ubl_add_line_item_identification_nodes(self, vals):
        item_node = vals['item_node']
        base_line = vals['line_vals']['base_line']
        product = base_line['product_id']

        item_node['cac:BuyersItemIdentification'] = {}
        item_node['cac:AdditionalItemIdentification'] = []

        if product.default_code:
            item_node['cac:SellersItemIdentification'] = {
                'cbc:ID': {'_text': product.default_code},
            }
        else:
            item_node['cac:SellersItemIdentification'] = None
        if product.barcode:
            item_node['cac:StandardItemIdentification'] = {
                'cbc:ID': {
                    '_text': product.barcode,
                    'schemeID': '0160',  # GTIN
                },
            }
        else:
            item_node['cac:StandardItemIdentification'] = None

    def _ubl_add_line_item_additional_item_property_nodes(self, vals):
        item_node = vals['item_node']
        base_line = vals['line_vals']['base_line']
        product = base_line['product_id']

        item_node['cac:AdditionalItemProperty'] = [
            {
                'cbc:Name': {'_text': value.attribute_id.name},
                'cbc:Value': {'_text': value.name},
            }
            for value in product.product_template_attribute_value_ids
        ]
        if 'fleet.vehicle' in self.env and base_line.get('vehicle_id'):
            item_node['cac:AdditionalItemProperty'].append({
                'cbc:Name': {'_text': 'PlateNumber'},
                'cbc:Value': {'_text': base_line['vehicle_id'].license_plate},
            })

    def _ubl_get_line_item_commodity_classification_node_from_intrastat_code(self, vals, intrastat_code):
        return {
            'cbc:ItemClassificationCode': {
                '_text': intrastat_code.code,
                'listID': 'HS',
                'listVersionID': None,
            }
        }

    def _ubl_get_line_item_commodity_classification_node_from_unspsc_code(self, vals, unspsc_code):
        return {
            'cbc:ItemClassificationCode': {
                '_text': unspsc_code.code,
                'listID': 'TST',
                'listVersionID': None,
            }
        }

    def _ubl_get_line_item_commodity_classification_node_from_cpv_code(self, vals, cpv_code):
        return {
            'cbc:ItemClassificationCode': {
                '_text': cpv_code.code,
                'listID': 'STI',
                'listVersionID': None,
            }
        }

    def _ubl_get_line_item_commodity_classification_node_from_cg_code(self, vals, cg_code):
        return {
            'cbc:ItemClassificationCode': {
                '_text': cg_code.name,
                'listID': 'CG',
                'listVersionID': None,
            }
        }

    def _ubl_add_line_item_commodity_classification_nodes(self, vals):
        item_node = vals['item_node']
        base_line = vals['line_vals']['base_line']
        product = base_line['product_id']
        nodes = item_node['cac:CommodityClassification'] = []

        if self.module_installed('account_intrastat'):
            intrastat_code = product.intrastat_code_id
            if intrastat_code.code:
                nodes.append(self._ubl_get_line_item_commodity_classification_node_from_intrastat_code(vals, intrastat_code))

        if self.module_installed('product_unspsc'):
            unspsc_code = product.unspsc_code_id
            if unspsc_code.code:
                nodes.append(self._ubl_get_line_item_commodity_classification_node_from_unspsc_code(vals, unspsc_code))

        if self.module_installed('l10n_ro_edi'):
            cpv_code = product.cpv_code_id
            if cpv_code.code:
                nodes.append(self._ubl_get_line_item_commodity_classification_node_from_cpv_code(vals, cpv_code))

        if self.module_installed('l10n_hr_edi'):
            cg_code = base_line.get('cg_item_classification_code') or product.l10n_hr_kpd_category_id
            if cg_code.name:
                nodes.append(self._ubl_get_line_item_commodity_classification_node_from_cg_code(vals, cg_code))

    def _ubl_get_line_item_node_classified_tax_category_node(self, vals, tax_category):
        """ Generate the node 'cac:ClassifiedTaxCategory' in 'cac:Item'.

        :param vals:            Some custom data.
        :param tax_category:    An entry of vals['_ubl_values']['item_classified_tax_categories']
                                containing all the necessary data to build the node.
        :return:                A new node in 'cac:Item' -> 'cac:ClassifiedTaxCategory'.
        """
        return {
            '_currency': tax_category['currency'],
            'cbc:ID': {'_text': tax_category['tax_category_code']},
            'cbc:Name': {'_text': None},
            'cbc:Percent': {'_text': tax_category['percent']},
            'cbc:TaxExemptionReasonCode': {'_text': None},
            'cbc:TaxExemptionReason': {'_text': None},
            'cac:TaxScheme': {
                'cbc:ID': {'_text': tax_category['scheme_id']},
            }
        }

    def _ubl_add_line_item_classified_tax_category_nodes(self, vals, in_foreign_currency=True):
        AccountTax = self.env['account.tax']
        item_node = vals['item_node']
        base_line = vals['line_vals']['base_line']
        currency = base_line['currency_id'] if in_foreign_currency else vals['company_currency']
        suffix = '_currency' if in_foreign_currency else ''

        classified_tax_category_nodes = item_node['cac:ClassifiedTaxCategory'] = []
        aggregated_values = AccountTax._aggregate_base_line_tax_details(
            base_line=base_line,
            grouping_function=lambda base_line, tax_data: self._ubl_default_base_line_item_classified_tax_category_grouping_key(
                base_line=base_line,
                tax_data=tax_data,
                vals=vals,
                currency=currency,
            ),
        )
        for grouping_key, values in aggregated_values.items():
            if not grouping_key:
                continue

            classified_tax_category_nodes.append(self._ubl_get_line_item_node_classified_tax_category_node(vals, {
                **grouping_key,
                'base_amount': values[f'base_amount{suffix}'],
                'tax_amount': values[f'tax_amount{suffix}'],
            }))

    def _ubl_add_line_item_node(self, vals):
        node = vals['line_node']['cac:Item'] = {}
        sub_vals = {**vals, 'item_node': node}
        self._ubl_add_line_item_name_description_nodes(sub_vals)
        self._ubl_add_line_item_identification_nodes(sub_vals)
        self._ubl_add_line_item_additional_item_property_nodes(sub_vals)
        self._ubl_add_line_item_commodity_classification_nodes(sub_vals)
        self._ubl_add_line_item_classified_tax_category_nodes(sub_vals)

    def _ubl_add_line_price_node(self, vals, in_foreign_currency=True):
        line_node = vals['line_node']
        base_line = vals['line_vals']['base_line']
        currency = base_line['currency_id'] if in_foreign_currency else vals['company_currency']

        raw_gross_total_excluded = self.env['account.tax']._get_gross_total_without_tax(
            base_line=base_line,
            company=vals['company'],
            in_foreign_currency=in_foreign_currency,
        )
        raw_gross_price_unit = self.env['account.tax']._get_price_unit_without_tax(
            base_line=base_line,
            company=vals['company'],
            raw_gross_total_excluded=raw_gross_total_excluded,
            in_foreign_currency=in_foreign_currency,
        )

        line_node['cac:Price'] = {
            'cbc:PriceAmount': {
                '_text': FloatFmt(raw_gross_price_unit, min_dp=1, max_dp=10),
                'currencyID': currency.name,
            },
        }

    def _ubl_get_line_allowance_charge_recycling_contribution_node(self, vals, recycling_contribution_values):
        currency = recycling_contribution_values['currency']
        amount = recycling_contribution_values['amount']
        tax = recycling_contribution_values['tax']
        if 'bebat' in tax.name.lower():
            charge_reason_code = 'CAV'
        else:
            charge_reason_code = 'AEO'
        is_charge = recycling_contribution_values['is_charge']
        return {
            '_currency': currency,
            'cbc:ChargeIndicator': {'_text': 'true' if is_charge else 'false'},
            'cbc:AllowanceChargeReasonCode': {'_text': charge_reason_code if is_charge else '100'},
            'cbc:AllowanceChargeReason': {'_text': tax.name},
            'cbc:Amount': {
                '_text': FloatFmt(abs(amount), max_dp=currency.decimal_places),
                'currencyID': currency.name,
            },
        }

    def _ubl_get_line_allowance_charge_excise_node(self, vals, excise_values):
        currency = excise_values['currency']
        amount = excise_values['amount']
        tax = excise_values['tax']
        is_charge = excise_values['is_charge']
        return {
            '_currency': currency,
            'cbc:ChargeIndicator': {'_text': 'true' if is_charge else 'false'},
            'cbc:AllowanceChargeReason': {'_text': tax.name},
            'cbc:Amount': {
                '_text': FloatFmt(abs(amount), max_dp=currency.decimal_places),
                'currencyID': currency.name,
            },
        }

    def _ubl_get_line_allowance_charge_discount_node(self, vals, discount_values):
        currency = discount_values['currency']
        amount = discount_values['amount']
        base_amount = discount_values['base_amount']
        percent = discount_values['percent']
        is_charge = discount_values['is_charge']
        return {
            '_currency': currency,
            'cbc:ChargeIndicator': {'_text': 'true' if is_charge else 'false'},
            'cbc:MultiplierFactorNumeric': {'_text': abs(percent)},
            'cbc:AllowanceChargeReasonCode': {'_text': 'ADK' if is_charge else '95'},
            'cbc:AllowanceChargeReason': {'_text': _("Charge") if is_charge else _("Discount")},
            'cbc:Amount': {
                '_text': FloatFmt(abs(amount), max_dp=currency.decimal_places),
                'currencyID': currency.name,
            },
            'cbc:BaseAmount': {
                '_text': FloatFmt(abs(base_amount), max_dp=currency.decimal_places),
                'currencyID': currency.name,
            },
        }

    def _ubl_add_line_allowance_charge_nodes_for_discount(self, vals, in_foreign_currency=True):
        line_node = vals['line_node']
        base_line = vals['line_vals']['base_line']
        currency = base_line['currency_id'] if in_foreign_currency else vals['company_currency']
        suffix = '_currency' if in_foreign_currency else ''
        tax_details = base_line['tax_details']

        raw_discount_amount = tax_details[f'discount_amount{suffix}']
        if currency.is_zero(raw_discount_amount):
            return

        allowance_charges_nodes = line_node['cac:AllowanceCharge']
        allowance_charges_nodes.append(self._ubl_get_line_allowance_charge_discount_node(vals, {
            'currency': currency,
            'percent': base_line['discount'],
            'is_charge': raw_discount_amount < 0.0,
            'amount': raw_discount_amount,
            'base_amount': tax_details[f'gross_total_excluded{suffix}'],
        }))

    def _ubl_add_line_allowance_charge_nodes_for_recycling_contribution_taxes(self, vals, in_foreign_currency=True):
        line_node = vals['line_node']
        base_line = vals['line_vals']['base_line']
        currency = base_line['currency_id'] if in_foreign_currency else vals['company_currency']
        suffix = '_currency' if in_foreign_currency else ''

        allowance_charges_nodes = line_node['cac:AllowanceCharge']
        for tax_data in base_line['tax_details']['taxes_data']:
            if (
                self._ubl_export_tax_data_as(vals, base_line, tax_data) != 'allowances_charges'
                or not self._ubl_is_recycling_contribution_tax(tax_data)
            ):
                continue

            allowance_charges_nodes.append(self._ubl_get_line_allowance_charge_recycling_contribution_node(vals, {
                'tax': tax_data['tax'],
                'is_charge': tax_data['tax_amount'] > 0.0,
                'amount': tax_data[f'tax_amount{suffix}'],
                'currency': currency,
            }))

    def _ubl_add_line_allowance_charge_nodes_for_excise_taxes(self, vals, in_foreign_currency=True):
        line_node = vals['line_node']
        base_line = vals['line_vals']['base_line']
        currency = base_line['currency_id'] if in_foreign_currency else vals['company_currency']
        suffix = '_currency' if in_foreign_currency else ''

        allowance_charges_nodes = line_node['cac:AllowanceCharge']
        for tax_data in base_line['tax_details']['taxes_data']:
            if (
                self._ubl_export_tax_data_as(vals, base_line, tax_data) != 'allowances_charges'
                or not self._ubl_is_excise_tax(tax_data)
            ):
                continue

            allowance_charges_nodes.append(self._ubl_get_line_allowance_charge_excise_node(vals, {
                'tax': tax_data['tax'],
                'is_charge': tax_data['tax_amount'] > 0.0,
                'amount': tax_data[f'tax_amount{suffix}'],
                'currency': currency,
            }))

    def _ubl_add_line_allowance_charge_nodes(self, vals):
        vals['line_node']['cac:AllowanceCharge'] = []

    def _ubl_add_line_extension_amount_node(self, vals, in_foreign_currency=True):
        line_node = vals['line_node']
        base_line = vals['line_vals']['base_line']
        currency = base_line['currency_id'] if in_foreign_currency else vals['company_currency']
        suffix = '_currency' if in_foreign_currency else ''
        tax_details = base_line['tax_details']

        gross_total_excluded = currency.round(tax_details[f'raw_gross_total_excluded{suffix}'])
        for allowance_charge_node in line_node['cac:AllowanceCharge']:
            sign = 1 if allowance_charge_node['cbc:ChargeIndicator']['_text'] == 'true' else -1
            gross_total_excluded += sign * allowance_charge_node['cbc:Amount']['_text']

        line_node['cbc:LineExtensionAmount'] = {
            '_text': FloatFmt(gross_total_excluded, min_dp=currency.decimal_places),
            'currencyID': currency.name,
        }

    def _ubl_add_line_period_nodes(self, vals):
        nodes = vals['line_node']['cac:InvoicePeriod'] = []

        if self._is_document(vals, 'invoice', 'credit_note', 'self_invoice', 'self_credit_note'):
            base_line = vals['line_vals']['base_line']
            if base_line.get('deferred_start_date') or base_line.get('deferred_end_date'):
                nodes.append({
                    'cbc:StartDate': {'_text': base_line['deferred_start_date']},
                    'cbc:EndDate': {'_text': base_line['deferred_end_date']},
                })

    def _ubl_add_line_pricing_reference_node(self, vals):
        vals['line_node']['cac:PricingReference'] = {}

    def _ubl_add_line_tax_totals_nodes(self, vals):
        vals['line_node']['cac:TaxTotal'] = []

    def _line_nodes_filter_base_lines(self, vals, filter_function=None):
        index = 1
        for base_line in vals['base_lines']:
            if (
                (self._ubl_is_early_payment_base_line(base_line) and self._ubl_export_early_payment_discount_as(vals, base_line) != 'lines')
                or (self._ubl_is_global_discount_base_line(base_line) and self._ubl_export_global_discount_lines_as(vals, base_line) != 'lines')
                or (self._ubl_is_cash_rounding_base_line(base_line) and self._ubl_export_cash_rounding_as(vals, base_line) != 'lines')
            ):
                continue
            if not filter_function or filter_function(base_line):
                line_vals = {'base_line': base_line, 'index': index}
                line_node = {}
                index += 1
                yield {**vals, 'line_vals': line_vals, 'line_node': line_node}

    def _ubl_add_party_endpoint_id_node(self, vals):
        vals['party_node']['cbc:EndpointID'] = {
            '_text': None,
            'schemeID': None,
        }

    def _ubl_add_party_identification_nodes(self, vals):
        vals['party_node']['cac:PartyIdentification'] = []

    def _ubl_add_party_name_node(self, vals):
        partner = vals['party_vals']['partner']

        # When the selected partner is a contact or an invoice address, there is nothing ensuring the partner's name is set.
        # In that case, fallback on the commercial partner's name.
        if partner.name:
            name = partner.display_name
        else:
            name = partner.commercial_partner_id.display_name

        vals['party_node']['cac:PartyName'] = {
            'cbc:Name': {'_text': name},
        }

    def _ubl_get_partner_address_node(self, vals, partner):
        return {
            'cbc:StreetName': {'_text': partner.street},
            'cbc:AdditionalStreetName': {'_text': partner.street2},
            'cbc:CityName': {'_text': partner.city},
            'cbc:PostalZone': {'_text': partner.zip},
            'cbc:CountrySubentity': {'_text': partner.state_id.name},
            'cbc:CountrySubentityCode': {'_text': partner.state_id.code},
            'cac:Country': {
                'cbc:IdentificationCode': {'_text': partner.country_id.code},
                'cbc:Name': {'_text': partner.country_id.name},
            },
        }

    def _ubl_add_party_postal_address_node(self, vals):
        partner = vals['party_vals']['partner']
        vals['party_node']['cac:PostalAddress'] = self._ubl_get_partner_address_node(vals, partner)

    def _ubl_add_party_tax_scheme_nodes_vat_gst(self, vals):
        nodes = vals['party_node']['cac:PartyTaxScheme']
        partner = vals['party_vals']['partner']
        commercial_partner = partner.commercial_partner_id

        identifier_vals = commercial_partner._get_preferred_tax_identifier_vals()
        if not identifier_vals:
            return

        if identifier_vals.get('category') == 'GST':
            tax_scheme_id = 'GST'
        else:
            tax_scheme_id = 'VAT'

        if identifier_vals.get('scheme'):
            if identifier_vals['scheme'] == '0245' and commercial_partner.vat:
                normalized_value = commercial_partner.vat
            else:
                normalized_value = self.env['res.partner']._validate_identifier_by_scheme(
                    identifier_vals['scheme'],
                    identifier_vals['value']
                ).get('value')
        else:
            normalized_value = normalize_vat_for_ubl(commercial_partner.country_code, identifier_vals['value'])

        if (
            self._is_document(vals, 'invoice', 'credit_note', 'self_invoice', 'self_credit_note')
            and commercial_partner == vals['company'].partner_id
            and (fiscal_position := vals['invoice'].fiscal_position_id)
        ):
            if fiscal_position.foreign_vat:
                normalized_value = normalize_vat_for_ubl(fiscal_position.country_id.code, fiscal_position.foreign_vat)

        nodes.append({
            'cbc:CompanyID': {'_text': normalized_value},
            'cac:TaxScheme': {
                'cbc:ID': {'_text': tax_scheme_id},
            },
        })

    def _need_party_tax_scheme_nodes(self, vals):
        return True

    def _ubl_add_party_tax_scheme_nodes(self, vals):
        vals['party_node']['cac:PartyTaxScheme'] = []

    def _ubl_add_party_legal_entity_nodes_iso_6523_icd(self, vals):
        nodes = vals['party_node']['cac:PartyLegalEntity']
        partner = vals['party_vals']['partner']
        commercial_partner = partner.commercial_partner_id

        identifier_vals = commercial_partner._get_preferred_legal_entity_identifier_vals()
        scheme, value = (identifier_vals.get('scheme'), identifier_vals['value']) if identifier_vals else (None, None)
        nodes.append({
            'cbc:RegistrationName': {'_text': commercial_partner.name},
            'cbc:CompanyID': {
                '_text': self.env['res.partner']._validate_identifier_by_scheme(scheme, value).get('value') if scheme and value else value,
                'schemeID': scheme if scheme in ISO_6523_ICD_CODELIST else None,
            },
        })

    def _ubl_add_party_legal_entity_nodes(self, vals):
        vals['party_node']['cac:PartyLegalEntity'] = []

    def _ubl_add_party_contact_node(self, vals):
        partner = vals['party_vals']['partner']
        vals['party_node']['cac:Contact'] = {
            'cbc:ID': {'_text': None},
            'cbc:Name': {'_text': partner.name},
            'cbc:Telephone': {'_text': partner.phone},
            'cbc:ElectronicMail': {'_text': partner.email},
        }

    def _ubl_add_accounting_supplier_party_endpoint_id_node(self, vals):
        self._ubl_add_party_endpoint_id_node(vals)

    def _ubl_add_accounting_supplier_party_identification_nodes(self, vals):
        self._ubl_add_party_identification_nodes(vals)

    def _ubl_add_accounting_supplier_party_name_node(self, vals):
        self._ubl_add_party_name_node(vals)

    def _ubl_add_accounting_supplier_party_postal_address_node(self, vals):
        self._ubl_add_party_postal_address_node(vals)

    def _ubl_add_accounting_supplier_party_tax_scheme_nodes(self, vals):
        self._ubl_add_party_tax_scheme_nodes(vals)

    def _ubl_add_accounting_supplier_party_legal_entity_nodes(self, vals):
        self._ubl_add_party_legal_entity_nodes(vals)

    def _ubl_add_accounting_supplier_party_contact_node(self, vals):
        self._ubl_add_party_contact_node(vals)

    def _ubl_add_accounting_supplier_party_node(self, vals):
        node = vals['document_node']['cac:AccountingSupplierParty'] = {'cac:Party': {}}
        party_node = node['cac:Party']
        sub_vals = {
            **vals,
            'party_vals': {'partner': vals['supplier']},
            'party_node': party_node,
        }
        self._ubl_add_accounting_supplier_party_endpoint_id_node(sub_vals)
        self._ubl_add_accounting_supplier_party_identification_nodes(sub_vals)
        self._ubl_add_accounting_supplier_party_name_node(sub_vals)
        self._ubl_add_accounting_supplier_party_postal_address_node(sub_vals)
        self._ubl_add_accounting_supplier_party_tax_scheme_nodes(sub_vals)
        self._ubl_add_accounting_supplier_party_legal_entity_nodes(sub_vals)
        self._ubl_add_accounting_supplier_party_contact_node(sub_vals)

    def _ubl_add_accounting_customer_party_endpoint_id_node(self, vals):
        self._ubl_add_party_endpoint_id_node(vals)

    def _ubl_add_accounting_customer_party_identification_nodes(self, vals):
        self._ubl_add_party_identification_nodes(vals)

    def _ubl_add_accounting_customer_party_name_node(self, vals):
        self._ubl_add_party_name_node(vals)

    def _ubl_add_accounting_customer_party_postal_address_node(self, vals):
        self._ubl_add_party_postal_address_node(vals)

    def _ubl_add_accounting_customer_party_tax_scheme_nodes(self, vals):
        self._ubl_add_party_tax_scheme_nodes(vals)

    def _ubl_add_accounting_customer_party_legal_entity_nodes(self, vals):
        self._ubl_add_party_legal_entity_nodes(vals)

    def _ubl_add_accounting_customer_party_contact_node(self, vals):
        self._ubl_add_party_contact_node(vals)

    def _ubl_add_accounting_customer_party_node(self, vals):
        node = vals['document_node']['cac:AccountingCustomerParty'] = {'cac:Party': {}}
        party_node = node['cac:Party']
        sub_vals = {
            **vals,
            'party_vals': {'partner': vals['customer']},
            'party_node': party_node,
        }
        self._ubl_add_accounting_customer_party_endpoint_id_node(sub_vals)
        self._ubl_add_accounting_customer_party_identification_nodes(sub_vals)
        self._ubl_add_accounting_customer_party_name_node(sub_vals)
        self._ubl_add_accounting_customer_party_postal_address_node(sub_vals)
        self._ubl_add_accounting_customer_party_tax_scheme_nodes(sub_vals)
        self._ubl_add_accounting_customer_party_legal_entity_nodes(sub_vals)
        self._ubl_add_accounting_customer_party_contact_node(sub_vals)

    def _ubl_add_seller_supplier_party_node(self, vals):
        node = vals['document_node']['cac:SellerSupplierParty'] = {'cac:Party': {}}
        party_node = node['cac:Party']
        sub_vals = {
            **vals,
            'party_vals': {'partner': vals['supplier']},
            'party_node': party_node,
        }
        self._ubl_add_accounting_supplier_party_endpoint_id_node(sub_vals)
        self._ubl_add_accounting_supplier_party_identification_nodes(sub_vals)
        self._ubl_add_accounting_supplier_party_name_node(sub_vals)
        self._ubl_add_accounting_supplier_party_postal_address_node(sub_vals)
        self._ubl_add_accounting_supplier_party_tax_scheme_nodes(sub_vals)
        self._ubl_add_accounting_supplier_party_legal_entity_nodes(sub_vals)
        self._ubl_add_accounting_supplier_party_contact_node(sub_vals)

    def _ubl_add_buyer_customer_party_node(self, vals):
        node = vals['document_node']['cac:BuyerCustomerParty'] = {'cac:Party': {}}
        party_node = node['cac:Party']
        sub_vals = {
            **vals,
            'party_vals': {'partner': vals['customer']},
            'party_node': party_node,
        }
        self._ubl_add_accounting_customer_party_endpoint_id_node(sub_vals)
        self._ubl_add_accounting_customer_party_identification_nodes(sub_vals)
        self._ubl_add_accounting_customer_party_name_node(sub_vals)
        self._ubl_add_accounting_customer_party_postal_address_node(sub_vals)
        self._ubl_add_accounting_customer_party_tax_scheme_nodes(sub_vals)
        self._ubl_add_accounting_customer_party_legal_entity_nodes(sub_vals)
        self._ubl_add_accounting_customer_party_contact_node(sub_vals)

    def _ubl_add_agent_party_node(self, vals):
        # AgentParty is of UBL PartyType: its children are the Party fields directly,
        # without an inner cac:Party wrapper (contrast with SupplierPartyType).
        party_node = vals['document_node']['cac:AgentParty'] = {}
        sub_vals = {
            **vals,
            'party_vals': {'partner': vals['supplier']},
            'party_node': party_node,
        }
        self._ubl_add_accounting_supplier_party_endpoint_id_node(sub_vals)
        self._ubl_add_accounting_supplier_party_identification_nodes(sub_vals)
        self._ubl_add_accounting_supplier_party_name_node(sub_vals)
        self._ubl_add_accounting_supplier_party_postal_address_node(sub_vals)
        self._ubl_add_accounting_supplier_party_tax_scheme_nodes(sub_vals)
        self._ubl_add_accounting_supplier_party_legal_entity_nodes(sub_vals)
        self._ubl_add_accounting_supplier_party_contact_node(sub_vals)

    def _ubl_add_receiver_party_node(self, vals):
        # ReceiverParty is of UBL PartyType: its children are the Party fields directly,
        # without an inner cac:Party wrapper (contrast with CustomerPartyType).
        party_node = vals['document_node']['cac:ReceiverParty'] = {}
        sub_vals = {
            **vals,
            'party_vals': {'partner': vals['customer']},
            'party_node': party_node,
        }
        self._ubl_add_accounting_customer_party_endpoint_id_node(sub_vals)
        self._ubl_add_accounting_customer_party_identification_nodes(sub_vals)
        self._ubl_add_accounting_customer_party_name_node(sub_vals)
        self._ubl_add_accounting_customer_party_postal_address_node(sub_vals)
        self._ubl_add_accounting_customer_party_tax_scheme_nodes(sub_vals)
        self._ubl_add_accounting_customer_party_legal_entity_nodes(sub_vals)
        self._ubl_add_accounting_customer_party_contact_node(sub_vals)

    def _ubl_add_delivery_party_endpoint_id_node(self, vals):
        self._ubl_add_party_endpoint_id_node(vals)

    def _ubl_add_delivery_party_identification_nodes(self, vals):
        self._ubl_add_party_identification_nodes(vals)

    def _ubl_add_delivery_party_name_node(self, vals):
        self._ubl_add_party_name_node(vals)

    def _ubl_add_delivery_party_postal_address_node(self, vals):
        self._ubl_add_party_postal_address_node(vals)

    def _ubl_add_delivery_party_tax_scheme_nodes(self, vals):
        self._ubl_add_party_tax_scheme_nodes(vals)

    def _ubl_add_delivery_party_legal_entity_nodes(self, vals):
        self._ubl_add_party_legal_entity_nodes(vals)

    def _ubl_add_delivery_party_contact_node(self, vals):
        self._ubl_add_party_contact_node(vals)

    def _ubl_get_delivery_node_from_delivery_address(self, vals):
        delivery_partner = vals['delivery']
        node = {
            'cbc:ActualDeliveryDate': {'_text': None},
            'cac:DeliveryLocation': {
                'cbc:ID': {
                    'schemeID': None,
                    '_text': None,
                },
                'cac:Address': self._ubl_get_partner_address_node(vals, delivery_partner),
            },
        }

        if delivery_partner.global_location_number:
            node['cac:DeliveryLocation']['cbc:ID']['schemeID'] = '0088'
            node['cac:DeliveryLocation']['cbc:ID']['_text'] = delivery_partner.global_location_number

        if self._is_document(vals, 'invoice', 'credit_note', 'self_invoice', 'self_credit_note'):
            invoice = vals['invoice']
            if invoice.delivery_date:
                node['cbc:ActualDeliveryDate']['_text'] = invoice.delivery_date

        party_node = node['cac:DeliveryParty'] = {}

        sub_vals = {
            **vals,
            'party_vals': {'partner': vals['delivery']},
            'party_node': party_node,
        }
        self._ubl_add_delivery_party_endpoint_id_node(sub_vals)
        self._ubl_add_delivery_party_identification_nodes(sub_vals)
        self._ubl_add_delivery_party_name_node(sub_vals)
        self._ubl_add_delivery_party_postal_address_node(sub_vals)
        self._ubl_add_delivery_party_tax_scheme_nodes(sub_vals)
        self._ubl_add_delivery_party_legal_entity_nodes(sub_vals)
        self._ubl_add_delivery_party_contact_node(sub_vals)

        return node

    def _ubl_add_delivery_nodes(self, vals):
        nodes = vals['document_node']['cac:Delivery'] = []

        if vals.get('delivery'):
            nodes.append(self._ubl_get_delivery_node_from_delivery_address(vals))

    def _ubl_add_invoice_line_node(self, vals):
        self._ubl_add_line_id_node(vals)
        self._ubl_add_line_note_nodes(vals)
        self._ubl_add_line_invoiced_quantity_node(vals)
        self._ubl_add_line_allowance_charge_nodes(vals)
        self._ubl_add_line_extension_amount_node(vals)
        self._ubl_add_line_period_nodes(vals)
        self._ubl_add_line_pricing_reference_node(vals)
        self._ubl_add_line_tax_totals_nodes(vals)
        self._ubl_add_line_item_node(vals)
        self._ubl_add_line_price_node(vals)

    def _ubl_add_invoice_line_nodes(self, vals, filter_function=None):
        nodes = vals['document_node']['cac:InvoiceLine'] = []
        for sub_vals in self._line_nodes_filter_base_lines(vals, filter_function=filter_function):
            self._ubl_add_invoice_line_node(sub_vals)
            nodes.append(sub_vals['line_node'])

    def _ubl_add_credit_note_line_node(self, vals):
        self._ubl_add_line_id_node(vals)
        self._ubl_add_line_note_nodes(vals)
        self._ubl_add_line_credited_quantity_node(vals)
        self._ubl_add_line_allowance_charge_nodes(vals)
        self._ubl_add_line_extension_amount_node(vals)
        self._ubl_add_line_period_nodes(vals)
        self._ubl_add_line_pricing_reference_node(vals)
        self._ubl_add_line_tax_totals_nodes(vals)
        self._ubl_add_line_item_node(vals)
        self._ubl_add_line_price_node(vals)

    def _ubl_add_credit_note_line_nodes(self, vals, filter_function=None):
        nodes = vals['document_node']['cac:CreditNoteLine'] = []
        for sub_vals in self._line_nodes_filter_base_lines(vals, filter_function=filter_function):
            self._ubl_add_credit_note_line_node(sub_vals)
            nodes.append(sub_vals['line_node'])

    def _ubl_add_debit_note_line_node(self, vals):
        self._ubl_add_line_id_node(vals)
        self._ubl_add_line_note_nodes(vals)
        self._ubl_add_line_debited_quantity_node(vals)
        self._ubl_add_line_allowance_charge_nodes(vals)
        self._ubl_add_line_extension_amount_node(vals)
        self._ubl_add_line_period_nodes(vals)
        self._ubl_add_line_pricing_reference_node(vals)
        self._ubl_add_line_tax_totals_nodes(vals)
        self._ubl_add_line_item_node(vals)
        self._ubl_add_line_price_node(vals)

    def _ubl_add_debit_note_line_nodes(self, vals, filter_function=None):
        nodes = vals['document_node']['cac:DebitNoteLine'] = []
        for sub_vals in self._line_nodes_filter_base_lines(vals, filter_function=filter_function):
            self._ubl_add_debit_note_line_node(sub_vals)
            nodes.append(sub_vals['line_node'])

    def _ubl_add_version_id_node(self, vals):
        vals['document_node']['cbc:UBLVersionID'] = {'_text': None}

    def _ubl_add_customization_id_node(self, vals):
        vals['document_node']['cbc:CustomizationID'] = {'_text': None}

    def _ubl_add_profile_id_node(self, vals):
        vals['document_node']['cbc:ProfileID'] = {'_text': None}

    def _ubl_add_profile_execution_id_node(self, vals):
        vals['document_node']['cbc:ProfileExecutionID'] = {'_text': None}

    def _ubl_add_id_node(self, vals):
        vals['document_node']['cbc:ID'] = {'_text': None}

        if self._is_document(vals, 'invoice', 'credit_note', 'self_invoice', 'self_credit_note'):
            vals['document_node']['cbc:ID']['_text'] = vals['invoice'].name

    def _ubl_add_copy_indicator_node(self, vals):
        vals['document_node']['cbc:CopyIndicator'] = {'_text': None}

    def _ubl_add_uuid_node(self, vals):
        vals['document_node']['cbc:UUID'] = {'_text': None}

    def _ubl_add_issue_date_node(self, vals):
        issue_date_node = vals['document_node']['cbc:IssueDate'] = {'_text': None}
        vals['document_node']['cbc:IssueTime'] = {'_text': None}

        if self._is_document(vals, 'invoice', 'credit_note', 'self_invoice', 'self_credit_note'):
            issue_date_node['_text'] = vals['invoice'].invoice_date

    def _ubl_add_due_date_node(self, vals):
        due_date_node = vals['document_node']['cbc:DueDate'] = {'_text': None}

        if self._is_document(vals, 'invoice', 'credit_note', 'self_invoice', 'self_credit_note'):
            due_date_node['_text'] = vals['invoice'].invoice_date_due

    def _ubl_add_invoice_type_code_node(self, vals):
        vals['document_node']['cbc:InvoiceTypeCode'] = {'_text': None}

    def _ubl_add_credit_note_type_code_node(self, vals):
        vals['document_node']['cbc:CreditNoteTypeCode'] = {'_text': None}

    def _ubl_add_order_type_code_node(self, vals):
        vals['document_node']['cbc:OrderTypeCode'] = {'_text': None}

    def _ubl_add_notes_nodes(self, vals):
        vals['document_node']['cbc:Note'] = []

    def _ubl_add_document_currency_code_node_foreign_currency(self, vals):
        vals['document_node']['cbc:DocumentCurrencyCode'] = {'_text': vals['currency'].name}

    def _ubl_add_document_currency_code_node_company_currency(self, vals):
        vals['document_node']['cbc:DocumentCurrencyCode'] = {'_text': vals['company'].currency_id.name}

    def _ubl_add_document_currency_code_node(self, vals):
        vals['document_node']['cbc:DocumentCurrencyCode'] = {'_text': None}

    def _ubl_add_tax_currency_code_node_company_currency(self, vals):
        vals['document_node']['cbc:TaxCurrencyCode'] = {'_text': vals['company'].currency_id.name}

    def _ubl_add_tax_currency_code_node_empty(self, vals):
        vals['document_node']['cbc:TaxCurrencyCode'] = {'_text': None}

    def _ubl_add_tax_currency_code_node(self, vals):
        vals['document_node']['cbc:TaxCurrencyCode'] = {'_text': None}

    def _ubl_add_buyer_reference_node(self, vals):
        vals['document_node']['cbc:BuyerReference'] = {'_text': None}

    def _ubl_add_invoice_period_nodes(self, vals):
        vals['document_node']['cac:InvoicePeriod'] = {}

    def _ubl_add_order_reference_node(self, vals):
        order_ref_node = vals['document_node']['cac:OrderReference'] = {
            'cbc:ID': {'_text': None},
            'cbc:SalesOrderID': {
                '_text': None,
            },
        }

        if self._is_document(vals, 'invoice', 'credit_note', 'self_invoice', 'self_credit_note'):
            invoice = vals['invoice']

            # Purchase order reference
            # An identifier of a referenced purchase order, issued by the Buyer.
            # Suppose the following case:
            # - Buyer does a RFQ to the Seller.
            # - Seller confirms with a SO.
            # - Buyer converts the RFQ to a PO.
            # => There is no automatic tracking of this information.
            # Instead, the user can encode this information on 'Customer Reference' a.k.a the 'ref' field.
            # Since ID is required, the fallback is also fine and avoid to force the encoding of this
            # manual information.
            order_ref_node['cbc:ID']['_text'] = invoice.ref or invoice.name

            # Sales order reference
            # An identifier of a referenced sales order issued by the Seller.
            if self.module_installed('sale'):
                so_names = set(invoice.invoice_line_ids.sale_line_ids.order_id.mapped('name'))
                if so_names:
                    order_ref_node['cbc:SalesOrderID']['_text'] = ",".join(so_names)

    def _ubl_add_billing_reference_nodes(self, vals):
        vals['document_node']['cac:BillingReference'] = []

    def _ubl_get_partner_bank_address_node(self, vals, partner_bank):
        return {
            'cbc:StreetName': {'_text': partner_bank.street},
            'cbc:AdditionalStreetName': {'_text': partner_bank.street2},
            'cbc:CityName': {'_text': partner_bank.city},
            'cbc:PostalZone': {'_text': partner_bank.zip},
            'cbc:CountrySubentity': {'_text': partner_bank.state_id.name},
            'cbc:CountrySubentityCode': {'_text': partner_bank.state_id.code},
            'cac:Country': {
                'cbc:IdentificationCode': {'_text': partner_bank.country_id.code},
                'cbc:Name': {'_text': partner_bank.country_id.name},
            },
        }

    def _ubl_get_payment_means_payee_financial_account_institution_branch_node_from_partner_bank(self, vals, partner_bank):
        if not partner_bank.bank_bic:
            return None

        return {
            'cbc:ID': {
                '_text': partner_bank.bank_bic,
                'schemeID': 'BIC',
            },
            'cac:FinancialInstitution': {
                'cbc:ID': {
                    '_text': partner_bank.bank_bic,
                    'schemeID': 'BIC',
                },
                'cbc:Name': {'_text': partner_bank.bank_name},
                'cac:Address': self._ubl_get_partner_bank_address_node(vals, partner_bank)
            }
        }

    def _ubl_get_payment_means_payee_financial_account_node_from_partner_bank(self, vals, partner_bank):
        return {
            'cbc:ID': {'_text': partner_bank.sanitized_account_number},
            'cac:FinancialInstitutionBranch': self._ubl_get_payment_means_payee_financial_account_institution_branch_node_from_partner_bank(vals, partner_bank),
        }

    def _ubl_get_payment_means_payer_financial_account_node_from_payer_bank(self, vals, payer_bank):
        return {
            'cbc:ID': {
                '_text': payer_bank.sanitized_account_number,
            },
        }

    def _ubl_get_payment_means_payment_mandate_node_from_mandate(self, vals, mandate):
        return {
            'cbc:ID': {
                '_text': mandate.name,
            },
            'cac:PayerFinancialAccount': self._ubl_get_payment_means_payer_financial_account_node_from_payer_bank(vals, mandate.partner_bank_id),
        }

    def _ubl_add_payment_means_nodes(self, vals):
        vals['document_node']['cac:PaymentMeans'] = []

    def _ubl_get_payment_terms_node_from_payment_term(self, vals, payment_term):
        note = payment_term.note and html2plaintext(payment_term.note) or None
        if not note:
            return

        return {
            'cbc:Note': {'_text': note}
        }

    def _ubl_add_payment_terms_nodes(self, vals):
        nodes = vals['document_node']['cac:PaymentTerms'] = []

        if self._is_document(vals, 'invoice', 'credit_note', 'self_invoice', 'self_credit_note'):
            invoice = vals['invoice']
            if payment_terms_node := self._ubl_get_payment_terms_node_from_payment_term(vals, invoice.invoice_payment_term_id):
                nodes.append(payment_terms_node)

    def _ubl_get_allowance_charge_early_payment_tax_category_node(self, vals, tax_category):
        return {
            '_currency': tax_category['currency'],
            'cbc:ID': {'_text': tax_category['tax_category_code']},
            'cbc:Percent': {'_text': tax_category['percent']},
            'cac:TaxScheme': {
                'cbc:ID': {'_text': tax_category['scheme_id']},
            }
        }

    def _ubl_get_allowance_charge_global_discount_tax_category_node(self, vals, tax_category):
        return {
            '_currency': tax_category['currency'],
            'cbc:ID': {'_text': tax_category['tax_category_code']},
            'cbc:Percent': {'_text': tax_category['percent']},
            'cac:TaxScheme': {
                'cbc:ID': {'_text': tax_category['scheme_id']},
            },
        }

    def _ubl_get_allowance_charge_early_payment_node(self, vals, early_payment_values):
        currency = early_payment_values['currency']
        amount = early_payment_values['amount']
        is_charge = early_payment_values['is_charge']
        return {
            '_currency': currency,
            'cbc:ChargeIndicator': {'_text': 'true' if is_charge else 'false'},
            'cbc:AllowanceChargeReasonCode': {'_text': 'ZZZ' if is_charge else '64'},
            'cbc:AllowanceChargeReason': {'_text': _("Conditional cash/payment discount")},
            'cbc:Amount': {
                '_text': currency.round(abs(amount)),
                'currencyID': currency.name,
            },
            'cac:TaxCategory': [
                self._ubl_get_allowance_charge_early_payment_tax_category_node(vals, tax_category)
                for tax_category in early_payment_values['tax_categories'].values()
            ],
        }

    def _ubl_get_allowance_charge_global_discount_node(self, vals, global_discount_values):
        currency = global_discount_values['currency']
        amount = global_discount_values['amount']
        is_charge = global_discount_values['is_charge']
        return {
            '_currency': currency,
            'cbc:ChargeIndicator': {'_text': 'true' if is_charge else 'false'},
            'cbc:AllowanceChargeReasonCode': {'_text': 'ADK' if is_charge else '95'},
            'cbc:AllowanceChargeReason': {'_text': _("General upsell") if is_charge else _("General discount")},
            'cbc:Amount': {
                '_text': FloatFmt(abs(amount), max_dp=currency.decimal_places),
                'currencyID': currency.name,
            },
            'cac:TaxCategory': [
                self._ubl_get_allowance_charge_global_discount_tax_category_node(vals, tax_category)
                for tax_category in global_discount_values['tax_categories'].values()
            ],
        }

    def _ubl_add_allowance_charge_nodes_early_payment_discount(self, vals, in_foreign_currency=True):
        AccountTax = self.env['account.tax']
        suffix = '_currency' if in_foreign_currency else ''
        currency = vals['currency'] if in_foreign_currency else vals['company_currency']

        allowance_charge_nodes = vals['document_node']['cac:AllowanceCharge']
        base_lines_aggregated_values = AccountTax._aggregate_base_lines_tax_details(
            base_lines=vals['base_lines'],
            grouping_function=lambda base_line, tax_data: self._ubl_default_allowance_charge_early_payment_grouping_key(
                base_line=base_line,
                tax_data=tax_data,
                vals=vals,
                currency=currency,
            ),
        )
        values_per_grouping_key = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_values)
        for grouping_key, values in values_per_grouping_key.items():
            if not grouping_key:
                continue

            allowance_charge_nodes.append(self._ubl_get_allowance_charge_early_payment_node(vals, {
                'currency': currency,
                'amount': values[f'total_excluded{suffix}'],
                'is_charge': values[f'total_excluded{suffix}'] > 0.0,
                'tax_categories': {
                    grouping_key: {
                        **grouping_key,
                        'base_amount': values[f'base_amount{suffix}'],
                        'tax_amount': values[f'tax_amount{suffix}'],
                    },
                },
            }))

    def _ubl_add_allowance_charge_nodes_global_discount(self, vals, in_foreign_currency=True):
        AccountTax = self.env['account.tax']
        suffix = '_currency' if in_foreign_currency else ''
        currency = vals['currency'] if in_foreign_currency else vals['company_currency']

        allowance_charge_nodes = vals['document_node']['cac:AllowanceCharge']
        base_lines_aggregated_values = AccountTax._aggregate_base_lines_tax_details(
            base_lines=vals['base_lines'],
            grouping_function=lambda base_line, tax_data: self._ubl_default_allowance_charge_global_discount_grouping_key(
                base_line=base_line,
                tax_data=tax_data,
                vals=vals,
                currency=currency,
            ),
        )
        values_per_grouping_key = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_values)
        for grouping_key, values in values_per_grouping_key.items():
            if not grouping_key:
                continue

            allowance_charge_nodes.append(
                self._ubl_get_allowance_charge_global_discount_node(vals, {
                    'currency': currency,
                    'amount': values[f'total_excluded{suffix}'],
                    'is_charge': values[f'total_excluded{suffix}'] > 0.0,
                    'tax_categories': {
                        grouping_key: {
                            **grouping_key,
                            'base_amount': values[f'base_amount{suffix}'],
                            'tax_amount': values[f'tax_amount{suffix}'],
                        },
                    },
                }),
            )

    def _ubl_add_allowance_charge_nodes(self, vals):
        vals['document_node']['cac:AllowanceCharge'] = []

        if self._is_document(vals, 'invoice', 'credit_note', 'self_invoice', 'self_credit_note'):
            self._ubl_add_allowance_charge_nodes_early_payment_discount(vals)
            self._ubl_add_allowance_charge_nodes_global_discount(vals)

        # A zero allowance/charge carries no information and breaks BR-CO-11/12
        # because the matching total is omitted when it is 0.
        vals['document_node']['cac:AllowanceCharge'] = [
            node for node in vals['document_node']['cac:AllowanceCharge']
            if not node['_currency'].is_zero(node['cbc:Amount']['_text'])
        ]

    def _ubl_get_tax_category_node(self, vals, tax_category):
        """ Generate the node 'cac:TaxCategory' in 'cac:SubTotal'.

        :param vals:            Some custom data.
        :param tax_category:    An entry of vals['_ubl_values'](['tax_totals']|['withholding_tax_totals'])['tax_subtotals']
                                containing all the necessary data to build the node.
        :return:                A new node in 'cac:TaxTotal'.
        """
        return {
            '_currency': tax_category['currency'],
            'cbc:ID': {'_text': tax_category['tax_category_code']},
            'cbc:Name': {'_text': None},
            'cbc:Percent': {'_text': tax_category['percent']},
            'cbc:TaxExemptionReasonCode': {'_text': tax_category.get('tax_exemption_reason_code')},
            'cbc:TaxExemptionReason': {'_text': tax_category.get('tax_exemption_reason')},
            'cac:TaxScheme': {
                'cbc:ID': {'_text': tax_category['scheme_id']},
            }
        }

    def _ubl_get_tax_subtotal_node(self, vals, tax_subtotal):
        """ Generate the node 'cac:SubTotal' in 'cac:TaxTotal'/'cac:WithholdingTaxTotal'.

        Note: 'cac:TaxCategory' is managed by '_ubl_get_tax_category_node'.

        :param vals:            Some custom data.
        :param tax_subtotal:    An entry of vals['_ubl_values'](['tax_totals']|['withholding_tax_totals'])['tax_subtotals']
                                containing all the necessary data to build the node.
        :return:                A new node in 'cac:TaxTotal'.
        """
        currency = tax_subtotal['currency']
        return {
            '_currency': currency,
            'cbc:TaxableAmount': {
                '_text': FloatFmt(tax_subtotal['base_amount'], min_dp=currency.decimal_places),
                'currencyID': currency.name
            },
            'cbc:TaxAmount': {
                '_text': FloatFmt(tax_subtotal['tax_amount'], min_dp=currency.decimal_places),
                'currencyID': currency.name
            },
            'cbc:Percent': {
                '_text': (
                    tax_subtotal['percent']
                    if tax_subtotal.get('percent') is not None
                    else None
                ),
            },
            'cac:TaxCategory': [
                self._ubl_get_tax_category_node(vals, tax_category)
                for tax_category in tax_subtotal['tax_categories'].values()
            ],
        }

    def _ubl_get_tax_total_node(self, vals, tax_total):
        """ Generate the node 'cac:TaxTotal'.

        Note: 'cac:Subtotal' is managed by '_ubl_get_tax_subtotal_node'.

        :param vals:            Some custom data.
        :param tax_total:       An entry of vals['_ubl_values']['tax_totals'] containing all the necessary data to build the node.
        :return:                A new node in 'cac:TaxTotal'.
        """
        currency = tax_total['currency']
        return {
            '_currency': currency,
            'cbc:TaxAmount': {
                '_text': FloatFmt(tax_total['amount'], min_dp=currency.decimal_places),
                'currencyID': currency.name
            },
            'cac:TaxSubtotal': [
                self._ubl_get_tax_subtotal_node(vals, subtotal)
                for subtotal in tax_total['subtotals'].values()
            ],
        }

    def _ubl_tax_totals_node_grouping_key(self, base_line, tax_data, vals, currency):
        tax_category_key = self._ubl_default_tax_category_grouping_key(base_line, tax_data, vals, currency)
        if tax_category_key:
            tax_subtotal_key = {
                'currency': tax_category_key['currency'],
                'is_withholding': tax_category_key['is_withholding'],
                'tax_category_code': tax_category_key['tax_category_code'],
                'scheme_id': tax_category_key['scheme_id'],
                'percent': tax_category_key['percent'],
            }
        else:
            tax_subtotal_key = None
        if tax_category_key:
            tax_total_key = {
                'is_withholding': tax_category_key['is_withholding'],
                'currency': currency,
            }
        else:
            tax_total_key = None
        return {
            'tax_category_key': tax_category_key,
            'tax_subtotal_key': tax_subtotal_key,
            'tax_total_key': tax_total_key
        }

    def _ubl_add_tax_totals_nodes(self, vals):
        AccountTax = self.env['account.tax']
        base_lines = vals['base_lines']
        company = vals['company']
        company_currency = company.currency_id
        currency = vals['currency_id']

        iter_currency = [(currency, '_currency')]
        if currency != company_currency:
            iter_currency.append((company_currency, ''))

        # Since we have to combine 3 keys given by the same grouping key but used at 3 different places, we compute them in advance.
        # /!\ Even without tax, a base line could get a grouping key for a 0% tax without any real record set.
        new_base_lines = [
            {
                **base_line,
                '_tax_totals_keys': {
                    (tax_data['tax'] if tax_data else None, currency): self._ubl_tax_totals_node_grouping_key(base_line, tax_data, vals, currency)
                    for currency, _suffix in iter_currency
                    for tax_data in base_line['tax_details']['taxes_data'] or [None]
                }
            }
            for base_line in base_lines
        ]

        collected_tax_totals_values = {
            'cac:TaxTotal': {},
            'cac:WithholdingTaxTotal': {},
        }
        for sub_currency, suffix in iter_currency:

            # tax_totals / withholding_tax_totals

            base_lines_aggregated_values = AccountTax._aggregate_base_lines_tax_details(
                base_lines=new_base_lines,
                grouping_function=lambda base_line, tax_data: base_line['_tax_totals_keys'][(tax_data or {}).get('tax'), sub_currency]['tax_total_key']
            )
            values_per_grouping_key = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_values)
            for grouping_key, values in values_per_grouping_key.items():
                if not grouping_key:
                    continue

                if grouping_key['is_withholding']:
                    target_key = 'cac:WithholdingTaxTotal'
                    sign = -1
                else:
                    target_key = 'cac:TaxTotal'
                    sign = 1

                collected_tax_totals_values[target_key][frozendict(grouping_key)] = {
                    **grouping_key,
                    'amount': sign * values[f'tax_amount{suffix}'],
                    'subtotals': {},
                }

            # tax_subtotals

            base_lines_aggregated_values = AccountTax._aggregate_base_lines_tax_details(
                base_lines=new_base_lines,
                grouping_function=lambda base_line, tax_data: {
                    k: v
                    for k, v in base_line['_tax_totals_keys'][(tax_data or {}).get('tax'), sub_currency].items()
                    if k in ('tax_total_key', 'tax_subtotal_key')
                },
            )
            values_per_grouping_key = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_values)
            for grouping_key, values in values_per_grouping_key.items():
                if not grouping_key:
                    continue
                tax_total_key = grouping_key['tax_total_key']
                tax_subtotal_key = grouping_key['tax_subtotal_key']
                if not tax_total_key or not tax_subtotal_key:
                    continue

                if tax_total_key['is_withholding']:
                    target_key = 'cac:WithholdingTaxTotal'
                    sign = -1
                else:
                    target_key = 'cac:TaxTotal'
                    sign = 1

                tax_total_values = collected_tax_totals_values[target_key][frozendict(tax_total_key)]
                tax_total_values['subtotals'][frozendict(tax_subtotal_key)] = {
                    **tax_subtotal_key,
                    'base_amount': values[f'base_amount{suffix}'],
                    'tax_amount': sign * values[f'tax_amount{suffix}'],
                    'tax_categories': {},
                }

            # tax_categories

            base_lines_aggregated_values = AccountTax._aggregate_base_lines_tax_details(
                base_lines=new_base_lines,
                grouping_function=lambda base_line, tax_data: base_line['_tax_totals_keys'][(tax_data or {}).get('tax'), sub_currency],
            )
            values_per_grouping_key = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_values)
            for grouping_key, values in values_per_grouping_key.items():
                if not grouping_key:
                    continue
                tax_total_key = grouping_key['tax_total_key']
                tax_subtotal_key = grouping_key['tax_subtotal_key']
                tax_category_key = grouping_key['tax_category_key']
                if not tax_total_key or not tax_subtotal_key or not tax_category_key:
                    continue

                if tax_total_key['is_withholding']:
                    target_key = 'cac:WithholdingTaxTotal'
                    sign = -1
                else:
                    target_key = 'cac:TaxTotal'
                    sign = 1

                tax_total_values = collected_tax_totals_values[target_key][frozendict(tax_total_key)]
                tax_subtotal_values = tax_total_values['subtotals'][frozendict(tax_subtotal_key)]
                tax_subtotal_values['tax_categories'][frozendict(tax_category_key)] = {
                    **tax_category_key,
                    'base_amount': values[f'base_amount{suffix}'],
                    'tax_amount': sign * values[f'tax_amount{suffix}'],
                }

        for key, tax_totals_values in collected_tax_totals_values.items():
            nodes = vals['document_node'][key] = []
            for tax_total_values in tax_totals_values.values():
                tax_total_node = self._ubl_get_tax_total_node(vals, tax_total_values)
                nodes.append(tax_total_node)

    def _ubl_add_legal_monetary_total_line_extension_amount_node(self, vals, in_foreign_currency=True):
        currency = vals['currency_id'] if in_foreign_currency else vals['company_currency']

        line_extension_amount = sum(
            line_node['cbc:LineExtensionAmount']['_text']
            for line_key in ('cac:InvoiceLine', 'cac:CreditNoteLine', 'cac:DebitNoteLine')
            for line_node in vals['document_node'].get(line_key, [])
        )
        vals['legal_monetary_total_node']['cbc:LineExtensionAmount'] = {
            '_text': FloatFmt(line_extension_amount, min_dp=currency.decimal_places),
            'currencyID': currency.name,
        }

    def _ubl_add_legal_monetary_total_tax_exclusive_amount_node(self, vals, in_foreign_currency=True):
        """ The total amount of the document without TAX including all line net amounts
            minus sum of allowance amount on document level
            plus sum of charges on document level.
        """
        currency = vals['currency_id'] if in_foreign_currency else vals['company_currency']
        node = vals['legal_monetary_total_node']

        tax_exlusive_amount = node['cbc:LineExtensionAmount']['_text']
        document_node = vals['document_node']
        for allowance_charge_node in document_node['cac:AllowanceCharge']:
            sign = 1 if allowance_charge_node['cbc:ChargeIndicator']['_text'] == 'true' else -1
            tax_exlusive_amount += sign * allowance_charge_node['cbc:Amount']['_text']

        node['cbc:TaxExclusiveAmount'] = {
            '_text': FloatFmt(
                tax_exlusive_amount,
                min_dp=currency.decimal_places,
            ),
            'currencyID': currency.name,
        }

    def _ubl_add_legal_monetary_total_tax_inclusive_amount_node(self, vals, in_foreign_currency=True):
        currency = vals['currency_id'] if in_foreign_currency else vals['company_currency']
        document_node = vals['document_node']
        node = vals['legal_monetary_total_node']

        tax_amount = sum(
            tax_total_node['cbc:TaxAmount']['_text']
                for tax_total_node in document_node['cac:TaxTotal']
                if tax_total_node['_currency'] == currency
        ) + sum(
            -tax_total_node['cbc:TaxAmount']['_text']
                for tax_total_node in document_node['cac:WithholdingTaxTotal']
                if tax_total_node['_currency'] == currency
        )

        node['cbc:TaxInclusiveAmount'] = {
            '_text': FloatFmt(
                node['cbc:TaxExclusiveAmount']['_text'] + tax_amount,
                min_dp=currency.decimal_places,
            ),
            'currencyID': currency.name,
        }

    def _ubl_add_legal_monetary_total_allowance_charge_total_amount_node(self, vals, in_foreign_currency=True):
        currency = vals['currency_id'] if in_foreign_currency else vals['company_currency']
        node = vals['legal_monetary_total_node']

        total_allowance = sum(
            allowance_node['cbc:Amount']['_text']
                for allowance_node in vals['document_node']['cac:AllowanceCharge']
                if allowance_node['cbc:ChargeIndicator']['_text'] == 'false'
        )
        total_charge = sum(
            charge_node['cbc:Amount']['_text']
                for charge_node in vals['document_node']['cac:AllowanceCharge']
                if charge_node['cbc:ChargeIndicator']['_text'] == 'true'
        )

        node.update({
            'cbc:AllowanceTotalAmount': {
                '_text': FloatFmt(total_allowance, min_dp=currency.decimal_places),
                'currencyID': currency.name,
            } if total_allowance else None,
            'cbc:ChargeTotalAmount': {
                '_text': FloatFmt(total_charge, min_dp=currency.decimal_places),
                'currencyID': currency.name,
            } if total_charge else None,
        })

    def _ubl_add_legal_monetary_total_prepaid_payable_amount_node(self, vals, in_foreign_currency=True):
        currency = vals['currency_id'] if in_foreign_currency else vals['company_currency']
        node = vals['legal_monetary_total_node']

        payable_rounding_amount = (node['cbc:PayableRoundingAmount'] or {}).get('_text') or 0.0
        node['cbc:PrepaidAmount'] = {
            '_text': FloatFmt(0.0, min_dp=currency.decimal_places),
            'currencyID': currency.name,
        }
        node['cbc:PayableAmount'] = {
            '_text': FloatFmt(
                node['cbc:TaxInclusiveAmount']['_text']
                + payable_rounding_amount,
                min_dp=currency.decimal_places,
            ),
            'currencyID': currency.name,
        }

        if self._is_document(vals, 'invoice', 'credit_note', 'self_invoice', 'self_credit_note'):
            invoice = vals['invoice']

            if in_foreign_currency:
                amount_total = invoice.amount_total
                amount_residual = invoice.amount_residual
            else:
                amount_total = invoice.amount_total_signed * -invoice.direction_sign
                amount_residual = invoice.amount_residual_signed * -invoice.direction_sign

            node['cbc:PayableAmount']['_text'] = FloatFmt(
                amount_residual,
                min_dp=currency.decimal_places,
            )
            node['cbc:PrepaidAmount']['_text'] = FloatFmt(
                amount_total - amount_residual,
                min_dp=currency.decimal_places,
            )

        if self._is_document(vals, 'invoice', 'credit_note', 'self_invoice', 'self_credit_note'):
            invoice = vals['invoice']

            if in_foreign_currency:
                amount_total = invoice.amount_total
                amount_residual = invoice.amount_residual
            else:
                amount_total = invoice.amount_total_signed * -invoice.direction_sign
                amount_residual = invoice.amount_residual_signed * -invoice.direction_sign

            node['cbc:PayableAmount']['_text'] = FloatFmt(
                amount_residual,
                min_dp=currency.decimal_places,
            )
            node['cbc:PrepaidAmount']['_text'] = FloatFmt(
                amount_total - amount_residual,
                min_dp=currency.decimal_places,
            )

    def _ubl_add_legal_monetary_total_payable_rounding_amount_node(self, vals):
        AccountTax = self.env['account.tax']
        base_lines = vals['base_lines']
        currency = vals['currency_id']
        node = vals['legal_monetary_total_node']
        tax_inclusive_amount = node['cbc:TaxInclusiveAmount']['_text']

        base_lines_aggregated_values = AccountTax._aggregate_base_lines_tax_details(
            base_lines=base_lines,
            grouping_function=lambda base_line, tax_data: True,
        )
        values_per_grouping_key = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_values)
        expected_tax_inclusive_amount = sum(
             values['total_excluded_currency'] + values['tax_amount_currency']
             for values in values_per_grouping_key.values()
        )

        payable_rounding_amount = expected_tax_inclusive_amount - tax_inclusive_amount
        if currency.is_zero(payable_rounding_amount):
            node['cbc:PayableRoundingAmount'] = {
                '_text': None,
                'currencyID': None,
            }
        else:
            node['cbc:PayableRoundingAmount'] = {
                '_text': FloatFmt(payable_rounding_amount, min_dp=currency.decimal_places),
                'currencyID': currency.name,
            }

    def _ubl_add_legal_monetary_total_node(self, vals):
        node = vals['document_node']['cac:LegalMonetaryTotal'] = {}
        sub_vals = {**vals, 'legal_monetary_total_node': node}
        self._ubl_add_legal_monetary_total_line_extension_amount_node(sub_vals)
        self._ubl_add_legal_monetary_total_tax_exclusive_amount_node(sub_vals)
        self._ubl_add_legal_monetary_total_tax_inclusive_amount_node(sub_vals)
        self._ubl_add_legal_monetary_total_allowance_charge_total_amount_node(sub_vals)
        self._ubl_add_legal_monetary_total_payable_rounding_amount_node(sub_vals)
        self._ubl_add_legal_monetary_total_prepaid_payable_amount_node(sub_vals)

    def _ubl_add_requested_monetary_total_node(self, vals):
        node = vals['document_node']['cac:RequestedMonetaryTotal'] = {}
        sub_vals = {**vals, 'legal_monetary_total_node': node}
        self._ubl_add_legal_monetary_total_line_extension_amount_node(sub_vals)
        self._ubl_add_legal_monetary_total_tax_exclusive_amount_node(sub_vals)
        self._ubl_add_legal_monetary_total_tax_inclusive_amount_node(sub_vals)
        self._ubl_add_legal_monetary_total_allowance_charge_total_amount_node(sub_vals)
        self._ubl_add_legal_monetary_total_payable_rounding_amount_node(sub_vals)
        self._ubl_add_legal_monetary_total_prepaid_payable_amount_node(sub_vals)

    def _fill_document_values_invoice(self, vals):
        self._ubl_add_version_id_node(vals)
        self._ubl_add_customization_id_node(vals)
        self._ubl_add_profile_id_node(vals)
        self._ubl_add_profile_execution_id_node(vals)
        self._ubl_add_invoice_period_nodes(vals)
        self._ubl_add_id_node(vals)
        self._ubl_add_copy_indicator_node(vals)
        self._ubl_add_uuid_node(vals)
        self._ubl_add_issue_date_node(vals)
        self._ubl_add_due_date_node(vals)
        self._ubl_add_invoice_type_code_node(vals)
        self._ubl_add_notes_nodes(vals)
        self._ubl_add_document_currency_code_node(vals)
        self._ubl_add_tax_currency_code_node(vals)
        self._ubl_add_buyer_reference_node(vals)
        self._ubl_add_order_reference_node(vals)
        self._ubl_add_billing_reference_nodes(vals)
        self._ubl_add_accounting_supplier_party_node(vals)
        self._ubl_add_accounting_customer_party_node(vals)
        self._ubl_add_delivery_nodes(vals)
        self._ubl_add_payment_means_nodes(vals)
        self._ubl_add_payment_terms_nodes(vals)
        self._ubl_add_allowance_charge_nodes(vals)
        self._ubl_add_invoice_line_nodes(vals)
        self._ubl_add_tax_totals_nodes(vals)
        self._ubl_add_legal_monetary_total_node(vals)

    def _fill_document_values_credit_note(self, vals):
        self._ubl_add_version_id_node(vals)
        self._ubl_add_customization_id_node(vals)
        self._ubl_add_profile_id_node(vals)
        self._ubl_add_profile_execution_id_node(vals)
        self._ubl_add_invoice_period_nodes(vals)
        self._ubl_add_id_node(vals)
        self._ubl_add_copy_indicator_node(vals)
        self._ubl_add_uuid_node(vals)
        self._ubl_add_issue_date_node(vals)
        self._ubl_add_credit_note_type_code_node(vals)
        self._ubl_add_notes_nodes(vals)
        self._ubl_add_document_currency_code_node(vals)
        self._ubl_add_tax_currency_code_node(vals)
        self._ubl_add_buyer_reference_node(vals)
        self._ubl_add_order_reference_node(vals)
        self._ubl_add_billing_reference_nodes(vals)
        self._ubl_add_accounting_supplier_party_node(vals)
        self._ubl_add_accounting_customer_party_node(vals)
        self._ubl_add_delivery_nodes(vals)
        self._ubl_add_payment_means_nodes(vals)
        self._ubl_add_payment_terms_nodes(vals)
        self._ubl_add_allowance_charge_nodes(vals)
        self._ubl_add_credit_note_line_nodes(vals)
        self._ubl_add_tax_totals_nodes(vals)
        self._ubl_add_legal_monetary_total_node(vals)

    def _fill_document_values_debit_note(self, vals):
        self._ubl_add_version_id_node(vals)
        self._ubl_add_customization_id_node(vals)
        self._ubl_add_profile_id_node(vals)
        self._ubl_add_profile_execution_id_node(vals)
        self._ubl_add_invoice_period_nodes(vals)
        self._ubl_add_id_node(vals)
        self._ubl_add_copy_indicator_node(vals)
        self._ubl_add_uuid_node(vals)
        self._ubl_add_issue_date_node(vals)
        self._ubl_add_notes_nodes(vals)
        self._ubl_add_document_currency_code_node(vals)
        self._ubl_add_tax_currency_code_node(vals)
        self._ubl_add_buyer_reference_node(vals)
        self._ubl_add_order_reference_node(vals)
        self._ubl_add_billing_reference_nodes(vals)
        self._ubl_add_accounting_supplier_party_node(vals)
        self._ubl_add_accounting_customer_party_node(vals)
        self._ubl_add_delivery_nodes(vals)
        self._ubl_add_payment_means_nodes(vals)
        self._ubl_add_payment_terms_nodes(vals)
        self._ubl_add_allowance_charge_nodes(vals)
        self._ubl_add_debit_note_line_nodes(vals)
        self._ubl_add_tax_totals_nodes(vals)
        self._ubl_add_requested_monetary_total_node(vals)

    def _fill_template_values(self, vals):
        if self._is_document(vals, 'invoice', 'self_invoice'):
            vals['document_node']['_template'] = Invoice
        elif self._is_document(vals, 'credit_note', 'self_credit_note'):
            vals['document_node']['_template'] = CreditNote
        elif self._is_document(vals, 'debit_note'):
            vals['document_node']['_template'] = DebitNote

    def _fill_nsmap_values(self, vals):
        nsmap = vals['document_node']['_nsmap']

        if self._is_document(vals, 'invoice', 'self_invoice'):
            nsmap[None] = "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
        elif self._is_document(vals, 'credit_note', 'self_credit_note'):
            nsmap[None] = "urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2"
        elif self._is_document(vals, 'debit_note'):
            nsmap[None] = "urn:oasis:names:specification:ubl:schema:xsd:DebitNote-2"

        nsmap['cac'] = "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
        nsmap['cbc'] = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"
        nsmap['ext'] = "urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2"

    def _fill_document_values(self, vals):
        self._fill_template_values(vals)
        self._fill_nsmap_values(vals)

        if self._is_document(vals, 'invoice', 'self_invoice'):
            self._fill_document_values_invoice(vals)
        elif self._is_document(vals, 'credit_note', 'self_credit_note'):
            self._fill_document_values_credit_note(vals)
        elif self._is_document(vals, 'debit_note'):
            self._fill_document_values_debit_note(vals)

    def _export_document_node_constraints(self, vals):
        return {}

    def _export_document(self, vals):
        vals['document_node'] = {
            '_nsmap': {},
            '_template': Invoice,
        }
        self._fill_document_values(vals)

        vals['constraints'] = {
            k: v
            for k, v in self._export_document_node_constraints(vals).items()
            if v
        }
        return vals

    def _ubl_add_values_document_type(self, vals):
        invoice = vals['invoice']

        if invoice.move_type == 'out_invoice':
            document_type = 'invoice'
        elif invoice.move_type == 'out_refund':
            document_type = 'credit_note'
        elif invoice.move_type == 'in_invoice':
            document_type = 'self_invoice'
        elif invoice.move_type == 'in_refund':
            document_type = 'self_credit_note'

        self._define_document_type(vals, document_type)

    def _ubl_get_collapsed_base_line_grouping_key(self, base_line):
        """ The lines of a collapsed section merged into one: those sharing their taxes, by default.
        A format adds the values a single line must not mix.

        :param base_line:   A base line of a collapsed section.
        :return:            A dict, added to the taxes in the grouping key of
                            account.tax._reduce_base_lines_with_grouping_function.
        """
        # TO BE REMOVED IN MASTER
        return {}

    def _preprocess_base_lines(self, invoice, base_lines):
        """Collapse the base_lines of sections/subsections flagged with 'collapse_composition'.

        For each section or subsection with `collapse_composition` enabled, all of its
        product base_lines are hidden and replaced by a single base_line per
        tax group, whose amounts are the sum of the hidden lines it represents.

        base_lines belonging to sections without `collapse_composition` are left untouched.
        """
        # TO BE REMOVED IN MASTER
        AccountTax = self.env['account.tax']

        def _get_collapsed_section_line_ids(invoice, base_lines):
            """Return collapse roots (sections/subsections), their subsections, and the hidden product lines."""

            collapsed_roots = invoice.invoice_line_ids.filtered(
                lambda line: line.display_type in ('line_section', 'line_subsection')
                and all([line.collapse_composition, not line.parent_id.collapse_composition]),  # a collapsed subsection of a collapsed section shouldn't be considered as a root
            )
            hidden_lines = [
                bl for bl in base_lines
                if bl['record'].parent_id in collapsed_roots  # children of a collapsed section
                or bl['record'].parent_id.parent_id in collapsed_roots  # children of a standalone collapsed subsection
            ]
            return collapsed_roots, hidden_lines

        def _get_collapsed_section_base_lines(invoice, hidden_base_lines, collapsed_roots):
            """For each collapsed (section/subsection), return one base_line per tax group."""

            result = []
            for section in collapsed_roots:
                section_bls = [
                    bl for bl in hidden_base_lines
                    if section in (bl['record'].parent_id, bl['record'].parent_id.parent_id)
                ]
                if not section_bls:
                    continue

                reduced_lines = AccountTax._reduce_base_lines_with_grouping_function(
                    section_bls,
                    grouping_function=self._ubl_get_collapsed_base_line_grouping_key,
                )

                for bl in reduced_lines:
                    bl.update({
                        'name': section.name,
                        '_line_name': section.name,
                        'product_id': self.env['product.product'],
                    })
                result.extend(reduced_lines)
            return result

        collapsed_roots, hidden_lines = _get_collapsed_section_line_ids(invoice, base_lines)
        if not hidden_lines:
            return base_lines

        # Keep the original document order
        # A hidden line is dropped, and its section's collapsed lines are inserted once, in place of its first hidden line.
        preprocessed_base_lines = []
        inserted_sections = set()
        for bl in base_lines:
            if bl not in hidden_lines:
                preprocessed_base_lines.append(bl)
                continue
            record = bl['record']
            section = record.parent_id if record.parent_id in collapsed_roots else record.parent_id.parent_id
            if section not in inserted_sections:
                preprocessed_base_lines += _get_collapsed_section_base_lines(invoice, hidden_lines, [section])
                inserted_sections.add(section)

        return preprocessed_base_lines

    def _init_invoice_export_values(self, invoice):
        vals = {'invoice': invoice.with_context(lang=invoice.partner_id.lang)}

        self._ubl_add_values_document_type(vals)
        self._ubl_add_values_company(vals, invoice.company_id)
        self._ubl_add_values_currency(vals, invoice.currency_id)
        if self._is_document(vals, 'invoice', 'credit_note'):
            customer = invoice.partner_id
            supplier = invoice.company_id.partner_id
            delivery = invoice.partner_shipping_id or customer
        elif self._is_document(vals, 'self_invoice', 'self_credit_note'):
            customer = invoice.company_id.partner_id
            supplier = invoice.partner_id
            delivery = customer.child_ids.filtered(lambda p: p.type == 'delivery')[:1] or customer

        self._ubl_add_values_supplier(vals, supplier)
        self._ubl_add_values_customer(vals, customer)
        self._ubl_add_values_delivery(vals, delivery)

        vals['base_lines'], vals['tax_lines'] = invoice._get_rounded_base_and_tax_lines()

        # Collapse the base_lines of sections/subsections flagged with 'collapse_composition'.
        self._invoice_collapse_base_lines_composition(vals)

        # Ease the customizations by adding a shortcut to retrieve the invoice lines quickly.
        for base_line in vals['base_lines']:
            invoice_line = base_line['record']
            if isinstance(invoice_line, models.Model):
                base_line['invoice_line'] = invoice_line
            else:
                base_line['invoice_line'] = None

        return vals

    def _export_invoice(self, invoice):
        """ Generates an UBL 2.1 xml for a given invoice, using the new dict_to_xml helpers. """

        # 1. Validate the structure of the taxes
        self._validate_taxes(invoice.invoice_line_ids.tax_ids)

        # 2. Instantiate the XML builder
        vals = self._init_invoice_export_values(invoice)
        self._export_document(vals)

        # 3. Run constraints
        errors = [constraint for constraint in vals['constraints'].values() if constraint]

        # 4. Render the XML
        xml_content = dict_to_xml(
            vals['document_node'],
            nsmap=vals['document_node']['_nsmap'],
            template=vals['document_node']['_template']
        )

        # 5. Format the XML
        return etree.tostring(xml_content, xml_declaration=True, encoding='UTF-8'), set(errors)

    # -------------------------------------------------------------------------
    # IMPORT: INVOICE
    # -------------------------------------------------------------------------

    def _get_import_document_amount_sign(self, tree):
        """
        In UBL, an invoice has tag 'Invoice' and a credit note has tag 'CreditNote'. However, a credit note can be
        expressed as an invoice with negative amounts. For this case, we need a factor to take the opposite
        of each quantity in the invoice.
        """
        if tree.tag == '{urn:oasis:names:specification:ubl:schema:xsd:Invoice-2}Invoice':
            amount_node = tree.find('.//{*}LegalMonetaryTotal/{*}TaxInclusiveAmount')
            if amount_node is not None and float(amount_node.text) < 0:
                return 'refund', -1
            return 'invoice', 1
        if tree.tag == '{urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2}CreditNote':
            return 'refund', 1
        return None, None

    def _import_ubl_init_collected_values(self, invoice, collected_values):
        return self._import_init_collected_values(invoice, collected_values)

    def _import_ubl_invoice_document_sign(self, collected_values):
        self._import_invoice_document_sign(collected_values)

    def _import_ubl_invoice_update_move_type(self, collected_values):
        self._import_invoice_update_move_type(collected_values)

    def _import_ubl_invoice_add_customer_values(self, collected_values):
        customer_values = collected_values['customer_values'] = {}
        odoo_document_type = collected_values['odoo_document_type']
        party_tag = "AccountingCustomerParty" if odoo_document_type == 'sale' else "AccountingSupplierParty"
        tree = collected_values['tree']
        party_node = tree.find(f"./{{*}}{party_tag}/{{*}}Party")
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
        if (node := party_node.find(".//{*}EndpointID")) is not None and node.text:
            scheme, value = node.attrib.get('schemeID'), node.text.strip()
            customer_values['routing_scheme'] = scheme
            customer_values['routing_endpoint'] = value
            meta = self.env['res.partner']._get_all_identifiers_metadata_by_scheme().get(scheme)
            if meta and meta['key'] in self.env['res.partner']._get_all_additional_identifiers_metadata():
                customer_values.setdefault('additional_identifiers', {})[meta['key']] = value

        if not customer_values['vat'] and (country_code := customer_values.get('country_code')):
            vat_scheme = get_tin_metadata_of_country(country_code).get('scheme')
            if vat := party_node.findtext(f".//{{*}}PartyIdentification/{{*}}ID[@schemeID='{vat_scheme}']"):
                customer_values['vat'] = vat

    def _import_ubl_retrieve_customer_search_plan(self, collected_values):
        ResPartner = self.env['res.partner']
        return [
            ResPartner._import_retrieve_customer_from_vat,
            ResPartner._import_retrieve_customer_from_additional_identifiers,
            ResPartner._import_retrieve_customer_from_routing_identifier,
            ResPartner._import_retrieve_customer_from_bank_account_number,
            ResPartner._import_retrieve_customer_from_email,
            ResPartner._import_retrieve_customer_from_phone,
            ResPartner._import_retrieve_customer_from_name,
        ]

    def _import_retrieve_customer_search_plan(self, collected_values):
        return self._import_ubl_retrieve_customer_search_plan(collected_values)

    def _import_ubl_retrieve_customer(self, collected_values):
        self._import_retrieve_customer(collected_values)

    def _import_ubl_create_missing_customer(self, collected_values):
        self._import_create_missing_customer(collected_values)

    def _import_ubl_invoice_add_currency_values(self, collected_values):
        currency_values = collected_values['currency_values'] = {}
        tree = collected_values['tree']
        currency_values['currency_code'] = tree.findtext('.//{*}DocumentCurrencyCode')

    def _import_ubl_invoice_add_currency(self, collected_values):
        self._import_invoice_add_currency(collected_values)

    def _import_ubl_invoice_add_issue_date(self, collected_values):
        tree = collected_values['tree']
        issue_date_str = tree.findtext('./{*}IssueDate')
        if issue_date_str:
            collected_values['to_write']['invoice_date'] = fields.Date.from_string(issue_date_str)

    def _import_ubl_invoice_add_due_date(self, collected_values):
        tree = collected_values['tree']
        due_date_str = tree.findtext('./{*}DueDate')
        if not due_date_str:
            due_date_str = tree.findtext('./{*}PaymentMeans/{*}PaymentDueDate')
        if due_date_str:
            collected_values['to_write']['invoice_date_due'] = fields.Date.from_string(due_date_str)

    def _import_ubl_invoice_add_partner_bank_values(self, collected_values):
        partner_bank_values = collected_values['partner_bank_values'] = {}
        tree = collected_values['tree']
        party_node_list = tree.findall("./{*}PaymentMeans/{*}PayeeFinancialAccount/{*}ID")
        partner_bank_values['account_numbers'] = {party_node.text for party_node in party_node_list}

    def _import_ubl_retrieve_partner_bank(self, collected_values):
        self._import_retrieve_partner_bank(collected_values)

    def _import_ubl_invoice_add_ref(self, collected_values):
        tree = collected_values['tree']
        odoo_document_type = collected_values['odoo_document_type']
        if ref := tree.findtext('./{*}ID'):
            if odoo_document_type == 'sale' and collected_values['invoice'].quick_edit_mode:
                collected_values['to_write']['name'] = ref
            else:
                collected_values['to_write']['ref'] = ref

    def _import_ubl_invoice_add_invoice_origin(self, collected_values):
        tree = collected_values['tree']
        invoice_origin = tree.findtext('./{*}OrderReference/{*}ID')
        if not invoice_origin and self.module_installed('purchase'):
            sequence = self.env['ir.sequence'].search([
                ('code', '=', 'purchase.order'),
                ('company_id', 'in', [collected_values['company'].id, False]),
            ], order='company_id', limit=1)
            if sequence:
                prefix, suffix = sequence._get_prefix_suffix()
                pattern = f'{prefix}\\d{{{sequence.padding}}}{suffix}'
                refs = re.findall(pattern, ' '.join([desc.text for desc in tree.findall('.//{*}Item/{*}Description') if desc.text]))
                invoice_origin = ' '.join(refs)
                collected_values['file_data']['invoice_origin_from_description'] = bool(invoice_origin)

        if invoice_origin:
            collected_values['to_write']['invoice_origin'] = invoice_origin

    def _import_ubl_invoice_add_narration(self, collected_values):
        if narration := ''.join(f'<p>{note}</p>' for note in self._get_notes(collected_values)):
            collected_values['to_write']['narration'] = narration

    @api.model
    def _get_notes(self, collected_values):
        tree = collected_values["tree"]
        nodes = tree.findall("./{*}Note") + tree.findall("./{*}PaymentTerms/{*}Note")
        return [html_escape(node.text) for node in nodes if node.text]

    def _import_ubl_invoice_add_payment_reference(self, collected_values):
        tree = collected_values['tree']
        payment_references = []
        for node in tree.findall('./{*}PaymentMeans/{*}PaymentID'):
            if note := node.text:
                payment_references.append(note)

        if payment_reference := ','.join(unique(payment_references)):
            collected_values['to_write']['payment_reference'] = payment_reference

    def _import_ubl_invoice_add_delivery(self, collected_values):
        tree = collected_values['tree']
        delivery_date_str = tree.findtext('.//{*}Delivery/{*}ActualDeliveryDate')
        if delivery_date_str:
            collected_values['to_write']['delivery_date'] = fields.Date.from_string(delivery_date_str)

    def _import_ubl_invoice_add_incoterm_values(self, collected_values):
        incoterm_values = collected_values['incoterm_values'] = {}
        codes = incoterm_values['codes'] = set()
        tree = collected_values['tree']
        for node in tree.findall('./{*}TransportExecutionTerms/{*}DeliveryTerms/{*}ID'):
            if text := node.text:
                codes.add(text)

    def _import_ubl_invoice_add_incoterm(self, collected_values):
        incoterm_values = collected_values['incoterm_values']
        codes = incoterm_values['codes']
        if len(codes) == 1:
            code = next(iter(codes))
            incoterm = self.env['account.incoterms'].search([('code', '=', code)], limit=1)
        else:
            incoterm = None

        incoterm_values['incoterm'] = incoterm
        if incoterm:
            collected_values['to_write']['invoice_incoterm_id'] = incoterm.id

    def _import_ubl_invoice_add_prepaid_amount(self, collected_values):
        file_document_sign = collected_values['file_document_sign']
        currency = collected_values['currency_values']['currency']
        tree = collected_values['tree']
        prepaid_amount_str = tree.findtext('./{*}LegalMonetaryTotal/{*}PrepaidAmount')
        prepaid_amount = file_document_sign * float(prepaid_amount_str or 0.0)
        if currency.is_zero(prepaid_amount):
            return

        collected_values['prepaid_amount'] = prepaid_amount
        formatted_prepaid_amount = formatLang(self.env, prepaid_amount, currency_obj=currency)
        collected_values['logs'].append(_("A payment of %s was detected.", formatted_prepaid_amount))

    def _import_ubl_invoice_add_tax_total_values(self, collected_values):
        file_document_sign = collected_values['file_document_sign']
        odoo_document_type = collected_values['odoo_document_type']
        currency = collected_values['currency_values']['currency']

        taxes_values = collected_values['tax_total_values'] = {}
        tree = collected_values['tree']
        for subtotal_elem in tree.findall('./{*}TaxTotal/{*}TaxSubtotal'):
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
            if collected_values['company'].vat_disabled and percentage is None and category_code == 'O':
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
                'type_tax_use': odoo_document_type,
                'amount': percentage,
                'ubl_cii_tax_category_code': category_code,
                'tax_amount_currency': 0.0,
                'related_taxes_values': [],
            })
            tax_values['tax_amount_currency'] += file_document_sign * float(amount)

    def _import_ubl_invoice_add_allowances_charges_values(self, collected_values):
        tree = collected_values['tree']
        odoo_document_type = collected_values['odoo_document_type']
        allowances = collected_values['allowances'] = []
        charges = collected_values['charges'] = []
        taxes_values = collected_values['taxes_values'] = []
        tax_total_values = collected_values['tax_total_values']

        for element in tree.iterfind('./{*}AllowanceCharge'):
            reason = element.findtext('./{*}AllowanceChargeReason')
            reason_code = element.findtext('./{*}AllowanceChargeReasonCode')
            charge_indicator = element.findtext('./{*}ChargeIndicator')
            amount_str = element.findtext('./{*}Amount')
            base_amount_str = element.findtext('./{*}BaseAmount')
            multiplier_factor_numeric_str = element.findtext('./{*}MultiplierFactorNumeric')
            percentage_str = element.findtext('./{*}TaxCategory/{*}Percent')
            category_code = element.findtext('./{*}TaxCategory/{*}ID')

            if amount_str:
                amount = float(amount_str)
            else:
                amount = 0.0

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
            tax_values = self._import_ubl_invoice_line_prepare_classified_tax_category_tax_values(collected_values, tax_category_tree)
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
                'name': reason,
                'amount_type': 'percent',
                'type_tax_use': odoo_document_type,
                'ubl_cii_tax_category_code': category_code,
                'amount': percentage,
                '_tax_key': tax_key,
            }
            taxes_values.append(tax_values)

    def _import_ubl_invoice_line_add_name(self, collected_values):
        """
        In UBL, both Name and Description elements are optional
        An item may contain multiple Description elements
        """
        line_tree = collected_values['line_tree']
        collected_values['name'] = name = line_tree.findtext('.//{*}Item/{*}Name')
        description_parts = [
            description_elem.text
            for description_elem in line_tree.iterfind('.//{*}Item/{*}Description')
            if description_elem.text
        ]
        description = '\n'.join(description_parts)
        # Preserve both the item name and descriptions in case when no matching product is found,
        # so that importing the UBL document does not result in any information loss.
        # If a matching product is found, the product name part will be removed.
        # See _import_ubl_invoice_retrieve_products.
        # Some documents already repeat the item name at the start of the description: don't add it twice.
        if name and description.startswith(f"{name}\n"):
            name_to_write = description
        else:
            name_to_write = '\n'.join(filter(None, [name, description]))

        collected_values['to_write']['name'] = name_to_write

    def _import_ubl_invoice_line_add_allowance_charges_values(self, collected_values):
        line_tree = collected_values['line_tree']
        allowances = collected_values['allowances'] = []
        charges = collected_values['charges'] = []
        for allowance_charge_elem in line_tree.iterfind('./{*}AllowanceCharge'):
            charge_indicator = allowance_charge_elem.findtext('.//{*}ChargeIndicator')
            amount_str = allowance_charge_elem.findtext('.//{*}Amount')
            base_amount_str = allowance_charge_elem.findtext('.//{*}BaseAmount')
            reason = allowance_charge_elem.findtext('.//{*}AllowanceChargeReason')
            reason_code = allowance_charge_elem.findtext('.//{*}AllowanceChargeReasonCode')

            if amount_str:
                amount = float(amount_str)
            else:
                continue

            allowance_charge_values = {
                'amount': amount,
                'base_amount': float(base_amount_str) if base_amount_str else None,
                'reason': reason,
                'reason_code': reason_code,
            }
            if charge_indicator.lower() == 'true':
                charges.append(allowance_charge_values)
            else:
                allowances.append(allowance_charge_values)

        allowance_elem = line_tree.find('./{*}Price/{*}AllowanceCharge')
        collected_values['price_allowance_values'] = {}
        if allowance_elem is not None:
            charge_indicator = allowance_elem.findtext('./{*}ChargeIndicator') or 'false'
            amount_str = allowance_elem.findtext('./{*}Amount')
            base_amount_str = allowance_elem.findtext('./{*}BaseAmount')
            reason = allowance_elem.findtext('./{*}AllowanceChargeReason')
            reason_code = allowance_elem.findtext('./{*}AllowanceChargeReasonCode')

            if charge_indicator.lower() == 'true':
                charge_indicator_sign = 1
            else:
                charge_indicator_sign = -1

            collected_values['price_allowance_values'] = {
                'charge_indicator_sign': charge_indicator_sign,
                'amount': float(amount_str) if amount_str else None,
                'base_amount': float(base_amount_str) if base_amount_str else None,
                'reason': reason,
                'reason_code': reason_code,
            }

    def _import_ubl_invoice_line_get_base_quantity(self, collected_values):
        """ Return the quantity 'cbc:PriceAmount' is expressed for, or None when there is none.

        Some formats report 'cbc:PriceAmount' as the price of a single unit whatever
        'cbc:BaseQuantity' is: for those, it must not be used as a divisor.
        """
        base_quantity_str = collected_values['line_tree'].findtext('./{*}Price/{*}BaseQuantity')
        return float(base_quantity_str) if base_quantity_str else None

    def _fix_price_unit_quantity_discount(self, quantity, discount, price_unit, line_extension_amount, currency):
        """Used in l10n_fr_pdp to recompute the quantity, discount and price unit so they match the line extension amounts"""
        # TO OVERRIDE
        # TODO: Remove this when french enforces stricter rules
        return quantity, discount, price_unit

    def _import_ubl_invoice_line_add_price_unit_quantity_discount(self, collected_values):
        file_document_sign = collected_values['file_document_sign']
        line_tree = collected_values['line_tree']
        currency = collected_values['currency_values']['currency']

        line_extension_amount_str = line_tree.findtext('.//{*}LineExtensionAmount')
        price_amount_str = line_tree.findtext('.//{*}Price/{*}PriceAmount')
        invoiced_quantity_str = (
            line_tree.findtext('.//{*}InvoicedQuantity')
            or line_tree.findtext('.//{*}CreditedQuantity')
        )
        line_extension_amount = line_extension_amount_str and float(line_extension_amount_str) * file_document_sign
        price_amount = price_amount_str and float(price_amount_str)
        invoiced_quantity = invoiced_quantity_str and float(invoiced_quantity_str) * file_document_sign
        base_quantity = self._import_ubl_invoice_line_get_base_quantity(collected_values)

        total_allowances = sum(allowance['amount'] for allowance in collected_values['allowances'])
        total_charges = sum(charge['amount'] for charge in collected_values['charges'])
        price_allowance_values = collected_values['price_allowance_values']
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

        quantity, discount, price_unit = self._fix_price_unit_quantity_discount(quantity, discount, price_unit, line_extension_amount, currency)

        to_write = collected_values['to_write']
        to_write['quantity'] = quantity
        to_write['price_unit'] = price_unit
        to_write['discount'] = discount

    def _import_ubl_invoice_line_add_vehicle_values(self, collected_values):
        tree = collected_values['tree']
        line_tree = collected_values['line_tree']

        default_parent_node_path = './{*}Item/{*}AdditionalItemProperty'
        default_value_path = './{*}Value'
        default_linked_field = 'vin_sn'

        def default_condition(parent_node, node, value):
            return parent_node.findtext('./{*}Name') == value

        paths = [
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

        results = defaultdict(set)  # {field (vin_sn|license_plate): {'AZERTYUIOP', 'POIUYTREZA'}}
        for path in paths:
            local_tree = tree if path['path_type'] == 'move' else line_tree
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

        collected_values['vehicle_values'] = tuple((field, value.pop()) for field, value in results.items())

    def _import_ubl_invoice_line_add_product_values(self, collected_values):
        line_tree = collected_values['line_tree']
        partner = collected_values.get('customer_values', {}).get('customer')
        sellers_item_id = line_tree.findtext('.//{*}Item/{*}SellersItemIdentification/{*}ID')
        buyers_item_id = line_tree.findtext('.//{*}Item/{*}BuyersItemIdentification/{*}ID')
        standard_item_id = line_tree.findtext('.//{*}Item/{*}StandardItemIdentification/{*}ID[@schemeID="0160"]')

        product_values = collected_values['product_values'] = {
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

    def _import_ubl_invoice_line_add_product_uom_values(self, collected_values):
        line_tree = collected_values['line_tree']
        product_uom_values = collected_values['product_uom_values'] = {}

        quantity_node = line_tree.find('.//{*}InvoicedQuantity')
        if quantity_node is None:
            quantity_node = line_tree.find('.//{*}CreditedQuantity')
        if quantity_node is not None:
            if uom_code := quantity_node.attrib.get('unitCode'):
                product_uom_values['uom_code'] = uom_code

    def _import_ubl_invoice_line_add_account_values(self, collected_values):
        collected_values['account_values'] = {}

    def _import_ubl_invoice_line_add_deferred_dates(self, collected_values):
        if not self.module_installed('account_accountant'):
            return

        line_tree = collected_values['line_tree']
        start_date_str = line_tree.findtext('./{*}InvoicePeriod/{*}StartDate')
        end_date_str = line_tree.findtext('./{*}InvoicePeriod/{*}EndDate')
        if start_date_str and end_date_str:
            to_write = collected_values['to_write']
            if "deferred_start_date" in self.env["account.move.line"]._fields:
                # only checking the existence of the first of the enterprise fields
                to_write['deferred_start_date'] = fields.Date.from_string(start_date_str)
                to_write['deferred_end_date'] = fields.Date.from_string(end_date_str)

    def _import_ubl_invoice_line_prepare_classified_tax_category_tax_values(self, collected_values, tax_category_tree):
        percentage = tax_category_tree.findtext('./{*}Percent')
        category_code = tax_category_tree.findtext('./{*}ID')

        if collected_values['company'].vat_disabled and category_code == 'O' and percentage is None:
            percentage = 0

        if percentage is None or category_code is None:
            return

        percentage = float(percentage)
        tax_key = frozendict({
            'category_code': category_code,
            'percentage': percentage,
        })
        global_tax_values = collected_values['tax_total_values'].get(tax_key)
        if not global_tax_values:
            return

        return {
            'amount_type': global_tax_values['amount_type'],
            'type_tax_use': global_tax_values['type_tax_use'],
            'amount': global_tax_values['amount'],
            'ubl_cii_tax_category_code': global_tax_values['ubl_cii_tax_category_code'],
            '_tax_key': tax_key,
        }

    def _import_ubl_invoice_line_prepare_charge_tax_values(self, collected_values, charge):
        discount_precision_digits = self.env['decimal.precision'].precision_get('Discount')
        if (
            charge['reason_code'] != 'AEO'
            # Since a fixed tax is not affected by the discount, if the discount is 100.0,
            # we don't search for a matching tax since it will create a tax amount that is not expected
            # for the document.
            or not float_compare(collected_values['to_write']['discount'], 100.0, precision_digits=discount_precision_digits)
        ):
            return

        odoo_document_type = collected_values['odoo_document_type']
        fixed_tax_amount = charge['amount'] / collected_values['to_write']['quantity']
        charge['attempt_tax_values'] = tax_values = {
            'name': charge['reason'],
            'amount_type': 'fixed',
            'type_tax_use': odoo_document_type,
            'amount': fixed_tax_amount,
            'tax_amount_currency': fixed_tax_amount,
        }

        return tax_values

    def _import_ubl_invoice_line_add_taxes_values(self, collected_values):
        line_tree = collected_values['line_tree']
        taxes_values = collected_values['taxes_values'] = []
        tax_total_values = collected_values['tax_total_values']

        # Percentage taxes.
        for tax_category_tree in line_tree.findall('.//{*}Item/{*}ClassifiedTaxCategory'):
            tax_values = self._import_ubl_invoice_line_prepare_classified_tax_category_tax_values(collected_values, tax_category_tree)
            if tax_values:
                taxes_values.append(tax_values)
                global_tax_values = tax_total_values.get(tax_values['_tax_key'])
                global_tax_values['related_taxes_values'].append(tax_values)

        # Fixed taxes.
        for charge in collected_values['charges']:
            tax_values = self._import_ubl_invoice_line_prepare_charge_tax_values(collected_values, charge)
            if tax_values:
                taxes_values.append(tax_values)

    def _import_invoice_line_add_optional_fields(self, collected_values):
        return self._import_ubl_invoice_line_add_optional_fields(collected_values)

    def _import_ubl_invoice_line_add_optional_fields(self, collected_values):
        line_tree = collected_values['line_tree']
        invoice = collected_values['invoice']

        if not invoice.is_purchase_document():
            return {}

        line_fields = {}
        if invoice.move_type == 'in_invoice':
            line_fields = PEPPOL_INVOICE_OPTIONAL_LINE_FIELDS
        elif invoice.move_type == 'in_refund':
            line_fields = PEPPOL_CREDIT_NOTE_OPTIONAL_LINE_FIELDS

        AccountMoveLine = self.env['account.move.line']
        vals = {'document_node': {'_nsmap': {}}}
        self._fill_nsmap_values(vals)
        result = {}
        for field_name, config in line_fields.items():
            node_value = self._find_value(
                './/' + '/'.join(config.get('path')),
                line_tree,
                nsmap=vals['document_node']['_nsmap'],
            )
            field = AccountMoveLine._fields.get(field_name)
            if not field or field.type not in config['supported_types'] or not node_value:
                continue
            result[field_name] = node_value
        return result

    def _import_ubl_invoice_add_invoice_line_values(self, collected_values):
        lines_collected_values = collected_values['lines_collected_values'] = []
        tree = collected_values['tree']
        for xpath in ('./{*}InvoiceLine', './{*}CreditNoteLine', './{*}DebitNoteLine'):
            for line_tree in tree.iterfind(xpath):
                line_collected_values = {
                    **collected_values,
                    'line_tree': line_tree,
                    'to_write': {},
                }

                # Extract information about allowance / charges.
                self._import_ubl_invoice_line_add_allowance_charges_values(line_collected_values)

                # name / quantity / price_unit / discount/ deferred_start_date / deferred_end_date
                self._import_ubl_invoice_line_add_name(line_collected_values)
                self._import_ubl_invoice_line_add_price_unit_quantity_discount(line_collected_values)
                self._import_ubl_invoice_line_add_deferred_dates(line_collected_values)

                # vehicle

                # product / product_uom / taxes / accounts /vehicles
                self._import_ubl_invoice_line_add_product_values(line_collected_values)
                self._import_ubl_invoice_line_add_product_uom_values(line_collected_values)
                self._import_ubl_invoice_line_add_account_values(line_collected_values)
                self._import_ubl_invoice_line_add_vehicle_values(line_collected_values)
                self._import_ubl_invoice_line_add_taxes_values(line_collected_values)

                lines_collected_values.append(line_collected_values)

    def _import_ubl_invoice_retrieve_taxes(self, collected_values):
        self._import_invoice_retrieve_taxes(collected_values)

    def _import_ubl_invoice_predict_values(self, collected_values):
        self._import_invoice_predict_values(collected_values)

    def _import_ubl_invoice_retrieve_products(self, collected_values):
        self._import_invoice_retrieve_products(collected_values)

    def _import_ubl_invoice_retrieve_product_uoms(self, collected_values):
        self._import_invoice_retrieve_product_uoms(collected_values)

    def _import_ubl_invoice_retrieve_accounts(self, collected_values):
        self._import_invoice_retrieve_accounts(collected_values)

    def _import_ubl_invoice_retrieve_analytic_distribution(self, collected_values):
        self._import_invoice_retrieve_analytic_distribution(collected_values)

    def _import_ubl_invoice_retrieve_vehicles(self, collected_values):
        company = collected_values['company']
        cache = {}
        for line_collected_values in collected_values['lines_collected_values']:
            vehicle_values = line_collected_values.get('vehicle_values', {})
            if not vehicle_values:
                continue

            name = ' '.join([line_collected_values['name']] + [
                value
                for fname, value in vehicle_values
                if value not in line_collected_values['name']
            ])
            line_collected_values['name'] = line_collected_values['to_write']['name'] = name

            if not self.module_installed('account_fleet'):
                continue

            if vehicle_values in cache:
                vehicles = cache[vehicle_values]
            else:
                vehicles = self.env['fleet.vehicle'].sudo().search([  # noqa: OLS03001
                    ('company_id', '=', company.id),
                ] + Domain.OR([
                    [(field, 'in', vals)] for field, vals in vehicle_values
                ]), limit=2)
                cache[vehicle_values] = vehicles

            if len(vehicles) == 1:
                line_collected_values['to_write']['vehicle_id'] = vehicles.id

    def _import_ubl_invoice_add_base_lines(self, collected_values):
        self._import_invoice_add_base_lines(collected_values)

    def _import_ubl_invoice_write_collected_values(self, collected_values):
        self._import_invoice_write_collected_values(collected_values)

    def _import_ubl_invoice_fix_taxes_amounts(self, collected_values):
        self._import_invoice_fix_taxes_amounts(collected_values)

    def _import_ubl_invoice_optional_fields(self, collected_values):
        invoice = collected_values['invoice']
        tree = collected_values['tree']

        if not invoice.is_purchase_document():
            return

        invoice_fields = {}
        if invoice.move_type == 'in_invoice':
            invoice_fields = PEPPOL_INVOICE_OPTIONAL_FIELDS
        elif invoice.move_type == 'in_refund':
            invoice_fields = PEPPOL_CREDIT_NOTE_OPTIONAL_FIELDS

        AccountMove = self.env['account.move']
        vals = {'document_node': {'_nsmap': {}}}
        self._fill_nsmap_values(vals)
        for field_name, config in invoice_fields.items():
            node_value = self._find_value(
                './/' + '/'.join(config['path']),
                tree,
                nsmap=vals['document_node']['_nsmap'],
            )
            field = AccountMove._fields.get(field_name)
            if not field or field.type not in config['supported_types'] or not node_value:
                continue
            collected_values['to_write'][field_name] = node_value

    def _import_ubl_invoice_get_tax_exclusive_amount(self, collected_values):
        """ Return the untaxed amount of the document as stated in the xml, None if it's not there. """
        tax_exclusive_amount_str = collected_values['tree'].findtext('./{*}LegalMonetaryTotal/{*}TaxExclusiveAmount')
        return float(tax_exclusive_amount_str) if tax_exclusive_amount_str else None

    def _import_ubl_invoice_fix_untaxed_amount(self, collected_values):
        if not collected_values['are_taxes_complete']:
            return

        tree = collected_values['tree']
        file_document_sign = collected_values['file_document_sign']
        currency = collected_values['currency_values']['currency']
        tax_exclusive_amount = self._import_ubl_invoice_get_tax_exclusive_amount(collected_values)
        if tax_exclusive_amount is None:
            return

        payable_rounding_amount_str = tree.findtext('./{*}LegalMonetaryTotal/{*}PayableRoundingAmount')
        tax_exclusive_amount = file_document_sign * tax_exclusive_amount
        payable_rounding_amount = file_document_sign * float(payable_rounding_amount_str or 0.0)
        expected_untaxed_amount = tax_exclusive_amount + payable_rounding_amount
        invoice = collected_values['invoice']
        difference = currency.round(expected_untaxed_amount - invoice.amount_untaxed)
        for line_collected_values in collected_values['lines_collected_values']:
            for charge in line_collected_values['charges']:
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
                    'name': _("Rounding"),
                    'quantity': 1,
                    'price_unit': difference,
                    'tax_ids': [],
                }),
            ]

    def _import_attachments(self, invoice, tree):
        """ EXTENDS 'account_edi_common': import the embedded documents in the UBL xml if some are found."""
        attachments = super()._import_attachments(invoice, tree)
        if invoice.message_main_attachment_id.mimetype == 'application/pdf':
            # Invoice look like it was already imported, don't import attachments again
            return attachments
        attachments_vals = []
        additional_docs = tree.findall('./{*}AdditionalDocumentReference')
        for document in additional_docs:
            attachment_name = document.find('{*}ID')
            attachment_data = document.find('{*}Attachment/{*}EmbeddedDocumentBinaryObject')
            if attachment_name is not None and attachment_data is not None:
                mimetype = attachment_data.attrib.get('mimeCode')
                # Strip internal newlines/spaces to prevent 'raw' field validation failure on create
                if not (extension := SUPPORTED_FILE_TYPES.get(mimetype)) or not (text := ''.join((attachment_data.text or '').split())):
                    continue
                # Normalize the name of the file : some e-fff emitters put the full path of the file
                # (Windows or Linux style) and/or the name of the xml instead of the pdf.
                # Get only the filename with the right extension.
                name = (attachment_name.text or 'invoice').split('\\')[-1].split('/')[-1].split('.')[0] + extension
                attachments_vals.append({
                    'name': name,
                    'res_id': invoice.id,
                    'res_model': 'account.move',
                    'raw': text + '=' * (len(text) % 4),  # Fix incorrect padding
                    'type': 'binary',
                    'mimetype': mimetype,
                })
        new_attachments = self.env['ir.attachment'].create(attachments_vals)

        # Upon receiving an email (containing an xml) with a configured alias to create invoice, the xml is
        # set as the main_attachment. To be rendered in the form view, the pdf should be the main_attachment.
        pdf_attachments = new_attachments.filtered(lambda a: a.mimetype == 'application/pdf')
        if (
            pdf_attachments
            and invoice.message_main_attachment_id
            and invoice.message_main_attachment_id.name.endswith('.xml')
            and 'pdf' not in invoice.message_main_attachment_id.mimetype
        ):
            invoice._message_set_main_attachment_id(pdf_attachments[0], force=True, filter_xml=False)

        return attachments | new_attachments

    def _import_ubl_invoice_post_processing(self, collected_values):
        self._import_invoice_post_processing(collected_values)

    def _ubl_import_invoice(self, invoice, file_data, new=False):
        if invoice.invoice_line_ids:
            return invoice._reason_cannot_decode_has_invoice_lines()

        collected_values = self._import_ubl_init_collected_values(invoice, file_data)

        self._import_ubl_invoice_document_sign(collected_values)
        self._import_ubl_invoice_update_move_type(collected_values)

        # Bank values are required for retrieving the partner via their bank account number
        self._import_ubl_invoice_add_partner_bank_values(collected_values)

        # partner_id.
        self._import_ubl_invoice_add_customer_values(collected_values)
        self._import_ubl_retrieve_customer(collected_values)
        self._import_ubl_create_missing_customer(collected_values)

        # invoice_date / invoice_date_due
        self._import_ubl_invoice_add_issue_date(collected_values)
        self._import_ubl_invoice_add_due_date(collected_values)

        # currency_id.
        self._import_ubl_invoice_add_currency_values(collected_values)
        self._import_ubl_invoice_add_currency(collected_values)

        # partner_bank_id
        self._import_ubl_retrieve_partner_bank(collected_values)

        # ref / invoice_origin / narration / payment_reference / delivery_date
        self._import_ubl_invoice_add_ref(collected_values)
        self._import_ubl_invoice_add_invoice_origin(collected_values)
        self._import_ubl_invoice_add_narration(collected_values)
        self._import_ubl_invoice_add_payment_reference(collected_values)
        self._import_ubl_invoice_add_delivery(collected_values)

        # optional fields
        self._import_ubl_invoice_optional_fields(collected_values)

        # invoice_incoterm_id
        self._import_ubl_invoice_add_incoterm_values(collected_values)
        self._import_ubl_invoice_add_incoterm(collected_values)

        # Prepaid / rounding amounts / Tax total values.
        self._import_ubl_invoice_add_prepaid_amount(collected_values)
        self._import_ubl_invoice_add_tax_total_values(collected_values)

        # Extract information about allowance / charges.
        self._import_ubl_invoice_add_allowances_charges_values(collected_values)

        # Invoice lines values.
        self._import_ubl_invoice_add_invoice_line_values(collected_values)
        self._import_ubl_invoice_predict_values(collected_values)
        self._import_ubl_invoice_retrieve_products(collected_values)
        self._import_ubl_invoice_retrieve_product_uoms(collected_values)
        self._import_ubl_invoice_retrieve_accounts(collected_values)
        self._import_ubl_invoice_retrieve_analytic_distribution(collected_values)
        self._import_ubl_invoice_retrieve_taxes(collected_values)
        self._import_ubl_invoice_retrieve_vehicles(collected_values)
        self._import_ubl_invoice_add_base_lines(collected_values)

        # End the invoice.
        self._import_ubl_invoice_write_collected_values(collected_values)
        self._import_ubl_invoice_fix_taxes_amounts(collected_values)
        self._import_ubl_invoice_fix_untaxed_amount(collected_values)
        self._import_ubl_invoice_post_processing(collected_values)
        return
