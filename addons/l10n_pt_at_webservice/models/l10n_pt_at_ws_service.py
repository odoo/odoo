from odoo import fields, models


class L10nPtAtWsService(models.Model):
    _name = 'l10n_pt.at.ws.service'
    _description = "AT Webservice"
    _order = 'sequence, id'

    sequence = fields.Integer(default=10)
    code = fields.Char(required=True)
    name = fields.Char(required=True, translate=True)
    at_profile = fields.Char(
        string="AT Profile",
        required=True,
        help="The profile the AT requires of the sub-user calling this webservice, given to the sub-user on "
             "the Portal das Finanças.",
    )

    _code_uniq = models.Constraint('UNIQUE(code)', "An AT webservice with this code already exists.")
