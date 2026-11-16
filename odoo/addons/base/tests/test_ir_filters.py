# Part of Odoo. See LICENSE file for full copyright and licensing details.

import ast
import json
import logging

from odoo import exceptions

from odoo.addons.base.tests.common import TransactionCaseWithUserDemo
from odoo.exceptions import AccessError
from odoo.fields import Command
from odoo.tests import new_test_user
from odoo.tests.common import TransactionCase, ADMIN_USER_ID, tagged

_logger = logging.getLogger(__name__)


def noid(seq):
    """ Removes values that are not relevant for the test comparisons """
    for d in seq:
        d.pop('id', None)
        d.pop('action_id', None)
        d.pop('embedded_action_id', None)
        d.pop('embedded_parent_res_id', None)
    return seq


class FiltersCase(TransactionCaseWithUserDemo):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.USER_NG = cls.env['res.users'].name_search('demo')[0]
        cls.USER_ID = cls.USER_NG[0]

    def build(self, model, *args):
        Model = self.env[model].with_user(ADMIN_USER_ID)
        Model.create(args)


@tagged('at_install', '-post_install')
class TestGetFilters(FiltersCase):

    def test_own_filters(self):
        self.build(
            'ir.filters',
            dict(name='a', user_ids=[self.USER_ID], model_id='ir.filters'),
            dict(name='b', user_ids=[self.USER_ID], model_id='ir.filters'),
            dict(name='c', user_ids=[self.USER_ID], model_id='ir.filters'),
            dict(name='d', user_ids=[self.USER_ID], model_id='ir.filters'))

        filters = self.env['ir.filters'].with_user(self.USER_ID).get_filters('ir.filters')

        self.assertItemsEqual(noid(filters), [
            dict(name='a', is_default=False, user_ids=[self.USER_NG[0]], domain='[]', context='{}', sort='[]'),
            dict(name='b', is_default=False, user_ids=[self.USER_NG[0]], domain='[]', context='{}', sort='[]'),
            dict(name='c', is_default=False, user_ids=[self.USER_NG[0]], domain='[]', context='{}', sort='[]'),
            dict(name='d', is_default=False, user_ids=[self.USER_NG[0]], domain='[]', context='{}', sort='[]'),
        ])

    def test_global_filters(self):
        self.build(
            'ir.filters',
            dict(name='a', user_ids=[], model_id='ir.filters'),
            dict(name='b', user_ids=[], model_id='ir.filters'),
            dict(name='c', user_ids=[], model_id='ir.filters'),
            dict(name='d', user_ids=[], model_id='ir.filters'),
        )

        filters = self.env['ir.filters'].with_user(self.USER_ID).get_filters('ir.filters')

        self.assertItemsEqual(noid(filters), [
            dict(name='a', is_default=False, user_ids=[], domain='[]', context='{}', sort='[]'),
            dict(name='b', is_default=False, user_ids=[], domain='[]', context='{}', sort='[]'),
            dict(name='c', is_default=False, user_ids=[], domain='[]', context='{}', sort='[]'),
            dict(name='d', is_default=False, user_ids=[], domain='[]', context='{}', sort='[]'),
        ])

    def test_no_third_party_filters(self):
        self.build(
            'ir.filters',
            dict(name='a', user_ids=[], model_id='ir.filters'),
            dict(name='b', user_ids=[ADMIN_USER_ID], model_id='ir.filters'),
            dict(name='c', user_ids=[self.USER_ID], model_id='ir.filters'),
            dict(name='d', user_ids=[ADMIN_USER_ID], model_id='ir.filters'))

        filters = self.env['ir.filters'].with_user(self.USER_ID).get_filters('ir.filters')

        self.assertItemsEqual(noid(filters), [
            dict(name='a', is_default=False, user_ids=[], domain='[]', context='{}', sort='[]'),
            dict(name='c', is_default=False, user_ids=[self.USER_NG[0]], domain='[]', context='{}', sort='[]'),
        ])


class TestFiltersSort(FiltersCase):

    def test_sort_on_non_sortable_field(self):
        Filters = self.env['ir.filters'].with_user(self.USER_ID)
        ir_filter = Filters.create({
            'name': 'sorted',
            'model_id': 'ir.filters',
            'sort': json.dumps(['name desc', 'action_id']),
        })

        for sort in (['user_ids asc'], ['name', 'user_ids desc'], ['not_a_field']):
            with self.subTest(sort=sort):
                with self.assertRaises(exceptions.ValidationError):
                    Filters.create({
                        'name': 'unsortable',
                        'model_id': 'ir.filters',
                        'sort': json.dumps(sort),
                    })
                with self.assertRaises(exceptions.ValidationError):
                    ir_filter.sort = json.dumps(sort)

        # the sort is checked against the filter's model
        with self.assertRaises(exceptions.ValidationError):
            ir_filter.model_id = 'res.partner'


@tagged('post_install', '-at_install', 'migration')
class TestAllFilters(TransactionCase):
    def check_filter(self, name, model, domain, aggregates, groupby, order, context):
        if groupby:
            try:
                Model = self.env[model].with_context(context)
                groupby = [groupby] if isinstance(groupby, str) else groupby
                groupby = [
                    f"{group_spec}:month" if (
                        ":" not in group_spec and
                        group_spec in Model._fields and
                        Model._fields[group_spec].type in ('date, datetime')
                    ) else group_spec
                    for group_spec in groupby
                ]
                Model.formatted_read_group(domain, groupby, aggregates, order=order)
            except ValueError as e:
                raise self.failureException("Test filter '%s' failed: %s" % (name, e)) from None
            except KeyError as e:
                raise self.failureException("Test filter '%s' failed: field or aggregate %s does not exist" % (name, e)) from None
        elif domain:
            try:
                self.env[model].with_context(context).search(domain, order=order)
            except ValueError as e:
                raise self.failureException("Test filter '%s' failed: %s" % (name, e)) from None
        else:
            _logger.info("No domain or group by in filter %s with model %s and context %s", name, model, context)

    def test_filters(self):
        for filter_ in self.env['ir.filters'].search([]):
            with self.subTest(name=filter_.name):
                context = ast.literal_eval(filter_.context)
                groupby = context.get('group_by')
                self.check_filter(
                    name=filter_.name,
                    model=filter_.model_id,
                    domain=filter_._get_eval_domain(),
                    aggregates=['__count'],
                    groupby=groupby,
                    order=','.join(ast.literal_eval(filter_.sort)),
                    context=context,
                )


@tagged('at_install', '-post_install')
class TestEmbeddedFilters(FiltersCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.USER_NG = cls.env['res.users'].name_search('demo')[0]
        cls.USER_ID = cls.USER_NG[0]
        cls.parent_action = cls.env['ir.actions.act_window'].create({
            'name': 'ParentAction',
            'res_model': 'res.partner',
        })
        cls.action_1 = cls.env['ir.actions.act_window'].create({
            'name': 'Action1',
            'res_model': 'res.partner',
        })
        cls.embedded_action_1 = cls.env['ir.embedded.actions'].create({
            'name': 'EmbeddedAction1',
            'parent_res_model': 'res.partner',
            'parent_action_id': cls.parent_action.id,
            'action_id': cls.action_1.id,
        })
        cls.embedded_action_2 = cls.env['ir.embedded.actions'].create({
            'name': 'EmbeddedAction2',
            'parent_res_model': 'res.partner',
            'parent_action_id': cls.parent_action.id,
            'action_id': cls.action_1.id,
        })

    def test_global_filters_with_embedded_action(self):
        Filters = self.env['ir.filters'].with_user(self.USER_ID)
        Filters.create_filter({
            'name': 'a',
            'model_id': 'ir.filters',
            'user_ids': [],
            'is_default': True,
            'embedded_action_id': self.embedded_action_1.id,
            'embedded_parent_res_id': 1
        })
        Filters.create_filter({
            'name': 'b',
            'model_id': 'ir.filters',
            'user_ids': [self.USER_ID],
            'is_default': False,
            'embedded_action_id': self.embedded_action_2.id,
            'embedded_parent_res_id': 1
        })

        # If embedded_action_id and embedded_parent_res_id are set, should return the corresponding filter
        filters = self.env['ir.filters'].with_user(self.USER_ID).get_filters('ir.filters', embedded_action_id=self.embedded_action_1.id, embedded_parent_res_id=1)
        self.assertItemsEqual(noid(filters), [dict(name='a', is_default=True, user_ids=[], domain='[]', context='{}', sort='[]')])

        # Check that the filter is correctly linked to one embedded_parent_res_id and is not returned if another one is set
        filters = self.env['ir.filters'].with_user(self.USER_ID).get_filters('ir.filters', embedded_action_id=self.embedded_action_1.id, embedded_parent_res_id=2)
        self.assertItemsEqual(noid(filters), [])

        # Check that a shared filter can be fetched with another user
        filters = self.env['ir.filters'].with_user(ADMIN_USER_ID).get_filters('ir.filters', embedded_action_id=self.embedded_action_1.id, embedded_parent_res_id=1)
        self.assertItemsEqual(noid(filters), [dict(name='a', is_default=True, user_ids=[], domain='[]', context='{}', sort='[]')])

        # If embedded_action_id and embedded_parent_res_id are not set, should return no filters
        filters = self.env['ir.filters'].with_user(self.USER_ID).get_filters('ir.filters')
        self.assertItemsEqual(noid(filters), [])

    def test_global_filters_with_no_embedded_action(self):
        Filters = self.env['ir.filters'].with_user(self.USER_ID)
        filter_a = Filters.create_filter({
            'name': 'a',
            'model_id': 'ir.filters',
            'user_ids': [],
            'is_default': True,
            'embedded_action_id': False,
            'embedded_parent_res_id': 0,
        })
        filter_b = Filters.create_filter({
            'name': 'b',
            'model_id': 'ir.filters',
            'user_ids': [self.USER_ID],
            'is_default': True,
            'embedded_action_id': False,
            'embedded_parent_res_id': 1,
        })
        self.assertFalse(filter_a.embedded_action_id)
        self.assertFalse(filter_a.embedded_parent_res_id)
        self.assertFalse(filter_b.embedded_action_id)
        self.assertFalse(filter_b.embedded_parent_res_id)


@tagged('at_install', '-post_install')
class TestFiltersSharing(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_a = new_test_user(cls.env, login='filter_user_a', groups='base.group_user')
        cls.user_b = new_test_user(cls.env, login='filter_user_b', groups='base.group_user')
        cls.portal_a = new_test_user(cls.env, login='filter_portal_a', groups='base.group_portal')
        cls.portal_b = new_test_user(cls.env, login='filter_portal_b', groups='base.group_portal')

    def create_filter(self, users):
        return self.env['ir.filters'].create({
            'name': 'Shared',
            'model_id': 'res.partner',
            'user_ids': [Command.set(users.ids)],
        })

    def test_leave_shared_filter(self):
        filter_ = self.create_filter(self.user_a | self.user_b)
        filter_.with_user(self.user_a).write({'user_ids': [Command.unlink(self.user_a.id)]})
        self.assertEqual(filter_.user_ids, self.user_b)

    def test_leave_shared_filter_portal(self):
        filter_ = self.create_filter(self.portal_a | self.portal_b)
        filter_.with_user(self.portal_a).write({'user_ids': [Command.unlink(self.portal_a.id)]})
        self.assertEqual(filter_.user_ids, self.portal_b)

    def test_leave_shared_filters_multi(self):
        filters = self.create_filter(self.user_a | self.user_b) | self.create_filter(self.user_a | self.user_b)
        filters.with_user(self.user_a).write({'user_ids': [Command.unlink(self.user_a.id)]})
        self.assertEqual(filters.user_ids, self.user_b)

    def test_cannot_give_away_private_filter(self):
        filter_ = self.create_filter(self.user_a)
        with self.assertRaises(AccessError):
            filter_.with_user(self.user_a).write({'user_ids': [Command.set(self.user_b.ids)]})

    def test_cannot_write_filter_of_others(self):
        filter_ = self.create_filter(self.user_b)
        with self.assertRaises(AccessError):
            filter_.with_user(self.user_a).write({'name': 'Hijacked'})
        filter_ = self.create_filter(self.portal_b)
        with self.assertRaises(AccessError):
            filter_.with_user(self.portal_a).write({'name': 'Hijacked'})

    def test_portal_cannot_make_filter_global(self):
        # global filters are not accessible to portal users
        filter_ = self.create_filter(self.portal_a)
        with self.assertRaises(AccessError):
            filter_.with_user(self.portal_a).write({'user_ids': [Command.clear()]})
        filter_ = self.create_filter(self.portal_a | self.portal_b)
        with self.assertRaises(AccessError):
            filter_.with_user(self.portal_a).write({'user_ids': [Command.clear()]})

    def test_employee_can_make_filter_global(self):
        filter_ = self.create_filter(self.user_a | self.user_b)
        filter_.with_user(self.user_a).write({'user_ids': [Command.clear()]})
        self.assertFalse(filter_.user_ids)
