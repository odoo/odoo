# Part of Odoo. See LICENSE file for full copyright and licensing details.

from contextlib import contextmanager
from unittest.mock import patch

from odoo import Command, models
from odoo.addons.base.models.ir_mail_server import extract_rfc2822_addresses
from odoo.addons.base.models.res_partner import ResPartner
from odoo.addons.base.tests.common import TransactionCaseWithUserDemo
from odoo.exceptions import AccessError, RedirectWarning, UserError, ValidationError
from odoo.tests import Form
from odoo.tests.common import new_test_user, tagged, TransactionCase, users, warmup

# samples use effective TLDs from the Mozilla public suffix
# list at http://publicsuffix.org
SAMPLES = [
    ('"Raoul Grosbedon" <raoul@chirurgiens-dentistes.fr> ', 'Raoul Grosbedon', 'raoul@chirurgiens-dentistes.fr'),
    ('ryu+giga-Sushi@aizubange.fukushima.jp', 'ryu+giga-sushi@aizubange.fukushima.jp', 'ryu+giga-sushi@aizubange.fukushima.jp'),
    ('Raoul chirurgiens-dentistes.fr', 'Raoul chirurgiens-dentistes.fr', ''),
    (" Raoul O'hara  <!@historicalsociety.museum>", "Raoul O'hara", '!@historicalsociety.museum'),
    ('Raoul Grosbedon <raoul@CHIRURGIENS-dentistes.fr> ', 'Raoul Grosbedon', 'raoul@chirurgiens-dentistes.fr'),
    ('Raoul megaraoul@chirurgiens-dentistes.fr', 'Raoul', 'megaraoul@chirurgiens-dentistes.fr'),
]


@tagged('res_partner')
@tagged('at_install', '-post_install')
class TestPartner(TransactionCaseWithUserDemo):

    @contextmanager
    def mockPartnerCalls(self):
        _original_create = ResPartner.create
        self._new_partners = self.env['res.partner']

        def _res_partner_create(model, *args, **kwargs):
            records = _original_create(model, *args, **kwargs)
            self._new_partners += records.sudo()
            return records

        with patch.object(ResPartner, 'create',
                          autospec=True, side_effect=_res_partner_create):
            yield

    def _check_find_or_create(self, test_string, expected_name, expected_email, expected_partner=False):
        with self.mockPartnerCalls():
            partner = self.env['res.partner'].find_or_create(test_string)
        if expected_partner:
            self.assertEqual(
                partner, expected_partner,
                f'Should have found {expected_partner.name} ({expected_partner.id}), found {partner.name} ({partner.id}) instead')
            self.assertFalse(self._new_partners)
        else:
            self.assertEqual(
                partner, self._new_partners,
                f'Should have created a partner, found {partner.name} ({partner.id}) instead'
            )
        self.assertEqual(partner.name, expected_name)
        self.assertEqual(partner.email or '', expected_email)
        return partner

    def test_archive_internal_partners(self):
        test_partner = self.env['res.partner'].create({'name':'test partner'})
        test_user = self.env['res.users'].create({
                                'login': 'test@odoo.com',
                                'partner_id': test_partner.id,
                                })
        # Cannot archive the partner
        with self.assertRaises(RedirectWarning):
            test_partner.with_user(self.env.ref('base.user_admin')).action_archive()
        with self.assertRaises(ValidationError):
            test_partner.with_user(self.user_demo).action_archive()

        # Can archive the user but the partner stays active
        test_user.action_archive()
        self.assertTrue(test_partner.active, 'Parter related to user should remain active')

        # Now we can archive the partner
        test_partner.action_archive()

        # Activate the user should reactivate the partner
        test_user.action_unarchive()
        self.assertTrue(test_partner.active, 'Activating user must active related partner')

    def test_email_formatted(self):
        """ Test various combinations of name / email, notably to check result
        of email_formatted field. """
        # multi create
        new_partners = self.env['res.partner'].create([{
            'name': "Vlad the Impaler",
            'email': f'vlad.the.impaler.{idx:02d}@example.com',
        } for idx in range(2)])
        self.assertEqual(
            sorted(new_partners.mapped('email_formatted')),
            sorted([f'"Vlad the Impaler" <vlad.the.impaler.{idx:02d}@example.com>' for idx in range(2)]),
            'Email formatted should be "name" <email>'
        )

        # test name_create with formatting / multi emails
        for source, (exp_name, exp_email, exp_email_formatted) in [
            (
                'Balázs <vlad.the.negociator@example.com>, vlad.the.impaler@example.com',
                ("Balázs", "vlad.the.negociator@example.com", '"Balázs" <vlad.the.negociator@example.com>')
            ),
            (
                'Balázs <vlad.the.impaler@example.com>',
                ("Balázs", "vlad.the.impaler@example.com", '"Balázs" <vlad.the.impaler@example.com>')
            ),
        ]:
            with self.subTest(source=source):
                new_partner_id = self.env['res.partner'].name_create(source)[0]
                new_partner = self.env['res.partner'].browse(new_partner_id)
                self.assertEqual(new_partner.name, exp_name)
                self.assertEqual(new_partner.email, exp_email)
                self.assertEqual(
                    new_partner.email_formatted, exp_email_formatted,
                    'Name_create should take first found email'
                )

        # check name updates and extract_rfc2822_addresses
        for source, exp_email_formatted, exp_addr in [
            (
                'Vlad the Impaler',
                '"Vlad the Impaler" <vlad.the.impaler@example.com>',
                ['vlad.the.impaler@example.com']
            ), (
                'Balázs', '"Balázs" <vlad.the.impaler@example.com>',
                ['vlad.the.impaler@example.com']
            ),
            # check with '@' in name
            (
                'Bike@Home', '"Bike@Home" <vlad.the.impaler@example.com>',
                ['Bike@Home', 'vlad.the.impaler@example.com']
            ), (
                'Bike @ Home@Home', '"Bike @ Home@Home" <vlad.the.impaler@example.com>',
                ['Home@Home', 'vlad.the.impaler@example.com']
            ), (
                'Balázs <email.in.name@example.com>',
                '"Balázs <email.in.name@example.com>" <vlad.the.impaler@example.com>',
                ['email.in.name@example.com', 'vlad.the.impaler@example.com']
            ),
        ]:
            with self.subTest(source=source):
                new_partner.write({'name': source})
                self.assertEqual(new_partner.email_formatted, exp_email_formatted)
                self.assertEqual(extract_rfc2822_addresses(new_partner.email_formatted), exp_addr)

        # check email updates
        new_partner.write({'name': 'Balázs'})
        for source, exp_email_formatted in [
            # encapsulated email
            (
                "Vlad the Impaler <vlad.the.impaler@example.com>",
                '"Balázs" <vlad.the.impaler@example.com>'
            ), (
                '"Balázs" <balazs@adam.hu>',
                '"Balázs" <balazs@adam.hu>'
            ),
            # multi email
            (
                "vlad.the.impaler@example.com, vlad.the.dragon@example.com",
                '"Balázs" <vlad.the.impaler@example.com,vlad.the.dragon@example.com>'
            ), (
                "vlad.the.impaler.com, vlad.the.dragon@example.com",
                '"Balázs" <vlad.the.dragon@example.com>'
            ), (
                'vlad.the.impaler.com, "Vlad the Dragon" <vlad.the.dragon@example.com>',
                '"Balázs" <vlad.the.dragon@example.com>'
            ),
            # falsy emails
            (False, False),
            ('', False),
            (' ', '"Balázs" <@ >'),
            ('notanemail', '"Balázs" <@notanemail>'),
        ]:
            with self.subTest(source=source):
                new_partner.write({'email': source})
                self.assertEqual(new_partner.email_formatted, exp_email_formatted)

    def test_find_or_create(self):
        original_partner = self.env['res.partner'].browse(
            self.env['res.partner'].name_create(SAMPLES[0][0])[0]
        )
        all_partners = []

        for (text_input, expected_name, expected_email), expected_partner, find_idx in zip(
            SAMPLES,
            [original_partner, False, False, False, original_partner, False,
             # patrick example
             False, False, False,
             # multi email
             False],
            [0, 0, 0, 0, 0, 0, 0, 6, 0, 0],
        ):
            with self.subTest(text_input=text_input):
                if not expected_partner and find_idx:
                    expected_partner = all_partners[find_idx]
                all_partners.append(
                    self._check_find_or_create(
                        text_input, expected_name, expected_email,
                        expected_partner=expected_partner,
                    )
                )

    def test_is_public(self):
        """ Check that base.partner_user is a public partner."""
        self.assertFalse(self.env.ref('base.public_user').active)
        self.assertFalse(self.env.ref('base.public_partner').active)
        self.assertTrue(self.env.ref('base.public_partner').is_public)

    def test_lang_computation_code(self):
        """ Check computation of lang: coming from installed languages, forced
        default value and propagation from parent."""
        default_lang_info = self.env['res.lang'].get_installed()[0]
        default_lang_code = default_lang_info[0]
        self.assertNotEqual(default_lang_code, 'de_DE')  # should not be the case, just to ease test
        self.assertNotEqual(default_lang_code, 'fr_FR')  # should not be the case, just to ease test

        # default is installed lang
        partner = self.env['res.partner'].create({'name': "Test Company"})
        self.assertEqual(partner.lang, default_lang_code)

        # check propagation of parent to child
        child = self.env['res.partner'].create({'name': 'First Child', 'parent_id': partner.id})
        self.assertEqual(child.lang, default_lang_code)

        # activate another languages to test language propagation when being in multi-lang
        self.env['res.lang']._activate_lang('de_DE')
        self.env['res.lang']._activate_lang('fr_FR')

        # default from context > default from installed
        partner = self.env['res.partner'].with_context(default_lang='de_DE').create({'name': "Test Company"})
        self.assertEqual(partner.lang, 'de_DE')
        first_child = self.env['res.partner'].create({'name': 'First Child', 'parent_id': partner.id})
        partner.write({'lang': 'fr_FR'})
        second_child = self.env['res.partner'].create({'name': 'Second Child', 'parent_id': partner.id})

        # check user input is kept
        self.assertEqual(partner.lang, 'fr_FR')
        self.assertEqual(first_child.lang, 'de_DE')
        self.assertEqual(second_child.lang, 'fr_FR')

    def test_create_ignores_default_user_ids(self):
        """ default_user_ids is meant for other models (e.g. the 'All Tasks'
        action), creating a partner with it must not re-link the user. """
        user = self.user_demo
        user_partner = user.partner_id
        partner_id, _name = self.env['res.partner'].with_context(
            default_user_ids=[Command.link(user.id)],
        ).name_create('Imported Customer')
        partner = self.env['res.partner'].browse(partner_id)
        self.assertFalse(partner.user_ids)
        self.assertEqual(user.partner_id, user_partner)

    def test_name_create(self):
        res_partner = self.env['res.partner']
        for text, expected_name, expected_mail in SAMPLES:
            with self.subTest(text=text):
                partner_id, dummy = res_partner.name_create(text)
                partner = res_partner.browse(partner_id)
                self.assertEqual(expected_name or expected_mail.lower(), partner.name)
                self.assertEqual(expected_mail.lower() or False, partner.email)

        # name_create supports default_email fallback
        partner = self.env['res.partner'].browse(
            self.env['res.partner'].with_context(
                default_email='John.Wick@example.com'
            ).name_create('"Raoulette Vachette" <Raoul@Grosbedon.fr>')[0]
        )
        self.assertEqual(partner.name, 'Raoulette Vachette')
        self.assertEqual(partner.email, 'raoul@grosbedon.fr')

        partner = self.env['res.partner'].browse(
            self.env['res.partner'].with_context(
                default_email='John.Wick@example.com'
            ).name_create('Raoulette Vachette')[0]
        )
        self.assertEqual(partner.name, 'Raoulette Vachette')
        self.assertEqual(partner.email, 'John.Wick@example.com')

        # ensure default_lang and lang in context are properly handled
        partner = self.env['res.partner'].browse(
            self.env['res.partner'].with_context(
                default_email='John.Wick@example.com',
                default_lang='en_US',
                lang=False
            ).name_create('Raoulette Vachette')[0]
        )
        self.assertEqual(partner.name, 'Raoulette Vachette')
        self.assertEqual(partner.lang, 'en_US')

        partner = self.env['res.partner'].browse(
            self.env['res.partner'].with_context(
                default_email='John.Wick@example.com',
                default_lang=False,
                lang='en_US'
            ).name_create('Raoulette Vachette')[0]
        )
        self.assertEqual(partner.name, 'Raoulette Vachette')
        self.assertEqual(partner.lang, 'en_US')

    def test_create_parent_lang_propagation(self):
        """ Ensure a parent company created from ``parent_name`` inherits the
            contact's explicitly set language instead of overriding it with the default.
        """
        self.env['res.lang']._activate_lang('fr_FR')
        partner = self.env['res.partner'].with_context(default_lang='en_US').create({
            'name': 'Jean Dupont',
            'parent_name': 'Dupont SARL',
            'lang': 'fr_FR'
        })
        self.assertEqual(partner.lang, 'fr_FR', 'Child contact language should be kept as fr_FR')
        self.assertEqual(partner.parent_id.lang, 'fr_FR', 'Parent company should inherit the contact\'s language')

    def test_name_search(self):
        res_partner = self.env['res.partner']
        sources = [
            ('"A Raoul Grosbedon" <raoul@chirurgiens-dentistes.fr>', False),
            ('B Raoul chirurgiens-dentistes.fr', True),
            ("C Raoul O'hara  <!@historicalsociety.museum>", True),
            ('ryu+giga-Sushi@aizubange.fukushima.jp', True),
        ]
        for name, active in sources:
            _partner_id, dummy = res_partner.with_context(default_active=active).name_create(name)
        partners = res_partner.name_search('Raoul')
        self.assertEqual(len(partners), 2, 'Incorrect search number result for name_search')
        partners = res_partner.name_search('Raoul', limit=1)
        self.assertEqual(len(partners), 1, 'Incorrect search number result for name_search with a limit')
        self.assertEqual(partners[0][1], 'B Raoul chirurgiens-dentistes.fr', 'Incorrect partner returned, should be the first active')

    def test_name_search_with_user(self):
        """ Check name_search on partner, especially with domain based on bypass_search_access
        user_ids field. Check specific SQL of name_search correctly handle joined tables. """
        test_partner = self.env['res.partner'].create({'name': 'Vlad the Impaler'})
        test_user = self.env['res.users'].create({'name': 'Vlad the Impaler', 'login': 'vlad', 'email': 'vlad.the.impaler@example.com'})

        ns_res = self.env['res.partner'].name_search('Vlad', operator='ilike')
        self.assertEqual(set(i[0] for i in ns_res), set((test_partner | test_user.partner_id).ids))

        ns_res = self.env['res.partner'].name_search('Vlad', domain=[('user_ids.email', 'ilike', 'vlad')])
        self.assertEqual(set(i[0] for i in ns_res), set(test_user.partner_id.ids))

        # Check a partner may be searched when current user has no access but sudo is used
        public_user = self.env.ref('base.public_user')
        with self.assertRaises(AccessError):
            test_partner.with_user(public_user).check_access('read')
        ns_res = self.env['res.partner'].with_user(public_user).sudo().name_search('Vlad', domain=[('user_ids.email', 'ilike', 'vlad')])
        self.assertEqual(set(i[0] for i in ns_res), set(test_user.partner_id.ids))

    def test_partner_merge_wizard_dst_partner_id(self):
        """ Check that dst_partner_id in merge wizard displays id along with partner name """
        test_partner = self.env['res.partner'].create({'name': 'Radu the Handsome'})
        expected_partner_name = '%s (%s)' % (test_partner.name, test_partner.id)

        partner_merge_wizard = self.env['base.partner.merge.automatic.wizard'].with_context(
            {'partner_show_db_id': True, 'default_dst_partner_id': test_partner}).new()
        self.assertEqual(
            partner_merge_wizard.dst_partner_id.display_name, expected_partner_name,
            "'Destination Contact' name should contain db ID in brackets"
        )

    def test_partner_with_falsy_type(self):
        partner = self.env['res.partner'].create({
            'name': 'Falsy Type Partner',
            'type': False,
        })
        self.assertEqual(partner.type, 'contact')
        partner.type = 'invoice'
        partner.write({'type': False})  # write with falsy value should keep previous value
        self.assertEqual(partner.type, 'invoice')

    def test_display_name_translation(self):
        self.env['res.lang']._activate_lang('fr_FR')
        self.env.ref('base.module_base')._update_translations(['fr_FR'])

        res_partner = self.env['res.partner']

        parent_contact = res_partner.create({
            'name': 'Parent',
            'type': 'contact',
        })

        child_contact = res_partner.create({
            'type': 'other',
            'parent_id': parent_contact.id,
        })

        self.assertEqual(child_contact.with_context(lang='en_US').display_name, 'Parent, Other')

        self.assertEqual(child_contact.with_context(lang='fr_FR').display_name, 'Parent, Autre')

    def test_main_user_id(self):
        """Test main_user_id compute, including OdooBot special case and priority among several users."""
        self.assertEqual(self.env.ref("base.partner_root").main_user_id, self.env.ref("base.user_root"))
        partner = self.env["res.partner"].create({"name": "Test Partner"})
        # archived users are ignored
        self.env["res.users"].create(
            {"active": False, "login": "archived_user", "partner_id": partner.id},
        )
        self.assertFalse(partner.main_user_id)
        # portal users are taken as last resort
        portal_user = self.env["res.users"].create(
            {
                "group_ids": [Command.set([self.ref("base.group_portal")])],
                "login": "portal_user",
                "partner_id": partner.id,
            },
        )
        self.assertEqual(partner.main_user_id, portal_user)
        # internal users are preferred over portal users
        internal_user = self.env["res.users"].create(
            {
                "group_ids": [Command.set([self.ref("base.group_user")])],
                "login": "internal_user",
                "partner_id": partner.id,
            },
        )
        self.assertEqual(partner.main_user_id, internal_user)
        # smaller id is preferred when other conditions are the same to ensure determinism
        self.env["res.users"].create(
            {
                "group_ids": [Command.set([self.ref("base.group_user")])],
                "login": "internal_user_1d_2",
                "partner_id": partner.id,
            },
        )
        self.assertEqual(partner.main_user_id, internal_user)
        # current user is always preferred
        self.assertEqual(partner.with_user(portal_user).main_user_id, portal_user)

    def test_res_partner_recursion(self):
        res_partner = self.env['res.partner']
        p1 = res_partner.browse(res_partner.name_create('Elmtree')[0])
        p2 = res_partner.create({'name': 'Elmtree Child 1', 'parent_id': p1.id})
        p3 = res_partner.create({'name': 'Elmtree Grand-Child 1.1', 'parent_id': p2.id})
        self.assertFalse(p3._has_cycle())
        self.assertFalse((p1 + p2 + p3)._has_cycle())

        with self.assertQueryCount(0):
            # special case: empty recordsets don't lead to cycles
            self.assertFalse(self.env['res.partner']._has_cycle())

            self.assertFalse(p1._has_cycle())  # No query because no parent_id

        with self.assertRaises(ValidationError):
            p1.write({'parent_id': p3.id})

        with self.assertRaises(ValidationError):
            p2.write({'parent_id': p3.id})

        with self.assertRaises(ValidationError):
            p3.write({'parent_id': p3.id})

        # Indirect hacky write to create cycle in children
        p3b = p1.create({'name': 'Elmtree Grand-Child 1.2', 'parent_id': p2.id})
        with self.assertRaises(ValidationError):
            p2.write({'child_ids': [Command.update(p3.id, {'parent_id': p3b.id}),
                                         Command.update(p3b.id, {'parent_id': p3.id})]})

        with self.assertRaises(ValidationError):
            # p3 -> p2 -> p1 -> p2
            (p3 + p1).parent_id = p2

        # multi-write on several partners in same hierarchy must not trigger a false cycle detection
        ps = p1 + p2 + p3
        self.assertTrue(ps.write({'phone': '123456'}))

        # The recursion check must not loop forever
        p2.parent_id = False
        p3.parent_id = False
        p1.parent_id = p2
        with self.assertRaises(ValidationError):
            (p3 | p2).write({'parent_id': p1.id})


@tagged('res_partner', 'res_partner_address')
@tagged('at_install', '-post_install')
class TestPartnerAddressCompany(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # test user
        cls.test_user = new_test_user(
            cls.env,
            email='emp@test.mycompany.com',
            groups='base.group_user,base.group_partner_manager',
            login='employee',
            name='Employee',
            password='employee',
        )

        # test addresses
        cls.base_address_fields = {'street', 'street2', 'zip', 'city', 'state_id', 'country_id'}
        cls.test_country_state = cls.env['res.country.state'].create([
            {
                'code': 'OD',
                'country_id': cls.env.ref('base.be').id,
                'name': 'Odoo Province',
            },
        ])
        cls.test_industries = cls.env['res.partner.industry'].create([
            {'name': 'Balto Impersonators'},
            {'name': 'Floppy Advisors'},
            {'name': 'Both of the above'},
        ])
        cls.test_address_values_cmp, cls.test_address_values_2_cmp, cls.test_address_values_3_cmp = [
            {
                'city': 'Ramillies',
                'country_id': cls.env.ref('base.be'),
                'state_id': cls.test_country_state,
                'street': 'Test Street',
                'street2': '10 F',
                'zip': '1367',
            }, {
                'city': 'Ramillies 2',
                'country_id': cls.env.ref('base.us'),
                'state_id': cls.env['res.country.state'],
                'street': 'Another Street',
                'street2': False,
                'zip': '013670',
            }, {
                'city': 'Totally Not Ramillies',
                'country_id': cls.env.ref('base.be'),
                'state_id': cls.test_country_state,
                'street': 'Third Street',
                'street2': 'Without number',
                'zip': '1367#Corgi',
            },
        ]
        cls.test_address_values, cls.test_address_values_2, cls.test_address_values_3 = [
            {fname: value.id if isinstance(value, models.Model) else value for fname, value in values.items()}
            for values in (cls.test_address_values_cmp, cls.test_address_values_2_cmp, cls.test_address_values_3_cmp)
        ]

        # pre-existing data
        cls.test_parent = cls.env['res.partner'].create({
            'email': 'info@ghoststep.com',
            'industry_id': cls.test_industries[0].id,
            'name': 'GhostStep',
            'phone': '+32455001122',
            'vat': 'BE0477472701',
            'additional_identifiers': {'BE_EN': '0477472701'},
            'type': 'contact',
            **cls.test_address_values,
        })
        cls.existing = cls.env['res.partner'].create({
            'name': 'Existing Contact',
            'parent_id': cls.test_parent.id,
        })

    @users('employee')
    def test_address(self):
        # check initial data
        for fname, fvalue in self.test_address_values_cmp.items():
            self.assertEqual(self.existing[fname], fvalue)

        # future new child
        ct1 = self.env['res.partner'].browse(
            self.env['res.partner'].name_create('Denis Bladesmith <denis.bladesmith@ghoststep.com>')[0]
        )
        self.assertEqual(ct1.type, 'contact', 'Default type must be "contact"')

        ct2, inv, deli, other = self.env['res.partner'].create([
            {
                'name': 'Address, Future Sibling of P1',
                **self.test_address_values_3,
            }, {
                'name': 'Invoice Child',
                'street': 'Invoice Child Street',
                'type': 'invoice',
            }, {
                'name': 'Delivery Child',
                'street': 'Delivery Child Street',
                'type': 'delivery',
            }, {
                'name': 'Other Child',
                'street': 'Other Child Street',
                'type': 'other',
            },
        ])
        ct1_1, inv_1 = self.env['res.partner'].create([
            {
                'name': 'Address, Child of P1',
                'parent_id': ct1.id,
            }, {
                'name': 'Address, Child of Invoice',
                'parent_id': inv.id,
            },
        ])
        # check creation values
        for fname in self.base_address_fields:
            self.assertFalse(ct1_1[fname])
        self.assertFalse(ct1_1.vat)
        self.assertEqual(inv_1.street, 'Invoice Child Street', 'Should take parent address')
        self.assertFalse(inv_1.vat)
        # test it also works with default_parent_id value in context
        # also ensure it works directly on a non-empty recordset
        inv_2 = (ct1_1 | inv_1).with_context(default_parent_id=inv.id).create({
            'name': 'Address, Child of Invoice',
        })
        self.assertEqual(inv_2.street, 'Invoice Child Street', 'Should take parent address')
        self.assertFalse(inv_2.vat)

        # sync P1 with parent, check address is update + other fields in write kept
        ct1_phone = '+320455999999'
        ct1.write({
            'phone': ct1_phone,
            'parent_id': self.test_parent.id,
        })
        for fname, fvalue in self.test_address_values_cmp.items():
            self.assertEqual(ct1[fname], fvalue)
            # Note: update is done only for direct children of parent
            self.assertFalse(ct1_1[fname], 'Descendants are not updated, only direct children')
        self.assertEqual(ct1.email, 'denis.bladesmith@ghoststep.com', 'Email should be preserved after sync')
        self.assertEqual(ct1.phone, ct1_phone, 'Phone should be preserved after address sync')
        self.assertEqual(ct1.type, 'contact', 'Type should be preserved after address sync')
        self.assertEqual(ct1.vat, 'BE0477472701', 'VAT should come from parent')
        self.assertEqual(ct1.industry_id, self.test_industries[0], 'Industry should come from parent')
        self.assertEqual(ct1.additional_identifiers, {'BE_EN': '0477472701'}, 'Additional identifiers should come from parent')

        # turn off sync: do what you want
        ct1_street = 'Different street, 42'
        ct1.write({
            'street': ct1_street,
            'state_id': False,
            'type': 'invoice',
        })
        self.assertEqual(ct1.street, ct1_street, 'Address fields must not be synced after turning sync off')
        self.assertEqual(ct1.zip, '1367', 'Address fields not changed in write should have kept their value')
        for fname in self.base_address_fields:
            # Note: only updated values are sync
            if fname == 'street':
                self.assertEqual(ct1_1[fname], ct1_street)
            else:
                self.assertFalse(ct1_1[fname])
        self.assertEqual(ct1.type, 'invoice')
        self.assertEqual(ct1.parent_id, self.test_parent, 'Changing address should not break hierarchy')
        self.assertNotEqual(self.test_parent.street, ct1_street, 'Parent address must not be touched')

        # turn on sync again: should reset address to parent
        ct1.write({'type': 'contact'})
        for fname, fvalue in self.test_address_values_cmp.items():
            self.assertEqual(ct1[fname], fvalue)
            # Note: update is done only for direct children of parent
            if fname == 'street':
                self.assertEqual(ct1_1[fname], ct1_street)
            else:
                self.assertFalse(ct1_1[fname])
        self.assertEqual(ct1.type, 'contact', 'Type should be preserved after address sync')

        # set P2 as sibling of P1 -> should not update address
        ct2.write({'parent_id': self.test_parent.id})
        for fname, fvalue in self.test_address_values_cmp.items():
            if fname in ["country_id", "state_id"]:
                continue  # Country, State are same for both partners
            self.assertNotEqual(ct2[fname], fvalue)

        # DOWNSTREAM: parent -> children
        # ------------------------------------------------------------
        self.test_parent.write(self.test_address_values_2)
        for fname, fvalue in self.test_address_values_2_cmp.items():
            self.assertEqual(ct1[fname], fvalue)
            self.assertNotEqual(ct2[fname], fvalue, 'Should not be updated')
            self.assertEqual(self.existing[fname], fvalue)
        # but child of P3 is not updated, as only 1 level is updated
        for fname in self.base_address_fields:
            if fname == 'street':
                self.assertEqual(ct1_1[fname], ct1_street, 'Updated only through P1 direct update')
            else:
                self.assertFalse(ct1_1[fname], 'Still holding base creation values, no descendants update')
        # and not-contacts are not updated
        for child in inv, deli, other:
            self.assertEqual(child.street, f'{child.name} Street', 'Should not be updated')

        # UPSTREAM: child -> parent update: contact update company
        # ------------------------------------------------------------
        ct1.write(self.test_address_values_3)
        for fname, fvalue in self.test_address_values_3_cmp.items():
            self.assertEqual(self.test_parent[fname], fvalue)
            self.assertEqual(ct1[fname], fvalue)
            self.assertEqual(ct1_1[fname], fvalue)
            self.assertEqual(ct2[fname], fvalue)

    @users('employee')
    def test_address_first_contact_sync(self):
        """ Test initial creation of company/contact pair where contact address gets copied to
        company """
        (
            void_parent_ct, void_parent_comp, full_parent_ct, full_parent_comp,
            void_parent_withparent, full_parent_withparent,
        ) = self.env['res.partner'].create([
            {  # contact parents
                'name': 'Void Ct',
            }, {
                'name': 'Void Comp',
            }, {  # company parents
                'name': 'Full Ct',
                **self.test_address_values_2,
            }, {
                'name': 'Full Comp',
                **self.test_address_values_2,
            }, {  # parent being itself a child of another partner
                'name': 'Void Ct With Parent',
                'parent_id': self.test_parent.id,
            }, {
                'name': 'Full Ct With Parent',
                'parent_id': self.test_parent.id,
                **self.test_address_values_2,
            },
        ])
        for parent in (void_parent_ct + void_parent_comp + full_parent_ct + full_parent_comp):
            with self.subTest(parent_name=parent.name):
                p1 = self.env['res.partner'].create(dict(
                    {
                    'name': 'Micheline Brutijus',
                    'parent_id': parent.id,
                    }, **self.test_address_values_3)
                )
                if parent in (void_parent_ct, void_parent_comp):
                    self.assertEqual(p1.type, 'contact', 'Default type must be "contact", not the copied parent type')
                    for fname, fvalue in self.test_address_values_3_cmp.items():
                        self.assertEqual(p1[fname], fvalue, 'Creation value taken')
                        self.assertEqual(parent[fname], fvalue, 'Should sync void parent to first contact')
                elif parent in (full_parent_ct, full_parent_comp):
                    self.assertEqual(p1.type, 'other', 'Type must be "other", not the copied parent type when contact have address set')
                    for fname, fvalue in self.test_address_values_2_cmp.items():
                        self.assertNotEqual(p1[fname], fvalue, 'Parent should not wins over creation values when address is set')
                        self.assertEqual(parent[fname], fvalue, 'Should not sync parent with address to first contact')
                elif parent == full_parent_withparent:
                    for fname, fvalue in self.test_address_values_cmp.items():
                        self.assertEqual(p1[fname], fvalue)
                        self.assertEqual(parent[fname], fvalue, 'Should not sync parent that is not root to first contact')
                elif parent == void_parent_withparent:
                    for fname, fvalue in self.test_address_values_cmp.items():
                        self.assertEqual(p1[fname], fvalue)
                        self.assertFalse(parent[fname], 'Should not sync parent that is not root to first contact, event when void')

    def test_address_get(self):
        """ Test address_get address resolution mechanism: it should first go down through descendants,
        stopping when encountering another is_copmany entity, then go up, stopping again at the root
        ancestor and if nothing matches, it should use the provided partner itself """
        res_partner = self.env['res.partner']
        elmtree = res_partner.browse(res_partner.name_create('Elmtree')[0])
        branch1 = res_partner.create({'name': 'Branch 1',
                                      'parent_id': elmtree.id})
        leaf10 = res_partner.create({'name': 'Leaf 10',
                                     'parent_id': branch1.id,
                                     'type': 'invoice'})
        branch11 = res_partner.create({'name': 'Branch 11',
                                       'parent_id': branch1.id,
                                       'type': 'other'})
        leaf111 = res_partner.create({'name': 'Leaf 111',
                                      'parent_id': branch11.id,
                                      'type': 'delivery'})
        branch2 = res_partner.create({'name': 'Branch 2',
                                      'parent_id': elmtree.id})
        leaf21 = res_partner.create({'name': 'Leaf 21',
                                     'parent_id': branch2.id,
                                     'type': 'delivery'})
        leaf22 = res_partner.create({'name': 'Leaf 22',
                                     'parent_id': branch2.id})
        leaf23 = res_partner.create({'name': 'Leaf 23',
                                     'parent_id': branch2.id,
                                     'type': 'contact'})

        # go up, stop at branch1
        self.assertEqual(leaf111.address_get(['delivery', 'invoice', 'contact', 'other']),
                         {'delivery': leaf111.id,
                          'invoice': leaf10.id,
                          'contact': branch1.id,
                          'other': branch11.id}, 'Invalid address resolution')
        self.assertEqual(branch11.address_get(['delivery', 'invoice', 'contact', 'other']),
                         {'delivery': leaf111.id,
                          'invoice': leaf10.id,
                          'contact': branch1.id,
                          'other': branch11.id}, 'Invalid address resolution')

        # go down, stop at at all child
        self.assertEqual(elmtree.address_get(['delivery', 'invoice', 'contact', 'other']),
                         {'delivery': leaf111.id,
                          'invoice': leaf10.id,
                          'contact': elmtree.id,
                          'other': branch11.id}, 'Invalid address resolution')

        # go down through children
        self.assertEqual(branch1.address_get(['delivery', 'invoice', 'contact', 'other']),
                         {'delivery': leaf111.id,
                          'invoice': leaf10.id,
                          'contact': branch1.id,
                          'other': branch11.id}, 'Invalid address resolution')

        self.assertEqual(branch2.address_get(['delivery', 'invoice', 'contact', 'other']),
                         {'delivery': leaf21.id,
                          'invoice': leaf10.id,
                          'contact': branch2.id,
                          'other': branch11.id}, 'Invalid address resolution. Company is the first encountered contact, therefore default for unfound addresses.')

        # go up then down through siblings
        self.assertEqual(leaf21.address_get(['delivery', 'invoice', 'contact', 'other']),
                         {'delivery': leaf21.id,
                          'invoice': leaf10.id,
                          'contact': branch2.id,
                          'other': branch11.id}, 'Invalid address resolution, should scan commercial entity ancestor and its descendants')
        self.assertEqual(leaf22.address_get(['delivery', 'invoice', 'contact', 'other']),
                         {'delivery': leaf21.id,
                          'invoice': leaf10.id,
                          'contact': leaf22.id,
                          'other': branch11.id}, 'Invalid address resolution, should scan commercial entity ancestor and its descendants')
        self.assertEqual(leaf23.address_get(['delivery', 'invoice', 'contact', 'other']),
                         {'delivery': leaf21.id,
                          'invoice': leaf10.id,
                          'contact': leaf23.id,
                          'other': branch11.id}, 'Invalid address resolution, `default` should only override if no partner with specific type exists')

        # empty adr_pref means only 'contact'
        self.assertEqual(elmtree.address_get([]),
                        {'contact': elmtree.id}, 'Invalid address resolution, no contact means commercial entity ancestor')
        self.assertEqual(leaf111.address_get([]),
                        {'contact': branch1.id}, 'Invalid address resolution, no contact means finding contact in ancestors')
        branch11.write({'type': 'contact'})
        self.assertEqual(leaf111.address_get([]),
                        {'contact': branch11.id}, 'Invalid address resolution, branch11 should now be contact')

    @warmup
    def test_address_get_fetch_optimization(self):
        """Check that address_get prefetches required fields to reduce memory.

        The fetch() call ensures type/child_ids/is_company/parent_id are loaded
        in batch. If a new field is accessed without adding it to fetch(), this
        test will fail due to extra queries.

        Fix: update fetch() in res_partner.py address_get() around L1139.
        """
        res_partner = self.env['res.partner']
        company = res_partner.create({'name': 'Company', 'is_company': True})
        res_partner.create([
            {'name': 'Invoice', 'parent_id': company.id, 'type': 'invoice'},
            {'name': 'Delivery', 'parent_id': company.id, 'type': 'delivery'},
            {'name': 'Contact 1', 'parent_id': company.id, 'type': 'contact'},
            {'name': 'Contact 2', 'parent_id': company.id, 'type': 'contact'},
        ])
        self.env.invalidate_all()
        with self.assertQueryCount(4):
            company.address_get(['delivery', 'invoice', 'contact'])

    @users('employee')
    def test_address_parent_company_creation(self):
        """ When creating parent company, it should be populated with information
        coming from children when possible, and not erase child with void values
        from parent. """
        sync_commercial_fields = self.env['res.partner']._synced_commercial_fields()

        # create your contact
        individual = self.env['res.partner'].create({
            'industry_id': self.test_industries[0].id,
            'name': 'Individual',
            'ref': 'REFINDIVIDUAL',
            'vat': 'BE0477472701',
            **self.test_address_values,
        })
        self.assertEqual(individual.type, 'contact')
        self.assertEqual(individual.ref, 'REFINDIVIDUAL')
        self.assertEqual(individual.vat, 'BE0477472701')
        for fname, fvalue in self.test_address_values_cmp.items():
            self.assertEqual(individual[fname], fvalue)

        # create a company through "quick create", which would have partial default
        # values for some company values
        company = self.env['res.partner'].create({
            'name': 'Company',
            'ref': 'COMPANYREF',
        })
        # set it as parent of individual
        with patch.object(
            self.env['res.partner'].__class__, '_synced_commercial_fields',
            lambda self: sync_commercial_fields + ['ref'],
        ):
            individual.write({'parent_id': company})
        self.assertFalse(company.industry_id, 'Industry is not considered for upstream')
        self.assertEqual(company.ref, 'COMPANYREF', 'not updated from contact child')
        self.assertEqual(company.vat, 'BE0477472701')
        for fname, fvalue in self.test_address_values_cmp.items():
            self.assertEqual(company[fname], fvalue, 'Void parent should have been updated when adding a contact with address')
            self.assertEqual(individual[fname], fvalue, 'Setting parent with void address should not reset child')
        self.assertEqual(individual.industry_id, self.test_industries[0], 'No upstream sync, but no reset either')
        self.assertEqual(individual.ref, 'COMPANYREF', 'downstream update')
        self.assertEqual(individual.vat, 'BE0477472701')

    def test_commercial_partner_nullcompany(self):
        """ The commercial partner is the first ancestor-or-self which doesn't have a parent """
        P = self.env['res.partner']
        p0 = P.create({'name': '0', 'email': '0'})
        self.assertEqual(p0.commercial_partner_id, p0, "partner without a parent is their own commercial partner")

        p1 = P.create({'name': '1', 'email': '1', 'parent_id': p0.id})
        self.assertEqual(p1.commercial_partner_id, p0, "partner's parent is their commercial partner")
        p12 = P.create({'name': '12', 'email': '12', 'parent_id': p1.id})
        self.assertEqual(p12.commercial_partner_id, p0, "partner's GP is their commercial partner")

        p2 = P.create({'name': '2', 'email': '2', 'parent_id': p0.id})
        self.assertEqual(p2.commercial_partner_id, p0, "partner flagged as company is their own commercial partner")
        p21 = P.create({'name': '21', 'email': '21', 'parent_id': p2.id})
        self.assertEqual(p21.commercial_partner_id, p0, "commercial partner is first ancestor with themselves as commercial partner")

        p3 = P.create({'name': '3', 'email': '3'})
        self.assertEqual(p3.commercial_partner_id, p3, "being both parent-less and company should be the same as either")

    def test_commercial_field_sync(self):
        """Check if commercial fields are synced properly: testing with VAT field"""
        company_1, company_2 = self.env['res.partner'].create([
            {
                'industry_id': self.test_industries[0].id,
                'name': 'company 1',
                'vat': 'BE0428759497',
                'additional_identifiers': {'BE_EN': '0428759497'},
            }, {
                'industry_id': self.test_industries[0].id,
                'name': 'company 2',
                'vat': 'BE0403019261',
                'additional_identifiers': {'BE_EN': '0403019261'},
            },
        ])

        contact = self.env['res.partner'].create({'name': 'someone', 'parent_id': company_1.id})
        self.assertEqual(contact.commercial_partner_id, company_1, "Commercial partner should be recomputed")
        for fname in ('additional_identifiers', 'industry_id', 'vat'):
            self.assertEqual(contact[fname], company_1[fname], "Commercial field should be inherited from the company 1")

        # create a delivery address and a child for the partner
        contact_dlr = self.env['res.partner'].create({'name': 'somewhere', 'type': 'delivery', 'parent_id': contact.id})
        self.assertEqual(contact_dlr.commercial_partner_id, company_1, "Commercial partner should be recomputed")
        for fname in ('additional_identifiers', 'industry_id', 'vat'):
            self.assertEqual(contact_dlr[fname], company_1[fname], "Commercial field should be inherited from the company 1")
        contact_ct = self.env['res.partner'].create({'name': 'child someone', 'parent_id': contact.id})
        self.assertEqual(contact_dlr.commercial_partner_id, company_1, "Commercial partner should be recomputed")
        for fname in ('additional_identifiers', 'industry_id', 'vat'):
            self.assertEqual(contact_dlr[fname], company_1[fname], "Commercial field should be inherited from the company 1")

        # move the partner to another company
        contact.write({'parent_id': company_2.id})
        self.assertEqual(contact.commercial_partner_id, company_2, "Commercial partner should be recomputed")
        for fname in ('additional_identifiers', 'industry_id', 'vat'):
            self.assertEqual(contact[fname], company_2[fname], "Commercial field should be inherited from the company 2")
        self.assertEqual(contact_dlr.commercial_partner_id, company_2, "Commercial partner should be recomputed on delivery")
        for fname in ('additional_identifiers', 'industry_id', 'vat'):
            self.assertEqual(contact_dlr[fname], company_2[fname], "Commecial field should be inherited from the company 2 to delivery")
        self.assertEqual(contact_ct.commercial_partner_id, company_2, "Commercial partner should be recomputed on delivery")
        for fname in ('additional_identifiers', 'industry_id', 'vat'):
            self.assertEqual(contact_ct[fname], company_2[fname], "Commecial field should be inherited from the company 2 to delivery")

        # check using embedded 2many commands
        company_2.write({'child_ids': [(0, 0, {'name': 'Alrik Greenthorn', 'email': 'agr@sunhelm.com'})]})
        contact2 = self.env['res.partner'].search([('email', '=', 'agr@sunhelm.com')])
        for fname in ('additional_identifiers', 'industry_id', 'vat'):
            self.assertEqual(contact2[fname], company_2[fname], "Commercial field should be inherited from the company 2")

        # DOWNSTREAM update to descendants
        company_2.write({'additional_identifiers': {'BE_EN': '0477472701'}, 'industry_id': self.test_industries[1].id, 'vat': 'BE0477472701'})
        for partner in contact + contact_dlr + contact_ct + contact2:
            for fname, fvalue in (('additional_identifiers', {'BE_EN': '0477472701'}), ('industry_id', self.test_industries[1]), ('vat', 'BE0477472701')):
                self.assertEqual(partner[fname], fvalue, "Commercial field should be updated from the company 2")

        # UPSTREAM: now supported
        contactvat = 'BE445566'
        contact.write({'vat': contactvat})
        for partner in company_2 + contact + contact_dlr + contact_ct + contact2:
            self.assertEqual(partner.vat, contactvat, 'Commercial sync works upstream, therefore also for siblings')

    def test_additional_identifiers_per_contact_sync(self):
        """ ``additional_identifiers`` is a synced commercial field, but identifiers
        flagged ``synced=False`` in their metadata (e.g. the ``ID_TKU`` branch code) are
        per-contact: they stay on their own record and are never propagated by the
        commercial-entity sync, while the synced ones (here ``DUNS``) are.
        """
        Partner = self.env['res.partner']
        company = Partner.create({
            'name': 'Company',
            'is_company': True,
            'additional_identifiers': {'DUNS': '372441183', 'ID_TKU': '999999'},
        })
        branch = Partner.create({
            'name': 'Branch',
            'parent_id': company.id,
            'additional_identifiers': {'ID_TKU': '111111'},
        })
        contact = Partner.create({'name': 'Contact', 'parent_id': company.id})

        # Down: the synced identifier reaches every contact; the per-contact one never
        # does (each record keeps only its own, the company's is not shared).
        self.assertEqual(company.additional_identifiers, {'DUNS': '372441183', 'ID_TKU': '999999'})
        self.assertEqual(branch.additional_identifiers, {'DUNS': '372441183', 'ID_TKU': '111111'})
        self.assertEqual(contact.additional_identifiers, {'DUNS': '372441183'})

        # A per-contact change stays strictly local (no sync up nor to siblings).
        contact.additional_identifiers = {'DUNS': '372441183', 'ID_TKU': '222222'}
        self.assertEqual(contact.additional_identifiers, {'DUNS': '372441183', 'ID_TKU': '222222'})
        self.assertEqual(branch.additional_identifiers, {'DUNS': '372441183', 'ID_TKU': '111111'})
        self.assertEqual(company.additional_identifiers, {'DUNS': '372441183', 'ID_TKU': '999999'})

        # A synced change on a contact propagates up to the company and to siblings,
        # while every record keeps its own per-contact identifier.
        contact.additional_identifiers = {'DUNS': '198273645', 'ID_TKU': '222222'}
        self.assertEqual(company.additional_identifiers, {'DUNS': '198273645', 'ID_TKU': '999999'})
        self.assertEqual(branch.additional_identifiers, {'DUNS': '198273645', 'ID_TKU': '111111'})
        self.assertEqual(contact.additional_identifiers, {'DUNS': '198273645', 'ID_TKU': '222222'})

        # A synced change on the company replaces it everywhere; per-contact untouched.
        company.additional_identifiers = {'DUNS': '564738291', 'ID_TKU': '999999'}
        self.assertEqual(branch.additional_identifiers, {'DUNS': '564738291', 'ID_TKU': '111111'})
        self.assertEqual(contact.additional_identifiers, {'DUNS': '564738291', 'ID_TKU': '222222'})

    def test_commercial_field_sync_reset(self):
        """ Test voiding fields propagation. We would like to allow forcing void
        values from parent, but limiting upstream reset from children. """
        sync_commercial_fields = self.env['res.partner']._synced_commercial_fields()

        # create your contact
        individual = self.env['res.partner'].create({
            'name': 'Individual',
            'ref': 'REFINDIV',
            'vat': 'BE0477472701',
            **self.test_address_values,
        })
        self.assertEqual(individual.type, 'contact')
        self.assertEqual(individual.ref, 'REFINDIV')
        self.assertEqual(individual.vat, 'BE0477472701')
        for fname, fvalue in self.test_address_values_cmp.items():
            self.assertEqual(individual[fname], fvalue)

        # create a company with values
        company = self.env['res.partner'].create({
            'industry_id': self.test_industries[1].id,
            'name': 'Company',
            'ref': 'REFCOMPANY',
            'vat': 'BE0477472701',
            **self.test_address_values_2,
        })
        # set it as parent of individual
        with patch.object(
            self.env['res.partner'].__class__, '_synced_commercial_fields',
            lambda self: sync_commercial_fields + ['ref'],
        ):
            individual.write({'parent_id': company})
        for fname, fvalue in self.test_address_values_2_cmp.items():
            self.assertEqual(company[fname], fvalue, 'Parent address should have been kept')
        self.assertEqual(company.industry_id, self.test_industries[1], 'Parent commercial field industry should have been kept')
        self.assertEqual(company.ref, 'REFCOMPANY', 'Parent commercial field VAT should have been kept')
        self.assertEqual(company.vat, 'BE0477472701', 'Parent commercial field VAT should have been kept')
        for fname, fvalue in self.test_address_values_2_cmp.items():
            self.assertNotEqual(individual[fname], fvalue, 'Setting parent with an address should not force contact address')
        self.assertEqual(individual.industry_id, self.test_industries[1], 'Commercial fields should be synced from parent')
        self.assertEqual(individual.ref, 'REFCOMPANY', 'Commercial fields should be synced from parent')
        self.assertEqual(individual.vat, 'BE0477472701', 'Commercial fields should be synced from parent')

        # void from parent: DOWNSTREAM reset
        with patch.object(
            self.env['res.partner'].__class__, '_synced_commercial_fields',
            lambda self: sync_commercial_fields + ['ref'],
        ):
            company.write({
                'industry_id': False,
                'ref': False,
                'vat': False,
            })
        self.assertFalse(individual.industry_id)
        self.assertFalse(individual.ref)
        self.assertFalse(individual.vat)

        # reset values, and void from child: UPSTREAM RESET
        company.write({
            'industry_id': self.test_industries[1].id,
            'vat': 'BE0477472701'
        })
        self.assertEqual(individual.industry_id, self.test_industries[1])
        self.assertEqual(individual.vat, 'BE0477472701')
        individual.write({
            'industry_id': False,
            'vat': False,
        })
        self.assertEqual(company.industry_id, self.test_industries[1], 'No upstream support of reset')
        self.assertEqual(company.vat, 'BE0477472701', 'No upstream support of reset')
        self.assertFalse(individual.industry_id)
        self.assertFalse(individual.vat)

    def test_move_contact_to_empty_company_does_not_contaminate_parent(self):
        """ Moving a contact to a new company without commercial values must not
        push the (inherited) commercial fields of the old company onto the new
        company or its descendants. Regression for odoo/odoo#296779. """
        Partner = self.env['res.partner']
        company_a = Partner.create({'name': 'Company A', 'is_company': True, 'vat': 'A-111'})
        company_b = Partner.create({'name': 'Company B', 'is_company': True})
        company_b_child = Partner.create({'name': 'B Employee', 'parent_id': company_b.id})
        contact = Partner.create({'name': 'Contact C', 'parent_id': company_a.id})

        # the move only changes parent_id; no synced commercial field is edited
        contact.write({'parent_id': company_b.id})

        # the new company and its contacts must stay untouched (no inherited VAT)
        self.assertFalse(company_b.vat, 'Moving a contact must not copy the old VAT onto the new company')
        self.assertFalse(company_b_child.vat, 'Moving a contact must not copy the old VAT onto the new company contacts')
        # the contact keeps its own value (still the inherited A VAT, unchanged)
        self.assertEqual(contact.vat, company_a.vat, 'The contact keeps its own inherited VAT')

    @warmup
    def test_fields_sync_fetch_optimization(self):
        """Check that _fields_sync prefetches required fields to reduce memory.

        The fetch() call ensures parent_id/type/commercial_partner_id are loaded
        in batch. If a new field is accessed without adding it to fetch(), this
        test will fail due to extra queries.

        Fix: update fetch() in res_partner.py _fields_sync() around L773.
        """
        company = self.env['res.partner'].create({
            'is_company': True,
            'name': 'Test Company',
            **self.test_address_values,
        })
        contacts = self.env['res.partner'].create([
            {'name': f'Contact {i}', 'parent_id': company.id}
            for i in range(5)
        ])
        self.env.invalidate_all()
        with self.assertQueryCount(14):
            contacts.write({'street': 'New Street'})

    def test_company_dependent_commercial_sync(self):
        ResPartner = self.env['res.partner']

        company_1, company_2 = self.env['res.company'].create([
            {'name': 'company_1'},
            {'name': 'company_2'},
        ])

        test_partner_company = ResPartner.create({
            'name': 'This company',
            'barcode': 'Main Company',
        })
        test_partner_company.with_company(company_1).barcode = 'Company 1'
        test_partner_company.with_company(company_2).barcode = 'Company 2'

        commercial_fields = ResPartner._commercial_fields()
        with patch.object(
            ResPartner.__class__,
            '_commercial_fields',
            lambda self: commercial_fields + ['barcode'],
        ), patch.object(ResPartner.__class__, '_validate_fields'):  # skip _check_barcode_unicity
            child_address = ResPartner.create({
                'name': 'Contact',
                'parent_id': test_partner_company.id,
            })
            self.assertEqual(child_address.barcode, 'Main Company')
            self.assertEqual(child_address.with_company(company_1).barcode, 'Company 1')
            self.assertEqual(child_address.with_company(company_2).barcode, 'Company 2')

    def test_company_dependent_commercial_sync_falsy_fields(self):
        """Check that company-dependent fields still sync when unset on current company."""
        ResPartner = self.env['res.partner']

        alt_company = self.env.company.create({'name': "Alt Company"})
        parent = ResPartner.create({'name': "Parent", 'barcode': False})
        parent.with_company(alt_company).barcode = "BARCODE"

        with (
            patch.object(ResPartner.__class__, '_commercial_fields', lambda self: ['barcode']),
            patch.object(ResPartner.__class__, '_validate_fields'),  # skip _check_barcode_unicity
        ):
            child = ResPartner.create({'name': "Child", 'parent_id': parent.id})
            self.assertFalse(child.barcode)
            self.assertEqual(child.with_company(alt_company).barcode, "BARCODE")

    def test_company_change_propagation(self):
        """ Check propagation of company_id across children """
        User = self.env['res.users']
        Partner = self.env['res.partner']
        Company = self.env['res.company']

        company_1 = Company.create({'name': 'company_1'})
        company_2 = Company.create({'name': 'company_2'})

        test_partner_company = Partner.create({'name': 'This company'})
        test_user = User.create({'name': 'This user', 'login': 'thisu', 'email': 'this.user@example.com', 'company_id': company_1.id, 'company_ids': [company_1.id]})
        test_user.partner_id.write({'parent_id': test_partner_company.id})

        test_partner_company.write({'company_id': company_1.id})
        self.assertEqual(test_user.partner_id.company_id.id, company_1.id, "The new company_id of the partner company should be propagated to its children")

        test_partner_company.write({'company_id': False})
        self.assertFalse(test_user.partner_id.company_id.id, "If the company_id is deleted from the partner company, it should be propagated to its children")

        with self.assertRaises(UserError, msg="You should not be able to update the company_id of the partner company if the linked user of a child partner is not an allowed to be assigned to that company"):
            test_partner_company.write({'company_id': company_2.id})

    def test_display_address_missing_key(self):
        """ Check _display_address when some keys are missing. As a defaultdict is used, missing keys should be
        filled with empty strings. """
        country = self.env["res.country"].create({"name": "TestCountry", "address_format": "%(city)s %(zip)s", "code": "ZV"})
        partner = self.env["res.partner"].create({
            "name": "TestPartner",
            "country_id": country.id,
            "city": "TestCity",
            "zip": "12345",
        })
        before = partner._display_address()
        # Manually update the country address_format because placeholders are checked by create
        self.env.cr.execute(
            "UPDATE res_country SET address_format ='%%(city)s %%(zip)s %%(nothing)s' WHERE id=%s",
            [country.id]
        )
        self.env["res.country"].invalidate_model()
        self.assertEqual(before, partner._display_address().strip())

    def test_display_address_country_format(self):
        """ The default format puts the postcode before the locality, countries that do it
        differently have a format of their own. """
        Partner = self.env["res.partner"]
        for country_xmlid, state_xmlid, zip_code, city, expected in [
            ("base.cz", False, "102 00", "Praha", "Street 1\n102 00 Praha\nCzech Republic"),
            ("base.it", "base.state_it_rn", "47921", "Rimini", "Street 1\n47921 Rimini RN\nItaly"),
            ("base.us", "base.state_us_5", "94134", "San Francisco", "Street 1\nSan Francisco CA 94134\nUnited States"),
            ("base.za", False, "7975", "Fish Hoek", "Street 1\nFish Hoek\n7975\nSouth Africa"),
            (False, False, "1000", "Town", "Street 1\n1000 Town"),
        ]:
            with self.subTest(country=country_xmlid):
                partner = Partner.new({
                    "street": "Street 1",
                    "zip": zip_code,
                    "city": city,
                    "state_id": state_xmlid and self.env.ref(state_xmlid).id,
                    "country_id": country_xmlid and self.env.ref(country_xmlid).id,
                })
                self.assertEqual(partner._display_address(), expected)

    def test_display_name(self):
        """ Check display_name on partner, especially with different context
        Check display_name correctly return name with context. """
        test_partner_jetha = self.env['res.partner'].create({'name': 'Jethala', 'street': 'Powder gali', 'street2': 'Gokuldham Society'})
        test_partner_bhide = self.env['res.partner'].create({'name': 'Atmaram Bhide'})

        res_jetha = test_partner_jetha.with_context(show_address=1).display_name
        self.assertEqual(res_jetha, "Jethala\nPowder gali\nGokuldham Society", "name should contain comma separated name and address")
        res_bhide = test_partner_bhide.with_context(show_address=1).display_name
        self.assertEqual(res_bhide, "Atmaram Bhide", "name should contain only name if address is not available, without extra commas")

        # Check that a child contact having no name shows the formatted display name as {parent_name} \t --{contact_type}--
        test_partner_invoice = self.env['res.partner'].create({'parent_id': self.test_parent.id, 'type': 'invoice'})
        self.assertEqual(
            test_partner_invoice.with_context(formatted_display_name=True).display_name,
            "GhostStep \t --Invoice--",
            "Formatted display name should show parent name and type when child contact has no name",
        )

    def test_display_name_formatted_parent_not_readable(self):
        """ A contact the user can read must get its formatted display name
        even when a record rule hides its parent. """
        hidden_parent = self.env['res.partner'].create({'name': 'Hidden Company', 'is_company': True})
        child = self.env['res.partner'].create({'parent_id': hidden_parent.id, 'type': 'delivery'})
        partner_model_id = self.env['ir.model']._get_id('res.partner')
        self.env['ir.access'].search([('model_id', '=', partner_model_id)]).unlink()
        self.env['ir.access'].create({
            'name': 'Hide the parent company',
            'model_id': partner_model_id,
            'group_id': self.env.ref('base.group_user').id,
            'operation': 'r',
            'domain': [('id', '!=', hidden_parent.id)],
        })
        child_as_user = child.with_user(self.test_user)
        with self.assertRaises(AccessError):
            hidden_parent.with_user(self.test_user).check_access('read')

        self.assertEqual(child_as_user.display_name, "Hidden Company, Delivery")
        self.assertEqual(
            child_as_user.with_context(formatted_display_name=True).display_name,
            "Hidden Company \t --Delivery--",
        )

    def test_accessibility_of_company_partner_from_branch(self):
        """ Check accessibility of company partner from branch. """
        company = self.env['res.company'].create({'name': 'company'})
        branch = self.env['res.company'].create({
            'name': 'branch',
            'parent_id': company.id
        })
        partner = self.env['res.partner'].create({
            'name': 'partner',
            'company_id': company.id
        })
        user = self.env['res.users'].create({
            'name': 'user',
            'login': 'user',
            'company_id': branch.id,
            'company_ids': [branch.id]
        })
        record = self.env['res.partner'].with_user(user).search([('id', '=', partner.id)])
        self.assertEqual(record.id, partner.id)

    def test_commercial_field_sync_move_contact(self):
        company_a, company_b, company_c = self.env['res.partner'].create([
            {'name': 'Company A', 'is_company': True, 'vat': 'BECOMPANYA'},
            {'name': 'Company B', 'is_company': True},
            {'name': 'Company C', 'is_company': True, 'vat': 'BECOMPANYC'},
        ])
        contact_b = self.env['res.partner'].create({'name': 'B Employee', 'parent_id': company_b.id})
        contact_a, contact_c = self.env['res.partner'].create([
            {'name': 'Contact A', 'parent_id': company_a.id},
            {'name': 'Contact C', 'parent_id': company_c.id},
        ])
        self.assertEqual(contact_a.vat, 'BECOMPANYA')

        contact_a.parent_id = company_b
        self.assertEqual(company_a.vat, 'BECOMPANYA')
        self.assertFalse(company_b.vat, 'Moving a contact should not push the VAT of its previous company')
        self.assertFalse(contact_b.vat)
        self.assertFalse(contact_a.vat)

        contact_c.parent_id = company_a
        self.assertEqual(company_a.vat, 'BECOMPANYA')
        self.assertEqual(company_c.vat, 'BECOMPANYC')
        self.assertEqual(contact_c.vat, 'BECOMPANYA')


@tagged('res_partner', 'post_install', '-at_install')
class TestPartnerForm(TransactionCase):
    # those tests are made post-install because they need module 'web' for the
    # form view to work properly

    def test_lang_computation_form_view(self):
        """ Check computation of lang: coming from installed languages, forced
        default value and propagation from parent."""
        default_lang_code = self.env['ir.default']._get('res.partner', 'lang') or False
        self.assertNotEqual(default_lang_code, 'de_DE')  # should not be the case, just to ease test
        self.assertNotEqual(default_lang_code, 'fr_FR')  # should not be the case, just to ease test

        # default is installed lang
        partner_form = Form(self.env['res.partner'], 'base.view_partner_form')
        partner_form.name = "Test Company"
        self.assertEqual(partner_form.lang, default_lang_code, "New partner's lang should be default one")
        partner = partner_form.save()
        self.assertEqual(partner.lang, default_lang_code)

        # check propagation of parent to child
        with partner_form.child_ids.new() as child:
            child.name = "First Child"
            self.assertEqual(child.lang, default_lang_code, "Child contact's lang should have the same as its parent")
        partner = partner_form.save()
        self.assertEqual(partner.child_ids.lang, default_lang_code)

        # activate another languages to test language propagation when being in multi-lang
        self.env['res.lang']._activate_lang('de_DE')
        self.env['res.lang']._activate_lang('fr_FR')

        # default from context > default from installed
        partner_form = Form(
            self.env['res.partner'].with_context(default_lang='de_DE'),
            'base.view_partner_form'
        )
        partner_form.name = "Test Company"
        self.assertEqual(partner_form.lang, 'de_DE', "New partner's lang should take default from context")
        with partner_form.child_ids.new() as child:
            child.name = "First Child"
            self.assertEqual(child.lang, 'de_DE', "Child contact's lang should be the same as its parent.")
        partner_form.lang = 'fr_FR'
        self.assertEqual(partner_form.lang, 'fr_FR', "New partner's lang should take user input")
        with partner_form.child_ids.new() as child:
            child.name = "Second Child"
            self.assertEqual(child.lang, 'fr_FR', "Child contact's lang should be the same as its parent.")
        partner = partner_form.save()
        self.assertEqual(partner.child_ids.mapped('lang'), ['de_DE', 'fr_FR'])

        # check final values (kept from form input)
        self.assertEqual(partner.lang, 'fr_FR')
        self.assertEqual(partner.child_ids.filtered(lambda p: p.name == "First Child").lang, 'de_DE')
        self.assertEqual(partner.child_ids.filtered(lambda p: p.name == "Second Child").lang, 'fr_FR')

    def test_onchange_parent_sync_user(self):
        company_1 = self.add_company('base.test_company', {'name': 'company_1'})
        test_user = self.env['res.users'].create({
            'name': 'This user',
            'login': 'thisu',
            'email': 'this.user@example.com',
            'company_id': company_1.id,
            'company_ids': [company_1.id],
        })
        test_parent_partner = self.env['res.partner'].create({
            'name': 'Micheline',
            'user_id': test_user.id,
        })
        with Form(self.env['res.partner']) as partner_form:
            partner_form.parent_id = test_parent_partner
            partner_form.name = 'Philip'
            self.assertEqual(partner_form.user_id, test_parent_partner.user_id)


@tagged('res_partner')
@tagged('at_install', '-post_install')
class TestPartnerCategory(TransactionCase):

    def test_name_search(self):
        category = self.env['res.partner.category'].create({'name': 'buggy_test'})
        result = self.env['res.partner.category'].name_search('buggy_test')
        self.assertEqual(len(result), 1)
        self.assertEqual(result, [(category.id, category.display_name)])


@tagged('res_partner')
class TestPartnerBankHolderNameSync(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # a user that may rename partners but only read their bank accounts e.g salespeople
        cls.partner_writer_group = cls.env['res.groups'].create({
            'name': 'Can Edit Partners ',
        })
        cls.env['ir.access'].create({
            'name': 'res_partner edit all (test)',
            'model_id': cls.env['ir.model']._get_id('res.partner'),
            'group_id': cls.partner_writer_group.id,
            'domain': "[(1, '=', 1)]",
            'for_read': False,
            'for_write': True,
            'for_create': False,
            'for_unlink': False,
        })
        # test user
        cls.test_user = new_test_user(
            cls.env,
            email='emp@test.mycompany.com',
            groups='base.group_user',
            login='partner_writer',
        )
        cls.test_user.group_ids = [Command.link(cls.partner_writer_group.id)]
        cls.partner = cls.env['res.partner'].create({'name': 'Alice'})
        cls.bank = cls.env['res.partner.bank'].create({
            'account_number': 'BE71096123456769',
            'partner_id': cls.partner.id,
        })

    def test_holder_name_synced_without_bank_write_access(self):
        self.assertEqual(self.bank.holder_name, 'Alice')
        # the user indeed has no write access on the bank account
        with self.assertRaises(AccessError):
            self.bank.with_user(self.test_user).holder_name = 'Mallory'
        # renaming the partner works and propagates to the holder name
        self.partner.with_user(self.test_user).name = 'Alice Cooper'
        self.assertEqual(self.bank.holder_name, 'Alice Cooper')

    def test_holder_name_not_synced_when_it_differs(self):
        self.bank.holder_name = 'Alice (personal)'
        self.partner.with_user(self.test_user).name = 'Alice Cooper'
        self.assertEqual(self.bank.holder_name, 'Alice (personal)')
