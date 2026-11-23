from datetime import date, datetime
from itertools import combinations
from unittest.mock import patch

from freezegun import freeze_time

from odoo.fields import Command, Domain
from odoo.models import Query
from odoo.tests import TransactionCase, tagged, users
from odoo.tools import SQL, OrderedSet

from .test_domain_expression import TransactionExpressionCase


@tagged('at_install', '-post_install')
class TestDomain(TransactionExpressionCase):
    def _search(self, model, domain, init_domain=Domain.TRUE, test_complement=False):
        # just overwrite the defaults here, because we test complements manually
        return super()._search(model, domain, init_domain, test_complement)

    def test_00_test_bool_undefined(self):
        """
        Check that undefined/empty values in database is equal to False and different of True

        """

        # Add a new boolean column after that some rows/tuples has been added (with data)
        # Existing rows/tuples will be undefined/empty
        self.env['ir.model.fields'].create({
            'name': 'x_bool_new_undefined',
            'model_id': self.env.ref('test_base.model_domain_bool').id,
            'field_description': 'A new boolean column',
            'ttype': 'boolean',
        })

        self.env.ref('test_base.bool_3').write({'x_bool_new_undefined': True})
        self.env.ref('test_base.bool_4').write({'x_bool_new_undefined': False})

        model = self.env['domain.bool']
        all_bool = model.search([])
        for f in ['bool_true', 'bool_false', 'bool_undefined', 'x_bool_new_undefined']:
            eq_1 = self._search(model, [(f, '=', False)])
            neq_1 = self._search(model, [(f, '!=', True)])
            self.assertEqual(eq_1, neq_1, '`= False` (%s) <> `!= True` (%s) ' % (len(eq_1), len(neq_1)))

            eq_2 = self._search(model, [(f, '=', True)])
            neq_2 = self._search(model, [(f, '!=', False)])
            self.assertEqual(eq_2, neq_2, '`= True` (%s) <> `!= False` (%s) ' % (len(eq_2), len(neq_2)))

            self.assertEqual(eq_1 + eq_2, all_bool, 'True + False != all')
            self.assertEqual(neq_1 + neq_2, all_bool, 'not True + not False != all')

    def test_empty_int(self):
        EmptyInt = self.env['test_orm.empty_int']
        records = EmptyInt.create([
            {'number': 42},     # stored as 42
            {'number': 0},      # stored as 0
            {'number': False},  # stored as 0
            {},                 # stored as NULL
        ])
        # check read (NULL is returned as 0)
        self.assertListEqual(records.mapped('number'), [42, 0, 0, 0])

        # check database value
        self.env.flush_all()

        sql = SQL("SELECT number FROM test_orm_empty_int WHERE id IN %s ORDER BY id", records._ids)
        rows = self.env.execute_query(sql)
        self.assertEqual([row[0] for row in rows], [42, 0, 0, None])

        self.assertListEqual(self._search(EmptyInt, [('number', '=', 42)]).mapped('number'), [42])
        self.assertListEqual(self._search(EmptyInt, [('number', '!=', 42)]).mapped('number'), [0, 0, 0])

        self.assertListEqual(self._search(EmptyInt, [('number', '=', 0)]).mapped('number'), [0, 0, 0])
        self.assertListEqual(self._search(EmptyInt, [('number', '!=', 0)]).mapped('number'), [42])

        self.assertListEqual(self._search(EmptyInt, [('number', '=', False)]).mapped('number'), [0, 0, 0])
        self.assertListEqual(self._search(EmptyInt, [('number', '!=', False)]).mapped('number'), [42])

        self.assertListEqual(self._search(EmptyInt, [('number', '<', 1)]).mapped('number'), [0, 0, 0])
        self.assertListEqual(self._search(EmptyInt, [('number', '>', -1)]).mapped('number'), [42, 0, 0, 0])
        self.assertListEqual(self._search(EmptyInt, [('number', '<=', 0)]).mapped('number'), [0, 0, 0])
        self.assertListEqual(self._search(EmptyInt, [('number', '>=', 0)]).mapped('number'), [42, 0, 0, 0])
        self.assertListEqual(self._search(EmptyInt, [('number', '>', 1)]).mapped('number'), [42])
        self.assertListEqual(self._search(EmptyInt, [('number', '<', -1)]).mapped('number'), [])

        # check ('number', 'in', subset) for every subset of {42, 0, False}
        values = [42, 0, False]
        for length in range(len(values) + 1):
            for subset in combinations(values, length):
                self.assertEqual(
                    self._search(EmptyInt, [('number', 'in', list(subset))]),
                    records.filtered(lambda record: record.number in subset),
                    f"Incorrect result for search([('number', 'in', {sorted(subset)})])",
                )
                self.assertEqual(
                    self._search(EmptyInt, [('number', 'not in', list(subset))]),
                    records.filtered(lambda record: record.number not in subset),
                    f"Incorrect result for search([('number', 'not in', {sorted(subset)})])",
                )

    def test_empty_char(self):
        EmptyChar = self.env['test_orm.empty_char']
        records = EmptyChar.create([
            {'name': 'name'},
            {'name': ''},      # stored as ''
            {'name': False},   # stored as null (explicitly asked)
            {},                # stored as null
        ])
        # check read
        self.assertListEqual(records.mapped('name'), ['name', '', False, False])

        # check database value
        self.env.flush_all()

        sql = SQL("SELECT name FROM test_orm_empty_char WHERE id IN %s ORDER BY id", records._ids)
        rows = self.env.execute_query(sql)
        self.assertEqual([row[0] for row in rows], ['name', '', None, None])

        self.assertListEqual(self._search(EmptyChar, [('name', '=', 'name')]).mapped('name'), ['name'])
        self.assertListEqual(self._search(EmptyChar, [('name', '!=', 'name')]).mapped('name'), ['', False, False])
        self.assertListEqual(self._search(EmptyChar, [('name', 'ilike', 'name')]).mapped('name'), ['name'])
        self.assertListEqual(self._search(EmptyChar, [('name', 'not ilike', 'name')]).mapped('name'), ['', False, False])

        self.assertListEqual(self._search(EmptyChar, [('name', '=', '')]).mapped('name'), ['', False, False])
        self.assertListEqual(self._search(EmptyChar, [('name', '!=', '')]).mapped('name'), ['name'])
        self.assertListEqual(self._search(EmptyChar, [('name', 'ilike', '')]).mapped('name'), ['name', '', False, False])
        self.assertListEqual(self._search(EmptyChar, [('name', 'not ilike', '')]).mapped('name'), [])

        self.assertListEqual(self._search(EmptyChar, [('name', '=', False)]).mapped('name'), ['', False, False])
        self.assertListEqual(self._search(EmptyChar, [('name', '!=', False)]).mapped('name'), ['name'])
        self.assertListEqual(self._search(EmptyChar, [('name', 'ilike', False)]).mapped('name'), ['name', '', False, False])
        self.assertListEqual(self._search(EmptyChar, [('name', 'not ilike', False)]).mapped('name'), [])

        values = ['name', '', False]
        for length in range(len(values) + 1):
            for subset in combinations(values, length):
                # check against a subset containg both values for empty strings
                subset_check = set(subset)
                if {False, ""} & subset_check:
                    subset_check |= {False, ""}
                self.assertEqual(
                    self._search(EmptyChar, [('name', 'in', list(subset))]),
                    records.filtered(lambda record: record.name in subset_check),
                    f"Incorrect result for search([('name', 'in', {list(subset)})])",
                )
                self.assertEqual(
                    self._search(EmptyChar, [('name', 'not in', list(subset))]),
                    records.filtered(lambda record: record.name not in subset_check),
                    f"Incorrect result for search([('name', 'not in', {list(subset)})])",
                )

        # =like check
        self.assertListEqual(self._search(EmptyChar, [('name', '=like', 'na%')]).mapped('name'), ['name'])
        self.assertListEqual(self._search(EmptyChar, ['!', ('name', '=like', 'na%')]).mapped('name'), ['', False, False])

    def test_empty_translation(self):
        records_en = self.env['test_orm.indexed_translation'].with_context(lang='en_US').create([
            {'name': 'English'},
            {'name': 'English'},
            {'name': 'English'},
        ])
        self.env['res.lang']._activate_lang('fr_FR')
        records_fr = records_en.with_context(lang='fr_FR')
        records_fr[0].name = 'name'
        records_fr[1].name = ''
        records_fr[2].name = False
        self.assertListEqual(records_en.mapped('name'), ['English', 'English', False])
        self.assertListEqual(records_fr.mapped('name'), ['name', '', False])

        self.assertListEqual(self._search(records_fr, [('name', '=', 'name')]).mapped('name'), ['name'])
        self.assertListEqual(self._search(records_fr, [('name', '!=', 'name')]).mapped('name'), ['', False])
        self.assertListEqual(self._search(records_fr, [('name', 'ilike', 'name')]).mapped('name'), ['name'])
        self.assertListEqual(self._search(records_fr, [('name', 'not ilike', 'name')]).mapped('name'), ['', False])

        self.assertListEqual(self._search(records_fr, [('name', '=', '')]).mapped('name'), ['', False])
        self.assertListEqual(self._search(records_fr, [('name', '!=', '')]).mapped('name'), ['name'])
        self.assertListEqual(self._search(records_fr, [('name', 'ilike', '')]).mapped('name'), ['name', '', False])
        self.assertListEqual(self._search(records_fr, [('name', 'not ilike', '')]).mapped('name'), [])

        self.assertListEqual(self._search(records_fr, [('name', '=', False)]).mapped('name'), ['', False])
        self.assertListEqual(self._search(records_fr, [('name', '!=', False)]).mapped('name'), ['name'])
        self.assertListEqual(self._search(records_fr, [('name', 'ilike', False)]).mapped('name'), ['name', '', False])
        self.assertListEqual(self._search(records_fr, [('name', 'not ilike', False)]).mapped('name'), [])

        values = ['name', '', False]
        for length in range(len(values) + 1):
            for subset in combinations(values, length):
                # check against a subset containg both values for empty strings
                subset_check = set(subset)
                if {False, ""} & subset_check:
                    subset_check |= {False, ""}
                self.assertEqual(
                    self._search(records_fr, [('name', 'in', list(subset))]),
                    records_fr.filtered(lambda record: record.name in subset_check),
                    f"Incorrect result for search([('name', 'in', {list(subset)})])",
                )
                self.assertEqual(
                    self._search(records_fr, [('name', 'not in', list(subset))]),
                    records_fr.filtered(lambda record: record.name not in subset_check),
                    f"Incorrect result for search([('name', 'not in', {list(subset)})])",
                )

    def test_anys_many2one(self):
        Parent = self.env['test_orm.any.parent']
        Child = self.env['test_orm.any.child']

        parent_1, parent_2 = Parent.create([
            {
                'name': 'Jean',
                'child_ids': [
                    Command.create({'quantity': 1}),
                    Command.create({'quantity': 10}),
                ],
            },
            {
                'name': 'Clude',
                'child_ids': [
                    Command.create({'quantity': 2}),
                    Command.create({'quantity': 20}),
                ],
            },
        ])
        # Link parent_1.child_1 to parent_1.child_2
        parent_1.child_ids[0].link_sibling_id = parent_1.child_ids[1]
        # Link parent_2.child_2 to parent_2.child_1
        parent_2.child_ids[1].link_sibling_id = parent_2.child_ids[0]

        # Check any/not any traversing normal Many2one
        res_search = self._search(Child, [('link_sibling_id', 'any', [('quantity', '>', 5)])])
        self.assertEqual(res_search, parent_1.child_ids[0])

        res_search = self._search(Child, [('link_sibling_id', 'not any', [('quantity', '>', 5)])])
        self.assertEqual(res_search, parent_1.child_ids[1] + parent_2.child_ids)

        # Check any/not any traversing bypass_search_access Many2one
        self.assertFalse(Child._fields['link_sibling_id'].bypass_search_access)
        self.patch(Child._fields['link_sibling_id'], 'bypass_search_access', True)
        self.assertTrue(Child._fields['link_sibling_id'].bypass_search_access)

        res_search = self._search(Child, [('link_sibling_id', 'any', [('quantity', '>', 5)])])
        self.assertEqual(res_search, parent_1.child_ids[0])

        res_search = self._search(Child, [('link_sibling_id', 'not any', [('quantity', '>', 5)])])
        self.assertEqual(res_search, parent_1.child_ids[1] + parent_2.child_ids)

        # Check any/not any traversing delegate Many2one
        res_search = self._search(Child, [('parent_id', 'any', [('name', '=', 'Jean')])])
        self.assertEqual(res_search, parent_1.child_ids)

        res_search = self._search(Child, [('parent_id', 'not any', [('name', '=', 'Jean')])])
        self.assertEqual(res_search, parent_2.child_ids)

    def test_anys_many2one_implicit(self):
        Parent = self.env['test_orm.any.parent']

        parent_1, parent_2 = Parent.create([
            {
                'name': 'Jean',
                'child_ids': [
                    Command.create({'quantity': 1}),
                    Command.create({'quantity': 10}),
                ],
            },
            {
                'name': 'Clude',
                'child_ids': [
                    Command.create({'quantity': 2}),
                    Command.create({'quantity': 20}),
                ],
            },
        ])

        res_search = self._search(Parent, [('child_ids.quantity', '=', 1)])
        self.assertEqual(res_search, parent_1)

        res_search = self._search(Parent, [('child_ids.quantity', '>', 15)])
        self.assertEqual(res_search, parent_2)

    def test_anys_one2many(self):
        Parent = self.env['test_orm.any.parent']

        parent_1, parent_2, parent_3 = Parent.create([
            {
                'child_ids': [
                    Command.create({'quantity': 1}),
                    Command.create({'quantity': 10}),
                ],
            },
            {
                'child_ids': [
                    Command.create({'quantity': 2}),
                    Command.create({'quantity': 20}),
                ],
            },
            {},
        ])

        # Check any/not any traversing normal one2many
        res_search = self._search(Parent, [('child_ids', 'any', [('quantity', '=', 1)])])
        self.assertEqual(res_search, parent_1)

        res_search = self._search(Parent, [('child_ids', 'not any', [('quantity', '=', 1)])])
        self.assertEqual(res_search, parent_2 + parent_3)

        # Check any/not any traversing bypass_search_access Many2one
        self.assertFalse(Parent._fields['child_ids'].bypass_search_access)
        self.patch(Parent._fields['child_ids'], 'bypass_search_access', True)
        self.assertTrue(Parent._fields['child_ids'].bypass_search_access)

        res_search = self._search(Parent, [('child_ids', 'any', [('quantity', '=', 1)])])
        self.assertEqual(res_search, parent_1)

        res_search = self._search(Parent, [('child_ids', 'not any', [('quantity', '=', 1)])])
        self.assertEqual(res_search, parent_2 + parent_3)

    def test_anys_many2many(self):
        # bypass_search_access + without
        Child = self.env['test_orm.any.child']

        child_1, child_2, child_3 = Child.create([
            {
                'tag_ids': [
                    Command.create({'name': 'Urgent'}),
                    Command.create({'name': 'Important'}),
                ],
            },
            {
                'tag_ids': [
                    Command.create({'name': 'Other'}),
                ],
            },
            {},
        ])

        # Check any/not any traversing normal Many2Many
        res_search = self._search(Child, [('tag_ids', 'any', [('name', '=', 'Urgent')])])
        self.assertEqual(res_search, child_1)

        res_search = self._search(Child, [('tag_ids', 'not any', [('name', '=', 'Urgent')])])
        self.assertEqual(res_search, child_2 + child_3)

    def test_not_in_related_non_stored(self):
        """ `a not in x` on a non-stored related field `a` (`foo.bar`) is
        `foo.bar not in x` and `foo not any bar in x`: when `foo` is not set,
        `a` is falsy, so it is not in `x`. """
        Related = self.env['test_orm.related']
        foo_a, foo_b, foo_null = self.env['test_orm.related_foo'].create([
            {'name': 'a'}, {'name': 'b'}, {'name': False},
        ])
        rec_a, rec_b, rec_null, rec_unset = Related.create([
            {'foo_id': foo_a.id},
            {'foo_id': foo_b.id},
            {'foo_id': foo_null.id},
            {'foo_id': False},
        ])
        init_domain = [('id', 'in', (rec_a + rec_b + rec_null + rec_unset).ids)]
        for field_name in ('foo_name', 'foo_name_sudo'):
            with self.subTest(field_name=field_name):
                for domain in (
                    [(field_name, '!=', 'a')],
                    [(field_name, 'not in', ['a'])],
                    [('foo_id', 'not any', [('name', '=', 'a')])],
                ):
                    result = self._search(Related, init_domain + domain, init_domain=init_domain)
                    self.assertEqual(result, rec_b + rec_null + rec_unset, domain)

    def test_any_in_search_field(self):
        Message = self.env.registry['test_orm.message']
        model = self.env[Message._name]
        with patch.object(Message, '_search_author_partner', side_effect=Message._search_author_partner, autospec=True) as mock:
            # using _search_author_partner
            domain = Domain('author_partner', 'any', [('name', '=', 'demo')]).optimize_full(model)
            call_args = mock.call_args.args
            self.assertEqual(call_args[1], 'any')
            sub_domain = call_args[2]
            self.assertIsInstance(sub_domain, Domain)
            self.assertTrue(isinstance(sub_domain.value, Query), "Sub-Domain should be compiled into a Query")

            self.assertEqual(domain.field_expr, 'author')
            u_domain = domain.value
            self.assertEqual(u_domain.field_expr, 'partner_id')
            self.assertEqual(u_domain.operator, 'any!')
            self.assertIs(u_domain.value, sub_domain.value, "The query should be used as-is")

    def test_condition_optimize_any_active_test(self):
        """An 'any' domain on a many2one field must let the comodel's own
        custom search methods see archived records.
        """
        model = self.env['test_orm.related']
        message = self.env['test_orm.message'].create({'body': 'hello archived world'})
        message.active = False
        related = model.create({'name': 'rel', 'message': message.id})

        res_search = self._search(model, [('message', 'any', [('body_search', 'like', 'hello archived')])])
        self.assertEqual(res_search, related, "the archived message should still be found")


@tagged('at_install', '-post_install')
class TestDomainComplement(TransactionExpressionCase):

    def test_inequalities_int(self):
        Model = self.env['test_orm.empty_int']
        Model.create([{}])
        Model.create([{'number': n} for n in range(-5, 6)])
        self._search(Model, [('number', '>', 2)])
        self._search(Model, [('number', '>', -2)])
        self._search(Model, [('number', '<', 1)])
        self._search(Model, [('number', '<=', 1)])

    def test_inequalities_float(self):
        Model = self.env['test_orm.mixed']
        Model.create([{}])
        Model.create([{'float_precision': n} for n in (-5, -3.3, 0.0, 0.1, 3, 4.5)])
        self._search(Model, [('float_precision', '>', 2)])
        self._search(Model, [('float_precision', '>', -2)])
        self._search(Model, [('float_precision', '>', 3)])
        self._search(Model, [('float_precision', '<', 1)])
        self._search(Model, [('float_precision', '<=', 1)])

    def test_inequalities_char(self):
        Model = self.env['test_orm.empty_char']
        Model.create([{}])
        Model.create([{'name': n} for n in (False, '', 'hello', 'world')])
        self._search(Model, [('name', '>', 'a')])
        self._search(Model, [('name', '>', 'z')])
        self._search(Model, [('name', '<', 'k')])
        self._search(Model, [('name', '<=', 'k')])
        self._search(Model, [('name', '<', '')])

    def test_inequalities_datetime(self):
        Model = self.env['test_orm.mixed']
        Model.create([{}])
        Model.create([{'moment': datetime(2000, 5, n)} for n in range(5, 10)])
        self._search(Model, [('moment', '>', datetime(2000, 5, 3))])
        self._search(Model, [('moment', '>', datetime(2000, 5, 8))])
        self._search(Model, [('moment', '>', datetime(2000, 5, 20))])
        self._search(Model, [('moment', '<', datetime(2000, 5, 7))])
        self._search(Model, [('moment', '<=', datetime(2000, 5, 7))])

    def test_inequalities_m2o(self):
        Model = self.env['test_orm.model_active_field']

        active_parent = Model.create({'name': 'Parent'})
        Model.create({'name': "Child of active", 'parent_id': active_parent.id})
        Model.create({'parent_id': active_parent.id})
        inactive_parent = Model.create({'name': 'Parent', 'active': False})
        Model.create({'name': "Child of inactive", 'parent_id': inactive_parent.id})

        self._search(Model, [('parent_id', '<', active_parent.id)])
        self._search(Model, [('parent_id', '>=', inactive_parent.id)])

        with self.assertRaises(TypeError):
            self._search(Model, [('parent_id', '>=', 'Par')])


@tagged('at_install', '-post_install')
class TestDomainOptimize(TransactionCase):
    number_domain = Domain('numeric', '>', 5)

    def test_bool_optimize(self):
        model = self.env['test_orm.mixed']
        self.assertIs(Domain.TRUE.optimize(model), Domain.TRUE)
        self.assertIs(Domain.FALSE.optimize(model), Domain.FALSE)

    def test_condition_build(self):
        # the terms do not change during the build of the condition
        dom = Domain('a', '=', 1)
        self.assertEqual((dom.field_expr, dom.operator, dom.value), ('a', '=', 1))

        dom = Domain('a', '=', [1, 2])
        self.assertEqual((dom.field_expr, dom.operator, dom.value), ('a', '=', [1, 2]))
        self.assertEqual(Domain('a', 'in', 5).value, 5)
        self.assertEqual(Domain('a', '=', []).value, [], "Edge-case, caller probably meant =False")

        self.assertEqual(Domain('a', 'in', Domain.TRUE).operator, 'in')
        self.assertIsInstance(Domain('a', 'any', [('x', '>', 1)]).value, list)

    def test_condition_methods(self):
        dom = Domain.TRUE
        conditions = list(dom.iter_conditions())
        self.assertEqual(len(conditions), 0)
        self.assertFalse(dom.is_condition())

        dom = Domain('a', '>=', 1)
        conditions = list(dom.iter_conditions())
        self.assertEqual(len(conditions), 1)
        self.assertIs(conditions[0], dom)
        self.assertTrue(dom.is_condition())
        self.assertTrue(dom.is_condition('a', '>='))
        self.assertTrue(dom.is_condition(operator=('>=', 'in')))
        self.assertTrue(dom.is_condition(value=int))
        self.assertTrue(dom.is_condition(value=(int, float)))
        self.assertFalse(dom.is_condition('b', '>='))
        self.assertFalse(dom.is_condition(operator='='))
        self.assertFalse(dom.is_condition(value=str))

        dom = dom & Domain('b', '=', 1)
        conditions = list(dom.iter_conditions())
        self.assertEqual(len(conditions), 2)
        self.assertFalse(dom.is_condition())
        self.assertTrue(all(c.is_condition() for c in dom.iter_conditions()))

        dom = Domain.custom(to_sql=lambda table: SQL(''))
        conditions = list(dom.iter_conditions())
        self.assertEqual(len(conditions), 0)
        self.assertFalse(dom.is_condition())

    def test_condition_optimize_optimal(self):
        model = self.env['test_orm.mixed']
        domain = self.number_domain
        self.assertIs(domain.optimize(model), domain, "Domain is already optimized")

    def test_condition_optimize_invalid_field(self):
        model = self.env['test_orm.mixed']
        domain = Domain("xxx_inexisting", "=", False)
        with self.assertRaises(ValueError):
            # fields must be validated
            domain.optimize(model)

    def test_condition_optimize_search(self):
        model = self.env['test_orm.bar']
        foo = model.foo.create({"name": "ok"})
        self.assertEqual(
            Domain('foo', '=', foo.id).optimize_full(model),
            Domain('name', 'in', ["ok"]).optimize(model),
        )
        self.assertEqual(
            Domain('foo', 'in', foo.browse().ids).optimize(model),
            Domain.FALSE,
            "search should be further optimized",
        )

    def test_condition_optimize_traverse(self):
        model = self.env['test_orm.mixed']
        self.assertEqual(
            Domain('currency_id.id', '>', 5).optimize(model),
            Domain('currency_id', 'any', Domain('id', '>', 5)),
        )
        self.assertEqual(
            (~Domain('currency_id.id', '>', 5)).optimize(model),
            Domain('currency_id', 'not any', Domain('id', '>', 5)),
        )

    def test_condition_optimize_in(self):
        model = self.env['test_orm.mixed']
        domain = Domain('id', 'in', range(5)).optimize(model)
        self.assertIsInstance(domain.value, OrderedSet)
        domain = Domain('id', 'in', [9, 99]).optimize(model)
        self.assertIsInstance(domain.value, OrderedSet)
        self.assertIs(domain.optimize(model), domain, "Idempotent")

        self.assertEqual(
            Domain('id', 'in', []).optimize(model),
            Domain.FALSE,
        )
        self.assertEqual(
            Domain('id', 'not in', []).optimize(model),
            Domain.TRUE,
        )

    def test_condition_optimize_any(self):
        model = self.env['test_orm.mixed']

        domain = Domain('currency_id', 'any!', model.currency_id._search([]))
        self.assertIs(domain.optimize(model), domain, "Idempotent with a Query value")

        self.assertEqual(
            Domain('currency_id', 'any', Domain.FALSE).optimize(model),
            Domain.FALSE,
        )
        self.assertEqual(
            Domain('currency_id', 'not any', Domain.FALSE).optimize(model),
            Domain.TRUE,
        )
        self.assertEqual(
            Domain('currency_id', 'any', Domain('id', 'not in', [])).optimize(model),
            Domain('currency_id', 'any', Domain.TRUE),
            "optimize the domain",
        )

        domain = Domain('currency_id', 'any', Domain('id', 'in', [1])).optimize(model)
        self.assertIs(domain.optimize(model), domain, "Idempotent")

    def test_condition_optimize_any_non_relational(self):
        model = self.env['test_orm.mixed']
        domain = Domain('numeric', 'any', Domain('id', '>', 0))
        with self.assertRaises(ValueError):
            domain.optimize(model)

    def test_condition_optimize_any_id(self):
        model = self.env['test_orm.mixed']
        self.assertEqual(
            Domain('id', 'any', self.number_domain).optimize(model),
            self.number_domain,
        )
        self.assertEqual(
            Domain('id', 'not any', self.number_domain).optimize(model),
            (~self.number_domain).optimize(model),
        )

    def test_condition_optimize_like(self):
        model = self.env['test_orm.message']
        domain = Domain('name', 'like', 'ok')
        self.assertIs(
            domain.optimize(model),
            domain, "Idempotent",
        )

        self.assertEqual(
            Domain('name', 'like', '').optimize(model),
            Domain.TRUE, "Matching anything",
        )
        self.assertEqual(
            Domain('name', 'not like', '').optimize(model),
            Domain.FALSE, "Matching nothing",
        )
        self.assertEqual(
            Domain('name', '=like', '').optimize(model),
            Domain('name', '=', False).optimize(model),
            "Matching empty string only",
        )
        self.assertEqual(
            Domain('name', 'like', 5).optimize(model),
            Domain('name', 'like', "5"),
            "Convert to str type for like matching",
        )

    def test_condition_optimize_like_relational(self):
        model = self.env['test_orm.message']
        self.assertEqual(
            Domain('discussion', 'like', '').optimize(model),
            Domain('discussion', 'not in', OrderedSet([False])),
            "Matching anything in relation",
        )
        domain = Domain('discussion', 'like', 'ok').optimize(model)
        self.assertEqual(domain.operator, 'any')
        self.assertIsInstance(domain.value, Domain)
        self.assertEqual(domain.value.field_expr, 'display_name')

        domain = Domain('discussion', 'not like', 'ok').optimize(model)
        self.assertEqual(
            domain.operator, 'not any',
            f"Always use positive operator when searching on display_name; in {domain}",
        )

    def test_condition_optimize_bool(self):
        model = self.env['test_orm.message']
        is_important = Domain('important', 'in', OrderedSet([True]))
        self.assertIs(
            is_important.optimize(model),
            is_important, "Idempotent optimization",
        )
        self.assertEqual(
            Domain('important', '=', True).optimize(model),
            Domain('important', 'in', OrderedSet([True])),
        )
        self.assertEqual(
            list(Domain('important', 'not in', [True, False]).optimize(model)),
            [('important', 'not in', [True, False])],
            "the condition should not be reduced to a constant",
        )
        self.assertEqual(
            Domain('important', 'not in', [True, False]).optimize_full(model),
            Domain.FALSE,
        )
        self.assertEqual(
            list(Domain('active', 'in', [True, False]).optimize(model)),
            [('active', 'in', [True, False])],
            "the condition should not be reduced to a constant for active record",
        )
        self.assertEqual(
            Domain('active', 'in', [True, False]).optimize_full(model),
            Domain.TRUE,
        )
        with patch.object(model.__class__, '_search_has_important_sibling') as sib:
            self.assertEqual(
                Domain('has_important_sibling', 'in', [True, False]).optimize_full(model),
                Domain.TRUE,
            )
            sib.assert_not_called()

    def test_condition_optimize_date(self):
        model = self.env['test_orm.mixed']
        self.assertEqual(
            Domain('date', '=', date(2024, 1, 5)).optimize(model),
            Domain('date', 'in', OrderedSet([date(2024, 1, 5)])),
        )
        self.assertEqual(
            Domain('date', '=', datetime(2024, 1, 5, 12, 0, 0)).optimize(model),
            Domain.FALSE,
        )
        self.assertEqual(
            Domain('date', '=', '2024-01-05').optimize(model),
            Domain('date', 'in', OrderedSet([date(2024, 1, 5)])),
        )
        self.assertEqual(
            Domain('date', '=like', '2024%').optimize(model),
            Domain('date', '=like', '2024%'),
        )
        # using a datetime format
        self.assertEqual(
            Domain('date', '=', datetime(2024, 1, 1)).optimize(model),
            Domain('date', 'in', OrderedSet([date(2024, 1, 1)])),
        )
        self.assertEqual(
            Domain('date', '=', datetime(2024, 1, 1, 5)).optimize(model),
            Domain.FALSE,
        )
        # inequalities
        self.assertEqual(
            Domain('date', '>', '2024-01-01').optimize(model),
            Domain('date', '>', date(2024, 1, 1)),
        )
        self.assertEqual(
            Domain('date', '>', '2024-01-01 03:00:00').optimize(model),
            Domain('date', '>', date(2024, 1, 1)),
        )
        self.assertEqual(
            Domain('date', '>=', '2024-01-01 03:00:00').optimize(model),
            Domain('date', '>', date(2024, 1, 1)),
        )
        self.assertEqual(
            Domain('date', '<=', '2024-01-01 03:00:00').optimize(model),
            Domain('date', '<=', date(2024, 1, 1)),
        )
        self.assertEqual(
            Domain('date', '<', '2024-01-01 03:00:00').optimize(model),
            Domain('date', '<=', date(2024, 1, 1)),
        )
        self.assertEqual(
            Domain('date', '<', datetime(2024, 1, 1, 5)).optimize(model),
            Domain('date', '<=', date(2024, 1, 1)),
        )
        self.assertEqual(
            Domain('date', '<=', datetime(2024, 1, 1)).optimize(model),
            Domain('date', '<=', date(2024, 1, 1)),
        )
        # comparing with False
        self.assertEqual(
            Domain('date', '>', False).optimize(model),
            Domain.FALSE,
        )
        self.assertEqual(
            Domain('date', 'not in', ['2024-01-05', date(2023, 1, 1)]).optimize(model),
            Domain('date', 'not in', OrderedSet([date(2024, 1, 5), date(2023, 1, 1)])),
        )

        with self.assertRaises(ValueError):
            Domain('date', '>', 'hello').optimize(model)

        with freeze_time('2024-01-05 13:05:00'):
            domain = Domain('date', '>', 'today')
            self.assertEqual(domain.optimize(model), domain)
            self.assertEqual(domain.optimize_full(model), Domain('date', '>', date(2024, 1, 5)))
            self.assertEqual(Domain('date', '>', '+12H').optimize_full(model), Domain('date', '>', date(2024, 1, 6)))
            self.assertEqual(list(Domain('date', '=', 'today').optimize_full(model).value), [date(2024, 1, 5)])

    @freeze_time("2026-07-15 12:00:00")
    def test_condition_optimize_date_timezone(self):
        model = self.env["test_orm.mixed"].with_context(tz="Europe/Brussels")
        self.assertEqual(
            Domain("date", ">=", "=1d").optimize_full(model),
            Domain("date", ">=", date(2026, 7, 1)),
        )
        self.assertEqual(
            Domain("date", ">=", "today +1H").optimize_full(model),
            Domain("date", ">=", date(2026, 7, 15)),
        )

    def test_condition_optimize_datetime(self):
        model = self.env['test_orm.mixed'].with_context(tz='UTC')
        self.assertEqual(
            Domain('moment', '=', date(2024, 1, 5)).optimize(model),
            Domain('moment', '<', datetime(2024, 1, 5, second=1))
            & Domain('moment', '>=', datetime(2024, 1, 5)),
        )
        self.assertEqual(
            Domain('moment', '=', '2024-01-05').optimize(model),
            Domain('moment', '<', datetime(2024, 1, 5, second=1))
            & Domain('moment', '>=', datetime(2024, 1, 5)),
        )
        self.assertEqual(
            Domain('moment', '=like', '2024%').optimize(model),
            Domain('moment', '=like', '2024%'),
        )
        self.assertEqual(
            Domain('moment', '>', '2024-01-01 10:00:00').optimize(model),
            Domain('moment', '>=', datetime(2024, 1, 1, 10, second=1)),
        )
        self.assertEqual(
            Domain('moment', '>', '2024-01-01').optimize(model),
            Domain('moment', '>=', datetime(2024, 1, 2)),
        )
        self.assertEqual(
            Domain('moment', '<', '2024-01-01').optimize(model),
            Domain('moment', '<', datetime(2024, 1, 1)),
        )
        self.assertEqual(
            Domain('moment', '<=', '2024-01-01').optimize(model),
            Domain('moment', '<', datetime(2024, 1, 2)),
        )
        self.assertEqual(
            Domain('moment', '>', False).optimize(model),
            Domain.FALSE,
        )
        self.assertEqual(
            Domain('moment', 'not in', ['2024-01-05', datetime(2023, 1, 1)]).optimize(model),
            (
                Domain('moment', 'in', OrderedSet([False]))
                | Domain('moment', '<', datetime(2024, 1, 5))
                | Domain('moment', '>=', datetime(2024, 1, 5, second=1))
            ) & (
                Domain('moment', 'in', OrderedSet([False]))
                | Domain('moment', '<', datetime(2023, 1, 1))
                | Domain('moment', '>=', datetime(2023, 1, 1, second=1))
            ),
        )

        with self.assertRaises(ValueError):
            Domain('moment', '>', 'hello').optimize(model)

        with freeze_time('2024-01-05 13:05:00'):
            domain = Domain('moment', '>=', 'today')
            self.assertEqual(domain.optimize(model), domain)
            self.assertEqual(domain.optimize_full(model), Domain('moment', '>=', datetime(2024, 1, 5)))
            self.assertEqual(Domain('moment', '>=', '+12H').optimize_full(model), Domain('moment', '>=', datetime(2024, 1, 6, 1, 5)))
            today_domain = Domain('moment', '=', 'today').optimize_full(model)
            self.assertIn(datetime(2024, 1, 5), [v for cond in today_domain.iter_conditions() for v in ([cond.value] if isinstance(cond.value, datetime) else cond.value)])

    def test_condition_optimize_datetime_timezone(self):
        model = self.env['test_orm.mixed'].with_context(tz='Europe/Brussels')
        self.assertEqual(
            Domain('moment', '>=', '2024-01-01 10:00:00').optimize(model),
            Domain('moment', '>=', datetime(2024, 1, 1, 10)),
            "Timezone should have no effect on moment",
        )
        self.assertEqual(
            Domain('moment', '>=', '2024-07-02').optimize(model),
            Domain('moment', '>=', datetime(2024, 7, 1, 22)),
            "Date should consider timezone of the user",
        )
        self.assertEqual(
            Domain('moment', '>=', '2024-01-02').optimize(model),
            Domain('moment', '>=', datetime(2024, 1, 1, 23)),
            "Date should consider timezone of the user",
        )

    def test_condition_optimize_datetime_millisecond(self):
        model = self.env['test_orm.mixed'].with_context(tz='UTC')
        self.assertEqual(
            Domain('moment', '=', '2024-01-05').optimize(model),
            Domain('moment', '<', datetime(2024, 1, 5, second=1))
            & Domain('moment', '>=', datetime(2024, 1, 5)),
        )
        self.assertEqual(
            Domain('moment', '=', '2024-01-05 11:06:02.123').optimize(model),
            Domain('moment', '<', datetime(2024, 1, 5, 11, 6, 3))
            & Domain('moment', '>=', datetime(2024, 1, 5, 11, 6, 2)),
        )
        self.assertEqual(
            Domain('moment', '=', '2024-01-05 11:06:02').optimize(model),
            Domain('moment', '<', datetime(2024, 1, 5, 11, 6, 3))
            & Domain('moment', '>=', datetime(2024, 1, 5, 11, 6, 2)),
        )
        self.assertEqual(
            Domain('moment', '=', datetime(2024, 1, 5, 11, 6, 2)).optimize(model),
            Domain('moment', '<', datetime(2024, 1, 5, 11, 6, 3))
            & Domain('moment', '>=', datetime(2024, 1, 5, 11, 6, 2)),
        )
        self.assertEqual(
            Domain('moment', '>=', '2024-01-05 11:06:02.123').optimize(model),
            Domain('moment', '>=', datetime(2024, 1, 5, 11, 6, 2)),
        )
        self.assertEqual(
            Domain('moment', '>=', '2024-01-05 11:06:02').optimize(model),
            Domain('moment', '>=', datetime(2024, 1, 5, 11, 6, 2)),
        )

    def test_condition_optimize_selection(self):
        model = self.env['test_orm.selection']
        # no change for 'in'
        self.assertEqual(
            Domain('state', 'in', ['foo']).optimize_dynamic(model),
            Domain('state', 'in', OrderedSet(['foo'])),
        )
        self.assertEqual(
            Domain('state', 'in', ['foo', False]).optimize_dynamic(model),
            Domain('state', 'in', OrderedSet(['foo', False])),
        )
        self.assertEqual(
            Domain('state', 'in', [False]).optimize_dynamic(model),
            Domain('state', 'in', OrderedSet([False])),
        )
        # 'not in' becomes 'in'
        self.assertEqual(
            Domain('state', 'not in', ['foo']).optimize_dynamic(model),
            Domain('state', 'in', OrderedSet(['bar', False])),
        )
        self.assertEqual(
            Domain('state', 'not in', ['foo', False]).optimize_dynamic(model),
            Domain('state', 'in', OrderedSet(['bar'])),
        )
        # this one remains as is, and is translated to SQL "state IS NOT NULL"
        self.assertEqual(
            Domain('state', 'not in', [False]).optimize_dynamic(model),
            Domain('state', 'not in', OrderedSet([False])),
        )

    def test_condition_optimize_maybe_eq(self):
        model = self.env['test_orm.mixed']
        self.assertEqual(
            Domain('numeric', '=?', 5).optimize(model),
            Domain('numeric', '=', 5).optimize(model),
        )
        self.assertEqual(
            Domain('numeric', '=?', 0).optimize(model),
            Domain.TRUE,
        )

    def test_condition_optimize_child_parent_of(self):
        model = self.env['test_orm.category']
        categ = model.create({'name': 'parent'})
        categ_child = model.create({'name': 'child', 'parent': categ.id})
        self.assertEqual(
            Domain('id', 'child_of', categ.ids).optimize_full(model),
            Domain('parent_path', '=like', f"{categ.parent_path}%"),
        )
        self.assertEqual(
            Domain('id', 'parent_of', categ_child.ids).optimize_full(model),
            Domain('id', 'in', OrderedSet([categ_child.id, categ.id])),
        )

    def test_condition_optimize_expr(self):
        model = self.env['res.partner']
        env = model.env

        def check(domain, expected, model=model):
            self.assertEqual(domain.optimize_dynamic(model), expected.optimize_dynamic(model))

        # records are replaced by their ids
        check(Domain('user_id', 'in.expr', 'user'), Domain('user_id', 'in', env.user.ids))
        check(Domain('id', 'in.expr', 'partner_id'), Domain('id', 'in', env.user.partner_id.ids))
        check(Domain('id', 'in.expr', 'user.partner_id'), Domain('id', 'in', env.user.partner_id.ids))
        check(Domain('company_id', 'in.expr', 'company'), Domain('company_id', 'in', env.company.ids))
        check(Domain('company_id', 'in.expr', 'companies'), Domain('company_id', 'in', env.companies.ids))
        check(Domain('user_ids', 'in.expr', 'user'), Domain('user_ids', 'in', env.user.ids))
        check(
            Domain('id', 'child_of.expr', 'partner_id'),
            Domain('id', 'child_of', env.user.partner_id.ids),
        )
        check(
            Domain('id', 'parent_of.expr', 'partner_id'),
            Domain('id', 'parent_of', env.user.partner_id.ids),
        )
        check(
            Domain('parent_id.user_id', 'in.expr', 'user'),
            Domain('parent_id', 'any', Domain('user_id', 'in', env.user.ids)),
        )
        check(Domain('group_ids', 'in.expr', 'groups'), Domain('group_ids', 'in', env.groups.ids), model=env['res.users'])

        # collections are used as-is
        check(
            Domain('company_id', 'in.expr', 'companies.ids + [False]'),
            Domain('company_id', 'in', [*env.companies.ids, False]),
        )
        check(Domain('name', 'in.expr', '[user.login]'), Domain('name', 'in', [env.user.login]))
        ctx_model = model.with_context(test_expr_ids=[1, 2])
        check(
            Domain('id', 'in.expr', "context['test_expr_ids']"),
            Domain('id', 'in', [1, 2]),
            model=ctx_model,
        )

        # empty values match nothing
        self.assertEqual(Domain('id', 'in.expr', '[]').optimize_dynamic(model), Domain.FALSE)
        self.assertEqual(Domain('id', 'in.expr', 'False').optimize_dynamic(model), Domain.FALSE)

        # invalid expressions and values
        for domain in [
            Domain('user_id', 'in.expr', ''),
            Domain('user_id', 'in.expr', 5),
            Domain('user_id', 'in.expr', 'unknown'),
            Domain('user_id', 'in.expr', 'user +'),
            Domain('user_id', 'in.expr', 'user.unknown_field'),
            # not a collection
            Domain('name', 'in.expr', 'user.login'),
            # records of another model
            Domain('company_id', 'in.expr', 'user'),
            Domain('id', 'in.expr', 'user'),
            Domain('name', 'in.expr', 'user'),
            # domain allowed only for ('id', 'in.expr', ...)
            Domain('user_id', 'in.expr', 'active'),
            Domain('id', 'child_of.expr', 'active'),
        ]:
            with self.subTest(domain=domain), self.assertRaises(ValueError):
                domain.optimize_dynamic(model)

    def test_condition_optimize_access(self):
        model = self.env['test_orm.mixed']
        model_id = self.env['ir.model']._get_id(model._name)

        comodel = self.env['test_orm.mixed_relations']
        comodel_id = self.env['ir.model']._get_id(comodel._name)

        record = comodel.create({'name': 'bar'})
        records = model.create([
            {'numeric': 11},
            {'numeric': 22},
            {'numeric': 23, 'many2one_id': record.id},
        ])
        user_group = self.ref('base.group_user')
        elevated_group = self.ref('base.group_allow_export')
        internal_user, elevated_user, portal_user = self.env['res.users'].create([{
            'name': 'test internal user',
            'login': 'test_user',
            'group_ids': [(6, 0, [user_group])],
        }, {
            'name': 'test elevated user',
            'login': 'test_user_more',
            'group_ids': [(6, 0, [user_group, elevated_group])],
        }, {
            'name': 'test poral user',
            'login': 'test_portal',
            'group_ids': [(6, 0, [self.ref('base.group_portal')])],
        }])
        self.env['ir.access'].search([('model_id', 'in', [model_id, comodel_id])]).unlink()
        self.env['ir.access'].create([{
            'name': f"{model._name} user group",
            'model_id': model_id,
            'group_id': user_group,
            'operation': 'crud',
            'domain': str([('numeric', '>', 20)]),
        }, {
            'name': f"{model._name} elevated group",
            'model_id': model_id,
            'group_id': elevated_group,
            'operation': 'crud',
            'domain': str([]),
        }, {
            'name': 'test_orm.mixed_relations user read',
            'model_id': comodel_id,
            'group_id': user_group,
            'operation': 'r',
        }, {
            'name': 'test_orm.mixed_relations user update',
            'model_id': comodel_id,
            'group_id': user_group,
            'domain': str([('name', '=', 'foo')]),
            'operation': 'u',
        }, {
            'name': 'test_orm.mixed_relations elevated read',
            'model_id': comodel_id,
            'group_id': elevated_group,
            'operation': 'r',
        }, {
            'name': 'test_orm.mixed_relations elevated updates',
            'model_id': comodel_id,
            'group_id': elevated_group,
            'domain': str([('name', 'in', ['foo', 'bar'])]),
            'operation': 'cud',
        }])

        with self.assertRaises(ValueError):
            # operator cannot be used with x2many
            Domain('messages', 'access', 'read').optimize_dynamic(self.env['test_orm.discussion'])

        for user in (internal_user, elevated_user, portal_user):
            for su in (False, True):
                with self.subTest("", user=user.display_name, su=su):
                    env = self.env(user=user, su=su)
                    self._test_condition_optimize_access(records.with_env(env))

        self.assertEqual(
            Domain('many2one_id', 'access', 'read').optimize_dynamic(model),
            Domain('many2one_id', '!=', False).optimize_dynamic(model),
        )

    def _test_condition_optimize_access(self, records):
        model = records.browse()
        domain = Domain('id', 'access', 'read')
        self.assertEqual(domain.optimize(model), domain)
        domain_custom = domain.optimize_dynamic(model)
        self.assertEqual(records.filtered_domain(domain_custom), records.sudo(False)._filtered_access('read'))

        domain_full = domain_custom.optimize_full(model)
        if model.sudo(False).has_access('read'):
            access_rule = model.sudo(False)._access_domain('read').optimize_full(model)
        else:
            access_rule = Domain.FALSE
        self.assertEqual(domain_full, access_rule)

        domain = Domain('many2one_id', 'access', 'write')
        self.assertLessEqual(records.filtered_domain(domain), records.sudo().filtered('many2one_id'), "Cannot return records without a many2one_id")

        domain_full = domain.optimize_full(model)
        relation_model = model.env['test_orm.mixed_relations']
        if relation_model.sudo(False).has_access('write'):
            comodel_rule = relation_model.sudo(False)._access_domain('write')
            access_rule = Domain('many2one_id', 'any!', comodel_rule).optimize_full(model)
        else:
            access_rule = Domain.FALSE
        self.assertEqual(domain_full, access_rule)

        with self.assertRaises(ValueError):
            Domain('number', 'access', 'read').optimize_dynamic(model)
        with self.assertRaises(ValueError):
            Domain('many2one_id', 'access', 'blabla').optimize_dynamic(model)

    def test_not_optimize(self):
        # optimizations are tested with nary
        self.assertEqual(
            ~~self.number_domain,
            self.number_domain,
        )

    def test_sudo_optimize(self):
        model = self.env['test_orm.discussion'].with_user(self.env.ref('base.public_user'))
        self.assertEqual(
            Domain('moderator', 'any', Domain('login', 'like', 'one')).optimize_full(model),
            Domain('moderator', 'any', Domain('login', 'like', 'one')),
        )
        self.assertEqual(
            Domain('moderator', 'any', Domain('login', 'like', 'one')).optimize_full(model.sudo()),
            Domain('moderator', 'any!', Domain('login', 'like', 'one')),
        )
        query = model.moderator._search(Domain.TRUE)
        self.assertEqual(
            Domain('moderator', 'any', query).optimize(model),
            Domain('moderator', 'any!', query),
        )

    def test_nary_build(self):
        self.assertEqual(
            ~(self.number_domain & self.number_domain),
            ~self.number_domain | ~self.number_domain,
        )
        self.assertEqual(
            ~(self.number_domain | self.number_domain),
            ~self.number_domain & ~self.number_domain,
        )

    def test_nary_optimize_sort(self):
        model = self.env['test_orm.mixed']
        self.assertEqual(
            Domain.AND([
                Domain('numeric', '=', 5),
                Domain('date', 'like', "2024"),
                Domain('date', '!=', False),
                Domain('numeric', '<', 99),
                Domain('html', 'like', 'ok'),
            ]).optimize(model),
            Domain.AND([
                Domain('date', 'not in', OrderedSet([False])),
                Domain('date', 'like', "2024"),
                Domain('html', 'like', 'ok'),
                Domain('numeric', 'in', OrderedSet([5])),
                Domain('numeric', '<', 99),
            ]),
            "Optimization sorts by field and operator",
        )

    def test_nary_optimize_in(self):
        model = self.env['test_orm.mixed']

        def domain(op, values):
            if not values:
                return Domain.FALSE if op == 'in' else Domain.TRUE
            return Domain('numeric', op, values)

        set123 = OrderedSet([1, 2, 3])
        set345 = OrderedSet([3, 4, 5])
        set910 = OrderedSet([9, 10])
        sets = [set123, set345, set910, OrderedSet()]
        # check all possible pairs (a, b) of sets above
        for a, b in list(combinations(sets, 2)) + list(combinations(reversed(sets), 2)):
            self.assertEqual(
                (domain('in', a) | domain('in', b)).optimize(model),
                domain('in', a | b), f"in: {a} | {b}",
            )
            self.assertEqual(
                (domain('in', a) & domain('in', b)).optimize(model),
                domain('in', a & b), f"in: {a} & {b}",
            )
            self.assertEqual(
                (domain('not in', a) | domain('not in', b)).optimize(model),
                domain('not in', a & b), f"not in {a} | not in {b}",
            )
            self.assertEqual(
                (domain('not in', a) & domain('not in', b)).optimize(model),
                domain('not in', a | b), f"not in {a} & not in {b}",
            )
            self.assertEqual(
                (domain('in', a) | domain('not in', b)).optimize(model),
                domain('not in', b - a), f"in {a} | not in {b}",
            )
            self.assertEqual(
                (domain('in', a) & domain('not in', b)).optimize(model),
                domain('in', a - b), f"in {a} & not in {b}",
            )

        self.assertEqual(
            (domain('in', set123) | domain('not in', set910) | domain('in', set345)).optimize(model),
            domain('not in', set910),
        )
        self.assertEqual(
            (domain('in', set123) & domain('not in', set345) & domain('in', [1])).optimize(model),
            domain('in', OrderedSet([1])),
        )

        self.assertEqual(
            (~(domain('in', set123) | domain('in', set345))).optimize(model),
            domain('not in', set123 | set345),
        )
        self.assertEqual(
            (~(domain('in', set123) & domain('in', set345))).optimize(model),
            domain('not in', set123 & set345),
        )

        self.assertIsInstance(
            (Domain('numeric', 'in', [1]) | Domain('numeric', 'in', [2])).optimize(model).value,
            OrderedSet, "Check we can optimize something else than OrderedSet",
        )

    def test_nary_optimize_in_relational(self):
        model = self.env['test_orm.discussion']

        # check when the optimizations are applied, the results are checked
        # by the previous test function
        with self.subTest(field_type='many2one'):
            d1 = Domain('moderator', 'in', [1]).optimize(model)
            d2 = Domain('moderator', 'in', [1, 2]).optimize(model)
            self.assertEqual((d1 & d2).optimize(model), d1)
            self.assertEqual((d1 | d2).optimize(model), d2)
            self.assertEqual((~d1 & ~d2).optimize(model), ~d2)
            self.assertEqual((~d1 | ~d2).optimize(model), ~d1)

        with self.subTest(field_type='one2many'):
            d1 = Domain('messages', 'in', [1]).optimize(model)
            d2 = Domain('messages', 'in', [1, 2]).optimize(model)
            self.assertEqual((d1 & d2).optimize(model), (d1 & d2))
            self.assertEqual((d1 | d2).optimize(model), d2)
            self.assertEqual((~d1 & ~d2).optimize(model), ~d2)
            self.assertEqual((~d1 | ~d2).optimize(model), ~d1 | ~d2)

        with self.subTest(field_type='many2many'):
            d1 = Domain('categories', 'in', [1]).optimize(model)
            d2 = Domain('categories', 'in', [1, 2]).optimize(model)
            self.assertEqual((d1 & d2).optimize(model), (d1 & d2))
            self.assertEqual((d1 | d2).optimize(model), d2)
            self.assertEqual((~d1 & ~d2).optimize(model), ~d2)
            self.assertEqual((~d1 | ~d2).optimize(model), ~d1 | ~d2)

    def test_nary_optimize_any(self):
        model = self.env['test_orm.discussion']

        for field_name, left, right in [
            # many2one
            ('moderator', Domain('id', '>', 5), Domain('login', 'like', 'one')),
            # many2many
            ('categories', Domain('id', '>', 5), Domain('name', 'like', 'these')),
            # one2many
            ('messages', Domain('id', '>', 5), Domain('name', 'like', 'hello')),
        ]:
            field_type = model._fields[field_name].type
            m2o = field_type == 'many2one'
            left = left.optimize(model[field_name])
            right = right.optimize(model[field_name])

            with self.subTest(field_type=field_type):
                self.assertEqual(
                    (Domain(field_name, 'any', left) | Domain(field_name, 'any', right)).optimize(model),
                    Domain(field_name, 'any', left | right),
                )
                self.assertEqual(
                    (Domain(field_name, 'any', left) & Domain(field_name, 'any', right)).optimize(model),
                    Domain(field_name, 'any', left & right) if m2o
                    else Domain(field_name, 'any', left) & Domain(field_name, 'any', right),
                )
                query = model[field_name]._search([])
                self.assertEqual(
                    (Domain(field_name, 'any', left) | Domain(field_name, 'any', query) | Domain(field_name, 'any', right)).optimize(model),
                    Domain(field_name, 'any', left | right) | Domain(field_name, 'any!', query),
                    "Don't merge query with domains",
                )
                self.assertEqual(
                    (Domain(field_name, 'not any', left) | Domain(field_name, 'not any', right)).optimize(model),
                    Domain(field_name, 'not any', left & right) if m2o
                    else Domain(field_name, 'not any', left) | Domain(field_name, 'not any', right),
                )
                self.assertEqual(
                    (Domain(field_name, 'not any', left) & Domain(field_name, 'not any', right)).optimize(model),
                    Domain(field_name, 'not any', left | right),
                )

                self.assertEqual(
                    (Domain(field_name, 'any', left) & Domain(field_name, 'not any', right)).optimize(model),
                    Domain(field_name, 'any', left & (~right).optimize(model[field_name])) if m2o
                    else (Domain(field_name, 'any', left) & Domain(field_name, 'not any', right)),
                )
                self.assertEqual(
                    (Domain(field_name, 'any', left) | Domain(field_name, 'not any', right)).optimize(model),
                    Domain(field_name, 'not any', (~left).optimize(model[field_name]) & right) if m2o
                    else (Domain(field_name, 'any', left) | Domain(field_name, 'not any', right)),
                )

    def test_nary_optimize_same(self):
        model = self.env['test_orm.mixed']
        self.assertEqual(
            (self.number_domain & self.number_domain).optimize(model),
            self.number_domain,
        )

    def test_optimize_level_by_level(self):
        def search_foo(model, operator, value):
            # groups values to check that it is called once
            return [('name', '=', str(tuple(value)))]

        self.patch(self.registry['test_orm.bar'], '_search_foo', search_foo)
        bar = self.env['test_orm.bar']
        domain = Domain('foo', '=', 4) | Domain('foo', '=', 5)
        domain = domain.optimize_full(bar)
        self.assertEqual(domain, Domain('name', 'in', OrderedSet(['(4, 5)'])))

    @users('admin')  # just so it's not SUPERUSER to be able to de-escalate su.
    def test_bypass_comodel_id_lookup(self):
        model = self.env['test_orm.mixed']
        base_domain = Domain('currency_id.id', '=', 2)
        self.assertEqual(  # without sudo
            list(base_domain.optimize_full(model)),
            [('currency_id', 'any', [('id', 'in', [2])])],
        )
        self.assertEqual(  # with sudo
            list(base_domain.optimize_full(model.sudo())),
            [('currency_id', 'in', [2])],
        )

        # check how False is managed
        base_domain = Domain('currency_id.id', 'in', [2, False])
        self.assertEqual(  # with sudo
            list(base_domain.optimize_full(model.sudo())),
            [('currency_id', 'in', [2])],
        )

        base_domain = Domain('currency_id.id', 'not in', [2])
        self.assertEqual(  # with sudo
            list(base_domain.optimize_full(model.sudo())),
            [('currency_id', 'not in', [2, False])],
        )

    def subset_condition_optimize_properties_date(self, date_type='date'):
        message_model = self.env['test_orm.message'].with_context(tz='UTC')
        discussion_model = self.env['test_orm.discussion'].with_context(tz='UTC')

        is_dt = date_type == 'datetime'
        hour_str = ' 13:05:34' if is_dt else ''
        discussion = self.env['test_orm.discussion'].create({
            'name': 'Test Discussion',
            'participants': [Command.link(self.env.user.id)],
            'attributes_definition': [{
                'name': 'mydate',
                'string': 'Prop',
                'type': date_type,
            }],
        })

        message_model.create({
            'discussion': discussion.id,
            'name': 'Test Message',
            'attributes': {
                'mydate': f'2077-05-02{hour_str}',
            },
        })

        with freeze_time(f'2027-05-02{hour_str}'):
            self.assertEqual(
                Domain('attributes.mydate', '=', '+50y').optimize_full(message_model),
                Domain('attributes.mydate', 'in', OrderedSet([f'2077-05-02{hour_str}'])),
            )

            self.assertEqual(
                Domain(
                    'messages',
                    'any',
                    Domain.AND([
                        Domain('attributes.mydate', '>=', 'today'),
                        Domain('attributes.mydate', '<', '+60y'),
                    ]),
                ).optimize_full(discussion_model),
                Domain(
                    'messages',
                    'any!',
                    Domain.AND([
                        Domain('attributes.mydate', '<', f'2087-05-02{hour_str}'),
                        Domain('attributes.mydate', '>=', f"2027-05-02{' 00:00:00' if is_dt else ''}"),
                    ]),
                ),
            )

    def test_condition_optimize_properties_date(self):
        self.subset_condition_optimize_properties_date("date")

    def test_condition_optimize_properties_datetime(self):
        self.subset_condition_optimize_properties_date("datetime")
