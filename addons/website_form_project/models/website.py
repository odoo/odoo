from odoo import api, models


class Website(models.Model):
    _inherit = 'website'

    @api.model
    def _get_website_form_signature_fields(self, model_name):
        signed_fields = super()._get_website_form_signature_fields(model_name)
        if model_name == 'project.task':
            signed_fields += ('project_id',)
        return signed_fields
