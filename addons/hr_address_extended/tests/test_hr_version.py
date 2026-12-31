from odoo.tests import Form, TransactionCase


class TestHrVersion(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.country = cls.env.ref('base.us')
        cls.country.enforce_cities = True
        cls.state = cls.env['res.country.state'].create({
            'name': 'Kiwi Land',
            'code': 'KWL',
            'country_id': cls.country.id,
        })
        cls.city = cls.env['res.city'].create({
            'name': 'Kiwi center',
            'country_id': cls.country.id,
            'state_id': cls.state.id,
            'zipcode': '88800',
        })

    # Testing the form fields correctly populate even before saving (onchange triggers as expected):
    # 1. New employee form (no record)
    def test_onchange_private_city_id_fills_state_new_employee(self):
        with Form(self.env['hr.employee']) as employee_form:
            employee_form.name = 'Marzia'
            employee_form.private_country_id = self.country
            employee_form.private_city_id = self.city
            self.assertEqual(employee_form.private_state_id, self.state)
            self.assertEqual(employee_form.private_city, self.city.name)
            self.assertEqual(employee_form.private_zip, self.city.zipcode)

    # 2. Changes to existing employee through form (not yet saved)
    def test_onchange_private_city_id_fills_state_existing_employee(self):
        employee = self.env['hr.employee'].create({
            'name': 'Felix',
            'private_country_id': self.country.id,
        })
        with Form(employee) as employee_form:
            employee_form.private_city_id = self.city
            self.assertEqual(employee_form.private_state_id, self.state)
            self.assertEqual(employee_form.private_city, self.city.name)
            self.assertEqual(employee_form.private_zip, self.city.zipcode)

    # regression test: the write() path should correctly trigger _inverse_private_city_id()
    def test_write_private_city_id_fills_state(self):
        employee = self.env['hr.employee'].create({'name': 'Edgar'})
        employee.private_city_id = self.city
        self.assertEqual(employee.private_state_id, self.state)
        self.assertEqual(employee.private_city, self.city.name)
        self.assertEqual(employee.private_zip, self.city.zipcode)

    def test_city_without_zipcode_keeps_typed_zip(self):
        city_without_zip = self.city.copy({'name': 'Kiwi suburb', 'zipcode': False})
        employee = self.env['hr.employee'].create({
            'name': 'Olive',
            'private_country_id': self.country.id,
            'private_city_id': city_without_zip.id,
            'private_zip': '94105',
        })
        self.assertEqual(employee.private_zip, '94105')

        employee.write({'private_city_id': self.city.id})
        self.assertEqual(employee.private_zip, '88800', "The zip code of the city replaces the typed one")

        employee.write({'private_city_id': city_without_zip.id, 'private_zip': '94107'})
        self.assertEqual(employee.private_city, 'Kiwi suburb')
        self.assertEqual(employee.private_zip, '94107')

    def test_onchange_city_without_zipcode_keeps_typed_zip(self):
        city_without_zip = self.city.copy({'name': 'Kiwi suburb', 'zipcode': False})
        with Form(self.env['hr.employee']) as employee_form:
            employee_form.name = 'Olive'
            employee_form.private_country_id = self.country
            employee_form.private_zip = '94105'
            employee_form.private_city_id = city_without_zip
            self.assertEqual(employee_form.private_zip, '94105')
        self.assertEqual(employee_form.record.private_zip, '94105')
