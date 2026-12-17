from odoo import api, models

from odoo.addons.l10n_mg.tools.partner_identifiers import (
    MG_ADDITIONAL_IDENTIFIERS_METADATA,
)


class ResPartner(models.Model):
    _inherit = "res.partner"

    @api.model
    def _get_all_additional_identifiers_metadata(self) -> dict:
        return {
            **super()._get_all_additional_identifiers_metadata(),
            **MG_ADDITIONAL_IDENTIFIERS_METADATA,
        }
