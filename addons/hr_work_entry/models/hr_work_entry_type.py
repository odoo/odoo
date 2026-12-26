# Part of Odoo. See LICENSE file for full copyright and licensing details.

from uuid import uuid4

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


class HrWorkEntryType(models.Model):
    _name = 'hr.work.entry.type'
    _description = 'Time Type'
    _order = 'sequence'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _rec_names_search = ('name', 'code', 'display_code', 'description')

    name = fields.Char(required=True, translate=True, tracking=True)
    display_code = fields.Char(string="Display Code", size=3, translate=True, tracking=True, help="This code can be changed, it is only for a display purpose (3 letters max)")
    code = fields.Char(
        string="Payroll Code",
        required=True,
        tracking=True,
        help="The code is used as a reference in salary rules. Careful, changing an existing code can lead to unwanted behaviors.")
    external_code = fields.Char(tracking=True, help="Use this code to export your data to a third party")

    # Color Palette Specification (corresponds to default 12-color palette / --o-colors-N / badges):
    #  0: No color / Gray - Out of contract / not applicable (Outside contract, career break)
    #  1: Red             - Unpaid absence & Disciplinary (Leave without pay, unjustified absence, tardiness)
    #  2: Orange          - Overtime / premium pay (Overtime, extra hours, worked holidays)
    #  3: Yellow          - Non-working day (Calendar-driven: public holidays, weekends)
    #  4: Cyan            - Compensatory time off (Time off in lieu, recovered overtime)
    #  5: Purple          - Family / life event leave (Maternity, paternity, bereavement, marriage)
    #  6: Almond (Beige)  - External disruption (Economic unemployment, bad weather, strike)
    #  7: Teal            - Training / education (Educational leave, training, study leave)
    #  8: Blue            - Earned paid leave (Annual leave, legal leave / PTO, extra-legal)
    #  9: Raspberry       - Sickness / injury (Illness, guaranteed wage illness, work accident)
    # 10: Green           - Working time (Standard scheduled work, attendance, home working)
    # 11: Violet          - Civic / statutory duty (Jury duty, union mission, military obligation)
    color = fields.Integer(default=0)
    sequence = fields.Integer(default=25)
    active = fields.Boolean(
        'Active', default=True,
        tracking=True,
        help="If the active field is set to false, it will allow you to hide the time type without removing it.")
    country_id = fields.Many2one(
        'res.country',
        string="Country",
        tracking=True,
        default=lambda self: self.env.company.country_id,
        domain=lambda self: [('id', 'in', self.env.companies.country_id.ids)],
        help="Time types are country-specific. A country without localized time types only gets "
             "Work, Out Of Contract and Public holiday: create the other time types it needs.",
    )
    country_code = fields.Char(related='country_id.code')
    count_as = fields.Selection(
        [("working_time", "Working Time"), ("absence", "Absence"), ("extra_time", "Extra Time")],
        default="working_time",
        required=True,
        tracking=True,
        help="Working Time: hours worked within the planned working schedule.\n"
             "Absence: hours not worked.\n"
             "Extra Time: hours worked outside of the planned working schedule.",
    )
    amount_rate = fields.Float(
        string="Rate",
        default=1.0,
        tracking=True,
        help="The percentage of wages paid. For standard paid leave set to 100%, for unpaid leave to 0%, or for double-pay to 200%.")
    description = fields.Text(translate=True, tracking=True)
    resource_calendar_attendance_ids = fields.One2many('resource.calendar.attendance', 'work_entry_type_id', readonly=True, copy=False)
    resource_calendar_selectable = fields.Boolean(string="Selectable in Working Schedule", compute='_compute_resource_calendar_selectable', store=True, readonly=False, tracking=True)

    @api.constrains('code', 'country_id')
    def _check_code_unicity(self):
        """
        There should be maximum one work entry type per code, per country.
        """
        # check if self does not already contain duplicates
        grouped_duplicates = self.grouped(lambda wt: (wt.code, wt.country_id))
        for code, country_id in grouped_duplicates:
            if len(grouped_duplicates[code, country_id]) > 1:
                raise UserError(self.env._(
                    'You cannot create more than one time type of code "%(code)s" for the same country (%(country)s)',
                    code=code, country=(country_id.name if country_id else self.env._("All")),
                ))

        related_we_types = self.search([
            ('code', 'in', self.mapped('code')),
            ('country_id', 'in', self.country_id.ids + [False]),
            ('id', 'not in', self.ids),
        ]).grouped(lambda wt: (wt.code, wt.country_id))

        for we_type in self:
            if not related_we_types.get((we_type.code, we_type.country_id)):
                continue  # no duplicate work entry type
            # we're not supposed to have more than one duplicate
            duplicate = related_we_types[we_type.code, we_type.country_id][:1]
            if we_type.country_id:
                raise UserError(self.env._(
                    """
Cannot insert "%(insert_name)s":
Time type "%(name)s" of code "%(code)s" already exists for country "%(country)s".
                    """,
                    insert_name=we_type.name,
                    name=duplicate.name,
                    code=duplicate.code,
                    country=duplicate.country_id.name,
                ))
            raise UserError(self.env._(
                    """
Cannot insert "%(insert_name)s":
Time type "%(name)s" of code "%(code)s", with no country assigned, already exists.
                    """,
                insert_name=we_type.name,
                name=duplicate.name,
                code=duplicate.code,
            ))

    @api.constrains('country_id')
    def _check_country_id(self):
        for country_id, work_entry_types in self.grouped('country_id').items():
            if work_entry_types.resource_calendar_attendance_ids.calendar_id.country_id - country_id:
                raise ValidationError(self.env._("The country of the work entry type does not match the country of the associated resource calendar."))

    def copy_data(self, default=None):
        default = default or {}
        data_list = super().copy_data(default)
        for record, data in zip(self, data_list):
            if 'code' not in default:
                data['code'] = f"{record.code}_{uuid4().hex[:6]}"
        return data_list

    @api.depends('count_as')
    def _compute_resource_calendar_selectable(self):
        for we in self:
            we.resource_calendar_selectable = bool(we.count_as == 'working_time')
