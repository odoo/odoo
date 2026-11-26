# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class L10n_JpClosingDay(models.Model):
    _name = 'l10n_jp.closing.day'
    _description = "Closing Day"
    _order = 'day'

    name = fields.Char(required=True, translate=True)
    day = fields.Integer(required=True)

    _check_day = models.Constraint(
        'CHECK(day BETWEEN 1 AND 31)',
        "The day must be between 1 and 31.",
    )
    _unique_day = models.Constraint(
        'UNIQUE(day)',
        "There is already a closing day on this day.",
    )
