# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class HrTimeRule(models.Model):
    _inherit = 'hr.time.rule'

    threshold_work_entry_type_ids = fields.Many2many(
        'hr.work.entry.type',
        'hr_time_rule_threshold_work_entry_type_rel',
        string="Counted Absences",
        domain="[('id', 'in', country_work_entry_type_ids)]",
        help="The scheduled hours of the absences of these types (time off, public holidays) count toward the "
             "fixed threshold of the period without being reclassified, e.g. the paid leave for the French weekly "
             "overtime (Cass. soc. 10/09/2025). Not used by the rules based on a schedule, whose expected hours "
             "already leave out the absences.",
    )

    def _get_threshold_work_entry_types(self):
        return super()._get_threshold_work_entry_types() | self.threshold_work_entry_type_ids
