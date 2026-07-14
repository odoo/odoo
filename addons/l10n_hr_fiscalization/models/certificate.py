import base64
import hashlib

from cryptography.x509 import load_pem_x509_certificate
from cryptography.x509.oid import NameOID
from lxml import etree

from odoo import fields, models
from odoo.exceptions import UserError


class Certificate(models.Model):
    _inherit = 'certificate.certificate'

    scope = fields.Selection(
        selection_add=[
            ('fiscalization', 'Fiscalization')
        ],
    )

    def _l10n_hr_get_certificate_info(self):
        """Return the certificate content, issuer and serial number used in the XML-DSig KeyInfo.

        Validity and private key are checked by ``_sign``.
        """
        self.ensure_one()
        cert = load_pem_x509_certificate(self.pem_certificate.content)
        return {
            'certificate': self._get_der_certificate_bytes(formatting='base64').decode(),
            # FINA CA issuers may carry organizationIdentifier, which cryptography would
            # otherwise write as a hex OID (2.5.4.97=#...).
            'issuer_name': cert.issuer.rfc4514_string({NameOID.ORGANIZATION_IDENTIFIER: 'organizationIdentifier'}),
            'serial_number': str(cert.serial_number),
        }

    def _l10n_hr_sign_xml_element(self, element):
        """Append an enveloped XML-DSig ``<Signature>`` to ``element``, in place.

        The signature references ``element`` through its ``Id`` attribute: SHA-256
        digest over its Exclusive C14N form, RSA-SHA256 signature over the C14N of
        SignedInfo, and the certificate embedded in KeyInfo.
        """
        def _c14n(node):
            """Exclusive C14N of ``node``: the fixed byte form that both we and the CIS digest/sign."""
            return etree.tostring(node, method='c14n', exclusive=True, with_comments=False)

        self.ensure_one()
        element_id = element.get('Id')
        if not element_id:
            raise UserError(self.env._("Error signing XML: the element to sign has no 'Id' attribute."))
        digest_value = base64.b64encode(hashlib.sha256(_c14n(element)).digest()).decode()

        signed_info = etree.fromstring(self.env['ir.qweb']._render(
            'l10n_hr_fiscalization.template_invoice_fiscalization_signed_info',
            {'element_id': element_id, 'digest_value': digest_value},
        ))
        signature_value = self._sign(_c14n(signed_info), formatting='base64').decode()

        signature = etree.fromstring(self.env['ir.qweb']._render(
            'l10n_hr_fiscalization.template_invoice_fiscalization_digital_signature',
            {
                'signature_value': signature_value,
                **self._l10n_hr_get_certificate_info()
            },
        ))
        # Insert the exact SignedInfo that was signed: if its bytes differ, the
        # Tax Authority rejects the signature (error s004).
        signature.insert(0, signed_info)
        element.append(signature)
