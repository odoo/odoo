# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models
from odoo.addons.website.tools import text_from_html


class SurveySurvey(models.Model):
    _name = 'survey.survey'
    _inherit = ['survey.survey', 'website.seo.metadata']

    def _default_website_meta(self):
        res = super()._default_website_meta()
        res['default_opengraph']['og:title'] = self.title
        if self.description and (description := text_from_html(self.description, collapse_whitespace=True)):
            res['default_opengraph']['og:description'] = description
            res['default_meta_description'] = description
        return res
