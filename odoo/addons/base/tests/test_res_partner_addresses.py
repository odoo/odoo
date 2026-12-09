from odoo.addons.base.tests.test_ir_ui_view import ViewCase
from odoo.tests import tagged


class FormatAddressCase(ViewCase):
    def assertAddressView(self, model):
        # pe_partner_address_form
        address_arch = """<form><div class="o_address_format"><field name="city"/></div></form>"""
        address_view = self.View.create({
            'name': 'view',
            'model': model,
            'arch': address_arch,
            'priority': 900,
        })

        # view can be created without address_view
        form_arch = """<form><field name="id"/><div class="o_address_format"><field name="street"/></div></form>"""
        view = self.View.create({
            'name': 'view',
            'model': model,
            'arch': form_arch,
        })

        # default view, no address_view defined
        arch = self.env[model].get_view(view.id)['arch']
        self.assertIn('"street"', arch)
        self.assertNotIn('"city"', arch)

        # custom view, address_view defined
        self.env.company.country_id.address_view_id = address_view
        arch = self.env[model].get_view(view.id)['arch']
        self.assertNotIn('"street"', arch)
        self.assertIn('"city"', arch)
        self.assertRegex(arch, r'<form>.*<div class="o_address_format">.*</div>.*</form>')
        # no_address_format context
        arch = self.env[model].with_context(no_address_format=True).get_view(view.id)['arch']
        self.assertIn('"street"', arch)
        self.assertNotIn('"city"', arch)

        belgium = self.env.ref('base.be')
        france = self.env.ref('base.fr')

        belgium.address_view_id = None
        france.address_view_id = address_view

        company_a, company_b = self.env['res.company'].create([
            {'name': 'foo', 'country_id': belgium.id},
            {'name': 'bar', 'country_id': france.id},
        ])

        arch = self.env[model].with_company(company_a).get_view(view.id)['arch']
        self.assertIn('"street"', arch)
        self.assertNotIn('"city"', arch)

        arch = self.env[model].with_company(company_b).get_view(view.id)['arch']
        self.assertNotIn('"street"', arch)
        self.assertIn('"city"', arch)


@tagged('at_install', '-post_install')
class TestPartnerFormatAddress(FormatAddressCase):
    def test_address_view(self):
        self.env.company.country_id = self.env.ref('base.us')
        self.assertAddressView('res.partner')

    def test_display_name_address_formatting(self):
        france = self.env.ref('base.fr')

        partner = self.env['res.partner'].create({
            'name': 'John Doe',
            'street': '123 Main Street',
            'street2': '',
            'city': 'Paris',
            'country_id': france.id,
        })

        # Default display_name without context
        self.assertIn('John Doe', partner.display_name)

        # display_name with show_address context
        display_name = partner.with_context(show_address=True).display_name
        self.assertIn('123 Main Street', display_name)
        self.assertIn('Paris', display_name)
        self.assertNotIn('\n\n', display_name)

    def test_compute_address_fields(self):
        france = self.env.ref('base.fr')
        us = self.env.ref('base.us')
        california = self.env.ref('base.state_us_5')

        parent = self.env['res.partner'].create({
            'name': 'Acme Corp',
            'is_company': True,
            'street': '10  Main   St',
            'city': 'Paris',
            'zip': '75001',
            'country_id': france.id,
        })
        child = self.env['res.partner'].create({
            'name': 'Jane',
            'parent_id': parent.id,
            'street': '20 Oak Ave',
            'city': 'San Francisco',
            'zip': '94107',
            'state_id': california.id,
            'country_id': us.id,
        })
        no_country = self.env['res.partner'].create({
            'name': 'Bare Partner',
            'street': '1 Lone Rd',
        })
        (parent | child | no_country).invalidate_recordset([
            'address', 'address_inline', 'contact_address', 'contact_address_inline',
        ])

        self.assertEqual(parent.address, '10 Main St\n75001 Paris\nFrance')
        self.assertEqual(parent.address_inline, '10 Main St, 75001 Paris, France')
        self.assertEqual(parent.contact_address, '10 Main St\n75001 Paris\nFrance')
        self.assertEqual(parent.contact_address_inline, '10 Main St, 75001 Paris, France')

        self.assertEqual(child.address, '20 Oak Ave\nSan Francisco CA 94107\nUnited States')
        self.assertEqual(child.address_inline, '20 Oak Ave, San Francisco CA 94107, United States')
        self.assertEqual(child.contact_address, 'Acme Corp\n20 Oak Ave\nSan Francisco CA 94107\nUnited States')
        self.assertEqual(child.contact_address_inline, 'Acme Corp, 20 Oak Ave, San Francisco CA 94107, United States')

        self.assertEqual(no_country.address, '1 Lone Rd')
        self.assertEqual(no_country.address_inline, '1 Lone Rd')
        self.assertEqual(no_country.contact_address, '1 Lone Rd')
        self.assertEqual(no_country.contact_address_inline, '1 Lone Rd')
