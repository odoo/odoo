from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged, new_test_user


@tagged('post_install', '-at_install')
class TestGovernance(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.creator = new_test_user(cls.env, login='mg_maker', groups='mg_land_transport.group_transport_manager')
        cls.first = new_test_user(cls.env, login='mg_first', groups='mg_land_transport.group_transport_user')
        cls.second = new_test_user(cls.env, login='mg_second', groups='mg_land_transport.group_transport_user')
        cls.customer = cls.env['res.partner'].create({'name': 'Test Customer'})
        vals = {'kind': 'city', 'company_id': cls.company.id, 'country_id': cls.env.ref('base.tr').id}
        cls.origin = cls.env['mg.location'].create(dict(vals, name='Origin', code='TEST-O'))
        cls.destination = cls.env['mg.location'].create(dict(vals, name='Destination', code='TEST-D'))
        cls.route = cls.env['mg.transport.route'].create({'name': 'Test Route', 'origin_id': cls.origin.id,
                                                        'destination_id': cls.destination.id})
        cls.policy = cls.env['mg.approval.policy'].create({
            'name': 'Test Quorum', 'model_id': cls.env['ir.model']._get_id('mg.transport.order'),
            'company_id': cls.company.id, 'minimum_amount': 0,
            'approver_ids': [Command.set((cls.first | cls.second).ids)], 'quorum': 2,
        })

    def _order(self, **extra):
        vals = {'company_id': self.company.id, 'partner_id': self.customer.id,
                'route_id': self.route.id, 'amount': 500,
                'line_ids': [Command.create({'name': 'Cargo', 'quantity': 1, 'unit_weight_kg': 100,
                                             'uom_id': self.env.ref('uom.product_uom_unit').id})]}
        vals.update(extra)
        return self.env['mg.transport.order'].with_user(self.creator).create(vals)

    def test_quorum_invalidation_and_audit(self):
        order = self._order()
        order.action_submit()
        order.with_user(self.first).action_approve()
        self.assertEqual(order.state, 'pending')
        order.with_user(self.second).action_approve()
        self.assertTrue(order._approval_is_valid())
        order.write({'amount': 600})
        self.assertEqual(order.state, 'draft')
        self.assertFalse(order.approval_valid)
        audit = self.env['mg.audit.event'].search([('res_model', '=', order._name), ('res_id', '=', order.id)])
        self.assertTrue(audit.filtered(lambda row: row.event == 'approval_invalidated'))
        with self.assertRaises(AccessError):
            audit.with_user(self.creator).write({'event': 'forged'})
        with self.assertRaises(AccessError):
            audit.with_user(self.creator).unlink()

    def test_direct_state_and_default_context_cannot_approve(self):
        order = self._order()
        with self.assertRaises(AccessError):
            order.with_context(mg_skip_approval=True).write({'state': 'approved'})
        with self.assertRaises(AccessError):
            self._order(approval_valid=True)
        forged = self.env['mg.transport.order'].with_user(self.creator).with_context(
            default_state='approved', default_approval_valid=True, default_approval_quorum=0
        ).create({'partner_id': self.customer.id, 'route_id': self.route.id})
        self.assertEqual(forged.state, 'draft')
        self.assertFalse(forged.approval_valid)

    def test_independent_approvers_and_cancel(self):
        order = self._order()
        self.policy.write({'approver_ids': [Command.set((self.creator | self.first | self.second).ids)]})
        order.action_submit()
        with self.assertRaises(AccessError):
            order.action_approve()
        order.with_user(self.first).action_approve()
        order.with_user(self.second).action_approve()
        order.action_cancel()
        self.assertFalse(order._approval_is_valid())
        with self.assertRaises(UserError):
            order._require_approved()

    def test_policy_required_and_company_isolation(self):
        self.policy.active = False
        order = self._order()
        with self.assertRaises(UserError):
            order.action_submit()
        other = self.env['res.company'].create({'name': 'Isolated Test Company'})
        hidden = self.env['mg.location'].create({'name': 'Hidden', 'code': 'HIDDEN',
            'country_id': self.env.ref('base.tr').id, 'company_id': other.id, 'kind': 'city'})
        with self.assertRaises(AccessError):
            hidden.with_user(self.creator).read(['name'])

    def test_submitted_lines_cannot_change_via_child_model(self):
        order = self._order()
        order.action_submit()
        with self.assertRaises(UserError):
            order.line_ids.write({'quantity': 999})
