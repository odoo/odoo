# Part of Odoo. See LICENSE file for full copyright and licensing details.
from collections import defaultdict

from odoo import api, fields, models
from odoo.tools import _
from odoo.exceptions import ValidationError


class ResPartner(models.Model):
    _name = 'res.partner'
    _inherit = ['res.partner', 'pos.load.mixin']

    pos_order_count = fields.Integer(
        compute='_compute_pos_order',
        help="The number of point of sales orders related to this customer",
        groups="point_of_sale.group_pos_user",
    )
    pos_order_ids = fields.One2many('pos.order', 'partner_id', readonly=True)
    invoice_emails = fields.Char(compute='_compute_invoice_emails', readonly=True)
    fiscal_position_id = fields.Many2one(
        'account.fiscal.position',
        string='Automatic Fiscal Position',
        compute='_compute_fiscal_position_id',
        help="Fiscal positions are used to adapt taxes and accounts for particular "
             "customers or sales orders/invoices. The default value comes from the customer.",
    )

    def _compute_application_statistics_hook(self):
        data_list = super()._compute_application_statistics_hook()
        if not self.env.user.has_group('point_of_sale.group_pos_user'):
            return data_list
        for partner in self.filtered('pos_order_count'):
            stat_info = {'icon': 'shopping_bag', 'value': partner.pos_order_count, 'label': _('Shopping cart')}
            data_list[partner.id].append(stat_info)
        return data_list

    @api.constrains('barcode')
    def _check_barcode_prefix(self):
        for partner in self:
            if partner.barcode and not partner.barcode.startswith("042"):
                self.env.user._bus_send("simple_notification", {
                    'message': _("Barcode must start with 042")
            })

    @api.model
    def _load_pos_data_domain(self, data):
        # Collect partner IDs from loaded orders
        loaded_order_partner_ids = set(data.get('pos.order', self.env['pos.order']).partner_id.ids)

        # Extract partner IDs from the tuples returned by get_limited_partners_loading
        limited_partner_ids = {partner[0] for partner in data['pos.config'].get_limited_partners_loading()}

        limited_partner_ids.add(self.env.user.partner_id.id)  # Ensure current user is included
        partner_ids = limited_partner_ids.union(loaded_order_partner_ids)
        return [('id', 'in', list(partner_ids))]

    @api.model
    def _load_pos_metadata(self, data, search_params={}):
        if search_params.get('offset') and not search_params.get('domain'):
            # Load the next partners of the ones loaded at startup (see `_load_pos_data_domain`)
            config = data['pos.config']['records']
            partner_ids = [partner[0] for partner in config.get_limited_partners_loading(search_params['offset'])]
            search_params = {'domain': [('id', 'in', partner_ids)]}
        return super()._load_pos_metadata(data, search_params)

    def _compute_fiscal_position_id(self):
        for partner in self:
            partner.fiscal_position_id = self.env['account.fiscal.position'].with_company(self.env.company)._get_fiscal_position(partner)

    @api.model
    def _load_pos_data_fields(self, config):
        return [
            'id', 'name', 'street', 'street2', 'city', 'state_id', 'country_id', 'vat', 'lang', 'phone', 'zip', 'email',
            'barcode', 'write_date', 'property_product_pricelist', 'parent_name', 'address',
            'invoice_emails', 'fiscal_position_id', 'is_company', 'property_account_receivable_id',
            'additional_identifiers',
        ]

    def _compute_pos_order(self):
        # retrieve all children partners and prefetch 'parent_id' on them
        all_partners = self.with_context(active_test=False).search_fetch(
            [('id', 'child_of', self.ids)],
            ['parent_id'],
        )
        pos_order_data = self.env['pos.order']._read_group(
            domain=[('partner_id', 'in', all_partners.ids)],
            groupby=['partner_id'], aggregates=['__count']
        )
        self_ids = set(self._ids)

        self.pos_order_count = 0
        for partner, count in pos_order_data:
            while partner:
                if partner.id in self_ids:
                    partner.pos_order_count += count
                partner = partner.parent_id

    @api.depends('email', 'child_ids.type', 'child_ids.email', 'child_ids.active')
    def _compute_invoice_emails(self):
        invoice_emails_by_parent = defaultdict(list)
        if saved_ids := self.ids:
            invoice_children = self.env['res.partner'].search_fetch(
                [
                    ('parent_id', 'in', saved_ids),
                    ('type', '=', 'invoice'),
                    ('active', '=', True),
                    ('email', '!=', False),
                ],
                ['parent_id', 'email'],
            )
            for child in invoice_children:
                invoice_emails_by_parent[child.parent_id.id].append(child.email)
        self.fetch(['email'])
        for record in self:
            if record.id:
                child_emails = invoice_emails_by_parent.get(record.id, [])
            else:
                child_emails = [
                    child.email
                    for child in record.child_ids
                    if child.type == "invoice" and child.active and child.email
                ]
            record.invoice_emails = ', '.join(filter(None, [record.email, *child_emails]))

    def action_view_pos_order(self):
        '''
        This function returns an action that displays the pos orders from partner.
        '''
        action = self.env['ir.actions.act_window']._for_xml_id('point_of_sale.action_pos_pos_form')
        # If the partner has any children (including grandchildren)
        action['domain'] = [('partner_id', 'child_of', self.id)]
        return action

    def open_commercial_entity(self):
        return {
            **super().open_commercial_entity(),
            **({'target': 'new'} if self.env.context.get('target') == 'new' else {}),
        }

    @api.ondelete(at_uninstall=False)
    def _unlink_if_pos_no_orders(self):
        if self.sudo().pos_order_ids:
            raise ValidationError(_('You cannot delete a customer that has point of sales orders. You can archive it instead.'))

    def action_open_partner_view(self):
        return {
            'name': _('Edit Partner') if self else _('Create Partner'),
            'target': 'new',
            'view_mode': 'form',
            'type': 'ir.actions.act_window',
            'res_model': 'res.partner',
            'views': [(self.env.ref('point_of_sale.view_partner_form_pos_ui').id, 'form')],
        }

    def _get_current_partner(self, *, pos_order=False, **kwargs):
        """Override `portal` to get current partner from pos_order if user is not signed up."""
        if pos_order:
            return (
                (not pos_order.partner_id.is_public and pos_order.partner_id)
                or self.env["res.partner"]  # Avoid returning public user's partner
            )
        return super()._get_current_partner(pos_order=pos_order, **kwargs)
