import re
from datetime import datetime
from unittest.mock import patch

from psycopg2.errors import UniqueViolation

from odoo.exceptions import RedirectWarning, UserError
from odoo.tests import freeze_time, new_test_user, tagged
from odoo.tools import mute_logger

from odoo.addons.l10n_pt_certification.const import PT_CERTIFICATION_NUMBER
from odoo.addons.l10n_pt_certification.tests.common import (
    AT_DEMO_PUBLIC_KEY,
    REAL_SIGNING,
)
from odoo.addons.l10n_pt_stock.tests.common import TestL10nPtStockCommon


def print_versions(html):
    """The print-version labels of ``html``, one per exemplar printed."""
    return re.findall(r'<span id="l10n_pt_print_version">([^<]*)</span>', html)


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nPtStockTransfer(TestL10nPtStockCommon):
    """
    The life of a transport document.

    - Which movements are one, and of which type (Portaria 302/2016 4.2.3.8; RBC art. 6(1)).
    - Its issue at validation, so that number, date and chain orders agree (Despacho 8632/2014 1.6, 2.1.5), signed
      over its date, SystemEntryDate, number and a gross total of 0.00, chained to the previous document of its
      series in number order (Despacho 8632/2014 2.1; Portaria 302/2016 4.2.3.12).
    - Once issued, nothing it states can change (RBC art. 4(2); Despacho 8632/2014 1.11) nor disappear (DL 28/2019
      art. 7(4)-(5)).
    - It is only printed once issued and signed, in three exemplars (RBC art. 5(2), 6(5)), then as a "2ª Via" keeping
      the original's content (Despacho 8632/2014 2.2.15). It states the places of loading and unloading, the start of
      transport and the recipient with its NIF (RBC art. 4(2), 4(4), 4(9)), its number, ATCUD and AT designation,
      dates as DD-MM-AAAA (Despacho 8632/2014 2.2.4; Portaria 195/2020).
    """

    def _create_company_us(self):
        """A company in the US, with its warehouse but no chart of accounts, which transfers do not need."""
        return self.env['res.company'].create({'name': 'company_us', 'country_id': self.env.ref('base.us').id})

    # -------------------------------------------------------------------------
    # Document types
    # -------------------------------------------------------------------------

    def test_document_type_by_movement(self):
        """
        A delivery and a move between two warehouses are GT, in one chain; a return to a supplier is a GD, in the
        delivery type's returns series and a chain of its own; a receipt, a customer return and a step inside one
        warehouse issue nothing. A stock user without accounting rights issues them.
        """
        foreign_customer_contact = self.env['res.partner'].create({
            'name': 'Armazém Lisboa',
            'type': 'delivery',
            'parent_id': self.partner_foreign.id,
            'city': 'Lisboa',
            'country_id': self.env.ref('base.pt').id,
        })
        user = self.stock_user
        delivery = self.deliver(user=user)
        customer_return = self.validate(self.make_return(delivery), user=user)
        receipt = self.deliver(self.in_type, partner=self.partner_supplier, user=user)
        supplier_return = self.validate(self.make_return(receipt), user=user)
        internal_step = self.deliver(self.int_type, partner=False, location_dest=self.shelf_location, user=user)
        between_warehouses = self.deliver(self.int_type, partner=False, location_dest=self.warehouse_2.lot_stock_id, user=user)
        to_foreign_customer = self.deliver(partner=foreign_customer_contact, user=user)

        self.assertEqual(supplier_return.picking_type_id, self.out_type)
        for movement, picking, document_type, number in (
            ("delivery", delivery, 'outgoing', 'GT 2026/00001'),
            ("customer return", customer_return, False, False),
            ("receipt", receipt, False, False),
            ("supplier return", supplier_return, 'incoming', 'GD 2026/00001'),
            ("step inside a warehouse", internal_step, False, False),
            ("move between warehouses", between_warehouses, 'outgoing', 'GT 2026/00002'),
            ("delivery in Portugal to a foreign customer", to_foreign_customer, 'outgoing', 'GT 2026/00003'),
        ):
            with self.subTest(movement=movement):
                self.assertEqual(picking.state, 'done')
                self.assertEqual(picking.l10n_pt_document_type, document_type)
                self.assertEqual(picking.l10n_pt_document_number, number)
                if number:
                    self.assertIssued(picking)
                    self.assertEqual(picking.l10n_pt_issue_user_id, user)
                    self.assertEqual(picking._l10n_pt_get_saft_doc_type(), number[:2])
                    self.assertEqual(picking.l10n_pt_at_series_id, self.series_gd if document_type == 'incoming' else self.series_gt)
                    self.assertSignatureValid(picking)
                else:
                    self.assertNotIssued(picking)
                    self.assertFalse(picking.l10n_pt_at_series_id)

        self.assertEqual(self._previous_signed(between_warehouses), delivery)
        self.assertFalse(self._previous_signed(supplier_return))
        [return_payload] = [p for p in self.signing.payloads if p['name'] == 'GD 2026/00001']
        self.assertEqual(return_payload['previous_signature'], '')
        self.assertChainVerified(delivery + between_warehouses + supplier_return)

        # The customer is the contact's company, as in the SAF-T, its NIF as collected.
        self.assertQrFields(to_foreign_customer, {'B': '0477472701', 'C': 'BE', 'D': 'GT'})
        self.assertQrFields(supplier_return, {'B': '502011378', 'C': 'PT', 'D': 'GD', 'G': 'GD 2026/00001', 'I1': '0'})

    def test_document_type_follows_draft_changes(self):
        """Until it is issued, a transfer's type follows its locations and whether it travels without transport document."""
        picking = self.make_transfer(self.int_type, partner=False, location_dest=self.shelf_location)
        self.assertFalse(picking.l10n_pt_document_type)
        picking.location_dest_id = self.warehouse_2.lot_stock_id
        self.assertEqual(picking.l10n_pt_document_type, 'outgoing')
        picking.l10n_pt_no_transport_document = True
        self.assertFalse(picking.l10n_pt_document_type)
        picking.l10n_pt_no_transport_document = False
        self.assertEqual(picking.l10n_pt_document_type, 'outgoing')
        self.validate(picking)
        self.assertIssued(picking)
        self.assertEqual(picking.l10n_pt_document_number, 'GT 2026/00001')

    # -------------------------------------------------------------------------
    # Operation types
    # -------------------------------------------------------------------------

    def test_operation_type_series_rules(self):
        """
        Deliveries and moves between warehouses issue GT, receipts nothing; only a delivery type takes a returns
        series, a GD one; a series serves one operation type of each kind.
        """
        # Each refusal is rolled back, so that the next change starts clean.
        for description, change, exception, message in (
            ("GT series on a receipt type",
             lambda: self.in_type.write({'l10n_pt_stock_at_series_id': self.series_factory(document_type='outgoing', name='2026R').id}),
             RedirectWarning, "cannot be used by this Operation Type"),
            ("GD series as a delivery type's main series",
             lambda: self.out_type.write({'l10n_pt_stock_at_series_id': self.series_gd.id}),
             RedirectWarning, "cannot be used by this Operation Type"),
            ("returns series on an internal type",
             lambda: self.int_type.write({'l10n_pt_stock_return_at_series_id': self.series_factory(document_type='incoming', name='2026I').id}),
             UserError, "Only a delivery operation type takes a series for returns"),
            ("GT series as returns series",
             lambda: self.out_type.write({'l10n_pt_stock_return_at_series_id': self.series_gt.id}),
             UserError, "Only a delivery operation type takes a series for returns"),
            ("GT series on a second delivery type",
             lambda: self.warehouse_2.out_type_id.write({'l10n_pt_stock_at_series_id': self.series_gt.id}),
             UniqueViolation, "stock_picking_type_l10n_pt_at_series_code_unique"),
            ("GD series on a second delivery type",
             lambda: self.warehouse_2.out_type_id.write({'l10n_pt_stock_return_at_series_id': self.series_gd.id}),
             UniqueViolation, "stock_picking_type_l10n_pt_return_at_series_unique"),
        ):
            with (
                self.subTest(change=description),
                self.assertRaisesRegex(exception, message),
                mute_logger('odoo.sql_db'),
                self.env.cr.savepoint(),
            ):
                change()
                self.env.flush_all()

    def test_stock_administrator_sets_series(self):
        """An inventory administrator without accounting rights gives an operation type its series."""
        stock_manager = new_test_user(
            self.env,
            login='pt_stock_manager',
            groups='base.group_user,stock.group_stock_manager',
            company_id=self.company_pt.id,
        )
        delivery_type = self.warehouse_2.out_type_id.with_user(stock_manager)
        series = self.series_factory(document_type='outgoing', name='2026P')
        self.env.invalidate_all()
        delivery_type.l10n_pt_stock_at_series_id = series
        with self.assertRaisesRegex(RedirectWarning, "cannot be used by this Operation Type"), self.env.cr.savepoint():
            delivery_type.l10n_pt_stock_at_series_id = self.series_gd
        # As the operation type's form reads it, from a cold cache.
        self.env.invalidate_all()
        [values] = delivery_type.web_read({'l10n_pt_stock_at_series_id': {'fields': {'display_name': {}}}})
        self.assertEqual(values['l10n_pt_stock_at_series_id'], {'id': series.id, 'display_name': 'GT 2026P'})

    def test_missing_series_warning(self):
        """A transfer whose operation type lacks the series warns about it; validated, it is noted, not issued."""
        without_series = self.make_transfer(self.warehouse_2.out_type_id)
        self.assertTrue(without_series.l10n_pt_show_no_at_series_warning)
        self.out_type.l10n_pt_stock_return_at_series_id = False
        receipt = self.deliver(self.in_type, partner=self.partner_supplier)
        self.assertTrue(self.make_return(receipt).l10n_pt_show_no_at_series_warning)

        self.validate(without_series)
        self.assertEqual(without_series.state, 'done')
        self.assertNotIssued(without_series)
        self.assertFalse(without_series.l10n_pt_start_transport_date)
        self.assertTrue(without_series.message_ids.filtered(lambda m: "Validated without a transport document" in m.body))

    # -------------------------------------------------------------------------
    # Issuing
    # -------------------------------------------------------------------------

    def test_validation_issues(self):
        """
        Validating a delivery issues it as the user who validates it: number, ATCUD, issuer, start of transport and
        signature, over the validation's date, not the scheduled one, its time in UTC and a total of 0.00. The first
        document of a series chains to nothing. The QR code has type GT, no VAT (I1:0) and no amounts.
        """
        picking = self.make_transfer(scheduled_date=datetime(2026, 6, 10, 9, 0))
        self.assertNotIssued(picking)
        with freeze_time('2026-06-15 10:30:00'):
            self.validate(picking)
        self.assertIssued(picking)
        self.assertEqual(picking.l10n_pt_document_number, 'GT 2026/00001')
        self.assertEqual(picking.l10n_pt_atcud, f'{self.series_gt.at_code}-00001')
        self.assertEqual(picking.l10n_pt_issue_user_id, self.env.user)
        for field_name in ('date_done', 'l10n_pt_issued_on', 'l10n_pt_hashed_on', 'l10n_pt_start_transport_date'):
            with self.subTest(field=field_name):
                self.assertEqual(picking[field_name], datetime(2026, 6, 15, 10, 30))
        self.assertEqual(self.signing.calls['sign_records'], 1)
        self.assertEqual(self.signing.payloads, [{
            'model': 'stock.picking',
            'id': picking.id,
            'sorting_key': 1,
            'date': '2026-06-15',
            'system_entry_date': '2026-06-15T10:30:00',
            'name': 'GT 2026/00001',
            'gross_total': '0.00',
            'previous_signature': '',
        }])
        self.assertSignatureValid(picking)
        self.assertEqual(self.qr_fields(picking), {
            'A': '123456789',
            'B': '501964843',
            'C': 'PT',
            'D': 'GT',
            'E': 'N',
            'F': '20260615',
            'G': 'GT 2026/00001',
            'H': f'{self.series_gt.at_code}-00001',
            'I1': '0',
            'N': '0.00',
            'O': '0.00',
            'Q': picking.l10n_pt_inalterable_hash_short,
            'R': PT_CERTIFICATION_NUMBER,
        })

    def test_numbered_in_validation_order(self):
        """
        Transfers are numbered and chained in the order they are validated, not confirmed; those validated together
        are signed in one call.
        """
        first_confirmed, second_confirmed, third_confirmed = (self.make_transfer() for _i in range(3))
        with freeze_time('2026-06-15 11:00:00'):
            self.validate(second_confirmed)
        self.signing.calls.clear()
        with freeze_time('2026-06-15 12:00:00'):
            self.validate(first_confirmed + third_confirmed)
        self.assertEqual(self.signing.calls['sign_records'], 1)
        in_order = second_confirmed + first_confirmed + third_confirmed
        self.assertEqual(in_order.mapped('l10n_pt_document_number'), ['GT 2026/00001', 'GT 2026/00002', 'GT 2026/00003'])
        self.assertEqual([p['sorting_key'] for p in self.signing.payloads], [1, 2, 3])
        self.assertEqual(self._previous_signed(first_confirmed), second_confirmed)
        self.assertChainVerified(in_order)

    def test_backorder(self):
        """A partial validation issues what leaves; the backorder, a copy, is not issued with it."""
        picking = self.make_transfer(lines=[(self.product_goods, 10)])
        self.validate(picking, quantities={picking.move_ids: 4}, backorder=True)
        backorder = picking.backorder_ids
        self.assertEqual(picking.l10n_pt_document_number, 'GT 2026/00001')
        self.assertEqual(picking.move_ids.quantity, 4)
        self.assertEqual(backorder.move_ids.product_uom_qty, 6)
        self.assertNotIssued(backorder)

    def test_series_kept_when_operation_type_changes(self):
        """
        A transfer keeps the series it was issued in when its operation type is given another one, which starts
        at /1 over an empty previous signature. The former series is frozen: it cannot be renamed, nor end before its
        last transfer.
        """
        before = self.deliver()
        new_series = self.series_factory(document_type='outgoing', name='2026B')
        self.out_type.l10n_pt_stock_at_series_id = new_series
        after = self.deliver()
        self.assertEqual(before.l10n_pt_at_series_id, self.series_gt)
        self.assertEqual(before.l10n_pt_document_number, 'GT 2026/00001')
        self.assertEqual(after.l10n_pt_at_series_id, new_series)
        self.assertEqual(after.l10n_pt_document_number, 'GT 2026B/00001')
        self.assertEqual(self.signing.payloads[-1]['previous_signature'], '')
        self.assertChainVerified(before + after)

        with self.assertRaisesRegex(UserError, "cannot change the properties"):
            self.series_gt.name = '2026X'
        with self.assertRaisesRegex(UserError, "cannot end before its last document"):
            self.series_gt.date_end = '2026-06-14'

    def test_series_validity(self):
        """A series that has ended, or has no AT validation code, refuses the validation (Portaria 195/2020)."""
        for name, vals, exception, message in (
            ('2026E', {'date_end': '2026-06-14'}, UserError, "An inactive series cannot be used"),
            ('2026N', {'at_code': False}, RedirectWarning, "has no AT validation code"),
        ):
            with self.subTest(vals=vals):
                self.out_type.l10n_pt_stock_at_series_id = self.series_factory(document_type='outgoing', name=name, **vals)
                picking = self.make_transfer()
                with self.assertRaisesRegex(exception, message), self.env.cr.savepoint():
                    self.validate(picking)

    def test_start_of_transport(self):
        """A start of transport entered for later is kept; one already past becomes the validation's time (RBC art. 4(2))."""
        later = datetime(2026, 6, 16, 8, 0)
        starts_later = self.make_transfer(l10n_pt_start_transport_date=later)
        starts_in_the_past = self.make_transfer(l10n_pt_start_transport_date=datetime(2026, 6, 14, 8, 0))
        self.validate(starts_later + starts_in_the_past)
        self.assertEqual(starts_later.l10n_pt_start_transport_date, later)
        self.assertEqual(starts_in_the_past.l10n_pt_start_transport_date, datetime(2026, 6, 15, 10, 0))

    def test_issued_in_its_own_company(self):
        """
        A transfer validated while another company is active is issued in its own company's series; one of a non-PT
        company is no PT document.
        """
        company_us = self._create_company_us()
        warehouse_us = self.env['stock.warehouse'].search([('company_id', '=', company_us.id)], limit=1)
        transfer_us = self.deliver(warehouse_us.out_type_id)
        self.assertEqual(transfer_us.state, 'done')
        self.assertFalse(transfer_us.l10n_pt_document_type)
        self.assertNotIssued(transfer_us)
        self.assertFalse(transfer_us.l10n_pt_start_transport_date)
        self.assertFalse(self.signing.calls['sign_records'])

        picking = self.make_transfer().with_context(allowed_company_ids=(company_us + self.company_pt).ids)
        self.validate(picking)
        self.assertEqual(picking.l10n_pt_document_number, 'GT 2026/00001')
        self.assertChainVerified(picking)

    # -------------------------------------------------------------------------
    # Signing service
    # -------------------------------------------------------------------------

    def test_signing_unavailable_before_transport(self):
        """
        Issued before its goods leave, a transport document must be signed at once: with the signing service
        unreachable, it is refused. Once issued, it can no longer be left without its transport document.
        """
        picking = self.make_transfer(l10n_pt_start_transport_date=datetime(2026, 6, 16, 8, 30))
        picking.action_assign()
        self.signing.available = False
        with self.assertRaisesRegex(UserError, "could not be signed, so they cannot be issued and communicated"), self.env.cr.savepoint():
            picking._l10n_pt_issue(before_transport=True)

        self.signing.available = True
        picking._l10n_pt_issue(before_transport=True)
        self.assertIssued(picking)
        with self.assertRaisesRegex(UserError, "was issued as a transport document"):
            picking.l10n_pt_no_transport_document = True

    def test_signing_unavailable_at_validation(self):
        """
        With the signing service unreachable, a delivery is still validated and numbered, the failure logged in
        its chatter; the daily job signs it later.
        """
        self.signing.available = False
        picking = self.deliver()
        self.assertEqual(picking.state, 'done')
        self.assertEqual(picking.l10n_pt_document_number, 'GT 2026/00001')
        self.assertFalse(picking.l10n_pt_inalterable_hash)
        self.assertFalse(picking.l10n_pt_qr_code_str)
        self.assertIn("Unable to connect to the IAP endpoint", picking.message_ids[0].body)

        self.signing.available = True
        with freeze_time('2026-06-15 12:00:00'):
            self.env['stock.picking']._cron_l10n_pt_stock_compute_missing_hashes()
        self.assertIssued(picking)
        self.assertEqual(picking.l10n_pt_hashed_on, datetime(2026, 6, 15, 12, 0))
        self.assertEqual(self.signing.payloads[-1]['system_entry_date'], '2026-06-15T12:00:00')
        self.assertTrue(picking.l10n_pt_qr_code_str)
        self.assertChainVerified(picking)

    # -------------------------------------------------------------------------
    # Integrity
    # -------------------------------------------------------------------------

    def test_integrity(self):
        """
        The check reports the first transfer whose signed values or signature were changed behind the ORM's back,
        fetching the public keys once. Its report, for PT companies only, prints the result of each series.
        """
        pickings = self.env['stock.picking']
        for day in (10, 11, 12):
            with freeze_time(datetime(2026, 6, day, 10, 0)):
                pickings |= self.deliver()
        self.signing.calls.clear()
        result = self.integrity_results(pickings)[self.series_gt]
        self.assertEqual(self.signing.calls['get_public_keys'], 1)
        self.assertEqual(self.signing.calls['verify_integrity'], 3)
        self.assertEqual(result['status'], 'verified')
        self.assertEqual(result['msg_cover'], "Transport documents are correctly hashed")
        self.assertEqual(result['first_document_number'], 'GT 2026/00001')
        self.assertEqual(result['last_document_number'], 'GT 2026/00003')

        action = self.company_pt._l10n_pt_stock_action_check_hash_integrity()
        self.assertEqual(action['report_name'], 'l10n_pt_stock.report_hash_integrity')
        html = self.preview(self.company_pt, action['report_name'])
        self.assertIn(pickings[0].l10n_pt_inalterable_hash, html)
        self.assertIn("Transport documents are correctly hashed", html)
        with self.assertRaisesRegex(UserError, "only available for Portuguese companies"):
            self._create_company_us()._l10n_pt_check_documents_hash_integrity('stock.picking')

        def corrupted():
            result = self.integrity_results(pickings)[self.series_gt]
            self.assertEqual(result['status'], 'corrupted')
            return result['msg_cover']

        self.tamper(pickings[2], 'l10n_pt_inalterable_hash', '$1$fake')
        self.assertEqual(corrupted(), f"Corrupted data on transport document with id {pickings[2].id} (GT 2026/00003).")
        self.tamper(pickings[1], 'l10n_pt_issue_date', datetime(2026, 6, 13, 10, 0))
        self.assertEqual(corrupted(), f"Corrupted data on transport document with id {pickings[1].id} (GT 2026/00002).")

    def test_at_sample_transfers_verify(self):
        """
        The AT's demo SAF-T transport guides, rebuilt as deliveries, verify under the AT's demo public key against
        the signatures the AT published (Despacho 8632/2014 2.1), stored rather than asked of the signing service.
        """
        with (
            self.at_sample_transfers() as signatures,
            patch('odoo.addons.l10n_pt_certification.utils.hashing.verify_integrity', REAL_SIGNING['verify_integrity']),
        ):
            pickings = self.env['stock.picking'].concat(*signatures)
            self.assertEqual(
                [(p['date'], p['name'], p['gross_total']) for p in self.signing.payloads],
                [('2017-09-15', '1G 5A/1', '679.61'), ('2017-11-30', '1G 5A/2', '679.61'), ('2017-12-17', '1G 5A/3', '1487.67')],
            )
            for picking, signature in signatures.items():
                self.tamper(picking, 'l10n_pt_inalterable_hash', f'$1${signature}')
            self.signing.public_keys = {1: AT_DEMO_PUBLIC_KEY}
            self.assertChainVerified(pickings)

            self.tamper(pickings[1], 'l10n_pt_issue_date', datetime(2017, 12, 1, 23, 10, 23))
            result = self.integrity_results(pickings)[pickings.l10n_pt_at_series_id]
            self.assertEqual(result['status'], 'corrupted')
            self.assertIn(f"transport document with id {pickings[1].id}", result['msg_cover'])

    # -------------------------------------------------------------------------
    # Once issued
    # -------------------------------------------------------------------------

    def test_issued_transfer_locked(self):
        """
        Once issued, a transfer cannot be unlocked, nor what it states or is signed over, its goods or
        quantities changed, nor scrapped from: a return corrects it.
        """
        picking = self.deliver()
        move = picking.move_ids
        other_partner = self.partner_foreign
        for description, change in (
            ("unlock", picking.action_toggle_is_locked),
            ("partner", lambda: picking.write({'partner_id': other_partner.id})),
            ("source", lambda: picking.write({'location_id': self.shelf_location.id})),
            ("destination", lambda: picking.write({'location_dest_id': self.warehouse_2.lot_stock_id.id})),
            ("start of transport", lambda: picking.write({'l10n_pt_start_transport_date': datetime(2026, 6, 20)})),
            ("operation type", lambda: picking.write({'picking_type_id': self.warehouse_2.out_type_id.id})),
            ("demand", lambda: move.write({'product_uom_qty': 2})),
            ("quantity", lambda: move.write({'quantity': 2})),
            ("product", lambda: move.write({'product_id': self.product_a.id})),
            ("move line quantity", lambda: move.move_line_ids.write({'quantity': 2})),
            ("new move", lambda: self.env['stock.move'].create({
                'product_id': self.product_goods.id,
                'product_uom_qty': 1,
                'picking_id': picking.id,
                'location_id': picking.location_id.id,
                'location_dest_id': picking.location_dest_id.id,
            })),
            ("scrap", lambda: self.env['stock.scrap'].create({
                'product_id': self.product_goods.id,
                'scrap_qty': 1,
                'picking_id': picking.id,
            }).action_validate()),
        ):
            with (
                self.subTest(change=description),
                self.assertRaisesRegex(UserError, "was issued as a transport document"),
                self.env.cr.savepoint(),
            ):
                change()
        # What the transfer is signed over, and its signature, are locked by the signature itself.
        for field_name, value in (
            ('l10n_pt_issue_date', datetime(2026, 6, 1, 10, 0)),
            ('l10n_pt_document_number', 'GT 2026/00009'),
            ('l10n_pt_inalterable_hash', '$1$fake'),
        ):
            with self.subTest(field=field_name), self.assertRaisesRegex(UserError, "protected by a hash"):
                picking.write({field_name: value})
        # Rewriting the same value, or a field the document does not state, is allowed.
        picking.write({'partner_id': self.partner_pt.id, 'note': 'Entregar de manhã'})
        self.assertEqual(picking.note, '<p>Entregar de manhã</p>')
        self.assertSignatureValid(picking)

    def test_issued_transfer_not_deleted(self):
        """A cancelled transfer that was issued stays: it cannot be deleted."""
        cancelled = self.make_transfer()
        cancelled.action_cancel()
        self.tamper(cancelled, 'l10n_pt_document_number', 'GT 2026/00002')
        with self.assertRaisesRegex(UserError, r"Documents issued in Portugal cannot be deleted \(GT 2026/00002\)"), self.env.cr.savepoint():
            cancelled.unlink()

    def test_master_data_locked_by_issued_transfer(self):
        """
        Once on an issued transport document, a customer keeps its NIF, also when the goods went to one of its
        contacts (Despacho 8632/2014 3.3.3), and a product its name (3.3.5).
        """
        contact = self.env['res.partner'].create({'name': 'Armazém do Cliente', 'type': 'delivery', 'parent_id': self.partner_pt.id})
        self.deliver(partner=contact)
        with self.assertRaisesRegex(UserError, "cannot change the VAT number"):
            self.partner_pt.vat = 'PT502011378'
        with self.assertRaisesRegex(UserError, "used on Portuguese documents"):
            self.product_goods.name = 'Caneca Verde'

    # -------------------------------------------------------------------------
    # Without transport document
    # -------------------------------------------------------------------------

    def test_validated_without_transport_document(self):
        """
        A delivery validated without transport document, because another one accompanies the goods, issues nothing;
        Validate asks nothing. That is settled once it is done.
        """
        picking = self.make_transfer()
        picking.write({'l10n_pt_no_transport_document': True, 'l10n_pt_transport_document_reference': 'FT 2026/00012'})
        self.assertFalse(picking.l10n_pt_document_type)
        self.assertFalse(picking.l10n_pt_show_no_at_series_warning)

        picking.move_ids.quantity = 1
        picking.move_ids.picked = True
        self.assertIs(picking.with_context(skip_backorder=True, picking_ids_not_to_backorder=picking.ids).button_validate(), True)
        self.assertEqual(picking.state, 'done')
        self.assertNotIssued(picking)
        self.assertEqual(self.signing.calls['sign_records'], 0)
        with self.assertRaisesRegex(UserError, "cannot be changed once it is done"):
            picking.l10n_pt_no_transport_document = False

    # -------------------------------------------------------------------------
    # Printing
    # -------------------------------------------------------------------------

    def test_not_issued_refused(self):
        """
        A transport document cannot be printed before it is issued and signed. Without a series, the transfer prints
        once validated, as a plain delivery slip; a transfer that is no transport document prints at any stage.
        """
        self.print_pdf_for_real(self.make_transfer(self.int_type, partner=False, location_dest=self.shelf_location))

        with self.assertRaisesRegex(UserError, "can only be printed once it is issued"):
            self.print_pdf_for_real(self.make_transfer())

        without_series = self.make_transfer(self.warehouse_2.out_type_id)
        with self.assertRaisesRegex(UserError, "can only be printed once it is validated"):
            self.print_pdf_for_real(without_series)
        self.print_pdf_for_real(self.validate(without_series))
        html = self.preview(without_series)
        self.assertNotIn('Local de carga', html)
        self.assertNotIn('ATCUD:', html)

        self.signing.available = False
        unsigned = self.deliver()
        with self.assertRaisesRegex(UserError, "could not be signed yet"):
            self.print_pdf_for_real(unsigned)
        self.signing.available = True
        self.print_pdf_for_real(unsigned)
        self.assertIssued(unsigned)

    def test_three_exemplars_then_reprint(self):
        """
        A preview is not a print. The first print is an Original, Duplicado and Triplicado; printing again asks for a
        reason, logged in the chatter (Despacho 8632/2014 2.2.16), and gives a 2ª Via with the original's content,
        even after the customer changed.
        """
        picking = self.deliver()
        self.assertEqual(print_versions(self.preview(picking)), ['Original'])
        self.assertFalse(picking.l10n_pt_print_version)
        self.assertFalse(self.stored_prints(picking))

        self.assertEqual(picking.action_print_delivery_slip()['type'], 'ir.actions.report')
        original = self.print_pdf(picking)
        self.assertEqual(print_versions(original), ['Original', 'Duplicado', 'Triplicado'])
        self.assertIn('10 Rua do Ouro', original)
        self.assertEqual(picking.l10n_pt_print_version, 'original')

        self.partner_pt.street = '99 Rua Nova'
        self.assertEqual(picking.action_print_delivery_slip()['res_model'], 'l10n_pt.reprint.reason')
        wizard = self.env['l10n_pt.reprint.reason'].with_context(
            active_model='stock.picking',
            active_ids=picking.ids,
        ).create({'reason': 'Cópia perdida pelo motorista'})
        self.assertEqual(wizard.action_log_and_print()['report_name'], 'stock.report_deliveryslip')
        self.assertIn('Cópia perdida pelo motorista', picking.message_ids[0].body)
        reprint = self.print_pdf(picking)
        self.assertEqual(print_versions(reprint), ['2ª Via'])
        self.assertIn('10 Rua do Ouro', reprint)
        self.assertNotIn('99 Rua Nova', reprint)
        self.assertEqual(picking.l10n_pt_print_version, 'reprint')
        self.assertEqual(len(self.stored_prints(picking)), 1)

    # -------------------------------------------------------------------------
    # Printed content
    # -------------------------------------------------------------------------

    def test_printed_content(self):
        """
        A delivery prints its number and designation, dates as DD-MM-AAAA in Lisbon time, places, start of
        transport, recipient's NIF, ATCUD as ATCUD:code-n and QR code, and that it is no invoice.
        """
        html = self.preview(self.deliver())
        for expected in (
            'GT 2026/00001',
            'Guia de transporte',
            '15-06-2026 11:00',
            'Local de carga',
            '25 Avenida da Liberdade',
            'Local de descarga',
            '10 Rua do Ouro',
            'Início do transporte',
            'Destinatário:',
            'Cliente PT',
            '- NIF: PT501964843',
            f'ATCUD:{self.series_gt.at_code}-00001',
            'barLevel=M',
            'Este documento não serve de fatura',
            f'Processado por programa certificado n.º {PT_CERTIFICATION_NUMBER}/AT',
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, html)

    def test_recipient_without_nif(self):
        """A recipient with the generic NIF is printed as no taxable person, never as 999999990 (RBC art. 4(9))."""
        customer = self.env['res.partner'].create({'name': 'Cliente Anónimo', 'vat': '999999990', 'country_id': self.env.ref('base.pt').id})
        html = self.preview(self.deliver(partner=customer))
        self.assertIn('destinatário não sujeito passivo', html)
        # The QR code itself carries 999999990 (spec v1.1, field B): only the printed text is checked.
        self.assertNotIn('999999990', re.sub(r'src="/report/barcode/[^"]*"', '', html))

    def test_move_between_warehouses_content(self):
        """
        Between two warehouses, the goods are unloaded at the other warehouse, and the company is the recipient, on
        the print and in the QR code. A company in the Azores prints the time there, an hour behind Lisbon.
        """
        self.company_pt.state_id = self.env.ref('base.state_pt_pt-20')
        picking = self.deliver(self.int_type, partner=False, location_dest=self.warehouse_2.lot_stock_id)
        html = self.preview(picking)
        self.assertIn('50 Rua de Santa Catarina', html)
        self.assertIn(self.company_pt.name, html)
        self.assertIn('- NIF: PT123456789', html)
        self.assertIn('15-06-2026 10:00', html)
        self.assertNotIn('15-06-2026 11:00', html)
        self.assertQrFields(picking, {'A': '123456789', 'B': '123456789', 'C': 'PT', 'D': 'GT'})

    def test_legal_time_zone(self):
        """The legal time of the company's region, in which its documents print their dates."""
        for state, time_zone in (
            ('base.state_pt_pt-20', 'Atlantic/Azores'),
            ('base.state_pt_pt-30', 'Atlantic/Madeira'),
            ('base.state_pt_pt-11', 'Europe/Lisbon'),
        ):
            with self.subTest(state=state):
                self.company_pt.state_id = self.env.ref(state)
                self.assertEqual(self.company_pt._l10n_pt_get_legal_tz(), time_zone)
