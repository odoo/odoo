# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging

from odoo import models

_logger = logging.getLogger(__name__)


class ThemeUtils(models.AbstractModel):
    _inherit = 'theme.utils'

    def _post_copy(self, mod):
        res = super()._post_copy(mod)
        if action := self.env.ref(f'{mod.name}.theme_post_copy', raise_if_not_found=False):
            _logger.info('Executing server action %s.theme_post_copy', mod.name)
            website = self.env.website
            # sudo for designer without admin rights
            res = action.sudo().with_context(
                active_model='website', active_id=website.id, active_ids=website.ids,
            ).run()
        return res
