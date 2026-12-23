import unittest
from unittest.mock import patch

from odoo.exceptions import AccessError
from odoo.fields import Command, Domain
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user
from odoo.tools import mute_logger

from .common import TestOrmPartnerCommon
from odoo.addons.base.tests.common import SavepointCaseWithUserDemo

_FALSE_LEAF, _TRUE_LEAF = (0, '=', 1), (1, '=', 1)


@tagged('at_install', '-post_install')
class TransactionExpressionCase(TransactionCase):
    def _search(self, model, domain, init_domain=Domain.TRUE, test_complement=True):
        sql = model.search(domain, order="id")
        init_domain = Domain(init_domain)
        init_search = model.search(init_domain, order="id")
        fil = init_search.filtered_domain(domain)
        self.assertEqual(sql._ids, fil._ids, f"filtered_domain do not match SQL search for domain: {domain}")
        if test_complement and domain:
            # testing complement when asked, skip trivial the case where domain is TRUE
            domain = Domain(domain)

            # test whether the result of the search and the complement are equal to the universe
            complement_domain = ~domain
            if not init_domain.is_true():
                # the init_search is not TRUE
                # first, check the complement with a single search; include inactive records for the complement
                cpl = model.with_context(active_test=False).search(complement_domain, order="id")
                uni = model.with_context(active_test=False).search(Domain.TRUE, order="id")
                self.assertEqual(sorted(sql._ids + cpl._ids), uni.ids, f"{domain} and {complement_domain} don't cover all records (search all)")
                # second, for the rest of the check, limit the serach with init_domain
                complement_domain = init_domain & complement_domain

            # general case where the universe is init_search
            cpl = self._search(
                model,
                complement_domain,
                init_domain=init_domain,
                test_complement=False,
            )
            uni = init_search
            self.assertEqual(sorted(sql._ids + cpl._ids), uni.ids, f"{domain} and {complement_domain} don't cover all records")
        return sql


@tagged('at_install', '-post_install')
class TestExpression(TestOrmPartnerCommon, SavepointCaseWithUserDemo, TransactionExpressionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._load_partners_set()

    def test_00_in_not_in_m2m(self):
        # Create 4 partners with no category, or one or two categories (out of two categories).
        categories = self.env['test_orm.partner.category']
        cat_a = categories.create({'name': 'test_expression_category_A'})
        cat_b = categories.create({'name': 'test_expression_category_B'})

        partners = self.env['test_orm.partner']
        a = partners.create({'name': 'test_expression_partner_A', 'category_id': [Command.set([cat_a.id])]})
        b = partners.create({'name': 'test_expression_partner_B', 'category_id': [Command.set([cat_b.id])]})
        ab = partners.create({'name': 'test_expression_partner_AB', 'category_id': [Command.set([cat_a.id, cat_b.id])]})
        c = partners.create({'name': 'test_expression_partner_C'})

        # The tests.

        # On a one2many or many2many field, `in` should be read `contains` (and
        # `not in` should be read `doesn't contain`.
        with_a = self._search(partners, [('category_id', 'in', [cat_a.id])])
        self.assertEqual(a + ab, with_a, "Search for category_id in cat_a failed.")

        with_b = self._search(partners, [('category_id', 'in', [cat_b.id])])
        self.assertEqual(b + ab, with_b, "Search for category_id in cat_b failed.")

        # Partners with the category A or the category B.
        with_a_or_b = self._search(partners, [('category_id', 'in', [cat_a.id, cat_b.id])])
        self.assertEqual(a + b + ab, with_a_or_b, "Search for category_id contains cat_a or cat_b failed.")

        # Show that `contains list` is really `contains element or contains element`.
        with_a_or_with_b = self._search(partners, ['|', ('category_id', 'in', [cat_a.id]), ('category_id', 'in', [cat_b.id])])
        self.assertEqual(a + b + ab, with_a_or_with_b, "Search for category_id contains cat_a or contains cat_b failed.")

        # If we change the OR in AND...
        with_a_and_b = self._search(partners, [('category_id', 'in', [cat_a.id]), ('category_id', 'in', [cat_b.id])])
        self.assertEqual(ab, with_a_and_b, "Search for category_id contains cat_a and cat_b failed.")

        # Partners without category A and without category B.
        without_a_or_b = self._search(partners, [('category_id', 'not in', [cat_a.id, cat_b.id])])
        self.assertFalse(without_a_or_b & (a + b + ab), "Search for category_id doesn't contain cat_a or cat_b failed (1).")
        self.assertTrue(c in without_a_or_b, "Search for category_id doesn't contain cat_a or cat_b failed (2).")

        # Show that `doesn't contain list` is really `doesn't contain element and doesn't contain element`.
        without_a_and_without_b = self._search(partners, [('category_id', 'not in', [cat_a.id]), ('category_id', 'not in', [cat_b.id])])
        self.assertFalse(without_a_and_without_b & (a + b + ab), "Search for category_id doesn't contain cat_a and cat_b failed (1).")
        self.assertTrue(c in without_a_and_without_b, "Search for category_id doesn't contain cat_a and cat_b failed (2).")

        # We can exclude any partner containing the category A.
        without_a = self._search(partners, [('category_id', 'not in', [cat_a.id])])
        self.assertTrue(a not in without_a, "Search for category_id doesn't contain cat_a failed (1).")
        self.assertTrue(ab not in without_a, "Search for category_id doesn't contain cat_a failed (2).")
        self.assertLessEqual(b + c, without_a, "Search for category_id doesn't contain cat_a failed (3).")

        # (Obviously we can do the same for cateory B.)
        without_b = self._search(partners, [('category_id', 'not in', [cat_b.id])])
        self.assertTrue(b not in without_b, "Search for category_id doesn't contain cat_b failed (1).")
        self.assertTrue(ab not in without_b, "Search for category_id doesn't contain cat_b failed (2).")
        self.assertLessEqual(a + c, without_b, "Search for category_id doesn't contain cat_b failed (3).")

        # Check `in` condition containing False
        without_categ = self._search(partners, [('category_id', 'in', [False])])
        self.assertTrue(c in without_categ, "c is without category")
        self.assertFalse(without_categ & (a + b + ab), "only c is without category")

        # Check `in` condition containing False or containing cat_a
        with_categ_a_none = self._search(partners, [('category_id', 'in', [cat_a.id, False])])
        self.assertLessEqual(a + ab + c, with_categ_a_none, "search for all having cat_a or no categories (1)")
        self.assertNotIn(b, with_categ_a_none, "search for all having cat_a or no categories (2)")

    def test_05_not_str_m2m(self):
        partners = self.env['test_orm.partner']
        categories = self.env['test_orm.partner.category']

        cids = {}
        for name in ['A', 'B', 'AB']:
            cids[name] = categories.create({'name': name}).id

        partners_config = {
            '0': [],
            'a': [cids['A']],
            'b': [cids['B']],
            'ab': [cids['AB']],
            'a b': [cids['A'], cids['B']],
            'b ab': [cids['B'], cids['AB']],
        }
        pids = {}
        for name, cat_ids in partners_config.items():
            pids[name] = partners.create({'name': name, 'category_id': [Command.set(cat_ids)]}).id

        base_domain = [('id', 'in', list(pids.values()))]

        def test(op, value, expected):
            found_ids = self._search(partners, base_domain + [('category_id', op, value)]).ids
            expected_ids = [pids[name] for name in expected]
            self.assertItemsEqual(found_ids, expected_ids, '%s %r should return %r' % (op, value, expected))

        test('=', 'A', ['a', 'a b'])
        test('!=', 'B', ['0', 'a', 'ab'])
        test('like', 'A', ['a', 'ab', 'a b', 'b ab'])
        test('not ilike', 'B', ['0', 'a'])
        test('not like', 'AB', ['0', 'a', 'b', 'a b'])

    def test_09_hierarchy_filtered_domain(self):
        Partner = self.env['test_orm.partner']
        p = Partner.create({'name': 'dummy'})

        # hierarchy without parent
        self.assertFalse(p.parent_id)
        p2 = self._search(Partner, [('parent_id', 'child_of', p.id)], [('id', '=', p.id)])
        self.assertEqual(p2, p)
        p3 = self._search(Partner, [('parent_id', 'parent_of', p.id)], [('id', '=', p.id)])
        self.assertEqual(p3, p)

    def test_10_hierarchy_in_m2m(self):
        Partner = self.env['test_orm.partner']
        Category = self.env['test_orm.partner.category']

        # search through m2m relation
        partners = self._search(Partner, [('category_id', 'child_of', self.partner_category.id)])
        self.assertTrue(partners)

        # setup test partner categories
        categ_root = Category.create({'name': 'Root category'})
        categ_0 = Category.create({'name': 'Parent category', 'parent_id': categ_root.id})
        categ_1 = Category.create({'name': 'Child1', 'parent_id': categ_0.id})

        # test hierarchical search in m2m with child id (list of ids)
        cats = self._search(Category, [('id', 'child_of', categ_root.ids)])
        self.assertEqual(len(cats), 3)

        # test hierarchical search in m2m with child id (single id)
        cats = self._search(Category, [('id', 'child_of', categ_root.id)])
        self.assertEqual(len(cats), 3)

        # test hierarchical search in m2m with child ids
        cats = self._search(Category, [('id', 'child_of', (categ_0 + categ_1).ids)])
        self.assertEqual(len(cats), 2)

        # test hierarchical search in m2m with child ids
        cats = self._search(Category, [('id', 'child_of', categ_0.ids)])
        self.assertEqual(len(cats), 2)

        # test hierarchical search in m2m with child ids
        cats = self._search(Category, [('id', 'child_of', categ_1.ids)])
        self.assertEqual(len(cats), 1)

        # test hierarchical search in m2m with an empty list
        cats = self._search(Category, [('id', 'child_of', [])])
        self.assertEqual(len(cats), 0)

        # test hierarchical search in m2m with 'False' value
        cats = self._search(Category, [('id', 'child_of', False)])
        self.assertEqual(len(cats), 0)

        # test hierarchical search in m2m with parent id (list of ids)
        cats = self._search(Category, [('id', 'parent_of', categ_1.ids)])
        self.assertEqual(len(cats), 3)

        # test hierarchical search in m2m with parent id (single id)
        cats = self._search(Category, [('id', 'parent_of', categ_1.id)])
        self.assertEqual(len(cats), 3)

        # test hierarchical search in m2m with parent ids
        cats = self._search(Category, [('id', 'parent_of', (categ_root + categ_0).ids)])
        self.assertEqual(len(cats), 2)

        # test hierarchical search in m2m with parent ids
        cats = self._search(Category, [('id', 'parent_of', categ_0.ids)])
        self.assertEqual(len(cats), 2)

        # test hierarchical search in m2m with parent ids
        cats = self._search(Category, [('id', 'parent_of', categ_root.ids)])
        self.assertEqual(len(cats), 1)

        # test hierarchical search in m2m with an empty list
        cats = self._search(Category, [('id', 'parent_of', [])])
        self.assertEqual(len(cats), 0)

        # test hierarchical search in m2m with 'False' value
        cats = self._search(Category, [('id', 'parent_of', False)])
        self.assertEqual(len(cats), 0)

    @mute_logger('odoo.models.unlink')
    def test_10_hierarchy_access(self):
        Partner = self.env['test_orm.domain_expression.partner'].with_user(self.user_demo)
        top = Partner.create({'name': 'Top'})
        med = Partner.create({'name': 'Medium', 'parent_id': top.id})
        bot = Partner.create({'name': 'Bottom', 'parent_id': med.id})

        # restrict access of user Demo to partners Top and Bottom
        accessible = top + bot
        model_id = self.env['ir.model']._get('test_orm.domain_expression.partner').id
        self.env['ir.access'].search([('model_id', '=', model_id)]).unlink()
        self.env['ir.access'].create({
            'name': 'partners rule',
            'model_id': model_id,
            'group_id': self.env.ref('base.group_user').id,
            'domain': str([('id', 'in', accessible.ids)]),
            'operation': 'crud',
        })

        # these searches should return the subset of accessible nodes that are
        # in the given hierarchy
        self.assertEqual(Partner.search([]), accessible)
        self.assertEqual(Partner.search([('id', 'child_of', top.ids)]), accessible)
        self.assertEqual(Partner.search([('id', 'parent_of', bot.ids)]), accessible)

        # same kind of search from another model
        Bank = self.env['test_orm.domain_expression.partner.bank'].with_user(self.user_demo)
        bank_top, bank_med, bank_bot = Bank.create([
            {'account_number': '1', 'partner_id': top.id},
            {'account_number': '2', 'partner_id': med.id},
            {'account_number': '3', 'partner_id': bot.id},
        ])

        self.assertEqual(Bank.search([('partner_id', 'in', accessible.ids)]), bank_top + bank_bot)
        self.assertEqual(Bank.search([('partner_id', 'child_of', top.ids)]), bank_top + bank_med + bank_bot)
        self.assertEqual(Bank.search([('partner_id', 'parent_of', bot.ids)]), bank_top + bank_med + bank_bot)

    def test_10_eq_lt_gt_lte_gte(self):
        # test if less/greater than or equal operators work
        Mixed = self.env['test_orm.mixed']
        number_1 = Mixed.create([{'float': 0.01}])
        number_2 = Mixed.create([{'float': 3.14}])
        # test equal
        res = self._search(Mixed, [('float', '=', number_1.float)])
        self.assertTrue(number_1 in res and number_2 not in res)
        # test not equal
        res = self._search(Mixed, [('float', '!=', number_1.float)])
        self.assertTrue(number_1 not in res and number_2 in res)
        # test greater than
        res = self._search(Mixed, [('float', '>', number_1.float)])
        self.assertTrue(number_1 not in res and number_2 in res)
        # test greater than or equal
        res = self._search(Mixed, [('float', '>=', number_1.float)])
        self.assertTrue(number_1 in res and number_2 in res)
        # test less than
        res = self._search(Mixed, [('float', '<', number_2.float)])
        self.assertTrue(number_1 in res and number_2 not in res)
        # test less than or equal
        res = self._search(Mixed, [('float', '<=', number_2.float)])
        self.assertTrue(number_1 in res and number_2 in res)

    def test_10_equivalent_id(self):
        # equivalent queries
        Partner = self.env['test_orm.partner']
        non_partner_id = max(self.partners.ids) + 1003
        res_0 = self._search(Partner, [])
        res_1 = self._search(Partner, [('name', 'not like', 'probably_unexisting_name')])
        self.assertEqual(res_0, res_1)
        res_2 = self._search(Partner, [('id', 'not in', [non_partner_id])])
        self.assertEqual(res_0, res_2)
        res_3 = self._search(Partner, [('id', 'not in', [])])
        self.assertEqual(res_0, res_3)
        res_4 = self._search(Partner, [('id', '!=', False)])
        self.assertEqual(res_0, res_4)

        # equivalent queries, integer and string
        all_partners = self._search(Partner, [])
        self.assertGreater(len(all_partners), 1)
        one = all_partners[0]
        others = all_partners - one

        res_1 = self._search(Partner, [('id', '=', one.id)])
        self.assertEqual(one, res_1)
        # Partner.search([('id', '!=', others)]) # not permitted
        res_2 = self._search(Partner, [('id', 'not in', others.ids)])
        self.assertEqual(one, res_2)
        res_3 = self._search(Partner, ['!', ('id', '!=', one.id)])
        self.assertEqual(one, res_3)
        res_4 = self._search(Partner, ['!', ('id', 'in', others.ids)])
        self.assertEqual(one, res_4)
        res_5 = self._search(Partner, [('id', 'in', one.id)])
        self.assertEqual(one, res_5)
        res_6 = self._search(Partner, [('id', 'in', [one.id])])
        self.assertEqual(one, res_6)
        res_7 = self._search(Partner, [('name', '=', one.name)])
        self.assertEqual(one, res_7)
        res_8 = self._search(Partner, [('name', 'in', [one.name])])
        self.assertEqual(one, res_8)

    def test_15_m2o(self):
        Partner = self.env['test_orm.partner']

        # testing equality with False
        partners = Partner._search([('parent_id', '=', False)])
        self.assertTrue(partners)

        # testing equality with name
        partners = self._search(Partner, [('parent_id', '=', 'Pepper Street')])
        self.assertTrue(partners)

        # testing the in operator with name
        partners = self._search(Partner, [('parent_id', 'in', 'Pepper Street')])
        self.assertTrue(partners)

        # testing the in operator with a list of names
        partners = self._search(Partner, [('parent_id', 'in', ['Pepper Street', 'Inner Works'])])
        self.assertTrue(partners)

        # check if many2one works with empty search list
        partners = self._search(Partner, [('business_id', 'in', [])])
        self.assertFalse(partners)

        # testing the in operator with a list that includes False
        partners = Partner._search([('parent_id', 'in', [False])])
        self.assertTrue(partners)

        # create new business with partners, and partners with no business
        business2 = self.env['test_orm.business'].create({
            'name': 'Acme 2',
            'partner_id': self.env['test_orm.partner'].create({'name': 'Acme 2'}).id,
        })
        for i in range(4):
            Partner.create({'name': 'P of Acme %s' % i, 'business_id': business2.id})
            Partner.create({'name': 'P of All %s' % i, 'business_id': False})

        # check if many2one works with negative empty list
        all_partners = Partner.search([])
        res_partners = self._search(Partner, ['|', ('business_id', 'not in', []), ('business_id', '=', False)])
        self.assertEqual(all_partners, res_partners, "not in [] fails")

        # check that many2one will pick the correct records with a list
        partners = self._search(Partner, [('business_id', 'in', [False])])
        self.assertTrue(len(partners) >= 4, "We should have at least 4 partners with no business")

        # check that many2one will exclude the correct records with a list
        partners = self._search(Partner, [('business_id', 'not in', [1])])
        self.assertTrue(len(partners) >= 4, "We should have at least 4 partners not related to business #1")

        # check that many2one will exclude the correct records with a list and False
        partners = self._search(Partner, ['|', ('business_id', 'not in', [1]),
                                        ('business_id', '=', False)])
        self.assertTrue(len(partners) >= 8, "We should have at least 8 partners not related to business #1")

        # check that multi-level expressions also work
        partners = self._search(Partner, [('business_id.partner_id', 'in', [])])
        self.assertFalse(partners)

        # check multi-level expressions with magic columns
        partners = self._search(Partner, [('create_uid.active', '=', True)])

        # check that multi-level expressions with negative op work
        all_partners = self._search(Partner, [('business_id', '!=', False)])

        # check with empty list
        res_partners = self._search(Partner, [('business_id.partner_id', 'not in', [])])
        self.assertEqual(all_partners, res_partners, "not in [] fails")

        # Test the '(not) like/in' behavior. test_orm.partner and its parent_id
        # column are used because parent_id is a many2one, allowing to test the
        # Null value, and there are actually some null and non-null values in
        # the demo data.
        all_partners = self._search(Partner, [])
        non_partner_id = max(all_partners.ids) + 1

        with_parent = all_partners.filtered(lambda p: p.parent_id)
        without_parent = all_partners.filtered(lambda p: not p.parent_id)
        with_website = all_partners.filtered(lambda p: p.website)

        # We treat null values differently than in SQL. For instance in SQL:
        #   SELECT id FROM test_orm_partner WHERE parent_id NOT IN (0)
        # will return only the records with non-null parent_id.
        #   SELECT id FROM test_orm_partner WHERE parent_id IN (0)
        # will return expectedly nothing (our ids always begin at 1).
        # This means the union of those two results will give only some
        # records, but not all present in database.
        #
        # When using domains and the ORM's search method, we think it is
        # more intuitive that the union returns all the records, and that
        # a domain like ('parent_id', 'not in', [0]) will return all
        # the records. For instance, if you perform a search for the companies
        # that don't have OpenERP has a parent company, you expect to find,
        # among others, the companies that don't have parent company.
        #

        # existing values be treated similarly if we simply check that some
        # existing value belongs to them.
        res_0 = self._search(Partner, [('parent_id', 'not like', 'probably_unexisting_name')])  # get all rows, included null parent_id
        self.assertEqual(res_0, all_partners)
        res_1 = self._search(Partner, [('parent_id', 'not in', [non_partner_id])])  # get all rows, included null parent_id
        self.assertEqual(res_1, all_partners)
        res_2 = self._search(Partner, [('parent_id', '!=', False)])  # get rows with not null parent_id, deprecated syntax
        self.assertEqual(res_2, with_parent)
        res_3 = self._search(Partner, [('parent_id', 'not in', [])])  # get all rows, included null parent_id
        self.assertEqual(res_3, all_partners)
        res_4 = self._search(Partner, [('parent_id', 'not in', [False])])  # get rows with not null parent_id
        self.assertEqual(res_4, with_parent)
        res_4b = self._search(Partner, [('parent_id', 'not ilike', '')])  # get only rows without parent
        self.assertEqual(res_4b, without_parent)

        # The results of these queries, when combined with queries 0..4 must
        # give the whole set of ids.
        res_5 = self._search(Partner, [('parent_id', 'like', 'probably_unexisting_name')])
        self.assertFalse(res_5)
        res_6 = self._search(Partner, [('parent_id', 'in', [non_partner_id])])
        self.assertFalse(res_6)
        res_7 = self._search(Partner, [('parent_id', '=', False)])
        self.assertEqual(res_7, without_parent)
        res_8 = self._search(Partner, [('parent_id', 'in', [])])
        self.assertFalse(res_8)
        res_9 = self._search(Partner, [('parent_id', 'in', [False])])
        self.assertEqual(res_9, without_parent)
        res_9b = self._search(Partner, [('parent_id', 'ilike', '')])  # get those with a parent
        self.assertEqual(res_9b, with_parent)

        # These queries must return exactly the results than the queries 0..4,
        # i.e. not ... in ... must be the same as ... not in ... .
        res_10 = self._search(Partner, ['!', ('parent_id', 'like', 'probably_unexisting_name')])
        self.assertEqual(res_0, res_10)
        res_11 = self._search(Partner, ['!', ('parent_id', 'in', [non_partner_id])])
        self.assertEqual(res_1, res_11)
        res_12 = self._search(Partner, ['!', ('parent_id', '=', False)])
        self.assertEqual(res_2, res_12)
        res_13 = self._search(Partner, ['!', ('parent_id', 'in', [])])
        self.assertEqual(res_3, res_13)
        res_14 = self._search(Partner, ['!', ('parent_id', 'in', [False])])
        self.assertEqual(res_4, res_14)

        # Testing many2one field is not enough, a regular char field is tested
        res_15 = self._search(Partner, [('website', 'in', [])])
        self.assertFalse(res_15)
        res_16 = self._search(Partner, [('website', 'not in', [])])
        self.assertEqual(res_16, all_partners)
        res_17 = self._search(Partner, [('website', '!=', False)])
        self.assertEqual(res_17, with_website)

        # check behavior for required many2one fields: currency_id is required
        business = self.env['test_orm.business'].search([])
        res_101 = self._search(business, [('partner_id', 'not ilike', '')])  # get no business
        self.assertFalse(res_101)
        res_102 = self._search(business, [('partner_id', 'ilike', '')])  # get all business
        self.assertEqual(res_102, business)

    def test_in_operator(self):
        """ check that we can use the 'in' operator for plain fields """
        menu = self.env['ir.ui.menu']
        menus = self._search(menu, [('sequence', 'in', [1, 2, 10, 20])])
        self.assertTrue(menus)

    def test_in_boolean(self):
        """ Check the 'in' operator for boolean fields. """
        Partner = self.env['test_orm.partner']
        self.assertIn('active', Partner._fields, "I need a model with field 'active'")
        self.partners[0].active = False
        count_true = Partner.search_count([('active', '=', True)])
        self.assertTrue(count_true, "I need an active partner")
        count_false = Partner.search_count([('active', '=', False)])
        self.assertTrue(count_false, "I need an inactive partner")

        count = Partner.search_count([('active', 'in', [True])])
        self.assertEqual(count, count_true)

        count = Partner.search_count([('active', 'in', [False])])
        self.assertEqual(count, count_false)

        count = Partner.search_count([('active', 'in', [True, False])])
        self.assertEqual(count, count_true + count_false)

    def test_15_m2m_false(self):
        Partner = self.env['test_orm.partner']

        # test many2many operator with empty search list
        partners = self._search(Partner, [('category_id', 'in', [])])
        self.assertFalse(partners)

        # test many2many operator with False
        partners = self._search(Partner, [('category_id', '=', False)])
        self.assertTrue(partners)
        for partner in partners:
            self.assertFalse(partner.category_id)

        partners = self._search(Partner, [('category_id', '!=', False)])
        self.assertTrue(partners)
        for partner in partners:
            self.assertTrue(partner.category_id)

    def test_15_o2m(self):
        Partner = self.env['test_orm.partner']

        # test one2many operator with empty search list
        partners = self._search(Partner, [('child_ids', 'in', [])])
        self.assertFalse(partners)

        # test one2many operator with False
        partners = self._search(Partner, [('child_ids', '=', False)])
        for partner in partners:
            self.assertFalse(partner.child_ids)

        # verify domain evaluation for one2many != False and one2many == False
        partners = self.env['test_orm.partner'].search([])
        parents = self._search(partners, [('child_ids', '!=', False)])
        self.assertEqual(parents, partners.filtered(lambda c: c.child_ids))
        leaves = self._search(partners, [('child_ids', '=', False)])
        self.assertEqual(leaves, partners.filtered(lambda c: not c.child_ids))
        assert parents and leaves, "did we test something?"

        # check `in` condition containing False or/and an id
        leaves_with_parent = leaves.sorted('parent_id.id')  # Prioritize leaves with parents
        leaves_or_parent = self._search(partners, [('child_ids', 'in', [leaves_with_parent[0].id, False])])
        self.assertEqual(leaves_or_parent, leaves | leaves_with_parent[0].parent_id)

        # filtering on nonexistent value across x2many should return nothing
        partners = self._search(Partner, [('child_ids.email', '=', 'foo')])
        self.assertFalse(partners)

    def test_15_o2m_subselect(self):
        Partner = self.env['test_orm.partner']
        country_us = self.env['test_orm.country'].create({'name': 'United States'})
        state_us_1, state_us_2, state_us_3 = self.env['test_orm.country.state'].create([
            {'name': 'Alabama', 'country_id': country_us.id},
            {'name': 'Alaska', 'country_id': country_us.id},
            {'name': 'Arizona', 'country_id': country_us.id},
        ])
        partners = Partner.create([
            {
                'name': 'Partner A',
                'child_ids': [
                    Command.create({'name': 'Child A1', 'state_id': state_us_1.id}),
                    Command.create({'name': 'Child A2', 'state_id': state_us_2.id}),
                    Command.create({'name': 'Child A2', 'state_id': state_us_3.id}),
                ],
            },
            {
                'name': 'Partner B',
                'child_ids': [
                    Command.create({'name': 'Child B1', 'state_id': state_us_1.id}),
                ],
            },
            {
                'name': 'Partner C',
                'child_ids': [
                    Command.create({'name': 'Child C2', 'state_id': state_us_2.id}),
                    Command.create({'name': 'Child C3', 'state_id': state_us_3.id}),
                ],
            },
            {
                'name': 'Partner D',
                'state_id': state_us_1.id,
            },
        ])

        partner_a, partner_b, partner_c, __ = partners
        init_domain = [('id', 'in', partners.ids)]

        # find partners with children in state_us_1
        domain = init_domain + [('child_ids.state_id', '=', state_us_1.id)]
        result = self._search(Partner, domain, init_domain)
        self.assertEqual(result, partner_a + partner_b)

        # find partners with children in other states than state_us_1
        domain = init_domain + [('child_ids.state_id', '!=', state_us_1.id)]
        result = self._search(Partner, domain, init_domain)
        self.assertEqual(result, partner_a + partner_c)

    def test_15_equivalent_one2many_1(self):
        Business = self.env['test_orm.business']
        business3 = Business.create({
            'name': 'Acme 3',
            'partner_id': self.env['test_orm.partner'].create({'name': 'Acme 3'}).id,
        })
        business4 = Business.create({
            'name': 'Acme 4',
            'partner_id': self.env['test_orm.partner'].create({'name': 'Acme 4'}).id,
            'parent_id': business3.id,
        })

        # one2many towards same model
        res_1 = self._search(Business, [('child_ids', 'in', business3.child_ids.ids)])  # any business having a child of business3 as child
        self.assertEqual(res_1, business3)
        res_2 = self._search(Business, [('child_ids', 'in', business3.child_ids[0].ids)])  # any business having the first child of business3 as child
        self.assertEqual(res_2, business3)

        # child_of x returns x and its children (direct or not).
        expected = business3 + business4
        res_1 = self._search(Business, [('id', 'child_of', [business3.id])])
        self.assertEqual(res_1, expected)
        res_2 = self._search(Business, [('id', 'child_of', business3.id)])
        self.assertEqual(res_2, expected)
        res_3 = self._search(Business, [('id', 'child_of', [business3.name])])
        self.assertEqual(res_3, expected)
        res_4 = self._search(Business, [('id', 'child_of', business3.name)])
        self.assertEqual(res_4, expected)

        # parent_of x returns x and its parents (direct or not).
        expected = business3 + business4
        res_1 = self._search(Business, [('id', 'parent_of', [business4.id])])
        self.assertEqual(res_1, expected)
        res_2 = self._search(Business, [('id', 'parent_of', business4.id)])
        self.assertEqual(res_2, expected)
        res_3 = self._search(Business, [('id', 'parent_of', [business4.name])])
        self.assertEqual(res_3, expected)
        res_4 = self._search(Business, [('id', 'parent_of', business4.name)])
        self.assertEqual(res_4, expected)

        # try testing real subsets with IN/NOT IN
        Partner = self.env['test_orm.domain_expression.partner']
        Users = self.env['test_orm.domain_expression.users']
        up1, up2 = Users.create([
            {'name': 'Dédé Boitaclou'},
            {'name': "Raoulette Pizza O'poil"},
        ])
        p1, p2 = up1.partner_id.id, up2.partner_id.id
        u1a, u1b, u2 = Users.create([
            {'partner_id': p1},
            {'partner_id': p1},
            {'partner_id': p2},
        ]).ids

        res = self._search(Partner, [('user_ids', 'in', u1a)])
        self.assertEqual([p1], res.ids, "o2m IN accept single int on right side")
        res = self._search(Partner, [('user_ids', '=', 'Dédé Boitaclou')])
        self.assertEqual([p1], res.ids, "o2m NOT IN matches none on the right side")
        res = self._search(Partner, [('user_ids', 'in', [10000])])
        self.assertEqual([], res.ids, "o2m NOT IN matches none on the right side")
        res = self._search(Partner, [('user_ids', 'in', [u1a, u2])])
        self.assertEqual([p1, p2], res.ids, "o2m IN matches any on the right side")
        all_ids = self._search(Partner, []).ids
        res = self._search(Partner, [('user_ids', 'not in', u1a)])
        self.assertEqual(set(all_ids) - {p1}, set(res.ids), "o2m NOT IN matches none on the right side")
        res = self._search(Partner, [('user_ids', '!=', 'Dédé Boitaclou')])
        self.assertEqual(set(all_ids) - {p1}, set(res.ids), "o2m NOT IN matches none on the right side")
        res = self._search(Partner, [('user_ids', 'not in', [u1b, u2])])
        self.assertEqual(set(all_ids) - {p1, p2}, set(res.ids), "o2m NOT IN matches none on the right side")

    def test_15_equivalent_one2many_2(self):
        Country = self.env['test_orm.domain_expression.country']
        State = self.env['test_orm.domain_expression.country.state']

        country_be, country_fr = Country.create([
            {'name': 'Belgium'},
            {'name': 'France'},
        ])

        State.create([
            {
                'name': 'Antwerp',
                'country_id': country_be.id,
            }, {
                'name': 'Normandie',
                'country_id': country_fr.id,
            }, {
                'name': 'Bretagne',
                'country_id': country_fr.id,
            },
        ])

        # create a country and a state
        state = State.create({
            'name': 'Catalonia',
            'country_id': Country.create({'name': 'Spain'}).id,
        })
        non_country_id = state.id + 1000

        # search the country via its rates one2many (the one2many must point back at the country)
        country_state1 = self._search(State, [('country_id', 'not like', 'probably_unexisting_name')])
        country_state2 = self._search(State, [('id', 'not in', [non_country_id])])
        self.assertEqual(country_state1, country_state2)
        country_state3 = self._search(State, [('id', 'not in', [])])
        self.assertEqual(country_state1, country_state3)

        # one2many towards another model
        self.assertEqual(country_fr, self._search(Country, [('state_ids', 'in', country_fr.state_ids.ids)]))
        self.assertEqual(country_fr, self._search(Country, [('state_ids', 'in', country_fr.state_ids[0].ids)]))
        self.assertEqual(country_fr, self._search(Country, [('state_ids', 'in', country_fr.state_ids[0].id)]))

        self.assertFalse(self._search(Country, [('state_ids', 'like', 'probably_unexisting_name')]))
        with self.assertRaises(ValueError):
            Country.search([('state_ids', 'unexisting_op', 'probably_unexisting_name')])  # noqa: OLS03009 (Invalid comparison operator)

        # get the countries referenced by some state using a weird negative domain
        expected = self._search(Country, [('state_ids', 'not like', 'probably_unexisting_name')])

        self.assertEqual(expected, self._search(Country, [('state_ids', 'not in', [non_country_id])]))
        self.assertEqual(expected, self._search(Country, [('state_ids', '!=', False)]))
        self.assertEqual(expected, self._search(Country, [('state_ids', 'not in', [])]))

    def test_15_hierarchy_ilike(self):
        Business = self.env['test_orm.business']
        business1 = Business.create({
            'name': 'Hierarchy Parent',
            'partner_id': self.env['test_orm.partner'].create({'name': 'Hierarchy Parent'}).id,
        })
        Business.create({
            'name': 'Child',
            'partner_id': self.env['test_orm.partner'].create({'name': 'Child'}).id,
            'parent_id': business1.id,
        })
        base_domain = Domain('id', 'child_of', business1.id)
        businesses = self._search(Business, base_domain)

        self.assertEqual(businesses, self._search(Business, base_domain & Domain('id', 'child_of', 'Parent')))
        self.assertEqual(businesses, self._search(Business, base_domain & Domain('id', 'parent_of', 'Chi')))

    def test_20_inherited_field_search(self):
        # TDE note: those tests have been added when refactoring the expression.parse() method.
        # They come in addition to the already existing tests; maybe some tests
        # will be a bit redundant
        Users = self.env['test_orm.domain_expression.users']

        self.assertTrue(Users._fields['name'].inherited)

        # Create users
        a = Users.create({'name': 'test_A'})
        b1 = Users.create({'name': 'test_B'})
        b2 = Users.create({'name': 'test_B2', 'parent_id': b1.partner_id.id})

        # Test1: simple inheritance
        users = self._search(Users, [('name', 'like', 'test')])
        self.assertEqual(users, a + b1 + b2, 'searching through inheritance failed')
        users = self._search(Users, [('name', '=', 'test_B')])
        self.assertEqual(users, b1, 'searching through inheritance failed')

        # Test2: inheritance + relational fields
        users = self._search(Users, [('child_ids.name', 'like', 'test_B')])
        self.assertEqual(users, b1, 'searching through inheritance failed')

        # Special =? operator mean "is equal if right is set, otherwise always True"
        users = self._search(Users, [('name', 'like', 'test'), ('parent_id', '=?', False)])
        self.assertEqual(users, a + b1 + b2, '(x =? False) failed')
        users = self._search(Users, [('name', 'like', 'test'), ('parent_id', '=?', b1.partner_id.id)])
        self.assertEqual(users, b2, '(x =? id) failed')

    def test_30_normalize_domain(self):
        self.assertEqual(
            Domain([('a', '=', 1), ('b', '=', 2)]),
            Domain(['&', ('a', '=', 1), ('b', '=', 2)]),
        )
        self.assertEqual(
            Domain(['|', ('a', '=', 1), ('b', '=', 2)]),
            Domain(['|', ('a', '=', 1), ('b', '=', 2)]),
        )
        self.assertEqual(
            Domain(['|', ('a', '=', 1), ('b', '=', 2), ('c', '=', 3)]),
            Domain(['&', '|', ('a', '=', 1), ('b', '=', 2), ('c', '=', 3)]),
        )
        self.assertEqual(
            Domain([('a', '=', 1), '|', ('b', '=', 2), ('c', '=', 3)]),
            Domain(['&', ('a', '=', 1), '|', ('b', '=', 2), ('c', '=', 3)]),
        )
        self.assertEqual(
            Domain(['&', *list(Domain.TRUE), ('a', '=', 1)]),
            Domain(['&', *list(Domain.TRUE), ('a', '=', 1)]),
        )
        domain = [
            ('a', '=', 1),
            ('b.z', '=', 2),
            '|', '|', ('c', '=', 3), '!', ('d', '=', 4), ('e', '=', 5),
            ('f', '=', 6),
        ]
        self.assertEqual(Domain(domain), Domain(['&', '&', '&'] + domain))

        with self.assertRaises(ValueError):
            Domain(['&'])

        with self.assertRaises(ValueError):
            Domain(['&', ('a', '=', 1)])

        with self.assertRaises(ValueError):
            Domain([('a', '=', 1), '&', ('b', '=', 2)])

        with self.assertRaises(ValueError):
            Domain([('a', '=', 1), '!'])

    def test_30_instantiate_domain(self):
        simple = Domain('foo', '=', 'bar')
        self.assertIsInstance(simple, Domain, "Domain constructor must be instance of Domain")
        simple_list = [('foo', '=', 'bar')]
        simple_domain = Domain(simple_list)
        self.assertEqual(simple_domain, simple)
        self.assertIs(Domain(simple), simple, "Domain(Domain) should return the instance")

        # inequalities
        neg_domain = ~Domain('x', '>', 5)
        self.assertEqual(neg_domain.OPERATOR, '!', "Inequalities are not simplified during construction")

        # negative and nary
        neg_domain = ~Domain('foo.x', '>', 'bar')
        self.assertEqual(list(neg_domain), ['!', ('foo.x', '>', 'bar')], "Internal test that we are inversing a domain")
        and_domain = simple & Domain('bar', '=', 'baz')

        # bool
        self.assertEqual(Domain(True), Domain.TRUE)
        self.assertEqual(Domain([]), Domain.TRUE)
        self.assertEqual(Domain(False), Domain.FALSE)
        self.assertEqual(Domain(*_FALSE_LEAF), Domain.FALSE)
        self.assertEqual(Domain(*_TRUE_LEAF), Domain.TRUE)

        # truth value
        for dom, is_bool in [
            (simple, None),
            (Domain.TRUE, True),
            (Domain.FALSE, False),
            (and_domain, None),
            (neg_domain, None),
        ]:
            self.assertEqual(bool(dom), dom != Domain.TRUE, "Only TRUE is falsy because it's equivalent to empty domain")
            self.assertEqual(dom.is_true(), is_bool is True, f"{dom}.is_true()")
            self.assertEqual(dom.is_false(), is_bool is False, f"{dom}.is_false()")

        # invalid operator
        with self.assertRaises(ValueError):
            Domain('foo', 'xxx', 'bar')

        # special case for any! operators
        for operator in ('any!', 'not any!'):
            Domain('foo', operator, [])
            with self.assertRaises(ValueError):
                Domain([('foo', operator, [])])
            dom = Domain([('foo', operator, [])], internal=True)
            self.assertIsInstance(dom.value, Domain, "subdomain must be parsed")

        # &| operators create new instances
        and_domain_2 = and_domain
        and_domain_2 &= Domain('x', '>', 3)
        self.assertIsNot(and_domain_2, and_domain, "Domains are immutable")
        or_domain_2 = and_domain
        or_domain_2 |= Domain('x', '>', 3)
        self.assertIsNot(or_domain_2, and_domain, "Domains are immutable")

        # here, just make sure it is created from multiple types, other tests will be done later
        self.assertIsInstance(Domain.AND([simple, simple_list, Domain.TRUE]), Domain)

    def test_31_backwards_compatible_domain(self):
        domain_a1 = Domain('a', '=', 1)
        self.assertEqual(
            list(domain_a1),
            [('a', '=', 1)],
            "Turn a domain into a list",
        )
        self.assertEqual(
            domain_a1 + [('b', '=', 2)],
            [('a', '=', 1), ('b', '=', 2)],
            "Concatenation turns the domain into a list for backward compatibility",
        )
        self.assertEqual(
            [('b', '=', 2)] + domain_a1,
            [('b', '=', 2), ('a', '=', 1)],
            "Concatenation turns the domain into a list for backward compatibility",
        )

        def normalize_domain(d):
            return list(Domain(d))

        self.assertEqual(
            normalize_domain([('a', '=', 1), ('b', '=', 2)]),
            ['&', ('a', '=', 1), ('b', '=', 2)],
        )
        self.assertEqual(
            normalize_domain(['|', ('a', '=', 1), ('b', '=', 2)]),
            ['|', ('a', '=', 1), ('b', '=', 2)],
        )
        self.assertEqual(
            normalize_domain(['|', ('a', '=', 1), ('b', '=', 2), ('c', '=', 3)]),
            ['&', '|', ('a', '=', 1), ('b', '=', 2), ('c', '=', 3)],
        )
        self.assertEqual(
            normalize_domain([('a', '=', 1), '|', ('b', '=', 2), ('c', '=', 3)]),
            ['&', ('a', '=', 1), '|', ('b', '=', 2), ('c', '=', 3)],
        )
        domain = [
            ('a', '=', 1),
            ('b.z', '=', 2),
            '|', '|', ('c', '=', 3), ('d', '=', 4), ('e', '=', 5),
            ('f', '=', 6),
        ]
        self.assertEqual(normalize_domain(domain), ['&', '&', '&'] + domain)

        with self.assertRaises(ValueError):
            normalize_domain(['&'])

        with self.assertRaises(ValueError):
            normalize_domain(['&', ('a', '=', 1)])

        with self.assertRaises(ValueError):
            normalize_domain([('a', '=', 1), '&', ('b', '=', 2)])

        with self.assertRaises(ValueError):
            normalize_domain([('a', '=', 1), '!'])

        # rewrite rules when making a list
        self.assertEqual(
            list(Domain('foo', 'any', Domain('bar', '=', 'baz'))),
            [('foo', 'any', [('bar', '=', 'baz')])],
        )
        self.assertEqual(
            list(Domain('foo', 'any', Domain('bar', '=', 'baz') & domain_a1)),
            [('foo', 'any', ['&', ('bar', '=', 'baz'), *domain_a1])],
        )
        self.assertEqual(
            list(Domain('foo', 'in', [5])),
            [('foo', 'in', [5])],
            "'in' with a single value represented as '='",
        )

    def test_32_iter_conditions(self):
        simple = Domain('foo', '=', 'bar')
        self.assertIs(next(simple.iter_conditions()), simple)
        self.assertEqual(list(simple.iter_conditions()), [simple])

        self.assertEqual(list(Domain.TRUE.iter_conditions()), [])
        self.assertEqual(list((simple & Domain.TRUE).iter_conditions()), [simple])
        self.assertEqual(list((simple & Domain('x', '=', 'y')).iter_conditions()), [simple, Domain('x', '=', 'y')])

        any_domain = Domain('foo', 'any', Domain('bar', '=', 'baz'))
        self.assertEqual(list(any_domain.iter_conditions()), [any_domain])

    def test_33_map_conditions(self):
        condition_a1 = Domain('a', '=', 1)
        condition_b2 = Domain('b', '=', 2)

        def replace(search, replace_by):
            def replacement(condition):
                return replace_by if condition == search else condition
            return replacement

        self.assertEqual(
            condition_a1.map_conditions(replace(condition_a1, condition_b2)),
            condition_b2, "simple replacement")
        self.assertEqual(
            condition_a1.map_conditions(replace(condition_b2, condition_a1)),
            condition_a1, "simple replacement, no match")
        self.assertEqual(
            Domain.TRUE.map_conditions(replace(Domain.TRUE, Domain.FALSE)),
            Domain.TRUE, "Constant predicates are not conditions, they are not replaced")

        and_domain = condition_a1 & condition_b2
        condition_c3 = Domain('c', '=', 3)
        self.assertEqual(
            and_domain.map_conditions(replace(condition_c3, condition_a1)),
            and_domain,
        )
        self.assertEqual(
            and_domain.map_conditions(replace(condition_b2, condition_a1)),
            (condition_a1 & condition_a1),
        )
        self.assertEqual(
            and_domain.map_conditions(replace(condition_b2, Domain.TRUE)),
            condition_a1,
        )
        self.assertEqual(
            and_domain.map_conditions(replace(condition_b2, Domain.FALSE)),
            Domain.FALSE,
        )
        self.assertEqual(
            (and_domain | condition_c3).map_conditions(replace(condition_b2, condition_c3)),
            (condition_a1 & condition_c3) | condition_c3, "replace inside different nary conditions",
        )

        self.assertEqual(
            Domain('foo', 'any', condition_a1).map_conditions(replace(condition_a1, condition_b2)),
            Domain('foo', 'any', condition_a1), "We don't follow the 'any' operator",
        )

        with self.assertRaises(AssertionError):
            "Function must return a Domain"
            condition_a1.map_conditions(replace(condition_a1, None))

    def test_35_negating_thruty_leafs(self):
        self.assertEqual(~Domain.TRUE, Domain.FALSE)
        self.assertEqual(~Domain.FALSE, Domain.TRUE)

        self.assertEqual(Domain(['!', '!', _TRUE_LEAF]), Domain.TRUE, "distribute_not applied wrongly")
        self.assertEqual(Domain(['!', '!', _FALSE_LEAF]), Domain.FALSE, "distribute_not applied wrongly")
        self.assertEqual(Domain(['!', '!', '!', '!', _TRUE_LEAF]), Domain.TRUE, "distribute_not applied wrongly")
        self.assertEqual(Domain(['!', '!', '!', '!', _FALSE_LEAF]), Domain.FALSE, "distribute_not applied wrongly")

        self.assertEqual(Domain(['!', _TRUE_LEAF]), Domain.FALSE, "distribute_not applied wrongly")
        self.assertEqual(Domain(['!', _FALSE_LEAF]), Domain.TRUE, "distribute_not applied wrongly")
        self.assertEqual(Domain(['!', '!', '!', _TRUE_LEAF]), Domain.FALSE, "distribute_not applied wrongly")
        self.assertEqual(Domain(['!', '!', '!', _FALSE_LEAF]), Domain.TRUE, "distribute_not applied wrongly")

    def test_40_negating_long_expression(self):
        source = ['!', '&', ('user_id', '=', 4), ('partner_id', 'in', [1, 2])]
        expect = ['|', ('user_id', '!=', 4), ('partner_id', 'not in', [1, 2])]
        self.assertEqual(Domain(source), Domain(expect),
            "distribute_not on expression applied wrongly")

        pos_leaves = [[('a', 'in', [])], [('d', '!=', 3)]]
        neg_leaves = [[('a', 'not in', [])], [('d', '=', 3)]]
        source = ~Domain.OR([Domain.AND(pos_leaves)] * 1000)
        expect = Domain.AND([Domain.OR(neg_leaves)] * 1000)
        self.assertEqual(source, expect,
            "distribute_not on long expression applied wrongly")

    def test_40_negating_traversal(self):
        domain = ['!', ('a.b', '=', 4)]
        self.assertEqual(list(Domain(domain)), domain,
            "distribute_not must not distribute the operator on domain traversal")

    def test_accent(self):
        if not self.registry.has_unaccent:
            raise unittest.SkipTest("unaccent not enabled")

        Model = self.env['test_orm.partner.category']
        helen = Model.create({'name': 'Hélène'})
        self.assertEqual(helen, self._search(Model, [('name', 'ilike', 'Helene')]))
        self.assertEqual(helen, self._search(Model, [('name', 'ilike', 'hélène')]))
        self.assertEqual(helen, self._search(Model, [('name', '=ilike', 'Hel%')]))
        self.assertEqual(helen, self._search(Model, [('name', '=ilike', 'hél%')]))
        self.assertNotIn(helen, self._search(Model, [('name', 'not ilike', 'Helene')]))
        self.assertNotIn(helen, self._search(Model, [('name', 'not ilike', 'hélène')]))
        self.assertNotIn(helen, self._search(Model, [('name', 'not ilike', 'ele')]))
        self.assertNotIn(helen, self._search(Model, [('name', 'not ilike', 'élè')]))
        self.assertNotIn(helen, self._search(Model, [('name', 'not =ilike', 'Hel%')]))
        self.assertNotIn(helen, self._search(Model, [('name', 'not =ilike', 'hél%')]))

        # =like and like should be case and accent sensitive
        self.assertEqual(helen, self._search(Model, [('name', '=like', 'Hél%')]))
        self.assertNotIn(helen, self._search(Model, [('name', '=like', 'Hel%')]))
        self.assertEqual(helen, self._search(Model, [('name', 'like', 'élè')]))
        self.assertNotIn(helen, self._search(Model, [('name', 'like', 'ele')]))
        self.assertIn(helen, self._search(Model, [('name', 'not like', 'ele')]))
        self.assertNotIn(helen, self._search(Model, [('name', 'not like', 'élè')]))
        self.assertNotIn(helen, self._search(Model, [('name', 'not =like', 'Hél%')]))
        self.assertIn(helen, self._search(Model, [('name', 'not =like', 'Hel%')]))

        hermione, nicostratus = Model.create([
            {'name': 'Hermione', 'parent_id': helen.id},
            {'name': 'Nicostratus', 'parent_id': helen.id},
        ])
        self.assertEqual(nicostratus.parent_path, f'{helen.id}/{nicostratus.id}/')

        with patch.object(self.env.registry, 'unaccent') as w:
            w().side_effect = lambda x: x
            rs = Model.search([('parent_path', '=like', f'{helen.id}/%')], order='id asc')
            self.assertEqual(rs, helen | hermione | nicostratus)
            # the result of `unaccent()` is the wrapper and that's
            # what should not be called
            w().assert_not_called()

    def test_like_wildcards(self):
        # check that =like/=ilike expressions are working on an untranslated field
        Partner = self.env['test_orm.partner']
        partners = self._search(Partner, [('name', '=like', 'I_ner_W_rk_')])
        self.assertTrue(all(partner.name == 'Inner Works' for partner in partners), "Must match only 'Inner Works'")
        partners = self._search(Partner, [('name', '=ilike', 'G%')])
        self.assertTrue(len(partners) >= 1, "Must match one partner (Gemini Furniture)")

        # check that =like/=ilike expressions are working on translated field
        Country = self.env['test_orm.country']
        Country.create([
            {'name': 'Belgium'},
            {'name': 'India'},
            {'name': 'Zambia'},
            {'name': 'Zimbabwe'},
        ])
        countries = self._search(Country, [('name', '=like', 'Ind__')])  # India
        self.assertEqual(len(countries), 1, "Must match India only")
        countries = self._search(Country, [('name', '=ilike', 'z%')])  # Zambia, Zimbabwe
        self.assertEqual(len(countries), 2, "Must match only countries with names starting with Z (currently 2)")

    def test_like_filtered(self):
        Model = self.env['test_orm.partner.category']
        record = Model.create({'name': '[default] _*%'})
        record_pct = Model.create({'name': '5%'})

        self.assertIn(record, self._search(Model, [('name', 'like', r'[default]')]))
        self.assertIn(record, self._search(Model, [('name', 'like', r'\_*')]))
        self.assertIn(record, self._search(Model, [('name', 'like', r'[_ef')]))
        self.assertIn(record, self._search(Model, [('name', 'like', r'[%]')]))
        self.assertIn(record, self._search(Model, [('name', 'ilike', r'DEF')]))

        self.assertIn(record, self._search(Model, [('name', '=like', r'%\%')]))
        self.assertIn(record_pct, self._search(Model, [('name', '=like', r'%\%')]))

    def test_like_cast(self):
        Model = self.env['test_orm.partner.category']
        record = Model.create({'name': 'XY', 'color': 42})

        self.assertIn(record, self._search(Model, [('name', 'like', 'X')]))
        self.assertIn(record, self._search(Model, [('name', 'ilike', 'X')]))
        self.assertIn(record, self._search(Model, [('name', 'not like', 'Z')]))
        self.assertIn(record, self._search(Model, [('name', 'not ilike', 'Z')]))

        self.assertNotIn(record, self._search(Model, [('name', 'like', 'Z')]))
        self.assertNotIn(record, self._search(Model, [('name', 'ilike', 'Z')]))
        self.assertNotIn(record, self._search(Model, [('name', 'not like', 'X')]))
        self.assertNotIn(record, self._search(Model, [('name', 'not ilike', 'X')]))

        # like, ilike, not like, not ilike convert their lhs to str
        self.assertIn(record, self._search(Model, [('color', 'like', '4')]))
        self.assertIn(record, self._search(Model, [('color', 'ilike', '4')]))
        self.assertIn(record, self._search(Model, [('color', 'not like', '3')]))
        self.assertIn(record, self._search(Model, [('color', 'not ilike', '3')]))

        self.assertNotIn(record, self._search(Model, [('color', 'like', '3')]))
        self.assertNotIn(record, self._search(Model, [('color', 'ilike', '3')]))
        self.assertNotIn(record, self._search(Model, [('color', 'not like', '4')]))
        self.assertNotIn(record, self._search(Model, [('color', 'not ilike', '4')]))

        # =like and =ilike work on non-character fields
        self._search(Model, [('name', '=', 'X'), ('color', '=like', '4%')])

        # like can cast to str, but =like cannot
        self._search(Model, [('name', '=', 'X'), ('color', 'like', 4)])
        with self.assertRaises(TypeError):
            self._search(Model, [('name', '=', 'X'), ('color', '=like', 4)])

    def test_like_complement_m2o_access(self):
        Model = self.env['test_orm.partner']
        parent1, parent2 = Model.create([{'name': 'Parent 1'}, {'name': 'Parent 2'}])
        child1, child2 = Model.create([
            {'name': 'Child 1', 'parent_id': parent1.id},
            {'name': 'Child 2', 'parent_id': parent2.id},
        ])
        other = Model.create({'name': 'other'})
        partners = parent1 + parent2 + child1 + child2 + other

        # replace all ir.rules by one rule to prevent access to parent1
        self.env['ir.access'].search([]).unlink()
        self.env['ir.access'].create([{
            'name': 'partners rule',
            'model_id': self.env['ir.model']._get('test_orm.partner').id,
            'group_id': self.env.ref('base.group_user').id,
            'domain': str([('id', 'not in', parent1.ids)]),
            'operation': 'crud',
        }])

        # search for children, bypassing access rights
        found = self._search(
            Model,
            [('parent_id', 'like', 'Parent'), ('id', 'in', partners.ids)],
            [('id', 'in', partners.ids)],
        )
        self.assertEqual(found, child1 + child2)

        # search for children with opposite condition and access rights; we find
        # all except parent1 (no access) and child2(parent matches 'Parent')
        partners.invalidate_recordset()  # avoid cache poisoning
        found = self._search(
            Model.with_user(self.user_demo),
            [('parent_id', 'not like', 'Parent'), ('id', 'in', partners.ids)],
            [('id', 'in', partners.ids)],
        )
        self.assertEqual(found, partners - (parent1 + child2))

    def test_translate_search(self):
        Country = self.env['test_orm.domain_expression.country']
        belgium = Country.create({'name': 'Belgium'})
        Country.create([
            {'name': 'France'},
            {'name': 'Spain'},
            {'name': 'Portugal'},
        ])
        domains = [
            [('name', '=', 'Belgium')],
            [('name', 'ilike', 'Belgi')],
            [('name', 'in', ['Belgium', 'Care Bears'])],
        ]

        for domain in domains:
            countries = self._search(Country, domain)
            self.assertEqual(countries, belgium)

        countries = self._search(Country, [('name', 'not in', ['No country'])])
        all_countries = self._search(Country, [])
        self.assertEqual(countries, all_countries)

    @mute_logger('odoo.sql_db')
    def test_invalid(self):
        """ verify that invalid expressions are refused, even for magic fields """
        Country = self.env['test_orm.country']

        with self.assertRaisesRegex(ValueError, r"^Invalid field.*'abcdefg'"):
            Country.search([('abcdefg', 'in', ['foo'])])

        with self.assertRaisesRegex(ValueError, r"^Invalid field.*\"Et plouf\"'"):
            Country.search([('name."Et plouf"', 'ilike', 'foo')])  # noqa: OLS03013 (Invalid dot notation)

        with self.assertRaisesRegex(ValueError, r"^Invalid field.*\"Et plouf\"'"):
            Country.search([('name."Et plouf"', 'in', ['foo'])])  # noqa: OLS03013 (Invalid dot notation)

        with self.assertRaisesRegex(ValueError, r"'does_not_exist'"):
            Country.search([]).filtered_domain([('does_not_exist', '=', 'foo')])

        with self.assertRaisesRegex(ValueError, r"^Invalid operator.*\('create_date', '>>', 'foo'\)$"):
            Country.search([('create_date', '>>', 'foo')])  # noqa: OLS03009 (Invalid comparison operator)

        with self.assertRaisesRegex(ValueError, r"^Invalid operator"):
            Country.search([]).filtered_domain([('create_date', '>>', 'foo')])  # noqa: OLS03009 (Invalid comparison operator)

        with self.assertRaisesRegex(ValueError, r"Invalid isoformat string"):
            Country.search([('create_date', '=', "1970-01-01'); --")])

    def test_active(self):
        # testing for many2many field with category office and active=False
        Partner = self.env['test_orm.partner']
        vals = {
            'name': 'OpenERP Test',
            'active': False,
            'category_id': [Command.set([self.partner_category.id])],
            'child_ids': [Command.create({'name': 'address of OpenERP Test', 'country_id': self.country_be.id})],
        }
        Partner.create(vals)
        partner = self._search(Partner, [('category_id', 'ilike', 'sellers'), ('active', '=', False)], [('active', '=', False)])
        self.assertTrue(partner, "Record not Found with category sellers and active False.")

        # testing for one2many field with country Belgium and active=False
        partner = self._search(Partner, [('child_ids.country_id', '=', 'Belgium'), ('active', '=', False)], [('active', '=', False)])
        self.assertTrue(partner, "Record not Found with country Belgium and active False.")

    def test_lp1071710(self):
        """ Check that we can exclude translated fields (bug lp:1071710) """
        # first install french language
        self.env['res.lang']._activate_lang('fr_FR')
        # actual test
        Country = self.env['test_orm.domain_expression.country'].with_context(lang='fr_FR')
        be = self.env['test_orm.domain_expression.country'].create({'name': 'Belgium'})
        be.with_context(lang='fr_FR').name = "Belgique"
        self.assertNotEqual(be.name, "Belgique", "Setting a translation should not impact other languages")
        not_be = self._search(Country, [('name', '!=', 'Belgique')])
        self.assertNotIn(be, not_be)

        # indirect search via m2o
        Partner = self.env['test_orm.domain_expression.partner']
        Partner.search([('name', '=', 'Pepper Street')]).country_id = be
        acme_corp = self._search(Partner, [('name', '=', 'Pepper Street')])

        not_be = self._search(Partner, [('country_id', '!=', 'Belgium')])
        self.assertNotIn(acme_corp, not_be)

        Partner = Partner.with_context(lang='fr_FR')
        not_be = self._search(Partner, [('country_id', '!=', 'Belgique')])
        self.assertNotIn(acme_corp, not_be)

    def test_or_with_implicit_and(self):
        # Check that when using expression.OR on a list of domains with at least one
        # implicit '&' the returned domain is the expected result.
        # from #24038
        d1 = [('foo', '=', 1), ('bar', '=', 1)]
        d2 = ['&', ('foo', '=', 2), ('bar', '=', 2)]

        expected = Domain(
            ['|', '&', ('foo', '=', 1), ('bar', '=', 1),
                  '&', ('foo', '=', 2), ('bar', '=', 2)],
        )
        self.assertEqual(Domain.OR([d1, d2]), expected)

    def test_proper_combine_unit_leaves(self):
        # test that unit leaves (TRUE_LEAF, FALSE_LEAF) are properly handled in specific cases
        false = Domain.FALSE
        true = Domain.TRUE
        normal = Domain('foo', '=', 'bar')
        # OR and AND with empty list should return their unit value
        self.assertEqual(Domain.OR([]), false)
        self.assertEqual(Domain.AND([]), true)
        # OR with single FALSE_LEAF
        expr = Domain.OR([false])
        self.assertEqual(expr, false)
        # OR with multiple FALSE_LEAF
        expr = Domain.OR([false, false])
        self.assertEqual(expr, false)
        # OR with FALSE_LEAF and a normal leaf
        expr = Domain.OR([false, normal])
        self.assertEqual(expr, normal)
        # OR with AND of single TRUE_LEAF and normal leaf
        expr = Domain.OR([Domain.AND([true]), normal])
        self.assertEqual(expr, true)
        # AND with single TRUE_LEAF
        expr = Domain.AND([true])
        self.assertEqual(expr, true)
        # AND with multiple TRUE_LEAF
        expr = Domain.AND([true, true])
        self.assertEqual(expr, true)
        # AND with TRUE_LEAF and normal leaves
        expr = Domain.AND([true, normal])
        self.assertEqual(expr, normal)
        # AND with OR with single FALSE_LEAF and normal leaf
        expr = Domain.AND([Domain.OR([false]), normal])
        self.assertEqual(expr, false)
        # empty domain inside the list should be treated as true
        expr = Domain.AND([[], normal])
        self.assertEqual(expr, normal)
        expr = Domain.OR([[], normal])
        self.assertEqual(expr, true)

    def test_combine_simple_conditions(self):
        # test that boolean leaves are properly handled in specific cases
        false = Domain.FALSE
        true = Domain.TRUE
        normal = Domain('foo', '=', 'bar')
        # OR and AND with empty list should return their zero value
        self.assertEqual(Domain.OR([]), false)
        self.assertEqual(Domain.AND([]), true)
        # OR with single FALSE_LEAF
        self.assertEqual(Domain.OR([false]), false)
        # OR with multiple FALSE_LEAF
        self.assertEqual(Domain.OR([false, false]), false)
        self.assertEqual(false | false, false)
        # OR with FALSE_LEAF and a normal leaf
        self.assertEqual(Domain.OR([false, normal]), normal)
        self.assertEqual(false | normal, normal)
        # OR with AND of single TRUE_LEAF and normal leaf
        self.assertEqual(Domain.OR([Domain.AND([true]), normal]), true)
        # AND with single TRUE_LEAF
        self.assertEqual(Domain.AND([true]), true)
        # AND with multiple TRUE_LEAF
        self.assertEqual(Domain.AND([true, true]), true)
        self.assertEqual(true & true, true)
        # AND with TRUE_LEAF and normal leaves
        self.assertEqual(Domain.AND([true, normal]), normal)
        self.assertEqual(true & normal, normal)
        # AND with OR with single FALSE_LEAF and normal leaf
        self.assertEqual(Domain.AND([Domain.OR([false]), normal]), false)
        # empty domain inside the list should be treated as true
        self.assertEqual(Domain.AND([[], normal]), normal)
        self.assertEqual(Domain.OR([[], normal]), true)

    def test_combine_conditions(self):
        cond1 = Domain('foo', '=', 'bar')
        cond2 = Domain('foo', '=', 'baz')
        cond3 = Domain('foo', '=', 'abc')
        cond4 = Domain('foo', '=', 'foo')

        all_conditions = Domain.AND([cond1, cond2, cond3, cond4])
        any_conditions = Domain.OR([cond1, cond2, cond3, cond4])
        self.assertEqual(cond1 & cond2 & cond3 & cond4, all_conditions)
        self.assertEqual((cond1 & cond2) & (cond3 & cond4), all_conditions)
        self.assertEqual(cond1 | cond2 | cond3 | cond4, any_conditions)
        self.assertEqual((cond1 | cond2) | (cond3 | cond4), any_conditions)

        self.assertEqual(all_conditions & Domain.TRUE, all_conditions)
        self.assertEqual(all_conditions & Domain.FALSE, Domain.FALSE)
        self.assertEqual(all_conditions | Domain.TRUE, Domain.TRUE)
        self.assertEqual(all_conditions | Domain.FALSE, all_conditions)

        self.assertEqual(Domain.TRUE & all_conditions, all_conditions)
        self.assertEqual(Domain.FALSE & all_conditions, Domain.FALSE)
        self.assertEqual(Domain.TRUE | all_conditions, Domain.TRUE)
        self.assertEqual(Domain.FALSE | all_conditions, all_conditions)

    def test_negate_conditions(self):
        self.assertEqual(~Domain.TRUE, Domain.FALSE)
        self.assertEqual(~Domain.FALSE, Domain.TRUE)

        cond1 = Domain('foo', '=', 'bar')
        cond2 = Domain('foo', '=', 'baz')
        self.assertEqual(~cond1, Domain('foo', '!=', 'bar'))
        self.assertEqual(~~cond1, cond1)
        self.assertEqual(~(cond1 & cond2), ~cond1 | ~cond2)
        self.assertEqual(~(cond1 | cond2), ~cond1 & ~cond2)

        cond3 = Domain('foo.bar', '=', 'baz')
        cond3_neg = ~cond3
        self.assertEqual(next(iter(cond3_neg)), '!', "The negative condition should not be distributed")
        self.assertEqual(~(cond3_neg | cond2), cond3 & ~cond2)

    def test_filtered_domain_order(self):
        self.env["test_orm.country"].create([
            {"name": "Brazil"},
            {"name": "China"},
            {"name": "Ireland"},
        ])
        domain = [('name', 'ilike', 'a')]
        countries = self.env['test_orm.country'].search(domain)
        self.assertGreater(len(countries), 1)
        # same ids, same order
        self.assertEqual(countries.filtered_domain(domain)._ids, countries._ids)
        # again, trying the other way around
        countries = countries.browse(reversed(countries._ids))
        self.assertEqual(countries.filtered_domain(domain)._ids, countries._ids)

    def test_filtered_domain_order2(self):
        self.env["test_orm.country"].create([
            {"name": "Brazil"},
            {"name": "China"},
            {"name": "Ireland"},
        ])
        countries = self.env['test_orm.country'].search([])
        # match the first two countries, in order
        expected = countries[:2]
        id1, id2 = expected._ids
        domain = ['|', ('id', '=', id1), ('id', '=', id2)]
        self.assertEqual(countries.filtered_domain(domain)._ids, expected._ids)
        domain = ['|', ('id', '=', id2), ('id', '=', id1)]
        self.assertEqual(countries.filtered_domain(domain)._ids, expected._ids)

    def test_filtered_domain_any_operator(self):
        Partner = self.env['test_orm.partner']

        all_partner = self._search(Partner, [])
        partner = self.partners[0]

        children_partner_1 = self._search(Partner, [('parent_id', 'any', [('name', '=', partner.name)])])
        self.assertEqual(children_partner_1, partner.child_ids)

        children_other_partners = self._search(Partner, [('parent_id', 'not any', [('name', '=', partner.name)])])
        self.assertEqual(children_other_partners, all_partner - partner.child_ids)

        one_child_partner = partner.child_ids[0]
        parent_partner = self._search(Partner, [('child_ids', 'any', [('name', '=', one_child_partner.name)])])
        self.assertEqual(parent_partner, partner)

        other_partners = self._search(Partner, [('child_ids', 'not any', [('name', '=', one_child_partner.name)])])
        self.assertEqual(other_partners, all_partner - partner)

        # check if we perform the check in batch
        PartnerClass = self.env.registry['test_orm.partner']
        with patch.object(PartnerClass, 'filtered_domain', autospec=True, side_effect=PartnerClass.filtered_domain) as patched:
            all_partner.filtered_domain([('child_ids', 'any', [('name', '=', partner.name)])])
            self.assertEqual(patched.call_count, 2, "should be called here and only once for the any operator")

    def test_filtered_domain_any_bypass_access(self):
        Partner = self.env['test_orm.domain_expression.partner'].with_user(self.env.ref('base.user_admin'))
        partners = self.env['test_orm.domain_expression.partner'].create([
            {
                'name': 'Inner Works',
                'child_ids': [
                    Command.create({'name': 'Sheila Ruiz'}),
                    Command.create({'name': 'Wyatt Howard'}),
                    Command.create({'name': 'Austin Kennedy'}),
                ],
            },
            {
                'name': 'Pepper Street',
                'child_ids': [
                    Command.create({'name': 'Liam King'}),
                    Command.create({'name': 'Craig Richardson'}),
                    Command.create({'name': 'Adam Cox'}),
                ],
            },
        ])
        private_child = partners[0].child_ids[0]
        self.env['ir.access'].search([]).unlink()
        self.env['ir.access'].create([{
            'name': 'partners rule',
            'model_id': self.env['ir.model']._get('test_orm.domain_expression.partner').id,
            'group_id': self.env.ref('base.group_user').id,
            'domain': str([('id', '!=', private_child.id)]),
            'operation': 'crud',
        }])

        domain = Domain('child_ids', 'any!', Domain('name', '=', private_child.name))
        partner = self._search(Partner, domain)
        self.assertIn(private_child, partner.sudo().child_ids)

        Partner.invalidate_model()
        self.assertEqual(partner.filtered_domain(domain), partner, "We should be able to check inaccessible child name")
        Partner.invalidate_model()
        self.assertFalse(partner.filtered_domain(Domain('child_ids', 'any', domain.value)), "We should not find the record anymore (child is inaccessible)")

        Partner.invalidate_model()
        domain = Domain('commercial_partner_id', 'any!', Domain('child_ids', 'any', domain.value))
        self.assertFalse(partner.filtered_domain(domain), "Filtering the child and getting the parent without access should return no records")
        Partner.invalidate_model()
        domain = Domain('child_ids', 'any!', Domain('parent_id', 'any', Domain('child_ids', 'any!', domain.value)))
        self.assertFalse(partner.filtered_domain(domain), "We should not find the record anymore (parent_id is inaccessible)")

    def test_filtered_domain_display_name_search(self):
        Partner = self.env['test_orm.partner']
        parent = Partner.create({'name': 'Acme', 'email': 'sales@acme.example.com'})
        child = Partner.create({'name': 'Bob', 'parent_id': parent.id})
        no_email = Partner.create({'name': 'Carl', 'parent_id': Partner.create({'name': 'No Email'}).id})
        no_parent = Partner.create({'name': 'Dan'})
        only = [('id', 'in', (child | no_email | no_parent).ids)]
        with patch.object(self.env.registry['test_orm.partner'], '_rec_names_search', ['name', 'email']):
            self.assertEqual(self._search(Partner, [('parent_id', 'ilike', 'acme.example')]), child)
            # an empty name field does not make the name empty
            self.assertFalse(self._search(Partner, [('parent_id', '=', ''), *only], only))
            self.assertEqual(self._search(Partner, [('display_name', 'in', ['Bob', False]), *only], only), child)
        with patch.object(self.env.registry['test_orm.partner'], '_rec_names_search', ['email', 'parent_id.email']):
            # a path is also empty when a field on the way is not set
            self.assertEqual(self._search(Partner, [('display_name', '=', False), *only], only), no_email | no_parent)
            self.assertEqual(self._search(Partner, [('display_name', '=', ''), *only], only), no_email | no_parent)


@tagged('at_install', '-post_install')
class TestExpression2(TransactionExpressionCase):

    def test_long_table_alias(self):
        # To test the 64 characters limit for table aliases in PostgreSQL
        self.patch(self.registry['test_orm.domain_expression.users'], '_order', 'partner_id')
        self.patch(self.registry['test_orm.domain_expression.partner'], '_order', 'commercial_partner_id,country_id,name')
        self.env['test_orm.domain_expression.users'].search([('name', '=', 'test')])


@tagged('at_install', '-post_install')
class TestBypassAccess(TransactionExpressionCase):

    def test_bypass_search_access(self):
        # Get models
        partner_obj = self.env['test_orm.domain_expression.partner']
        category_obj = self.env['test_orm.partner.category']
        country_obj = self.env['test_orm.domain_expression.country']
        state_obj = self.env['test_orm.domain_expression.country.state']
        bank_obj = self.env['test_orm.domain_expression.partner.bank']

        # Get test columns
        def patch_bypass_search_access(model, fname, value):
            self.patch(model._fields[fname], 'bypass_search_access', value)
            model.invalidate_model([fname])

        def patch_domain(model, fname, value):
            self.patch(model._fields[fname], 'domain', value)
            model.invalidate_model([fname])

        # Get country/state data
        country_us = country_obj.create([{'name': 'United States', 'code': 'US'}])
        states = state_obj.create([{
            'name': name,
            'code': code,
            'country_id': country_us.id,
        } for name, code in (('AL', 'Alabama'), ('AK', 'Alaska'))])
        categories = category_obj.create([{'name': name} for name in ('foo', 'bar')])

        # Create demo data: partners and bank object
        p_a = partner_obj.create({'name': 'test__A', 'state_id': states[0].id})
        p_b = partner_obj.create({'name': 'test__B', 'state_id': states[1].id})
        p_c = partner_obj.create({'name': 'test__C', 'state_id': False})
        p_aa = partner_obj.create({'name': 'test__AA', 'parent_id': p_a.id, 'state_id': states[0].id})
        p_ab = partner_obj.create({'name': 'test__AB', 'parent_id': p_a.id, 'state_id': states[1].id})
        p_ba = partner_obj.create({'name': 'test__BA', 'parent_id': p_b.id, 'state_id': states[0].id})
        b_aa = bank_obj.create({'account_number': '123', 'partner_id': p_aa.id})
        b_ab = bank_obj.create({'account_number': '456', 'partner_id': p_ab.id})
        b_ba = bank_obj.create({'account_number': '789', 'partner_id': p_ba.id})
        p_a.category_id = categories[0]
        p_b.category_id = categories[1]

        # --------------------------------------------------
        # Test: one2many
        # --------------------------------------------------

        name_test = '12'

        # Do: one2many without bypass_search_access
        partners = self._search(partner_obj, [('bank_ids.sanitized_account_number', 'like', name_test)])
        self.assertEqual(partners, p_aa,
            "bypass_search_access off: ('bank_ids.sanitized_account_number', 'like', '..'): incorrect result")

        partners = self._search(partner_obj, ['|', ('name', 'like', 'C'), ('bank_ids.sanitized_account_number', 'like', name_test)])
        self.assertIn(p_aa, partners,
            "bypass_search_access off: '|', ('name', 'like', 'C'), ('bank_ids.sanitized_account_number', 'like', '..'): incorrect result")
        self.assertIn(p_c, partners,
            "bypass_search_access off: '|', ('name', 'like', 'C'), ('bank_ids.sanitized_account_number', 'like', '..'): incorrect result")

        # Do: cascaded one2many without bypass_search_access
        partners = self._search(partner_obj, [('child_ids.bank_ids.id', 'in', [b_aa.id, b_ba.id])])
        self.assertEqual(partners, p_a + p_b,
            "bypass_search_access off: ('child_ids.bank_ids.id', 'in', [..]): incorrect result")

        # Do: one2many with bypass_search_access
        patch_bypass_search_access(partner_obj, 'bank_ids', True)
        partners = self._search(partner_obj, [('bank_ids.sanitized_account_number', 'like', name_test)])
        self.assertEqual(partners, p_aa,
            "bypass_search_access on: ('bank_ids.sanitized_account_number', 'like', '..') incorrect result")

        partners = self._search(partner_obj, ['|', ('name', 'like', 'C'), ('bank_ids.sanitized_account_number', 'like', name_test)])
        self.assertIn(p_aa, partners,
            "bypass_search_access on: '|', ('name', 'like', 'C'), ('bank_ids.sanitized_account_number', 'like', '..'): incorrect result")
        self.assertIn(p_c, partners,
            "bypass_search_access on: '|', ('name', 'like', 'C'), ('bank_ids.sanitized_account_number', 'like', '..'): incorrect result")

        # Do: one2many with bypass_search_access, test final leaf is an id
        bank_ids = [b_aa.id, b_ab.id]
        partners = self._search(partner_obj, [('bank_ids.id', 'in', bank_ids)])
        self.assertEqual(partners, p_aa + p_ab,
            "bypass_search_access on: ('bank_ids.id', 'in', [..]) incorrect result")

        # Do: 2 cascaded one2many with bypass_search_access, test final leaf is an id
        patch_bypass_search_access(partner_obj, 'child_ids', True)
        bank_ids = [b_aa.id, b_ba.id]
        partners = self._search(partner_obj, [('child_ids.bank_ids.id', 'in', bank_ids)])
        self.assertEqual(partners, p_a + p_b,
            "bypass_search_access on: ('child_ids.bank_ids.id', 'not in', [..]): incorrect result")

        # --------------------------------------------------
        # Test: many2one
        # --------------------------------------------------
        name_test = 'US'

        # Do: many2one without bypass_search_access
        partners = self._search(partner_obj, [('state_id.country_id.code', 'like', name_test)])
        self.assertLessEqual(p_a + p_b + p_aa + p_ab + p_ba, partners,
            "bypass_search_access off: ('state_id.country_id.code', 'like', '..') incorrect result")

        partners = self._search(partner_obj, ['|', ('state_id.code', '=', states[0].code), ('name', 'like', 'C')])
        self.assertIn(p_a, partners, 'bypass_search_access off: disjunction incorrect result')
        self.assertIn(p_c, partners, 'bypass_search_access off: disjunction incorrect result')

        # Do: many2one with 1 bypass_search_access on the first many2one
        patch_bypass_search_access(partner_obj, 'state_id', True)
        partners = self._search(partner_obj, [('state_id.country_id.code', 'like', name_test)])
        self.assertLessEqual(p_a + p_b + p_aa + p_ab + p_ba, partners,
            "bypass_search_access on for state_id: ('state_id.country_id.code', 'like', '..') incorrect result")

        partners = self._search(partner_obj, ['|', ('state_id.code', '=', states[0].code), ('name', 'like', 'C')])
        self.assertIn(p_a, partners, 'bypass_search_access: disjunction incorrect result')
        self.assertIn(p_c, partners, 'bypass_search_access: disjunction incorrect result')

        # Do: many2one with 1 bypass_search_access on the second many2one
        patch_bypass_search_access(partner_obj, 'state_id', False)
        patch_bypass_search_access(state_obj, 'country_id', True)
        partners = self._search(partner_obj, [('state_id.country_id.code', 'like', name_test)])
        self.assertLessEqual(p_a + p_b + p_aa + p_ab + p_ba, partners,
            "bypass_search_access on for country_id: ('state_id.country_id.code', 'like', '..') incorrect result")

        # Do: many2one with 2 bypass_search_access
        patch_bypass_search_access(partner_obj, 'state_id', True)
        patch_bypass_search_access(state_obj, 'country_id', True)
        partners = self._search(partner_obj, [('state_id.country_id.code', 'like', name_test)])
        self.assertLessEqual(p_a + p_b + p_aa + p_ab + p_ba, partners,
            "bypass_search_access on: ('state_id.country_id.code', 'like', '..') incorrect result")

        # --------------------------------------------------
        # Test: many2one security
        # --------------------------------------------------

        # Do: many2one check read access read on comodel record if
        # bypass_search_access is set during create/write
        internal_user = new_test_user(self.env, 'internal')

        self.env['ir.access'].create({
            'name': 'test_state_access',
            'model_id': self.env['ir.model']._get('test_orm.domain_expression.country.state').id,
            'group_id': self.env.ref('base.group_user').id,
            'operation': 'crud',
        })
        country_access = self.env['ir.access'].search([
            ('model_id.model', '=', 'test_orm.domain_expression.country'),
        ])
        country_access.write({'operation': 'c'})

        patch_bypass_search_access(state_obj, 'country_id', False)
        # internal_user has create access right
        state = state_obj.with_user(internal_user).create({
            'name': 'without bypass',
            'code': 'AAA',
            'country_id': country_us.id,
        })
        # internal_user has write access right
        state.with_user(internal_user).write({'country_id': country_us.id})

        patch_bypass_search_access(state_obj, 'country_id', True)
        # prevent linking to a record that internal_user does not have
        # read access right
        with self.assertRaises(AccessError):
            state_obj.with_user(internal_user).create({
                'name': 'with bypass',
                'code': 'BBB',
                'country_id': country_us.id,
            })
        with self.assertRaises(AccessError):
            state.with_user(internal_user).write({'country_id': country_us.id})

        # --------------------------------------------------
        # Test: domain attribute on one2many fields
        # --------------------------------------------------
        patch_bypass_search_access(partner_obj, 'child_ids', True)
        patch_bypass_search_access(partner_obj, 'bank_ids', True)
        patch_domain(partner_obj, 'child_ids', lambda self: ['!', ('name', '=', self._name)])
        patch_domain(partner_obj, 'bank_ids', [('sanitized_account_number', 'like', '2')])

        # Do: 2 cascaded one2many with bypass_search_access, test final leaf is an id
        partners = self._search(partner_obj, ['&', (1, '=', 1), ('child_ids.bank_ids.id', 'in', [b_aa.id, b_ba.id])])
        self.assertLessEqual(p_a, partners,
            "bypass_search_access on one2many with domains incorrect result")
        self.assertFalse((p_ab + p_ba) & partners,
            "bypass_search_access on one2many with domains incorrect result")

        patch_domain(partner_obj, 'child_ids', lambda self: [('name', '=', '__%s' % self._name)])
        partners = self._search(partner_obj, ['&', (1, '=', 1), ('child_ids.bank_ids.id', 'in', [b_aa.id, b_ba.id])])
        self.assertFalse(partners,
            "bypass_search_access on one2many with domains incorrect result")

        # ----------------------------------------
        # Test: domain attribute on many2many fields
        # ----------------------------------------

        patch_domain(partner_obj, 'category_id', lambda self: [('name', '!=', 'bar')])
        self.assertIn(p_a, self._search(partner_obj, [('category_id.name', '=', 'foo')]))
        patch_bypass_search_access(partner_obj, 'category_id', True)
        self.assertIn(p_a, self._search(partner_obj, [('category_id.name', '=', 'foo')]))

        # ----------------------------------------
        # Test: result-based tests
        # ----------------------------------------

        patch_bypass_search_access(partner_obj, 'category_id', False)
        patch_bypass_search_access(partner_obj, 'bank_ids', False)
        patch_bypass_search_access(partner_obj, 'child_ids', False)
        patch_bypass_search_access(partner_obj, 'state_id', False)
        patch_bypass_search_access(partner_obj, 'parent_id', False)
        patch_bypass_search_access(state_obj, 'country_id', False)
        patch_domain(partner_obj, 'child_ids', [])
        patch_domain(partner_obj, 'bank_ids', [])

        # Do: ('child_ids.state_id.country_id.code', 'like', '..') without bypass_search_access
        partners = self._search(partner_obj, [('child_ids.state_id.country_id.code', 'like', name_test)])
        self.assertLessEqual(p_a + p_b, partners,
            "bypass_search_access off: ('child_ids.state_id.country_id.code', 'like', '..') incorrect result")

        # Do: ('child_ids.state_id.country_id.code', 'like', '..') with bypass_search_access
        patch_bypass_search_access(partner_obj, 'child_ids', True)
        patch_bypass_search_access(partner_obj, 'state_id', True)
        patch_bypass_search_access(state_obj, 'country_id', True)
        partners = self._search(partner_obj, [('child_ids.state_id.country_id.code', 'like', name_test)])
        self.assertLessEqual(p_a + p_b, partners,
            "bypass_search_access on: ('child_ids.state_id.country_id.code', 'like', '..') incorrect result")

    def test_nullfields(self):
        Partner = self.env['test_orm.partner']
        obj1 = Partner.create({'name': 'c0'})
        obj2 = Partner.create({'name': 'c1', 'website': 'Ljósálfaheimr'})
        obj3 = Partner.create({'name': 'c2', 'website': 'York'})
        obj4 = Partner.create({'name': 'c3', 'website': 'Springfield'})

        self.assertEqual(
            Partner.search([
                ('id', 'in', (obj1 | obj2 | obj3 | obj4).ids),
                ('website', '!=', 'York'),
            ]),
            (obj1 | obj2 | obj4),
            "Should have returned all partners whose website is not York",
        )

        self.assertEqual(
            Partner.search([
                ('id', 'in', (obj1 | obj2 | obj3 | obj4).ids),
                ('website', 'not ilike', 'field'),
            ]),
            (obj1 | obj2 | obj3),
            "Should have returned all partners whose website doesn't contain field",
        )


@tagged('at_install', '-post_install')
class TestQueries(TransactionCase):

    def test_logic(self):
        Model = self.env['test_orm.partner']
        domain = [
            '&', ('name', 'like', 'foo'),
                 '|', ('country_id', '=', 1), '!', ('email', '=', 'john@example.com'),
        ]
        Model.search(domain)

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE (
                "test_orm_partner"."active" IS TRUE
                AND "test_orm_partner"."name" LIKE %s
                AND (
                    "test_orm_partner"."country_id" IN %s OR (
                        "test_orm_partner"."email" NOT IN %s OR
                        "test_orm_partner"."email" IS NULL
                    )
                )
            )
            ORDER BY ...
        ''']):
            Model.search(domain)

    def test_order(self):
        self.patch(self.registry['test_orm.partner'], "_order", 'name ASC, id DESC')

        Model = self.env['test_orm.partner']
        domain = [('name', 'like', 'foo')]
        Model.search(domain)

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE ...
            ORDER BY "test_orm_partner"."name" ASC, "test_orm_partner"."id" DESC
        ''']):
            Model.search(domain)

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE ...
            ORDER BY "test_orm_partner"."id"
        ''']):
            Model.search(domain, order='id')

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE ...
            ORDER BY "test_orm_partner"."business_id"
        ''']):
            Model.search(domain, order='business_id.id')

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE ...
            ORDER BY "test_orm_partner"."business_id" DESC
        ''']):
            Model.search(domain, order='business_id.id DESC')

        with self.assertRaises(ValueError):
            Model.search(domain, order='business_id.name')

    def test_count(self):
        Model = self.env['test_orm.partner']
        Model.search([('name', 'like', 'foo')])

        with self.assertQueries(['''
            SELECT COUNT(*)
            FROM "test_orm_partner"
            WHERE ("test_orm_partner"."active" IS TRUE AND "test_orm_partner"."name" LIKE %s)
        ''']):
            Model.search_count([('name', 'like', 'foo')])

    def test_count_limit(self):
        Model = self.env['test_orm.partner']
        Model.search([('name', 'like', 'foo')])

        with self.assertQueries(['''
            SELECT COUNT(*) FROM (
                SELECT FROM "test_orm_partner"
                WHERE ("test_orm_partner"."active" IS TRUE AND "test_orm_partner"."name" LIKE %s)
                LIMIT 1
            ) t
        ''']):
            Model.search_count([('name', 'like', 'foo')], limit=1)

    def test_translated_field(self):
        self.env['res.lang']._activate_lang('fr_FR')
        Model = self.env['test_orm.domain_expression.country'].with_context(lang='fr_FR')
        Model.search([('name', 'ilike', 'foo')])

        with self.assertQueries(['''
            SELECT "test_orm_domain_expression_country"."id"
            FROM "test_orm_domain_expression_country"
            WHERE COALESCE("test_orm_domain_expression_country"."name"->>%s, "test_orm_domain_expression_country"."name"->>%s) LIKE %s
            ORDER BY COALESCE("test_orm_domain_expression_country"."name"->>%s, "test_orm_domain_expression_country"."name"->>%s), "test_orm_domain_expression_country"."id"
        ''']):
            Model.search([('name', 'like', 'foo')])

        with self.assertQueries(['''
            SELECT COUNT(*)
            FROM "test_orm_domain_expression_country"
            WHERE "test_orm_domain_expression_country"."id" IN %s
        ''']):
            Model.search_count([('id', '=', 1)])

    @mute_logger('odoo.models.unlink')
    def test_access_rules(self):
        Model = self.env['test_orm.domain_expression.users'].with_user(self.env.ref('base.user_admin'))
        self.env['ir.access'].search([]).unlink()
        self.env['ir.access'].create([{
            'name': 'users rule',
            'model_id': self.env['ir.model']._get('test_orm.domain_expression.users').id,
            'group_id': self.env.ref('base.group_user').id,
            'operation': 'crud',
            'domain': str([('id', '=', 1)]),
        }, {
            'name': 'partners rule',
            'model_id': self.env['ir.model']._get('test_orm.domain_expression.partner').id,
            'group_id': self.env.ref('base.group_user').id,
            'operation': 'crud',
            'domain': str([('id', '=', 1)]),
        }])

        # Warm-up
        Model.search([])

        with self.assertQueries(['''
            SELECT "test_orm_domain_expression_users"."id"
            FROM "test_orm_domain_expression_users"
            JOIN "test_orm_domain_expression_partner" AS "test_orm_domain_expression_users__partner_id" ON
                ("test_orm_domain_expression_users"."partner_id" = "test_orm_domain_expression_users__partner_id"."id")
            WHERE "test_orm_domain_expression_users__partner_id"."active" IS TRUE
            AND ("test_orm_domain_expression_users"."id" IN %s AND "test_orm_domain_expression_users"."partner_id" IN %s)
            ORDER BY ...
        ''']):
            Model.search([])

    @mute_logger('odoo.models.unlink')
    def test_access_rules_active_test(self):
        PartnerCateg = self.env['test_orm.partner.category']

        model_id = self.env['ir.model']._get('test_orm.partner.category').id
        self.env['ir.access'].search([('model_id', '=', model_id)]).unlink()
        self.env['ir.access'].create([{
            'name': 'categ access',
            'model_id': model_id,
            'group_id': self.env.ref('base.group_user').id,
            'operation': 'crud',
        }, {
            'name': 'categ childs rule',
            'model_id': model_id,
            'domain': str([('child_ids', 'not any', [('name', 'ilike', 'private')])]),
            'operation': 'crud',
        }, {
            'name': 'categ rule',
            'model_id': model_id,
            'domain': str([('parent_id.name', 'ilike', 'public')]),
            'operation': 'crud',
        }])

        pub_active, pub_inactive, pri_active, pri_inactive = PartnerCateg.create([
            {'name': 'public active', 'active': True},
            {'name': 'public inactive', 'active': False},
            {'name': 'private active', 'active': True},
            {'name': 'private inactive', 'active': False},
        ])

        accessible_records = PartnerCateg.create([
            {'name': 'a1', 'parent_id': pub_active.id},
            {'name': 'a2', 'parent_id': pub_inactive.id},
            {'name': 'a3', 'parent_id': pub_active.id, 'child_ids': [Command.create({'name': 'not PRI'})]},
        ])
        inaccessible_records = PartnerCateg.create([
            {'name': 'ua1'},  # No public parent
            {'name': 'ua2', 'parent_id': pri_active.id},
            {'name': 'ua3', 'parent_id': pub_active.id, 'child_ids': [Command.link(pri_active.id)]},
            {'name': 'ua4', 'parent_id': pub_active.id, 'child_ids': [Command.link(pri_inactive.id)]},
        ])
        records = accessible_records + inaccessible_records
        domain = [('id', 'in', records.ids)]

        PartnerCateg = PartnerCateg.with_user(self.env.ref('base.user_admin'))
        PartnerCateg.search(domain)  # warmup

        with self.assertQueries(['''
            SELECT "test_orm_partner_category"."id"
            FROM "test_orm_partner_category"
            LEFT JOIN "test_orm_partner_category" AS "test_orm_partner_category__parent_id" ON (
                "test_orm_partner_category"."parent_id" = "test_orm_partner_category__parent_id"."id")
            WHERE ("test_orm_partner_category"."active" IS TRUE AND "test_orm_partner_category"."id" IN %s)
                AND (NOT EXISTS(
                        SELECT FROM (
                            SELECT "test_orm_partner_category"."parent_id" AS __inverse
                            FROM "test_orm_partner_category"
                            WHERE
                                (
                                    "test_orm_partner_category"."name" ->> %s ILIKE %s
                                    AND "test_orm_partner_category"."parent_id" IS NOT NULL
                                )
                        ) AS __sub
                        WHERE __inverse = "test_orm_partner_category"."id"
                    )
                    AND (
                        "test_orm_partner_category"."parent_id" IS NOT NULL
                        AND "test_orm_partner_category__parent_id"."id" IS NOT NULL
                        AND "test_orm_partner_category__parent_id"."name" ->> %s ILIKE %s
                    )
                )
            ORDER BY ...
        ''']):
            records_search = PartnerCateg.search(domain)

        self.assertEqual(records_search, accessible_records)
        self.assertEqual(
            records.with_user(self.env.ref('base.user_admin'))._filtered_access('read'),
            accessible_records,
        )

    def test_access_rules_active_test_neg(self):
        Model = self.env['test_orm.partner'].with_user(self.env.ref('base.user_admin'))
        self.env['ir.access'].search([]).unlink()
        self.env['ir.access'].create([{
            'name': 'partner access',
            'model_id': self.env['ir.model']._get('test_orm.partner').id,
            'group_id': self.env.ref('base.group_user').id,
            'operation': 'crud',
        }, {
            'name': 'partner users rule',
            'model_id': self.env['ir.model']._get('test_orm.partner').id,
            'domain': str(['!', ('user_ids.name', 'not like', '%@%')]),
            'operation': 'crud',
        }, {
            'name': 'partners rule',
            'model_id': self.env['ir.model']._get('test_orm.partner').id,
            'domain': str(['!', ('write_uid.login', '!=', 'John')]),
            'operation': 'crud',
        }])
        Model.search([])

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            LEFT JOIN "res_users" AS "test_orm_partner__write_uid"
            ON ("test_orm_partner"."write_uid" = "test_orm_partner__write_uid"."id")
            WHERE "test_orm_partner"."active" IS TRUE AND (
            NOT EXISTS(SELECT FROM (
                SELECT "test_orm_users"."partner_id" AS __inverse
                FROM "test_orm_users"
                WHERE "test_orm_users"."name" NOT LIKE %s
            ) AS __sub WHERE __inverse = "test_orm_partner"."id")
            AND ("test_orm_partner"."write_uid" IS NULL OR "test_orm_partner__write_uid"."login" IN %s)
            )
            ORDER BY ...
        ''']):
            Model.search([])

    def test_rec_names_search(self):
        Model = self.env['ir.model']

        # search on both 'name' and 'model'
        self.assertEqual(Model._rec_names_search, ('name', 'model'))

        with self.assertQueries(['''
            SELECT "ir_model"."id", "ir_model"."name"->>%s
            FROM "ir_model"
            WHERE (
                "ir_model"."model" ILIKE %s
                OR "ir_model"."name"->>%s ILIKE %s
            )
            ORDER BY "ir_model"."model"
            LIMIT 100
        ''']):
            Model.name_search('foo')

        with self.assertQueries(['''
            SELECT "ir_model"."id", "ir_model"."name"->>%s
            FROM "ir_model"
            WHERE (
                "ir_model"."model" NOT ILIKE %s
                AND "ir_model"."name"->>%s NOT ILIKE %s
            )
            ORDER BY "ir_model"."model"
            LIMIT 100
        ''']):
            Model.name_search('foo', operator='not ilike')


@tagged('at_install', '-post_install')
class TestMany2one(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.User = cls.env['test_orm.domain_expression.users'].with_context(active_test=False)
        cls.Partner = cls.env['test_orm.partner'].with_context(active_test=False)
        cls.partner = cls.env['test_orm.partner'].create([{'name': 'foo'}])
        cls.business = cls.env['test_orm.business'].create([{'partner_id': cls.partner.id}])

    def test_inherited(self):
        with self.assertQueries(['''
            SELECT "test_orm_domain_expression_users"."id"
            FROM "test_orm_domain_expression_users"
            JOIN "test_orm_domain_expression_partner" AS "test_orm_domain_expression_users__partner_id" ON
                ("test_orm_domain_expression_users"."partner_id" = "test_orm_domain_expression_users__partner_id"."id")
            WHERE "test_orm_domain_expression_users__partner_id"."email" LIKE %s
            ORDER BY ...
        ''']):
            self.User.search([('email', 'like', 'foo')])

        # the field supporting the inheritance should be bypass_search_access, too
        with self.assertQueries(['''
            SELECT "test_orm_domain_expression_users"."id"
            FROM "test_orm_domain_expression_users"
            JOIN "test_orm_domain_expression_partner" AS "test_orm_domain_expression_users__partner_id" ON
                ("test_orm_domain_expression_users"."partner_id" = "test_orm_domain_expression_users__partner_id"."id")
            WHERE "test_orm_domain_expression_users__partner_id"."email" LIKE %s
            ORDER BY ...
        ''']):
            self.User.search([('partner_id.email', 'like', 'foo')])

    def test_regular(self):
        self.Partner.search([('business_id.partner_id.name', 'like', self.business.name)])
        self.Partner.search([('country_id.code', 'like', 'BE')])

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE "test_orm_partner"."business_id" IN %s
            ORDER BY ...
        ''']):
            self.Partner.search([('business_id', '=', self.business.id)])

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            LEFT JOIN "test_orm_business" AS "test_orm_partner__business_id"
            ON ("test_orm_partner"."business_id" = "test_orm_partner__business_id"."id")
            WHERE ("test_orm_partner"."business_id" IS NOT NULL
                AND "test_orm_partner__business_id"."id" IS NOT NULL
                AND "test_orm_partner__business_id"."name" LIKE %s)
            ORDER BY ...
        ''']):
            self.Partner.search([('business_id.name', 'like', self.business.name)])

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            LEFT JOIN "test_orm_business" AS "test_orm_partner__business_id"
            ON ("test_orm_partner"."business_id" = "test_orm_partner__business_id"."id")
            LEFT JOIN "test_orm_partner" AS "test_orm_partner__business_id__partner_id"
            ON ("test_orm_partner__business_id"."partner_id" = "test_orm_partner__business_id__partner_id"."id")
            WHERE ("test_orm_partner"."business_id" IS NOT NULL
                AND "test_orm_partner__business_id"."id" IS NOT NULL
                AND ("test_orm_partner__business_id__partner_id"."id" IS NOT NULL
                    AND "test_orm_partner__business_id__partner_id"."name" LIKE %s))
            ORDER BY ...
        ''']):
            self.Partner.search([('business_id.partner_id.name', 'like', self.business.name)])

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            LEFT JOIN "test_orm_business" AS "test_orm_partner__business_id"
            ON ("test_orm_partner"."business_id" = "test_orm_partner__business_id"."id")
            LEFT JOIN "test_orm_country" AS "test_orm_partner__country_id"
            ON ("test_orm_partner"."country_id" = "test_orm_partner__country_id"."id")
            WHERE (
                ("test_orm_partner"."business_id" IS NOT NULL
                    AND "test_orm_partner__business_id"."id" IS NOT NULL
                    AND "test_orm_partner__business_id"."name" LIKE %s)
                OR ("test_orm_partner"."country_id" IS NOT NULL
                    AND "test_orm_partner__country_id"."id" IS NOT NULL
                    AND "test_orm_partner__country_id"."code" LIKE %s)
            )
            ORDER BY ...
        ''']):
            self.Partner.search([
                '|',
                ('business_id.name', 'like', self.business.name),
                ('country_id.code', 'like', 'BE'),
            ])

    def test_complement_regular(self):
        self.Partner.search(['!', ('business_id.name', 'like', self.business.name)])
        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE NOT EXISTS (SELECT 1 FROM (SELECT "test_orm_business"."id"
                FROM "test_orm_business"
                WHERE "test_orm_business"."name" LIKE %s
                ) AS "test_orm_partner__business_id__exists"
                WHERE "test_orm_partner__business_id__exists"."id" = "test_orm_partner"."business_id"
            )
            ORDER BY ...
        ''']):
            self.Partner.search(['!', ('business_id.name', 'like', self.business.name)])

    def test_explicit_subquery(self):
        self.Partner.search([('business_id.name', 'like', self.business.name)])

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE "test_orm_partner"."business_id" IN (
                SELECT "test_orm_business"."id"
                FROM "test_orm_business"
                WHERE ("test_orm_business"."active" IS TRUE AND "test_orm_business"."name" LIKE %s)
            )
            ORDER BY ...
        ''']):
            business_ids = self.business._search([('name', 'like', self.business.name)], order='id')
            self.Partner.search([('business_id', 'in', business_ids)])

        # special case, with a LIMIT to make ORDER BY necessary
        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE "test_orm_partner"."business_id" IN (
                SELECT "test_orm_business"."id"
                FROM "test_orm_business"
                WHERE ("test_orm_business"."active" IS TRUE AND "test_orm_business"."name" LIKE %s)
                ORDER BY ...
                LIMIT 1
            )
            ORDER BY ...
        ''']):
            business_ids = self.business._search([('name', 'like', self.business.name)], order='id', limit=1)
            self.Partner.search([('business_id', 'in', business_ids)])

        # special case, when the query has been "forced"
        with self.assertQueries(['''
            SELECT "test_orm_business"."id"
            FROM "test_orm_business"
            WHERE ("test_orm_business"."active" IS TRUE AND "test_orm_business"."name" LIKE %s)
            ORDER BY ...
        ''', '''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE "test_orm_partner"."business_id" IN %s
            ORDER BY ...
        ''']):
            business_ids = self.business._search([('name', 'like', self.business.name)], order='id')
            business_ids = tuple(business_ids)
            self.Partner.search([('business_id', 'in', business_ids)])

        # special case, when the query has been build from a record
        with self.assertQueries(['''
            SELECT "test_orm_business"."id"
            FROM "test_orm_business"
            WHERE ("test_orm_business"."active" IS TRUE AND "test_orm_business"."name" LIKE %s)
            ORDER BY ...
        ''', '''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE "test_orm_partner"."business_id" IN %s
            ORDER BY ...
        ''']):
            companies = self.business.search([('name', 'like', self.business.name)], order='id')
            business_ids = companies._as_query(ordered=False)
            self.Partner.search([('business_id', 'in', business_ids)])

        # special case, when the query has been transformed to SQL
        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE "test_orm_partner"."business_id" IN ((
                SELECT "test_orm_business"."id"
                FROM "test_orm_business"
                WHERE ("test_orm_business"."active" IS TRUE AND "test_orm_business"."name" LIKE %s)
            ))
            ORDER BY ...
        ''']):
            business_ids = self.business._search([('name', 'like', self.business.name)], order='id')
            self.Partner.search([('business_id', 'in', business_ids.subselect())])

    def test_bypass_search_access(self):
        # bypass_search_access on the first many2one
        self.patch(self.Partner._fields['business_id'], 'bypass_search_access', True)
        self.patch(self.business._fields['partner_id'], 'bypass_search_access', False)
        self.Partner.search([('business_id.partner_id.name', 'like', self.business.name)])

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            LEFT JOIN "test_orm_business" AS "test_orm_partner__business_id" ON
                ("test_orm_partner"."business_id" = "test_orm_partner__business_id"."id")
            WHERE ("test_orm_partner"."business_id" IS NOT NULL
                AND "test_orm_partner__business_id"."id" IS NOT NULL
                AND "test_orm_partner__business_id"."name" LIKE %s)
            ORDER BY ...
        ''']):
            self.Partner.search([('business_id.name', 'like', self.business.name)])

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            LEFT JOIN "test_orm_business" AS "test_orm_partner__business_id" ON
                ("test_orm_partner"."business_id" = "test_orm_partner__business_id"."id")
            LEFT JOIN "test_orm_partner" AS "test_orm_partner__business_id__partner_id" ON
                ("test_orm_partner__business_id"."partner_id" = "test_orm_partner__business_id__partner_id"."id")
            WHERE ("test_orm_partner"."business_id" IS NOT NULL
                AND "test_orm_partner__business_id"."id" IS NOT NULL
                AND ("test_orm_partner__business_id__partner_id"."id" IS NOT NULL
                    AND "test_orm_partner__business_id__partner_id"."name" LIKE %s))
            ORDER BY ...
        ''']):
            self.Partner.search([('business_id.partner_id.name', 'like', self.business.name)])

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            LEFT JOIN "test_orm_business" AS "test_orm_partner__business_id" ON
                ("test_orm_partner"."business_id" = "test_orm_partner__business_id"."id")
            WHERE ("test_orm_partner"."business_id" IS NOT NULL
                AND "test_orm_partner__business_id"."id" IS NOT NULL
                AND "test_orm_partner__business_id"."parent_id" IS NULL)
            ORDER BY ...
        ''']):
            self.Partner.search([('business_id.parent_id', '=', False)])

        # bypass_search_access on the second many2one
        self.patch(self.Partner._fields['business_id'], 'bypass_search_access', False)
        self.patch(self.business._fields['partner_id'], 'bypass_search_access', True)
        self.Partner.search([('business_id.partner_id.name', 'like', self.business.name)])

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            LEFT JOIN "test_orm_business" AS "test_orm_partner__business_id" ON
                ("test_orm_partner"."business_id" = "test_orm_partner__business_id"."id")
            LEFT JOIN "test_orm_partner" AS "test_orm_partner__business_id__partner_id" ON
                ("test_orm_partner__business_id"."partner_id" = "test_orm_partner__business_id__partner_id"."id")
            WHERE ("test_orm_partner"."business_id" IS NOT NULL
                AND "test_orm_partner__business_id"."id" IS NOT NULL
                AND ("test_orm_partner__business_id__partner_id"."id" IS NOT NULL
                    AND "test_orm_partner__business_id__partner_id"."name" LIKE %s))
            ORDER BY ...
        ''']):
            self.Partner.search([('business_id.partner_id.name', 'like', self.business.name)])

        # bypass_search_access on both many2one
        self.patch(self.Partner._fields['business_id'], 'bypass_search_access', True)
        self.patch(self.business._fields['partner_id'], 'bypass_search_access', True)
        self.Partner.search([('business_id.partner_id.name', 'like', self.business.name)])

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            LEFT JOIN "test_orm_business" AS "test_orm_partner__business_id" ON
                ("test_orm_partner"."business_id" = "test_orm_partner__business_id"."id")
            LEFT JOIN "test_orm_partner" AS "test_orm_partner__business_id__partner_id" ON
                ("test_orm_partner__business_id"."partner_id" = "test_orm_partner__business_id__partner_id"."id")
            WHERE ("test_orm_partner"."business_id" IS NOT NULL
                AND "test_orm_partner__business_id"."id" IS NOT NULL
                AND ("test_orm_partner__business_id__partner_id"."id" IS NOT NULL
                    AND "test_orm_partner__business_id__partner_id"."name" LIKE %s))
            ORDER BY ...
        ''']):
            self.Partner.search([('business_id.partner_id.name', 'like', self.business.name)])

        # union with two bypass_search_access
        self.patch(self.Partner._fields['business_id'], 'bypass_search_access', True)
        self.patch(self.Partner._fields['country_id'], 'bypass_search_access', True)
        self.Partner.search([
            '|',
            ('business_id.name', 'like', self.business.name),
            ('country_id.code', 'like', 'BE'),
        ])

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            LEFT JOIN "test_orm_business" AS "test_orm_partner__business_id" ON
                ("test_orm_partner"."business_id" = "test_orm_partner__business_id"."id")
            LEFT JOIN "test_orm_country" AS "test_orm_partner__country_id" ON
                ("test_orm_partner"."country_id" = "test_orm_partner__country_id"."id")
            WHERE (
                ("test_orm_partner"."business_id" IS NOT NULL
                    AND "test_orm_partner__business_id"."id" IS NOT NULL
                    AND "test_orm_partner__business_id"."name" LIKE %s)
                OR ("test_orm_partner"."country_id" IS NOT NULL
                    AND "test_orm_partner__country_id"."id" IS NOT NULL
                    AND "test_orm_partner__country_id"."code" LIKE %s)
            )
            ORDER BY ...
        ''']):
            self.Partner.search([
                '|',
                ('business_id.name', 'like', self.business.name),
                ('country_id.code', 'like', 'BE'),
            ])

    def test_name_search(self):
        self.Partner.search([('business_id', 'like', self.business.name)])

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            LEFT JOIN "test_orm_business" AS "test_orm_partner__business_id"
            ON ("test_orm_partner"."business_id" = "test_orm_partner__business_id"."id")
            WHERE ("test_orm_partner"."business_id" IS NOT NULL
                AND "test_orm_partner__business_id"."id" IS NOT NULL
                AND "test_orm_partner__business_id"."name" LIKE %s)
            ORDER BY ...
        ''']):
            self.Partner.search([('business_id', 'like', self.business.name)])

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE NOT EXISTS (SELECT 1 FROM (SELECT "test_orm_business"."id"
                FROM "test_orm_business"
                WHERE "test_orm_business"."name" LIKE %s
                ) AS "test_orm_partner__business_id__exists"
                WHERE "test_orm_partner__business_id__exists"."id" = "test_orm_partner"."business_id"
            )
            ORDER BY ...
        ''']):
            self.Partner.search([('business_id', 'not like', "blablabla")])

    def test_name_search_undefined(self):
        """Check that if the _rec_name is not defined, we do not restrict anything.

        This way the model continues to work in the web interface inside many2one fields.
        """
        PartnerClass = self.env.registry['test_orm.partner']
        with (
            patch.object(PartnerClass, '_rec_name', ''),
            patch.object(PartnerClass, '_rec_names_search', []),
            mute_logger('odoo.models'),
        ):
            self.assertGreater(len(self.Partner.name_search()), 0)
            self.assertGreater(len(self.Partner.name_search('test')), 0)


@tagged('at_install', '-post_install')
class TestOne2many(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Partner = cls.env['test_orm.domain_expression.partner'].with_context(active_test=False)
        cls.partner = cls.Partner.create({
            'name': 'Foo',
            'bank_ids': [
                Command.create({'account_number': '123'}),
                Command.create({'account_number': '456'}),
                Command.create({'account_number': '789'}),
            ],
        })

    def test_regular(self):
        # Warm-up
        self.Partner.search([('bank_ids', 'in', self.partner.bank_ids.ids)])
        self.Partner.search([('bank_ids.sanitized_account_number', 'like', '12')])
        self.Partner.search([('child_ids.bank_ids.sanitized_account_number', 'like', '12')])

        with self.assertQueries(['''
            SELECT "test_orm_domain_expression_partner"."id"
            FROM "test_orm_domain_expression_partner"
            WHERE EXISTS (SELECT FROM (
                SELECT "test_orm_domain_expression_partner_bank"."partner_id" AS __inverse
                FROM "test_orm_domain_expression_partner_bank"
                WHERE "test_orm_domain_expression_partner_bank"."id" IN %s
            ) AS __sub WHERE __inverse = "test_orm_domain_expression_partner"."id")
            ORDER BY ...
        ''']):
            self.Partner.search([('bank_ids', 'in', self.partner.bank_ids.ids)])

        with self.assertQueries(['''
            SELECT "test_orm_domain_expression_partner"."id"
            FROM "test_orm_domain_expression_partner"
            WHERE EXISTS (SELECT FROM (
                SELECT "test_orm_domain_expression_partner_bank"."partner_id" AS __inverse
                FROM "test_orm_domain_expression_partner_bank"
                WHERE "test_orm_domain_expression_partner_bank"."sanitized_account_number" LIKE %s
            ) AS __sub WHERE __inverse = "test_orm_domain_expression_partner"."id")
            ORDER BY ...
        ''']):
            self.Partner.search([('bank_ids.sanitized_account_number', 'like', '12')])

        with self.assertQueries(['''
            SELECT "test_orm_domain_expression_partner"."id"
            FROM "test_orm_domain_expression_partner"
            WHERE EXISTS (SELECT FROM (
                SELECT "test_orm_domain_expression_partner"."parent_id" AS __inverse
                FROM "test_orm_domain_expression_partner"
                WHERE (
                    "test_orm_domain_expression_partner"."active" IS TRUE
                    AND EXISTS (SELECT FROM (
                        SELECT "test_orm_domain_expression_partner_bank"."partner_id" AS __inverse
                        FROM "test_orm_domain_expression_partner_bank"
                        WHERE "test_orm_domain_expression_partner_bank"."sanitized_account_number" LIKE %s
                    ) AS __sub WHERE __inverse = "test_orm_domain_expression_partner"."id")
                    AND "test_orm_domain_expression_partner"."parent_id" IS NOT NULL
                )
            ) AS __sub WHERE __inverse = "test_orm_domain_expression_partner"."id")
            ORDER BY ...
        ''']):
            self.Partner.search([('child_ids.bank_ids.sanitized_account_number', 'like', '12')])

    def test_bypass_search_access(self):
        self.patch(self.Partner._fields['bank_ids'], 'bypass_search_access', True)
        self.patch(self.Partner._fields['child_ids'], 'bypass_search_access', True)

        # Warm-up
        self.Partner.search([('bank_ids', 'in', self.partner.bank_ids.ids)])
        self.Partner.search([('bank_ids.sanitized_account_number', 'like', '12')])
        self.Partner.search([('child_ids.bank_ids.sanitized_account_number', 'like', '12')])

        with self.assertQueries(['''
            SELECT "test_orm_domain_expression_partner"."id"
            FROM "test_orm_domain_expression_partner"
            WHERE EXISTS (SELECT FROM (
                SELECT "test_orm_domain_expression_partner_bank"."partner_id" AS __inverse
                FROM "test_orm_domain_expression_partner_bank"
                WHERE "test_orm_domain_expression_partner_bank"."id" IN %s
            ) AS __sub WHERE __inverse = "test_orm_domain_expression_partner"."id")
            ORDER BY ...
        ''']):
            self.Partner.search([('bank_ids', 'in', self.partner.bank_ids.ids)])

        with self.assertQueries(['''
            SELECT "test_orm_domain_expression_partner"."id"
            FROM "test_orm_domain_expression_partner"
            WHERE EXISTS (SELECT FROM (
                SELECT "test_orm_domain_expression_partner_bank"."partner_id" AS __inverse
                FROM "test_orm_domain_expression_partner_bank"
                WHERE "test_orm_domain_expression_partner_bank"."sanitized_account_number" LIKE %s
            ) AS __sub WHERE __inverse = "test_orm_domain_expression_partner"."id")
            ORDER BY ...
        ''']):
            self.Partner.search([('bank_ids.sanitized_account_number', 'like', '12')])

        with self.assertQueries(['''
            SELECT "test_orm_domain_expression_partner"."id"
            FROM "test_orm_domain_expression_partner"
            WHERE (EXISTS (SELECT FROM (
                SELECT "test_orm_domain_expression_partner_bank"."partner_id" AS __inverse
                FROM "test_orm_domain_expression_partner_bank"
                WHERE "test_orm_domain_expression_partner_bank"."sanitized_account_number" LIKE %s
            ) AS __sub WHERE __inverse = "test_orm_domain_expression_partner"."id")
            AND EXISTS (SELECT FROM (
                SELECT "test_orm_domain_expression_partner_bank"."partner_id" AS __inverse
                FROM "test_orm_domain_expression_partner_bank"
                WHERE "test_orm_domain_expression_partner_bank"."sanitized_account_number" LIKE %s
            ) AS __sub WHERE __inverse = "test_orm_domain_expression_partner"."id"))
            ORDER BY ...
        ''']):
            self.Partner.search([
                ('bank_ids.sanitized_account_number', 'like', '12'),
                ('bank_ids.sanitized_account_number', 'like', '45'),
            ])

        with self.assertQueries(['''
            SELECT "test_orm_domain_expression_partner"."id"
            FROM "test_orm_domain_expression_partner"
            WHERE EXISTS (SELECT FROM (
                SELECT "test_orm_domain_expression_partner"."parent_id" AS __inverse
                FROM "test_orm_domain_expression_partner"
                WHERE (
                    "test_orm_domain_expression_partner"."active" IS TRUE
                    AND EXISTS (SELECT FROM (
                        SELECT "test_orm_domain_expression_partner_bank"."partner_id" AS __inverse
                        FROM "test_orm_domain_expression_partner_bank"
                        WHERE "test_orm_domain_expression_partner_bank"."sanitized_account_number" LIKE %s
                    ) AS __sub WHERE __inverse = "test_orm_domain_expression_partner"."id")
                    AND "test_orm_domain_expression_partner"."parent_id" IS NOT NULL
                )
            ) AS __sub WHERE __inverse = "test_orm_domain_expression_partner"."id")
            ORDER BY ...
        ''']):
            self.Partner.search([('child_ids.bank_ids.sanitized_account_number', 'like', '12')])

        # check domains on one2many fields
        self.patch(self.Partner._fields['bank_ids'], 'domain', [('sanitized_account_number', 'like', '2')])
        self.patch(self.Partner._fields['child_ids'], 'domain', lambda self: ['!', ('name', '=', self._name)])

        with self.assertQueries(['''
            SELECT "test_orm_domain_expression_partner"."id"
            FROM "test_orm_domain_expression_partner"
            WHERE EXISTS (SELECT FROM (
                SELECT "test_orm_domain_expression_partner"."parent_id" AS __inverse
                FROM "test_orm_domain_expression_partner"
                WHERE (
                    EXISTS (SELECT FROM (
                        SELECT "test_orm_domain_expression_partner_bank"."partner_id" AS __inverse
                        FROM "test_orm_domain_expression_partner_bank"
                        WHERE (
                            "test_orm_domain_expression_partner_bank"."id" IN %s
                            AND "test_orm_domain_expression_partner_bank"."sanitized_account_number" LIKE %s
                        )
                    ) AS __sub WHERE __inverse = "test_orm_domain_expression_partner"."id")
                    AND (
                        "test_orm_domain_expression_partner"."name" NOT IN %s
                        OR "test_orm_domain_expression_partner"."name" IS NULL
                    )
                    AND "test_orm_domain_expression_partner"."parent_id" IS NOT NULL
                )
            ) AS __sub WHERE __inverse = "test_orm_domain_expression_partner"."id")
            ORDER BY ...
        ''']):
            self.Partner.search([('child_ids.bank_ids.id', 'in', self.partner.bank_ids.ids)])

    def testbypass_search_access_mixed(self):
        self.patch(self.Partner._fields['child_ids'], 'bypass_search_access', True)
        self.patch(self.Partner._fields['state_id'], 'bypass_search_access', True)
        self.patch(self.Partner.state_id._fields['country_id'], 'bypass_search_access', True)

        # Warm-up
        self.Partner.search([('child_ids.state_id.country_id.code', 'like', 'US')])

        with self.assertQueries(['''
            SELECT "test_orm_domain_expression_partner"."id"
            FROM "test_orm_domain_expression_partner"
            WHERE EXISTS (SELECT FROM (
                SELECT "test_orm_domain_expression_partner"."parent_id" AS __inverse
                FROM "test_orm_domain_expression_partner"
                LEFT JOIN "test_orm_domain_expression_country_state" AS "test_orm_domain_expression_partner__state_id"
                    ON ("test_orm_domain_expression_partner"."state_id" = "test_orm_domain_expression_partner__state_id"."id")
                LEFT JOIN "test_orm_domain_expression_country" AS "test_orm_domain_expression_partner__state_id__country_id"
                    ON ("test_orm_domain_expression_partner__state_id"."country_id" = "test_orm_domain_expression_partner__state_id__country_id"."id")
                WHERE (
                    "test_orm_domain_expression_partner"."active" IS TRUE
                    AND "test_orm_domain_expression_partner"."parent_id" IS NOT NULL
                    AND ("test_orm_domain_expression_partner"."state_id" IS NOT NULL
                        AND "test_orm_domain_expression_partner__state_id"."id" IS NOT NULL
                        AND ("test_orm_domain_expression_partner__state_id__country_id"."id" IS NOT NULL
                            AND "test_orm_domain_expression_partner__state_id__country_id"."code" LIKE %s))
                )
            ) AS __sub WHERE __inverse = "test_orm_domain_expression_partner"."id")
            ORDER BY ...
        ''']):
            self.Partner.search([('child_ids.state_id.country_id.code', 'like', 'US')])

    def test_name_search(self):
        # Warm-up
        self.Partner.search([('bank_ids', 'like', '12')])

        with self.assertQueries(['''
            SELECT "test_orm_domain_expression_partner"."id"
            FROM "test_orm_domain_expression_partner"
            WHERE EXISTS (SELECT FROM (
                SELECT "test_orm_domain_expression_partner_bank"."partner_id" AS __inverse
                FROM "test_orm_domain_expression_partner_bank"
                WHERE "test_orm_domain_expression_partner_bank"."sanitized_account_number" LIKE %s
            ) AS __sub WHERE __inverse = "test_orm_domain_expression_partner"."id")
            ORDER BY ...
        ''']):
            self.Partner.search([('bank_ids', 'like', '12')])

    def test_empty(self):
        # Warm-up
        self.Partner.search([('bank_ids', '!=', False)], order='id')
        self.Partner.search([('bank_ids', '=', False)], order='id')

        # no not_null check of "res_partner_bank"."partner_id" because the field is not null
        with self.assertQueries(['''
            SELECT "test_orm_domain_expression_partner"."id"
            FROM "test_orm_domain_expression_partner"
            WHERE EXISTS (SELECT FROM (
                SELECT "test_orm_domain_expression_partner_bank"."partner_id" AS __inverse
                FROM "test_orm_domain_expression_partner_bank"
            ) AS __sub WHERE __inverse = "test_orm_domain_expression_partner"."id")
            ORDER BY "test_orm_domain_expression_partner"."id"
        ''']):
            self.Partner.search([('bank_ids', '!=', False)], order='id')

        with self.assertQueries(['''
            SELECT "test_orm_domain_expression_partner"."id"
            FROM "test_orm_domain_expression_partner"
            WHERE NOT EXISTS (SELECT FROM (
                SELECT "test_orm_domain_expression_partner_bank"."partner_id" AS __inverse
                FROM "test_orm_domain_expression_partner_bank"
            ) AS __sub WHERE __inverse = "test_orm_domain_expression_partner"."id")
            ORDER BY "test_orm_domain_expression_partner"."id"
        ''']):
            self.Partner.search([('bank_ids', '=', False)], order='id')


@tagged('at_install', '-post_install')
class TestMany2many(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Partner = cls.env['test_orm.partner'].with_context(active_test=False)

    def test_regular(self):
        self.Partner.search([('category_id', 'in', [1, 2, 3])], order='id')
        self.Partner.search([('category_id.name', 'like', 'foo')], order='id')
        self.Partner.search([('category_id.partner_ids.name', 'like', 'foo')], order='id')

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE EXISTS (
                SELECT 1 FROM "test_orm_partner_test_orm_partner_category_rel" AS "test_orm_partner__category_id"
                WHERE "test_orm_partner__category_id"."partner_id" = "test_orm_partner"."id"
                AND "test_orm_partner__category_id"."category_id" IN %s
            )
            ORDER BY "test_orm_partner"."id"
        ''']):
            self.Partner.search([('category_id', 'in', [1, 2, 3])], order='id')

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE NOT EXISTS (
                SELECT 1 FROM "test_orm_partner_test_orm_partner_category_rel" AS "test_orm_partner__category_id"
                WHERE "test_orm_partner__category_id"."partner_id" = "test_orm_partner"."id"
                AND "test_orm_partner__category_id"."category_id" IN %s
            )
            ORDER BY "test_orm_partner"."id"
        ''']):
            self.Partner.search([('category_id', 'not in', [1, 2, 3])], order='id')

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE EXISTS (
                SELECT 1 FROM "test_orm_partner_test_orm_partner_category_rel" AS "test_orm_partner__category_id"
                WHERE "test_orm_partner__category_id"."partner_id" = "test_orm_partner"."id"
                AND "test_orm_partner__category_id"."category_id" IN (
                    SELECT "test_orm_partner_category"."id"
                    FROM "test_orm_partner_category"
                    WHERE "test_orm_partner_category"."active" is TRUE
                )
            )
            ORDER BY "test_orm_partner"."id"
        ''']):
            self.Partner.search([('category_id.active', '=', True)], order='id')

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE EXISTS (
                SELECT 1 FROM "test_orm_partner_test_orm_partner_category_rel" AS "test_orm_partner__category_id"
                WHERE "test_orm_partner__category_id"."partner_id" = "test_orm_partner"."id"
                AND "test_orm_partner__category_id"."category_id" IN (
                    SELECT "test_orm_partner_category"."id"
                    FROM "test_orm_partner_category"
                    WHERE EXISTS (
                        SELECT 1 FROM "test_orm_partner_test_orm_partner_category_rel" AS "test_orm_partner_category__partner_ids"
                        WHERE "test_orm_partner_category__partner_ids"."category_id" = "test_orm_partner_category"."id"
                        AND "test_orm_partner_category__partner_ids"."partner_id" IN (
                            SELECT "test_orm_partner"."id"
                            FROM "test_orm_partner"
                            WHERE "test_orm_partner"."name" LIKE %s
                        )
                    )
                )
            )
            ORDER BY "test_orm_partner"."id"
        ''']):
            self.Partner.search([('category_id.partner_ids.name', 'like', 'foo')], order='id')

    def test_regular_in_false(self):
        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE NOT EXISTS (
                SELECT 1 FROM "test_orm_partner_test_orm_partner_category_rel" AS "test_orm_partner__category_id"
                WHERE "test_orm_partner__category_id"."partner_id" = "test_orm_partner"."id"
            )
            ORDER BY "test_orm_partner"."id"
        ''']):
            self.Partner.search([('category_id', '=', False)], order='id')

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE ("test_orm_partner"."active" IS TRUE AND NOT EXISTS (
                SELECT 1 FROM "test_orm_partner_test_orm_partner_category_rel" AS "test_orm_partner__category_id"
                WHERE "test_orm_partner__category_id"."partner_id" = "test_orm_partner"."id"
            ))
            ORDER BY "test_orm_partner"."id"
        ''']):
            # check with a comodel that has an active field
            self.Partner.with_context(active_test=True).search([('category_id', '=', False)], order='id')

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE EXISTS (
                SELECT 1 FROM "test_orm_partner_test_orm_partner_category_rel" AS "test_orm_partner__category_id"
                WHERE "test_orm_partner__category_id"."partner_id" = "test_orm_partner"."id"
            )
            ORDER BY "test_orm_partner"."id"
        ''']):
            self.Partner.search([('category_id', '!=', False)], order='id')

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE (EXISTS (
                SELECT 1 FROM "test_orm_partner_test_orm_partner_category_rel" AS "test_orm_partner__category_id"
                WHERE "test_orm_partner__category_id"."partner_id" = "test_orm_partner"."id"
                AND "test_orm_partner__category_id"."category_id" IN %s
            )
            OR NOT EXISTS (
                SELECT 1 FROM "test_orm_partner_test_orm_partner_category_rel" AS "test_orm_partner__category_id"
                WHERE "test_orm_partner__category_id"."partner_id" = "test_orm_partner"."id"
            ))
            ORDER BY "test_orm_partner"."id"
        ''']):
            self.Partner.search([('category_id', 'in', [1, False])], order='id')

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE (EXISTS (
                SELECT 1 FROM "test_orm_partner_test_orm_partner_category_rel" AS "test_orm_partner__category_id"
                WHERE "test_orm_partner__category_id"."partner_id" = "test_orm_partner"."id"
            )
            AND NOT EXISTS (
                SELECT 1 FROM "test_orm_partner_test_orm_partner_category_rel" AS "test_orm_partner__category_id"
                WHERE "test_orm_partner__category_id"."partner_id" = "test_orm_partner"."id"
                AND "test_orm_partner__category_id"."category_id" IN %s
            ))
            ORDER BY "test_orm_partner"."id"
        ''']):
            self.Partner.search([('category_id', 'not in', [1, False])], order='id')

    def test_bypass_search_access(self):
        self.patch(self.Partner._fields['category_id'], 'bypass_search_access', True)

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE EXISTS (
                SELECT 1 FROM "test_orm_partner_test_orm_partner_category_rel" AS "test_orm_partner__category_id"
                WHERE "test_orm_partner__category_id"."partner_id" = "test_orm_partner"."id"
                AND "test_orm_partner__category_id"."category_id" IN (
                    SELECT "test_orm_partner_category"."id"
                    FROM "test_orm_partner_category"
                    WHERE "test_orm_partner_category"."name"->>%s IN %s
                )
            )
            ORDER BY "test_orm_partner"."id"
        ''']):
            self.Partner.search([('category_id.name', '=', 'foo')])

    def test_name_search(self):
        # Warm-up
        self.Partner.search([('category_id', 'like', 'foo')], order='id')

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE EXISTS (
                SELECT 1 FROM "test_orm_partner_test_orm_partner_category_rel" AS "test_orm_partner__category_id"
                WHERE "test_orm_partner__category_id"."partner_id" = "test_orm_partner"."id"
                AND "test_orm_partner__category_id"."category_id" IN (
                    SELECT "test_orm_partner_category"."id"
                    FROM "test_orm_partner_category"
                    WHERE "test_orm_partner_category"."name"->>%s LIKE %s
                )
            )
            ORDER BY "test_orm_partner"."id"
        ''']):
            self.Partner.search([('category_id', 'like', 'foo')], order='id')

    def test_empty(self):
        # Warm-up
        self.Partner.search([('category_id', '!=', False)], order='id')
        self.Partner.search([('category_id', '=', False)], order='id')

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE EXISTS (
                SELECT 1 FROM "test_orm_partner_test_orm_partner_category_rel" AS "test_orm_partner__category_id"
                WHERE "test_orm_partner__category_id"."partner_id" = "test_orm_partner"."id"
            )
            ORDER BY "test_orm_partner"."id"
        ''']):
            self.Partner.search([('category_id', '!=', False)], order='id')

        with self.assertQueries(['''
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE NOT EXISTS (
                SELECT 1 FROM "test_orm_partner_test_orm_partner_category_rel" AS "test_orm_partner__category_id"
                WHERE "test_orm_partner__category_id"."partner_id" = "test_orm_partner"."id"
            )
            ORDER BY "test_orm_partner"."id"
        ''']):
            self.Partner.search([('category_id', '=', False)], order='id')


@tagged('at_install', '-post_install')
class TestAnyfy(TransactionCase):
    def _test_combine_anies(self, domain, expected):
        model = self.env['test_orm.partner']
        anyfied_domain = Domain(domain).optimize(model)
        expected_domain = Domain(expected).map_conditions(lambda c: c.optimize(model))
        return self.assertEqual(anyfied_domain, expected_domain,
                                f'\nFor initial domain: {domain}\nBecame: {anyfied_domain}')

    def test_true_leaf_as_list(self):
        self._test_combine_anies([
            [1, '=', 1],
        ], [
            (1, '=', 1),
        ])

    def test_single_field(self):
        self._test_combine_anies([
            ('name', '=', 'Jack'),
        ], [
            ('name', '=', 'Jack'),
        ])

    def test_single_many2one_with_subfield(self):
        self._test_combine_anies([
            ('business_id.name', '=', 'SGC'),
        ], [
            ('business_id', 'any', [('name', '=', 'SGC')]),
        ])

    def test_single_one2many_with_subfield(self):
        self._test_combine_anies([
            ('child_ids.name', '=', 'Jack'),
        ], [
            ('child_ids', 'any', [('name', '=', 'Jack')]),
        ])

    def test_and_multiple_many2one_with_subfield(self):
        self._test_combine_anies([
            '&', '&',
                ('business_id.name', '=', 'SGC'),
                ('business_id.name', '=', 'NID'),
                ('business_id.name', '=', 'Free Jaffa Nation'),
        ], [
            ('business_id', 'any', [
                '&', '&',
                    ('name', '=', 'SGC'),
                    ('name', '=', 'NID'),
                    ('name', '=', 'Free Jaffa Nation'),
            ]),
        ])

    def test_or_multiple_many2one_with_subfield(self):
        self._test_combine_anies([
            '|', '|',
                ('business_id.name', '=', 'SGC'),
                ('business_id.name', '=', 'NID'),
                ('business_id.name', '=', 'Free Jaffa Nation'),
        ], [
            ('business_id', 'any', [
                '|', '|',
                    ('name', '=', 'SGC'),
                    ('name', '=', 'NID'),
                    ('name', '=', 'Free Jaffa Nation'),
            ]),
        ])

    def test_and_multiple_one2many_with_subfield(self):
        self._test_combine_anies([
            '&', '&',
                ('child_ids.name', '=', 'Jack'),
                ('child_ids.name', '=', 'Sam'),
                ('child_ids.name', '=', 'Daniel'),
        ], [
            '&', '&',
            ('child_ids', 'any', [('name', '=', 'Jack')]),
            ('child_ids', 'any', [('name', '=', 'Sam')]),
            ('child_ids', 'any', [('name', '=', 'Daniel')]),
        ])

    def test_or_multiple_one2many_with_subfield(self):
        self._test_combine_anies([
            '|', '|',
                ('child_ids.name', '=', 'Jack'),
                ('child_ids.name', '=', 'Sam'),
                ('child_ids.name', '=', 'Daniel'),
        ], [
            ('child_ids', 'any', [
                '|', '|',
                    ('name', '=', 'Jack'),
                    ('name', '=', 'Sam'),
                    ('name', '=', 'Daniel'),
            ]),
        ])

    def test_not_single_field(self):
        self._test_combine_anies([
            '!', ('name', '=', 'Jack'),
        ], [
            ('name', '!=', 'Jack'),
        ])

    def test_not_single_many2one_with_subfield(self):
        self._test_combine_anies([
            '!', ('business_id.name', '=', 'SGC'),
        ], [
            ('business_id', 'not any', [('name', '=', 'SGC')]),
        ])

    def test_not_single_one2many_with_subfield(self):
        self._test_combine_anies([
            '!', ('child_ids.name', '=', 'Jack'),
        ], [
            ('child_ids', 'not any', [('name', '=', 'Jack')]),
        ])

    def test_not_and_multiple_many2one_field_with_subfield(self):
        self._test_combine_anies([
            '!', '&', '&',
                ('business_id.name', '=', 'SGC'),
                ('business_id.name', '=', 'NID'),
                ('business_id.name', '=', 'Free Jaffa Nation'),
        ], [
            ('business_id', 'not any', [
                '&', '&',
                    ('name', '=', 'SGC'),
                    ('name', '=', 'NID'),
                    ('name', '=', 'Free Jaffa Nation'),
            ]),
        ])

    def test_not_or_multiple_many2one_field_with_subfield(self):
        self._test_combine_anies([
            '!', '|', '|',
                ('business_id.name', '=', 'SGC'),
                ('business_id.name', '=', 'NID'),
                ('business_id.name', '=', 'Free Jaffa Nation'),
        ], [
            ('business_id', 'not any', [
                '|', '|',
                    ('name', '=', 'SGC'),
                    ('name', '=', 'NID'),
                    ('name', '=', 'Free Jaffa Nation'),
            ]),
        ])

    def test_not_and_multiple_one2many_field_with_subfield(self):
        self._test_combine_anies([
            '!', '&', '&',
                ('child_ids.name', '=', 'Jack'),
                ('child_ids.name', '=', 'Sam'),
                ('child_ids.name', '=', 'Daniel'),
        ], [
            '|', '|',
                ('child_ids', 'not any', [('name', '=', 'Jack')]),
                ('child_ids', 'not any', [('name', '=', 'Sam')]),
                ('child_ids', 'not any', [('name', '=', 'Daniel')]),
        ])

    def test_not_or_multiple_one2many_field_with_subfield(self):
        self._test_combine_anies([
            '!', '|', '|',
                ('child_ids.name', '=', 'Jack'),
                ('child_ids.name', '=', 'Sam'),
                ('child_ids.name', '=', 'Daniel'),
        ], [
            ('child_ids', 'not any', [
                '|', '|',
                    ('name', '=', 'Jack'),
                    ('name', '=', 'Sam'),
                    ('name', '=', 'Daniel'),
            ]),
        ])
