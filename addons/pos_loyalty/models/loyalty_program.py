# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class LoyaltyProgram(models.Model):
    _name = 'loyalty.program'
    _inherit = ['loyalty.program', 'pos.load.mixin']

    pos_config_ids = fields.Many2many(
        'pos.config',
        compute="_compute_pos_config_ids",
        store=True,
        readonly=False,
        string="Point of Sales",
        help="Restrict publishing to those shops. Note: A program will only be used in the shops using the same currency as the program.")
    pos_order_count = fields.Integer("PoS Order Count", compute='_compute_pos_order_count')
    pos_ok = fields.Boolean(string="Point of sale", default=True)
    pos_report_print_id = fields.Many2one(
        'ir.actions.report',
        string="Print Report",
        domain=[('model', '=', 'loyalty.card')],
        compute='_compute_pos_report_print_id',
        inverse='_inverse_pos_report_print_id',
        readonly=False,
        help="This is used to print the generated gift cards from PoS.")

    @api.model_create_multi
    def create(self, vals_list):
        programs = super().create(vals_list)
        programs._create_pos_payment_methods()
        return programs

    def _create_pos_payment_methods(self):
        """Create the POS payment methods that spend the gift cards and eWallets of the programs.

        :return: None
        """
        PaymentMethod = self.env['pos.payment.method'].sudo()
        for program_type, company in {
            (program.program_type, program.company_id or self.env.company)
            for program in self
            if program.program_type in ('gift_card', 'ewallet')
        }:
            PaymentMethod._get_or_create_loyalty_payment_method(program_type, company)

    @api.model
    def _load_pos_data_domain(self, data):
        return [('id', 'in', data['pos.config']._get_program_ids().ids)]

    @api.model
    def _load_pos_data_fields(self, config):
        return [
            'name', 'trigger', 'applies_on', 'program_type', 'pricelist_ids', 'date_from',
            'date_to', 'limit_usage', 'max_usage', 'total_order_count', 'is_nominative',
            'portal_visible', 'portal_point_name', 'trigger_product_ids', 'rule_ids', 'reward_ids',
            'is_payment_program'
        ]

    @api.model
    def _load_pos_data_read(self, records, config):
        return super()._load_pos_data_read(records.sudo(), config)

    def _get_pos_order_points(self, order, lines=None):
        """
        Points this program generates for `order` over `lines` (defaults to all its lines).
        mirror of *static/src/app/models/loyalty_program.js* LoyaltyProgram.getEarnedPoints
        """
        self.ensure_one()
        if self.program_type == 'coupons':
            return 0
        return sum(rule._get_pos_order_points(order, lines) for rule in self.rule_ids)

    def _unrelevant_records(self, config):
        valid_record = config._get_program_ids()
        return self.filtered(lambda record: record.id not in valid_record.ids).ids

    @api.depends("communication_plan_ids.pos_report_print_id")
    def _compute_pos_report_print_id(self):
        for program in self:
            program.pos_report_print_id = program.communication_plan_ids.pos_report_print_id[:1]

    def _inverse_pos_report_print_id(self):
        for program in self:
            if program.program_type not in ("gift_card", "ewallet"):
                continue

            if program.pos_report_print_id:
                if not program.mail_template_id:
                    mail_template_label = program._fields.get('mail_template_id').get_description(self.env)['string']
                    pos_report_print_label = program._fields.get('pos_report_print_id').get_description(self.env)['string']
                    raise UserError(_(
                        "You must set '%(mail_template)s' before setting '%(report)s'.",
                        mail_template=mail_template_label,
                        report=pos_report_print_label,
                    ))
                else:
                    if not program.communication_plan_ids:
                        program.communication_plan_ids = self.env['loyalty.mail'].create({
                            'program_id': program.id,
                            'trigger': 'create',
                            'mail_template_id': program.mail_template_id.id,
                            'pos_report_print_id': program.pos_report_print_id.id,
                        })
                    else:
                        program.communication_plan_ids.write({
                            'trigger': 'create',
                            'pos_report_print_id': program.pos_report_print_id.id,
                        })

    @api.depends('pos_ok')
    def _compute_pos_config_ids(self):
        for program in self:
            if not program.pos_ok:
                program.pos_config_ids = False

    def _compute_pos_order_count(self):
        query = """
            SELECT program.id, SUM(orders_count)
            FROM loyalty_program program
                JOIN loyalty_reward reward ON reward.program_id = program.id
                JOIN LATERAL (
                    SELECT COUNT(DISTINCT orders.id) AS orders_count
                    FROM pos_order orders
                        JOIN pos_order_line order_lines ON order_lines.order_id = orders.id
                        WHERE order_lines.reward_id = reward.id
                ) agg ON TRUE
                WHERE program.id = ANY(%s)
                    GROUP BY program.id
                """
        self.env.cr.execute(query, (self.ids,))
        res = self.env.cr.dictfetchall()
        res = {k['id']: k['sum'] for k in res}

        for rec in self:
            rec.pos_order_count = res.get(rec.id) or 0

    def _compute_total_order_count(self):
        super()._compute_total_order_count()
        for program in self:
            program.total_order_count += program.pos_order_count
