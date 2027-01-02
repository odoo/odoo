import logging
import requests
from hashlib import md5
from urllib import parse

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools.business_data import split_vat
from odoo.tools.sql import SQL, table_columns

from odoo.addons.l10n_dk.tools.demo_utils import handle_demo

APPLICATION_RESPONSE_CUSTOMISATION_ID = "busdox-docid-qns::urn:oasis:names:specification:ubl:schema:xsd:ApplicationResponse-2::ApplicationResponse##OIOUBL-2.1::2.1"
TIMEOUT = 10
_logger = logging.getLogger(__name__)


class ResPartner(models.Model):
    _inherit = 'res.partner'

    invoice_sending_method = fields.Selection(
        selection_add=[('nemhandel', 'By Nemhandel')],
    )
    invoice_edi_format = fields.Selection(selection_add=[('oioubl_21', "OIOUBL 2.1")])
    nemhandel_verification_state = fields.Selection(
        selection=[
            ('not_verified', 'Not verified yet'),
            ('not_valid', 'Not on Nemhandel'),  # Is not on Nemhandel
            ('valid', 'Valid'),
        ],
        string='Nemhandel endpoint verification',
        company_dependent=True,
    )

    nemhandel_identifier_type = fields.Selection(
        string='Nemhandel Endpoint Type',
        help='Unique identifier used by OIOUBL and Nemhandel',
        compute="_compute_nemhandel_identifier_type", store=True, readonly=False,
        init_storage='_init_column_nemhandel_identifier',
        tracking=True,
        selection=[
            ('0088', "EAN/GLN"),
            ('0184', "CVR"),
            ('9918', "IBAN"),
            ('0198', "SE"),
        ],
    )
    nemhandel_identifier_value = fields.Char(
        string='Nemhandel Endpoint',
        help='Code used to identify the Endpoint on Nemhandel',
        compute="_compute_nemhandel_identifier_value", store=True, readonly=False,
        init_storage='_init_column_nemhandel_identifier',
        tracking=True,
    )
    nemhandel_supported_documents = fields.Json('Supported Nemhandel Documents')
    nemhandel_response_support = fields.Boolean('Nemhandel Response Service', compute='_compute_nemhandel_response_support')

    is_using_nemhandel = fields.Boolean(compute='_compute_is_using_nemhandel')

    def _init_column_nemhandel_identifier(self):
        columns = table_columns(self.env.cr, 'res_partner')
        if 'nemhandel_identifier_type' not in columns or 'nemhandel_identifier_value' not in columns:
            return
        country_dk = self.env.ref('base.dk').id
        self.env.execute_query(SQL("""
            UPDATE res_partner p
            SET nemhandel_identifier_type = '0184',
                nemhandel_identifier_value = (p.additional_identifiers->>'DK_CVR')::text
            WHERE (p.vat ILIKE 'DK%%' OR p.country_id = %s)
                AND p.nemhandel_identifier_value IS NULL
        """, country_dk))

    # -------------------------------------------------------------------------
    # COMPUTE METHODS
    # -------------------------------------------------------------------------

    @api.depends('country_code', 'vat')
    def _compute_nemhandel_identifier_type(self):
        for partner in self:
            partner.nemhandel_identifier_type = partner.nemhandel_identifier_type
            country_code = partner._deduce_country_code()
            if country_code == 'DK' and not partner.nemhandel_identifier_type:
                partner.nemhandel_identifier_type = '0184'
            elif country_code != 'DK':
                partner.nemhandel_identifier_type = False

    @api.depends('country_code', 'vat', 'additional_identifiers', 'nemhandel_identifier_type')
    def _compute_nemhandel_identifier_value(self):
        for partner in self:
            if partner.nemhandel_identifier_value != partner._origin.nemhandel_identifier_value:
                # value changed, don't override it
                partner.nemhandel_identifier_value = partner.nemhandel_identifier_value
                continue
            country_code = partner._deduce_country_code()
            cvr = partner._get_additional_identifier('DK_CVR')
            if country_code == 'DK' and partner.nemhandel_identifier_type == '0184':
                vat_country, vat_number = split_vat(cvr or '')
                partner.nemhandel_identifier_value = vat_number if vat_country == 'DK' else cvr
            elif country_code == 'DK':
                partner.nemhandel_identifier_value = partner.nemhandel_identifier_value
            else:
                partner.nemhandel_identifier_value = ''

    @api.depends('nemhandel_supported_documents', 'nemhandel_verification_state')
    def _compute_nemhandel_response_support(self):
        for partner in self:
            partner.nemhandel_response_support = (
                partner.nemhandel_verification_state == 'valid'
                and partner.nemhandel_supported_documents
                and APPLICATION_RESPONSE_CUSTOMISATION_ID in partner.nemhandel_supported_documents
            )

    @api.depends_context('allowed_company_ids')
    @api.depends('invoice_edi_format')
    def _compute_is_using_nemhandel(self):
        nemhandel_user = self.env.company.sudo().nemhandel_edi_user
        for partner in self:
            partner.is_using_nemhandel = nemhandel_user and partner.invoice_edi_format == 'oioubl_21'

    # -------------------------------------------------------------------------
    # CONSTRAINT
    # -------------------------------------------------------------------------

    @api.constrains('invoice_edi_format', 'invoice_sending_method')
    def _check_nemhandel_send_oioubl(self):
        if self.filtered(lambda partner: partner.invoice_edi_format != 'oioubl_21' and partner.invoice_sending_method == 'nemhandel'):
            raise ValidationError(_('On Nemhandel, only OIOUBL 2.1 is supported.'))

    # -------------------------------------------------------------------------
    # OVERRIDE AND HELPERS
    # -------------------------------------------------------------------------

    def _get_edi_builder(self, invoice_edi_format):
        # EXTENDS 'account_edi_ubl_cii'
        if invoice_edi_format == 'oioubl_21':
            return self.env['account.edi.xml.oioubl_21']
        return super()._get_edi_builder(invoice_edi_format)

    def _get_ubl_cii_formats_info(self):
        # EXTENDS 'account_edi_ubl_cii'
        formats_info = super()._get_ubl_cii_formats_info()
        formats_info['oioubl_21'] = {'countries': ['DK'], 'on_peppol': False}
        return formats_info

    def _get_suggested_invoice_edi_format(self):
        # EXTENDS 'account'
        if self.country_code == 'DK':
            return 'oioubl_21'
        return super()._get_suggested_invoice_edi_format()

    @api.model
    def _get_nemhandel_participant_info(self, edi_identification):
        hash_participant = md5(edi_identification.lower().encode()).hexdigest()
        endpoint_participant = parse.quote_plus(f"iso6523-actorid-upis::{edi_identification}")
        nemhandel_user = self.env.company.sudo().nemhandel_edi_user
        if not nemhandel_user:  # to avoid unnecessary requests; i.e. in tests
            return None
        edi_mode = nemhandel_user and nemhandel_user.edi_mode or self.env['ir.config_parameter'].sudo().get_str('l10n_dk.edi.mode')
        sml_zone = 'edel.sml-demo' if edi_mode == 'test' else 'edel.sml'
        smp_url = f"http://B-{hash_participant}.iso6523-actorid-upis.{sml_zone}.dataudveksling.dk/{endpoint_participant}"
        try:
            response = requests.get(smp_url, timeout=TIMEOUT)
            response.raise_for_status()
        except requests.exceptions.RequestException as e:
            _logger.info(e)
            return None
        return response.content

    @api.model
    def _nemhandel_lookup_participant(self, edi_identification):
        """NAPTR DNS nemhandel participant lookup through Odoo's Nemhandel proxy"""
        if (edi_mode := self.env.company._get_nemhandel_edi_mode()) == 'demo':
            return

        sml_zone = f"edel.sml{'-demo' if edi_mode == 'test' else ''}.dataudveksling.dk"
        origin = self.env['account_edi_proxy_client.user']._get_proxy_urls()['nemhandel'][edi_mode]
        query = parse.urlencode({'peppol_identifier': edi_identification.lower(), 'zone': sml_zone})
        endpoint = f'{origin}/api/peppol/1/lookup?{query}'

        try:
            response = requests.get(endpoint, timeout=TIMEOUT)
        except requests.exceptions.RequestException as e:
            _logger.debug("failed to query nemhandel participant %s: %s", edi_identification, e)
            return

        if not response.ok:
            _logger.info('unsuccessful response %s when querying nemhandel participant %s', response.status_code, edi_identification)
            return

        try:
            decoded_response = response.json()
        except ValueError:
            _logger.error('invalid JSON response %s when querying nemhandel participant %s', response.status_code, edi_identification)
            return

        if error := decoded_response.get('error'):
            if error.get('code') != 'NOT_FOUND':
                _logger.error('error when querying nemhandel participant %s: %s', edi_identification, error.get('message', 'unknown error'))
            return

        return decoded_response.get('result')

    @api.model
    def _check_nemhandel_participant_exists(self, participant_info, edi_identification):
        service_href = ''
        if isinstance(participant_info, dict):
            participant_identifier = participant_info.get('identifier', '')
            if services := participant_info.get('services', []):
                service_href = services[0].get('href', '')
        else:
            # DEPRECATED: we now use Odoo peppol API to fetch participant info and get a json response
            # keeping this branch for compatibility
            participant_identifier = participant_info.findtext('{*}ParticipantIdentifier') or ''
            service_metadata = participant_info.find('.//{*}ServiceMetadataReference')
            if service_metadata is not None:
                service_href = service_metadata.attrib.get('href', '')

        nemhandel_user = self.env.company.sudo().nemhandel_edi_user
        edi_mode = nemhandel_user and nemhandel_user.edi_mode or self.env['ir.config_parameter'].sudo().get_str('l10n_dk.edi.mode')
        smp_nemhandel_url = 'smp-demo.nemhandel.dk' if edi_mode == 'test' else 'smp.nemhandel.dk'

        return edi_identification.lower() == participant_identifier.lower() and parse.urlsplit(service_href).netloc == smp_nemhandel_url

    def _update_nemhandel_state_per_company(self, vals=None):
        partners = self.env['res.partner']
        if vals is None:
            partners = self.filtered(lambda p: all([p.nemhandel_identifier_type, p.nemhandel_identifier_value, p.is_using_nemhandel]))
        elif {'nemhandel_identifier_type', 'nemhandel_identifier_value', 'is_using_nemhandel'}.intersection(vals.keys()):
            partners = self.filtered(lambda p: p.is_using_nemhandel)

        all_companies = None
        for partner in partners.sudo():
            if partner.company_id:
                partner.button_nemhandel_check_partner_endpoint(company=partner.company_id)
                continue

            if all_companies is None:
                all_companies = self.env['res.company'].sudo().search([])

            for company in all_companies:
                partner.button_nemhandel_check_partner_endpoint(company=company)

    # -------------------------------------------------------------------------
    # LOW-LEVEL METHODS
    # -------------------------------------------------------------------------

    def write(self, vals):
        res = super().write(vals)
        self._update_nemhandel_state_per_company(vals=vals)
        return res

    @api.model_create_multi
    def create(self, vals_list):
        res = super().create(vals_list)
        if res:
            res._update_nemhandel_state_per_company()
        return res

    # -------------------------------------------------------------------------
    # ACTIONS
    # -------------------------------------------------------------------------

    @handle_demo
    def button_nemhandel_check_partner_endpoint(self, company=None):
        """ A basic check for whether a participant is reachable at the given identifier_type and identifier_value"""
        self.ensure_one()
        if not company:
            company = self.env.company

        self_partner = self.with_company(company)
        old_value = self_partner.nemhandel_verification_state
        new_value = self_partner._get_nemhandel_verification_state(self_partner.invoice_edi_format)
        # Sending runs this check, also for users who may not edit contacts
        vals = {}
        if old_value != new_value:
            vals['nemhandel_verification_state'] = new_value
        if new_value == 'valid' and not self_partner.invoice_sending_method:
            vals['invoice_sending_method'] = 'nemhandel'
        if vals:
            self_partner.sudo().write(vals)

        if old_value != new_value:
            self._track_add(
                initial_values={self.id: {'nemhandel_verification_state': old_value}},
                end_values={self.id: {'nemhandel_verification_state': new_value}},
            )

        return False

    @handle_demo
    def _get_nemhandel_verification_state(self, invoice_edi_format):
        self.ensure_one()
        if not self.nemhandel_identifier_type or not self.nemhandel_identifier_value or invoice_edi_format != 'oioubl_21':
            return 'not_verified'

        edi_identification = f"{self.nemhandel_identifier_type}:{self.nemhandel_identifier_value}".lower()
        participant_info = self._nemhandel_lookup_participant(edi_identification)
        if participant_info is None:
            return 'not_valid'

        if self._check_nemhandel_participant_exists(participant_info, edi_identification):
            supported_documents = [service['document_id'] for service in participant_info.get('services', []) if service.get('document_id')]
            if set(supported_documents) != set(self.nemhandel_supported_documents or []):
                self.sudo().nemhandel_supported_documents = supported_documents
            return 'valid'
        return 'not_valid'
