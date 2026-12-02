# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    l10n_es_sii_certificate_id = fields.Many2one(
        string="Certificate (SII)",
        store=True,
        readonly=False,
        comodel_name='certificate.certificate',
        compute="_compute_l10n_es_sii_certificate",
    )
    l10n_es_sii_certificate_ids = fields.One2many(
        comodel_name='certificate.certificate',
        inverse_name='company_id',
        domain=[('scope', 'in', ('sii', 'general'))],
    )
    l10n_es_sii_tax_agency = fields.Selection(
        string="Tax Agency for SII",
        selection=[
            ('aeat', "Agencia Tributaria española"),
            ('gipuzkoa', "Hacienda Foral de Gipuzkoa"),
            ('bizkaia', "Hacienda Foral de Bizkaia"),
            ('navarra', "Hacienda Foral de Navarra"),
        ],
        default=False,
    )
    l10n_es_sii_test_env = fields.Boolean(
        string="SII Test Mode",
        help="Use the test environment for SII",
        default=True,
    )

    @api.depends('country_id', 'l10n_es_sii_certificate_ids')
    def _compute_l10n_es_sii_certificate(self):
        for company in self:
            if company.country_code == 'ES':
                # A general certificate is only used when there is no SII-specific one, even an expired one
                certificates = company.l10n_es_sii_certificate_ids
                sii_certificates = certificates.filtered(lambda certificate: certificate.scope == 'sii')
                company.l10n_es_sii_certificate_id = (sii_certificates or certificates).filtered('is_valid')[:1]
            else:
                company.l10n_es_sii_certificate_id = False
