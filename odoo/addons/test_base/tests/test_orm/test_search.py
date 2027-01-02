from unittest.mock import patch

from odoo.fields import Command, Domain
from odoo.tests import TransactionCase, tagged, warmup
from odoo.tools import SQL, BinaryBytes, mute_logger

from .common import TestOrmPartnerCommon
from .test_domain_expression import TransactionExpressionCase


@tagged('at_install', '-post_install')
class TestSearch(TestOrmPartnerCommon, TransactionCase):
    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._load_partners_set()

    @mute_logger('odoo.models')
    def test_search(self):
        partners = self.env['test_orm.partner'].search([('name', 'ilike', 'g'), ('id', 'in', self.partners.ids)])
        self.assertTrue(partners)
        self.assertIsRecordset(partners, 'test_orm.partner')

        for partner in partners:
            self.assertIsRecord(partner, 'test_orm.partner')

    @mute_logger('odoo.models')
    def test_search_offset(self):
        partners_offset = self.env['test_orm.partner'].search([('id', 'in', self.partners.ids)], offset=5)
        self.assertTrue(partners_offset)
        self.assertIsRecordset(partners_offset, 'test_orm.partner')

        partners_slice = self.env['test_orm.partner'].search([('id', 'in', self.partners.ids)])[5:]
        self.assertTrue(partners_slice)
        self.assertIsRecordset(partners_slice, 'test_orm.partner')

        for partner_offset, partner_slice in zip(partners_offset, partners_slice):
            self.assertEqual(partner_offset.id, partner_slice.id)

    @mute_logger('odoo.models')
    def test_search_limit(self):
        partners_limit = self.env['test_orm.partner'].search([('id', 'in', self.partners.ids)], limit=5)
        self.assertTrue(partners_limit)
        self.assertIsRecordset(partners_limit, 'test_orm.partner')

        partners_slice = self.env['test_orm.partner'].search([('id', 'in', self.partners.ids)])[:5]
        self.assertTrue(partners_slice)
        self.assertIsRecordset(partners_slice, 'test_orm.partner')

        for partner_limit, partner_slice in zip(partners_limit, partners_slice):
            self.assertEqual(partner_limit.id, partner_slice.id)

    @mute_logger('odoo.models')
    def test_search_offset_and_limit(self):
        partners_offset_limit = self.env['test_orm.partner'].search([('id', 'in', self.partners.ids)], offset=3, limit=7)
        self.assertTrue(partners_offset_limit)
        self.assertIsRecordset(partners_offset_limit, 'test_orm.partner')

        partners_slice = self.env['test_orm.partner'].search([('id', 'in', self.partners.ids)])[3:10]
        self.assertTrue(partners_slice)
        self.assertIsRecordset(partners_slice, 'test_orm.partner')

        for partner_offset_limit, partner_slice in zip(partners_offset_limit, partners_slice):
            self.assertEqual(partner_offset_limit.id, partner_slice.id)

    @mute_logger('odoo.models')
    def test_search_count(self):
        self.cr.execute(SQL(
            "SELECT COUNT(*) FROM test_orm_partner WHERE active AND id IN %s",
            tuple(self.partners.ids),
        ))

        sql_count = self.cr.fetchone()[0]
        self.assertTrue(sql_count)
        self.assertIsInstance(sql_count, int)

        search_count = self.env['test_orm.partner'].search_count([('id', 'in', self.partners.ids)])
        self.assertTrue(search_count)
        self.assertIsInstance(search_count, int)

        self.assertEqual(sql_count, search_count)

    def test_search_active(self):
        """
        test that a custom field x_active on a model with the standard active
        field does not interfere with the standard behaviour
        """
        model = self.env['test_orm.related_bar']
        self.env['ir.model.fields'].create({
            'name': 'x_active',
            'model_id': self.env.ref('test_base.model_test_orm_related_bar').id,
            'ttype': 'boolean',
        })
        self.assertEqual('active', model._active_name)
        credit_communal = model.create({'name': 'Crédit Communal', 'x_active': False, 'active': True})
        cc_search = model.search([('name', '=', 'Crédit Communal')])
        self.assertIn(credit_communal, cc_search, "Search for active record with x_active set to False has failed")
        credit_communal.write({
            'active': False,
            'x_active': True,
        })
        cc_search = model.search([('name', '=', 'Crédit Communal')])
        self.assertNotIn(credit_communal, cc_search, "Search for inactive record with x_active set to True has failed")


@tagged('at_install', '-post_install')
class TestSubqueries(TransactionCase):
    """ Test the subqueries made by search() with relational fields. """
    maxDiff = None

    def test_and_many2one_with_subfield(self):
        with self.assertQueries(["""
            SELECT "test_orm_multi"."id"
            FROM "test_orm_multi"
            LEFT JOIN "test_orm_partner" AS "test_orm_multi__partner"
            ON ("test_orm_multi"."partner" = "test_orm_multi__partner"."id")
            WHERE ("test_orm_multi"."partner" IS NOT NULL
                AND "test_orm_multi__partner"."id" IS NOT NULL AND (
                "test_orm_multi__partner"."email" LIKE %s
                AND "test_orm_multi__partner"."name" LIKE %s
            ))
            ORDER BY "test_orm_multi"."id"
        """]):
            self.env['test_orm.multi'].search([
                ('partner.name', 'like', 'jack'),
                ('partner.email', 'like', '@example.com'),
            ])

    def test_or_many2one_with_subfield(self):
        with self.assertQueries(["""
            SELECT "test_orm_multi"."id"
            FROM "test_orm_multi"
            LEFT JOIN "test_orm_partner" AS "test_orm_multi__partner"
            ON ("test_orm_multi"."partner" = "test_orm_multi__partner"."id")
            WHERE ("test_orm_multi"."partner" IS NOT NULL
                AND "test_orm_multi__partner"."id" IS NOT NULL AND (
                "test_orm_multi__partner"."email" LIKE %s
                OR "test_orm_multi__partner"."name" LIKE %s
            ))
            ORDER BY "test_orm_multi"."id"
        """]):
            self.env['test_orm.multi'].search([
                '|',
                    ('partner.name', 'like', 'jack'),
                    ('partner.email', 'like', '@example.com'),
            ])

    def test_not_and_many2one_with_subfield(self):
        with self.assertQueries(["""
            SELECT "test_orm_multi"."id"
            FROM "test_orm_multi"
            WHERE NOT EXISTS (SELECT 1 FROM (SELECT "test_orm_partner"."id"
                FROM "test_orm_partner"
                WHERE ("test_orm_partner"."email" LIKE %s
                    AND "test_orm_partner"."name" LIKE %s
                )
                ) AS "test_orm_multi__partner__exists"
                WHERE "test_orm_multi__partner__exists"."id" = "test_orm_multi"."partner"
            )
            ORDER BY "test_orm_multi"."id"
        """]):
            self.env['test_orm.multi'].search([
                '!', '&',
                    ('partner.name', 'like', 'jack'),
                    ('partner.email', 'like', '@example.com'),
            ])

    def test_not_any_many2one_self_reference(self):
        """ `not any` on a many2one pointing to its own model uses a distinct
        alias for the subquery, and still matches records without a parent. """
        Partner = self.env['test_orm.partner']
        parent_a, parent_b = Partner.create([{'name': 'parent a'}, {'name': 'parent b'}])
        child_a, child_b = Partner.create([
            {'name': 'child a', 'parent_id': parent_a.id},
            {'name': 'child b', 'parent_id': parent_b.id},
        ])
        domain = [
            ('id', 'in', (parent_a | parent_b | child_a | child_b).ids),
            ('parent_id', 'not any', [('name', '=', 'parent a')]),
        ]
        # warmup
        Partner.search(domain)

        with self.assertQueries(["""
            SELECT "test_orm_partner"."id"
            FROM "test_orm_partner"
            WHERE ("test_orm_partner"."active" IS TRUE
                AND "test_orm_partner"."id" IN %s
                AND NOT EXISTS (
                    SELECT 1 FROM (
                        SELECT "test_orm_partner"."id"
                        FROM "test_orm_partner"
                        WHERE "test_orm_partner"."name" IN %s
                    ) AS "test_orm_partner__parent_id__exists"
                    WHERE "test_orm_partner__parent_id__exists"."id" = "test_orm_partner"."parent_id"
                ))
            ORDER BY "test_orm_partner"."id"
        """]):
            found = Partner.search(domain)
        self.assertEqual(found, parent_a | parent_b | child_b)

    def test_not_or_many2one_with_subfield(self):
        with self.assertQueries(["""
            SELECT "test_orm_multi"."id"
            FROM "test_orm_multi"
            WHERE NOT EXISTS (SELECT 1 FROM (SELECT "test_orm_partner"."id"
                FROM "test_orm_partner"
                WHERE ("test_orm_partner"."email" LIKE %s
                    OR "test_orm_partner"."name" LIKE %s
                )
                ) AS "test_orm_multi__partner__exists"
                WHERE "test_orm_multi__partner__exists"."id" = "test_orm_multi"."partner"
            )
            ORDER BY "test_orm_multi"."id"
        """]):
            self.env['test_orm.multi'].search([
                '!', '|',
                    ('partner.name', 'like', 'jack'),
                    ('partner.email', 'like', '@example.com'),
            ])

    def test_or_bypass_access_many2one_with_subfield(self):
        self.patch(self.env['test_orm.multi']._fields['partner'], 'bypass_search_access', True)
        with self.assertQueries(["""
            SELECT "test_orm_multi"."id"
            FROM "test_orm_multi"
            LEFT JOIN "test_orm_partner" AS "test_orm_multi__partner"
                ON ("test_orm_multi"."partner" = "test_orm_multi__partner"."id")
            WHERE ("test_orm_multi"."partner" IS NOT NULL
                AND "test_orm_multi__partner"."id" IS NOT NULL AND (
                "test_orm_multi__partner"."email" LIKE %s
                OR "test_orm_multi__partner"."name" LIKE %s
            ))
            ORDER BY "test_orm_multi"."id"
        """]):
            self.env['test_orm.multi'].search([
                '|',
                    ('partner.name', 'like', 'jack'),
                    ('partner.email', 'like', '@example.com'),
            ])

    def test_not_or_bypass_access_many2one_with_subfield(self):
        self.patch(self.env['test_orm.multi']._fields['partner'], 'bypass_search_access', True)
        with self.assertQueries(["""
            SELECT "test_orm_multi"."id"
            FROM "test_orm_multi"
            WHERE NOT EXISTS (SELECT 1 FROM (SELECT "test_orm_partner"."id"
                FROM "test_orm_partner"
                WHERE ("test_orm_partner"."email" LIKE %s OR "test_orm_partner"."name" LIKE %s)
                ) AS "test_orm_multi__partner__exists"
                WHERE "test_orm_multi__partner__exists"."id" = "test_orm_multi"."partner"
            )
            ORDER BY "test_orm_multi"."id"
        """]):
            self.env['test_orm.multi'].search([
                '!', '|',
                    ('partner.name', 'like', 'jack'),
                    ('partner.email', 'like', '@example.com'),
            ])

    def test_mixed_and_or_many2one_with_subfield(self):
        with self.assertQueries(["""
            SELECT "test_orm_multi"."id"
            FROM "test_orm_multi"
            LEFT JOIN "test_orm_partner" AS "test_orm_multi__partner"
            ON ("test_orm_multi"."partner" = "test_orm_multi__partner"."id")
            WHERE ("test_orm_multi"."partner" IS NOT NULL
                AND "test_orm_multi__partner"."id" IS NOT NULL AND (
                "test_orm_multi__partner"."email" LIKE %s
                AND (
                    "test_orm_multi__partner"."email" LIKE %s
                    OR "test_orm_multi__partner"."name" LIKE %s
                )
            ))
            ORDER BY "test_orm_multi"."id"
        """]):
            self.env['test_orm.multi'].search([
                ('partner.email', 'like', '@sgc.us'),
                '|',
                    ('partner.name', 'like', 'jack'),
                    ('partner.email', 'like', '@example.com'),
            ])

    def test_mixed_and_or_not_many2one_with_subfield(self):
        with self.assertQueries(["""
            SELECT "test_orm_multi"."id"
            FROM "test_orm_multi"
            LEFT JOIN "test_orm_partner" AS "test_orm_multi__partner"
            ON ("test_orm_multi"."partner" = "test_orm_multi__partner"."id")
            WHERE (
                "test_orm_multi"."partner" IS NOT NULL
                AND "test_orm_multi__partner"."id" IS NOT NULL
                AND (
                    ("test_orm_multi__partner"."website" NOT LIKE %s OR "test_orm_multi__partner"."website" IS NULL)
                    AND ("test_orm_multi__partner"."email" LIKE %s OR "test_orm_multi__partner"."name" LIKE %s)
                    AND (
                        "test_orm_multi__partner"."email" LIKE %s
                        OR ("test_orm_multi__partner"."email" NOT LIKE %s OR "test_orm_multi__partner"."email" IS NULL)
                    )
                )
            )
            ORDER BY "test_orm_multi"."id"
        """]):
            # (email or not (email)) and not website and (name or email)
            self.env['test_orm.multi'].search([
                '&', '&',
                    '|',
                        ('partner.email', 'like', '@sgc.us'),
                        '!', ('partner.email', 'like', '@example.com'),
                    '!', ('partner.website', 'like', 'sgc.us'),
                    '|',
                        ('partner.name', 'like', 'jack'),
                        ('partner.email', 'like', '@sgc.us'),
            ])

    def test_and_one2many_with_subfield(self):
        with self.assertQueries(["""
            SELECT "test_orm_multi"."id"
            FROM "test_orm_multi"
            WHERE (EXISTS (SELECT FROM(
                SELECT "test_orm_multi_line"."multi" AS __inverse
                FROM "test_orm_multi_line"
                WHERE (
                    "test_orm_multi_line"."multi" IS NOT NULL
                    AND "test_orm_multi_line"."name" LIKE %s
                )
            ) AS __sub WHERE __inverse = "test_orm_multi"."id")
            AND EXISTS (SELECT FROM(
                SELECT "test_orm_multi_line"."multi" AS __inverse
                FROM "test_orm_multi_line"
                WHERE (
                    "test_orm_multi_line"."multi" IS NOT NULL
                    AND "test_orm_multi_line"."name" LIKE %s
                )
            ) AS __sub WHERE __inverse = "test_orm_multi"."id")
            )
            ORDER BY "test_orm_multi"."id"
        """]):
            self.env['test_orm.multi'].search([
                ('lines.name', 'like', 'x'),
                ('lines.name', 'like', 'y'),
            ])

    def test_or_one2many_with_subfield(self):
        with self.assertQueries(["""
            SELECT "test_orm_multi"."id"
            FROM "test_orm_multi"
            WHERE EXISTS (SELECT FROM(
                SELECT "test_orm_multi_line"."multi" AS __inverse
                FROM "test_orm_multi_line"
                WHERE (
                    "test_orm_multi_line"."multi" IS NOT NULL
                    AND (
                        "test_orm_multi_line"."name" LIKE %s
                        OR "test_orm_multi_line"."name" LIKE %s
                    )
                )
            ) AS __sub WHERE __inverse = "test_orm_multi"."id")
            ORDER BY "test_orm_multi"."id"
        """]):
            self.env['test_orm.multi'].search([
                '|',
                    ('lines.name', 'like', 'x'),
                    ('lines.name', 'like', 'y'),
            ])

    def test_mixed_and_or_one2many_with_subfield(self):
        with self.assertQueries(["""
            SELECT "test_orm_multi"."id"
            FROM "test_orm_multi"
            WHERE (EXISTS (SELECT FROM(
                SELECT "test_orm_multi_line"."multi" AS __inverse
                FROM "test_orm_multi_line"
                WHERE (
                    "test_orm_multi_line"."multi" IS NOT NULL
                    AND "test_orm_multi_line"."name" LIKE %s
                )
            ) AS __sub WHERE __inverse = "test_orm_multi"."id")
            AND EXISTS (SELECT FROM(
                SELECT "test_orm_multi_line"."multi" AS __inverse
                FROM "test_orm_multi_line"
                WHERE (
                    "test_orm_multi_line"."multi" IS NOT NULL
                    AND (
                        "test_orm_multi_line"."name" LIKE %s
                        OR "test_orm_multi_line"."name" LIKE %s
                    )
                )
            ) AS __sub WHERE __inverse = "test_orm_multi"."id")
            )
            ORDER BY "test_orm_multi"."id"
        """]):
            self.env['test_orm.multi'].search([
                ('lines.name', 'like', 'x'),
                '|',
                    ('lines.name', 'like', 'y'),
                    ('lines.name', 'like', 'z'),
            ])

    def test_and_many2many_with_subfield(self):
        with self.assertQueries(["""
            SELECT "test_orm_multi"."id"
            FROM "test_orm_multi"
            WHERE (EXISTS (
                SELECT 1
                FROM "test_orm_multi_test_orm_multi_tag_rel" AS "test_orm_multi__tags"
                WHERE "test_orm_multi__tags"."test_orm_multi_id" = "test_orm_multi"."id"
                AND "test_orm_multi__tags"."test_orm_multi_tag_id" IN (
                    SELECT "test_orm_multi_tag"."id"
                    FROM "test_orm_multi_tag"
                    WHERE (
                        "test_orm_multi_tag"."name" ILIKE %s
                        AND "test_orm_multi_tag"."name" LIKE %s
                    )
                )
            ) AND EXISTS (
                SELECT 1
                FROM "test_orm_multi_test_orm_multi_tag_rel" AS "test_orm_multi__tags"
                WHERE "test_orm_multi__tags"."test_orm_multi_id" = "test_orm_multi"."id"
                AND "test_orm_multi__tags"."test_orm_multi_tag_id" IN (
                    SELECT "test_orm_multi_tag"."id"
                    FROM "test_orm_multi_tag"
                    WHERE (
                        "test_orm_multi_tag"."name" ILIKE %s
                        AND "test_orm_multi_tag"."name" LIKE %s
                    )
                )
            ))
            ORDER BY "test_orm_multi"."id"
        """]):
            # each sub-query generates 2 comparisons with name:
            # one for 'a' (field context) and one from the domain
            self.env['test_orm.multi'].search([
                ('tags.name', 'like', 'x'),
                ('tags.name', 'like', 'y'),
            ])

    def test_or_many2many_with_subfield(self):
        with self.assertQueries(["""
            SELECT "test_orm_multi"."id"
            FROM "test_orm_multi"
            WHERE EXISTS (
                SELECT 1
                FROM "test_orm_multi_test_orm_multi_tag_rel" AS "test_orm_multi__tags"
                WHERE "test_orm_multi__tags"."test_orm_multi_id" = "test_orm_multi"."id"
                AND "test_orm_multi__tags"."test_orm_multi_tag_id" IN (
                    SELECT "test_orm_multi_tag"."id"
                    FROM "test_orm_multi_tag"
                    WHERE (
                        "test_orm_multi_tag"."name" ILIKE %s
                        AND (
                            "test_orm_multi_tag"."name" LIKE %s
                            OR "test_orm_multi_tag"."name" LIKE %s
                        )
                    )
                )
            )
            ORDER BY "test_orm_multi"."id"
        """]):
            self.env['test_orm.multi'].search([
                '|',
                    ('tags.name', 'like', 'x'),
                    ('tags.name', 'like', 'y'),
            ])

    def test_mixed_and_or_many2many_with_subfield(self):
        with self.assertQueries(["""
            SELECT "test_orm_multi"."id"
            FROM "test_orm_multi"
            WHERE (
                EXISTS (
                    SELECT 1
                    FROM "test_orm_multi_test_orm_multi_tag_rel" AS "test_orm_multi__tags"
                    WHERE "test_orm_multi__tags"."test_orm_multi_id" = "test_orm_multi"."id"
                    AND "test_orm_multi__tags"."test_orm_multi_tag_id" IN (
                        SELECT "test_orm_multi_tag"."id"
                        FROM "test_orm_multi_tag"
                        WHERE (
                            "test_orm_multi_tag"."name" ILIKE %s
                            AND "test_orm_multi_tag"."name" LIKE %s
                        )
                    )
                ) AND EXISTS (
                    SELECT 1
                    FROM "test_orm_multi_test_orm_multi_tag_rel" AS "test_orm_multi__tags"
                    WHERE "test_orm_multi__tags"."test_orm_multi_id" = "test_orm_multi"."id"
                    AND "test_orm_multi__tags"."test_orm_multi_tag_id" IN (
                        SELECT "test_orm_multi_tag"."id"
                        FROM "test_orm_multi_tag"
                        WHERE (
                            "test_orm_multi_tag"."name" ILIKE %s
                            AND (
                                "test_orm_multi_tag"."name" LIKE %s
                                OR "test_orm_multi_tag"."name" LIKE %s
                            )
                        )
                    )
                )
            )
            ORDER BY "test_orm_multi"."id"
        """]):
            self.env['test_orm.multi'].search([
                ('tags.name', 'like', 'x'),
                '|',
                    ('tags.name', 'like', 'y'),
                    ('tags.name', 'like', 'z'),
            ])

    def test_empty_many2many(self):
        sub_query = self.env['test_orm.multi'].tags._as_query()
        with self.assertQueries(["""
            SELECT "test_orm_multi"."id"
            FROM "test_orm_multi"
            WHERE FALSE
            ORDER BY "test_orm_multi"."id"
        """]):
            self.env['test_orm.multi'].search([('tags', 'any', sub_query)])

    def test_hierarchy(self):
        Head = self.env['test_orm.hierarchy.head']
        Node = self.env['test_orm.hierarchy.node']

        parent_node = Node.create({})
        nodes = Node.create([{'parent_id': parent_node.id} for _ in range(3)])
        Head.create({'node_id': parent_node.id})

        with self.assertQueries(["""
            SELECT "test_orm_hierarchy_node"."id"
            FROM "test_orm_hierarchy_node"
            WHERE "test_orm_hierarchy_node"."parent_id" IN %s
        """, """
            SELECT "test_orm_hierarchy_node"."id"
            FROM "test_orm_hierarchy_node"
            WHERE "test_orm_hierarchy_node"."parent_id" IN %s
        """, """
            SELECT "test_orm_hierarchy_head"."id"
            FROM "test_orm_hierarchy_head"
            WHERE "test_orm_hierarchy_head"."node_id" IN %s
            ORDER BY "test_orm_hierarchy_head"."id"
        """]):
            # 2 queries to resolve the hierarchy, 1 for the search
            Head.search([('node_id', 'child_of', parent_node.ids)])

        with self.assertQueries(["""
            SELECT "test_orm_hierarchy_head"."id"
            FROM "test_orm_hierarchy_head"
            WHERE "test_orm_hierarchy_head"."node_id" IN %s
            ORDER BY "test_orm_hierarchy_head"."id"
        """]):
            Head.search([('node_id', 'parent_of', nodes.ids)])


@tagged('at_install', '-post_install')
class TestSearchRelated(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['ir.access'].create([{
            'name': 'related',
            'model_id': cls.env['ir.model']._get('test_orm.related').id,
            'operation': 'crud',
            'domain': "[('id', '<', 1000)]",
        }, {
            'name': 'related_foo',
            'model_id': cls.env['ir.model']._get('test_orm.related_foo').id,
            'operation': 'crud',
            'domain': "[('id', '<', 1000)]",
        }, {
            'name': 'related_bar',
            'model_id': cls.env['ir.model']._get('test_orm.related_bar').id,
            'operation': 'crud',
            'domain': "[('id', '<', 1000)]",
        }])

    def test_related_simple(self):
        model = self.env['test_orm.related'].with_user(self.env.ref('base.user_admin'))

        # warmup
        model.search([('foo_name', '=', 'a')])
        model.search([('foo_name_sudo', '=', 'a')])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related__foo_id"
                ON ("test_orm_related"."foo_id" = "test_orm_related__foo_id"."id")
            WHERE ("test_orm_related"."foo_id" IS NOT NULL
            AND "test_orm_related__foo_id"."id" IS NOT NULL
            AND "test_orm_related__foo_id"."name" IN %s)
            AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_name_sudo', '=', 'a')])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            WHERE "test_orm_related"."foo_id" IN (
                SELECT "test_orm_related_foo"."id"
                FROM "test_orm_related_foo"
                WHERE "test_orm_related_foo"."name" IN %s
                AND "test_orm_related_foo"."id" < %s
            )
            AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_name', '=', 'a')])

    def test_related_many2one(self):
        model = self.env['test_orm.related'].with_user(self.env.ref('base.user_admin'))

        # warmup
        model.search([('foo_bar_id', '=', 42)])
        model.search([('foo_bar_id.name', '=', 'a')])
        model.search([('foo_bar_sudo_id', '=', 42)])
        model.search([('foo_bar_sudo_id.name', '=', 'a')])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            WHERE "test_orm_related"."foo_id" IN (
                SELECT "test_orm_related_foo"."id"
                FROM "test_orm_related_foo"
                WHERE "test_orm_related_foo"."bar_id" IN %s
                AND "test_orm_related_foo"."id" < %s
            )
            AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_bar_id', '=', 42)])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            WHERE "test_orm_related"."foo_id" IN (
                SELECT "test_orm_related_foo"."id"
                FROM "test_orm_related_foo"
                WHERE "test_orm_related_foo"."bar_id" IN (
                    SELECT "test_orm_related_bar"."id"
                    FROM "test_orm_related_bar"
                    WHERE "test_orm_related_bar"."name" IN %s
                    AND "test_orm_related_bar"."id" < %s
                )
                AND "test_orm_related_foo"."id" < %s
            )
            AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_bar_id.name', '=', 'a')])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related__foo_id"
                ON ("test_orm_related"."foo_id" = "test_orm_related__foo_id"."id")
            WHERE (
                "test_orm_related"."foo_id" IS NOT NULL
                AND "test_orm_related__foo_id"."id" IS NOT NULL
                AND "test_orm_related__foo_id"."bar_id" IN %s
            )
            AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_bar_sudo_id', '=', 42)])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related__foo_id"
                ON ("test_orm_related"."foo_id" = "test_orm_related__foo_id"."id")
            WHERE ("test_orm_related"."foo_id" IS NOT NULL
                AND "test_orm_related__foo_id"."id" IS NOT NULL
                AND "test_orm_related__foo_id"."bar_id" IN (
                    SELECT "test_orm_related_bar"."id"
                    FROM "test_orm_related_bar"
                    WHERE "test_orm_related_bar"."name" IN %s
                    AND "test_orm_related_bar"."id" < %s
                )
            )
            AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_bar_sudo_id.name', '=', 'a')])

    def test_related_many2many(self):
        model = self.env['test_orm.related'].with_user(self.env.ref('base.user_admin'))

        # warmup
        model.search([('foo_bar_ids', '=', 42)])
        model.search([('foo_bar_ids.name', '=', 'a')])
        model.search([('foo_bar_sudo_ids', '=', 42)])
        model.search([('foo_bar_sudo_ids.name', '=', 'a')])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            WHERE "test_orm_related"."foo_id" IN (
                SELECT "test_orm_related_foo"."id"
                FROM "test_orm_related_foo"
                WHERE EXISTS (
                    SELECT 1
                    FROM "test_orm_related_bar_test_orm_related_foo_rel" AS "test_orm_related_foo__bar_ids"
                    WHERE "test_orm_related_foo__bar_ids"."test_orm_related_foo_id" = "test_orm_related_foo"."id"
                    AND "test_orm_related_foo__bar_ids"."test_orm_related_bar_id" IN %s
                )
                AND "test_orm_related_foo"."id" < %s
            )
            AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_bar_ids', '=', 42)])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            WHERE "test_orm_related"."foo_id" IN (
                SELECT "test_orm_related_foo"."id"
                FROM "test_orm_related_foo"
                WHERE EXISTS (
                    SELECT 1
                    FROM "test_orm_related_bar_test_orm_related_foo_rel" AS "test_orm_related_foo__bar_ids"
                    WHERE "test_orm_related_foo__bar_ids"."test_orm_related_foo_id" = "test_orm_related_foo"."id"
                    AND "test_orm_related_foo__bar_ids"."test_orm_related_bar_id" IN (
                        SELECT "test_orm_related_bar"."id"
                        FROM "test_orm_related_bar"
                        WHERE ("test_orm_related_bar"."active" IS TRUE AND "test_orm_related_bar"."name" IN %s)
                        AND "test_orm_related_bar"."id" < %s
                    )
                )
                AND "test_orm_related_foo"."id" < %s
            )
            AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_bar_ids.name', '=', 'a')])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related__foo_id"
                ON ("test_orm_related"."foo_id" = "test_orm_related__foo_id"."id")
            WHERE ("test_orm_related"."foo_id" IS NOT NULL
            AND "test_orm_related__foo_id"."id" IS NOT NULL
            AND EXISTS (
                SELECT 1
                FROM "test_orm_related_bar_test_orm_related_foo_rel" AS "test_orm_related__foo_id__bar_ids"
                WHERE "test_orm_related__foo_id__bar_ids"."test_orm_related_foo_id" = "test_orm_related__foo_id"."id"
                AND "test_orm_related__foo_id__bar_ids"."test_orm_related_bar_id" IN %s
            ))
            AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_bar_sudo_ids', '=', 42)])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related__foo_id"
                ON ("test_orm_related"."foo_id" = "test_orm_related__foo_id"."id")
            WHERE ("test_orm_related"."foo_id" IS NOT NULL
            AND "test_orm_related__foo_id"."id" IS NOT NULL
            AND EXISTS (
                SELECT 1
                FROM "test_orm_related_bar_test_orm_related_foo_rel" AS "test_orm_related__foo_id__bar_ids"
                WHERE "test_orm_related__foo_id__bar_ids"."test_orm_related_foo_id" = "test_orm_related__foo_id"."id"
                AND "test_orm_related__foo_id__bar_ids"."test_orm_related_bar_id" IN (
                    SELECT "test_orm_related_bar"."id"
                    FROM "test_orm_related_bar"
                    WHERE ("test_orm_related_bar"."active" IS TRUE AND "test_orm_related_bar"."name" IN %s)
                    AND "test_orm_related_bar"."id" < %s
                )
            ))
            AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_bar_sudo_ids.name', '=', 'a')])

    def test_related_one2many(self):
        model = self.env['test_orm.related'].with_user(self.env.ref('base.user_admin'))

        # warmup
        model.search([('foo_foo_ids', '=', 42)])
        model.search([('foo_foo_ids.name', '=', 'a')])
        model.search([('foo_foo_sudo_ids', '=', 42)])
        model.search([('foo_foo_sudo_ids.name', '=', 'a')])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            WHERE "test_orm_related"."foo_id" IN (
                SELECT "test_orm_related_foo"."id"
                FROM "test_orm_related_foo"
                WHERE EXISTS(SELECT FROM (
                    SELECT "test_orm_related"."foo_id" AS __inverse
                    FROM "test_orm_related"
                    WHERE "test_orm_related"."id" IN %s
                ) AS __sub WHERE __inverse = "test_orm_related_foo"."id")
                AND "test_orm_related_foo"."id" < %s
            )
            AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_foo_ids', '=', 42)])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            WHERE "test_orm_related"."foo_id" IN (
                SELECT "test_orm_related_foo"."id"
                FROM "test_orm_related_foo"
                WHERE EXISTS(SELECT FROM (
                    SELECT "test_orm_related"."foo_id" AS __inverse
                    FROM "test_orm_related"
                    WHERE ("test_orm_related"."foo_id" IS NOT NULL AND "test_orm_related"."name" IN %s)
                    AND "test_orm_related"."id" < %s
                ) AS __sub WHERE __inverse = "test_orm_related_foo"."id")
                AND "test_orm_related_foo"."id" < %s
            )
            AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_foo_ids.name', '=', 'a')])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related__foo_id"
                ON ("test_orm_related"."foo_id" = "test_orm_related__foo_id"."id")
            WHERE ("test_orm_related"."foo_id" IS NOT NULL
                AND "test_orm_related__foo_id"."id" IS NOT NULL
                AND EXISTS(SELECT FROM (
                    SELECT "test_orm_related"."foo_id" AS __inverse
                    FROM "test_orm_related"
                    WHERE "test_orm_related"."id" IN %s
                ) AS __sub WHERE __inverse = "test_orm_related__foo_id"."id")
            )
            AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_foo_sudo_ids', '=', 42)])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related__foo_id"
                ON ("test_orm_related"."foo_id" = "test_orm_related__foo_id"."id")
            WHERE ("test_orm_related"."foo_id" IS NOT NULL
                AND "test_orm_related__foo_id"."id" IS NOT NULL
                AND EXISTS(SELECT FROM (
                    SELECT "test_orm_related"."foo_id" AS __inverse
                    FROM "test_orm_related"
                    WHERE (
                        "test_orm_related"."foo_id" IS NOT NULL
                        AND "test_orm_related"."name" IN %s
                    )
                    AND "test_orm_related"."id" < %s
                ) AS __sub WHERE __inverse = "test_orm_related__foo_id"."id")
            )
            AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_foo_sudo_ids.name', '=', 'a')])

    def test_binary_attachment(self):
        model = self.env['test_orm.attachment.host'].with_user(self.env.ref('base.user_admin'))

        # warmup
        model.search([('real_binary', '=', False)])
        model.search([('real_binary', '!=', False)])

        with self.assertQueries(["""
            SELECT "test_orm_attachment_host"."id"
            FROM "test_orm_attachment_host"
            WHERE NOT EXISTS (
                SELECT 1 FROM ir_attachment WHERE res_model = %s AND res_field = %s
                AND res_id = "test_orm_attachment_host"."id"
            )
            ORDER BY "test_orm_attachment_host"."id"
        """]):
            model.search([('real_binary', '=', False)])

        with self.assertQueries(["""
            SELECT "test_orm_attachment_host"."id"
            FROM "test_orm_attachment_host"
            WHERE EXISTS (
                SELECT 1 FROM ir_attachment WHERE res_model = %s AND res_field = %s
                AND res_id = "test_orm_attachment_host"."id"
            )
            ORDER BY "test_orm_attachment_host"."id"
        """]):
            model.search([('real_binary', '!=', False)])

    def test_related_binary(self):
        model = self.env['test_orm.related'].with_user(self.env.ref('base.user_admin'))

        # warmup
        model.search([('foo_binary_att', '!=', False)])
        model.search([('foo_binary_att', '=', False)])
        model.search([('foo_binary_bin', '!=', False)])
        model.search([('foo_binary_att_sudo', '!=', False)])
        model.search([('foo_binary_att_sudo', '=', False)])
        model.search([('foo_binary_bin_sudo', '!=', False)])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            WHERE "test_orm_related"."foo_id" IN (
                SELECT "test_orm_related_foo"."id"
                FROM "test_orm_related_foo"
                WHERE EXISTS (
                    SELECT 1 FROM ir_attachment WHERE res_model = %s AND res_field = %s
                    AND res_id = "test_orm_related_foo"."id"
                )
                AND "test_orm_related_foo"."id" < %s
            )
            AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_binary_att', '!=', False)])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            WHERE ("test_orm_related"."foo_id" IS NULL OR
                  "test_orm_related"."foo_id" IN (
                SELECT "test_orm_related_foo"."id"
                FROM "test_orm_related_foo"
                WHERE NOT EXISTS (
                    SELECT 1 FROM ir_attachment WHERE res_model = %s AND res_field = %s
                    AND res_id = "test_orm_related_foo"."id"
                )
                AND "test_orm_related_foo"."id" < %s
            ))
            AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_binary_att', '=', False)])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            WHERE "test_orm_related"."foo_id" IN (
                SELECT "test_orm_related_foo"."id"
                FROM "test_orm_related_foo"
                WHERE "test_orm_related_foo"."binary_bin" IS NOT NULL
                AND "test_orm_related_foo"."id" < %s
            )
            AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_binary_bin', '!=', False)])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related__foo_id"
                ON ("test_orm_related"."foo_id" = "test_orm_related__foo_id"."id")
            WHERE (
                "test_orm_related"."foo_id" IS NOT NULL
                AND "test_orm_related__foo_id"."id" IS NOT NULL
                AND EXISTS (
                    SELECT 1 FROM ir_attachment WHERE res_model = %s AND res_field = %s
                    AND res_id = "test_orm_related__foo_id"."id"
                )
            )
            AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_binary_att_sudo', '!=', False)])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related__foo_id"
                ON ("test_orm_related"."foo_id" = "test_orm_related__foo_id"."id")
            WHERE (
                "test_orm_related"."foo_id" IS NULL
                OR (
                    "test_orm_related"."foo_id" IS NOT NULL
                    AND "test_orm_related__foo_id"."id" IS NOT NULL
                    AND NOT EXISTS (
                        SELECT 1 FROM ir_attachment WHERE res_model = %s AND res_field = %s
                        AND res_id = "test_orm_related__foo_id"."id"
                    )
                )
            )
            AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_binary_att_sudo', '=', False)])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related__foo_id"
                ON ("test_orm_related"."foo_id" = "test_orm_related__foo_id"."id")
            WHERE (
                "test_orm_related"."foo_id" IS NOT NULL
                AND "test_orm_related__foo_id"."id" IS NOT NULL
                AND "test_orm_related__foo_id"."binary_bin" IS NOT NULL
            )
            AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_binary_bin_sudo', '!=', False)])

    def test_related_multi(self):
        model = self.env['test_orm.related'].with_user(self.env.ref('base.user_admin'))

        # warmup
        model.search([('foo_bar_name', '=', 'a')])
        model.search([('foo_bar_name_sudo', '=', 'a')])
        model.search([('foo_id_bar_name', '=', 'a')])
        model.search([('foo_bar_id_name', '=', 'a')])
        model.search([('foo_bar_sudo_id_name', '=', 'a')])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related__foo_id"
                ON ("test_orm_related"."foo_id" = "test_orm_related__foo_id"."id")
            LEFT JOIN "test_orm_related_bar" AS "test_orm_related__foo_id__bar_id"
                ON ("test_orm_related__foo_id"."bar_id" = "test_orm_related__foo_id__bar_id"."id")
            WHERE ("test_orm_related"."foo_id" IS NOT NULL
                AND "test_orm_related__foo_id"."id" IS NOT NULL
                AND ("test_orm_related__foo_id"."bar_id" IS NOT NULL
                AND "test_orm_related__foo_id__bar_id"."id" IS NOT NULL
                AND "test_orm_related__foo_id__bar_id"."name" IN %s
            ))
            AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_bar_name_sudo', '=', 'a')])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            WHERE "test_orm_related"."foo_id" IN (
                SELECT "test_orm_related_foo"."id"
                FROM "test_orm_related_foo"
                WHERE "test_orm_related_foo"."bar_id" IN (
                    SELECT "test_orm_related_bar"."id"
                    FROM "test_orm_related_bar"
                    WHERE "test_orm_related_bar"."name" IN %s
                    AND "test_orm_related_bar"."id" < %s
                )
                AND "test_orm_related_foo"."id" < %s
            )
            AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_bar_name', '=', 'a')])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            WHERE "test_orm_related"."foo_id" IN (
                SELECT "test_orm_related_foo"."id"
                FROM "test_orm_related_foo"
                WHERE "test_orm_related_foo"."bar_id" IN (
                    SELECT "test_orm_related_bar"."id"
                    FROM "test_orm_related_bar"
                    WHERE "test_orm_related_bar"."name" IN %s
                    AND "test_orm_related_bar"."id" < %s
                )
                AND "test_orm_related_foo"."id" < %s
            )
            AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_id_bar_name', '=', 'a')])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            WHERE "test_orm_related"."foo_id" IN (
                SELECT "test_orm_related_foo"."id"
                FROM "test_orm_related_foo"
                WHERE "test_orm_related_foo"."bar_id" IN (
                    SELECT "test_orm_related_bar"."id"
                    FROM "test_orm_related_bar"
                    WHERE "test_orm_related_bar"."name" IN %s
                    AND "test_orm_related_bar"."id" < %s
                )
                AND "test_orm_related_foo"."id" < %s
            )
            AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_bar_id_name', '=', 'a')])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related__foo_id"
                ON ("test_orm_related"."foo_id" = "test_orm_related__foo_id"."id")
            WHERE (
                "test_orm_related"."foo_id" IS NOT NULL
                AND "test_orm_related__foo_id"."id" IS NOT NULL
                AND "test_orm_related__foo_id"."bar_id" IN (
                    SELECT "test_orm_related_bar"."id"
                    FROM "test_orm_related_bar"
                    WHERE "test_orm_related_bar"."name" IN %s
                    AND "test_orm_related_bar"."id" < %s
                )
            )
            AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_bar_sudo_id_name', '=', 'a')])

    def test_related_through_one2many(self):
        model = self.env['test_orm.related_foo'].with_user(self.env.ref('base.user_admin'))

        # warmup
        model.search([('foo_names', '=', 'a')])
        model.search([('foo_names_sudo', '=', 'a')])

        with self.assertQueries(["""
            SELECT "test_orm_related_foo"."id"
            FROM "test_orm_related_foo"
            WHERE EXISTS (SELECT FROM(
                SELECT "test_orm_related"."foo_id" AS __inverse
                FROM "test_orm_related"
                WHERE (
                    "test_orm_related"."foo_id" IS NOT NULL
                    AND "test_orm_related"."name" IN %s
                ) AND "test_orm_related"."id" < %s
            ) AS __sub WHERE __inverse = "test_orm_related_foo"."id"
            ) AND "test_orm_related_foo"."id" < %s
            ORDER BY "test_orm_related_foo"."id"
        """]):
            model.search([('foo_names', '=', 'a')])

        with self.assertQueries(["""
            SELECT "test_orm_related_foo"."id"
            FROM "test_orm_related_foo"
            WHERE EXISTS (SELECT FROM(
                SELECT "test_orm_related"."foo_id" AS __inverse
                FROM "test_orm_related"
                WHERE (
                    "test_orm_related"."foo_id" IS NOT NULL
                    AND "test_orm_related"."name" IN %s
                )
            ) AS __sub WHERE __inverse = "test_orm_related_foo"."id"
            ) AND "test_orm_related_foo"."id" < %s
            ORDER BY "test_orm_related_foo"."id"
        """]):
            model.search([('foo_names_sudo', '=', 'a')])

    def test_related_through_many2many(self):
        model = self.env['test_orm.related_foo'].with_user(self.env.ref('base.user_admin'))

        # warmup
        model.search([('bar_names', '=', 'a')])
        model.search([('bar_names_sudo', '=', 'a')])

        with self.assertQueries(["""
            SELECT "test_orm_related_foo"."id"
            FROM "test_orm_related_foo"
            WHERE EXISTS (
                SELECT 1
                FROM "test_orm_related_bar_test_orm_related_foo_rel" AS "test_orm_related_foo__bar_ids"
                WHERE "test_orm_related_foo__bar_ids"."test_orm_related_foo_id" = "test_orm_related_foo"."id"
                AND "test_orm_related_foo__bar_ids"."test_orm_related_bar_id" IN (
                    SELECT "test_orm_related_bar"."id"
                    FROM "test_orm_related_bar"
                    WHERE ("test_orm_related_bar"."active" IS TRUE AND "test_orm_related_bar"."name" IN %s)
                    AND "test_orm_related_bar"."id" < %s
                )
            ) AND "test_orm_related_foo"."id" < %s
            ORDER BY "test_orm_related_foo"."id"
        """]):
            model.search([('bar_names', '=', 'a')])

        with self.assertQueries(["""
            SELECT "test_orm_related_foo"."id"
            FROM "test_orm_related_foo"
            WHERE EXISTS (
                SELECT 1
                FROM "test_orm_related_bar_test_orm_related_foo_rel" AS "test_orm_related_foo__bar_ids"
                WHERE "test_orm_related_foo__bar_ids"."test_orm_related_foo_id" = "test_orm_related_foo"."id"
                AND "test_orm_related_foo__bar_ids"."test_orm_related_bar_id" IN (
                    SELECT "test_orm_related_bar"."id"
                    FROM "test_orm_related_bar"
                    WHERE ("test_orm_related_bar"."active" IS TRUE AND "test_orm_related_bar"."name" IN %s)
                )
            ) AND "test_orm_related_foo"."id" < %s
            ORDER BY "test_orm_related_foo"."id"
        """]):
            model.search([('bar_names_sudo', '=', 'a')])

    def test_related_null(self):
        model = self.env['test_orm.related']

        # warmup
        model.search([('foo_name', '=', 'a')])
        model.search([('foo_name', '!=', 'a')])
        model.search([('foo_name', '=', False)])
        model.search([('foo_name', '!=', False)])
        model.search([('foo_name', 'in', ['a', 'b'])])
        model.search([('foo_name', 'not in', ['a', 'b'])])
        model.search([('foo_name', 'in', ['a', False])])
        model.search([('foo_name', 'not in', ['a', False])])
        model.search([('foo_name_sudo', '!=', 'a')])
        model.search([('foo_name_sudo', '=', False)])
        model.search([('foo_bar_name', '=', False)])
        model.search([('foo_bar_name', '!=', False)])
        model.search([('foo_bar_name_sudo', '=', False)])
        model.search([('foo_bar_name_sudo', '!=', False)])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related__foo_id"
            ON ("test_orm_related"."foo_id" = "test_orm_related__foo_id"."id")
            WHERE ("test_orm_related"."foo_id" IS NOT NULL
            AND "test_orm_related__foo_id"."id" IS NOT NULL
            AND "test_orm_related__foo_id"."name" IN %s)
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_name', '=', 'a')])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            WHERE NOT EXISTS (SELECT 1 FROM (SELECT "test_orm_related_foo"."id"
                    FROM "test_orm_related_foo"
                    WHERE "test_orm_related_foo"."name" IN %s
                    ) AS "test_orm_related__foo_id__exists"
                    WHERE "test_orm_related__foo_id__exists"."id" = "test_orm_related"."foo_id"
                )
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_name', '!=', 'a')])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related__foo_id"
            ON ("test_orm_related"."foo_id" = "test_orm_related__foo_id"."id")
            WHERE ("test_orm_related"."foo_id" IS NULL OR (
                "test_orm_related"."foo_id" IS NOT NULL
                AND "test_orm_related__foo_id"."id" IS NOT NULL
                AND ("test_orm_related__foo_id"."name" IN %s OR "test_orm_related__foo_id"."name" IS NULL)
            ))
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_name', '=', False)])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related__foo_id"
            ON ("test_orm_related"."foo_id" = "test_orm_related__foo_id"."id")
            WHERE ("test_orm_related"."foo_id" IS NOT NULL
            AND "test_orm_related__foo_id"."id" IS NOT NULL
            AND "test_orm_related__foo_id"."name" NOT IN %s)
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_name', '!=', False)])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related__foo_id"
            ON ("test_orm_related"."foo_id" = "test_orm_related__foo_id"."id")
            WHERE ("test_orm_related"."foo_id" IS NOT NULL
            AND "test_orm_related__foo_id"."id" IS NOT NULL
            AND "test_orm_related__foo_id"."name" IN %s)
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_name', 'in', ['a', 'b'])])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            WHERE NOT EXISTS (
                SELECT 1 FROM (
                    SELECT "test_orm_related_foo"."id"
                    FROM "test_orm_related_foo"
                    WHERE "test_orm_related_foo"."name" IN %s
                ) AS "test_orm_related__foo_id__exists"
                WHERE "test_orm_related__foo_id__exists"."id" = "test_orm_related"."foo_id"
            )
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_name', 'not in', ['a', 'b'])])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related__foo_id"
            ON ("test_orm_related"."foo_id" = "test_orm_related__foo_id"."id")
            WHERE ("test_orm_related"."foo_id" IS NULL OR (
                "test_orm_related"."foo_id" IS NOT NULL
                AND "test_orm_related__foo_id"."id" IS NOT NULL AND (
                    "test_orm_related__foo_id"."name" IN %s
                    OR "test_orm_related__foo_id"."name" IS NULL
                )
            ))
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_name', 'in', ['a', False])])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related__foo_id"
            ON ("test_orm_related"."foo_id" = "test_orm_related__foo_id"."id")
            WHERE (
                "test_orm_related"."foo_id" IS NOT NULL
                AND "test_orm_related__foo_id"."id" IS NOT NULL
                AND "test_orm_related__foo_id"."name" NOT IN %s
            )
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_name', 'not in', ['a', False])])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            WHERE NOT EXISTS (SELECT 1 FROM (SELECT "test_orm_related_foo"."id"
                FROM "test_orm_related_foo"
                WHERE "test_orm_related_foo"."name" IN %s
                ) AS "test_orm_related__foo_id__exists"
                WHERE "test_orm_related__foo_id__exists"."id" = "test_orm_related"."foo_id"
            )
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_name_sudo', '!=', 'a')])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related__foo_id"
                ON ("test_orm_related"."foo_id" = "test_orm_related__foo_id"."id")
            WHERE ("test_orm_related"."foo_id" IS NULL OR (
                "test_orm_related"."foo_id" IS NOT NULL
                AND "test_orm_related__foo_id"."id" IS NOT NULL AND (
                    "test_orm_related__foo_id"."name" IN %s
                    OR "test_orm_related__foo_id"."name" IS NULL
                )
            ))
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_name_sudo', '=', False)])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related__foo_id"
            ON ("test_orm_related"."foo_id" = "test_orm_related__foo_id"."id")
            LEFT JOIN "test_orm_related_bar" AS "test_orm_related__foo_id__bar_id"
            ON ("test_orm_related__foo_id"."bar_id" = "test_orm_related__foo_id__bar_id"."id")
            WHERE (
                "test_orm_related"."foo_id" IS NULL
                OR ("test_orm_related"."foo_id" IS NOT NULL
                    AND "test_orm_related__foo_id"."id" IS NOT NULL AND (
                    "test_orm_related__foo_id"."bar_id" IS NULL
                    OR ("test_orm_related__foo_id"."bar_id" IS NOT NULL
                        AND "test_orm_related__foo_id__bar_id"."id" IS NOT NULL AND (
                        "test_orm_related__foo_id__bar_id"."name" IN %s
                        OR "test_orm_related__foo_id__bar_id"."name" IS NULL
                    ))
                ))
            )
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_bar_name', '=', False)])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related__foo_id"
            ON ("test_orm_related"."foo_id" = "test_orm_related__foo_id"."id")
            LEFT JOIN "test_orm_related_bar" AS "test_orm_related__foo_id__bar_id"
            ON ("test_orm_related__foo_id"."bar_id" = "test_orm_related__foo_id__bar_id"."id")
            WHERE ("test_orm_related"."foo_id" IS NOT NULL
                AND "test_orm_related__foo_id"."id" IS NOT NULL AND (
                "test_orm_related__foo_id"."bar_id" IS NOT NULL
                AND "test_orm_related__foo_id__bar_id"."id" IS NOT NULL
                AND "test_orm_related__foo_id__bar_id"."name" NOT IN %s
            ))
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_bar_name', '!=', False)])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related__foo_id"
                ON ("test_orm_related"."foo_id" = "test_orm_related__foo_id"."id")
            LEFT JOIN "test_orm_related_bar" AS "test_orm_related__foo_id__bar_id"
                ON ("test_orm_related__foo_id"."bar_id" = "test_orm_related__foo_id__bar_id"."id")
            WHERE ("test_orm_related"."foo_id" IS NULL OR (
                "test_orm_related"."foo_id" IS NOT NULL
                AND "test_orm_related__foo_id"."id" IS NOT NULL AND (
                    "test_orm_related__foo_id"."bar_id" IS NULL
                    OR ("test_orm_related__foo_id"."bar_id" IS NOT NULL
                        AND "test_orm_related__foo_id__bar_id"."id" IS NOT NULL AND (
                        "test_orm_related__foo_id__bar_id"."name" IN %s
                        OR "test_orm_related__foo_id__bar_id"."name" IS NULL
                    ))
                )
            ))
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_bar_name_sudo', '=', False)])

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related__foo_id"
                ON ("test_orm_related"."foo_id" = "test_orm_related__foo_id"."id")
            LEFT JOIN "test_orm_related_bar" AS "test_orm_related__foo_id__bar_id"
                ON ("test_orm_related__foo_id"."bar_id" = "test_orm_related__foo_id__bar_id"."id")
            WHERE ("test_orm_related"."foo_id" IS NOT NULL
                AND "test_orm_related__foo_id"."id" IS NOT NULL AND (
                "test_orm_related__foo_id"."bar_id" IS NOT NULL
                AND "test_orm_related__foo_id__bar_id"."id" IS NOT NULL
                AND "test_orm_related__foo_id__bar_id"."name" NOT IN %s
            ))
            ORDER BY "test_orm_related"."id"
        """]):
            model.search([('foo_bar_name_sudo', '!=', False)])

    def test_related_inherited(self):
        model = self.env['test_orm.related_inherits'].with_user(self.env.ref('base.user_admin'))

        # warmup
        model.search([('name', '=', 'a')])
        model.search([('foo_name', '=', 'a')])
        model.search([('foo_name_sudo', '=', 'a')])
        model.search([('foo_bar_name', '=', 'a')])
        model.search([('foo_bar_name_sudo', '=', 'a')])

        # search on inherited fields
        with self.assertQueries(["""
            SELECT "test_orm_related_inherits"."id"
            FROM "test_orm_related_inherits"
            JOIN "test_orm_related" AS "test_orm_related_inherits__base_id"
                ON ("test_orm_related_inherits"."base_id" = "test_orm_related_inherits__base_id"."id")
            WHERE "test_orm_related_inherits__base_id"."name" IN %s
            AND "test_orm_related_inherits__base_id"."id" < %s
            ORDER BY "test_orm_related_inherits"."id"
        """]):
            model.search([('name', '=', 'a')])

        # search on inherited related fields
        with self.assertQueries(["""
            SELECT "test_orm_related_inherits"."id"
            FROM "test_orm_related_inherits"
            JOIN "test_orm_related" AS "test_orm_related_inherits__base_id"
                ON ("test_orm_related_inherits"."base_id" = "test_orm_related_inherits__base_id"."id")
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related_inherits__base_id__foo_id"
                ON ("test_orm_related_inherits__base_id"."foo_id" = "test_orm_related_inherits__base_id__foo_id"."id")
            WHERE (
                "test_orm_related_inherits__base_id"."foo_id" IS NOT NULL
                AND "test_orm_related_inherits__base_id__foo_id"."id" IS NOT NULL
                AND "test_orm_related_inherits__base_id__foo_id"."name" IN %s
            )
            AND "test_orm_related_inherits__base_id"."id" < %s
            ORDER BY "test_orm_related_inherits"."id"
        """]):
            model.search([('foo_name_sudo', '=', 'a')])

        with self.assertQueries(["""
            SELECT "test_orm_related_inherits"."id"
            FROM "test_orm_related_inherits"
            JOIN "test_orm_related" AS "test_orm_related_inherits__base_id"
                ON ("test_orm_related_inherits"."base_id" = "test_orm_related_inherits__base_id"."id")
            WHERE "test_orm_related_inherits__base_id"."foo_id" IN (
                SELECT "test_orm_related_foo"."id"
                FROM "test_orm_related_foo"
                WHERE "test_orm_related_foo"."name" IN %s
                AND "test_orm_related_foo"."id" < %s
            )
            AND "test_orm_related_inherits__base_id"."id" < %s
            ORDER BY "test_orm_related_inherits"."id"
        """]):
            model.search([('foo_name', '=', 'a')])

        with self.assertQueries(["""
            SELECT "test_orm_related_inherits"."id"
            FROM "test_orm_related_inherits"
            JOIN "test_orm_related" AS "test_orm_related_inherits__base_id"
                ON ("test_orm_related_inherits"."base_id" = "test_orm_related_inherits__base_id"."id")
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related_inherits__base_id__foo_id"
                ON ("test_orm_related_inherits__base_id"."foo_id" = "test_orm_related_inherits__base_id__foo_id"."id")
            LEFT JOIN "test_orm_related_bar" AS "test_orm_related_inherits__base_id__foo_id__bar_id"
                ON ("test_orm_related_inherits__base_id__foo_id"."bar_id" = "test_orm_related_inherits__base_id__foo_id__bar_id"."id")
            WHERE (
                "test_orm_related_inherits__base_id"."foo_id" IS NOT NULL
                AND "test_orm_related_inherits__base_id__foo_id"."id" IS NOT NULL
                AND ("test_orm_related_inherits__base_id__foo_id"."bar_id" IS NOT NULL
                    AND "test_orm_related_inherits__base_id__foo_id__bar_id"."id" IS NOT NULL
                    AND "test_orm_related_inherits__base_id__foo_id__bar_id"."name" IN %s
                )
            )
            AND "test_orm_related_inherits__base_id"."id" < %s
            ORDER BY "test_orm_related_inherits"."id"
        """]):
            model.search([('foo_bar_name_sudo', '=', 'a')])

        with self.assertQueries(["""
            SELECT "test_orm_related_inherits"."id"
            FROM "test_orm_related_inherits"
            JOIN "test_orm_related" AS "test_orm_related_inherits__base_id"
                ON ("test_orm_related_inherits"."base_id" = "test_orm_related_inherits__base_id"."id")
            WHERE "test_orm_related_inherits__base_id"."foo_id" IN (
                SELECT "test_orm_related_foo"."id"
                FROM "test_orm_related_foo"
                WHERE "test_orm_related_foo"."bar_id" IN (
                    SELECT "test_orm_related_bar"."id"
                    FROM "test_orm_related_bar"
                    WHERE "test_orm_related_bar"."name" IN %s
                    AND "test_orm_related_bar"."id" < %s
                )
                AND "test_orm_related_foo"."id" < %s
            )
            AND "test_orm_related_inherits__base_id"."id" < %s
            ORDER BY "test_orm_related_inherits"."id"
        """]):
            model.search([('foo_bar_name', '=', 'a')])


@tagged('at_install', '-post_install')
class TestSearchAccessOperator(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        discussion_model_id = cls.env['ir.model']._get('test_orm.discussion').id
        message_model_id = cls.env['ir.model']._get('test_orm.message').id
        group_id = cls.env.ref('base.group_user').id
        cls.env['ir.access'].search([('model_id', 'in', [discussion_model_id, message_model_id])]).unlink()
        cls.rules = cls.env['ir.access'].create([{
            'name': 'related',
            'model_id': discussion_model_id,
            'group_id': group_id,
            'operation': 'crud',
            'domain': "[('id', '<', 1000)]",
        }, {
            'name': 'related_foo',
            'model_id': message_model_id,
            'group_id': group_id,
            'operation': 'crud',
            'domain': "[('discussion', 'access', 'read')]",
        }])
        cls.model = cls.env['test_orm.discussion'].with_user(cls.env.ref('base.user_admin'))

    @warmup
    def test_query_access_operator(self):
        with self.assertQueries(["""
            SELECT "test_orm_discussion"."id"
            FROM "test_orm_discussion"
            WHERE EXISTS(SELECT FROM (
                SELECT "test_orm_message"."discussion" AS __inverse FROM "test_orm_message"
                WHERE ("test_orm_message"."active" IS TRUE AND "test_orm_message"."discussion" IS NOT NULL AND "test_orm_message"."name" ILIKE %s)
            ) AS __sub WHERE __inverse = "test_orm_discussion"."id")
            AND "test_orm_discussion"."id" < %s
            ORDER BY ...
        """]):
            self.model.search([('messages', 'ilike', 'ok')])

        messages = self.model.messages
        with self.assertQueries(["""
            SELECT "test_orm_message"."id"
            FROM "test_orm_message"
            LEFT JOIN "test_orm_discussion" AS "test_orm_message__discussion"
            ON ("test_orm_message"."discussion" = "test_orm_message__discussion"."id")
            WHERE "test_orm_message"."active" IS TRUE
            AND ("test_orm_message"."discussion" IS NOT NULL
                AND "test_orm_message__discussion"."id" IS NOT NULL
                AND "test_orm_message__discussion"."id" < %s)
            ORDER BY ...
        """]):
            messages.search([])


@tagged('at_install', '-post_install')
class TestSearchAny(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['ir.access'].create([{
            'name': 'related',
            'model_id': cls.env['ir.model']._get('test_orm.related').id,
            'operation': 'crud',
            'domain': "[('id', '<', 1000)]",
        }, {
            'name': 'related_foo',
            'model_id': cls.env['ir.model']._get('test_orm.related_foo').id,
            'operation': 'crud',
            'domain': "[('id', '<', 1000)]",
        }, {
            'name': 'related_bar',
            'model_id': cls.env['ir.model']._get('test_orm.related_bar').id,
            'operation': 'crud',
            'domain': "[('id', '<', 1000)]",
        }])

    def test_many2one_any(self):
        model = self.env['test_orm.related'].with_user(self.env.ref('base.user_admin'))

        # warmup
        model.search(Domain('foo_id', 'any', Domain('bar_id', 'any', Domain('name', '=', 'a'))))
        model.search(Domain('foo_id', 'any!', Domain('bar_id', 'any', Domain('name', '=', 'a'))))

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            WHERE "test_orm_related"."foo_id" IN (
                SELECT "test_orm_related_foo"."id"
                FROM "test_orm_related_foo"
                WHERE "test_orm_related_foo"."name" IN %s
                AND "test_orm_related_foo"."id" < %s
            ) AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search(Domain('foo_id', 'any', Domain('name', '=', 'a')))

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            WHERE "test_orm_related"."foo_id" IN (
                SELECT "test_orm_related_foo"."id"
                FROM "test_orm_related_foo"
                WHERE "test_orm_related_foo"."bar_id" IN (
                    SELECT "test_orm_related_bar"."id"
                    FROM "test_orm_related_bar"
                    WHERE "test_orm_related_bar"."name" IN %s
                    AND "test_orm_related_bar"."id" < %s
                ) AND "test_orm_related_foo"."id" < %s
            ) AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search(Domain('foo_id', 'any', Domain('bar_id', 'any', Domain('name', '=', 'a'))))

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related__foo_id"
                ON ("test_orm_related"."foo_id" = "test_orm_related__foo_id"."id")
            WHERE (
                "test_orm_related"."foo_id" IS NOT NULL
                AND "test_orm_related__foo_id"."id" IS NOT NULL
                AND "test_orm_related__foo_id"."name" IN %s
            ) AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search(Domain('foo_id', 'any!', Domain('name', '=', 'a')))

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            LEFT JOIN "test_orm_related_foo" AS "test_orm_related__foo_id"
                ON ("test_orm_related"."foo_id" = "test_orm_related__foo_id"."id")
            WHERE (
                "test_orm_related"."foo_id" IS NOT NULL
                AND "test_orm_related__foo_id"."id" IS NOT NULL
                AND "test_orm_related__foo_id"."bar_id" IN (
                    SELECT "test_orm_related_bar"."id"
                    FROM "test_orm_related_bar"
                    WHERE "test_orm_related_bar"."name" IN %s
                    AND "test_orm_related_bar"."id" < %s
                )
            ) AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search(Domain('foo_id', 'any!', Domain('bar_id', 'any', Domain('name', '=', 'a'))))

    def test_one2many_any(self):
        model = self.env['test_orm.related_foo'].with_user(self.env.ref('base.user_admin'))

        # warmup
        model.search(Domain('foo_ids', 'any', Domain('foo_id', 'any', Domain('name', '=', 'a'))))

        with self.assertQueries(["""
            SELECT "test_orm_related_foo"."id"
            FROM "test_orm_related_foo"
            WHERE EXISTS (SELECT FROM (
                SELECT "test_orm_related"."foo_id" AS __inverse
                FROM "test_orm_related"
                WHERE (
                    "test_orm_related"."foo_id" IS NOT NULL
                    AND "test_orm_related"."name" IN %s
                ) AND "test_orm_related"."id" < %s
            ) AS __sub WHERE __inverse = "test_orm_related_foo"."id"
            ) AND "test_orm_related_foo"."id" < %s
            ORDER BY "test_orm_related_foo"."id"
        """]):
            model.search(Domain('foo_ids', 'any', Domain('name', '=', 'a')))

        with self.assertQueries(["""
            SELECT "test_orm_related_foo"."id"
            FROM "test_orm_related_foo"
            WHERE EXISTS (SELECT FROM (
                SELECT "test_orm_related"."foo_id" AS __inverse
                FROM "test_orm_related"
                WHERE (
                    "test_orm_related"."foo_id" IS NOT NULL
                    AND "test_orm_related"."foo_id" IN (
                        SELECT "test_orm_related_foo"."id"
                        FROM "test_orm_related_foo"
                        WHERE "test_orm_related_foo"."name" IN %s
                        AND "test_orm_related_foo"."id" < %s
                    )
                ) AND "test_orm_related"."id" < %s
            ) AS __sub WHERE __inverse = "test_orm_related_foo"."id"
            ) AND "test_orm_related_foo"."id" < %s
            ORDER BY "test_orm_related_foo"."id"
        """]):
            model.search(Domain('foo_ids', 'any', Domain('foo_id', 'any', Domain('name', '=', 'a'))))

        with self.assertQueries(["""
            SELECT "test_orm_related_foo"."id"
            FROM "test_orm_related_foo"
            WHERE EXISTS (SELECT FROM (
                SELECT "test_orm_related"."foo_id" AS __inverse
                FROM "test_orm_related"
                WHERE (
                    "test_orm_related"."foo_id" IS NOT NULL
                    AND "test_orm_related"."name" IN %s
                )
            ) AS __sub WHERE __inverse = "test_orm_related_foo"."id"
            ) AND "test_orm_related_foo"."id" < %s
            ORDER BY "test_orm_related_foo"."id"
        """]):
            model.search(Domain('foo_ids', 'any!', Domain('name', '=', 'a')))

        with self.assertQueries(["""
            SELECT "test_orm_related_foo"."id"
            FROM "test_orm_related_foo"
            WHERE EXISTS (SELECT FROM (
                SELECT "test_orm_related"."foo_id" AS __inverse
                FROM "test_orm_related"
                WHERE (
                    "test_orm_related"."foo_id" IS NOT NULL
                    AND "test_orm_related"."foo_id" IN (
                        SELECT "test_orm_related_foo"."id"
                        FROM "test_orm_related_foo"
                        WHERE "test_orm_related_foo"."name" IN %s
                        AND "test_orm_related_foo"."id" < %s
                    )
                )
            ) AS __sub WHERE __inverse = "test_orm_related_foo"."id"
            ) AND "test_orm_related_foo"."id" < %s
            ORDER BY "test_orm_related_foo"."id"
        """]):
            model.search(Domain('foo_ids', 'any!', Domain('foo_id', 'any', Domain('name', '=', 'a'))))

    def test_many2many_any(self):
        model = self.env['test_orm.related'].with_user(self.env.ref('base.user_admin'))

        # warmup
        model.search(Domain('foo_ids', 'any', Domain('bar_id', 'any', Domain('name', '=', 'a'))))

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            WHERE EXISTS (
                SELECT 1
                FROM "test_orm_related_test_orm_related_foo_rel" AS "test_orm_related__foo_ids"
                WHERE "test_orm_related__foo_ids"."test_orm_related_id" = "test_orm_related"."id"
                AND "test_orm_related__foo_ids"."test_orm_related_foo_id" IN (
                    SELECT "test_orm_related_foo"."id"
                    FROM "test_orm_related_foo"
                    WHERE "test_orm_related_foo"."name" IN %s
                    AND "test_orm_related_foo"."id" < %s
                )
            ) AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search(Domain('foo_ids', 'any', Domain('name', '=', 'a')))

        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            WHERE EXISTS (
                SELECT 1
                FROM "test_orm_related_test_orm_related_foo_rel" AS "test_orm_related__foo_ids"
                WHERE "test_orm_related__foo_ids"."test_orm_related_id" = "test_orm_related"."id"
                AND "test_orm_related__foo_ids"."test_orm_related_foo_id" IN (
                    SELECT "test_orm_related_foo"."id"
                    FROM "test_orm_related_foo"
                    WHERE "test_orm_related_foo"."bar_id" IN (
                        SELECT "test_orm_related_bar"."id"
                        FROM "test_orm_related_bar"
                        WHERE "test_orm_related_bar"."name" IN %s
                        AND "test_orm_related_bar"."id" < %s
                    ) AND "test_orm_related_foo"."id" < %s
                )
            ) AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search(Domain('foo_ids', 'any', Domain('bar_id', 'any', Domain('name', '=', 'a'))))

    def test_x2many_any_id_query(self):
        model = self.env['test_orm.related'].with_user(self.env.ref('base.user_admin'))
        foo_query = model.env['test_orm.related_foo']._search(Domain('name', '=', 'a'), bypass_access=True)

        # warmup
        model.search(Domain('foo_ids', 'any', Domain('id', 'any!', foo_query)))

        # access rules on the comodel must be applied: comodel._search() is used
        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            WHERE EXISTS (
                SELECT 1
                FROM "test_orm_related_test_orm_related_foo_rel" AS "test_orm_related__foo_ids"
                WHERE "test_orm_related__foo_ids"."test_orm_related_id" = "test_orm_related"."id"
                AND "test_orm_related__foo_ids"."test_orm_related_foo_id" IN (
                    SELECT "test_orm_related_foo"."id"
                    FROM "test_orm_related_foo"
                    WHERE "test_orm_related_foo"."id" IN (
                        SELECT "test_orm_related_foo"."id"
                        FROM "test_orm_related_foo"
                        WHERE "test_orm_related_foo"."name" IN %s
                    ) AND "test_orm_related_foo"."id" < %s
                )
            ) AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search(Domain('foo_ids', 'any', Domain('id', 'any!', foo_query)))

        # no access rules, no active field, no override: the query is used as is
        with self.assertQueries(["""
            SELECT "test_orm_related"."id"
            FROM "test_orm_related"
            WHERE EXISTS (
                SELECT 1
                FROM "test_orm_related_test_orm_related_foo_rel" AS "test_orm_related__foo_ids"
                WHERE "test_orm_related__foo_ids"."test_orm_related_id" = "test_orm_related"."id"
                AND "test_orm_related__foo_ids"."test_orm_related_foo_id" IN (
                    SELECT "test_orm_related_foo"."id"
                    FROM "test_orm_related_foo"
                    WHERE "test_orm_related_foo"."name" IN %s
                )
            ) AND "test_orm_related"."id" < %s
            ORDER BY "test_orm_related"."id"
        """]):
            model.search(Domain('foo_ids', 'any!', Domain('id', 'any!', foo_query)))

        # the comodel has an active field: comodel._search() must filter on it
        model = self.env['test_orm.related_foo'].with_user(self.env.ref('base.user_admin'))
        bar_query = model.env['test_orm.related_bar']._search(Domain('name', '=', 'a'), active_test=False, bypass_access=True)
        model.search(Domain('bar_ids', 'any!', Domain('id', 'any!', bar_query)))
        with self.assertQueries(["""
            SELECT "test_orm_related_foo"."id"
            FROM "test_orm_related_foo"
            WHERE EXISTS (
                SELECT 1
                FROM "test_orm_related_bar_test_orm_related_foo_rel" AS "test_orm_related_foo__bar_ids"
                WHERE "test_orm_related_foo__bar_ids"."test_orm_related_foo_id" = "test_orm_related_foo"."id"
                AND "test_orm_related_foo__bar_ids"."test_orm_related_bar_id" IN (
                    SELECT "test_orm_related_bar"."id"
                    FROM "test_orm_related_bar"
                    WHERE (
                        "test_orm_related_bar"."active" IS TRUE
                        AND "test_orm_related_bar"."id" IN (
                            SELECT "test_orm_related_bar"."id"
                            FROM "test_orm_related_bar"
                            WHERE "test_orm_related_bar"."name" IN %s
                        )
                    )
                )
            ) AND "test_orm_related_foo"."id" < %s
            ORDER BY "test_orm_related_foo"."id"
        """]):
            model.search(Domain('bar_ids', 'any!', Domain('id', 'any!', bar_query)))

        # the comodel overrides _search(): comodel._search() must be called
        model = self.env['test_orm.related'].with_user(self.env.ref('base.user_admin'))
        Foo = model.env.registry['test_orm.related_foo']
        with patch.object(Foo, '_search', autospec=True, side_effect=Foo._search) as search:
            model.search(Domain('foo_ids', 'any!', Domain('id', 'any!', foo_query)))
            search.assert_called_once()


@tagged('at_install', '-post_install')
class TestAnyDomainSearchContext(TransactionCase):
    """A plain (field, 'in', ids) condition in the outer search domain
    should narrow the comodel scan of a nested `any` domain (e.g. an ir.rule
    like ('attachment_id.res_access_write', '=', True)), instead of falling
    back to scanning every candidate record.

    This needs a real ir.rule (not a plain `.search([(..., 'any', ...)])`
    call) because `search_domain` - the context key that carries the outer
    domain down to the `any` optimizer - is only ever populated in
    `BaseModel._search` while optimizing `sec_domain`, the security domain
    built from the model's ir.rule records.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.restricted_user = cls.env['res.users'].create({
            'name': 'Restricted user',
            'login': 'test_any_domain_search_context_user',
            'group_ids': [Command.set([cls.env.ref('base.group_user').id])],
        })

    def test_any_domain_search_context_narrows_scan(self):
        with self.subTest("res_access_read referenced"):
            self._test_any_domain_search_context_narrows_scan([('attachment_id.res_access_read', '=', True)])
        with self.subTest("access operator"):
            self._test_any_domain_search_context_narrows_scan([('attachment_id', 'access', 'read')])

    def _test_any_domain_search_context_narrows_scan(self, input_domain):
        partner = self.env.ref('base.main_partner')
        target = self.env['ir.attachment'].create({
            'name': 'target', 'res_model': 'res.partner', 'res_id': partner.id, 'raw': b'x',
        })
        link = self.env['test_orm.attachment_link'].create({'attachment_id': target.id})

        # dotted path -> decomposed into ('attachment_id', 'any', [...]),
        # exercising the code path described in the class docstring.
        model_id = self.env['ir.model']._get('test_orm.attachment_link').id
        self.env['ir.access'].search([('model_id', '=', model_id)]).unlink()
        self.env['ir.access'].create({
            'name': 'test any domain search context',
            'model_id': model_id,
            'domain': str(input_domain),
            'group_id': self.env.ref('base.group_user').id,
            'operation': 'r',
        })

        Attachment = self.registry['ir.attachment']
        original_res_access = Attachment._search_res_access

        def _search_res_access(s, operation, domain_operator):
            domain = s.env.context.get('search_domain')
            self.assertFalse(domain.is_true(), "search_domain is not constrained enough")
            return original_res_access(s, operation, domain_operator)

        with patch.object(Attachment, '_search_res_access', _search_res_access):
            restricted_user = self.restricted_user
            result = link.with_user(restricted_user).search(
                [('attachment_id', 'in', [target.id])],
            )
            self.assertEqual(result, link)

            link.invalidate_model()
            link.with_user(restricted_user).attachment_id  # just read it


@tagged('at_install', '-post_install')
class TestFlushSearch(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.model = cls.env['test_orm.city']
        cls.belgium, cls.france = cls.env['test_orm.country'].create([
            {'name': 'Belgium'}, {'name': 'France'},
        ])
        cls.brussels, cls.paris = cls.env['test_orm.city'].create([
            {'name': "Brussels", 'country_id': cls.belgium.id},
            {'name': "Paris", 'country_id': cls.france.id},
        ])

    def test_flush_fields_in_domain(self):
        id_type = self.env.registry.id_column_type[0]
        with self.assertQueries([f'''
            UPDATE "test_orm_city"
            SET "name" = "__tmp"."name"::"varchar",
                "write_date" = "__tmp"."write_date"::"timestamp",
                "write_uid" = "__tmp"."write_uid"::"{id_type}"
            FROM (VALUES %s) AS "__tmp"("id", "name", "write_date", "write_uid")
            WHERE "test_orm_city"."id" = "__tmp"."id"
        ''', '''
            SELECT "test_orm_city"."id"
            FROM "test_orm_city"
            WHERE "test_orm_city"."name" LIKE %s
            ORDER BY "test_orm_city"."id"
        ''']):
            self.brussels.name = "Bruxelles"
            self.model.search([('name', 'like', 'foo')], order='id')

    def test_flush_fields_in_subdomain(self):
        id_type = self.env.registry.id_column_type[0]
        with self.assertQueries([f'''
            UPDATE "test_orm_city"
            SET "country_id" = "__tmp"."country_id"::"{id_type}",
                "write_date" = "__tmp"."write_date"::"timestamp",
                "write_uid" = "__tmp"."write_uid"::"{id_type}"
            FROM (VALUES %s) AS "__tmp"("id", "country_id", "write_date", "write_uid")
            WHERE "test_orm_city"."id" = "__tmp"."id"
        ''', '''
            SELECT "test_orm_city"."id"
            FROM "test_orm_city"
            LEFT JOIN "test_orm_country" AS "test_orm_city__country_id"
            ON ("test_orm_city"."country_id" = "test_orm_city__country_id"."id")
            WHERE ("test_orm_city"."country_id" IS NOT NULL
                AND "test_orm_city__country_id"."id" IS NOT NULL
                AND "test_orm_city__country_id"."name" LIKE %s)
            ORDER BY "test_orm_city"."id"
        ''']):
            self.brussels.country_id = self.france
            self.model.search([('country_id.name', 'like', 'foo')], order='id')

        with self.assertQueries([f'''
            UPDATE "test_orm_country"
            SET "name" = "__tmp"."name"::"varchar",
                "write_date" = "__tmp"."write_date"::"timestamp",
                "write_uid" = "__tmp"."write_uid"::"{id_type}"
            FROM (VALUES %s) AS "__tmp"("id", "name", "write_date", "write_uid")
            WHERE "test_orm_country"."id" = "__tmp"."id"
        ''', '''
            SELECT "test_orm_city"."id"
            FROM "test_orm_city"
            LEFT JOIN "test_orm_country" AS "test_orm_city__country_id"
            ON ("test_orm_city"."country_id" = "test_orm_city__country_id"."id")
            WHERE ("test_orm_city"."country_id" IS NOT NULL
                AND "test_orm_city__country_id"."id" IS NOT NULL
                AND "test_orm_city__country_id"."name" LIKE %s)
            ORDER BY "test_orm_city"."id"
        ''']):
            self.belgium.name = "Belgique"
            self.model.search([('country_id.name', 'like', 'foo')], order='id')

    def test_flush_bypass_access_field_in_domain(self):
        id_type = self.env.registry.id_column_type[0]
        self.patch(self.env.registry['test_orm.city'].country_id, 'bypass_search_access', True)

        with self.assertQueries([f'''
            UPDATE "test_orm_city"
            SET "country_id" = "__tmp"."country_id"::"{id_type}",
                "write_date" = "__tmp"."write_date"::"timestamp",
                "write_uid" = "__tmp"."write_uid"::"{id_type}"
            FROM (VALUES %s) AS "__tmp"("id", "country_id", "write_date", "write_uid")
            WHERE "test_orm_city"."id" = "__tmp"."id"
        ''', '''
            SELECT "test_orm_city"."id"
            FROM "test_orm_city"
            LEFT JOIN "test_orm_country" AS "test_orm_city__country_id"
                ON ("test_orm_city"."country_id" = "test_orm_city__country_id"."id")
            WHERE ("test_orm_city"."country_id" IS NOT NULL
                AND "test_orm_city__country_id"."id" IS NOT NULL
                AND "test_orm_city__country_id"."name" LIKE %s)
            ORDER BY "test_orm_city"."id"
        ''']):
            self.brussels.country_id = self.france
            self.model.search([('country_id.name', 'like', 'foo')], order='id')

    def test_flush_inherited_field_in_domain(self):
        id_type = self.env.registry.id_column_type[0]
        payment = self.env['test_orm.payment'].create({})
        move = self.env['test_orm.move'].create({})

        with self.assertQueries([f'''
            UPDATE "test_orm_payment"
            SET "move_id" = "__tmp"."move_id"::"{id_type}",
                "write_date" = "__tmp"."write_date"::"timestamp",
                "write_uid" = "__tmp"."write_uid"::"{id_type}"
            FROM (VALUES %s) AS "__tmp"("id", "move_id", "write_date", "write_uid")
            WHERE "test_orm_payment"."id" = "__tmp"."id"
        ''', '''
            SELECT "test_orm_payment"."id"
            FROM "test_orm_payment"
            JOIN "test_orm_move" AS "test_orm_payment__move_id"
                ON ("test_orm_payment"."move_id" = "test_orm_payment__move_id"."id")
            WHERE "test_orm_payment__move_id"."tag_repeat" > %s
            ORDER BY "test_orm_payment"."id"
        ''']):
            payment.move_id = move
            payment.search([('tag_repeat', '>', 0)], order='id')

        with self.assertQueries([f'''
            UPDATE "test_orm_move"
            SET "tag_repeat" = "__tmp"."tag_repeat"::"int4",
                "write_date" = "__tmp"."write_date"::"timestamp",
                "write_uid" = "__tmp"."write_uid"::"{id_type}"
            FROM (VALUES %s) AS "__tmp"("id", "tag_repeat", "write_date", "write_uid")
            WHERE "test_orm_move"."id" = "__tmp"."id"
        ''', '''
            SELECT "test_orm_payment"."id"
            FROM "test_orm_payment"
            JOIN "test_orm_move" AS "test_orm_payment__move_id"
                ON ("test_orm_payment"."move_id" = "test_orm_payment__move_id"."id")
            WHERE "test_orm_payment__move_id"."tag_repeat" > %s
            ORDER BY "test_orm_payment"."id"
        ''']):
            payment.move_id.tag_repeat = 1
            payment.search([('tag_repeat', '>', 0)], order='id')

    def test_flush_fields_in_access_rules(self):
        id_type = self.env.registry.id_column_type[0]
        model = self.model.with_user(self.env.ref('base.user_admin'))
        self.env['ir.access'].create({
            'name': 'city_rule',
            'model_id': self.env['ir.model']._get(model._name).id,
            'operation': 'crud',
            'domain': "[('name', 'like', 'a')]",
        })
        model.search([])

        with self.assertQueries([f'''
            UPDATE "test_orm_city"
            SET "name" = "__tmp"."name"::"varchar",
                "write_date" = "__tmp"."write_date"::"timestamp",
                "write_uid" = "__tmp"."write_uid"::"{id_type}"
            FROM (VALUES %s) AS "__tmp"("id", "name", "write_date", "write_uid")
            WHERE "test_orm_city"."id" = "__tmp"."id"
        ''', '''
            SELECT "test_orm_city"."id"
            FROM "test_orm_city"
            WHERE "test_orm_city"."id" IN %s AND "test_orm_city"."name" LIKE %s
            ORDER BY "test_orm_city"."id"
        ''']):
            self.brussels.name = "Bruxelles"
            model.search([('id', '=', self.paris.id)], order='id')

    def test_flush_fields_in_order(self):
        id_type = self.env.registry.id_column_type[0]
        with self.assertQueries([f'''
            UPDATE "test_orm_city"
            SET "name" = "__tmp"."name"::"varchar",
                "write_date" = "__tmp"."write_date"::"timestamp",
                "write_uid" = "__tmp"."write_uid"::"{id_type}"
            FROM (VALUES %s) AS "__tmp"("id", "name", "write_date", "write_uid")
            WHERE "test_orm_city"."id" = "__tmp"."id"
        ''', '''
            SELECT "test_orm_city"."id"
            FROM "test_orm_city"
            WHERE "test_orm_city"."id" IN %s
            ORDER BY "test_orm_city"."name", "test_orm_city"."id"
        ''']):
            self.brussels.name = "Bruxelles"
            self.model.search([('id', '=', self.paris.id)], order='name, id')

        # test indirect fields, when ordering by many2one field
        with self.assertQueries([f'''
            UPDATE "test_orm_country"
            SET "name" = "__tmp"."name"::"varchar",
                "write_date" = "__tmp"."write_date"::"timestamp",
                "write_uid" = "__tmp"."write_uid"::"{id_type}"
            FROM (VALUES %s) AS "__tmp"("id", "name", "write_date", "write_uid")
            WHERE "test_orm_country"."id" = "__tmp"."id"
        ''', '''
            SELECT "test_orm_city"."id"
            FROM "test_orm_city"
            LEFT JOIN "test_orm_country" AS "test_orm_city__country_id"
                ON ("test_orm_city"."country_id" = "test_orm_city__country_id"."id")
            WHERE "test_orm_city"."id" IN %s
            ORDER BY "test_orm_city__country_id"."name",
                    "test_orm_city__country_id"."id",
                    "test_orm_city"."id"
        ''']):
            self.belgium.name = "Belgique"
            self.model.search([('id', '=', self.paris.id)], order='country_id, id')

        with self.assertQueries([f'''
            UPDATE "test_orm_city"
            SET "country_id" = "__tmp"."country_id"::"{id_type}",
                "write_date" = "__tmp"."write_date"::"timestamp",
                "write_uid" = "__tmp"."write_uid"::"{id_type}"
            FROM (VALUES %s) AS "__tmp"("id", "country_id", "write_date", "write_uid")
            WHERE "test_orm_city"."id" = "__tmp"."id"
        ''', '''
            SELECT "test_orm_city"."id"
            FROM "test_orm_city"
            LEFT JOIN "test_orm_country" AS "test_orm_city__country_id"
                ON ("test_orm_city"."country_id" = "test_orm_city__country_id"."id")
            WHERE "test_orm_city"."id" IN %s
            ORDER BY "test_orm_city__country_id"."name",
                    "test_orm_city__country_id"."id",
                    "test_orm_city"."id"
        ''']):
            self.brussels.country_id = self.france
            self.model.search([('id', '=', self.paris.id)], order='country_id, id')

    def test_do_not_flush_fields_to_fetch(self):
        id_type = self.env.registry.id_column_type[0]
        with self.assertQueries(['''
            SELECT "test_orm_city"."id", "test_orm_city"."name"
            FROM "test_orm_city"
            WHERE "test_orm_city"."id" IN %s
            ORDER BY "test_orm_city"."id"
        '''], flush=False):
            self.brussels.name = "Bruxelles"
            self.model.search_fetch([('id', '=', self.brussels.id)], ['name'], order='id')

        # except when the field appears in another clause
        with self.assertQueries([f'''
            UPDATE "test_orm_city"
            SET "name" = "__tmp"."name"::"varchar",
                "write_date" = "__tmp"."write_date"::"timestamp",
                "write_uid" = "__tmp"."write_uid"::"{id_type}"
            FROM (VALUES %s) AS "__tmp"("id", "name", "write_date", "write_uid")
            WHERE "test_orm_city"."id" = "__tmp"."id"
        ''', '''
            SELECT "test_orm_city"."id", "test_orm_city"."name"
            FROM "test_orm_city"
            WHERE "test_orm_city"."name" LIKE %s
            ORDER BY "test_orm_city"."id"
        '''], flush=False):
            self.brussels.name = "Brussel"
            self.model.search_fetch([('name', 'like', 'Brussel')], ['name'], order='id')

        with self.assertQueries([f'''
            UPDATE "test_orm_city"
            SET "name" = "__tmp"."name"::"varchar",
                "write_date" = "__tmp"."write_date"::"timestamp",
                "write_uid" = "__tmp"."write_uid"::"{id_type}"
            FROM (VALUES %s) AS "__tmp"("id", "name", "write_date", "write_uid")
            WHERE "test_orm_city"."id" = "__tmp"."id"
        ''', '''
            SELECT "test_orm_city"."id", "test_orm_city"."name"
            FROM "test_orm_city"
            WHERE "test_orm_city"."id" IN %s
            ORDER BY "test_orm_city"."name"
        '''], flush=False):
            self.brussels.name = "Brüsel"
            self.model.search_fetch([('id', '=', self.brussels.id)], ['name'], order='name')

    def test_search_fetch_prefetchable(self):
        self.assertEqual(
            {field.name for field in self.model._fields.values() if field.prefetch is True},
            {'name', 'country_id', 'create_uid', 'create_date', 'write_uid', 'write_date'},
        )

        with self.assertQueries(['''
            SELECT "test_orm_city"."id", "test_orm_city"."name", "test_orm_city"."country_id",
                   "test_orm_city"."create_uid", "test_orm_city"."create_date",
                   "test_orm_city"."write_uid", "test_orm_city"."write_date"
            FROM "test_orm_city"
            WHERE "test_orm_city"."id" IN %s
            ORDER BY "test_orm_city"."id"
        ''']):
            self.model.search_fetch([('id', '=', self.brussels.id)], order='id')

    def test_depends_with_view_model(self):
        parent = self.env['test_orm.any.parent'].create({'name': 'parent'})
        child = self.env['test_orm.any.child'].create({
            'parent_id': parent.id,
            'quantity': 10,
            'tag_ids': [Command.create({'name': 'tag1'})],
        })

        self.assertEqual(self.env['test_orm.custom.view'].search([]).sum_quantity, 10)
        # _depends doesn't invalidate the cache of the model, should it ?
        self.env['test_orm.custom.view'].invalidate_model()
        child.quantity = 25
        self.assertEqual(self.env['test_orm.custom.view'].search([]).sum_quantity, 25)

    def test_depends_with_table_sql_model(self):
        parent = self.env['test_orm.any.parent'].create({'name': 'parent'})
        child = self.env['test_orm.any.child'].create({
            'parent_id': parent.id,
            'quantity': 10,
            'tag_ids': [Command.create({'name': 'tag1'})],
        })

        self.assertEqual(self.env['test_orm.custom.table_query_sql'].search([]).sum_quantity, 10)
        # _depends doesn't invalidate the cache of the model, should it ?
        self.env['test_orm.custom.table_query_sql'].invalidate_model()
        child.quantity = 25
        self.assertEqual(self.env['test_orm.custom.table_query_sql'].search([]).sum_quantity, 25)


@tagged('at_install', '-post_install')
class TestDatePartNumber(TransactionExpressionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.person = cls.env["test_orm.person"].create({"name": "that person", "birthday": "1990-02-09"})
        cls.lesson = cls.env["test_orm.lesson"].create({"teacher_id": cls.person.id, "attendee_ids": [(4, cls.person.id)]})

    def test_basic_cases(self):
        Person = self.env["test_orm.person"].with_context(active_test=False)
        with self.assertQueries(["""
            SELECT "test_orm_person"."id"
            FROM "test_orm_person"
            WHERE date_part(%s, "test_orm_person"."birthday") IN %s
            ORDER BY "test_orm_person"."id"
        """]):
            result = Person.search([('birthday.month_number', '=', '2')])
            self.assertEqual(result, self.person)

        with self.assertQueries(["""
            SELECT "test_orm_person"."id"
            FROM "test_orm_person"
            WHERE date_part(%s, "test_orm_person"."birthday") IN %s
            ORDER BY "test_orm_person"."id"
        """]):
            result = Person.search([('birthday.quarter_number', '=', '1')])
            self.assertEqual(result, self.person)

        with self.assertQueries(["""
            SELECT "test_orm_person"."id"
            FROM "test_orm_person"
            WHERE date_part(%s, "test_orm_person"."birthday") IN %s
            ORDER BY "test_orm_person"."id"
        """]):
            result = Person.search([('birthday.iso_week_number', '=', '6')])
            self.assertEqual(result, self.person)

    def test_datetime_filtered(self):
        Person = self.env["test_orm.person"].with_context(active_test=False)
        self.assertEqual(self._search(Person, [('birthday.month_number', '=', 2)]), self.person)

    def test_quarter_number_filtered(self):
        Model = self.env['test_orm.mixed'].with_context(tz='UTC')
        records = Model.create([
            {'date': f'2026-{month:02d}-15', 'moment': f'2026-{month:02d}-15 12:00:00'}
            for month in range(1, 13)
        ])
        empty = Model.create({})
        for field_name in ('date', 'moment'):
            for quarter in range(1, 5):
                with self.subTest(field=field_name, quarter=quarter):
                    domain = [
                        ('id', 'in', (records + empty).ids),
                        (f'{field_name}.quarter_number', '=', quarter),
                    ]
                    self.assertEqual(self._search(Model, domain), records[(quarter - 1) * 3:quarter * 3])

    def test_day_of_week_filtered(self):
        Model = self.env['test_orm.mixed'].with_context(tz='UTC')
        records = Model.create([
            {'date': f'2026-07-{day}', 'moment': f'2026-07-{day} 12:00:00'}
            for day in range(12, 19)
        ])
        empty = Model.create({})
        for field_name in ('date', 'moment'):
            for weekday in range(7):
                with self.subTest(field=field_name, weekday=weekday):
                    domain = [
                        ('id', 'in', (records + empty).ids),
                        (field_name, '!=', False),
                        (f'{field_name}.day_of_week', '=', weekday),
                    ]
                    self.assertEqual(self._search(Model, domain), records[weekday])

    def test_many2one(self):
        result = self._search(self.env["test_orm.lesson"], [('teacher_id.birthday.month_number', '=', 2)])
        self.assertEqual(result, self.lesson)

    def test_many2many(self):
        result = self._search(self.env["test_orm.lesson"], [('attendee_ids.birthday.month_number', '=', 2)])
        self.assertEqual(result, self.lesson)

    def test_related_field(self):
        result = self._search(self.env["test_orm.lesson"], [('teacher_birthdate.month_number', '=', 2)])
        self.assertEqual(result, self.lesson)

    def test_inherit(self):
        account = self.env["test_orm.person.account"].create({"person_id": self.person.id, "activation_date": "2020-03-09"})

        result = self._search(self.env["test_orm.person.account"], [('activation_date.quarter_number', '=', 1)])
        self.assertEqual(result, account)

        result = self._search(self.env["test_orm.person.account"], [('person_id.birthday.month_number', '=', 2)])
        self.assertEqual(result, account)


@tagged('at_install', '-post_install')
class TestBinarySearch(TransactionExpressionCase):
    def test_binary_search(self):
        binary_value = BinaryBytes(b'content', filename='test')
        binary_value_noname = BinaryBytes(b'nocontent')
        record = self.env['test_orm.mixed'].create({
            'binary_with_attachment': binary_value,
            'binary_without_attachment': binary_value,
        })
        record_noname = record.create({
            'binary_with_attachment': binary_value_noname,
            'binary_without_attachment': binary_value_noname,
        })
        empty = record.create({})
        records = record + record_noname + empty

        for field_name in ('binary_with_attachment', 'binary_without_attachment'):
            with self.subTest("per field", field=field_name):
                has_att = field_name == 'binary_with_attachment'
                res = self._search(record, [(field_name, '=', False)])
                self.assertEqual(res & records, empty)

                res = self._search(record, [(f'{field_name}.size', '>', 0)])
                self.assertEqual(res & records, record + record_noname)

                res = self._search(record, [(f'{field_name}.size', '=', 0)])
                self.assertEqual(res & records, empty)

                res = self._search(record, [(f'{field_name}.filename', 'like', 't%')])
                self.assertEqual(res & records, record if has_att else record.browse())

                with self.assertRaises(ValueError):
                    record.search([(field_name, '=', binary_value)])

                with self.assertRaises(ValueError):
                    self._search(record, [(field_name, 'like', 't%')])


@tagged('at_install', '-post_install')
class TestNonIntId(TransactionCase):
    def test_query_non_int(self):
        records = self.env['test_orm.view.str.id'].search([('name', '=', 'test')])
        self.assertEqual(records.id, 'hello')
        records.invalidate_model()
        self.assertEqual(records.name, 'test')

    def test_query_non_int_read_group(self):
        result = self.env['test_orm.view.str.id']._read_group([], ['name'], ['__count'])
        self.assertEqual(result, [('test', 1)])


@tagged('at_install', '-post_install')
class TestMany2oneJoin(TransactionCase):
    def _walk_plan(self, plan, predicate):
        if predicate(plan):
            yield plan
        for subplan in plan.get('Plans', []):
            yield from self._walk_plan(subplan, predicate)

    def test_many2one_single_join_on_required_field(self):
        self.assertTrue(self.registry['test_orm.search.top_rel'].mid_rel_req_id.required)

        # Since `top_rel.mid_rel_req_id` is required, it should use a JOIN.
        with self.assertQueries(["""
              SELECT "test_orm_search_top_rel"."id"
                FROM "test_orm_search_top_rel"
                JOIN "test_orm_search_mid_rel" AS "test_orm_search_top_rel__mid_rel_req_id"
                  ON ("test_orm_search_top_rel"."mid_rel_req_id" = "test_orm_search_top_rel__mid_rel_req_id"."id")
               WHERE "test_orm_search_top_rel__mid_rel_req_id"."name" LIKE %s
            ORDER BY "test_orm_search_top_rel"."id"
        """]):
            self.env['test_orm.search.top_rel'].search([('mid_rel_req_id.name', 'like', 'test')])

    def test_many2one_single_join_on_optional_field(self):
        self.assertFalse(self.registry['test_orm.search.top_rel'].mid_rel_id.required)

        # Since `top_rel.mid_rel_id` is optional, it should use a JOIN.
        with self.assertQueries(["""
               SELECT "test_orm_search_top_rel"."id"
                 FROM "test_orm_search_top_rel"
            LEFT JOIN "test_orm_search_mid_rel" AS "test_orm_search_top_rel__mid_rel_id"
                   ON ("test_orm_search_top_rel"."mid_rel_id" = "test_orm_search_top_rel__mid_rel_id"."id")
                WHERE ("test_orm_search_top_rel"."mid_rel_id" IS NOT NULL
                  AND "test_orm_search_top_rel__mid_rel_id"."id" IS NOT NULL
                  AND "test_orm_search_top_rel__mid_rel_id"."name" LIKE %s)
             ORDER BY "test_orm_search_top_rel"."id"
        """]):
            self.env['test_orm.search.top_rel'].search([('mid_rel_id.name', 'like', 'test')])

    def test_many2one_single_join_on_optional_field_in_or(self):
        self.assertFalse(self.registry['test_orm.search.top_rel'].mid_rel_id.required)

        # In an OR, the null-rejecting checks stay inside the relation branch.
        with self.assertQueries(["""
               SELECT "test_orm_search_top_rel"."id"
                 FROM "test_orm_search_top_rel"
            LEFT JOIN "test_orm_search_mid_rel" AS "test_orm_search_top_rel__mid_rel_id"
                   ON ("test_orm_search_top_rel"."mid_rel_id" = "test_orm_search_top_rel__mid_rel_id"."id")
                WHERE ("test_orm_search_top_rel"."id" IN %s
                   OR ("test_orm_search_top_rel"."mid_rel_id" IS NOT NULL
                  AND "test_orm_search_top_rel__mid_rel_id"."id" IS NOT NULL
                  AND "test_orm_search_top_rel__mid_rel_id"."name" LIKE %s))
             ORDER BY "test_orm_search_top_rel"."id"
        """]):
            self.env['test_orm.search.top_rel'].search(['|', ('mid_rel_id.name', 'like', 'test'), ('id', '=', 0)])

    def test_many2one_double_join_on_req_fields(self):
        self.assertTrue(self.registry['test_orm.search.top_rel'].mid_rel_req_id.required)
        self.assertTrue(self.registry['test_orm.search.mid_rel'].bot_rel_req_id.required)

        # Since both `rop_rel.mid_rel_req_id` and `mid_rel.bot_rel_req_id` are required, it should use JOIN twice.
        with self.assertQueries(["""
              SELECT "test_orm_search_top_rel"."id"
                FROM "test_orm_search_top_rel"
                JOIN "test_orm_search_mid_rel" AS "test_orm_search_top_rel__mid_rel_req_id"
                  ON ("test_orm_search_top_rel"."mid_rel_req_id" = "test_orm_search_top_rel__mid_rel_req_id"."id")
                JOIN "test_orm_search_bot_rel" AS "test_orm_search_top_rel__mid_rel_req_id__bot_rel_req_id"
                  ON ("test_orm_search_top_rel__mid_rel_req_id"."bot_rel_req_id" = "test_orm_search_top_rel__mid_rel_req_id__bot_rel_req_id"."id")
               WHERE "test_orm_search_top_rel__mid_rel_req_id__bot_rel_req_id"."name" ILIKE %s
            ORDER BY "test_orm_search_top_rel"."id"
        """]):
            self.env['test_orm.search.top_rel'].search([('mid_rel_req_id.bot_rel_req_id.name', 'ilike', 'test')])

    def test_many2one_double_join_on_mixed_fields(self):
        self.assertTrue(self.registry['test_orm.search.top_rel'].mid_rel_req_id.required)
        self.assertFalse(self.registry['test_orm.search.mid_rel'].bot_rel_id.required)

        # Since `top_rel.mid_rel_req_id` is required and `mid_rel.bot_rel_id` is optional,
        # it should use a JOIN and then a LEFT JOIN.
        with self.assertQueries(["""
               SELECT "test_orm_search_top_rel"."id"
                 FROM "test_orm_search_top_rel"
                 JOIN "test_orm_search_mid_rel" AS "test_orm_search_top_rel__mid_rel_req_id"
                   ON ("test_orm_search_top_rel"."mid_rel_req_id" = "test_orm_search_top_rel__mid_rel_req_id"."id")
            LEFT JOIN "test_orm_search_bot_rel" AS "test_orm_search_top_rel__mid_rel_req_id__bot_rel_id"
                   ON ("test_orm_search_top_rel__mid_rel_req_id"."bot_rel_id" = "test_orm_search_top_rel__mid_rel_req_id__bot_rel_id"."id")
                WHERE ("test_orm_search_top_rel__mid_rel_req_id"."bot_rel_id" IS NOT NULL
                  AND "test_orm_search_top_rel__mid_rel_req_id__bot_rel_id"."id" IS NOT NULL
                  AND "test_orm_search_top_rel__mid_rel_req_id__bot_rel_id"."name" ILIKE %s)
             ORDER BY "test_orm_search_top_rel"."id"
        """]):
            self.env['test_orm.search.top_rel'].search([('mid_rel_req_id.bot_rel_id.name', 'ilike', 'test')])

        self.assertFalse(self.registry['test_orm.search.top_rel'].mid_rel_id.required)
        self.assertTrue(self.registry['test_orm.search.mid_rel'].bot_rel_req_id.required)

        # Since `top_rel.mid_rel_id` is optional and `mid_rel.bot_rel_req_id` is required,
        # it should use LEFT JOIN twice as we can not optimize the second LEFT JOIN to JOIN.
        # See commit odoo/odoo#239467
        # Instead, NULLs are rejected on the second joined table, so that PostgreSQL
        # can reduce it to an INNER JOIN.
        with self.assertQueries(["""
               SELECT "test_orm_search_top_rel"."id"
                 FROM "test_orm_search_top_rel"
            LEFT JOIN "test_orm_search_mid_rel" AS "test_orm_search_top_rel__mid_rel_id"
                   ON ("test_orm_search_top_rel"."mid_rel_id" = "test_orm_search_top_rel__mid_rel_id"."id")
            LEFT JOIN "test_orm_search_bot_rel" AS "test_orm_search_top_rel__mid_rel_id__bot_rel_req_id"
                   ON ("test_orm_search_top_rel__mid_rel_id"."bot_rel_req_id" = "test_orm_search_top_rel__mid_rel_id__bot_rel_req_id"."id")
                WHERE ("test_orm_search_top_rel"."mid_rel_id" IS NOT NULL
                  AND "test_orm_search_top_rel__mid_rel_id"."id" IS NOT NULL
                  AND ("test_orm_search_top_rel__mid_rel_id__bot_rel_req_id"."id" IS NOT NULL
                      AND "test_orm_search_top_rel__mid_rel_id__bot_rel_req_id"."name" ILIKE %s))
             ORDER BY "test_orm_search_top_rel"."id"
        """]):
            self.env['test_orm.search.top_rel'].search([('mid_rel_id.bot_rel_req_id.name', 'ilike', 'test')])

    def test_many2one_double_join_on_optional_fields(self):
        self.assertFalse(self.registry['test_orm.search.top_rel'].mid_rel_id.required)
        self.assertFalse(self.registry['test_orm.search.mid_rel'].bot_rel_id.required)

        # Since both `top_rel.mid_rel_id` and `mid_rel.bot_rel_id` are optional, it should use LEFT JOIN twice.
        with self.assertQueries(["""
               SELECT "test_orm_search_top_rel"."id"
                 FROM "test_orm_search_top_rel"
            LEFT JOIN "test_orm_search_mid_rel" AS "test_orm_search_top_rel__mid_rel_id"
                   ON ("test_orm_search_top_rel"."mid_rel_id" = "test_orm_search_top_rel__mid_rel_id"."id")
            LEFT JOIN "test_orm_search_bot_rel" AS "test_orm_search_top_rel__mid_rel_id__bot_rel_id"
                   ON ("test_orm_search_top_rel__mid_rel_id"."bot_rel_id" = "test_orm_search_top_rel__mid_rel_id__bot_rel_id"."id")
                WHERE ("test_orm_search_top_rel"."mid_rel_id" IS NOT NULL
                  AND "test_orm_search_top_rel__mid_rel_id"."id" IS NOT NULL
                  AND ("test_orm_search_top_rel__mid_rel_id"."bot_rel_id" IS NOT NULL
                      AND "test_orm_search_top_rel__mid_rel_id__bot_rel_id"."id" IS NOT NULL
                      AND "test_orm_search_top_rel__mid_rel_id__bot_rel_id"."name" ILIKE %s))
             ORDER BY "test_orm_search_top_rel"."id"
        """]):
            self.env['test_orm.search.top_rel'].search([('mid_rel_id.bot_rel_id.name', 'ilike', 'test')])

    def test_positive_filter_promotes_left_join_to_inner_join(self):
        self.assertFalse(self.registry['test_orm.search.top_rel'].mid_rel_id.required)

        query = self.env['test_orm.search.top_rel']._search(
            [('mid_rel_id.name', 'not like', 'test')],
        ).select()
        explain = SQL('EXPLAIN (FORMAT JSON) %s', query)

        with self.assertQueries(["""
              EXPLAIN (FORMAT JSON)
               SELECT "test_orm_search_top_rel"."id"
                 FROM "test_orm_search_top_rel"
            LEFT JOIN "test_orm_search_mid_rel" AS "test_orm_search_top_rel__mid_rel_id"
                   ON ("test_orm_search_top_rel"."mid_rel_id" = "test_orm_search_top_rel__mid_rel_id"."id")
                WHERE ("test_orm_search_top_rel"."mid_rel_id" IS NOT NULL
                  AND "test_orm_search_top_rel__mid_rel_id"."id" IS NOT NULL
                  AND ("test_orm_search_top_rel__mid_rel_id"."name" NOT LIKE %s
                   OR "test_orm_search_top_rel__mid_rel_id"."name" IS NULL))
        """]):
            self.env.cr.execute(explain)

        plan = self.env.cr.fetchone()[0][0]['Plan']
        left_joins = self._walk_plan(plan, lambda node: node.get('Join Type') == 'Left')
        self.assertFalse(any(left_joins))

    def test_positive_filter_promotes_left_join_to_inner_join_on_required_field(self):
        self.assertFalse(self.registry['test_orm.search.top_rel'].mid_rel_id.required)
        self.assertTrue(self.registry['test_orm.search.mid_rel'].bot_rel_req_id.required)

        # `mid_rel.bot_rel_req_id` is required, but it is joined from a LEFT
        # JOINed table, so it stays a LEFT JOIN. The condition on its name
        # accepts NULLs, so rejecting NULLs on its id is necessary for
        # PostgreSQL to reduce it to an INNER JOIN.
        query = self.env['test_orm.search.top_rel']._search(
            [('mid_rel_id.bot_rel_req_id.name', 'not like', 'test')],
        ).select()
        explain = SQL('EXPLAIN (FORMAT JSON) %s', query)

        with self.assertQueries(["""
              EXPLAIN (FORMAT JSON)
               SELECT "test_orm_search_top_rel"."id"
                 FROM "test_orm_search_top_rel"
            LEFT JOIN "test_orm_search_mid_rel" AS "test_orm_search_top_rel__mid_rel_id"
                   ON ("test_orm_search_top_rel"."mid_rel_id" = "test_orm_search_top_rel__mid_rel_id"."id")
            LEFT JOIN "test_orm_search_bot_rel" AS "test_orm_search_top_rel__mid_rel_id__bot_rel_req_id"
                   ON ("test_orm_search_top_rel__mid_rel_id"."bot_rel_req_id" = "test_orm_search_top_rel__mid_rel_id__bot_rel_req_id"."id")
                WHERE ("test_orm_search_top_rel"."mid_rel_id" IS NOT NULL
                  AND "test_orm_search_top_rel__mid_rel_id"."id" IS NOT NULL
                  AND ("test_orm_search_top_rel__mid_rel_id__bot_rel_req_id"."id" IS NOT NULL
                      AND ("test_orm_search_top_rel__mid_rel_id__bot_rel_req_id"."name" NOT LIKE %s
                       OR "test_orm_search_top_rel__mid_rel_id__bot_rel_req_id"."name" IS NULL)))
        """]):
            self.env.cr.execute(explain)

        plan = self.env.cr.fetchone()[0][0]['Plan']
        outer_joins = self._walk_plan(plan, lambda node: node.get('Join Type') in ('Left', 'Right'))
        self.assertFalse(any(outer_joins))

    def test_null_accepting_filter_no_left_join_promotion(self):
        self.assertFalse(self.registry['test_orm.search.top_rel'].mid_rel_id.required)

        query = self.env['test_orm.search.top_rel']._search(
            ['|', ('mid_rel_id', '=', False), ('mid_rel_id.name', '=', False)],
        ).select()
        explain = SQL('EXPLAIN (FORMAT JSON) %s', query)

        with self.assertQueries(["""
              EXPLAIN (FORMAT JSON)
               SELECT "test_orm_search_top_rel"."id"
                 FROM "test_orm_search_top_rel"
            LEFT JOIN "test_orm_search_mid_rel" AS "test_orm_search_top_rel__mid_rel_id"
                   ON ("test_orm_search_top_rel"."mid_rel_id" = "test_orm_search_top_rel__mid_rel_id"."id")
                WHERE ("test_orm_search_top_rel"."mid_rel_id" IS NULL
                   OR ("test_orm_search_top_rel"."mid_rel_id" IS NOT NULL
                  AND "test_orm_search_top_rel__mid_rel_id"."id" IS NOT NULL
                  AND ("test_orm_search_top_rel__mid_rel_id"."name" IN %s
                   OR "test_orm_search_top_rel__mid_rel_id"."name" IS NULL)))
        """]):
            self.env.cr.execute(explain)

        plan = self.env.cr.fetchone()[0][0]['Plan']
        left_joins = self._walk_plan(plan, lambda node: node.get('Join Type') == 'Left')
        self.assertEqual(len(list(left_joins)), 1)
