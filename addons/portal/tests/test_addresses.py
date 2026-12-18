# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch

from odoo.tests import HttpCase, tagged
from odoo.tests.common import JsonRpcException
from odoo.tools import mute_logger, urls

from odoo.addons.base.tests.common import BaseCommon


@tagged('-at_install', 'post_install')
class TestPortalAddresses(BaseCommon, HttpCase):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.country_be = cls.quick_ref('base.be')
        cls.env.company.country_id = cls.country_be
        cls.portal_user = cls._create_new_portal_user()
        cls.internal_user = cls._create_new_internal_user()
        cls.default_address_values = {
            'name': 'Odoo Farm 3',
            'email': 'o@d.oo',
            'street': 'Rue de Ramillies 1',
            'city': 'Ramillies',
            'zip': '1367',
            'country_id': cls.country_be.id,
            'phone': '+323333333333333',
        }
        base_url = cls.base_url()
        cls.submit_url = urls.urljoin(base_url, '/my/address/submit')
        cls.archive_url = urls.urljoin(base_url, '/my/address/archive')

        # Company tree-like hierarchy
        #       Company
        #       /     \
        #      A       B
        cls.account_a = cls._create_new_portal_user(login='portal_a')
        cls.account_b = cls._create_new_portal_user(login='portal_b')
        cls.company_partner = cls.env['res.partner'].create({
            'name': 'Test Odoo SA',
            'email': 'odoo@odoo.com',
            'street': 'Chau. de Namur 40',
            'city': 'Ramillies',
            'zip': '1367',
            'country_id': cls.country_be.id,
            'phone': '+3200000000000',
        })
        (cls.account_a.partner_id + cls.account_b.partner_id).write({
            'parent_id': cls.company_partner.id,
        })

    # Some utils c/p from payment http_common
    def _make_http_post_request(self, url, data=None):
        """ Make an HTTP POST request to the provided URL.

        :param str url: The URL to make the request to
        :param dict data: The data to be send in the request body
        :return: The response of the request
        :rtype: :class:`requests.models.Response`
        """
        formatted_data = self._format_http_request_payload(payload=data)
        return self.url_open(url, data=formatted_data)

    def _format_http_request_payload(self, payload=None):
        """ Format a request payload to replace float values by their string representation.

        :param dict payload: The payload to format
        :return: The formatted payload
        :rtype: dict
        """
        formatted_payload = {}
        if payload is not None:
            for k, v in payload.items():
                formatted_payload[k] = str(v) if isinstance(v, float) else v
        return formatted_payload

    def _submit_address_values(self, values):
        return self._make_http_post_request(self.submit_url, values).json()

    def test_required_values(self):
        """Check that empty values for required fields are correctly caught."""
        self.authenticate(self.portal_user.login, self.portal_user.login)
        csrf_token = self.csrf_token()
        for fname in ('name', 'email', 'street', 'city', 'country_id', 'phone'):
            res = self._submit_address_values({
                **self.default_address_values,
                'csrf_token': csrf_token,
                'partner_id': self.portal_user.partner_id.id,
                fname: '',
            })
            self.assertIn(fname, res['invalid_fields'])

    def test_email_validation(self):
        """Check that wrong email values are correctly caught."""
        self.authenticate(self.portal_user.login, self.portal_user.login)
        csrf_token = self.csrf_token()
        res = self._submit_address_values({
            **self.default_address_values,
            'csrf_token': csrf_token,
            'email': 'hello',
            'street': False,
        })
        self.assertIn('email', res['invalid_fields'])
        res = self._submit_address_values({
            **self.default_address_values,
            'csrf_token': csrf_token,
            'email': 'hello@.com',
            'street': False,
        })
        self.assertIn('email', res['invalid_fields'])
        res = self._submit_address_values({
            **self.default_address_values,
            'csrf_token': csrf_token,
            'email': 'hello@oo.',
            'street': False,
        })
        self.assertIn('email', res['invalid_fields'])

    def test_internal_user_cannot_update_name(self):
        self.authenticate(self.internal_user.login, self.internal_user.login)
        csrf_token = self.csrf_token()

        internal_partner = self.internal_user.partner_id
        # Fill the incomplete address
        internal_partner.write(self.default_address_values)

        # Try to update the account name
        res = self._submit_address_values({
            **self.default_address_values,
            'name': 'My name is nobody',
            'csrf_token': csrf_token,
            'partner_id': internal_partner.id,
        })
        self.assertIn('name', res['invalid_fields'])

    def test_internal_user_cannot_update_email(self):
        self.authenticate(self.internal_user.login, self.internal_user.login)
        csrf_token = self.csrf_token()

        internal_partner = self.internal_user.partner_id
        # Fill the incomplete address
        internal_partner.write(self.default_address_values)

        # Try to update the account email
        res = self._submit_address_values({
            **self.default_address_values,
            'email': 'new_email@hohoho.com',
            'csrf_token': csrf_token,
            'partner_id': internal_partner.id,
        })
        self.assertIn('email', res['invalid_fields'])

    def test_vat_update(self):
        self.authenticate(self.portal_user.login, self.portal_user.login)
        csrf_token = self.csrf_token()

        res = self._submit_address_values({
            **self.default_address_values,
            'vat': 'BE0926372368',
            'csrf_token': csrf_token,
            'partner_id': self.portal_user.partner_id.id,
        })
        self.assertEqual(res, {'redirectUrl': '/my/addresses'})
        self.assertRecordValues(
            self.portal_user.partner_id,
            [{**self.default_address_values, 'vat': 'BE0926372368'}],
        )

    def test_vat_update_if_not_set(self):
        self.authenticate(self.portal_user.login, self.portal_user.login)
        csrf_token = self.csrf_token()

        with patch(
            "odoo.addons.portal.models.res_partner.ResPartner._has_confirmed_documents",
            return_value=True
        ):
            res = self._submit_address_values({
                **self.default_address_values,
                "vat": "BE0926372368",
                "csrf_token": csrf_token,
                "partner_id": self.portal_user.partner_id.id,
            })
            self.assertEqual(res, {"redirectUrl": "/my/addresses"})
            # User should be able to update vat if not set
            self.assertRecordValues(
                self.portal_user.partner_id,
                [{**self.default_address_values, "vat": "BE0926372368"}],
            )

    def test_vat_update_with_parent_name(self):
        self.authenticate(self.portal_user.login, self.portal_user.login)
        csrf_token = self.csrf_token()
        address_values = {
            **self.default_address_values,
            "parent_name": "parent company",
            "csrf_token": csrf_token,
            "partner_id": self.portal_user.partner_id.id,
        }
        # Create parent company of current partner
        self._submit_address_values(address_values)
        # Now try to update vat on partner which have parent company set
        res = self._submit_address_values({**address_values, "vat": "BE0926372368"})
        self.assertEqual(res, {'redirectUrl': '/my/addresses'})
        self.assertRecordValues(
            self.portal_user.partner_id,
            [{**self.default_address_values, "vat": "BE0926372368"}],
        )

    def test_addtional_identifiers_update(self):
        self.authenticate(self.portal_user.login, self.portal_user.login)
        csrf_token = self.csrf_token()

        res = self._submit_address_values({
            **self.default_address_values,
            "ma_ice": "001561191000066",
            "csrf_token": csrf_token,
            "partner_id": self.portal_user.partner_id.id,
        })
        self.assertEqual(res, {"redirectUrl": "/my/addresses"})
        self.assertRecordValues(
            self.portal_user.partner_id,
            [{**self.default_address_values, "additional_identifiers": {"MA_ICE": "001561191000066"}}],
        )

    def test_addtional_identifiers_update_on_child_addresses(self):
        self.authenticate(self.account_a.login, self.account_a.login)
        csrf_token = self.csrf_token()

        res = self._submit_address_values({
            **self.default_address_values,
            "MA_ICE": "001561191000066",
            "csrf_token": csrf_token,
            "partner_id": self.account_a.partner_id.id,
        })
        self.assertIn("MA_ICE", res["invalid_fields"])

    def test_additional_identifiers_with_invalid_value(self):
        self.authenticate(self.account_a.login, self.account_a.login)
        csrf_token = self.csrf_token()
        address_values = {
            **self.default_address_values,
            "MA_ICE": "Invalid ICE",
            "csrf_token": csrf_token,
            "partner_id": self.account_a.partner_id.id,
        }
        # Invalid identifiers should not raise error
        res = self._submit_address_values(address_values)
        self.assertIn("MA_ICE", res["invalid_fields"])

    def test_unchanged_identifier_preserves_other_identifiers_for_child_contact(self):
        """Test that an identifier preserves existing identifiers of a child contact."""
        self.authenticate(self.account_a.login, self.account_a.login)
        self.account_a.partner_id.additional_identifiers = {"DUNS": "372441183", "ID_TKU": "999999"}

        res = self._submit_address_values({
            **self.default_address_values,
            "DUNS": "372441183",
            "csrf_token": self.csrf_token(),
            "partner_id": self.account_a.partner_id.id,
        })
        self.assertEqual(res, {"redirectUrl": "/my/addresses"})
        # Ensure the existing identifier is preserved.
        self.assertRecordValues(
            self.account_a.partner_id,
            [{"additional_identifiers": {"DUNS": "372441183", "ID_TKU": "999999"}}]
        )

    def test_additional_identifiers_uncompany_is_preserved_on_unchanged_value(self):
        """An unchanged company additional identifier must survive the address
        write-back and not be dropped (issue #299760)."""
        self.authenticate(self.account_a.login, self.account_a.login)
        csrf_token = self.csrf_token()
        # Give the child address its own MA_ICE equal to the submitted value.
        self.account_a.partner_id.write({'additional_identifiers': {'MA_ICE': '001561191000066'}})
        res = self._submit_address_values({
            **self.default_address_values,
            "MA_ICE": "001561191000066",
            "csrf_token": csrf_token,
            "partner_id": self.account_a.partner_id.id,
        })
        # No crash, address saved.
        self.assertEqual(res, {"redirectUrl": "/my/addresses"})
        # The unchanged identifier survives the write-back; before the fix the
        # validation loop popped it out of the dict, so the write dropped it.
        persisted = (
            self.env['res.partner'].sudo().browse(self.account_a.partner_id.id)
            .additional_identifiers or {}
        )
        self.assertTrue(
            persisted and 'MA_ICE' in persisted,
            msg=f"MA_ICE was dropped on write-back: {persisted}",
        )


    def test_company_name_update(self):
        self.authenticate(self.portal_user.login, self.portal_user.login)
        csrf_token = self.csrf_token()
        portal_partner = self.portal_user.partner_id
        address_values = {
            **self.default_address_values,
            "parent_name": "parent company",
            "csrf_token": csrf_token,
            "partner_id": portal_partner.id,
        }
        res = self._submit_address_values(address_values)
        self.assertEqual(res, {"redirectUrl": "/my/addresses"})
        self.assertEqual(portal_partner.parent_id.name, "parent company")
        self.assertTrue(portal_partner.parent_id.is_company)

        res = self._submit_address_values({**address_values, "parent_name": "New parent"})
        self.assertEqual(portal_partner.parent_id.name, "New parent")

    def test_cannot_update_vat_on_child_addresses(self):
        """Check that the VAT cannot be updated on a child address.

        Customers are supposed to update it through their main address (and the route /my/account)
        """
        self.authenticate(self.account_a.login, self.account_a.login)
        csrf_token = self.csrf_token()

        res = self._submit_address_values({
            **self.default_address_values,
            'vat': 'BE0926372368',
            'csrf_token': csrf_token,
            'partner_id': self.account_a.partner_id.id,
        })
        self.assertIn('vat', res['invalid_fields'])

    def test_main_address_update(self):
        self.authenticate(self.portal_user.login, self.portal_user.login)
        csrf_token = self.csrf_token()

        res = self._submit_address_values({
            **self.default_address_values,
            'csrf_token': csrf_token,
            'partner_id': self.portal_user.partner_id.id,
        })
        self.assertEqual(res, {'redirectUrl': '/my/addresses'})
        self.assertRecordValues(
            self.portal_user.partner_id,
            [self.default_address_values],
        )

    def test_success_url(self):
        self.authenticate(self.portal_user.login, self.portal_user.login)
        csrf_token = self.csrf_token()

        res = self._submit_address_values({
            **self.default_address_values,
            'csrf_token': csrf_token,
            'partner_id': self.portal_user.partner_id.id,
            'callback': '/my/beautiful/url',
        })
        self.assertEqual(res, {'redirectUrl': '/my/beautiful/url'})
        self.assertRecordValues(
            self.portal_user.partner_id,
            [self.default_address_values],
        )

    def test_billing_address_creation(self):
        self.authenticate(self.portal_user.login, self.portal_user.login)
        csrf_token = self.csrf_token()

        res = self._submit_address_values({
            **self.default_address_values,
            'csrf_token': csrf_token,
            'address_type': 'billing',
        })
        self.assertEqual(res, {'redirectUrl': '/my/addresses'})
        billing_address = self.portal_user.partner_id.child_ids
        self.assertTrue(len(billing_address) == 1)
        self.assertEqual(billing_address.type, 'invoice')
        self.assertRecordValues(
            self.portal_user.partner_id.child_ids,
            [self.default_address_values],
        )

    def test_delivery_address_creation(self):
        self.authenticate(self.portal_user.login, self.portal_user.login)
        csrf_token = self.csrf_token()

        res = self._submit_address_values({
            **self.default_address_values,
            'csrf_token': csrf_token,
            'address_type': 'delivery',
        })
        self.assertEqual(res, {'redirectUrl': '/my/addresses'})
        delivery_address = self.portal_user.partner_id.child_ids
        self.assertTrue(len(delivery_address) == 1)
        self.assertEqual(delivery_address.type, 'delivery')
        self.assertRecordValues(
            self.portal_user.partner_id.child_ids,
            [self.default_address_values],
        )

    def test_delivery_use_as_billing_address_creation(self):
        self.authenticate(self.portal_user.login, self.portal_user.login)
        csrf_token = self.csrf_token()

        res = self._submit_address_values({
            **self.default_address_values,
            'csrf_token': csrf_token,
            'address_type': 'delivery',
            'use_delivery_as_billing': '1',
        })
        self.assertEqual(res, {'redirectUrl': '/my/addresses'})
        delivery_address = self.portal_user.partner_id.child_ids
        self.assertTrue(len(delivery_address) == 1)
        self.assertEqual(delivery_address.type, 'other')
        self.assertRecordValues(
            self.portal_user.partner_id.child_ids,
            [self.default_address_values],
        )

    # def test_billing_address_update(self):

    # def test_delivery_address_update(self):

    def test_address_archiving(self):
        self.authenticate(self.account_a.login, self.account_a.login)

        # Address doesn't belong to logged in user
        with self.assertRaises(JsonRpcException):
            self.make_jsonrpc_request(
                self.archive_url, params={'partner_id': self.portal_user.partner_id.id},
            )

        # Cannot archive main address of customer
        with self.assertRaises(JsonRpcException), mute_logger('odoo.http'):
            self.make_jsonrpc_request(
                self.archive_url, params={'partner_id': self.account_a.partner_id.id},
            )

        # Cannot archive a contact address, even if it belongs to the user commercial partner
        with self.assertRaises(JsonRpcException):
            self.make_jsonrpc_request(
                self.archive_url, params={'partner_id': self.account_b.partner_id.id},
            )

        child_partner = self.env['res.partner'].create({
            'parent_id': self.account_a.partner_id.id,
            'type': 'delivery',
            'street': 'Nowhere',
            'name': 'Nobody',
        })
        self.assertTrue(child_partner.active)
        self.make_jsonrpc_request(
            self.archive_url, params={'partner_id': child_partner.id},
        )
        self.assertFalse(child_partner.active)
