"""
Common ZATCA EDI functionality shared between Account and POS modules.

The document itself is built by ZATCA_UBL (see tools/ubl_format.py). This mixin holds the helpers of the
builders: the tax categories, the hash of the document and the name of its file.
"""
import re
from base64 import b64encode
from hashlib import sha256

from lxml import etree

from odoo import fields, models
from odoo.tools.misc import file_path

# ZATCA Tax Classification Constants
TAX_EXEMPTION_CODES = ['VATEX-SA-29', 'VATEX-SA-29-7', 'VATEX-SA-30']
TAX_ZERO_RATE_CODES = ['VATEX-SA-32', 'VATEX-SA-33', 'VATEX-SA-34-1', 'VATEX-SA-34-2', 'VATEX-SA-34-3', 'VATEX-SA-34-4', 'VATEX-SA-34-5', 'VATEX-SA-35', 'VATEX-SA-36', 'VATEX-SA-EDU', 'VATEX-SA-HEA']


class ZatcaUblMixin(models.AbstractModel):
    """
    Common mixin for ZATCA EDI implementations.

    This provides the helpers of the builders of the ZATCA-compliant UBL 2.1 XML documents,
    for both regular invoices (account.move) and POS orders (pos.order).
    """

    _name = 'zatca.ubl.mixin'
    _description = 'ZATCA UBL Mixin'

    # -------------------------------------------------------------------------
    # Tax Category and Exemption
    # -------------------------------------------------------------------------

    def _get_tax_category_code(self, customer, supplier, tax):
        """
        Get ZATCA tax category code based on tax configuration.

        ZATCA Tax Categories:
        - S: Standard rated
        - E: Exempted (VATEX-SA-29, 29-7, 30)
        - Z: Zero rated with VAT (VATEX-SA-32 through 36, EDU, HEA)
        - O: Not subject to VAT

        :param customer: res.partner - Customer/buyer
        :param supplier: res.partner - Supplier/seller
        :param tax: account.tax - Tax record
        :return: str - Tax category code
        """
        if supplier.country_id.code == 'SA':
            if tax and tax.amount != 0:
                return 'S'
            if tax and tax.ubl_cii_tax_exemption_reason_code in TAX_EXEMPTION_CODES:
                return 'E'
            if tax and tax.ubl_cii_tax_exemption_reason_code in TAX_ZERO_RATE_CODES:
                return 'Z'

            return 'O'
        return super()._get_tax_category_code(customer, supplier, tax)

    def _get_tax_exemption_reason(self, customer, supplier, tax):
        """
        Get tax exemption reason code and description for ZATCA.

        :param customer: res.partner - Customer/buyer
        :param supplier: res.partner - Supplier/seller
        :param tax: account.tax - Tax record
        :return: dict - Contains tax_exemption_reason_code and tax_exemption_reason
        """
        if supplier.country_id.code != 'SA':
            return super()._get_tax_exemption_reason(customer, supplier, tax)

        if tax and tax.amount == 0:
            exemption_reason_by_code = dict(tax._fields["ubl_cii_tax_exemption_reason_code"]._description_selection(self.env))
            code = tax.ubl_cii_tax_exemption_reason_code or "VATEX-SA-OOS"
            exemption_reason = exemption_reason_by_code[code].split(code)[1].lstrip() if code else "Not subject to VAT"

            if code == "VATEX-SA-OOS" and (tax_exemption_reason := tax.ubl_cii_tax_exemption_reason):
                # In case of VATEX-SA-OOS we allow the user to use his own defined exemption reason
                exemption_reason = tax_exemption_reason

            return {
                'tax_exemption_reason_code': code,
                'tax_exemption_reason': exemption_reason,
            }

        return {
            'tax_exemption_reason_code': None,
            'tax_exemption_reason': None,
        }

    # -------------------------------------------------------------------------
    # XML Hash Generation
    # -------------------------------------------------------------------------

    def _l10n_sa_get_namespaces(self):
        """
        Namespaces used in the final UBL declaration, required to canonalize the finalized XML document of the Invoice
        """
        return {
            'cac': 'urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2',
            'cbc': 'urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2',
            'ext': 'urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2',
            'sig': 'urn:oasis:names:specification:ubl:schema:xsd:CommonSignatureComponents-2',
            'sac': 'urn:oasis:names:specification:ubl:schema:xsd:SignatureAggregateComponents-2',
            'sbc': 'urn:oasis:names:specification:ubl:schema:xsd:SignatureBasicComponents-2',
            'ds': 'http://www.w3.org/2000/09/xmldsig#',
            'xades': 'http://uri.etsi.org/01903/v1.3.2#',
        }

    def _l10n_sa_generate_invoice_xml_sha(self, xml_content):
        """
        Generate SHA256 hash of transformed and canonicalized invoice XML.

        Process:
        1. Parse XML content
        2. Transform using XSLT to remove signatures
        3. Canonicalize using c14n method
        4. Hash using SHA256

        :param xml_content: bytes or str - XML content
        :return: hashlib.sha256 object
        """
        def _canonicalize_xml(content):
            """Canonicalize XML using c14n method."""
            return etree.tostring(
                content,
                method="c14n",
                exclusive=False,
                with_comments=False,
                inclusive_ns_prefixes=self._l10n_sa_get_namespaces(),
            )

        def _transform_and_canonicalize_xml(content):
            """Transform XML to remove signatures then canonicalize."""
            invoice_xsl = etree.parse(file_path('l10n_sa_edi/data/pre-hash_invoice.xsl'))
            transform = etree.XSLT(invoice_xsl)
            return _canonicalize_xml(transform(content))

        root = etree.fromstring(xml_content)
        transformed_xml = _transform_and_canonicalize_xml(root)
        return sha256(transformed_xml)

    def _l10n_sa_generate_invoice_xml_hash(self, xml_content, mode='hexdigest'):
        """
        Generate the b64 encoded sha256 hash of a given xml string:
            - First: Transform the xml content using a pre-hash_invoice.xsl file
            - Second: Canonicalize the transformed xml content using the c14n method
            - Third: hash the canonicalized content using the sha256 algorithm then encode it into b64 format
        """
        xml_sha = self._l10n_sa_generate_invoice_xml_sha(xml_content)
        if mode == 'hexdigest':
            xml_hash = xml_sha.hexdigest().encode()
        elif mode == 'digest':
            xml_hash = xml_sha.digest()
        return b64encode(xml_hash)

    # -------------------------------------------------------------------------
    # Common Filename Generation
    # -------------------------------------------------------------------------

    def _export_invoice_filename(self, record):
        """
            Generate the name of the invoice XML file according to ZATCA business rules:
            Seller Vat Number (BT-31), Date (BT-2), Time (KSA-25), Invoice Number (BT-1)
        """
        vat = record.company_id.partner_id.commercial_partner_id.vat
        record_number = re.sub(r'[^a-zA-Z0-9 -]+', '-', record.name)
        record_date = fields.Datetime.context_timestamp(self.with_context(tz='Asia/Riyadh'), record.l10n_sa_confirmation_datetime)
        file_name = f"{vat}_{record_date.strftime('%Y%m%dT%H%M%S')}_{record_number}"
        file_format = self.env.context.get('l10n_sa_file_format', 'xml')
        if file_format:
            file_name = f'{file_name}.{file_format}'
        return file_name
