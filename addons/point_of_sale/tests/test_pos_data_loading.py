# Part of Odoo. See LICENSE file for full copyright and licensing details.

import odoo
from odoo import Command, fields
from odoo.addons.point_of_sale.tests.common import CommonPosTest


@odoo.tests.tagged('post_install', '-at_install')
class TestPosDataLoading(CommonPosTest):
    # Tests for the POS data loading architecture.

    def _get_session(self):
        self.pos_config_usd.open_ui()
        return self.pos_config_usd.current_session_id

    def test_load_data_response_structure(self):
        """load_data() must return fields, relations, dependencies and records for every model."""
        session = self._get_session()
        data = session.load_data()

        self.assertTrue(data, "load_data() should return a non-empty dict")
        for model_name, model_data in data.items():
            self.assertIn('fields', model_data,
                f"[{model_name}] Missing 'fields' key")
            self.assertIn('relations', model_data,
                f"[{model_name}] Missing 'relations' key")
            self.assertIn('records', model_data,
                f"[{model_name}] Missing 'records' key")
            self.assertIsInstance(model_data['records'], list,
                f"[{model_name}] 'records' should be a list")

    def test_load_data_pos_session_and_config_present(self):
        """pos.session and pos.config must always be present in the response."""
        session = self._get_session()
        data = session.load_data()

        self.assertIn('pos.session', data)
        self.assertIn('pos.config', data)
        self.assertTrue(data['pos.session']['records'],
            "pos.session should have at least one record")
        self.assertTrue(data['pos.config']['records'],
            "pos.config should have at least one record")

    def test_load_data_relations_contain_relational_fields(self):
        """Relations metadata must include many2one/one2many/many2many field entries."""
        session = self._get_session()
        data = session.load_data()

        product_relations = data['product.product']['relations']
        relational_types = {v['type'] for v in product_relations.values()}
        self.assertTrue(
            relational_types & {'many2one', 'one2many', 'many2many'},
            "product.product relations should contain relational field types"
        )

    def test_load_data_relations_many2one_has_ondelete(self):
        """Many2one relation entries should carry the ondelete attribute when set."""
        session = self._get_session()
        data = session.load_data()

        # product.template.categ_id is many2one with ondelete defined
        product_relations = data['product.template']['relations']
        categ_rel = product_relations.get('categ_id')
        self.assertIsNotNone(categ_rel, "product.template should have 'categ_id' in relations")
        self.assertEqual(categ_rel['type'], 'many2one')
        self.assertIn('ondelete', categ_rel,
            "many2one relation with ondelete should expose 'ondelete' key")

    # -------------------------------------------------------------------------
    # only_records mode
    # -------------------------------------------------------------------------

    def test_load_data_only_records_flat_structure(self):
        """only_records=True must return a flat {model: [list]} dict without metadata."""
        session = self._get_session()
        data = session.load_data({'only_records': True})

        self.assertTrue(data)
        for model_name, records in data.items():
            self.assertIsInstance(records, list)

    def test_load_data_only_records_contains_session(self):
        """only_records=True must still include pos.session and pos.config records."""
        session = self._get_session()
        data = session.load_data({'only_records': True})

        self.assertIn('pos.session', data)
        self.assertIn('pos.config', data)
        self.assertTrue(data['pos.session'])
        self.assertTrue(data['pos.config'])

    # -------------------------------------------------------------------------
    # write_date always present
    # -------------------------------------------------------------------------

    def test_load_data_write_date_always_present(self):
        """write_date must be included in every loaded record for every model (except ir.ui.view)."""
        session = self._get_session()
        data = session.load_data({'only_records': True})

        for model_name, records in data.items():
            if model_name == 'ir.ui.view':
                continue
            for record in records:
                self.assertIn('write_date', record,
                    f"[{model_name}] record id={record.get('id')} is missing 'write_date'")

    # -------------------------------------------------------------------------
    # Selective model loading via 'models'
    # -------------------------------------------------------------------------

    def test_load_data_models_filter_limits_records(self):
        """Passing 'models' should return records only for the requested models;
        other models are present with empty records."""
        session = self._get_session()
        data = session.load_data({'models': ['product.product']})

        # Requested model should have records
        self.assertIn('product.product', data)
        # Every model in the response must have metadata keys
        for model_name, model_data in data.items():
            if model_name != 'product.product':
                self.assertEqual(model_data['records'], [],
                    f"[{model_name}] Should have empty records when not in requested models")

    # -------------------------------------------------------------------------
    # Incremental sync — skipping up-to-date records
    # -------------------------------------------------------------------------

    def test_load_data_incremental_skips_up_to_date_records(self):
        """Records whose local timestamp is in the future should not be returned except PosConfig."""
        session = self._get_session()
        full_data = session.load_data({'only_records': True})
        config_records = full_data['pos.config']
        self.assertTrue(config_records)

        config_id = config_records[0]['id']
        config_ts = fields.Datetime.from_string(config_records[0]['write_date']).timestamp()

        result = session.load_data({
            'models': ['pos.config'],
            'records': {'pos.config': {str(config_id): config_ts}},
            'only_records': True,
        })
        self.assertTrue(result.get('pos.config'),
            "pos.config should always be reloaded, even if the local copy is up to date")

        product_records = full_data['product.product']
        self.assertTrue(product_records)

        product_timestamps = {
            str(record['id']): fields.Datetime.from_string(record['write_date']).timestamp()
            for record in product_records
        }

        result = session.load_data({
            'models': ['product.product'],
            'records': {'product.product': product_timestamps},
            'only_records': True,
        })
        self.assertEqual(result.get('product.product', []), [],
            "Up-to-date record should be skipped in incremental load")

    def test_load_data_incremental_returns_outdated_records(self):
        """Records with a local timestamp of 0 (never synced) must always be returned."""
        session = self._get_session()
        full_data = session.load_data({'only_records': True})
        config_id = full_data['pos.config'][0]['id']

        result = session.load_data({
            'models': ['pos.config'],
            'records': {'pos.config': {str(config_id): 0}},
            'only_records': True,
        })
        self.assertTrue(result.get('pos.config'),
            "Outdated record (ts=0) should be returned in incremental load")

    # -------------------------------------------------------------------------
    # to_remove mechanic
    # -------------------------------------------------------------------------

    def test_load_data_to_remove_deleted_record(self):
        """Deleted record IDs should appear in to_remove for that model."""
        category = self.env['pos.category'].create({'name': 'Temp Category'})
        deleted_id = category.id
        category.unlink()
        session = self._get_session()

        data = session.load_data({
            'records': {'pos.category': {str(deleted_id): 0}},
        })
        to_remove = data.get('pos.category', {}).get('to_remove', [])
        self.assertIn(deleted_id, to_remove,
            "Deleted record ID should be listed in to_remove")

    def test_load_data_to_remove_deactivated_record(self):
        """Deactivated (active=False) record IDs should also appear in to_remove."""
        session = self._get_session()

        product = self.env['product.template'].create([{
            'name': 'Active product',
            'list_price': 100.0,
        }])
        deactivated_id = product.id
        product.active = False

        data = session.load_data({
            'records': {'product.template': {str(deactivated_id): 0}},
        })
        to_remove = data.get('product.template', {}).get('to_remove', [])
        self.assertIn(deactivated_id, to_remove,
            "Deactivated record ID should be listed in to_remove")

    def test_load_data_active_record_not_in_to_remove(self):
        """Active, existing records must NOT appear in to_remove."""
        session = self._get_session()
        full_data = session.load_data({'only_records': True})
        config_id = full_data['pos.config'][0]['id']

        data = session.load_data({
            'records': {'pos.config': {str(config_id): 0}},
        })
        to_remove = data.get('pos.config', {}).get('to_remove', [])
        self.assertNotIn(config_id, to_remove,
            "Active record should not appear in to_remove")

    # -------------------------------------------------------------------------
    # filter_local_data
    # -------------------------------------------------------------------------

    def test_filter_local_data_returns_nonexistent_ids(self):
        """filter_local_data should return IDs that don't exist in the DB."""
        session = self._get_session()
        fake_id = 999999999

        result = session.filter_local_data({'pos.category': [str(fake_id)]})
        self.assertIn('pos.category', result)
        self.assertIn(fake_id, result['pos.category'],
            "Non-existent ID should be returned by filter_local_data")

    def test_filter_local_data_does_not_return_existing_ids(self):
        """filter_local_data should not return IDs that exist and are active."""
        session = self._get_session()
        full_data = session.load_data({'only_records': True})
        config_id = full_data['pos.config'][0]['id']

        result = session.filter_local_data({'pos.config': [str(config_id)]})
        ids_to_remove = result.get('pos.config', [])
        self.assertNotIn(config_id, ids_to_remove,
            "Existing active record should not be returned by filter_local_data")

    def test_filter_local_data_handles_model_no_longer_in_registry(self):
        """filter_local_data should not crash on a model that no longer exists (e.g. its
        module was uninstalled since the client last synced), and should treat all of its
        locally cached IDs as stale."""
        session = self._get_session()

        result = session.filter_local_data({'this.model.does.not.exist': ['1', '2']})

        self.assertEqual(sorted(result.get('this.model.does.not.exist', [])), [1, 2],
            "IDs of a model missing from the registry should all be treated as stale")

    def test_filter_local_data_returns_items_of_archived_pricelist(self):
        """Rules have no active field: when their pricelist is archived, filter_local_data
        must return them along with the pricelist, otherwise the PoS restores rules
        pointing to a pricelist missing from its local cache."""
        session = self._get_session()
        active_pricelist, archived_pricelist = self.env['product.pricelist'].create([{
            'name': name,
            'item_ids': [Command.create({'compute_price': 'fixed', 'fixed_price': 1})],
        } for name in ('Active Pricelist', 'Archived Pricelist')])
        archived_pricelist.action_archive()

        result = session.filter_local_data({
            'product.pricelist': [str(active_pricelist.id), str(archived_pricelist.id)],
            'product.pricelist.item': [str(active_pricelist.item_ids.id), str(archived_pricelist.item_ids.id)],
        })
        self.assertEqual(result['product.pricelist'], archived_pricelist.ids)
        self.assertEqual(result['product.pricelist.item'], archived_pricelist.item_ids.ids)

    # -------------------------------------------------------------------------
    # Pagination via search_params
    # -------------------------------------------------------------------------

    def test_load_data_search_params_limit(self):
        """search_params limit should cap the number of records returned."""
        session = self._get_session()
        data = session.load_data({
            'models': ['product.product'],
            'search_params': {'product.product': {'limit': 1}},
            'only_records': True,
        })
        records = data.get('product.product', [])
        self.assertLessEqual(len(records), 1,
            "search_params limit=1 should return at most 1 product.product record")

    def test_load_data_search_params_offset_returns_different_records(self):
        """offset=0 and offset=1 with limit=1 should return different records."""
        session = self._get_session()

        page1 = session.load_data({
            'models': ['product.product'],
            'search_params': {'product.product': {'limit': 1, 'offset': 0}},
            'only_records': True,
        }).get('product.product', [])

        page2 = session.load_data({
            'models': ['product.product'],
            'search_params': {'product.product': {'limit': 1, 'offset': 1}},
            'only_records': True,
        }).get('product.product', [])

        if page1 and page2:
            self.assertNotEqual(page1[0]['id'], page2[0]['id'],
                "Page 1 and page 2 should return different records")

    def test_read_pos_data_skips_restricted_order_fields(self):
        session = self._get_session()
        order = self.env['pos.order'].create({
            'session_id': session.id,
            'amount_tax': 0.0,
            'amount_total': 0.0,
            'amount_paid': 0.0,
            'amount_return': 0.0,
        })
        cashier = self.env['res.users'].create({
            'name': 'PoS Cashier',
            'login': 'pos_cashier_restricted_field_test',
            'company_id': self.company.id,
            'company_ids': [Command.set([self.company.id])],
            'group_ids': [Command.set([
                self.env.ref('base.group_user').id,
                self.env.ref('point_of_sale.group_pos_user').id,
            ])],
        })
        self.patch(self.env.registry['pos.order'].general_customer_note, 'groups', 'base.group_system')

        result = order.with_user(cashier).read_pos_data([], self.pos_config_usd)
        self.assertEqual(len(result['pos.order']), 1)
        order_data = result['pos.order'][0]
        self.assertEqual(order_data['id'], order.id)
        self.assertNotIn('general_customer_note', order_data)
        self.assertNotIn('message_ids', order_data)

        admin_order_data = order.sudo().read_pos_data([], self.pos_config_usd)['pos.order'][0]
        self.assertIn('general_customer_note', admin_order_data)
        self.assertNotIn('message_ids', admin_order_data)

    def test_pos_order_load_fields_exclude_manual_and_mail_fields(self):
        session = self._get_session()
        manual_field = self.env['ir.model.fields'].create({
            'name': 'x_test_manual_pos_order',
            'field_description': 'Test Manual',
            'model_id': self.env['ir.model']._get_id('pos.order'),
            'ttype': 'char',
        })
        try:
            fields = self.env['pos.order']._load_pos_data_fields(session.config_id)
            self.assertNotIn('x_test_manual_pos_order', fields)
            self.assertNotIn('message_ids', fields)
            self.assertIn('partner_id', fields)
        finally:
            manual_field.unlink()

    def test_partner_invoice_emails_excludes_archived_under_active_test_false(self):
        parent = self.env['res.partner'].create({
            'name': 'Parent Co',
            'email': 'main@example.com',
        })
        self.env['res.partner'].create([
            {'name': 'Active Inv', 'parent_id': parent.id, 'type': 'invoice', 'email': 'inv1@example.com'},
            {'name': 'Archived Inv', 'parent_id': parent.id, 'type': 'invoice', 'email': 'old@example.com', 'active': False},
            {'name': 'Delivery', 'parent_id': parent.id, 'type': 'delivery', 'email': 'deliv@example.com'},
        ])
        parent_no_active_test = parent.with_context(active_test=False)
        parent_no_active_test.invalidate_recordset(['invoice_emails'])
        self.assertEqual(parent_no_active_test.invoice_emails, 'main@example.com, inv1@example.com')

    def test_account_load_pos_data_domain_receivable_accounts(self):
        custom_acc = self.env['account.account'].create({
            'name': 'Custom Receivable',
            'code': '129999',
            'account_type': 'asset_receivable',
            'reconcile': True,
        })
        p_default = self.env['res.partner'].create({'name': 'Default Acc Partner'})
        p_custom = self.env['res.partner'].create({
            'name': 'Custom Acc Partner',
            'property_account_receivable_id': custom_acc.id,
            'active': False,
        })
        domain = self.env['account.account']._load_pos_data_domain({'res.partner': p_default | p_custom})
        account_ids = set(domain[0][2])
        self.assertIn(custom_acc.id, account_ids)
        if p_default.property_account_receivable_id:
            self.assertIn(p_default.property_account_receivable_id.id, account_ids)

    def test_load_data_scoped_only_records_lazy_metadata(self):
        session = self._get_session()
        partner_res = session.load_data({
            'only_records': True,
            'models': ['res.partner'],
            'search_params': {'res.partner': {'domain': [('id', '=', self.env.user.partner_id.id)], 'limit': 1}},
        })
        self.assertEqual(set(partner_res.keys()), {'res.partner'})
        self.assertEqual(len(partner_res['res.partner']), 1)

        product_res = session.load_data({
            'only_records': True,
            'models': ['product.template', 'product.product'],
            'search_params': {'product.template': {'limit': 2}},
        })
        self.assertEqual(set(product_res.keys()), {'product.template', 'product.product'})

        checked = []
        partner_loaded = []
        orig_partner_load = self.env.registry['res.partner']._load_pos_metadata
        orig_tmpl_domain = self.env.registry['product.template']._load_pos_data_domain

        def spy_partner_load(model_self, data, search_params=None):
            partner_loaded.append(True)
            return orig_partner_load(model_self, data, search_params or {})

        def domain_with_contains_check(model_self, data):
            checked.append('res.partner' in data)
            return orig_tmpl_domain(model_self, data)

        self.patch(self.env.registry['res.partner'], '_load_pos_metadata', spy_partner_load)
        self.patch(self.env.registry['product.template'], '_load_pos_data_domain', domain_with_contains_check)
        scoped_res = session.load_data({
            'only_records': True,
            'models': ['product.template'],
            'search_params': {'product.template': {'limit': 1}},
        })
        self.assertEqual(set(scoped_res.keys()), {'product.template'})
        self.assertEqual(checked, [False])
        self.assertEqual(partner_loaded, [])

    def test_get_sale_details_and_closing_control_data(self):
        session = self._get_session()
        tax_10 = self.env['account.tax'].create({
            'name': 'Sale 10%',
            'amount': 10.0,
            'amount_type': 'percent',
            'type_tax_use': 'sale',
        })
        prod_a, prod_b = self.env['product.product'].create([
            {'name': 'Prod A', 'list_price': 100.0, 'available_in_pos': True, 'taxes_id': [Command.set([tax_10.id])]},
            {'name': 'Prod B', 'list_price': 50.0, 'available_in_pos': True, 'taxes_id': [Command.clear()]},
        ])
        payment_method = session.config_id.payment_method_ids[:1]
        for idx in range(2):
            self.env['pos.order'].create({
                'session_id': session.id,
                'amount_tax': 10.0,
                'amount_total': 160.0,
                'amount_paid': 160.0,
                'amount_return': 0.0,
                'state': 'paid',
                'lines': [
                    Command.create({
                        'product_id': prod_a.id,
                        'qty': 1,
                        'price_unit': 100.0,
                        'price_subtotal': 100.0,
                        'price_subtotal_incl': 110.0,
                        'tax_ids': [Command.set([tax_10.id])],
                        'tax_ids_after_fiscal_position': [Command.set([tax_10.id])],
                    }),
                    Command.create({
                        'product_id': prod_b.id,
                        'qty': 1,
                        'price_unit': 50.0,
                        'price_subtotal': 50.0,
                        'price_subtotal_incl': 50.0,
                    }),
                ],
                'payment_ids': [Command.create({
                    'payment_method_id': payment_method.id,
                    'amount': 160.0,
                    'session_id': session.id,
                })],
            })

        closing = session.get_closing_control_data()
        self.assertEqual(closing['orders_details']['quantity'], 2)
        self.assertAlmostEqual(closing['orders_details']['amount'], 320.0)

        details = self.env['report.point_of_sale.report_saledetails'].get_sale_details(session_ids=session.ids)
        self.assertAlmostEqual(details['total_paid'], 320.0)
        tax_10_entry = next(t for t in details['taxes'] if t['name'] == 'Sale 10%')
        self.assertAlmostEqual(tax_10_entry['base_amount'], 200.0)
        self.assertAlmostEqual(tax_10_entry['tax_amount'], 20.0)

        tax_20 = self.env['account.tax'].create({
            'name': 'Sale 20%',
            'amount': 20.0,
            'amount_type': 'percent',
            'type_tax_use': 'sale',
        })
        fpos = self.env['account.fiscal.position'].create({'name': 'Test FPOS'})
        tax_20.write({'fiscal_position_ids': [Command.link(fpos.id)], 'original_tax_ids': [Command.link(tax_10.id)]})
        self.env['pos.order'].create({
            'session_id': session.id,
            'fiscal_position_id': fpos.id,
            'amount_tax': 20.0,
            'amount_total': 120.0,
            'amount_paid': 120.0,
            'amount_return': 0.0,
            'state': 'paid',
            'lines': [Command.create({
                'product_id': prod_a.id,
                'qty': 1,
                'price_unit': 100.0,
                'price_subtotal': 100.0,
                'price_subtotal_incl': 120.0,
                'tax_ids': [Command.set([tax_10.id])],
            })],
            'payment_ids': [Command.create({
                'payment_method_id': payment_method.id,
                'amount': 120.0,
                'session_id': session.id,
            })],
        })
        details_fpos = self.env['report.point_of_sale.report_saledetails'].get_sale_details(session_ids=session.ids)
        tax_20_entry = next(t for t in details_fpos['taxes'] if t['name'] == 'Sale 20%')
        self.assertAlmostEqual(tax_20_entry['base_amount'], 100.0)
        self.assertAlmostEqual(tax_20_entry['tax_amount'], 20.0)
