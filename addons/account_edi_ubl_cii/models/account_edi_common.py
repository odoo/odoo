import logging
import io
import re

from collections import defaultdict
from copy import deepcopy
from markupsafe import Markup
from lxml import etree
from datetime import datetime

from odoo import _, api, fields, models, Command
from odoo.addons.account.tools import dict_to_xml
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Domain
from odoo.tools import float_compare, float_is_zero, float_repr, format_amount, html2plaintext, pdf
from odoo.tools.float_utils import float_round
from odoo.tools.misc import formatLang, html_escape
from odoo.tools.translate import _lt
from odoo.tools.xml_utils import find_xml_value

from odoo.addons.account.tools.country_groups import EUROPEAN_ECONOMIC_AREA_COUNTRY_CODES

_logger = logging.getLogger(__name__)

# -------------------------------------------------------------------------
# UNIT OF MEASURE
# -------------------------------------------------------------------------
UOM_TO_UNECE_CODE = {
    'uom.product_uom_unit': 'C62',
    'uom.product_uom_dozen': 'DZN',
    'uom.product_uom_kgm': 'KGM',
    'uom.product_uom_gram': 'GRM',
    'uom.product_uom_day': 'DAY',
    'uom.product_uom_hour': 'HUR',
    'uom.product_uom_minute': 'MIN',
    'uom.product_uom_ton': 'TNE',
    'uom.product_uom_meter': 'MTR',
    'uom.product_uom_km': 'KMT',
    'uom.product_uom_cm': 'CMT',
    'uom.product_uom_litre': 'LTR',
    'uom.product_uom_cubic_meter': 'MTQ',
    'uom.product_uom_lb': 'LBR',
    'uom.product_uom_oz': 'ONZ',
    'uom.product_uom_inch': 'INH',
    'uom.product_uom_foot': 'FOT',
    'uom.product_uom_mile': 'SMI',
    'uom.product_uom_floz': 'OZA',
    'uom.product_uom_qt': 'QTL',
    'uom.product_uom_gal': 'GLL',
    'uom.product_uom_cubic_inch': 'INQ',
    'uom.product_uom_cubic_foot': 'FTQ',
    'uom.product_uom_square_meter': 'MTK',
    'uom.product_uom_square_foot': 'FTK',
    'uom.product_uom_yard': 'YRD',
    'uom.product_uom_millimeter': 'MMT',
    'uom.product_uom_kwh': 'KWH',
}

# -------------------------------------------------------------------------
# ELECTRONIC ADDRESS SCHEME (EAS), see https://docs.peppol.eu/poacc/billing/3.0/codelist/eas/
# -------------------------------------------------------------------------
DEPRECATED_PEPPOL_EAS = {'0037', '0213', '9955', '0193'}
EAS_MAPPING = {
    'AD': {'9922': 'vat'},
    'AE': {'0235': 'vat'},
    'AL': {'9923': 'vat'},
    'AT': {'9915': 'vat'},
    'AU': {'0151': 'vat'},
    'BA': {'9924': 'vat'},
    'BE': {'0208': 'additional_identifiers', '9925': 'vat'},
    'BG': {'9926': 'vat'},
    'CH': {'9927': 'vat', '0183': None},
    'CY': {'9928': 'vat'},
    'CZ': {'9929': 'vat'},
    'DE': {'9930': 'vat', '0246': 'l10n_de_widnr'},
    'DK': {'0184': 'vat', '0198': 'vat'},
    'EE': {'9931': 'vat'},
    'ES': {'9920': 'vat'},
    'FI': {'0216': None},
    'FR': {'0225': 'peppol_endpoint', '0009': 'additional_identifiers', '9957': 'vat', '0002': None},  # `peppol_endpoint` used as place holder for custom logic via `_get_peppol_endpoint_value`
    'SG': {'0195': 'additional_identifiers'},
    'GB': {'9932': 'vat'},
    'GR': {'9933': 'vat'},
    'HR': {'9934': 'vat', '0088': 'company_registry'},
    'HU': {'9910': 'l10n_hu_eu_vat'},
    'IE': {'9935': 'vat'},
    'IS': {'0196': 'vat'},
    'IT': {'0211': 'vat', '0210': 'l10n_it_codice_fiscale'},
    'JP': {'0221': 'vat'},
    'LI': {'9936': 'vat'},
    'LT': {'9937': 'vat'},
    'LU': {'9938': 'vat', '0240': 'company_registry'},
    'LV': {'0218': 'company_registry', '9939': 'vat'},
    'MC': {'9940': 'vat'},
    'ME': {'9941': 'vat'},
    'MK': {'9942': 'vat'},
    'MT': {'9943': 'vat'},
    'MY': {'0230': None},
    # Do not add the vat for NL, since: "[NL-R-003] For suppliers in the Netherlands, the legal entity identifier
    # MUST be either a KVK or OIN number (schemeID 0106 or 0190)" in the Bis 3 rules (in PartyLegalEntity/CompanyID).
    'NG': {'0244': 'vat'},
    'NL': {'0106': None, '0190': None},
    'NO': {'0192': 'additional_identifiers'},
    'NZ': {'0088': 'company_registry'},
    'PL': {'9945': 'vat'},
    'PT': {'9946': 'vat'},
    'RO': {'9947': 'vat'},
    'RS': {'9948': 'vat'},
    'SE': {'0007': 'company_registry', '9955': 'vat'},
    'SI': {'9949': 'vat'},
    'SK': {'0245': 'additional_identifiers', '9950': 'vat'},
    'SM': {'9951': 'vat'},
    'TR': {'9952': 'vat'},
    'VA': {'9953': 'vat'},
    # DOM-TOM
    'BL': {'0009': 'additional_identifiers', '9957': 'vat', '0002': None},  # Saint Barthélemy
    'GF': {'0009': 'additional_identifiers', '9957': 'vat', '0002': None},  # French Guiana
    'GP': {'0225': 'peppol_endpoint', '0009': 'additional_identifiers', '9957': 'vat', '0002': None},  # Guadeloupe
    'MF': {'0009': 'additional_identifiers', '9957': 'vat', '0002': None},  # Saint Martin
    'MQ': {'0225': 'peppol_endpoint', '0009': 'additional_identifiers', '9957': 'vat', '0002': None},  # Martinique
    'NC': {'0009': 'additional_identifiers', '9957': 'vat', '0002': None},  # New Caledonia
    'PF': {'0009': 'additional_identifiers', '9957': 'vat', '0002': None},  # French Polynesia
    'PM': {'0009': 'additional_identifiers', '9957': 'vat', '0002': None},  # Saint Pierre and Miquelon
    'RE': {'0225': 'peppol_endpoint', '0009': 'additional_identifiers', '9957': 'vat', '0002': None},  # Réunion
    'TF': {'0009': 'additional_identifiers', '9957': 'vat', '0002': None},  # French Southern and Antarctic Lands
    'WF': {'0009': 'additional_identifiers', '9957': 'vat', '0002': None},  # Wallis and Futuna
    'YT': {'0009': 'additional_identifiers', '9957': 'vat', '0002': None},  # Mayotte

    'AX': {'0216': None},  # Åland Islands
}

# -------------------------------------------------------------------------
# MAPPING FOR TAX EXEMPTION
# -------------------------------------------------------------------------
TAX_EXEMPTION_MAPPING = {
    'VATEX-EU-79-C': 'Exempt based on article 79, point c of Council Directive 2006/112/EC',
    'VATEX-EU-132': 'Exempt based on article 132 of Council Directive 2006/112/EC',
    'VATEX-EU-132-1A': 'Exempt based on article 132, section 1 (a) of Council Directive 2006/112/EC',
    'VATEX-EU-132-1B': 'Exempt based on article 132, section 1 (b) of Council Directive 2006/112/EC',
    'VATEX-EU-132-1C': 'Exempt based on article 132, section 1 (c) of Council Directive 2006/112/EC',
    'VATEX-EU-132-1D': 'Exempt based on article 132, section 1 (d) of Council Directive 2006/112/EC',
    'VATEX-EU-132-1E': 'Exempt based on article 132, section 1 (e) of Council Directive 2006/112/EC',
    'VATEX-EU-132-1F': 'Exempt based on article 132, section 1 (f) of Council Directive 2006/112/EC',
    'VATEX-EU-132-1G': 'Exempt based on article 132, section 1 (g) of Council Directive 2006/112/EC',
    'VATEX-EU-132-1H': 'Exempt based on article 132, section 1 (h) of Council Directive 2006/112/EC',
    'VATEX-EU-132-1I': 'Exempt based on article 132, section 1 (i) of Council Directive 2006/112/EC',
    'VATEX-EU-132-1J': 'Exempt based on article 132, section 1 (j) of Council Directive 2006/112/EC',
    'VATEX-EU-132-1K': 'Exempt based on article 132, section 1 (k) of Council Directive 2006/112/EC',
    'VATEX-EU-132-1L': 'Exempt based on article 132, section 1 (l) of Council Directive 2006/112/EC',
    'VATEX-EU-132-1M': 'Exempt based on article 132, section 1 (m) of Council Directive 2006/112/EC',
    'VATEX-EU-132-1N': 'Exempt based on article 132, section 1 (n) of Council Directive 2006/112/EC',
    'VATEX-EU-132-1O': 'Exempt based on article 132, section 1 (o) of Council Directive 2006/112/EC',
    'VATEX-EU-132-1P': 'Exempt based on article 132, section 1 (p) of Council Directive 2006/112/EC',
    'VATEX-EU-132-1Q': 'Exempt based on article 132, section 1 (q) of Council Directive 2006/112/EC',
    'VATEX-EU-135-1': 'Exempt based on article 135, section 1 of Council Directive 2006/112/EC',
    'VATEX-EU-143': 'Exempt based on article 143 of Council Directive 2006/112/EC',
    'VATEX-EU-143-1A': 'Exempt based on article 143, section 1 (a) of Council Directive 2006/112/EC',
    'VATEX-EU-143-1B': 'Exempt based on article 143, section 1 (b) of Council Directive 2006/112/EC',
    'VATEX-EU-143-1C': 'Exempt based on article 143, section 1 (c) of Council Directive 2006/112/EC',
    'VATEX-EU-143-1D': 'Exempt based on article 143, section 1 (d) of Council Directive 2006/112/EC',
    'VATEX-EU-143-1E': 'Exempt based on article 143, section 1 (e) of Council Directive 2006/112/EC',
    'VATEX-EU-143-1F': 'Exempt based on article 143, section 1 (f) of Council Directive 2006/112/EC',
    'VATEX-EU-143-1FA': 'Exempt based on article 143, section 1 (fa) of Council Directive 2006/112/EC',
    'VATEX-EU-143-1G': 'Exempt based on article 143, section 1 (g) of Council Directive 2006/112/EC',
    'VATEX-EU-143-1H': 'Exempt based on article 143, section 1 (h) of Council Directive 2006/112/EC',
    'VATEX-EU-143-1I': 'Exempt based on article 143, section 1 (i) of Council Directive 2006/112/EC',
    'VATEX-EU-143-1J': 'Exempt based on article 143, section 1 (j) of Council Directive 2006/112/EC',
    'VATEX-EU-143-1K': 'Exempt based on article 143, section 1 (k) of Council Directive 2006/112/EC',
    'VATEX-EU-143-1L': 'Exempt based on article 143, section 1 (l) of Council Directive 2006/112/EC',
    'VATEX-EU-144': 'Exempt based on article 144 of Council Directive 2006/112/EC',
    'VATEX-EU-146-1E': 'Exempt based on article 146 section 1 (e) of Council Directive 2006/112/EC',
    'VATEX-EU-148': 'Exempt based on article 148 of Council Directive 2006/112/EC',
    'VATEX-EU-148-A': 'Exempt based on article 148, section (a) of Council Directive 2006/112/EC',
    'VATEX-EU-148-B': 'Exempt based on article 148, section (b) of Council Directive 2006/112/EC',
    'VATEX-EU-148-C': 'Exempt based on article 148, section (c) of Council Directive 2006/112/EC',
    'VATEX-EU-148-D': 'Exempt based on article 148, section (d) of Council Directive 2006/112/EC',
    'VATEX-EU-148-E': 'Exempt based on article 148, section (e) of Council Directive 2006/112/EC',
    'VATEX-EU-148-F': 'Exempt based on article 148, section (f) of Council Directive 2006/112/EC',
    'VATEX-EU-148-G': 'Exempt based on article 148, section (g) of Council Directive 2006/112/EC',
    'VATEX-EU-151': 'Exempt based on article 151 of Council Directive 2006/112/EC',
    'VATEX-EU-151-1A': 'Exempt based on article 151, section 1 (a) of Council Directive 2006/112/EC',
    'VATEX-EU-151-1AA': 'Exempt based on article 151, section 1 (aa) of Council Directive 2006/112/EC',
    'VATEX-EU-151-1B': 'Exempt based on article 151, section 1 (b) of Council Directive 2006/112/EC',
    'VATEX-EU-151-1C': 'Exempt based on article 151, section 1 (c) of Council Directive 2006/112/EC',
    'VATEX-EU-151-1D': 'Exempt based on article 151, section 1 (d) of Council Directive 2006/112/EC',
    'VATEX-EU-151-1E': 'Exempt based on article 151, section 1 (e) of Council Directive 2006/112/EC',
    'VATEX-EU-153': 'Exempt based on article 153 of Council Directive 2006/112/EC',
    'VATEX-EU-159': 'Exempt based on article 159 of Council Directive 2006/112/EC',
    'VATEX-EU-309': 'Exempt based on article 309 of Council Directive 2006/112/EC',
    'VATEX-EU-AE': 'Reverse charge',
    'VATEX-EU-D': 'Intra-Community acquisition from second hand means of transport',
    'VATEX-EU-F': 'Intra-Community acquisition of second hand goods',
    'VATEX-EU-G': 'Export outside the EU',
    'VATEX-EU-I': 'Intra-Community acquisition of works of art',
    'VATEX-EU-IC': 'Intra-Community supply',
    'VATEX-EU-O': 'Not subject to VAT',
    'VATEX-EU-J': 'Intra-Community acquisition of collectors items and antiques',
    'VATEX-FR-FRANCHISE': 'France domestic VAT franchise in base',
    'VATEX-FR-CNWVAT': 'France domestic Credit Notes without VAT, due to supplier forfeit of VAT for discount',
    'VATEX-FR-CGI261-1': 'Exempt based on 1 of article 261 of the Code Général des Impôts (CGI ; General tax code)',
    'VATEX-FR-CGI261-2': 'Exempt based on 2 of article 261 of the Code Général des Impôts (CGI ; General tax code)',
    'VATEX-FR-CGI261-3': 'Exempt based on 3 of article 261 of the Code Général des Impôts (CGI ; General tax code)',
    'VATEX-FR-CGI261-4': 'Exempt based on 4 of article 261 of the Code Général des Impôts (CGI ; General tax code)',
    'VATEX-FR-CGI261-5': 'Exempt based on 5 of article 261 of the Code Général des Impôts (CGI ; General tax code)',
    'VATEX-FR-CGI261-7': 'Exempt based on 7 of article 261 of the Code Général des Impôts (CGI ; General tax code)',
    'VATEX-FR-CGI261-8': 'Exempt based on 8 of article 261 of the Code Général des Impôts (CGI ; General tax code)',
    'VATEX-FR-CGI261A': 'Exempt based on article 261 A of the Code Général des Impôts (CGI ; General tax code)',
    'VATEX-FR-CGI261B': 'Exempt based on article 261 B of the Code Général des Impôts (CGI ; General tax code)',
    'VATEX-FR-CGI261C-1': 'Exempt based on 1° of article 261 C of the Code Général des Impôts (CGI ; General tax code)',
    'VATEX-FR-CGI261C-2': 'Exempt based on 2° of article 261 C of the Code Général des Impôts (CGI ; General tax code)',
    'VATEX-FR-CGI261C-3': 'Exempt based on 3° of article 261 C of the Code Général des Impôts (CGI ; General tax code)',
    'VATEX-FR-CGI261D-1': 'Exempt based on 1° of article 261 D of the Code Général des Impôts (CGI ; General tax code)',
    'VATEX-FR-CGI261D-1BIS': 'Exempt based on 1°bis of article 261 D of the Code Général des Impôts (CGI ; General tax code)',
    'VATEX-FR-CGI261D-2': 'Exempt based on 2° of article 261 D of the Code Général des Impôts (CGI ; General tax code)',
    'VATEX-FR-CGI261D-3': 'Exempt based on 3° of article 261 D of the Code Général des Impôts (CGI ; General tax code) Exonération de TVA - Article 261 D-3° du Code Général des Impôts',
    'VATEX-FR-CGI261D-4': 'Exempt based on 4° of article 261 D of the Code Général des Impôts (CGI ; General tax code)',
    'VATEX-FR-CGI261E-1': 'Exempt based on 1° of article 261 E of the Code Général des Impôts (CGI ; General tax code)',
    'VATEX-FR-CGI261E-2': 'Exempt based on 2° of article 261 E of the Code Général des Impôts (CGI ; General tax code)',
    'VATEX-FR-CGI277A': 'Exempt based on article 277 A of the Code Général des Impôts (CGI ; General tax code)',
    'VATEX-FR-CGI275': 'Exempt based on article 275 of the Code Général des Impôts (CGI ; General tax code)',
    'VATEX-FR-298SEXDECIESA': 'Exempt based on article 298 sexdecies A of the Code Général des Impôts (CGI ; General tax code)',
    'VATEX-FR-CGI295': 'Exempt based on article 295 of the Code Général des Impôts (CGI ; General tax code)',
    'VATEX-FR-AE': 'Exempt based on 2 of article 283 of the Code Général des Impôts (CGI ; General tax code)',
    'VATEX-FR-F': 'VATEX-FR-F - Second-hand sales',
    'VATEX-FR-I': 'VATEX-FR-I - Sales of works of art',
    'VATEX-FR-J': 'VATEX-FR-J - Sales of antiques',
    'DL8.46.1': 'Certain financial services',
    'DL8.46.2': 'Supply of residential units (lease or sale)',
    'DL8.46.3': 'Bare land',
    'DL8.46.4': 'Local passenger transport',
}

GST_COUNTRY_CODES = {
    'AU', 'NZ', 'IN', 'SG', 'MY', 'PK', 'BD', 'LK', 'NP', 'BT', 'PG', 'SA',
    'AG', 'BS', 'BB', 'DM', 'GD', 'JM', 'KN', 'LC', 'VC', 'TT',
}


COCONTRACTANT_DEFAULT_NOTE = _lt('Reverse charge: In the absence of a written objection within one month of receipt of the invoice, '
                              'the customer is deemed to acknowledge that they are a taxable person required to file periodic returns. '
                              'If this condition is not met, the customer will be liable for the payment of the tax, interest, '
                              'and penalties due in relation to this condition.')

# -------------------------------------------------------------------------
# SUPPORTED FILE TYPES FOR IMPORT
# -------------------------------------------------------------------------
SUPPORTED_FILE_TYPES = {
    'application/pdf': '.pdf',
    'application/vnd.oasis.opendocument.spreadsheet': '.ods',
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': '.xlsx',
    'image/jpeg': '.jpeg',
    'image/png': '.png',
    'text/csv': '.csv',
}


class FloatFmt(float):
    """ A float with a given precision.
    The precision is used when formatting the float.
    """
    def __new__(cls, value, min_dp=2, max_dp=None):
        return super().__new__(cls, value)

    def __init__(self, value, min_dp=2, max_dp=None):
        self.min_dp = min_dp
        self.max_dp = max_dp

    def __str__(self):
        if not isinstance(self.min_dp, int) or (self.max_dp is not None and not isinstance(self.max_dp, int)):
            return "<FloatFmt()>"
        # why do we round ?
        # imagine we have: 0.499 and max_dp = 2.
        # The best representation for 0.499 with max_dp = 2 is 0.50 not 0.49
        # rounding with max_dp precision ensure we have the best representation with max_dp decimal places.
        self_float = float_round(float(self), self.min_dp if self.max_dp is None else self.max_dp)
        if self.max_dp is None:
            return float_repr(self_float, self.min_dp)
        else:
            # Format the float to between self.min_dp and self.max_dp decimal places.
            # We start by formatting to self.max_dp, and then remove trailing zeros,
            # but always keep at least self.min_dp decimal places.
            amount_max_dp = float_repr(self_float, self.max_dp)
            num_trailing_zeros = len(amount_max_dp) - len(amount_max_dp.rstrip('0'))
            return float_repr(self_float, max(self.max_dp - num_trailing_zeros, self.min_dp))

    def __repr__(self):
        if not isinstance(self.min_dp, int) or (self.max_dp is not None and not isinstance(self.max_dp, int)):
            return "<FloatFmt()>"
        self_float = float(self)
        if self.max_dp is None:
            return f"FloatFmt({self_float!r}, {self.min_dp!r})"
        else:
            return f"FloatFmt({self_float!r}, {self.min_dp!r}, {self.max_dp!r})"


class AccountEdiCommon(models.AbstractModel):
    _name = 'account.edi.common'
    _description = "Common functions for EDI documents: generate the data, the constraints, etc"

    # -------------------------------------------------------------------------
    # HELPERS
    # -------------------------------------------------------------------------

    def _vals_to_etree(self, vals):
        document_node = vals['document_node']
        return dict_to_xml(document_node, nsmap=document_node['_nsmap'], template=document_node['_template'])

    def _etree_to_string(self, tree):
        return etree.tostring(tree, xml_declaration=True, encoding='UTF-8')

    def _define_document_type(self, vals, document_type):
        vals['_document_type'] = {
            'name': document_type,
            'model': self,
        }

    def _get_document_type(self, vals):
        return vals.get('_document_type', {}).get('name')

    def _is_document(self, vals, *document_types):
        return self._get_document_type(vals) in document_types

    def _get_invoice_period_dates(self, base_lines):
        """ Invoicing period (BG-14) from the line periods (BG-26).

        Only when every line has a start and an end date: from the earliest start to the latest end, so that it
        contains every line period (PEPPOL-EN16931-R110/R111, ibr-085/086).

        :param base_lines: The base lines exported as invoice lines.
        :return: (start_date, end_date), or (None, None) if a line has no period.
        """
        periods = [(base_line.get('deferred_start_date'), base_line.get('deferred_end_date')) for base_line in base_lines]
        if not periods or not all(start_date and end_date for start_date, end_date in periods):
            return None, None
        start_dates, end_dates = zip(*periods)
        return min(start_dates), max(end_dates)

    def module_installed(self, module_name):
        return self.env['ir.module.module']._get(module_name).state == 'installed'

    def format_float(self, amount, precision_digits):
        if amount is None:
            return None
        return float_repr(float_round(amount, precision_digits), precision_digits)

    def _get_currency_decimal_places(self, currency_id):
        # Allows other documents to easily override in case there is a flat max precision number
        return currency_id.decimal_places

    def _get_uom_unece_code(self, uom):
        """
        list of codes: https://docs.peppol.eu/poacc/billing/3.0/codelist/UNECERec20/ (sorted by letter)
        """
        xmlid = uom.get_external_id()
        if xmlid and uom.id in xmlid:
            return UOM_TO_UNECE_CODE.get(xmlid[uom.id], 'C62')
        return 'C62'

    def _find_value(self, xpaths, tree, nsmap=False):
        """ Iteratively queries the tree using the xpaths and returns a result as soon as one is found """
        if not isinstance(xpaths, (tuple, list)):
            xpaths = [xpaths]
        for xpath in xpaths:
            # functions from ElementTree like "findtext" do not fully implement xpath, use "xpath" (from lxml) instead
            # (e.g. "//node[string-length(text()) > 5]" raises an invalidPredicate exception with "findtext")
            val = find_xml_value(xpath, tree, nsmap)
            if val:
                return val

    def _can_export_selfbilling(self):
        return False

    def _get_belgian_cocontractant_note(self, customer, supplier):
        invoice = self.env.context.get('tax_exemption_reason_invoice')
        if self._is_cocontractant_fiscal_position(invoice, customer, supplier):
            note = html2plaintext(invoice.fiscal_position_id.note) if invoice.fiscal_position_id.note else ''
            return note or COCONTRACTANT_DEFAULT_NOTE
        return ''

    def _is_cocontractant_fiscal_position(self, invoice, customer, supplier):
        return (invoice and
                customer.country_id.code == 'BE' and
                supplier.country_id == customer.country_id and
                (co_contractant := self.env['account.chart.template'].with_company(invoice.company_id).ref('fiscal_position_template_4', raise_if_not_found=False)) and
                invoice.fiscal_position_id == co_contractant
        )

    def _turn_price_unit_positive(self, vals):
        """
        Turn the unit_price positive and the quantity negative of the base_line when negative unit_price.
        [BR-27]-The Item net price (BT-146) shall NOT be negative.
        [BR-28]-The Item gross price (BT-148) shall NOT be negative.

        :param vals: Some custom data.
        """
        for base_line in vals['base_lines']:
            if base_line['price_unit'] < 0.0:
                base_line['quantity'] *= -1
                base_line['price_unit'] *= -1

    def _invoice_line_collapse_base_line_composition_grouping_key(self, vals):
        """ The lines of a collapsed section merged into one: those sharing their taxes, by default.
        A format adds the values a single line must not mix.

        :param vals:    The global values collected so far.
        :return:        The grouping key telling how the base_lines will be merged together.
        """
        section = vals['base_line']['_collapsing_section']
        return {'section': section}

    def _invoice_collapse_base_lines_composition(self, vals):
        """Collapse the base_lines of sections/subsections flagged with 'collapse_composition'.

        For each section or subsection with `collapse_composition` enabled, all of its
        base_lines are hidden and replaced by a single base_line being the aggregate of the others
        lines.

        base_lines belonging to sections without `collapse_composition` are left untouched.

        :param vals:    Some custom data.
        """
        base_lines = vals['base_lines']

        for base_line in base_lines:
            invoice_line = base_line['record']
            if isinstance(invoice_line, models.Model):
                section = invoice_line.parent_id
                collapsing_section = None
                while section:
                    if section.collapse_composition:
                        collapsing_section = section
                    section = section.parent_id
                base_line['_collapsing_section'] = collapsing_section
            else:
                base_line['_collapsing_section'] = None

        def grouping_function(base_line):
            invoice_line = base_line['record']
            sub_vals = {**vals, 'base_line': base_line, 'invoice_line': invoice_line}
            return self._invoice_line_collapse_base_line_composition_grouping_key(sub_vals)

        def aggregate_function(target_base_line, base_line):
            target_base_line['name'] = target_base_line['_collapsing_section'].name
            target_base_line['product_id'] = self.env['product.product']

        def filter_function(base_line):
            return bool(base_line['_collapsing_section'])

        vals['base_lines'] = self.env['account.tax']._reduce_base_lines_with_grouping_function(
            base_lines=vals['base_lines'],
            grouping_function=grouping_function,
            aggregate_function=aggregate_function,
            filter_function=filter_function,
        )

    def _get_document_type_code_vals(self, invoice, invoice_data):
        return {'attrs': {}, 'value': None}

    def _get_document_description(self):
        return None

    @api.model
    def _vat_is_equal(self, partner_vat, other_vat, country=False):
        """
        Compare the VAT against a partner's stored VAT:
        - country-specific normalization where needed, which should stay consistent
            with `_get_country_specific_vat_variants`,
        - country prefixes are ignored, as the VAT may be stored with or without one
            (ISO code or VAT-specific prefix, e.g. EL for Greece).
        """
        partner_vat = partner_vat.replace(' ', '').upper()
        vat_to_compare = other_vat.replace(' ', '').replace('.', '').upper()
        if country and country.code == 'CH':
            partner_vat = re.sub(r"(TVA|IVA|MWST)?$", "", partner_vat.replace('.', '').replace('-', ''))
            vat_to_compare = re.sub(r"(TVA|IVA|MWST)?$", "", vat_to_compare.replace('-', ''))
        if country:
            for prefix in {country.code, *{'GB': ('XI',), 'GR': ('EL',), 'JP': ('T',)}.get(country.code, ())}:
                partner_vat = partner_vat.removeprefix(prefix)
                vat_to_compare = vat_to_compare.removeprefix(prefix)
        return partner_vat == vat_to_compare

    # -------------------------------------------------------------------------
    # TAXES
    # -------------------------------------------------------------------------

    def _validate_taxes(self, tax_ids):
        """ Validate the structure of the tax repartition lines (invalid structure could lead to unexpected results) """
        for tax in tax_ids:
            try:
                tax._validate_repartition_lines()
            except ValidationError as e:
                error_msg = _("Tax '%(tax_name)s' is invalid: %(error_message)s", tax_name=tax.name, error_message=e.args[0])  # args[0] gives the error message
                raise ValidationError(error_msg)

    def _get_tax_category_code(self, customer, supplier, tax):
        """
        Predicts the tax category code for a tax applied to a given base line.
        If the tax has a defined category code, it is returned.
        Otherwise, a reasonable default is provided, though it may not always be accurate.

        Source: doc of Peppol (but the CEF norm is also used by factur-x, yet not detailed)
        https://docs.peppol.eu/poacc/billing/3.0/syntax/ubl-invoice/cac-TaxTotal/cac-TaxSubtotal/cac-TaxCategory/cbc-TaxExemptionReasonCode/
        https://docs.peppol.eu/poacc/billing/3.0/codelist/vatex/
        https://docs.peppol.eu/poacc/billing/3.0/codelist/UNCL5305/
        """
        # add Norway, Iceland, Liechtenstein
        if not tax:
            return 'E'

        if tax.ubl_cii_tax_category_code:
            return tax.ubl_cii_tax_category_code

        if customer.country_id.code == 'ES' and customer.zip:
            if customer.zip[:2] in ('35', '38'):  # Canary
                # [BR-IG-10]-A VAT breakdown (BG-23) with VAT Category code (BT-118) "IGIC" shall not have a VAT
                # exemption reason code (BT-121) or VAT exemption reason text (BT-120).
                return 'L'
            if customer.zip[:2] in ('51', '52'):
                return 'M'  # Ceuta & Mellila

        if supplier.country_id == customer.country_id:
            if not tax or tax.amount == 0:
                # in theory, you should indicate the precise law article
                return 'E'
            elif tax.has_negative_factor:
                # Special case: Purchase reverse-charge taxes for self-billed invoices.
                # From the buyer's perspective, this is a standard tax with a non-zero percentage but
                # two tax repartition lines that cancel each other out.
                # But from the seller's perspective, this is a zero-percent tax (VAT liability is deferred
                # to the buyer).
                # For a self-billed invoice we, the buyer, create the invoice on behalf of the seller.
                # So in the XML we put the zero-percent tax with code 'AE' that the seller would have used.
                return 'AE'
            else:
                return 'S'  # standard VAT

        supplier_in_eea = supplier.country_id.code in EUROPEAN_ECONOMIC_AREA_COUNTRY_CODES
        customer_in_eea = customer.country_id.code in EUROPEAN_ECONOMIC_AREA_COUNTRY_CODES

        if (supplier_in_eea or customer_in_eea) and supplier.vat:
            if tax.amount != 0 and not tax.has_negative_factor:
                # Special case: Purchase reverse-charge taxes for self-billed invoices.
                # See explanation above.
                # In the XML we put the zero-percent tax with code 'G' or 'K' that the buyer would have used.
                return 'S'
            if supplier_in_eea and customer_in_eea:
                return 'K'
            return 'G'

        if tax.amount != 0:
            return 'S'
        else:
            return 'E'

    def _get_tax_exemption_reason(self, customer, supplier, tax):
        """ Returns the reason and code from the tax if available.
            If not, it falls back to the default tax exemption reason defined for the respective tax category code.

            Note: In Peppol, taxes should be grouped by tax category code but *not* by
            exemption reason, see https://docs.peppol.eu/poacc/billing/3.0/bis/#_calculation_of_vat
        """

        # shortcut if the exemption reason is set on the tax
        if tax and tax.ubl_cii_tax_exemption_reason_code and tax.ubl_cii_tax_exemption_reason:
            return {
                'tax_exemption_reason_code': tax.ubl_cii_tax_exemption_reason_code,
                'tax_exemption_reason': tax.ubl_cii_tax_exemption_reason,
            }

        if reason := tax and not tax.amount and self._get_belgian_cocontractant_note(customer, supplier):
            return {
                'tax_exemption_reason_code': 'VATEX-EU-AE',
                'tax_exemption_reason': reason,
            }

        if tax and (code := tax.ubl_cii_tax_exemption_reason_code):
            return {
                'tax_exemption_reason_code': code,
                'tax_exemption_reason': TAX_EXEMPTION_MAPPING.get(code, _("Exempt from tax") if tax.ubl_cii_requires_exemption_reason else None),
            }

        tax_category_code = self._get_tax_category_code(customer, supplier, tax)
        tax_exemption_reason = tax_exemption_reason_code = None

        if not tax or tax_category_code == 'E':
            tax_exemption_reason = _("Exempt from tax")
        elif tax_category_code == 'G':
            tax_exemption_reason = _('Export outside the EU')
            tax_exemption_reason_code = 'VATEX-EU-G'
        elif tax_category_code == 'K':
            tax_exemption_reason = _('Intra-Community supply')
            tax_exemption_reason_code = 'VATEX-EU-IC'

        return {
            'tax_exemption_reason': tax_exemption_reason,
            'tax_exemption_reason_code': tax_exemption_reason_code,
        }

    # -------------------------------------------------------------------------
    # CONSTRAINTS
    # -------------------------------------------------------------------------

    def _check_required_fields(self, record, field_names, custom_warning_message=""):
        """Check if at least one of the field_names are set on the record/dict

        :param record: either a recordSet or a dict
        :param field_names: The field name or list of field name that has to
                            be checked. If a list is provided, check that at
                            least one of them is set.
        :return: an Error message or None
        """
        if not record:
            return custom_warning_message or _("The element %(record)s is required on %(field_list)s.", record=record, field_list=field_names)

        if not isinstance(field_names, (list, tuple)):
            field_names = (field_names,)

        has_values = any((field_name in record and record[field_name]) for field_name in field_names)
        # field is present
        if has_values:
            return

        # field is not present
        if custom_warning_message or isinstance(record, dict):
            return custom_warning_message or _(
                "The element %(record)s is required on %(field_list)s.",
                record=record,
                field_list=field_names,
            )

        display_field_names = record.fields_get(field_names)
        if len(field_names) == 1:
            display_field = f"'{display_field_names[field_names[0]]['string']}'"
            return _("The field %(field)s is required on %(record)s.", field=display_field, record=record.display_name)
        else:
            display_fields = [f"'{display_field_names[x]['string']}'" for x in display_field_names]
            return _("At least one of the following fields %(field_list)s is required on %(record)s.", field_list=display_fields, record=record.display_name)

    # -------------------------------------------------------------------------
    # COMMON CONSTRAINTS
    # -------------------------------------------------------------------------

    def _invoice_constraints_common(self, invoice):
        # check that there is a tax on each line
        for line in invoice.invoice_line_ids.filtered(lambda x: x.display_type not in ('line_section', 'line_subsection', 'line_note') and x._check_edi_line_tax_required()):
            if not line.tax_ids:
                return {'tax_on_line': _("Each invoice line should have at least one tax.")}
        return {}

    @api.model
    def _flatten_multilevel_constraints(self, constraints: dict):
        """Flatten multilevel dict constraints

        see `_get_flatten_multilevel_constraints_config` for config values.

        Args:
            constraints:
                Arbitrary nested dict of simple constraints.

                Special keys:
                - ``_title``: title for this group (ignored in root)
                - ``_config``: config dict (only applicable in root)
                        Defaults to {
                            'residual_title': _("Other Errors:"),
                            'residual_key': 'other',
                            'indent_suffix': '',
                            'indent_suffix_on_root_titles': True,
                        }
                - Any key starting with ``_`` (except the above) is ignored

                Example:
                    {
                        '_title': "Custom title for residual errors",
                        'oth_err_1': "Some random error",
                        '_ubl_20': {
                            '_title': "UBL 2.0 Errors",
                            'ubl20_supplier_name_required': "The field 'name' is required...",
                        },
                        'other_err_2': "Something is wrong",
                        'important': {
                            '_title': "Important Errors",
                            'some_subtitle': {
                                '_title': "Some Subtitle",
                                'error_1': "Something is wrong with the thing",
                            },
                            'some_other_subtitle': {
                                '_title': "Some Other Subtitle",
                                'error_2': "Something is wrong with the other thing",
                            },
                        },
                    }

        Returns:
            dict: Flattened dict where keys are group identifiers and values are formatted strings
                  with titles and bullet-pointed messages, properly indented for nested groups.
        """
        def remove_non_flattable(dct: dict):
            to_remove = []
            for key, value in dct.items():
                if not value or not isinstance(value, (str, dict)):
                    to_remove.append(key)
                elif isinstance(value, dict):
                    remove_non_flattable(value)
                    if not value or all(k.startswith('_') for k in value):
                        to_remove.append(key)

            for key in to_remove:
                del dct[key]

        def flatten_dict(dct: dict, level=0) -> str | None:
            if '_title' not in dct:
                raise UserError(_("Missing '_title' for multi-level constraints."))

            title = dct.pop('_title')
            simple_strings = []
            children_strings = []

            for v in dct.values():
                if isinstance(v, str):
                    simple_strings.append(v)
                elif flattened_dict := flatten_dict(v, level + 1):
                    children_strings.append(flattened_dict)

            if not simple_strings and not children_strings:
                return None

            indent_suffix = config['indent_suffix']
            indent = '\t' * (level + 1) + indent_suffix
            if level == 0 and not config['indent_suffix_on_root_titles']:
                strings = [f'{'\t' * level}{title}']
            else:
                strings = [f'{'\t' * level}{indent_suffix}{title}']

            for string in simple_strings:
                strings.append(f'{indent}{string}')

            for string in children_strings:
                strings.append(string)

            return '\n'.join(strings)

        new_constraints = deepcopy(constraints)

        config = {
            'residual_title': _("Other Errors:"),
            'residual_key': 'other',
            'indent_suffix': '',
            'indent_suffix_on_root_titles': True,
        }
        custom_config = new_constraints.pop('_config', dict())
        config.update(custom_config)

        residuals = new_constraints.pop(config['residual_key'], dict())

        # Remove values we can not flatten
        remove_non_flattable(new_constraints)

        if not residuals and all(isinstance(value, str) for value in new_constraints.values()):
            # All values are strings
            return new_constraints

        # Aggregate residuals
        to_remove = []
        for key, value in new_constraints.items():
            if isinstance(value, str):
                residuals[key] = value
                to_remove.append(key)

        # Remove aggregated residuals from root dict
        for key in to_remove:
            del new_constraints[key]

        # Add residuals to new constraints
        if residuals:
            if not new_constraints:
                return residuals
            else:
                residuals['_title'] = config['residual_title']
                new_constraints[config['residual_key']] = residuals

        # Flatten children dicts
        return {k: flattened for k, v in new_constraints.items() if (flattened := flatten_dict(v))}

    # -------------------------------------------------------------------------
    # Export invoice
    # -------------------------------------------------------------------------

    def _get_default_notes(self, vals):
        return {}

    # -------------------------------------------------------------------------
    # Import invoice
    # -------------------------------------------------------------------------

    def _import_fix_line_price_unit_quantity_discount(self, quantity, discount, price_unit, line_total_amount, currency):
        """ Recompute the quantity, discount and price unit so the line subtotal matches the line total amount
        (LineExtensionAmount in UBL, LineTotalAmount in CII).
        """
        # TODO remove when France enforce stricter rules
        current_line_subtotal = (1 - discount / 100) * (quantity * price_unit)
        if not currency.is_zero((line_total_amount or 0.0) - current_line_subtotal):
            quantity = quantity or 1
            discount = 0
            price_unit = (line_total_amount or 0.0) / quantity
        return quantity, discount, price_unit

    def _import_invoice_ubl_cii(self, invoice, file_data, new=False):
        invoice.ensure_one()
        if invoice.invoice_line_ids:
            return invoice._reason_cannot_decode_has_invoice_lines()

        tree = file_data['xml_tree']

        # Not able to decode the move_type from the xml.
        move_type, qty_factor = self._get_import_document_amount_sign(tree)
        if not move_type:
            return

        # Check for inconsistent move_type.
        journal = invoice.journal_id
        if journal.type == 'sale':
            move_type = 'out_' + move_type
        elif journal.type == 'purchase':
            move_type = 'in_' + move_type
        else:
            return
        if not new and invoice.move_type != move_type:
            # with an email alias to create account_move, first the move is created (using alias_defaults, which
            # contains move_type = 'out_invoice') then the attachment is decoded, if it represents a credit note,
            # the move type needs to be changed to 'out_refund'
            types = {move_type, invoice.move_type}
            if types == {'out_invoice', 'out_refund'} or types == {'in_invoice', 'in_refund'}:
                invoice.move_type = move_type
            else:
                return

        # Update the invoice.
        invoice.move_type = move_type
        with invoice._get_edi_creation() as invoice:
            fill_invoice_logs = self._import_fill_invoice(invoice, tree, qty_factor)

        # For UBL, we should override the computed tax amount if it is less than 0.05 different of the one in the xml.
        # In order to support use case where the tax total is adapted for rounding purpose.
        # This has to be done after the first import in order to let Odoo compute the taxes before overriding if needed.
        with invoice._get_edi_creation() as invoice:
            self._correct_invoice_tax_amount(tree, invoice)

        # Set XML as ubl_cii_xml_file (XML used to import)
        if file_data['attachment'] and invoice.is_purchase_document(include_receipts=True):
            file_data['attachment'].write({
                'res_field': 'ubl_cii_xml_file',
                'res_model': invoice._name,
                'res_id': invoice.id,
            })

        source_attachment = file_data['attachment'] or self.env['ir.attachment']
        attachments = source_attachment + self._import_attachments(invoice, tree)

        self._log_import_invoice_ubl_cii(invoice, invoice_logs=fill_invoice_logs, attachments=attachments)

    def _add_logs_import_invoice_ubl_cii(self, invoice, invoice_logs=None):
        invoice.ensure_one()
        if invoice_logs is None:
            invoice_logs = []
        format_log = self.env._("Format: %s", self.env['ir.model']._get(self._name).name)
        return [format_log] + invoice_logs

    def _log_import_invoice_ubl_cii(self, invoice, title_logs=None, invoice_logs=None, attachments=None):
        invoice.ensure_one()
        body = Markup("<strong>%s</strong>") % (title_logs or self.env._("Invoice imported"))
        if invoice_logs := self._add_logs_import_invoice_ubl_cii(invoice, invoice_logs=invoice_logs):
            body += Markup("<ul>%s</ul>") % \
                    Markup().join(Markup("<li>%s</li>") % l for l in invoice_logs)
        invoice.message_post(body=body, attachment_ids=attachments.ids if attachments else None)

    def _import_attachments(self, invoice, tree):
        # Import the embedded documents in the xml if some are found
        attachments = self.env['ir.attachment']
        if invoice.message_main_attachment_id.mimetype == 'application/pdf':
            # Invoice look like it was already imported, don't import attachments again
            return attachments
        additional_docs = [
            # UBL
            (document.find('{*}ID'), document.find('{*}Attachment/{*}EmbeddedDocumentBinaryObject'))
            for document in tree.findall('./{*}AdditionalDocumentReference')
        ] + [
            # CII
            (document.find('{*}IssuerAssignedID'), document.find('{*}AttachmentBinaryObject'))
            for document in tree.findall(
                './{*}SupplyChainTradeTransaction/{*}ApplicableHeaderTradeAgreement/{*}AdditionalReferencedDocument'
            )
        ]
        for attachment_name, attachment_data in additional_docs:
            if attachment_name is not None and attachment_data is not None:
                mimetype = attachment_data.attrib.get('mimeCode')
                # Strip internal newlines/spaces to prevent 'raw' field validation failure on create
                if not (extension := SUPPORTED_FILE_TYPES.get(mimetype)) or not (text := ''.join((attachment_data.text or '').split())):
                    continue
                # Normalize the name of the file : some e-fff emitters put the full path of the file
                # (Windows or Linux style) and/or the name of the xml instead of the pdf.
                # Get only the filename with the right extension.
                name = (attachment_name.text or 'invoice').split('\\')[-1].split('/')[-1].split('.')[0] + extension
                attachment = self.env['ir.attachment'].create({
                    'name': name,
                    'res_id': invoice.id,
                    'res_model': 'account.move',
                    'raw': text + '=' * (len(text) % 4),  # Fix incorrect padding
                    'type': 'binary',
                    'mimetype': mimetype,
                })
                # Upon receiving an email (containing an xml) with a configured alias to create invoice, the xml is
                # set as the main_attachment. To be rendered in the form view, the pdf should be the main_attachment.
                if mimetype == 'application/pdf' and (
                    not invoice.message_main_attachment_id
                    or (
                        invoice.message_main_attachment_id.name.endswith('.xml')
                        and 'pdf' not in invoice.message_main_attachment_id.mimetype
                    )
                ):
                    invoice._message_set_main_attachment_id(attachment, force=True, filter_xml=False)
                attachments |= attachment

        return attachments

    def _import_partner(self, company_id, name, phone, email, vat, *, peppol_eas=False, peppol_endpoint=False, additional_identifiers=None, postal_address={}, **kwargs):
        """ Retrieve the partner, if no matching partner is found, create it if name is available """
        logs = []
        domain = False
        if peppol_eas and peppol_endpoint:
            domain = [('peppol_eas', '=', peppol_eas), ('peppol_endpoint', '=', peppol_endpoint)]
        if account_numbers := kwargs.get('bank_details'):
            bank_domain = [
                ('bank_ids', 'any', [
                    '&',
                    ('account_number', 'in', account_numbers),
                    ('allow_out_payment', '=', True),
                ]),
            ]
            domain = Domain.OR([domain, bank_domain])
        partner = self.env['res.partner'] \
            .with_company(company_id) \
            ._retrieve_partner(name=name, phone=phone, email=email, vat=vat, additional_identifiers=additional_identifiers, domain=domain)
        country_code = postal_address.get('country_code')
        country = self.env['res.country'].search([('code', '=', country_code.upper())]) if country_code else self.env['res.country']
        state_code = postal_address.get('state_code')
        state = self.env['res.country.state'].search(
            [('country_id', '=', country.id), ('code', '=', state_code)],
            limit=1,
        ) if state_code and country else self.env['res.country.state']

        vat_mismatch = False
        if vat and partner.vat and not self._vat_is_equal(partner.vat, vat, country):
            vat_mismatch = True
            partner = self.env['res.partner']

        if not partner and name:
            partner_vals = {'name': name, 'email': email, 'phone': phone, 'is_company': True}
            if peppol_eas and peppol_endpoint:
                partner_vals.update({'peppol_eas': peppol_eas, 'peppol_endpoint': peppol_endpoint})
            if additional_identifiers:
                partner_vals['additional_identifiers'] = additional_identifiers
            partner = self.env['res.partner'].create(partner_vals)
            if vat_mismatch:
                logs.append(_("Could not retrieve a partner corresponding to '%s' with the same VAT. A new partner was created.", name))
            else:
                logs.append(_("Could not retrieve a partner corresponding to '%s'. A new partner was created.", name))
        elif not partner and not logs:
            logs.append(_("Could not retrieve partner with details: Name: %(name)s, Vat: %(vat)s, Phone: %(phone)s, Email: %(email)s",
                  name=name, vat=vat, phone=phone, email=email))
        if vat and not partner.vat:
            partner.vat, _country_code = self.env['res.partner']._run_vat_checks(country, vat, validation='setnull')
        if not partner.country_id and not partner.street and not partner.street2 and not partner.city and not partner.zip and not partner.state_id:
            partner.write({
                'country_id': country.id,
                'street': postal_address.get('street'),
                'street2': postal_address.get('additional_street'),
                'city': postal_address.get('city'),
                'zip': postal_address.get('zip'),
                'state_id': state.id,
            })
        return partner, logs

    def _import_partner_bank(self, invoice, bank_details):
        partner = None
        if invoice.move_type in ('out_refund', 'in_invoice'):
            partner = invoice.partner_id
        elif invoice.move_type in ('out_invoice', 'in_refund'):
            partner = invoice.company_id.partner_id
        if not partner:
            return

        banks = self.env['res.partner.bank']
        for account_number in bank_details:
            try:
                banks += self.env['res.partner.bank']._find_or_create_bank_account(
                    account_number=account_number,
                    partner=partner,
                    company=invoice.company_id,
                )
            except UserError as e:
                invoice._message_log(body=_("The bank account couldn't be fetched: %s", str(e)))
        if banks:
            invoice.partner_bank_id = banks[0]

    def _import_document_allowance_charges(self, tree, record, tax_type, qty_factor=1):
        logs = []
        xpaths = self._get_document_allowance_charge_xpaths()
        line_vals = []
        for allow_el in tree.iterfind(xpaths['root']):
            name = allow_el.findtext(xpaths['reason']) or ""
            # Charge indicator factor: -1 for discount, 1 for charge
            charge_indicator = -1 if allow_el.findtext(xpaths['charge_indicator']).lower() == 'false' else 1
            amount = float(allow_el.findtext(xpaths['amount']) or 0)
            base_amount = float(allow_el.findtext(xpaths['base_amount']) or 0)
            if base_amount:
                price_unit = base_amount * charge_indicator * qty_factor
                percentage = float(allow_el.findtext(xpaths['percentage']) or 100)
                quantity = percentage / 100
            else:
                price_unit = amount * charge_indicator * qty_factor
                quantity = 1

            # Taxes
            tax_ids = []
            for tax_percent_node in allow_el.iterfind(xpaths['tax_percentage']):
                tax_amount = float(tax_percent_node.text)
                tax = self.env['account.tax'].search([
                    *self.env['account.tax']._check_company_domain(record.company_id),
                    ('amount', '=', tax_amount),
                    ('amount_type', '=', 'percent'),
                    ('type_tax_use', '=', tax_type),
                ], limit=1)
                if tax:
                    tax_ids += tax.ids
                else:
                    logs.append(self._get_missing_tax_log_message(tax_amount, name))

            line_vals.append([name, quantity, price_unit, tax_ids])
        return record._get_line_vals_list(line_vals), logs

    def _import_currency(self, tree, xpath):
        logs = []
        currency_name = tree.findtext(xpath)
        currency = self.env.company.currency_id
        if currency_name is not None:
            currency = currency.with_context(active_test=False).search([
                ('name', '=', currency_name),
            ], limit=1)
            if currency:
                if not currency.active:
                    logs.append(_("The currency '%s' is not active.", currency.name))
            else:
                logs.append(_("Could not retrieve currency: %s. Did you enable the multicurrency option "
                              "and activate the currency?", currency_name))
        return currency.id, logs

    def _import_description(self, tree, xpaths):
        description = ""
        for xpath in xpaths:
            note = tree.findtext(xpath)
            if note:
                description += f"<p>{html_escape(note)}</p>"
        return description

    def _import_prepaid_amount(self, invoice, tree, xpath, qty_factor):
        logs = []
        prepaid_amount = float(tree.findtext(xpath) or 0)
        if not invoice.currency_id.is_zero(prepaid_amount):
            amount = prepaid_amount * qty_factor
            formatted_amount = formatLang(self.env, amount, currency_obj=invoice.currency_id)
            logs.append(_("A payment of %s was detected.", formatted_amount))
        return logs

    def _import_lines(self, record, tree, xpath, document_type=False, tax_type=False, qty_factor=1):
        logs = []
        lines_values = []
        vehicle = self._import_vehicle(tree, 'move', document_type, record.company_id)
        for line_tree in tree.iterfind(xpath):
            line_values = self.with_company(record.company_id)._retrieve_invoice_line_vals(record, line_tree, document_type, qty_factor)
            if line_values is None:
                continue

            line_values['tax_ids'], tax_logs = self._retrieve_taxes(record, line_values, tax_type)
            logs += tax_logs
            if not line_values['product_uom_id']:
                line_values.pop('product_uom_id')  # if no uom, pop it so it's inferred from the product_id
            if self._need_vehicle_id(document_type):
                line_values['vehicle_id'] = vehicle or self._import_vehicle(line_tree, 'line', document_type, record.company_id)
            lines_values.append(line_values)
            charge_lines, charge_logs = self._retrieve_line_charges(record, line_values, line_values['tax_ids'], tax_type=tax_type)
            lines_values += charge_lines
            logs += charge_logs
        return lines_values, logs

    def _import_rounding_amount(self, invoice, tree, xpath, document_type=False, qty_factor=1):
        """
        Add an invoice line representing the rounding amount given in the document.
        - The amount is assumed to be in document currency
        """
        logs = []
        lines_values = []

        currency = invoice.currency_id
        rounding_amount_currency = currency.round(qty_factor * float(tree.findtext(xpath) or 0))

        if invoice.currency_id.is_zero(rounding_amount_currency):
            return lines_values, logs

        inverse_rate = abs(invoice.amount_total_signed) / invoice.amount_total if invoice.amount_total else 0
        rounding_amount = invoice.company_id.currency_id.round(rounding_amount_currency * inverse_rate)

        lines_values.append({
            'display_type': 'product',
            'name': _('Rounding'),
            'quantity': 1,
            'product_id': False,
            'price_unit': rounding_amount_currency,
            'amount_currency': invoice.direction_sign * rounding_amount_currency,
            'balance': invoice.direction_sign * rounding_amount,
            'company_id': invoice.company_id.id,
            'move_id': invoice.id,
            'tax_ids': False,
        })

        formatted_amount = formatLang(self.env, rounding_amount_currency, currency_obj=currency)
        logs.append(_("A rounding amount of %s was detected.", formatted_amount))

        return lines_values, logs

    def _retrieve_invoice_line_vals(self, record, tree, document_type=False, qty_factor=1):
        # Start and End date (enterprise fields)
        xpath_dict = self._get_invoice_line_xpaths(document_type, qty_factor)
        deferred_values = {}
        start_date = end_date = None
        if self.env['account.move.line']._fields.get('deferred_start_date'):
            start_date_node = tree.find(xpath_dict['deferred_start_date'])
            end_date_node = tree.find(xpath_dict['deferred_end_date'])
            if start_date_node is not None and end_date_node is not None:  # there is a constraint forcing none or the two to be set
                start_date = datetime.strptime(start_date_node.text.strip(), xpath_dict['date_format'])
                end_date = datetime.strptime(end_date_node.text.strip(), xpath_dict['date_format'])
                deferred_values = {
                    'deferred_start_date': start_date,
                    'deferred_end_date': end_date,
                }
        line_vals = self._retrieve_line_vals(record, tree, document_type, qty_factor)
        if not line_vals.get('price_subtotal'):
            return None

        return {
            **line_vals,
            **deferred_values,
        }

    @api.model
    def _retrieve_rebate_val(self, tree, xpath_dict, quantity):
        # Discount. /!\ as no percent discount can be set on a line, need to infer the percentage
        # from the amount of the actual amount of the discount (the allowance charge)
        rebate = 0
        rebate_node = tree.find(xpath_dict['rebate'])
        net_price_unit_node = tree.find(xpath_dict['net_price_unit'])
        gross_price_unit_node = tree.find(xpath_dict['gross_price_unit'])
        if rebate_node is not None:
            rebate = float(rebate_node.text)
        elif net_price_unit_node is not None and gross_price_unit_node is not None:
            rebate = float(gross_price_unit_node.text) - float(net_price_unit_node.text)
        return rebate

    @api.model
    def _retrieve_charge_allowance_vals(self, tree, xpath_dict, quantity):
        charges = []
        discount_amount = 0
        for allowance_charge_node in tree.iterfind(xpath_dict['allowance_charge']):
            charge_indicator = allowance_charge_node.findtext(xpath_dict['allowance_charge_indicator']) or 'false'
            amount = float(allowance_charge_node.findtext(xpath_dict['allowance_charge_amount'], default='0'))
            reason_code = allowance_charge_node.findtext(xpath_dict['allowance_charge_reason_code'], default='')
            reason = allowance_charge_node.findtext(xpath_dict['allowance_charge_reason'], default='')
            if charge_indicator.lower() == 'true':
                charges.append({
                    'amount': amount,
                    'line_quantity': quantity,
                    'reason': reason,
                    'reason_code': reason_code,
                })
            else:
                discount_amount += amount
        return discount_amount, charges

    def _get_basis_qty(self, tree, xpath_dict):
        """ Return the base quantity used to derive the unit price from PriceAmount.
        The standard UBL/CII divides PriceAmount by BaseQuantity to obtain the unit price upon
        import.
        """
        return float(self._find_value(xpath_dict['basis_qty'], tree) or 1) or 1.0

    def _retrieve_line_vals(self, record, tree, document_type=False, qty_factor=1):
        """
        Read the xml invoice, extract the invoice line values, compute the odoo values
        to fill an invoice line form: quantity, price_unit, discount, product_uom_id.

        The way of computing invoice line is quite complicated:
        https://docs.peppol.eu/poacc/billing/3.0/bis/#_calculation_on_line_level (same as in factur-x documentation)

        line_net_subtotal = ( gross_unit_price - rebate ) * (delivered_qty / basis_qty) - allow_charge_amount

        with (UBL | CII):
            * net_unit_price = 'Price/PriceAmount' | 'NetPriceProductTradePrice' (mandatory) (BT-146)
            * gross_unit_price = 'Price/AllowanceCharge/BaseAmount' | 'GrossPriceProductTradePrice' (optional) (BT-148)
            * basis_qty = 'Price/BaseQuantity' | 'BasisQuantity' (optional, either below net_price node or
                gross_price node) (BT-149)
            * delivered_qty = 'InvoicedQuantity' (invoice) | 'BilledQuantity' (bill) | 'Quantity' (order) (mandatory) (BT-129)
            * allow_charge_amount = sum of 'AllowanceCharge' | 'SpecifiedTradeAllowanceCharge' (same level as Price)
                ON THE LINE level (optional) (BT-136 / BT-141)
            * line_net_subtotal = 'LineExtensionAmount' | 'LineTotalAmount' (mandatory) (BT-131)
            * rebate = 'Price/AllowanceCharge' | 'AppliedTradeAllowanceCharge' below gross_price node ! (BT-147)
                "item price discount" which is different from the usual allow_charge_amount
                gross_unit_price (BT-148) - rebate (BT-147) = net_unit_price (BT-146)

        In Odoo, we obtain:
        (1) = price_unit  =  gross_price_unit / basis_qty  =  (net_price_unit + rebate) / basis_qty
        (2) = quantity  =  delivered_qty
        (3) = discount (converted into a percentage)  =  100 * (1 - price_subtotal / (delivered_qty * price_unit))
        (4) = price_subtotal

        Alternatively, we could also set: quantity = delivered_qty/basis_qty

        WARNING, the basis quantity parameter is annoying, for instance, an invoice with a line:
            item A  | price per unit of measure/unit price: 30  | uom = 3 pieces | billed qty = 3 | rebate = 2  | untaxed total = 28
        Indeed, 30 $ / 3 pieces = 10 $ / piece => 10 * 3 (billed quantity) - 2 (rebate) = 28

        UBL ROUNDING: "the result of Item line net
            amount = ((Item net price (BT-146)÷Item price base quantity (BT-149))×(Invoiced Quantity (BT-129))
        must be rounded to two decimals, and the allowance/charge amounts are also rounded separately."
        It is not possible to do it in Odoo.
        """
        xpath_dict = self._get_line_xpaths(document_type, qty_factor)
        # basis_qty (optional)
        basis_qty = self._get_basis_qty(tree, xpath_dict)

        # gross_price_unit (optional)
        gross_price_unit = None
        gross_price_unit_node = tree.find(xpath_dict['gross_price_unit'])
        if gross_price_unit_node is not None:
            gross_price_unit = float(gross_price_unit_node.text)

        # net_price_unit (mandatory)
        net_price_unit = None
        net_price_unit_node = tree.find(xpath_dict['net_price_unit'])
        if net_price_unit_node is not None:
            net_price_unit = float(net_price_unit_node.text)

        # delivered_qty (mandatory)
        delivered_qty = 1
        product_vals = {k: self._find_value(v, tree) for k, v in xpath_dict['product'].items()}
        product = self._import_product(record.partner_id, **product_vals)
        product_uom = self.env['uom.uom']
        quantity_node = tree.find(xpath_dict['delivered_qty'])
        if quantity_node is not None:
            delivered_qty = float(quantity_node.text)
            uom_xml = quantity_node.attrib.get('unitCode')
            if uom_xml:
                uom_infered_xmlid = {v: k for k, v in UOM_TO_UNECE_CODE.items()}.get(uom_xml)
                if uom_infered_xmlid:
                    product_uom = self.env.ref(uom_infered_xmlid, raise_if_not_found=False) or self.env['uom.uom']
        if product and product_uom and not product_uom._has_common_reference(product.product_tmpl_id.uom_id):
            # uom incompatibility
            product_uom = self.env['uom.uom']

        # line_net_subtotal (mandatory)
        price_subtotal = None
        line_total_amount_node = tree.find(xpath_dict['line_total_amount'])
        if line_total_amount_node is not None and line_total_amount_node.text and line_total_amount_node.text.strip():
            price_subtotal = float(line_total_amount_node.text)

        # quantity
        quantity = delivered_qty * qty_factor

        # rebate (optional)
        rebate = self._retrieve_rebate_val(tree, xpath_dict, quantity)

        # Charges are collected (they are used to create new lines), Allowances are transformed into discounts
        discount_amount, charges = self._retrieve_charge_allowance_vals(tree, xpath_dict, quantity)

        # price_unit
        charge_amount = sum(d['amount'] for d in charges)
        allow_charge_amount = discount_amount - charge_amount
        if gross_price_unit is not None:
            price_unit = gross_price_unit / basis_qty
        elif net_price_unit is not None:
            price_unit = (net_price_unit + rebate) / basis_qty
        elif price_subtotal is not None:
            price_unit = (price_subtotal + allow_charge_amount) / (delivered_qty or 1)
        else:
            price_unit = 0

        # discount
        discount = 0
        currency = self.env.company.currency_id
        if not float_is_zero(delivered_qty * price_unit, currency.decimal_places) and price_subtotal is not None:
            inferred_discount = 100 * (1 - (price_subtotal - charge_amount) / currency.round(delivered_qty * price_unit))
            discount = inferred_discount if not float_is_zero(inferred_discount, currency.decimal_places) else 0.0

        # Sometimes, the xml received is very bad; e.g.:
        #   * unit price = 0, qty = 0, but price_subtotal = -200
        #   * unit price = 0, qty = 1, but price_subtotal = -200
        #   * unit price = 1, qty = 0, but price_subtotal = -200
        # for instance, when filling a down payment as an document line. The equation in the docstring is not
        # respected, and the result will not be correct, so we just follow the simple rule below:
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

        return {
            # vals to be written on the document line
            'name': self._find_value(xpath_dict['name'], tree),
            'product_id': product.id,
            'product_uom_id': product_uom.id,
            'price_unit': price_unit,
            'quantity': quantity,
            'discount': discount,
            'tax_nodes': self._get_tax_nodes(tree),  # see `_retrieve_taxes`
            'charges': charges,  # see `_retrieve_line_charges`
            'price_subtotal': price_subtotal,
        }

    def _import_product(self, partner, **product_vals):
        return self.env['product.product']._retrieve_product(**product_vals)

    def _import_vehicle(self, tree, tree_type, document_type, company):
        """
        For xmls where the VIN is located somewhere in a tag under Invoice or InvoiceLine
        :param tree: etree object
        :param tree_type: 'line' if the tree root element is <InvoiceLine> or 'move' if it's <Invoice>
        """
        if not self._need_vehicle_id(document_type):
            return False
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
            #   'identifier': 'to be used in condition to perform a check, inner text of a node allowing to identify the node to read',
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
                'pattern': r'[A-Za-z0-9]{17}',
            },
            {
                # LICENSE PLATE in Item/Description
                'path_type': 'line',
                'parent_node_path': './{*}Item',
                'condition': lambda parent_node, node, value: True,
                'value_path': './{*}Description',
                'linked_field': 'license_plate',
                'pattern': r'\d-[A-Za-z]{3}-\d{3}',  # BE license plate format
            },
            {
                # VIN in AdditionalDocumentReference/ID with schemeID == 'AKG' (1 vin for the whole invoice)
                'path_type': 'move',
                'parent_node_path': './{*}AdditionalDocumentReference',
                'condition': lambda parent_node, node, value: node.get('schemeID') == 'AKG',
                'value_path': './{*}ID',
            },
        ]

        results = defaultdict(set)  # {field (vin_sn|license_plate): {'AZERTYUIOP', 'POIUYTREZA'}}
        for path in [p for p in paths if p['path_type'] == tree_type]:
            parent_nodes = tree.findall(path.get('parent_node_path', default_parent_node_path))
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

        if len(results) == 0 or any(len(vals) != 1 for vals in results.values()):
            return False

        vehicles = self.env.get('fleet.vehicle').search([
            ('company_id', '=', company.id),
        ] + Domain.OR([
            [(field, 'in', vals)] for field, vals in results.items()
        ]), limit=2)
        if len(vehicles) == 1:
            return vehicles.id
        return False

    def _need_vehicle_id(self, document_type):
        return document_type == 'in_invoice' and 'fleet.vehicle' in self.env

    def _retrieve_fixed_tax(self, company_id, fixed_tax_vals):
        """ Retrieve the fixed tax at import, iteratively search for a tax:
        1. not price_include matching the name and the amount
        2. not price_include matching the amount
        3. price_include matching the name and the amount
        4. price_include matching the amount
        """
        base_domain = [
            *self.env['account.journal']._check_company_domain(company_id),
            ('amount_type', '=', 'fixed'),
            ('amount', '>=', fixed_tax_vals['amount'] - 0.01),
            ('amount', '<=', fixed_tax_vals['amount'] + 0.01),
            ('type_tax_use', '=', fixed_tax_vals['type_tax_use']),
        ]
        for price_include in (False, True):
            for name in (fixed_tax_vals['name'], False):
                domain = base_domain + [('price_include', '=', price_include)]
                if name:
                    domain.append(('name', '=', name))
                tax = self.env['account.tax'].search(domain, limit=1)
                if tax:
                    return tax
        return self.env['account.tax']

    def _get_or_create_fixed_tax(self, company_id, name, amount, type_tax_use, line_name, currency, **kwargs):
        """ Retrieve the fixed tax matching the charge, or create it (named after the charge and its amount)
            if none exists, along with the logs to post on the document.
        """
        tax_vals = {'name': name, 'amount': amount, 'type_tax_use': type_tax_use}
        if tax := self._retrieve_fixed_tax(company_id, tax_vals):
            return tax, []

        # The name must not depend on the language of the user importing the document.
        formatted_amount = format_amount(self.env, amount, currency, lang_code='en_US').replace('\N{NO-BREAK SPACE}', ' ')
        # sudo: users allowed to import documents may not be allowed to create taxes.
        tax = self.env['account.tax'].sudo().create({
            **tax_vals,
            'name': f"{name or 'Fixed'} ({formatted_amount})",
            'amount_type': 'fixed',
            'include_base_amount': True,
            'sequence': 0,
            'company_id': company_id.id,
            **kwargs,
        }).sudo(False)
        return tax, [self._get_created_tax_log_message(line_name, tax.name)]

    def _get_missing_tax_log_message(self, amount, line_name=None):
        if line_name:
            return self.env._("Could not retrieve the tax: %(amount)s %% for line '%(line)s'.", amount=amount, line=line_name)
        return self.env._("Could not retrieve the tax: %(amount)s %% for the document level allowance/charge.", amount=amount)

    def _get_created_tax_log_message(self, line_name, tax_name):
        return self.env._(
            "Could not retrieve the tax for line '%(line)s': a new tax '%(tax_name)s' was created.",
            line=line_name,
            tax_name=tax_name,
        )

    def _retrieve_taxes(self, record, line_values, tax_type, tax_exigibility=None):
        """
        Retrieve the taxes on the document line at import.

        In a UBL/CII xml, the Odoo "price_include" concept does not exist. Hence, first look for a price_include=False,
        if it is unsuccessful, look for a price_include=True.
        """
        # Taxes: all amounts are tax excluded, so first try to fetch price_include=False taxes,
        # if no results, try to fetch the price_include=True taxes. If results, need to adapt the price_unit.
        logs = []
        taxes = []
        fpos_domain = [('fiscal_position_ids', '=', record.fiscal_position_id.id)]
        if record.fiscal_position_id.is_domestic:
            fpos_domain = ['|', ('fiscal_position_ids', '=', False)] + fpos_domain
        for tax_node in line_values.pop('tax_nodes'):
            amount = float(tax_node.text)
            domain = [
                *self.env['account.journal']._check_company_domain(record.company_id),
                ('amount_type', '=', 'percent'),
                ('type_tax_use', '=', tax_type),
                ('amount', '=', amount),
                ('country_id', '=', record.tax_country_id.id),
            ]
            tax = self.env['account.tax']
            if hasattr(record, '_get_specific_tax'):
                tax = record._get_specific_tax(line_values['name'], 'percent', amount, tax_type).filtered_domain(domain)[:1]
            if tax_exigibility is not None:
                if not tax:
                    tax = self.env['account.tax'].search(domain + fpos_domain + [('price_include', '=', False), ('tax_exigibility', '=', tax_exigibility)], limit=1)
                if not tax:
                    tax = self.env['account.tax'].search(domain + fpos_domain + [('price_include', '=', True), ('tax_exigibility', '=', tax_exigibility)], limit=1)
                if not tax:
                    tax = self.env['account.tax'].search(domain + [('price_include', '=', False), ('tax_exigibility', '=', tax_exigibility)], limit=1)
                if not tax:
                    tax = self.env['account.tax'].search(domain + [('price_include', '=', True), ('tax_exigibility', '=', tax_exigibility)], limit=1)
                if not tax:
                    logs.append(
                        _("Tax with matching exigibility could not be retrieved: '%(exigibility)s' for line '%(line)s'.",
                        exigibility=tax_exigibility,
                        line=line_values['name']),
                    )
            if not tax:
                tax = self.env['account.tax'].search(domain + fpos_domain + [('price_include', '=', False)], limit=1)
            if not tax:
                tax = self.env['account.tax'].search(domain + fpos_domain + [('price_include', '=', True)], limit=1)
            if not tax:
                tax = self.env['account.tax'].search(domain + [('price_include', '=', False)], limit=1)
            if not tax:
                tax = self.env['account.tax'].search(domain + [('price_include', '=', True)], limit=1)

            if not tax:
                logs.append(self._get_missing_tax_log_message(amount, line_values['name']))
            else:
                taxes.append(tax.id)
                if tax.price_include:
                    line_values['price_unit'] *= (1 + tax.amount / 100)
        return taxes, logs

    def _retrieve_line_charges(self, record, line_values, taxes, tax_type=False):
        """
        Handle the charges on the document line at import.

        For each charge on the line, it creates a new aml.
        Special case: if the ReasonCode == 'AEO', there is a high chance the xml was produced by Odoo and the
        corresponding line had a fixed tax, so it first tries to find a matching fixed tax to apply to the current aml.
        """
        charges_vals = []
        logs = []
        for charge in line_values.pop('charges'):
            if not charge['line_quantity']:
                continue

            if charge['reason_code'] == 'AEO':
                # a 1 eur fixed tax on a line with quantity=2 will yield an AllowanceCharge with amount = 2
                charge_copy = charge.copy()
                charge_copy['amount'] /= charge_copy['line_quantity']
                tax, tax_logs = self._get_or_create_fixed_tax(
                    record.company_id,
                    name=charge_copy.get('reason', ''),
                    amount=charge_copy['amount'],
                    type_tax_use=tax_type or 'sale',
                    line_name=line_values['name'],
                    currency=record.currency_id,
                )
                logs += tax_logs
                taxes.append(tax.id)
                if tax.price_include:
                    line_values['price_unit'] += tax.amount
                continue

            price_subtotal_before = line_values['price_unit'] * charge['line_quantity'] * (1.0 - line_values['discount'] / 100.0)
            price_subtotal_after = price_subtotal_before + charge['amount']
            line_values['price_unit'] += charge['amount'] / charge['line_quantity']
            new_price_subtotal_before_discount = line_values['price_unit'] * charge['line_quantity']
            line_values['discount'] = (1 - (price_subtotal_after / new_price_subtotal_before_discount)) * 100.0
        return record._get_line_vals_list(charges_vals), logs

    def _get_document_allowance_charge_xpaths(self):
        # OVERRIDE
        pass

    def _get_invoice_line_xpaths(self, invoice_line, qty_factor):
        # OVERRIDE
        pass

    def _correct_invoice_tax_amount(self, tree, invoice):
        pass  # To be implemented by the format if needed

    def _import_init_collected_values(self, invoice, file_data):
        tree = file_data['xml_tree']
        company = invoice.company_id

        return {
            'invoice': invoice,
            'company': company,
            'odoo_document_type': 'sale' if invoice.journal_id.type == 'sale' else 'purchase',
            'tree': tree,
            'file_data': file_data,
            'logs': [],
            'to_write': {},
        }

    def _import_invoice_document_sign(self, collected_values):
        tree = collected_values['tree']
        suffix_invoice_type, document_sign = self._get_import_document_amount_sign(tree)
        collected_values['is_refund'] = suffix_invoice_type == 'refund'
        collected_values['file_document_sign'] = document_sign or 1

    def _import_invoice_update_move_type(self, collected_values):
        invoice = collected_values['invoice']
        odoo_document_type = collected_values['odoo_document_type']
        is_refund = collected_values['is_refund']
        logs = collected_values['logs']

        prefix = 'out' if odoo_document_type == 'sale' else 'in'
        suffix = 'refund' if is_refund else 'invoice'
        move_type = f'{prefix}_{suffix}'
        if invoice.move_type != move_type:
            invoice.move_type = move_type

            if is_refund:
                logs.append(self.env._("The invoice has been converted into a credit note and the quantities have been reverted."))

    def _import_retrieve_customer(self, collected_values):
        company = collected_values['company']
        customer_values = collected_values['customer_values']
        customer_values['company'] = company
        if collected_values['invoice'].move_type in ('out_refund', 'in_invoice'):
            customer_values['account_numbers'] = collected_values.get('partner_bank_values', {}).get('account_numbers')
        self.env['res.partner']._import_retrieve_customer(
            search_plan=self._import_retrieve_customer_search_plan(collected_values),
            company=company,
            customer_values_list=[customer_values],
        )
        if partner := customer_values.get('customer'):
            collected_values['to_write']['partner_id'] = partner.id

    def _import_retrieve_country(self, collected_values):
        customer_values = collected_values['customer_values']
        country_code = customer_values.get('country_code')
        if not country_code:
            return None

        if country_code == 'GB':
            # While the code is gb, the xml_id is uk
            country_code = 'UK'
        return self.env.ref(f'base.{country_code.lower()}', raise_if_not_found=False)

    def _import_retrieve_customer_search_plan(self, collected_values):
        ResPartner = self.env['res.partner']
        return [
            ResPartner._import_retrieve_customer_from_vat,
            ResPartner._import_retrieve_customer_from_eas_endpoint,
            ResPartner._import_retrieve_customer_from_email,
            ResPartner._import_retrieve_customer_from_phone,
            ResPartner._import_retrieve_customer_from_name,
        ]

    def _check_customer_endpoint_match(self, customer, peppol_eas, peppol_endpoint):
        commercial_partner = customer.commercial_partner_id
        return (
            commercial_partner.peppol_eas == peppol_eas
            and (commercial_partner.peppol_endpoint or '').lower() == (peppol_endpoint or '').lower()
        )

    def _check_customer_vat_match(self, customer, vat, collected_values):
        """
        Compare the VAT from an EDI document against a partner's stored VAT:
        - country-specific normalization where needed, which should stay consistent
          with `_get_country_specific_vat_variants`,
        - country prefixes are ignored, as the VAT may be stored with or without one
          (ISO code or VAT-specific prefix, e.g. EL for Greece).
        """
        country = self._import_retrieve_country(collected_values) or customer.country_id
        return self._vat_is_equal(customer.vat, vat, country)

    def _import_check_retrieved_customer(self, collected_values):
        """Check whether the retrieved customer matches the one described in the EDI document."""
        customer_values = collected_values['customer_values']
        logs = collected_values['logs']
        customer = customer_values['customer']
        name = customer_values.get('name')
        vat = customer_values.get('vat')

        sender_eas = customer_values.get('sender_eas')
        sender_endpoint = customer_values.get('sender_endpoint')

        if vat:
            country = self._import_retrieve_country(collected_values)
            if not customer.vat:
                customer.vat, _country_code = self.env['res.partner']._run_vat_checks(country, vat, validation='setnull')
            else:
                country_mismatch = bool(country and customer.country_id and customer.country_id != country)
                if country_mismatch or not self._check_customer_vat_match(customer, vat, collected_values):
                    logs.append(_("Could not retrieve a partner corresponding to '%s' with the same VAT and country. A new partner was created.", name))
                    return False

        if sender_eas and sender_endpoint:
            if not customer.commercial_partner_id.peppol_eas and not customer.commercial_partner_id.peppol_endpoint:
                customer.commercial_partner_id.peppol_eas = sender_eas
                customer.commercial_partner_id.peppol_endpoint = sender_endpoint
            elif not self._check_customer_endpoint_match(customer, sender_eas, sender_endpoint):
                logs.append(_("Could not retrieve a partner corresponding to '%s' with the same endpoint. A new partner was created.", name))
                return False
        return True

    def _import_create_missing_customer(self, collected_values):
        customer_values = collected_values['customer_values']
        customer = customer_values.get('customer')
        name = customer_values.get('name')
        logs = collected_values['logs']

        if not name:
            return

        if customer:
            if self._import_check_retrieved_customer(collected_values):
                return
        else:
            logs.append(_("Could not retrieve a partner corresponding to '%s'. A new partner was created.", name))

        partner_create_values = self._import_prepare_missing_customer_create_values(collected_values)
        customer = self.env['res.partner'].create(partner_create_values)
        customer_values['customer'] = customer
        collected_values['to_write']['partner_id'] = customer.id

    def _import_prepare_missing_customer_create_values(self, collected_values):
        customer_values = collected_values['customer_values']
        partner_create_values = {
            'is_company': True,
        }
        for key in ('phone', 'name', 'email', 'street', 'street2', 'zip', 'city', 'additional_identifiers'):
            if value := customer_values.get(key):
                partner_create_values[key] = value

        country = self._import_retrieve_country(collected_values)
        if country:
            partner_create_values['country_id'] = country.id
        if vat := customer_values.get('vat'):
            partner_create_values['vat'], _country_code = self.env['res.partner']._run_vat_checks(country, vat, validation='setnull')
        return partner_create_values

    def _import_invoice_add_currency(self, collected_values):
        currency_values = collected_values['currency_values']
        logs = collected_values['logs']
        company = collected_values['company']
        currency = company.currency_id
        if currency_code := currency_values['currency_code']:
            currency = currency.with_context(active_test=False).search([('name', '=', currency_code)], limit=1)
            if currency:
                if not currency.active:
                    logs.append(self.env._("The currency '%s' is not active.", currency.name))
            else:
                logs.append(self.env._(
                    "Could not retrieve currency: %s. Did you enable the multicurrency option "
                    "and activate the currency?",
                    currency_code,
                ))

        currency_values['currency'] = currency
        if invoice_date := collected_values['to_write'].get('invoice_date'):
            currency_date = invoice_date
        else:
            currency_date = fields.Date.context_today(self)
        currency_values['rate'] = currency._get_conversion_rate(
            from_currency=company.currency_id,
            to_currency=currency,
            company=company,
            date=currency_date,
        )

        collected_values['to_write']['currency_id'] = currency.id

    def _import_retrieve_partner_bank(self, collected_values):
        company = collected_values['company']
        move_type = collected_values['invoice'].move_type
        if move_type in ('out_refund', 'in_invoice'):
            partner = collected_values.get('customer_values', {}).get('customer')
        elif move_type in ('out_invoice', 'in_refund'):
            partner = company.partner_id
        else:
            return
        if not partner:
            return

        partner_bank_values = collected_values['partner_bank_values']
        account_numbers = partner_bank_values['account_numbers']
        logs = collected_values['logs']
        partner_banks = self.env['res.partner.bank']
        for account_number in account_numbers:
            try:
                partner_banks += self.env['res.partner.bank']._find_or_create_bank_account(
                    account_number=account_number,
                    partner=partner,
                    company=company,
                )
            except UserError as e:
                logs.append(self.env._("The bank account couldn't be fetched: %s", str(e)))

        partner_bank_values['partner_banks'] = partner_banks
        if partner_banks:
            collected_values['to_write']['partner_bank_id'] = partner_banks.sorted(lambda bank: not bank.allow_out_payment)[:1].id

    def _import_retrieve_products_search_plan(self, collected_values):
        ProductProduct = self.env['product.product']
        search_plan = [method[1] for method in sorted(ProductProduct._get_retrieval_product_search_plan())]
        search_plan.append(ProductProduct._import_retrieve_product_from_invoice_predictive)

        return search_plan

    def _import_invoice_retrieve_products(self, collected_values):
        company = collected_values['company']
        lines_collected_values = collected_values['lines_collected_values']
        product_values_list = [
            line_collected_values['product_values']
            for line_collected_values in lines_collected_values
        ]

        self.env['product.product']._import_retrieve_product(
            search_plan=self._import_retrieve_products_search_plan(collected_values),
            company=company,
            product_values_list=product_values_list,
        )

        for line_collected_values in lines_collected_values:
            to_write = line_collected_values['to_write']
            if product := line_collected_values['product_values'].get('product'):
                to_write['product_id'] = product.id
            else:
                to_write['product_id'] = False

    def _import_invoice_retrieve_product_uoms(self, collected_values):
        lines_collected_values = collected_values['lines_collected_values']
        logs = collected_values['logs']
        cache = {}
        for line_collected_values in lines_collected_values:
            product_uom_values = line_collected_values['product_uom_values']
            uom_code = product_uom_values.get('uom_code')
            to_write = line_collected_values['to_write']

            to_write['product_uom_id'] = False
            if uom_code:
                matched_uom_xmlid = {v: k for k, v in UOM_TO_UNECE_CODE.items()}.get(uom_code)
                if matched_uom_xmlid:
                    if matched_uom_xmlid in cache:
                        uom = cache[matched_uom_xmlid]
                    else:
                        uom = cache[matched_uom_xmlid] = self.env.ref(matched_uom_xmlid, raise_if_not_found=False)
                    if uom:
                        product = line_collected_values['product_values'].get('product')
                        product_uom = product.product_tmpl_id.uom_id if product else self.env['uom.uom']
                        if product and not uom._has_common_reference(product_uom):
                            logs.append(_(
                                "The Unit of Measure '%(uom)s' (from unit code '%(code)s') was "
                                "ignored on the line for product '%(product)s' because it is not "
                                "compatible with the product's Unit of Measure '%(product_uom)s'. "
                                "The UoM was left empty.",
                                uom=uom.name,
                                code=uom_code,
                                product=product.display_name,
                                product_uom=product_uom.name,
                            ))
                            product_uom_values['force_empty'] = True
                            continue
                        to_write['product_uom_id'] = uom.id
                        product_uom_values['uom'] = uom

    def _import_invoice_retrieve_accounts(self, collected_values):
        if not self.module_installed('account_accountant'):
            # _predict_specific_account is defined in account_accountant
            return

        accounts_map = {}
        lines_collected_values = collected_values['lines_collected_values']
        for line_collected_values in lines_collected_values:
            account_values = line_collected_values['account_values']
            if predictive := account_values.get('invoice_predictive'):
                account_params = {'move': predictive['invoice'], 'name': predictive['name'], 'partner': predictive['partner']}
                account_key = tuple(account_params.values())
                if account_key not in accounts_map:
                    accounts_map[account_key] = self.env['account.move.line']._predict_specific_account(**account_params)
                account_id = accounts_map.get(account_key)
                if account_id:
                    account_values['account'] = self.env['account.account'].browse(account_id)

    def _import_retrieve_taxes_search_plan(self, collected_values):
        AccountTax = self.env['account.tax']
        return [
            AccountTax._import_retrieve_tax_from_account_default_tax,
            AccountTax._import_retrieve_tax_from_invoice_predictive,
            AccountTax._import_retrieve_tax_from_price_include_exclude,
            AccountTax._import_retrieve_tax_from_fixed_allowance_charge,
        ]

    def _import_invoice_retrieve_taxes(self, collected_values):
        company = collected_values['company']
        logs = collected_values['logs']
        lines_collected_values = collected_values['lines_collected_values']
        tax_values_list = list(collected_values.setdefault('taxes_values', {}))
        for line_collected_values in lines_collected_values:
            if account := line_collected_values['account_values'].get('account'):
                for tax_values in line_collected_values['taxes_values']:
                    tax_values['account'] = account
            tax_values_list += line_collected_values['taxes_values']
        for allowance_charge_value in collected_values['allowances'] + collected_values['charges']:
            if tax_values := allowance_charge_value.get('taxes_values'):
                tax_values_list.append(tax_values)

        if customer := collected_values.get('customer_values', {}).get('customer'):
            fiscal_position = self.env['account.move'].new({
                'company_id': collected_values['company'].id,
                'move_type': collected_values['invoice'].move_type,
                'partner_id': customer.id,
            }).fiscal_position_id
            for tax_values in tax_values_list:
                tax_values['fiscal_position'] = fiscal_position

        self.env['account.tax']._import_retrieve_tax(
            search_plan=self._import_retrieve_taxes_search_plan(collected_values),
            company=company,
            tax_values_list=tax_values_list,
        )

        for tax_values in collected_values['taxes_values']:
            tax_key = tax_values.get('_tax_key')
            if tax_key and (global_tax_values := collected_values['tax_total_values'].get(tax_key)):
                global_tax_values['related_taxes_values'].append(tax_values)

        # Taxes at the document line level.
        currency = collected_values['invoice'].currency_id
        for line_collected_values in lines_collected_values:
            to_write = line_collected_values['to_write']
            tax_ids_commands = to_write['tax_ids'] = [Command.set([])]
            for tax_values in line_collected_values['taxes_values']:
                tax = tax_values.get('tax')
                if not tax and tax_values.get('amount_type') == 'fixed':
                    tax, tax_logs = self._get_or_create_fixed_tax(
                        company,
                        name=tax_values.get('name', ''),
                        amount=tax_values['amount'],
                        type_tax_use=tax_values.get('type_tax_use', 'sale'),
                        line_name=line_collected_values['name'],
                        currency=currency,
                    )
                    logs += tax_logs
                    tax_values['tax'] = tax

                if tax:
                    tax_ids_commands[0][2].append(tax.id)
                else:
                    logs.append(self._get_missing_tax_log_message(
                        tax_values['amount'],
                        line_collected_values['name'],
                    ))

        # Taxes at the document level.
        for tax_values in collected_values.get('taxes_values', []):
            if tax_values.get('tax'):
                continue

            logs.append(self._get_missing_tax_log_message(
                tax_values['amount'],
                tax_values.get('name'),
            ))

    def _import_invoice_get_default_base_line_kwargs(self, collected_values):
        invoice = collected_values['invoice']

        taxes = self.env['account.tax']
        for tax_values in collected_values['taxes_values']:
            if tax := tax_values.get('tax'):
                taxes |= tax

        base_line_kwargs = {
            'sign': invoice.direction_sign,
            'is_refund': invoice.move_type in ('out_refund', 'in_refund'),
            'currency_id': collected_values['currency_values']['currency'],
            'rate': collected_values['currency_values']['rate'],
            'special_mode': 'total_excluded',
            '_create_values': {},
        }
        if partner := collected_values['customer_values'].get('partner'):
            base_line_kwargs['partner_id'] = partner

        return base_line_kwargs

    def _import_invoice_get_allowance_charge_line_kwargs(self, collected_values):
        allowance_charge = collected_values['allowance_charge']
        file_document_sign = collected_values['file_document_sign']
        tax_values = allowance_charge.get('taxes_values')
        multiplier_factor_numeric = allowance_charge['multiplier_factor_numeric']
        amount = allowance_charge['amount']
        reason = allowance_charge['reason']

        charge_indicator = allowance_charge['charge_indicator']
        if charge_indicator.lower() == 'true':
            charge_indicator_sign = 1
        else:
            charge_indicator_sign = -1

        if base_amount := allowance_charge.get('base_amount'):
            price_unit = base_amount * charge_indicator_sign * file_document_sign
            quantity = multiplier_factor_numeric / 100 if multiplier_factor_numeric is not None else 1
        else:
            price_unit = amount * charge_indicator_sign * file_document_sign
            quantity = 1

        base_line_kwargs = {
            **self._import_invoice_get_default_base_line_kwargs(collected_values),
            'quantity': quantity,
            'price_unit': price_unit,
            'tax_ids': tax_values.get('tax') if tax_values else None,
        }
        base_line_kwargs['_create_values']['name'] = reason or (
            self.env._('Charge') if charge_indicator_sign == 1 else self.env._('Discount')
        )
        return base_line_kwargs

    def _import_invoice_line_get_product_base_line_kwargs(self, collected_values):
        to_write = collected_values['to_write']

        taxes = self.env['account.tax']
        for tax_values in collected_values['taxes_values']:
            if tax := tax_values.get('tax'):
                taxes |= tax

        base_line_kwargs = {
            **self._import_invoice_get_default_base_line_kwargs(collected_values),
            'quantity': to_write['quantity'],
            'price_unit': to_write['price_unit'],
            'discount': to_write['discount'],
            'tax_ids': taxes,
        }
        if product := collected_values['product_values'].get('product'):
            base_line_kwargs['product_id'] = product
        if uom := collected_values['product_uom_values'].get('uom'):
            base_line_kwargs['product_uom_id'] = uom
        elif collected_values['product_uom_values'].get('force_empty'):
            # Override the product_uom_id compute so the saved line keeps no UoM.
            base_line_kwargs['_create_values']['product_uom_id'] = False
        if account := collected_values['account_values'].get('account'):
            base_line_kwargs['account_id'] = account

        if name := to_write.get('name'):
            base_line_kwargs['_create_values']['name'] = name
        if vehicle_id := to_write.get('vehicle_id'):
            base_line_kwargs['_create_values']['vehicle_id'] = vehicle_id
        if deferred_start_date := to_write.get('deferred_start_date'):
            base_line_kwargs['_create_values']['deferred_start_date'] = deferred_start_date
        if deferred_end_date := to_write.get('deferred_end_date'):
            base_line_kwargs['_create_values']['deferred_end_date'] = deferred_end_date

        base_line_kwargs['_create_values'] = {
            **base_line_kwargs['_create_values'],
            **self._import_invoice_line_add_optional_fields(collected_values),
        }
        return base_line_kwargs

    def _import_invoice_line_add_optional_fields(self, collected_values):
        return {}

    def _import_invoice_add_base_lines(self, collected_values):
        AccountTax = self.env['account.tax']
        base_lines = collected_values['base_lines'] = []
        company = collected_values['company']
        lines_collected_values = collected_values['lines_collected_values']

        # Allowances / charges lines at document level.
        for allowance_charge in collected_values['charges'] + collected_values['allowances']:
            base_line_kwargs = self._import_invoice_get_allowance_charge_line_kwargs({
                **collected_values,
                'allowance_charge': allowance_charge,
            })
            base_lines.append(AccountTax._prepare_base_line_for_taxes_computation(
                record=None,
                **base_line_kwargs,
            ))

        for line_collected_values in lines_collected_values:
            to_write = line_collected_values['to_write']

            # Extract charges matched with a fixed tax.
            for charge in line_collected_values['charges']:
                attempt_tax_values = charge.get('attempt_tax_values')
                if not attempt_tax_values or not attempt_tax_values.get('tax'):
                    continue

                # Suppose price_unit = 19, quantity = 10, discount = 10%
                # for a total of 190 (before discount) and 171 (after discount).
                # A charge of 25 is already accounted in 190 and we retrieve a fixed tax of 50 / 10 = 5.
                # We need now to extract 25 from 190 as:
                # price_subtotal_before = 171
                # price_subtotal_after = 171 - 50 = 121
                # price_unit = 19 - 5 = 14
                # new_price_subtotal_before_discount = 140
                # discount = (1 - (121 / 140)) * 100 = 13.5714286%
                # That way, 14 * 10 * (1 - 0.135714286) = 121.
                # The fix tax is giving an amount of 50.
                # 121 + 50 = the original 171 we had at the beginning!
                price_subtotal_before = to_write['price_unit'] * to_write['quantity'] * (1.0 - to_write['discount'] / 100.0)
                price_subtotal_after = price_subtotal_before - charge['amount']
                to_write['price_unit'] -= charge['amount'] / to_write['quantity']
                new_price_subtotal_before_discount = to_write['price_unit'] * to_write['quantity']
                to_write['discount'] = (1 - (price_subtotal_after / new_price_subtotal_before_discount)) * 100.0

            # Product line.
            base_line_kwargs = self._import_invoice_line_get_product_base_line_kwargs(line_collected_values)
            base_lines.append(AccountTax._prepare_base_line_for_taxes_computation(
                record=None,
                **base_line_kwargs,
            ))

        AccountTax._add_tax_details_in_base_lines(base_lines, company)
        AccountTax._round_base_lines_tax_details(base_lines, company)

        # Fix 'price_unit' if some price-included taxes are involved.
        for base_line in base_lines:
            if base_line['discount'] != 100:
                for tax_data in base_line['tax_details']['taxes_data']:
                    if tax_data['tax'].price_include:
                        discount = base_line['discount'] / 100
                        raw_tax_amount_currency = tax_data['raw_tax_amount_currency'] / (1 - discount)
                        base_line['price_unit'] += raw_tax_amount_currency / (base_line['quantity'] if base_line['quantity'] else 1)
            else:
                new_base_line = AccountTax._prepare_base_line_for_taxes_computation(record=base_line, discount=0.0, special_mode="total_excluded")
                AccountTax._add_tax_details_in_base_lines([new_base_line], company)
                for tax_data in new_base_line['tax_details']['taxes_data']:
                    if tax_data['tax'].price_include:
                        base_line['price_unit'] += tax_data['raw_tax_amount_currency'] / (base_line['quantity'] if base_line['quantity'] else 1)

        # Remove lines having a zero amount.
        collected_values['base_lines'] = [
            base_line
            for base_line in collected_values['base_lines']
            if (not base_line['currency_id'].is_zero(base_line['tax_details']['total_included_currency']) or base_line.get('discount'))
        ]

    def _import_invoice_write_collected_values(self, collected_values):
        invoice = collected_values['invoice']
        base_lines = collected_values['base_lines']

        to_write = collected_values['to_write']
        invoice_line_ids = to_write['invoice_line_ids'] = []
        for base_line in base_lines:
            create_values = {
                **base_line['_create_values'],
                'quantity': base_line['quantity'],
                'price_unit': base_line['price_unit'],
                'discount': base_line['discount'],
                'tax_ids': [Command.set(base_line['tax_ids'].ids)]
            }
            # If the values were not initialized, we don't want to prevent compute by explicitly putting them empty
            if base_line['product_id']:
                create_values['product_id'] = base_line['product_id'].id
            if base_line['product_uom_id']:
                create_values['product_uom_id'] = base_line['product_uom_id'].id
            if base_line['account_id']:
                create_values['account_id'] = base_line['account_id'].id
            invoice_line_ids.append(Command.create(create_values))

        container = {'records': invoice}
        with (
            invoice._check_balanced(container),
            invoice._disable_discount_precision(),
            invoice._sync_dynamic_lines(container),
        ):
            invoice.write(to_write)

    def _import_invoice_fix_taxes_amounts(self, collected_values):
        AccountTax = self.env['account.tax']
        invoice = collected_values['invoice']
        tax_total_values = collected_values['tax_total_values']
        currency = collected_values['currency_values']['currency']

        tax_to_taxes = {}
        taxes_to_tax_amount_currency = {}
        is_complete = True
        for tax_key, global_tax_values in tax_total_values.items():
            taxes = self.env['account.tax']
            for related_tax_values in global_tax_values['related_taxes_values']:
                tax = related_tax_values.get('tax')
                if tax:
                    taxes |= tax
                else:
                    is_complete = False
                    break

            for tax in taxes:
                tax_to_taxes[tax] = taxes
            taxes_to_tax_amount_currency[taxes] = global_tax_values['tax_amount_currency']

        # If we are too far away from the total retrieved in the xml, don't fix anything: the error is elsewhere.
        collected_values['are_taxes_complete'] = is_complete
        if not is_complete:
            return

        # Fix the base lines.
        def grouping_function(_base_line, tax_data):
            return tax_data and tax_to_taxes.get(tax_data['tax'])

        base_lines, tax_lines = invoice._get_rounded_base_and_tax_lines()
        base_lines_aggregated_values = AccountTax._aggregate_base_lines_tax_details(base_lines, grouping_function)
        values_per_grouping_key = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_values)
        for taxes, values in values_per_grouping_key.items():
            if not taxes:
                continue

            delta_tax_amount_currency = taxes_to_tax_amount_currency[taxes] - values['tax_amount_currency']
            if currency.is_zero(delta_tax_amount_currency):
                continue

            # Keep the computed tax contributions, especially negative allowances.
            # Only the rounding difference with the XML needs to be distributed.
            target_factors = [
                {
                    'factor': tax_data['raw_tax_amount_currency'],
                    'tax_data': tax_data,
                }
                for _base_line, taxes_data in values['base_line_x_taxes_data']
                for tax_data in taxes_data
            ]
            amounts_to_distribute = AccountTax._distribute_delta_amount_smoothly(
                precision_digits=currency.decimal_places,
                delta_amount=delta_tax_amount_currency,
                target_factors=target_factors,
            )
            for target_factor, amount_to_distribute in zip(target_factors, amounts_to_distribute):
                tax_data = target_factor['tax_data']
                tax_data['tax_amount_currency'] += amount_to_distribute

        AccountTax._add_accounting_data_in_base_lines_tax_details(base_lines, invoice.company_id, include_caba_tags=invoice.always_tax_exigible)
        tax_results = AccountTax._prepare_tax_lines(base_lines, invoice.company_id, tax_lines=tax_lines)

        line_ids_commands = []
        for tax_line_vals, grouping_key, to_update in tax_results['tax_lines_to_update']:
            line_ids_commands.append(Command.update(tax_line_vals['record'].id, {
                'amount_currency': to_update['amount_currency'],
                'balance': to_update['balance'],
            }))

        container = {'records': invoice}
        with (
            invoice._check_balanced(container),
            invoice._disable_discount_precision(),
            invoice._sync_dynamic_lines(container),
        ):
            invoice.line_ids = line_ids_commands

    def _import_invoice_post_processing(self, collected_values):
        # During the import, fill 'ubl_cii_xml_file' to be retrieved later if necessary.
        invoice = collected_values['invoice']
        if collected_values['file_data']['attachment'] and invoice.is_purchase_document(include_receipts=True):
            collected_values['file_data']['attachment'].write({
                'res_field': 'ubl_cii_xml_file',
                'res_model': invoice._name,
                'res_id': invoice.id,
            })

        if originator_pdf := collected_values['file_data'].get('originator_pdf'):
            invoice._message_set_main_attachment_id(originator_pdf)

        # Collect the embedded documents.
        invoice = collected_values['invoice']
        source_attachment = collected_values['file_data']['attachment'] or self.env['ir.attachment']
        attachments = source_attachment + self._generate_pdf_attachment(invoice, collected_values['tree'])

        # Chatter.
        body = Markup("<strong>%s</strong>") % self.env._(
            "Format used to import the invoice: %s",
            self.env['ir.model']._get(self._name).name,
        )
        if logs := dict.fromkeys(collected_values['logs']):
            body += Markup("<ul>%s</ul>") % Markup().join(Markup("<li>%s</li>") % l for l in logs)
        invoice.with_context(no_new_invoice=True).message_post(body=body, attachment_ids=attachments.ids)

    def _generate_pdf_attachment(self, invoice, tree):
        """ ATTEMPTS to create a PDF attachment when the XML file doesn't provide one."""
        IrConfigParam = self.env['ir.config_parameter'].sudo()
        disable_pdf_in_xml = IrConfigParam.get_bool("account_edi_ubl_cii.disable_pdf_in_xml")
        additional_docs = self._import_attachments(invoice, tree)
        if (
            additional_docs or
            invoice.message_main_attachment_id or
            not invoice.is_purchase_document() or
            disable_pdf_in_xml
        ):
            return additional_docs
        try:
            invoices_by_odoo_xmlid = 'account_edi_ubl_cii.action_report_account_invoices_generated_by_odoo'
            if not self.env.ref(invoices_by_odoo_xmlid, raise_if_not_found=False):
                _logger.warning("Missing template while generating substitute PDF attachment for invoice %s", invoice.id)
                return additional_docs
            report_xmlid = invoices_by_odoo_xmlid

            pdf_raw, pdf_extension = self.env['ir.actions.report'] \
                        ._render_qweb_pdf(report_xmlid, res_ids=[invoice.id])

            if pdf_extension != 'pdf':
                return additional_docs

            if not self.env.ref('account_edi_ubl_cii.layout_invoices_generated_by_odoo', raise_if_not_found=False):
                # TODO: Remove in master
                # add a watermark to the generated pdf
                with io.BytesIO(pdf_raw) as pdf_stream:
                    new_pdf_stream = pdf.add_banner(pdf_stream, _('Generated by Odoo'), logo=False)
                    pdf_raw = new_pdf_stream.getvalue()
                    new_pdf_stream.close()

            invoice_name = invoice.display_name.replace(_('Draft'), '')
            pdf_filename = _('%(invoice_name)s - Generated by Odoo', invoice_name=invoice_name)

            attachment = self.env['ir.attachment'].create({
                'name': pdf_filename + '.pdf',
                'res_id': invoice.id,
                'res_model': 'account.move',
                'raw': pdf_raw,
                'type': 'binary',
                'mimetype': 'application/pdf',
            })
            invoice._message_set_main_attachment_id(attachment, force=True, filter_xml=False)
            return attachment
        except Exception:  # noqa: BLE001
            _logger.exception("Error while generating substitute PDF attachment for invoice %s", invoice.id)
        return additional_docs
