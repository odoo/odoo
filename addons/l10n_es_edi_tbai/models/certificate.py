from cryptography import x509

from odoo import fields, models


class CertificateCertificate(models.Model):
    _inherit = 'certificate.certificate'

    scope = fields.Selection(
        selection_add=[
            ('tbai', 'TBAI')
        ],
    )

    def _l10n_es_edi_tbai_get_issuer(self):
        self.ensure_one()

        cert = x509.load_pem_x509_certificate(self.pem_certificate.content)
        return cert.issuer.rfc4514_string()
