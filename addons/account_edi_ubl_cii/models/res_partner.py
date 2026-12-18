# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import models, fields, api
from odoo.exceptions import UserError, ValidationError
from odoo.tools.partner_identifiers import validation_error_message

from odoo.addons.account.models.res_company import PEPPOL_DEFAULT_COUNTRIES
from odoo.addons.account_edi_ubl_cii.tools.partner_identifiers import (
    CORNER_CASE_IDENTIFIERS_METADATA,
    DEPRECATED_ELECTRONIC_ADDRESS_SCHEMES_CODELIST,
    ELECTRONIC_ADDRESS_SCHEMES,
    ELECTRONIC_ADDRESS_SCHEMES_CODELIST,
    ELECTRONIC_ADDRESS_SCHEME_INVALID_CHARS_RE,
)


class ResPartner(models.Model):
    _inherit = 'res.partner'

    invoice_edi_format = fields.Selection(
        selection_add=[
            ('facturx', "France (FacturX)"),
            ('ubl_bis3', "EU Standard (Peppol Bis 3.0)"),
            ('zugferd', "Germany (ZUGFeRD)"),
            ('xrechnung', "Germany (XRechnung)"),
            ('nlcius', "Netherlands (NLCIUS)"),
            ('ubl_a_nz', "Australia (BIS Billing 3.0 A-NZ)"),
            ('ubl_sg', "Singapore (BIS Billing 3.0 SG)"),
        ],
    )
    is_ubl_format = fields.Boolean(compute='_compute_is_ubl_format')
    routing_identifier = fields.Char(
        string="EDI Routing Address",
        compute='_compute_routing_identifier',
        store=True,
        readonly=False,
        tracking=True,
    )
    routing_identifier_override = fields.Char(
        string="Peppol Endpoint Override",
        help="Manually override the routing scheme and endpoint.",
        tracking=True,
    )

    @api.depends_context('company')
    @api.depends('invoice_edi_format')
    def _compute_is_ubl_format(self):
        for partner in self:
            partner.is_ubl_format = partner.invoice_edi_format in self._get_ubl_cii_formats()

    @api.depends('vat', 'additional_identifiers', 'country_id', 'routing_identifier_override')
    def _compute_routing_identifier(self):
        for partner in self:
            if override := partner.routing_identifier_override:
                scheme, endpoint = partner._split_routing_identifier(override, raise_error=False)
                partner.routing_identifier = f'{scheme}:{endpoint}' if scheme and endpoint else False
            elif partner.vat or partner.additional_identifiers:
                identifier_vals = partner._get_preferred_routing_identifier_vals(force_recompute=True)
                scheme, value = identifier_vals.get('scheme'), identifier_vals.get('value')
                partner.routing_identifier = f'{scheme}:{value}' if scheme and value else False
            else:
                partner.routing_identifier = False

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._clean_routing_identifier(vals)
        return super().create(vals_list)

    def write(self, vals):
        self._clean_routing_identifier(vals)
        return super().write(vals)

    @api.model
    def _get_routing_schemes(self):
        """Return a mapping of known EAS scheme codes to their translated labels."""
        return {
            code: self.env._(label)  # pylint: disable=gettext-variable
            for code, label in ELECTRONIC_ADDRESS_SCHEMES.items()
        }

    @api.model
    def _get_allowed_routing_schemes(self):
        """Return non-deprecated EAS schemes allowed for routing identifiers."""
        return {
            code: label
            for code, label in self._get_routing_schemes().items()
            if code not in DEPRECATED_ELECTRONIC_ADDRESS_SCHEMES_CODELIST
        }

    def _get_routing_scheme_endpoint(self):
        """Return `(scheme, endpoint)` extracted from `routing_identifier`, or `(False, False)`."""
        self.ensure_one()
        scheme, _sep, endpoint = (self.routing_identifier or '').partition(':')
        return (scheme, endpoint) if scheme and endpoint else (False, False)

    def _get_routing_scheme(self):
        """Return the EAS scheme code extracted from `routing_identifier`, or `False`."""
        return self._get_routing_scheme_endpoint()[0]

    def _split_routing_identifier(self, identifier, raise_error=True):
        if not identifier:
            return False, False
        scheme, _separator, endpoint = identifier.partition(':')
        allowed_schemes = self._get_allowed_routing_schemes()
        error_message = None
        if not scheme or not endpoint:
            error_message = self.env._("Routing identifier should be in the format 'SCHEME:ENDPOINT'.")
        elif scheme not in allowed_schemes:
            error_message = self.env._("Unsupported Routing Scheme '%s'. Please enter a valid EAS code.", scheme)
        if error_message:
            if raise_error:
                raise UserError(error_message)
            return False, False

        return scheme, endpoint

    def _get_all_identifiers_metadata(self):
        # EXTENDS 'base' - add corner case metadata
        metadata = super()._get_all_identifiers_metadata()
        return {**metadata, **CORNER_CASE_IDENTIFIERS_METADATA}

    def _clean_routing_identifier(self, vals):
        """ Pre-create/write on a `vals` dict:
        - normalize
        - reject malformed values (raises ValidationError / UserError)
        Mutates `vals` in place.
        """
        for field in ('routing_identifier', 'routing_identifier_override'):
            if value := vals.get(field):
                scheme, endpoint = self._split_routing_identifier(value, raise_error=True)
                result = self._validate_identifier_by_scheme(scheme, endpoint, validation='error')
                vals[field] = f"{scheme}:{result['value']}"

    def _validate_identifier_by_scheme(self, scheme, value, validation=False):
        # EXTENDS 'base' - add basic Peppol validation for EAS schemes
        validation_vals = super()._validate_identifier_by_scheme(scheme, value, validation=validation)
        if validation_vals['value'] and scheme in ELECTRONIC_ADDRESS_SCHEMES_CODELIST:
            value = ELECTRONIC_ADDRESS_SCHEME_INVALID_CHARS_RE.sub('', validation_vals['value'])
            validation_vals['value'] = value
            if ELECTRONIC_ADDRESS_SCHEME_INVALID_CHARS_RE.search(value) or not 1 <= len(value) <= 50:
                if validation == 'error':
                    identifier_label = self.env['res.partner']._get_identifier_label(validation_vals['key'])
                    raise ValidationError(validation_error_message(self.env, identifier_label, validation_vals['value'], example=validation_vals['example']))
                if validation == 'setnull':
                    validation_vals['value'] = None
                validation_vals['valid'] = False
        return validation_vals

    def _get_all_identifiers(self, enrich=False):
        # EXTENDS 'account'
        all_identifiers = super()._get_all_identifiers(enrich)
        scheme, endpoint = self._get_routing_scheme_endpoint()
        metadata = scheme and endpoint and self._get_all_identifiers_metadata_by_scheme().get(scheme)
        if enrich and metadata and metadata['key'] not in all_identifiers:
            all_identifiers[metadata['key']] = endpoint
        return all_identifiers

    def _get_preferred_routing_identifier_vals(self, force_recompute=False):
        """Returns a dict {'scheme': scheme, 'value': value, ...metadata} of the preferred identifier for the given partner.
        - When `partner.routing_identifier` is set, return it.
        - Otherwise picks the lowest-sequence identifier carrying an ISO scheme from `_get_all_identifiers(enrich=True)`.
        - Returns empty dict when nothing routable is available.
        """
        self.ensure_one()
        partner = self.commercial_partner_id or self  # if it's a new record, the commercial can be empty
        scheme, endpoint = partner._get_routing_scheme_endpoint()
        if not force_recompute and scheme and endpoint and scheme in self._get_all_identifiers_metadata_by_scheme():
            return {'scheme': scheme, 'value': endpoint}
        registrable_schemes = self._get_allowed_routing_schemes()
        identifier_vals = self._pick_preferred_identifier(
            partner._get_all_identifiers(enrich=True),
            filter_func=lambda k, v, m: m.get('scheme') in registrable_schemes and v,
            sort_key=lambda k, v, m: (m.get('sequence', 100), k),
        )
        return identifier_vals or {}

    @api.model
    def _get_ubl_cii_formats(self):
        return list(self._get_ubl_cii_formats_info().keys())

    @api.model
    def _get_ubl_cii_formats_info(self):
        return {
            'ubl_bis3': {
                'countries': list(PEPPOL_DEFAULT_COUNTRIES),
                'on_peppol': True,
                'sequence': 200,
                'embed_attachments': True,
            },
            'xrechnung': {'countries': ['DE'], 'sequence': 200, 'on_peppol': True},
            'ubl_a_nz': {'countries': ['NZ', 'AU'], 'on_peppol': False},  # Not yet available through Odoo's Access Point, although it's a Peppol valid format
            'nlcius': {'countries': ['NL'], 'on_peppol': True},
            'ubl_sg': {'countries': ['SG'], 'on_peppol': False},  # Same.
            'facturx': {'countries': ['FR'], 'on_peppol': False},
            'zugferd': {'countries': ['DE'], 'on_peppol': False},
        }

    @api.model
    def _get_ubl_cii_formats_by_country(self):
        formats_info = self._get_ubl_cii_formats_info()
        countries = {country for format_val in formats_info.values() for country in (format_val.get('countries') or [])}
        return {
            country_code: [
                format_key
                for format_key, format_val in formats_info.items() if country_code in (format_val.get('countries') or [])
            ]
            for country_code in countries
        }

    def _get_suggested_ubl_cii_edi_format(self):
        self.ensure_one()
        format_mapping = self._get_ubl_cii_formats_by_country()
        country_code = self.commercial_partner_id._deduce_country_code()
        if country_code in format_mapping:
            formats_by_country = format_mapping[country_code]
            # return the format with the smallest sequence
            if len(formats_by_country) == 1:
                return formats_by_country[0]
            # Prefer xrechnung when the partner has a Leitweg-ID (B2G in Germany).
            if 'DE_LTW' in self.commercial_partner_id._get_all_identifiers(enrich=True):
                return 'xrechnung'
            formats_info = self._get_ubl_cii_formats_info()
            return min(formats_by_country, key=lambda e: formats_info[e].get('sequence', 100))  # we use a sequence of 100 by default
        return False

    def _get_ubl_cii_edi_format(self):
        self.ensure_one()
        return self.invoice_edi_format or self._get_suggested_ubl_cii_edi_format()

    def _get_suggested_peppol_edi_format(self):
        self.ensure_one()
        suggested_format = self.commercial_partner_id._get_suggested_ubl_cii_edi_format()
        return suggested_format if suggested_format in self.env['res.partner']._get_peppol_formats() else 'ubl_bis3'

    def _get_peppol_edi_format(self):
        self.ensure_one()
        return self.invoice_edi_format or self._get_suggested_peppol_edi_format()

    @api.model
    def _get_peppol_formats(self):
        formats_info = self._get_ubl_cii_formats_info()
        return [format_key for format_key, format_vals in formats_info.items() if format_vals.get('on_peppol')]

    @api.model
    def _get_edi_builder(self, invoice_edi_format):
        if invoice_edi_format == 'xrechnung':
            return self.env['account.edi.xml.ubl_de']
        # Same template for the two formats (France and Germany)
        if invoice_edi_format in ('facturx', 'zugferd'):
            return self.env['account.edi.xml.cii']
        if invoice_edi_format == 'ubl_a_nz':
            return self.env['account.edi.xml.ubl_a_nz']
        if invoice_edi_format == 'nlcius':
            return self.env['account.edi.xml.ubl_nl']
        if invoice_edi_format == 'ubl_bis3':
            return self.env['account.edi.xml.ubl_bis3']
        if invoice_edi_format == 'ubl_sg':
            return self.env['account.edi.xml.ubl_sg']

    @api.model
    def _import_retrieve_customer_from_routing_identifier(self, customer_values):
        routing_scheme = customer_values.get('routing_scheme')
        routing_endpoint = customer_values.get('routing_endpoint')
        if not routing_scheme or not routing_endpoint:
            return

        return {
            'criteria': [{
                'domain': [('routing_identifier', '=', f'{routing_scheme}:{routing_endpoint}')],
            }],
        }
