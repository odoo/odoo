# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json

from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged('at_install', '-post_install')
class TestIrDefault(TransactionCase):

    def test_defaults(self):
        """ check the mechanism of user-defined defaults """
        companyA = self.env.company
        companyB = companyA.create({'name': 'CompanyB'})
        user1 = self.env.user
        user2 = user1.create({'name': 'u2', 'login': 'u2',
            'group_ids': [(4, self.ref('base.group_user')), (4, self.ref('base.group_partner_manager'))]})
        user3 = user1.create({'name': 'u3', 'login': 'u3',
                              'company_id': companyB.id,
                              'company_ids': companyB.ids})

        # create some default value for some model
        IrDefault1 = self.env['ir.default']
        IrDefault2 = IrDefault1.with_user(user2)
        IrDefault3 = IrDefault1.with_user(user3)

        # set a default value for all users
        IrDefault1.search([('field_id.model', '=', 'res.partner')]).unlink()
        IrDefault1.set('res.partner', 'ref', 'GLOBAL', user_id=False, company_id=False)
        self.assertEqual(IrDefault1._get_model_defaults('res.partner'), {'ref': 'GLOBAL'},
                         "Can't retrieve the created default value for all users.")
        self.assertEqual(IrDefault2._get_model_defaults('res.partner'), {'ref': 'GLOBAL'},
                         "Can't retrieve the created default value for all users.")
        self.assertEqual(IrDefault3._get_model_defaults('res.partner'), {'ref': 'GLOBAL'},
                         "Can't retrieve the created default value for all users.")

        # set a default value for current company (behavior of 'set default' from debug mode)
        IrDefault1.set('res.partner', 'ref', 'COMPANY', user_id=False, company_id=True)
        self.assertEqual(IrDefault1._get_model_defaults('res.partner'), {'ref': 'COMPANY'},
                         "Can't retrieve the created default value for company.")
        self.assertEqual(IrDefault2._get_model_defaults('res.partner'), {'ref': 'COMPANY'},
                         "Can't retrieve the created default value for company.")
        self.assertEqual(IrDefault3._get_model_defaults('res.partner'), {'ref': 'GLOBAL'},
                         "Unexpected default value for company.")

        # set a default value for current user (behavior of 'set default' from debug mode)
        IrDefault2.set('res.partner', 'ref', 'USER', user_id=True, company_id=True)
        self.assertEqual(IrDefault1._get_model_defaults('res.partner'), {'ref': 'COMPANY'},
                         "Can't retrieve the created default value for user.")
        self.assertEqual(IrDefault2._get_model_defaults('res.partner'), {'ref': 'USER'},
                         "Unexpected default value for user.")
        self.assertEqual(IrDefault3._get_model_defaults('res.partner'), {'ref': 'GLOBAL'},
                         "Unexpected default value for company.")

        # check default values on partners
        default1 = IrDefault1.env['res.partner'].default_get(['ref']).get('ref')
        self.assertEqual(default1, 'COMPANY', "Wrong default value.")
        default2 = IrDefault2.env['res.partner'].default_get(['ref']).get('ref')
        self.assertEqual(default2, 'USER', "Wrong default value.")
        default3 = IrDefault3.env['res.partner'].default_get(['ref']).get('ref')
        self.assertEqual(default3, 'GLOBAL', "Wrong default value.")

    def test_conditions(self):
        """ check user-defined defaults with condition """
        IrDefault = self.env['ir.default']

        # default without condition
        IrDefault.search([('field_id.model', '=', 'res.partner')]).unlink()
        IrDefault.set('res.partner', 'ref', 'X')
        self.assertEqual(IrDefault._get_model_defaults('res.partner'),
                         {'ref': 'X'})
        self.assertEqual(IrDefault._get_model_defaults('res.partner', condition='name=Agrolait'),
                         {})

        # default with a condition
        IrDefault.search([('field_id.model', '=', 'res.partner')]).unlink()
        IrDefault.set('res.partner', 'street', 'X')
        IrDefault.set('res.partner', 'street', 'Mr', condition='name=Mister')
        self.assertEqual(IrDefault._get_model_defaults('res.partner'),
                         {'street': 'X'})
        self.assertEqual(IrDefault._get_model_defaults('res.partner', condition='name=Miss'),
                         {})
        self.assertEqual(IrDefault._get_model_defaults('res.partner', condition='name=Mister'),
                         {'street': 'Mr'})

    def test_invalid(self):
        """ check error cases with 'ir.default' """
        IrDefault = self.env['ir.default']
        with self.assertRaises(ValidationError):
            IrDefault.set('unknown_model', 'unknown_field', 42)
        with self.assertRaises(ValidationError):
            IrDefault.set('res.partner', 'unknown_field', 42)
        with self.assertRaises(ValidationError):
            IrDefault.set('res.partner', 'type', 'invalid_type')
        with self.assertRaises(ValidationError):
            IrDefault.set('res.partner', 'partner_latitude', 'foo')
        with self.assertRaises(ValidationError):
            IrDefault.set('res.partner', 'color', 2147483648)

    def test_removal(self):
        """ check defaults for many2one with their value being removed """
        IrDefault = self.env['ir.default']
        IrDefault.search([('field_id.model', '=', 'res.partner')]).unlink()

        # set a record as a default value
        country_id = self.env['res.country'].create({'name': 'country', 'code': 'ZZ'})
        IrDefault.set('res.partner', 'country_id', country_id.id)
        self.assertEqual(IrDefault._get_model_defaults('res.partner'), {'country_id': country_id.id})

        # delete the record, and check the presence of the default value
        country_id.unlink()
        self.assertEqual(IrDefault._get_model_defaults('res.partner'), {})

    def test_multi_company_defaults(self):
        """Check defaults in multi-company environment."""
        company_a = self.env["res.company"].create({"name": "C_A"})
        company_b = self.env["res.company"].create({"name": "C_B"})
        company_a_b = (company_a + company_b)
        company_b_a = (company_b + company_a)
        multi_company_user = self.env['res.users'].create({
            'name': 'u2', 'login': 'u2',
            'company_id': company_a.id,
            'company_ids': company_a_b.ids,
            'group_ids': [(4, self.ref('base.group_user')), (4, self.ref('base.group_partner_manager'))],
        })
        IrDefault = self.env["ir.default"].with_user(multi_company_user)
        IrDefault.with_context(allowed_company_ids=company_a.ids).set(
            'res.partner', 'ref', 'CADefault', user_id=True, company_id=True)
        IrDefault.with_context(allowed_company_ids=company_b.ids).set(
            'res.partner', 'ref', 'CBDefault', user_id=True, company_id=True)
        self.assertEqual(
            IrDefault._get_model_defaults('res.partner')['ref'],
            'CADefault',
        )
        self.assertEqual(
            IrDefault.with_context(allowed_company_ids=company_a.ids)._get_model_defaults('res.partner')['ref'],
            'CADefault',
        )
        self.assertEqual(
            IrDefault.with_context(allowed_company_ids=company_b.ids)._get_model_defaults('res.partner')['ref'],
            'CBDefault',
        )
        self.assertEqual(
            IrDefault.with_context(allowed_company_ids=company_a_b.ids)._get_model_defaults('res.partner')['ref'],
            'CADefault',
        )
        self.assertEqual(
            IrDefault.with_context(allowed_company_ids=company_b_a.ids)._get_model_defaults('res.partner')['ref'],
            'CBDefault',
        )

    def test_ir_default_field(self):
        user = self.env.user.create({'name': 'u2', 'login': 'u2',
            'group_ids': [(4, self.ref('base.group_user')), (4, self.ref('base.group_partner_manager'))]})
        IrDefault = self.env['ir.default']
        field_id = self.env['ir.model.fields']._get('res.partner', 'ref').id
        field = self.env['res.partner']._fields['ref']
        with self.assertRaises(AccessError):
            # cannot create global defaults as non-system user
            IrDefault.with_user(user).create({'field_id': field_id, 'json_value': '"test"'})
        # can create a default
        IrDefault.with_user(user).create({'field_id': field_id, 'json_value': '"test"', 'user_id': user.id}).unlink()

        # the user cannot add a default if they cannot create records
        access = self.env['ir.access'].search([('for_create', '=', True), ('model_id.model', '=', 'res.partner')])
        access.active = False
        with self.assertRaises(AccessError):
            IrDefault.with_user(user).create({'field_id': field_id, 'json_value': '"test"', 'user_id': user.id})
        access.active = True

        self.patch(field, 'groups', 'base.group_system')
        # the user cannot create a default
        with self.assertRaises(AccessError):
            IrDefault.with_user(user).create({'field_id': field_id, 'json_value': '"test"', 'user_id': user.id})
        # the admin can create such a default
        user_default = IrDefault.create({'field_id': field_id, 'json_value': '"test"', 'user_id': user.id})
        # the user cannot change such a default
        with self.assertRaises(AccessError):
            user_default.with_user(user).write({'json_value': '"myval"'})

    def test_json_format_invalid(self):
        """ check the _check_json_format constraint """
        IrDefault = self.env['ir.default']
        field_id = self.env['ir.model.fields'].search([('model', '=', 'res.partner'), ('name', '=', 'ref')])
        with self.assertRaises(ValidationError):
            IrDefault.create({
                'field_id': field_id.id,
                'json_value': '{"name":"John", }',
            })

    def test_typed_values(self):
        """ check that the default value can be set with a field matching its type """
        IrDefault = self.env['ir.default']
        belgium = self.env.ref('base.be')
        invoice_type = self.env['ir.model.fields']._get('res.partner', 'type').selection_ids.filtered(
            lambda s: s.value == 'invoice')
        for model_name, field_name, value_field, value, json_value in [
            ('res.partner', 'active', 'boolean_value', False, 'false'),
            ('res.partner', 'color', 'integer_value', 7, '7'),
            ('res.partner', 'partner_latitude', 'float_value', 50.5, '50.5'),
            ('res.partner', 'ref', 'char_value', 'Référence', '"Référence"'),
            ('res.country', 'address_format', 'text_value', 'a\nb', '"a\\nb"'),
            ('res.partner', 'comment', 'html_value', '<p>Hello</p>', '"<p>Hello</p>"'),
            ('res.currency.rate', 'name', 'date_value', '2026-01-31', '"2026-01-31"'),
            ('ir.cron', 'nextcall', 'datetime_value', '2026-01-31 10:30:00', '"2026-01-31 10:30:00"'),
            ('res.partner', 'type', 'selection_value', invoice_type.id, '"invoice"'),
            ('res.partner', 'country_id', 'many2one_value', f'res.country,{belgium.id}', str(belgium.id)),
        ]:
            with self.subTest(field_name=field_name):
                field = self.env['ir.model.fields']._get(model_name, field_name)
                # create with the typed value only, as done by the form view
                default = IrDefault.create({'field_id': field.id, value_field: value})
                self.assertEqual(default.value_field_to_show, value_field)
                self.assertEqual(default.json_value, json_value)
                self.assertEqual(IrDefault._get(model_name, field_name), json.loads(json_value))

                # the typed value is decoded from json_value
                default.invalidate_recordset()
                self.assertEqual(default._typed_value_to_json(value_field, default[value_field]), json_value)

        default = IrDefault.search([('field_id.name', '=', 'country_id'), ('field_id.model', '=', 'res.partner')], limit=1)
        self.assertEqual(default.many2one_value, belgium)
        self.assertEqual(default.related_model_id.model, 'res.country')

    def test_value_display(self):
        """ check the human-readable value shown in the list view """
        IrDefault = self.env['ir.default']
        belgium = self.env.ref('base.be')
        invoice_type = self.env['ir.model.fields']._get('res.partner', 'type').selection_ids.filtered(
            lambda s: s.value == 'invoice')
        for field_name, value, display in [
            ('active', False, 'No'),
            ('color', 7, '7'),
            ('comment', '<p>Hello</p>', 'Hello'),
            ('type', 'invoice', invoice_type.name),
            ('country_id', belgium.id, belgium.display_name),
            ('country_id', False, ''),
            ('category_id', [1], '[1]'),  # no typed field: raw JSON
        ]:
            with self.subTest(field_name=field_name, value=value):
                field = self.env['ir.model.fields']._get('res.partner', field_name)
                default = IrDefault.new({'field_id': field.id, 'json_value': json.dumps(value)})
                self.assertEqual(default.value_display, display)

    def test_typed_value_write(self):
        """ check that writing the typed value updates json_value """
        IrDefault = self.env['ir.default']
        IrDefault.set('res.partner', 'color', 3)
        default = IrDefault.search([('field_id.name', '=', 'color'), ('field_id.model', '=', 'res.partner')])
        self.assertEqual(default.integer_value, 3)

        default.integer_value = 5
        self.assertEqual(default.json_value, '5')
        self.assertEqual(IrDefault._get_model_defaults('res.partner')['color'], 5)

    def test_typed_value_fallback(self):
        """ check that types without a typed field are edited in JSON """
        IrDefault = self.env['ir.default']
        for field_name in ('lang', 'category_id'):  # dynamic selection, many2many
            with self.subTest(field_name=field_name):
                field = self.env['ir.model.fields']._get('res.partner', field_name)
                default = IrDefault.new({'field_id': field.id})
                self.assertEqual(default.value_field_to_show, 'json_value')

    def test_value_display_other_company(self):
        """ check that a many2one default of another company is displayed """
        company_b = self.env['res.company'].create({'name': 'CompanyB'})
        partner_b = self.env['res.partner'].create({'name': 'Partner B', 'company_id': company_b.id})
        field = self.env['ir.model.fields']._get('res.partner', 'parent_id')
        default = self.env['ir.default'].create({
            'field_id': field.id,
            'json_value': json.dumps(partner_b.id),
            'company_id': company_b.id,
        })
        self.env.invalidate_all()
        admin = self.env.ref('base.user_admin')
        default = default.with_user(admin).with_context(allowed_company_ids=admin.company_id.ids)
        self.assertEqual(default.value_display, 'Partner B')

    def test_value_company(self):
        """ check that a many2one default belongs to the default's company """
        company_a = self.env.company
        company_b = self.env['res.company'].create({'name': 'CompanyB'})
        partner_a = self.env['res.partner'].create({'name': 'Partner A', 'company_id': company_a.id})
        field = self.env['ir.model.fields']._get('res.partner', 'parent_id')
        IrDefault = self.env['ir.default']
        # same company, or no company on the default: OK
        IrDefault.create({'field_id': field.id, 'json_value': json.dumps(partner_a.id), 'company_id': company_a.id})
        IrDefault.create({'field_id': field.id, 'json_value': json.dumps(partner_a.id)})
        # another company: KO
        with self.assertRaises(ValidationError):
            IrDefault.create({'field_id': field.id, 'json_value': json.dumps(partner_a.id), 'company_id': company_b.id})
