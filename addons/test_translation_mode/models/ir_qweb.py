from odoo import models

from odoo.addons.test_translation_mode.tools.mode import MARKING_CONTEXT_KEY


class IrQweb(models.AbstractModel):
    _inherit = 'ir.qweb'

    def _get_template_cache_keys(self):
        # Templates compiled with the marking context key hold markers, so they are cached apart from the others.
        return [*super()._get_template_cache_keys(), MARKING_CONTEXT_KEY]
