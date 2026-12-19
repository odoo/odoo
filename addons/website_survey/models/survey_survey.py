# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models
from odoo.tools import html2plaintext


class SurveySurvey(models.Model):
    _name = 'survey.survey'
    _inherit = ['survey.survey', 'website.seo.metadata']

    def _default_website_meta(self):
        res = super()._default_website_meta()
        res['default_opengraph']['og:title'] = self.title
        if description := html2plaintext(self.description):
            res['default_opengraph']['og:description'] = description
            res['default_meta_description'] = description
        return res
