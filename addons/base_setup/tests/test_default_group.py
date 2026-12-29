# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests.common import tagged, TransactionCase


@tagged('at_install', '-post_install')
class TestResConfig(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.user = cls.env.ref('base.user_admin')
        cls.company = cls.env['res.company'].create({'name': 'oobO'})
        cls.user.write({'company_ids': [(4, cls.company.id)], 'company_id': cls.company.id})
        Settings = cls.env['res.config.settings'].with_user(cls.user.id)
        cls.config = Settings.create({})

    def test_create_user_default_user_groups(self):
        # Add a group to the default user groups

        company = self.env['res.company'].create({'name': 'My Last Company'})
        partner = self.env['res.partner'].create({
            'name': 'My User'
        })
        user = self.env['res.users'].create({
            'login': 'My User',
            'company_id': company.id,
            'company_ids': [(4, company.id)],
            'partner_id': partner.id,
        })

        group_system = self.env.ref('base.group_system')

        self.assertTrue(user not in group_system.all_user_ids)

        self.env.ref('base.default_user_group').implied_ids |= group_system

        new_partner = self.env['res.partner'].create({'name': 'New User'})
        new_user = self.env['res.users'].create({
            'login': 'My First New User',
            'company_id': company.id,
            'company_ids': [(4, company.id)],
            'partner_id': new_partner.id,
        })
        self.assertTrue(new_user in group_system.all_user_ids)
