# Part of Odoo. See LICENSE file for full copyright and licensing details.

from lxml import etree

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged('-at_install', 'post_install')
class TestWorkEntryType(TransactionCase):


    def test_duplicate_work_entry_type_same_country(self):
        country_be = self.env.ref('base.be')
        self.env['hr.work.entry.type'].create({
            'code': 'test123',
            'name': "Test we type",
            'country_id': country_be.id,

        })
        with self.assertRaises(
            UserError,
            msg="It should not be possible to create two work entry types with the same code in the same country",
        ):
            self.env['hr.work.entry.type'].create({
                'code': 'test123',
                'name': "Test we type",
                'country_id': country_be.id,
            })

        with self.assertRaises(
            UserError,
            msg="It should not be possible to create two work entry types at the same time with the same code in the same country",
        ):
            self.env['hr.work.entry.type'].create([
                {
                    'code': 'test456',
                    'name': "Test we type",
                    'country_id': country_be.id,
                },
                {
                    'code': 'test456',
                    'name': "Test we type",
                    'country_id': country_be.id,
                },
            ])

    def test_duplicate_work_entry_type_all_countries(self):
        self.env['hr.work.entry.type'].create({
            'code': 'test123',
            'name': "Test we type",
            'country_id': False,
        })
        with self.assertRaises(
            UserError,
            msg="It should not be possible to create two work entry types with the same code for all countries",
        ):
            self.env['hr.work.entry.type'].create({
                'code': 'test123',
                'name': "Test we type",
                'country_id': False,
            })

        with self.assertRaises(
            UserError,
            msg="It should not be possible to create two work entry types at the same time with the same code for all countries",
        ):
            self.env['hr.work.entry.type'].create([
                {
                    'code': 'test456',
                    'name': "Test we type",
                    'country_id': False,
                },
                {
                    'code': 'test456',
                    'name': "Test we type",
                    'country_id': False,
                },
            ])


    def test_time_rule_without_country_offers_active_company_types(self):
        country_be = self.env.ref('base.be')
        self.env.company.country_id = country_be
        generic_type = self.env['hr.work.entry.type'].create({'code': 'GENTEST', 'name': "Generic"})
        be_type = self.env['hr.work.entry.type'].create({'code': 'BETEST', 'name': "Belgian", 'country_id': country_be.id})
        rule = self.env['hr.time.rule'].create({
            'name': 'Shared rule',
            'company_id': False,
            'country_id': False,
            'condition_work_entry_type_ids': [(4, generic_type.id)],
        })
        self.assertFalse(rule.country_id)
        self.assertIn(be_type, rule.country_work_entry_type_ids,
            "A rule without company nor country should offer the time types of the active company's country")

