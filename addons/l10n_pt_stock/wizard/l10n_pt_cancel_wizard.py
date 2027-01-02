from odoo import fields, models


class L10nPtCancelWizard(models.TransientModel):
    _inherit = "l10n_pt.cancel"

    # What annulling the documents means, shown before they are annulled.
    l10n_pt_notice = fields.Text(readonly=True)
