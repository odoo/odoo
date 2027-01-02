from datetime import datetime, timedelta

from freezegun import freeze_time

from odoo import Command
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .common import TestL10nEgEdiPosCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nEgEdiPos(TestL10nEgEdiPosCommon):

    # ------------------------------------------------------------------ #
    #  Data validation                                                   #
    # ------------------------------------------------------------------ #

    def test_refund_original_not_sent_returns_error(self):
        """A refund whose source order is not in sent[_test] is rejected:
        check_data returns a non-empty error list."""
        original = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_response_error()):
            self._pay(original)
        self.assertEqual(original.l10n_eg_edi_pos_state, 'error_test')

        refund = self._refund_of(original)
        errors = refund._l10n_eg_edi_pos_check_data()
        self.assertTrue(any('original receipt must be submitted' in e for e in errors))

    def test_refund_partner_mismatch_returns_error(self):
        """A refund whose partner differs from the original receipt's partner
        is rejected by check_data."""
        original = self._create_unpaid_order(partner=self.eg_individual_customer)
        with self._mock_eta(send_response=self._eta_accepts_any_uuid()):
            self._pay(original)
        refund = self._refund_of(original)
        refund.partner_id = self.eg_other_customer

        errors = refund._l10n_eg_edi_pos_check_data()
        self.assertTrue(any('must match' in e for e in errors))

    def test_non_refund_with_negative_line_returns_error(self):
        """A new sale containing a negative-quantity line is rejected — negatives
        are only allowed on refund orders."""
        order = self._create_unpaid_order(lines=[
            {'product_id': self.eg_product_untaxed.product_variant_id.id, 'qty': 1.0},
            {'product_id': self.eg_product_untaxed.product_variant_id.id, 'qty': -1.0},
        ])
        errors = order._l10n_eg_edi_pos_check_data()
        self.assertTrue(any('Negative quantities' in e for e in errors))

    def test_threshold_domestic_person_no_vat_returns_error(self):
        """Above-threshold sales to a domestic individual without a National ID
        trip the threshold guard and are rejected."""
        self.env['ir.config_parameter'].sudo().set_float('l10n_eg_edi_eta.invoicing_threshold', 1.0)
        self.eg_individual_customer._set_additional_identifier('EG_NIN', False)
        order = self._create_unpaid_order()
        errors = order._l10n_eg_edi_pos_check_data()
        self.assertTrue(any('National ID' in e for e in errors))

    def test_threshold_domestic_person_with_vat_passes(self):
        """Same above-threshold case but the individual has a National ID —
        check_data returns no threshold error."""
        self.env['ir.config_parameter'].sudo().set_float('l10n_eg_edi_eta.invoicing_threshold', 1.0)
        order = self._create_unpaid_order()
        errors = order._l10n_eg_edi_pos_check_data()
        self.assertFalse(any('National ID' in e for e in errors))

    def test_threshold_foreign_person_requires_foreign_id(self):
        """Above-threshold sales to a foreign individual are rejected until a
        Foreign ID is set; below the threshold it stays optional."""
        order = self._create_unpaid_order(partner=self.foreign_customer)
        self.assertFalse(any('Foreign ID' in e for e in order._l10n_eg_edi_pos_check_data()))

        self.env['ir.config_parameter'].sudo().set_float('l10n_eg_edi_eta.invoicing_threshold', 1.0)
        self.assertTrue(any('Foreign ID' in e for e in order._l10n_eg_edi_pos_check_data()))

        self.foreign_customer.vat = False
        self.foreign_customer._set_additional_identifier('EG_FID', 'L898902C')
        self.assertFalse(any('Foreign ID' in e for e in order._l10n_eg_edi_pos_check_data()))

    def test_foreign_id_only_available_for_foreign_partners(self):
        """The Foreign ID is offered in the identifiers menu of non-Egyptian
        partners only, and accepts up to 9 letters or digits."""
        self.assertIn('EG_FID', self.foreign_customer.available_additional_identifiers_metadata)
        self.assertNotIn('EG_FID', self.eg_individual_customer.available_additional_identifiers_metadata)
        self.foreign_customer.vat = False
        self.foreign_customer._set_additional_identifier('EG_FID', 'C01X0056J')
        for invalid_id in ('A123-4567', 'A' * 10):
            with self.assertRaises(ValidationError):
                self.foreign_customer._set_additional_identifier('EG_FID', invalid_id)

    def test_branch_vat_equals_partner_vat_returns_error(self):
        """The branch and the customer cannot share the same VAT — check_data
        flags the collision."""
        self.eg_other_customer.vat = self.eg_branch_partner.vat
        order = self._create_unpaid_order(partner=self.eg_other_customer)
        errors = order._l10n_eg_edi_pos_check_data()
        self.assertTrue(any('same VAT' in e for e in errors))

    def test_branch_address_missing_field_returns_error(self):
        """Stripping any of country/state/city/street/building_no on the branch
        fails ``_l10n_eg_validate_info_address`` and is reported by check_data."""
        self.eg_branch_partner.city = False
        order = self._create_unpaid_order()
        errors = order._l10n_eg_edi_pos_check_data()
        self.assertTrue(any('address' in e for e in errors))

    def test_tax_without_eta_code_returns_error(self):
        """A line whose tax has no ``l10n_eg_eta_code`` is rejected — the payload
        builder cannot derive taxType/subType without it."""
        self.eg_product_untaxed.taxes_id = [Command.set(self.eg_tax_uncoded.ids)]
        order = self._create_unpaid_order()
        errors = order._l10n_eg_edi_pos_check_data()
        self.assertTrue(any('ETA tax code' in e for e in errors))

    def test_uom_without_unit_code_returns_error(self):
        """A line whose UoM has no ``l10n_eg_unit_code_id.code`` is rejected —
        the payload builder needs it for ``itemData[].unitType``."""
        self.env.ref('uom.product_uom_unit').l10n_eg_unit_code_id = False
        order = self._create_unpaid_order()
        errors = order._l10n_eg_edi_pos_check_data()
        self.assertTrue(any('unit-of-measure' in e for e in errors))

    def test_all_valid_returns_empty(self):
        """Happy path with every fixture intact — check_data returns []."""
        order = self._create_unpaid_order()
        self.assertEqual(order._l10n_eg_edi_pos_check_data(), [])

    # ------------------------------------------------------------------ #
    #  Payload builders                                                  #
    # ------------------------------------------------------------------ #

    def test_refund_has_receipt_type_r_and_reference_uuid(self):
        """A refund's payload has ``documentType.receiptType == 'r'`` and
        ``header.referenceUUID == original.l10n_eg_edi_pos_uuid``."""
        original = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_accepts_any_uuid()):
            self._pay(original)
        original_uuid = original.l10n_eg_edi_pos_uuid
        refund = self._refund_of(original)

        payload = refund._l10n_eg_edi_pos_build_receipt()
        self.assertEqual(payload['documentType']['receiptType'], 'r')
        self.assertEqual(payload['header']['referenceUUID'], original_uuid)

    def test_resend_with_existing_uuid_has_reference_old_uuid(self):
        """When the order already has ``l10n_eg_edi_pos_uuid`` set, the next
        payload carries it as ``header.referenceOldUUID``."""
        order = self._create_unpaid_order()
        order.l10n_eg_edi_pos_uuid = 'PREVIOUS-UUID'
        payload = order._l10n_eg_edi_pos_build_receipt()
        self.assertEqual(payload['header']['referenceOldUUID'], 'PREVIOUS-UUID')

    def test_exchange_rate_zero_when_same_currency(self):
        """When order currency equals company currency, ``header.exchangeRate``
        is 0 (the rate field is unused)."""
        order = self._create_unpaid_order()
        self.assertEqual(order.currency_id, self.env.company.currency_id)
        payload = order._l10n_eg_edi_pos_build_receipt()
        self.assertEqual(payload['header']['exchangeRate'], 0)

    def test_exchange_rate_computed_when_different_currency(self):
        """Foreign-currency order — ``header.exchangeRate`` equals
        ``abs(converted_local_amount / amount_total)`` (EGP per foreign unit)."""
        self.pos_config_eur.journal_id.write({
            'l10n_eg_branch_id': self.eg_branch_partner.id,
            'l10n_eg_branch_identifier': '0',
            'l10n_eg_activity_type_id': self.env.ref('l10n_eg_edi_eta.l10n_eg_activity_type_8121').id,
        })
        self.pos_config_eur.sudo().write({
            'l10n_eg_edi_pos_enable': True,
            'l10n_eg_edi_pos_preprod': True,
            'l10n_eg_edi_pos_client_id': 'x',
            'l10n_eg_edi_pos_client_secret': 'x',
            'l10n_eg_edi_pos_serial_number': 'x',
        })
        eur = self.env.ref('base.EUR')
        eur.rate_ids.unlink()
        self.env['res.currency.rate'].create({
            'rate': 2.0,
            'currency_id': eur.id,
            'company_id': self.env.company.id,
            'name': '2020-01-01',
        })
        order, _ = self.create_backend_pos_order({
            'pos_config': self.pos_config_eur,
            'line_data': [{'product_id': self.eg_product_untaxed.product_variant_id.id, 'qty': 1.0}],
            'order_data': {'partner_id': self.eg_individual_customer.id},
        })

        payload = order._l10n_eg_edi_pos_build_receipt()
        self.assertAlmostEqual(payload['header']['exchangeRate'], 0.5)

    def test_foreign_partner_buyer_type_f_with_id_and_name(self):
        """Non-EG partner → ``buyer.type == 'F'`` and id+name are always
        populated regardless of order total."""
        self.foreign_customer.vat = False
        self.foreign_customer._set_additional_identifier('EG_FID', 'L898902C')
        order = self._create_unpaid_order(partner=self.foreign_customer)
        payload = order._l10n_eg_edi_pos_build_receipt()
        self.assertEqual(payload['buyer']['type'], 'F')
        self.assertEqual(payload['buyer']['id'], 'L898902C')
        self.assertEqual(payload['buyer']['name'], self.foreign_customer.name)

    def test_domestic_person_above_threshold_includes_vat_and_name(self):
        """Domestic 'P' partner with total ≥ threshold → buyer includes
        ``id`` (National ID) and ``name``."""
        self.env['ir.config_parameter'].sudo().set_float('l10n_eg_edi_eta.invoicing_threshold', 1.0)
        order = self._create_unpaid_order()
        payload = order._l10n_eg_edi_pos_build_receipt()
        self.assertEqual(payload['buyer']['type'], 'P')
        self.assertEqual(payload['buyer']['id'], self.eg_individual_customer._get_additional_identifier('EG_NIN'))
        self.assertEqual(payload['buyer']['name'], self.eg_individual_customer.name)

    def test_domestic_person_below_threshold_omits_vat_and_name(self):
        """Domestic 'P' partner with total < threshold → buyer only has
        ``type`` and ``paymentNumber``."""
        order = self._create_unpaid_order()
        payload = order._l10n_eg_edi_pos_build_receipt()
        self.assertEqual(payload['buyer']['type'], 'P')
        self.assertNotIn('id', payload['buyer'])
        self.assertNotIn('name', payload['buyer'])

    def test_discount_between_0_and_100_uses_discounted_price(self):
        """A line with discount in (0, 100) computes taxableItem amounts on
        ``price_unit * (1 - discount/100)``."""
        order = self._create_unpaid_order(lines=[
            {'product_id': self.eg_product_untaxed.product_variant_id.id, 'qty': 1.0, 'discount': 10.0},
        ])
        payload = order._l10n_eg_edi_pos_build_receipt()
        item = payload['itemData'][0]
        self.assertAlmostEqual(item['netSale'], 9.0)
        self.assertAlmostEqual(item['totalSale'], 10.0)

    def test_discount_at_zero_or_100_uses_full_price(self):
        """At discount 0 and 100, rate_before_discount stays 1, so totalSale is
        not scaled up and equals netSale (100% must not divide by zero)."""
        no_discount = self._create_unpaid_order(lines=[
            {'product_id': self.eg_product_untaxed.product_variant_id.id, 'qty': 1.0, 'discount': 0.0},
        ])
        payload = no_discount._l10n_eg_edi_pos_build_receipt()
        item = payload['itemData'][0]
        self.assertAlmostEqual(item['netSale'], item['totalSale'])
        self.assertAlmostEqual(item['netSale'], 10.0)

        full_discount = self._create_unpaid_order(lines=[
            {'product_id': self.eg_product_untaxed.product_variant_id.id, 'qty': 1.0, 'discount': 100.0},
        ])
        full_item = full_discount._l10n_eg_edi_pos_build_receipt()['itemData'][0]
        self.assertAlmostEqual(full_item['netSale'], 0.0)
        self.assertAlmostEqual(full_item['totalSale'], 0.0)

    def test_negative_line_routed_to_global_discounts(self):
        """On a non-refund order, a negative-amount line lands in
        ``extraReceiptDiscountData``, not in ``itemData``."""
        order = self._create_unpaid_order(lines=[
            {'product_id': self.eg_product_untaxed.product_variant_id.id, 'qty': 1.0},
            {'product_id': self.eg_product_untaxed.product_variant_id.id, 'qty': 1.0, 'price_unit': -3.0},
        ])
        payload = order._l10n_eg_edi_pos_build_receipt()
        self.assertEqual(len(payload['itemData']), 1)
        self.assertEqual(len(payload['extraReceiptDiscountData']), 1)

    def test_multi_tax_line_produces_separate_taxable_items(self):
        """A line with two taxes produces two entries in its
        ``taxableItems`` block, one per tax type."""
        self.eg_product_untaxed.taxes_id = [Command.set([self.eg_tax_vat.id, self.eg_tax_table.id])]
        order = self._create_unpaid_order()
        payload = order._l10n_eg_edi_pos_build_receipt()
        taxable_items = payload['itemData'][0]['taxableItems']
        self.assertEqual(len(taxable_items), 2)
        rate_by_type = {item['taxType']: item['rate'] for item in taxable_items}
        self.assertEqual(rate_by_type['T1'], 14.0)
        self.assertEqual(rate_by_type['T3'], 0)

    def test_refund_negative_line_stays_in_item_data(self):
        """On a refund, a negative-qty line stays in ``itemData`` — the
        negative-line routing only applies to non-refund orders."""
        original = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_accepts_any_uuid()):
            self._pay(original)
        refund = self._refund_of(original)
        self.assertTrue(any(line.qty < 0 for line in refund.lines))

        payload = refund._l10n_eg_edi_pos_build_receipt()
        self.assertEqual(len(payload['itemData']), 1)
        self.assertEqual(payload['extraReceiptDiscountData'], [])

    # ------------------------------------------------------------------ #
    #  Send flow                                                         #
    # ------------------------------------------------------------------ #

    def test_send_with_invalid_data_yields_error_state_and_skips_http(self):
        """check_data failure short-circuits the send: state=error[_test],
        to_invoice=False, no http call."""
        self.eg_product_untaxed.taxes_id = [Command.set(self.eg_tax_uncoded.ids)]
        order = self._create_unpaid_order()
        with self._assert_no_eta_call():
            self._pay(order)
        self.assertEqual(order.l10n_eg_edi_pos_state, 'error_test')
        self.assertFalse(order.to_invoice)

    def test_warning_blocking_level_keeps_state_to_send_and_clears_uuid(self):
        """A 'warning' blocking level (retryable transport error) parks the
        order in to_send with the uuid cleared for the next retry."""
        order = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_response_warning()):
            self._pay(order)
        self.assertEqual(order.l10n_eg_edi_pos_state, 'to_send')
        self.assertEqual(order.l10n_eg_edi_pos_uuid, '')
        self.assertFalse(order.to_invoice)

    def test_error_blocking_level_yields_error_state_and_to_invoice_false(self):
        """A non-retryable 'error' blocking level lands the order in
        error[_test] with the uuid cleared."""
        order = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_response_error()):
            self._pay(order)
        self.assertEqual(order.l10n_eg_edi_pos_state, 'error_test')
        self.assertEqual(order.l10n_eg_edi_pos_uuid, '')
        self.assertFalse(order.to_invoice)

    def test_accepted_document_yields_sent_state_with_qr_and_chatter_attachment(self):
        """Acceptance lands the order in sent[_test]: QR populated, submission
        uuid set, error cleared, envelope attached to a chatter message."""
        order = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_accepts_any_uuid(submission_id='SUB-A')):
            self._pay(order)
        self.assertEqual(order.l10n_eg_edi_pos_state, 'sent_test')
        self.assertTrue(order.l10n_eg_edi_pos_qr)
        self.assertEqual(order.l10n_eg_edi_pos_submission_uuid, 'SUB-A')
        self.assertEqual(order.l10n_eg_edi_pos_error, '')
        messages_with_attachment = order.message_ids.filtered(lambda m: m.attachment_ids)
        self.assertTrue(messages_with_attachment, "Expected a chatter message carrying the envelope")
        attached_envelope = messages_with_attachment.attachment_ids.filtered(
            lambda a: a.res_field == 'l10n_eg_edi_pos_json_doc_file'
        )
        self.assertTrue(attached_envelope, "Expected the envelope attachment to be linked to the chatter post")

    def test_rejected_document_yields_rejected_state_with_uuid_retained(self):
        """Rejection lands the order in rejected[_test] with the uuid retained
        so a resend can carry it as referenceOldUUID."""
        order = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_rejects_any_uuid(message='Bad VAT')):
            self._pay(order)
        self.assertEqual(order.l10n_eg_edi_pos_state, 'rejected_test')
        self.assertTrue(order.l10n_eg_edi_pos_uuid)
        self.assertIn('Bad VAT', order.l10n_eg_edi_pos_error)
        self.assertFalse(order.to_invoice)

    def test_unknown_response_shape_yields_error_state(self):
        """Empty data with no accept/reject for the uuid falls through to the
        "Unexpected response from ETA." error branch."""
        order = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_response_unknown()):
            self._pay(order)
        self.assertEqual(order.l10n_eg_edi_pos_state, 'error_test')
        self.assertIn('Unexpected response from ETA', order.l10n_eg_edi_pos_error)
        self.assertEqual(order.l10n_eg_edi_pos_uuid, '')

    def test_first_accepted_receipt_seeds_chain(self):
        """The first accepted receipt populates config.l10n_eg_edi_pos_last_uuid;
        that value becomes the previousUUID of the next receipt."""
        self.assertFalse(self.eg_pos_config.sudo().l10n_eg_edi_pos_last_uuid)
        order = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_accepts_any_uuid()):
            self._pay(order)
        self.assertEqual(self.eg_pos_config.sudo().l10n_eg_edi_pos_last_uuid, order.l10n_eg_edi_pos_uuid)

    def test_rejected_receipt_does_not_advance_chain(self):
        """A rejected receipt does not update config.last_uuid — the chain
        head stays at the previous accepted receipt's uuid."""
        first = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_accepts_any_uuid()):
            self._pay(first)
        chain_head = self.eg_pos_config.sudo().l10n_eg_edi_pos_last_uuid

        second = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_rejects_any_uuid(message='Nope')):
            self._pay(second)
        self.assertEqual(self.eg_pos_config.sudo().l10n_eg_edi_pos_last_uuid, chain_head)

    def test_errored_receipt_does_not_advance_chain(self):
        """A transport-errored receipt does not update config.last_uuid."""
        first = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_accepts_any_uuid()):
            self._pay(first)
        chain_head = self.eg_pos_config.sudo().l10n_eg_edi_pos_last_uuid

        second = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_response_error()):
            self._pay(second)
        self.assertEqual(self.eg_pos_config.sudo().l10n_eg_edi_pos_last_uuid, chain_head)

    def test_accepted_refund_advances_chain(self):
        """An accepted refund advances config.last_uuid to the refund's uuid."""
        original = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_accepts_any_uuid()):
            self._pay(original)
        refund = self._refund_of(original)
        with self._mock_eta(send_response=self._eta_accepts_any_uuid()):
            self._pay(refund)
        self.assertEqual(self.eg_pos_config.sudo().l10n_eg_edi_pos_last_uuid, refund.l10n_eg_edi_pos_uuid)

    # ------------------------------------------------------------------ #
    #  action_pos_order_paid                                             #
    # ------------------------------------------------------------------ #

    def test_replay_on_already_sent_order_is_idempotent(self):
        """Replaying ``action_pos_order_paid`` on an order in sent[_test] does
        not re-send (the http layer is not called)."""
        order = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_accepts_any_uuid()):
            self._pay(order)
        self.assertEqual(order.l10n_eg_edi_pos_state, 'sent_test')

        with self._assert_no_eta_call():
            order.action_pos_order_paid()

    def test_business_buyer_raises_user_error_before_super(self):
        """Selling to an EG business buyer (is_company=True) raises UserError
        before super() — no state change, no ETA call."""
        order = self._create_unpaid_order(partner=self.eg_business_customer)
        with self._assert_no_eta_call(), self.assertRaises(UserError):
            self._pay(order)

    def test_refund_with_business_buyer_does_not_raise(self):
        """The business-buyer guard only blocks new sales (``not refunded_order_id``).
        A refund of a business receipt that was created outside the guard — e.g. an
        order that predates EG EDI enablement, or was imported — must still submit.
        Both orders carry the business partner so the return-partner-match check in
        check_data is satisfied."""
        original = self._create_unpaid_order(partner=self.eg_individual_customer)
        with self._mock_eta(send_response=self._eta_accepts_any_uuid()):
            self._pay(original)
        original.partner_id = self.eg_business_customer
        refund = self._refund_of(original)  # inherits the business partner → match OK
        with self._mock_eta(send_response=self._eta_accepts_any_uuid()):
            self._pay(refund)
        self.assertEqual(refund.l10n_eg_edi_pos_state, 'sent_test')

    def test_resend_after_rejected_carries_reference_old_uuid(self):
        """A resend of a rejected[_test] order rebuilds the payload with
        header.referenceOldUUID set to the retained uuid."""
        order = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_rejects_any_uuid()):
            self._pay(order)
        self.assertEqual(order.l10n_eg_edi_pos_state, 'rejected_test')
        rejected_uuid = order.l10n_eg_edi_pos_uuid
        self.assertTrue(rejected_uuid)

        with self._mock_eta(send_response=self._eta_accepts_any_uuid()):
            order.action_l10n_eg_edi_pos_resend()
        header = self._read_envelope_json(order)['request']['header']
        self.assertEqual(header.get('referenceOldUUID'), rejected_uuid)

    def test_resend_after_error_has_no_reference_old_uuid(self):
        """A resend of an error[_test] order (uuid cleared) rebuilds the
        payload without header.referenceOldUUID."""
        order = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_response_error()):
            self._pay(order)
        self.assertEqual(order.l10n_eg_edi_pos_state, 'error_test')
        self.assertFalse(order.l10n_eg_edi_pos_uuid)

        with self._mock_eta(send_response=self._eta_accepts_any_uuid()):
            order.action_l10n_eg_edi_pos_resend()
        header = self._read_envelope_json(order)['request']['header']
        self.assertNotIn('referenceOldUUID', header)

    # ------------------------------------------------------------------ #
    #  Token cache                                                       #
    # ------------------------------------------------------------------ #

    def test_cached_token_returned_without_http(self):
        """A cached access_token whose expiry is comfortably in the future is
        returned without an http call."""
        self.eg_pos_config.sudo().write({
            'l10n_eg_edi_pos_access_token': 'precached-token',
            'l10n_eg_edi_pos_token_expiry': datetime.now() + timedelta(hours=1),
        })
        with self._assert_no_eta_call():
            token, error = self.eg_pos_config._l10n_eg_edi_pos_get_token()
        self.assertEqual(token, 'precached-token')
        self.assertEqual(error, '')

    def test_token_within_60s_of_expiry_triggers_reauth(self):
        """A cached token whose expiry is within 60 s of now triggers a re-auth;
        the cache is updated with the new token and expiry."""
        self.eg_pos_config.sudo().write({
            'l10n_eg_edi_pos_access_token': 'stale-token',
            'l10n_eg_edi_pos_token_expiry': datetime.now() + timedelta(seconds=30),
        })
        with self._mock_eta(token='fresh-token', expires_in=3600):
            token, error = self.eg_pos_config._l10n_eg_edi_pos_get_token()
        self.assertEqual(token, 'fresh-token')
        self.assertEqual(error, '')
        self.assertEqual(self.eg_pos_config.sudo().l10n_eg_edi_pos_access_token, 'fresh-token')

    def test_response_missing_access_token_or_expires_in_returns_error_without_caching(self):
        """An auth response missing ``access_token`` or ``expires_in`` returns
        ``('', error)`` and leaves the cache untouched."""
        self.eg_pos_config.sudo().write({
            'l10n_eg_edi_pos_access_token': False,
            'l10n_eg_edi_pos_token_expiry': False,
        })
        with self._mock_eta(auth_response={'data': {}}):
            token, error = self.eg_pos_config._l10n_eg_edi_pos_get_token()
        self.assertEqual(token, '')
        self.assertTrue(error)
        self.assertFalse(self.eg_pos_config.sudo().l10n_eg_edi_pos_access_token)
        self.assertFalse(self.eg_pos_config.sudo().l10n_eg_edi_pos_token_expiry)

    def test_successful_auth_persists_expiry_as_now_plus_expires_in(self):
        """A successful auth at frozen time T sets
        ``l10n_eg_edi_pos_token_expiry == T + expires_in seconds``."""
        self.eg_pos_config.sudo().write({
            'l10n_eg_edi_pos_access_token': False,
            'l10n_eg_edi_pos_token_expiry': False,
        })
        frozen = datetime(2026, 1, 1, 12, 0, 0)
        with freeze_time(frozen), self._mock_eta(token='fresh-token', expires_in=3600):
            token, error = self.eg_pos_config._l10n_eg_edi_pos_get_token()
        self.assertEqual(token, 'fresh-token')
        self.assertEqual(error, '')
        self.assertEqual(
            self.eg_pos_config.sudo().l10n_eg_edi_pos_token_expiry,
            frozen + timedelta(seconds=3600),
        )

    # ------------------------------------------------------------------ #
    #  Envelope                                                          #
    # ------------------------------------------------------------------ #

    def test_envelope_written_on_errored_send(self):
        """A transport-errored send still populates ``l10n_eg_edi_pos_json_doc_file``
        with the request and the error response (audit requirement)."""
        order = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_response_error()):
            self._pay(order)
        self.assertEqual(order.l10n_eg_edi_pos_state, 'error_test')
        self.assertTrue(order.l10n_eg_edi_pos_json_doc_file)

        envelope = self._read_envelope_json(order)
        self.assertIn('request', envelope)
        self.assertIn('response', envelope)

    def test_resend_overwrites_envelope_and_invalidates_cache(self):
        """A resend overwrites the envelope with the new request/response and
        invalidates the recordset cache so reads return the fresh bytes."""
        order = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_response_error(message='first try')):
            self._pay(order)
        envelope_first = self._read_envelope_json(order)

        with self._mock_eta(send_response=self._eta_accepts_any_uuid(submission_id='SUB-RESENT')):
            order.action_l10n_eg_edi_pos_resend()
        envelope_second = self._read_envelope_json(order)

        self.assertNotEqual(envelope_first, envelope_second)
        self.assertEqual(envelope_second['response'].get('submissionId'), 'SUB-RESENT')

    def test_chatter_attachment_only_linked_on_accept(self):
        """A chatter message carrying the envelope attachment is posted only on
        accept; reject/error leave the envelope unattached to chatter."""
        accepted = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_accepts_any_uuid()):
            self._pay(accepted)
        accepted_envelope_messages = accepted.message_ids.filtered(
            lambda m: any(a.res_field == 'l10n_eg_edi_pos_json_doc_file' for a in m.attachment_ids)
        )
        self.assertTrue(accepted_envelope_messages, "Expected a chatter message linking the envelope on accept")

        rejected = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_rejects_any_uuid()):
            self._pay(rejected)
        self.assertTrue(rejected.l10n_eg_edi_pos_json_doc_file, "Envelope must still be written on reject")
        rejected_envelope_messages = rejected.message_ids.filtered(
            lambda m: any(a.res_field == 'l10n_eg_edi_pos_json_doc_file' for a in m.attachment_ids)
        )
        self.assertFalse(rejected_envelope_messages, "Reject must not link the envelope to a chatter message")
