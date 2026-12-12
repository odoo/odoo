# Part of Odoo. See LICENSE file for full copyright and licensing details.

from . import models


def _l10n_fr_hr_attendance_post_init(env):
    """The paid leave of the week counts toward the 35 hours of the French weekly overtime (Cass. soc. 10/09/2025
    n° 23-14.455, directive 2003/88/EC art. 7); the public holidays not worked can be added by a company agreement.
    The rule may not exist yet on a database whose hr_work_entry data was not updated."""
    rule = env.ref('hr_work_entry.hr_time_rule_l10n_fr_overtime_25', raise_if_not_found=False)
    legal_leave = env.ref('hr_work_entry.fr_work_entry_type_legal_leave', raise_if_not_found=False)
    if rule and legal_leave:
        rule.threshold_work_entry_type_ids |= legal_leave
