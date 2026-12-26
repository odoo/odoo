import re
from datetime import timedelta

from dateutil.relativedelta import relativedelta
from freezegun.api import freeze_time

from odoo import Command, fields
from odoo.tools.misc import clean_context

from odoo.addons.base.tests.common import BaseCommon


class TestStockValuationCommon(BaseCommon):
    _test_user_groups = (
        'stock.group_stock_user',
        'account.group_account_invoice',
    )

    _test_user_name = 'Stock Account User'

    @classmethod
    def _create_company(cls, **create_values):
        company = super()._create_company(**create_values)
        cls.env["account.chart.template"]._load(
            "generic_coa", company, install_demo=False
        )
        return company

    # HELPER
    def _create_account_move(self, move_type, product, quantity=1.0, price_unit=1.0, post=True, **kwargs):
        invoice_vals = {
            'partner_id': kwargs.get('partner_id', self.vendor.id),
            "move_type": move_type,
            "invoice_date": kwargs.get('invoice_date', fields.Date.today()),
            "invoice_line_ids": [],
            'company_id': kwargs.get('company_id', self.env.company.id),
            'currency_id': kwargs.get('currency_id', self.env.company.currency_id.id),
        }
        if kwargs.get('reversed_entry_id'):
            invoice_vals["reversed_entry_id"] = kwargs['reversed_entry_id']
        invoice = self.env["account.move"].create(invoice_vals)
        product_uom = kwargs.get('product_uom') or product.uom_id
        self.env["account.move.line"].create({
            'move_id': invoice.id,
            'display_type': kwargs.get('display_type', 'product'),
            'name': kwargs.get('name', 'test line'),
            'price_unit': price_unit,
            'quantity': quantity,
            'product_id': product.id,
            'product_uom_id': product_uom.id,
            'tax_ids': kwargs.get('tax_ids', [Command.clear()]),
            'analytic_distribution': kwargs.get('analytic_distribution', False),
        })
        if post:
            invoice.action_post()
        return invoice

    def _create_invoice(self, product=None, quantity=1.0, price_unit=None, post=True, **kwargs):
        return self._create_account_move("out_invoice", product, quantity, price_unit, post, **kwargs)

    def _create_bill(self, product=None, quantity=1.0, price_unit=None, post=True, **kwargs):
        return self._create_account_move("in_invoice", product, quantity, price_unit, post, **kwargs)

    def _create_credit_note(self, product, quantity=1.0, price_unit=1.0, post=True, **kwargs):
        move_type = kwargs.pop("move_type", "out_refund")
        return self._create_account_move(move_type, product, quantity, price_unit, post, **kwargs)

    def _create_account(self, name="Account", code='100101', account_type='asset_current', reconcile=False, company=None):
        company = company or self.company
        return self.env['account.account'].with_company(company.id).create({
            'name': name,
            'code': code,
            'account_type': account_type,
            'reconcile': reconcile,
        })

    def _refund(self, move_to_refund, quantity=None, post=True, is_modify=False):
        reversal = self.env['account.move.reversal'].with_context(active_ids=move_to_refund.ids, active_model='account.move').create({
            'journal_id': move_to_refund.journal_id.id,
        })
        action = reversal.reverse_moves(is_modify)
        credit_note = self.env['account.move'].browse(action['res_id'])
        if quantity:
            credit_note.line_ids.quantity = quantity
        if post:
            credit_note.action_post()
        return credit_note

    def _close(self, auto_post=True, at_date=None, company=None):
        company = company or self.company
        action = company.action_close_stock_valuation(at_date=at_date, auto_post=auto_post)
        return action['res_id'] and self.env['account.move'].browse(action['res_id'])

    def _use_price_diff(self):
<<<<<<< dbaa4adb2b7ec7044e5db52349b487a1b057b2cc
        # SETUP: account.account master-data -> sudo
        self.account_price_diff = self.env['account.account'].sudo().create({
            'name': 'Price Difference Account',
            'code': '100102',
            'account_type': 'asset_current',
        })
||||||| ffa31ba4ed3cf2a526278ecfbce7adf4baf406da
        self.account_price_diff = self.env['account.account'].create({
            'name': 'Price Difference Account',
            'code': '100102',
            'account_type': 'asset_current',
        })
=======
        self.account_price_diff = self._create_account(name="Price Difference Account", code='100102')
>>>>>>> d43d7995098a744ac6cf1016d9ae8944b011762e
        self.category_standard.property_price_difference_account_id = self.account_price_diff.id
        self.category_standard_auto.property_price_difference_account_id = self.account_price_diff.id
        return self.account_price_diff

    def _use_multi_currencies(self, rates=None):
        date_1 = fields.Date.today()
        date_2 = date_1 + relativedelta(days=1)
        date_3 = date_2 + relativedelta(days=1)
        rates = rates or [
            (fields.Date.to_string(date_1), 1),
            (fields.Date.to_string(date_2), 2),
            (fields.Date.to_string(date_3), 3),
        ]
        self.other_currency = self.setup_other_currency('EUR', rates=rates)
        return self.other_currency

    def _use_multi_warehouses(self):
        self.other_warehouse = self.env['stock.warehouse'].sudo().create({
            'name': 'Other Warehouse',
            'code': 'OWH',
            'company_id': self.company.id,
        })

    def _use_inventory_location_accounting(self):
<<<<<<< dbaa4adb2b7ec7044e5db52349b487a1b057b2cc
        # SETUP: account.account master-data -> sudo
        self.account_inventory = self.env['account.account'].sudo().create({
            'name': 'Inventory Account',
            'code': '100101',
            'account_type': 'asset_current',
        })
||||||| ffa31ba4ed3cf2a526278ecfbce7adf4baf406da
        self.account_inventory = self.env['account.account'].create({
            'name': 'Inventory Account',
            'code': '100101',
            'account_type': 'asset_current',
        })
=======
        self.account_inventory = self._create_account(name="Inventory Account")
>>>>>>> d43d7995098a744ac6cf1016d9ae8944b011762e
        inventory_locations = self.env['stock.location'].search([('usage', '=', 'inventory'), ('company_id', '=', self.company.id)])
        inventory_locations.valuation_account_id = self.account_inventory.id
        return self.account_inventory

    # Moves
    def _make_in_move(self,
            product,
            quantity,
            unit_cost=None,
            create_picking=False,
            company=None,
            auto_validate=True,
            **kwargs,
        ):
        """ Helper to create and validate a receipt move.

        :param product: Product to move
        :param quantity: Quantity to move
        :param unit_cost: Price unit
        :param create_picking: Create the picking containing the created move
        :param company: If set, the move is created in that company's context
            and warehouse defaults are resolved from that company's warehouse.
        :param auto_validate: Whether to automatically validate the created move/picking.
        :param **kwargs: stock.move fields that you can override
            ''location_id: origin location for the move
            ''location_dest_id: destination location for the move
            ''lot_ids: list of lot (split among the quantity)
            ''picking_type_id: picking type
            ''uom_id: Unit of measure
            ''owner_id: Consignment owner
        """
        env = self.env['stock.move'].with_company(company).env if company else self.env
        if company:
            warehouse = env['stock.warehouse'].search([('company_id', '=', company.id)], limit=1)
            default_dest = warehouse.lot_stock_id.id
            default_picking_type = warehouse.in_type_id.id
        else:
            default_dest = self.stock_location.id
            default_picking_type = self.picking_type_in.id

        product_qty = quantity
        if kwargs.get('uom_id'):
            uom = self.env['uom.uom'].browse(kwargs.get('uom_id'))
            product_qty = uom._compute_quantity(quantity, product.uom_id)
        move_vals = {
            'product_id': product.id,
            'location_id': kwargs.get('location_id', self.supplier_location.id),
            'location_dest_id': kwargs.get('location_dest_id', default_dest),
            'uom_id': kwargs.get('uom_id', self.uom.id),
            'product_uom_qty': quantity,
            'picking_type_id': kwargs.get('picking_type_id', default_picking_type),
        }
        if unit_cost:
            move_vals['value_manual'] = unit_cost * product_qty
            move_vals['price_unit'] = unit_cost
        else:
            move_vals['value_manual'] = product.standard_price * product_qty
        in_move = env['stock.move'].create(move_vals)

        if create_picking:
            picking = env['stock.picking'].create({
                'picking_type_id': in_move.picking_type_id.id,
                'location_id': in_move.location_id.id,
                'location_dest_id': in_move.location_dest_id.id,
                'owner_id': kwargs.get('owner_id', False),
                'partner_id': kwargs.get('partner_id', False),
                })
            in_move.picking_id = picking.id

        in_move._action_confirm()
        lot_ids = kwargs.get('lot_ids')
        if lot_ids:
            in_move.move_line_ids.unlink()
            in_move.move_line_ids = [Command.create({
                'location_id': self.supplier_location.id,
                'location_dest_id': in_move.location_dest_id.id,
                'quantity': quantity / len(lot_ids),
                'product_id': product.id,
                'lot_id': lot.id,
            }) for lot in lot_ids]
        else:
            in_move._action_assign()

        if not create_picking and kwargs.get('owner_id'):
            in_move.move_line_ids.owner_id = kwargs.get('owner_id')

        in_move.picked = True
        if auto_validate:
            if create_picking:
                picking.button_validate()
            else:
                in_move._action_done()

        return in_move

    def _make_out_move(self,
        product,
        quantity,
        force_assign=True,
        create_picking=False,
        company=None,
        auto_validate=True,
        **kwargs,
    ):
        """ Helper to create and validate a delivery move.

        :param product: Product to move
        :param quantity: Quantity to move
        :param force_assign: Bypass reservation to force the required quantity
        :param create_picking: Create the picking containing the created move
        :param company: If set, the move is created in that company's context
            and warehouse defaults are resolved from that company's warehouse.
        :param auto_validate: Whether to automatically validate the created move/picking.
        :param **kwargs: stock.move fields that you can override
            ''location_id: origin location for the move
            ''location_dest_id: destination location for the move
            ''lot_ids: list of lot (split among the quantity)
            ''picking_type_id: picking type
            ''uom_id: Unit of measure
            ''owner_id: Consignment owner
        """
        env = self.env['stock.move'].with_company(company).env if company else self.env
        if company:
            warehouse = env['stock.warehouse'].search([('company_id', '=', company.id)], limit=1)
            default_src = warehouse.lot_stock_id.id
            default_picking_type = warehouse.out_type_id.id
        else:
            default_src = self.stock_location.id
            default_picking_type = self.picking_type_out.id

        out_move = env['stock.move'].create({
            'product_id': product.id,
            'location_id': kwargs.get('location_id', default_src),
            'location_dest_id': kwargs.get('location_dest_id', self.customer_location.id),
            'uom_id': kwargs.get('uom_id', self.uom.id),
            'product_uom_qty': quantity,
            'picking_type_id': kwargs.get('picking_type_id', default_picking_type),
        })

        if create_picking:
            picking = env['stock.picking'].create({
                'picking_type_id': out_move.picking_type_id.id,
                'location_id': out_move.location_id.id,
                'location_dest_id': out_move.location_dest_id.id,
                })
            out_move.picking_id = picking.id

        out_move._action_confirm()
        out_move._action_assign()
        lot_ids = kwargs.get('lot_ids')
        if lot_ids:
            out_move.move_line_ids.unlink()
            out_move.move_line_ids = [Command.create({
                'location_id': out_move.location_id.id,
                'location_dest_id': self.customer_location.id,
                'quantity': quantity / len(lot_ids),
                'product_id': product.id,
                'lot_id': lot.id,
            }) for lot in lot_ids]
        elif force_assign:
            out_move.quantity = quantity
        out_move.picked = True
        if auto_validate:
            out_move._action_done()

        return out_move

    def _make_dropship_move(self,
        product,
        quantity,
        unit_cost=None,
        create_picking=False,
        company=None,
        **kwargs,
    ):
        kwargs.setdefault('location_dest_id', self.customer_location.id)
        return self._make_in_move(product, quantity, unit_cost, create_picking, company, **kwargs)

    def _make_return(self, move, quantity_to_return, to_refund=True):
        return_pick = move.picking_id._create_return()
        return_pick.move_ids.product_uom_qty = quantity_to_return
        return_pick.move_ids.to_refund = to_refund
        return_pick.button_validate()
        return return_pick.move_ids

    def _inventory(self, product, location=None, qty=1.0, inventory_mode=False, **kwargs):
        vals = {
            'product_id': product.id,
            'location_id': (location or self.stock_location).id,
            'inventory_quantity': qty,
            **kwargs,
        }
        quant = self.env['stock.quant']
        if inventory_mode:
            quant = quant.with_context(inventory_mode=True)
        return quant.create(vals)

    # Post move processing
    def _add_move_line(self, move, **kwargs):
        old_price_unit = move._get_price_unit()
        self.env['stock.move.line'].create({
            'move_id': move.id,
            'product_id': move.product_id.id,
            'uom_id': move.uom_id.id,
            'location_id': move.location_id.id,
            'location_dest_id': move.location_dest_id.id,
        } | kwargs)
        move.value_manual = old_price_unit * move.quantity

    def _set_quantity(self, move, quantity):
        """Helper function to retroactively change the quantity of a move.
           The total value of the product will be recomputed as a result,
           regardless of the valuation method."""
        price_unit = move._get_price_unit()
        move.quantity = quantity
        move.value_manual = price_unit * quantity

    # GETTER
    def _get_stock_valuation_move_lines(self):
        return self.env['account.move.line'].search([
            *self.env['account.move.line']._check_company_domain(self.company.id),
            ('account_id', '=', self.account_stock_valuation.id),
        ], order='date, id')

    def _get_stock_variation_move_lines(self):
        return self.env['account.move.line'].search([
            *self.env['account.move.line']._check_company_domain(self.company.id),
            ('account_id', '=', self.account_stock_variation.id),
        ], order='date, id')

    def _get_expense_move_lines(self):
        return self.env['account.move.line'].search([
            *self.env['account.move.line']._check_company_domain(self.company.id),
            ('account_id', '=', self.account_expense.id),
        ], order='date, id')

    def _url_extract_rec_id_and_model(self, url):
        # Extract model and record ID
        action_match = re.findall(r'action-([^/]+)', url)
        model_name = self.env.ref(action_match[0]).res_model
        rec_id = re.findall(r'/(\d+)$', url)[0]
        return rec_id, model_name

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        # To move to stock common later

        # Company
        cls.company = cls.env['res.company'].create({'name': 'Inventory Test Company'})
        cls.env["account.chart.template"]._load(
            "generic_coa", cls.company, install_demo=False
        )
        cls.company = cls.company.with_company(cls.company.id)
        cls.env = cls.env(context=dict(cls.env.context, allowed_company_ids=[cls.company.id]))

        cls.other_company = cls._create_company(name="Other Company")
        cls.branch = cls._create_company(name="Branch Company", parent_id=cls.company.id)

        # We use the admin on tour.
        cls.user_admin = cls.env.ref('base.user_admin')
        cls.user_admin.write({
            'company_id': cls.company.id,
            'company_ids': cls.company.ids,
        })
<<<<<<< dbaa4adb2b7ec7044e5db52349b487a1b057b2cc
        # The restricted test_user (see BaseCommon) is only a member of the main
        # company; the tests here run in cls.company, so grant it access too.
        if cls._test_user:
            cls._test_user.company_ids |= cls.company
        cls.inventory_user = cls._create_new_internal_user(name='Inventory User',
                                                           login='inventory_user',
                                                           groups='stock.group_stock_user',
                                                           company_id=cls.company.id)
||||||| ffa31ba4ed3cf2a526278ecfbce7adf4baf406da
        cls.inventory_user = cls._create_new_internal_user(name='Inventory User',
                                                           login='inventory_user',
                                                           groups='stock.group_stock_user',
                                                           company_id=cls.company.id)
=======
        cls.inventory_user = cls._create_new_internal_user(
            name='Inventory User',
            login='inventory_user',
            groups='stock.group_stock_user',
            company_id=cls.company.id,
        )

        # Partners
        cls.vendor = cls.env['res.partner'].create({
            'name': 'Test Vendor',
            'company_id': cls.company.id,
        })
>>>>>>> d43d7995098a744ac6cf1016d9ae8944b011762e
        cls.owner = cls._create_partner(name='Consignment Owner')

        # Warehouse & Locations
        cls.route_mto = cls.env.ref('stock.route_warehouse0_mto')
        cls.warehouse = cls.env['stock.warehouse'].search([('company_id', '=', cls.company.id)], limit=1)

        cls.stock_location = cls.warehouse.lot_stock_id
        cls.customer_location = cls.env.ref('stock.stock_location_customers')
        cls.supplier_location = cls.env.ref('stock.stock_location_suppliers')
        cls.inventory_location = cls.env['stock.location'].search([
            ('usage', '=', 'inventory'), ('company_id', '=', cls.company.id)
        ], limit=1)
        cls.shelf1 = cls.env['stock.location'].create({
            'name': 'Shelf 1',
            'usage': 'internal',
            'location_id': cls.warehouse.lot_stock_id.id,
        })

        cls.picking_type_in = cls.warehouse.in_type_id
        cls.picking_type_out = cls.warehouse.out_type_id

        # Units of Measure
        cls.uom = cls.env.ref('uom.product_uom_unit')
        cls.uom_pack_of_6 = cls.env['uom.uom'].create({
            'name': 'Pack of 6',
            'relative_uom_id': cls.uom.id,
            'relative_factor': 6.0,
        })

<<<<<<< dbaa4adb2b7ec7044e5db52349b487a1b057b2cc
        cls.vendor = cls.env['res.partner'].create({
            'name': 'Test Vendor',
            'company_id': cls.company.id,
        })
        cls.other_company = cls._create_company(name="Other Company")
        cls.branch = cls._create_company(name="Branch Company", parent_id=cls.company.id)
        # Several tests operate cross-company (other_company / branch); grant the
        # restricted test_user access to those companies too, otherwise the ORM
        # raises "Access to unauthorized or invalid companies."
        if cls._test_user:
            cls._test_user.company_ids |= cls.other_company | cls.branch

||||||| ffa31ba4ed3cf2a526278ecfbce7adf4baf406da
        cls.vendor = cls.env['res.partner'].create({
            'name': 'Test Vendor',
            'company_id': cls.company.id,
        })
        cls.other_company = cls._create_company(name="Other Company")
        cls.branch = cls._create_company(name="Branch Company", parent_id=cls.company.id)

=======
>>>>>>> d43d7995098a744ac6cf1016d9ae8944b011762e
        # Stock account
        cls.account_expense = cls.company.expense_account_id
        cls.account_stock_valuation = cls.company.account_stock_valuation_id
        cls.account_stock_variation = cls.account_stock_valuation.account_stock_variation_id
        cls.account_payable = cls.company.partner_id.property_account_payable_id
        cls.account_receivable = cls.company.partner_id.property_account_receivable_id
        cls.account_income = cls.company.income_account_id

        # Categories Creations.
        Category = cls.env['product.category']

        def _create_category(name, cost_method):
            category = Category.create({
                'name': name,
                'property_valuation': 'periodic',
                'property_cost_method': cost_method,
            })
            return category, category.copy({
                'name': f'{name} Auto',
                'property_valuation': 'real_time',
            })

        cls.category_standard, cls.category_standard_auto = _create_category('Standard', 'standard')
        cls.category_fifo, cls.category_fifo_auto = _create_category('Fifo', 'fifo')
        cls.category_avco, cls.category_avco_auto = _create_category('Avco', 'average')

        # Products Creations.
        # Clean context to avoid magic behavior later (e.g. copy with create_product_product to false)
        # Use a freeze time to avoid a conflict between moves and default product_value generated during create
        cls.product_common_vals = {
                    "standard_price": 10.0,
                    "list_price": 20.0,
                    "uom_id": cls.uom.id,
                    "is_storable": True,
                    }
        Product = cls.env['product.product']

        def _create_product(name, category=None):
            vals = {
                **cls.product_common_vals,
                'name': name,
            }
            if category:
                vals['categ_id'] = category.id
            return Product.create(vals).with_context(clean_context(cls.env.context))

        with freeze_time(fields.Datetime.now() - timedelta(seconds=10)):
            cls.product = _create_product("Storable Product")
            cls.product_standard = _create_product("Standard Product", cls.category_standard)
            cls.product_standard_auto = _create_product("Standard Product Auto", cls.category_standard_auto)
            cls.product_fifo = _create_product("Fifo Product", cls.category_fifo)
            cls.product_fifo_auto = _create_product("Fifo Product Auto", cls.category_fifo_auto)
            cls.product_avco = _create_product("Avco Product", cls.category_avco)
            cls.product_avco_auto = _create_product("Avco Product Auto", cls.category_avco_auto)
