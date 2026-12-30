from odoo.fields import Command
from odoo.tests import HttpCase, tagged

from odoo.addons.l10n_ar.tests.common import TestArCommon
from odoo.addons.website_sale.tests.common import MockRequest


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nArWebsiteSale(TestArCommon):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        # Set up Argentina-specific test company and website
        cls.ar_company = cls.company_data['company']
        cls.ar_website = cls.env['website'].create({
            'name': 'AR Website',
            'company_id': cls.ar_company.id,
        })

        # Create a base product template with default tax
        cls.product_1 = cls.env['product.template'].create({
            'name': 'Product 1',
            'is_published': True,
            'list_price': 1000,
            'taxes_id': cls.env['account.chart.template'].ref('ri_tax_vat_21_ventas'),
        })

        # Create color attribute and values
        cls.color_attribute = cls.env['product.attribute'].create({
            'name': 'Color',
            'display_type': 'color',
        })
        cls.color_white, cls.color_black = cls.env['product.attribute.value'].create([{
            'name': 'White',
            'html_color': '#FFFFFF',
            'attribute_id': cls.color_attribute.id,
        }, {
            'name': 'Black',
            'html_color': '#000000',
            'attribute_id': cls.color_attribute.id,
        }])

    def assertDictContains(self, actual_dict, expected_subset):
        """Assert that actual_dict contains all key-value pairs from expected_subset."""
        for key, expected_value in expected_subset.items():
            self.assertEqual(actual_dict.get(key), expected_value)

    def _get_combination_info(self, product_id=None, quantity=1):
        """Helper method to retrieve combination info for a product."""
        with MockRequest(self.env, website=self.ar_website) as request:
            return self.product_1._get_additional_combination_info(
                product_or_template=product_id or self.product_1,
                quantity=quantity,
                uom=self.uom_unit,
                website=self.ar_website,
                pricelist=request.pricelist,
                fiscal_position=request.fiscal_position,
            )

    def test_default_website_sale_legal_values(self):
        """Ensure legal default values are applied on AR website."""
        self.assertEqual(self.ar_website.l10n_ar_website_sale_show_both_prices, True)
        self.assertEqual(self.ar_website.show_line_subtotals_tax_selection, 'tax_included')

    def test_price_calculation_with_tax_changes(self):
        """Test list price and tax excluded price calculations for various tax setups."""
        with self.subTest(scenario="Single 21% VAT - tax excluded"):
            combo = self._get_combination_info()
            self.assertDictContains(combo, {
                'list_price': 1210.00,  # 1000 + 21%
                'l10n_ar_price_tax_excluded': 1000.00,
            })

        with self.subTest(scenario="Mixed taxes - 10.5% excluded + 27% included"):
            AccountChartTemplate = self.env['account.chart.template']
            tax_27_included = AccountChartTemplate.ref('ri_tax_vat_27_ventas')
            tax_10_5_excluded = AccountChartTemplate.ref('ri_tax_vat_10_ventas')

            tax_27_included.price_include = True
            tax_10_5_excluded.price_include = False

            self.product_1.taxes_id = tax_27_included + tax_10_5_excluded
            combo = self._get_combination_info()
            self.assertDictContains(combo, {
                'list_price': 1082.68,                 # Computed price including all taxes
                'l10n_ar_price_tax_excluded': 787.40,  # Reverse calculated base price
            })

    def test_price_calculation_with_pricelist_rules(self):
        """Check that pricelist rules are taken into account."""
        self.pricelist = self._enable_pricelists()
        self.pricelist.update({
            'website_id': self.ar_website.id,
            'item_ids': [
                Command.create({
                    'compute_price': 'fixed',
                    'fixed_price': 888.0,
                    'min_quantity': 5.0,
                    'applied_on': '1_product',
                    'product_tmpl_id': self.product_1.id,
                }),
                Command.create({
                    'compute_price': 'discount',
                    'price_surcharge': 2.0,
                    'applied_on': '3_global',
                }),
            ],
        })

        info_qty_3 = self._get_combination_info(quantity=3)
        self.assertEqual(info_qty_3['l10n_ar_price_tax_excluded'], 1002.0)

        info_qty_5 = self._get_combination_info(quantity=5)
        self.assertEqual(info_qty_5['l10n_ar_price_tax_excluded'], 888.0)

    def test_product_variant_prices_with_attributes(self):
        """Test variant-specific price calculation with color attribute values."""
        self.product_1.taxes_id = self.env['account.chart.template'].ref('ri_tax_vat_21_ventas')

        # Add attribute line and values to product template
        attribute_line = self.env['product.template.attribute.line'].create({
            'product_tmpl_id': self.product_1.id,
            'attribute_id': self.color_attribute.id,
            'value_ids': [(6, 0, [self.color_white.id, self.color_black.id])]
        })

        # Set price extras for each variant
        attribute_line.product_template_value_ids[0].price_extra = 100  # White
        attribute_line.product_template_value_ids[1].price_extra = 200  # Black

        white_variant = self.product_1.product_variant_ids[0]
        black_variant = self.product_1.product_variant_ids[1]

        with self.subTest(scenario="White variant with 100 extra + 21% VAT"):
            combo = self._get_combination_info(product_id=white_variant)
            self.assertDictContains(combo, {
                'list_price': 1331.00,                # (1000+100) + 21%
                'l10n_ar_price_tax_excluded': 1100.00,
            })

        with self.subTest(scenario="Black variant with 200 extra + 21% VAT"):
            combo = self._get_combination_info(product_id=black_variant)
            self.assertDictContains(combo, {
                'list_price': 1452.00,                # (1000+200) + 21%
                'l10n_ar_price_tax_excluded': 1200.00,
            })

    def test_dni_required_above_final_consumer_limit(self):
        """Strictly above the limit a DNI is required, and the checkout says why."""
        ar, step = self.env.ref('base.ar'), self.env['website.checkout.step']
        buyer = self.env['res.partner'].create({'name': "Juan Perez", 'country_id': ar.id})
        cart = self.env['sale.order'].sudo().create({
            'partner_id': buyer.id,
            'website_id': self.ar_website.id,
            'order_line': [Command.create({'product_id': self.product_1.product_variant_id.id})],
        })
        self.ar_company.l10n_ar_final_consumer_limit = cart.amount_total
        self.assertFalse(buyer._get_portal_additional_identifiers(ar, order_sudo=cart)[1])

        self.ar_company.l10n_ar_final_consumer_limit = cart.amount_total - 0.01
        self.assertEqual(buyer._get_portal_additional_identifiers(ar, order_sudo=cart)[1], {'AR_DNI'})
        self.assertIn("order requires", step._get_billing_address_alert(cart))
        buyer.additional_identifiers = {'AR_DNI': '12345678'}
        self.assertNotIn("identification", step._get_billing_address_alert(cart))

    def test_final_consumer_limit_converts_order_currency(self):
        """A USD cart on an ARS company is compared to the limit in ARS."""
        ar = self.env.ref('base.ar')
        usd = self.setup_other_currency('USD', rates=[('2015-01-01', 0.001)])
        buyer = self.env['res.partner'].create({'name': "Juan Perez", 'country_id': ar.id})
        cart = self.env['sale.order'].sudo().create({
            'partner_id': buyer.id,
            'website_id': self.ar_website.id,
            'pricelist_id': self.env['product.pricelist'].create({'name': "USD", 'currency_id': usd.id}).id,
            'order_line': [Command.create({'product_id': self.product_1.product_variant_id.id})],
        })
        self.assertEqual(cart.currency_id, usd)
        self.assertEqual(self.ar_company.currency_id, self.env.ref('base.ARS'))
        amount_ars = cart.amount_total * 1000
        self.ar_company.l10n_ar_final_consumer_limit = amount_ars
        self.assertFalse(buyer._get_portal_additional_identifiers(ar, order_sudo=cart)[1])
        self.ar_company.l10n_ar_final_consumer_limit = amount_ars - 1
        self.assertEqual(buyer._get_portal_additional_identifiers(ar, order_sudo=cart)[1], {'AR_DNI'})

    def test_shop_prices_with_variant_pricelist_rule(self):
        """Both shop prices use the rule set on the variant the product page opens on."""
        self.pricelist = self._enable_pricelists()
        self.env['product.template.attribute.line'].create({
            'product_tmpl_id': self.product_1.id,
            'attribute_id': self.color_attribute.id,
            'value_ids': [Command.set([self.color_white.id, self.color_black.id])],
        })
        self.pricelist.update({
            'website_id': self.ar_website.id,
            'item_ids': [Command.create({
                'compute_price': 'fixed',
                'fixed_price': 800.0,
                'applied_on': '0_product_variant',
                'product_id': self.product_1._get_first_possible_variant_id(),
            })],
        })
        with MockRequest(
            self.env, website=self.ar_website, website_sale_current_pl=self.pricelist.id,
        ) as request:
            prices = self.product_1._get_sales_prices(
                request.pricelist, request.fiscal_position, self.ar_website,
            )[self.product_1.id]
        self.assertDictContains(prices, {
            'price_reduce': 968.0,  # 800 + 21%
            'l10n_ar_price_tax_excluded': 800.0,
        })


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nArWebsiteSaleCheckout(TestArCommon, HttpCase):

    def test_hidden_arca_responsibility_is_defaulted(self):
        """A hidden ARCA Responsibility follows the country, a shown one defaults to CF."""
        website = self.env['website'].sudo().create({
            'name': 'AR Website',
            'company_id': self.company_data['company'].id,
            'domain': self.base_url(),
        })
        self.env.ref('website_sale.address_b2b').sudo().active = False
        product = self.env['product.product'].sudo().create({
            'name': 'Product', 'list_price': 100, 'is_published': True,
        })
        user = self._create_new_portal_user()
        cart = self.env['sale.order'].sudo().create({
            'partner_id': user.partner_id.id,
            'website_id': website.id,
            'order_line': [Command.create({'product_id': product.id})],
        })
        self.authenticate(user.login, user.login, session_extra={'sale_order_id': cart.id})
        page = self.url_open(f'/shop/address?partner_id={user.partner_id.id}&address_type=billing').text
        self.assertNotIn('name="l10n_ar_afip_responsibility_type_id"', page)

        cf = self.env.ref('l10n_ar.res_CF')
        res = self.url_open('/shop/address/submit', data={
            'csrf_token': self.csrf_token(),
            'partner_id': user.partner_id.id,
            'address_type': 'billing',
            'name': "Juan Perez",
            'email': 'juan@example.com',
            'phone': '+541112345678',
            'street': "Calle Falsa 123",
            'city': "Rosario",
            'zip': '2000',
            'country_id': self.env.ref('base.ar').id,
            'state_id': self.env.ref('base.state_ar_s').id,
        }).json()
        self.assertNotIn('invalid_fields', res)
        self.assertEqual(user.partner_id.l10n_ar_afip_responsibility_type_id, cf)

        user.partner_id.l10n_ar_afip_responsibility_type_id = False
        self.env.ref('website_sale.address_b2b').sudo().active = True
        page = self.url_open(f'/shop/address?partner_id={user.partner_id.id}&address_type=billing').text
        self.assertRegex(page, rf'value="{cf.id}"\s+selected')
