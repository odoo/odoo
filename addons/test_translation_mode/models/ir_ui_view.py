from odoo import api, models

from odoo.addons.test_translation_mode.tools.markers import mark_terms
from odoo.addons.test_translation_mode.tools.mode import MARKING_CONTEXT_KEY
from odoo.addons.test_translation_mode.tools.record_terms import get_term_modules


class IrUiView(models.Model):
    _inherit = 'ir.ui.view'

    @api.depends_context(MARKING_CONTEXT_KEY)
    def _compute_arch(self):
        super()._compute_arch()
        # Only the views loaded in translate mode have the marking context key.
        if not self.env.context.get(MARKING_CONTEXT_KEY):
            return
        field = self._fields['arch_db']
        # The en_US sources, from arch_db.
        # `arch` is being computed, so reading it in another language would return False.
        views_en = self.with_context(lang='en_US', check_translations=True)
        term_modules = get_term_modules(self.env)
        for view, view_en in zip(self, views_en):
            # Views copied for a website (e.g. when editing it) have no xmlid, but keep the key,
            # and the terms, of the view they come from.
            xmlid_or_key = view.xml_id or view.key
            if not view.arch or not xmlid_or_key or '.' not in xmlid_or_key:
                continue
            # Each view is marked before being combined with its inheriting views,
            # so every term gets the module of the view defining it.
            module = xmlid_or_key.split('.', 1)[0]
            if module not in term_modules:
                continue
            view.arch = mark_terms(field, module, view_en.arch_db, view.arch)
