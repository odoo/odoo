import base64

from cryptography import x509

from odoo import fields, models


class CertificateCertificate(models.Model):
    _inherit = 'certificate.certificate'

    scope = fields.Selection(
        selection_add=[
            ('sii', 'SII')
        ],
    )

    def _l10n_es_edi_sii_is_sello_certificate(self):
        """ Electronic seal certificates have no given name and an organization identifier starting with VATES-. """
        self.ensure_one()
        cert = x509.load_pem_x509_certificate(base64.b64decode(self.with_context(bin_size=False).pem_certificate))
        subject = cert.subject
        if subject.get_attributes_for_oid(x509.NameOID.GIVEN_NAME):
            return False
        organization_identifier_oid = x509.ObjectIdentifier('2.5.4.97')
        org_id_attrs = subject.get_attributes_for_oid(organization_identifier_oid)
        return bool(org_id_attrs and org_id_attrs[0].value.startswith('VATES-'))
