import base64
import datetime
import hashlib
import uuid
from unittest.mock import patch

import requests
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from lxml import etree

from odoo.tests import tagged
from odoo.addons.l10n_hr_fiscalization.tests.test_common import TestL10nHrFiscalizationCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nHrFiscalizationXml(TestL10nHrFiscalizationCommon):

    def _generate_xml(self, invoice):
        """Return the signed XML that fiscalizing ``invoice`` sends to the CIS."""
        message_id = uuid.UUID('00000000-0000-4000-8000-000000000001')
        response = requests.Response()
        response.status_code = 200
        response._content = self._read_test_file('flows/out_invoice_response.xml')
        with (
            patch.object(uuid, 'uuid4', return_value=message_id),
            # Same patch target as PatchRequestsMixin: catches every way of calling requests.
            patch.object(requests.Session, 'request', return_value=response) as mock_request,
        ):
            invoice.l10n_hr_fiscalize_invoice()
        return mock_request.call_args.kwargs['data']

    def test_export_invoice_pdv_pnp(self):
        """Content of the fiscalization request of an invoice with VAT (PDV) and consumption tax (PNP)."""
        invoice = self._create_invoice(taxes=self.tax_pdv_25 | self.tax_pnp_3)
        self.assertXmlTreeEqual(
            self.get_xml_tree_from_string(self._generate_xml(invoice)),
            self.get_xml_tree_from_string(
                self._read_test_file('test_files/test_invoice.xml')
            ),
        )

    def test_export_invoice_signature(self):
        """The digest matches the request, KeyInfo embeds the company certificate,
        and the key of that embedded certificate signed the request."""

        def c14n(element):
            return etree.tostring(
                element, method='c14n', exclusive=True, with_comments=False
            )

        ns = {
            'tns': 'http://www.apis-it.hr/fin/2012/types/f73',
            'ds': 'http://www.w3.org/2000/09/xmldsig#',
        }
        root = self.get_xml_tree_from_string(self._generate_xml(self._create_invoice()))
        request = root.find('.//tns:RacunZahtjev', ns)
        signature = request.find('ds:Signature', ns)
        signed_info = signature.find('ds:SignedInfo', ns)
        request.remove(signature)

        digest = base64.b64encode(hashlib.sha256(c14n(request)).digest()).decode()
        self.assertEqual(
            signed_info.findtext('ds:Reference/ds:DigestValue', namespaces=ns),
            digest,
        )

        certificate = x509.load_der_x509_certificate(base64.b64decode(
            signature.findtext('ds:KeyInfo/ds:X509Data/ds:X509Certificate', namespaces=ns)
        ))
        self.assertEqual(
            certificate,
            x509.load_pem_x509_certificate(self._read_test_file('test_files/fiscal_certificate.pem')),
        )
        certificate.public_key().verify(  # raises InvalidSignature
            base64.b64decode(signature.findtext('ds:SignatureValue', namespaces=ns)),
            c14n(signed_info),
            padding.PKCS1v15(),
            hashes.SHA256(),
        )

    def test_datetime_format(self):
        """Times are sent in Zagreb time, also across DST changes and the new year."""
        for utc_datetime, expected in (
            (datetime.datetime(2026, 6, 15, 8, 00), '15.06.2026T10:00:00'),
            (datetime.datetime(2026, 10, 25, 0, 45), '25.10.2026T02:45:00'),  # CEST
            (datetime.datetime(2026, 10, 25, 1, 45), '25.10.2026T02:45:00'),  # CET, same wall time
            (datetime.datetime(2026, 12, 31, 23, 30), '01.01.2027T00:30:00'),
        ):
            with self.subTest(utc_datetime=utc_datetime):
                self.assertEqual(
                    self.env['account.move']._l10n_hr_format_datetime(utc_datetime),
                    expected,
                )
