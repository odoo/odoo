import json
import unittest
from collections import abc
from unittest.mock import patch

import psycopg2

from odoo.exceptions import AccessError, UserError
from odoo.fields import NO_ACCESS, Command, Domain
from odoo.tests import TransactionCase, tagged, users
from odoo.tools import mute_logger

from .test_domain_expression import TransactionExpressionCase


class TestPropertiesMixin(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.user = cls.env.user
        cls.partner = cls.env['test_orm.partner'].create({'name': 'Test Partner Properties'})
        cls.partner_2 = cls.env['test_orm.partner'].create({'name': 'Test Partner Properties 2'})

        cls.test_user = cls.env['res.users'].create({
            'name': 'Test',
            'login': 'test user',
            'company_id': cls.env.company.id,
        })

        attributes_definition_1 = [{
            'name': 'discussion_color_code',
            'string': 'Color Code',
            'type': 'char',
            'default': 'blue',
        }, {
            'name': 'moderator_partner_id',
            'string': 'Partner',
            'type': 'many2one',
            'comodel': 'test_orm.partner',
        }]

        attributes_definition_2 = [{
            'name': 'state',
            'type': 'selection',
            'string': 'Status',
            'selection': [('draft', 'Draft'), ('progress', 'In Progress'), ('done', 'Done')],
            'default': 'draft',
        }]

        cls.discussion_1 = cls.env['test_orm.discussion'].create({
            'name': 'Test Discussion',
            'attributes_definition': attributes_definition_1,
            'participants': [Command.link(cls.user.id)],
        })
        cls.discussion_2 = cls.env['test_orm.discussion'].create({
            'name': 'Test Discussion',
            'attributes_definition': attributes_definition_2,
            'participants': [Command.link(cls.user.id)],
        })

        cls.message_1 = cls.env['test_orm.message'].create({
            'name': 'Test Message',
            'discussion': cls.discussion_1.id,
            'author': cls.user.id,
            'attributes': {
                'discussion_color_code': 'Test',
                'moderator_partner_id': cls.partner.id,
            },
        })

        cls.message_2 = cls.env['test_orm.message'].create({
            'name': 'Test Message',
            'discussion': cls.discussion_1.id,
            'author': cls.user.id,
        })
        cls.message_3 = cls.env['test_orm.message'].create({
            'name': 'Test Message',
            'discussion': cls.discussion_2.id,
            'author': cls.user.id,
        })

    def _get_sql_properties(self, message):
        self.env.flush_all()

        self.env.cr.execute(
            """
            SELECT attributes
              FROM test_orm_message
             WHERE id = %s
            """, (message.id, ),
        )
        value = self.env.cr.fetchone()
        self.assertTrue(value)
        return value[0]

    def _get_sql_definition(self, discussion):
        self.env.flush_all()

        self.env.cr.execute(
            """
            SELECT attributes_definition
              FROM test_orm_discussion
             WHERE id = %s
            """, (discussion.id, ),
        )
        value = self.env.cr.fetchone()
        self.assertTrue(value and value[0])
        return value[0]

    def get_read_dict(self, record, field_name):
        read_value = record.read([field_name])[0][field_name]
        field = record._fields[field_name]
        field._remove_display_name(read_value)
        return field._list_to_dict(read_value)


@tagged('at_install', '-post_install')
class PropertiesCase(TestPropertiesMixin):

    @mute_logger('odoo.sql_db')
    def test_base_properties_model_access(self):
        with self.assertRaises(AccessError):
            self.env['test_orm.properties'].with_user(self.test_user).create({
                'name': 'test', 'properties': [{'name': 'test', 'type': 'char', 'definition_changed': True}]})

        definition_record = self.env['properties.base.definition']._get_definition_for_property_field('test_orm.properties', 'properties')
        self.assertEqual(definition_record.properties_definition, [])

        field = self.env["ir.model.fields"].sudo()._get('test_orm.emailmessage', 'properties')
        with self.assertRaises(psycopg2.errors.UniqueViolation):
            self.env['properties.base.definition'].create({'properties_field_id': field.id})

        with self.assertRaises(AccessError):
            # Even in SUDO, we can not change the field
            definition_record.sudo().properties_field_id = field.id

        with self.assertRaises(AccessError):
            definition_record.with_user(self.test_user).unlink()

        record_0 = self.env['test_orm.properties'].create([{'properties': [{'name': 'test', 'type': 'char', 'definition_changed': True, 'value': 'test'}], 'name': 'test'}, {'name': 'test'}])[0]
        self.assertEqual(record_0.properties_base_definition_id, definition_record)
        self.assertEqual(definition_record.properties_definition, [{'name': 'test', 'type': 'char'}])

        record_2 = self.env['test_orm.emailmessage'].create([{}, {}])[0]
        record_2.write({'properties': [{'name': 'test_2', 'type': 'char', 'definition_changed': True, 'value': 'test'}]})
        self.assertNotEqual(definition_record, record_2.properties_base_definition_id)
        self.assertEqual(record_2.properties_base_definition_id.properties_definition, [{'name': 'test_2', 'type': 'char'}])
        self.assertEqual(definition_record.properties_definition, [{'name': 'test', 'type': 'char'}])

        with self.assertRaises(AccessError):
            self.env['test_orm.properties'].with_user(self.test_user).create({
                'name': 'test', 'properties': [{'name': 'test', 'type': 'char', 'definition_deleted': True}]})

    def test_properties_field(self):
        self.assertIsInstance(self.message_1.attributes, abc.Mapping)
        # testing assigned value
        self.assertEqual(self.message_1.attributes, {
            'discussion_color_code': 'Test',
            'moderator_partner_id': self.partner.id,
        })

        self.assertEqual(self.message_1.attributes['discussion_color_code'], 'Test')
        self.assertEqual(self.message_2.attributes['discussion_color_code'], 'blue')

        self.assertEqual(self.message_2.attributes, {'discussion_color_code': 'blue'})

        # testing default value
        self.assertEqual(
            self.message_3.attributes, {'state': 'draft'},
            msg='Should have taken the default value')

        self.message_1.attributes = [
            {'name': 'discussion_color_code', 'value': 'red'},
            {'name': 'moderator_partner_id', 'value': self.partner_2.id},
        ]
        self.assertEqual(self.message_1.attributes, {
            'discussion_color_code': 'red',
            'moderator_partner_id': self.partner_2.id,
        })

        self.env.invalidate_all()

        self.assertEqual(self.message_1.attributes, {
            'discussion_color_code': 'red',
            'moderator_partner_id': self.partner_2.id,
        })

        # check that the value has been updated in the database
        database_values = self._get_sql_properties(self.message_1)
        self.assertTrue(isinstance(database_values, dict))
        self.assertEqual(
            database_values.get('discussion_color_code'), 'red',
            msg='Value must be updated in the database')

        # if we write False on the field, it should still
        # return the properties definition for the web client
        self.message_3.attributes = False
        self.env.invalidate_all()

        expected = self.discussion_2.attributes_definition
        self.assertEqual(self.message_3.read(['attributes'])[0]['attributes'], expected)
        self.assertEqual(self.get_read_dict(self.message_3, 'attributes'), {
            definition['name']: definition['value']
            for definition in expected
            if 'value' in definition
        })

        with self.assertRaises(ValueError):
            # non-alphanumeric name
            self.message_1.attributes = [{'name': '12     301', 'type': 'char', 'definition_changed': True}]

        with self.assertRaises(ValueError):
            # too long name
            self.message_1.attributes = [{'name': 'name' * 1000, 'type': 'char', 'definition_changed': True}]

        with self.assertRaises(ValueError):
            # missing 'type'
            self.message_1.attributes = [{'name': 'name', 'definition_changed': True}]

    def test_properties_definition_copy(self):
        """ The copy of a container keeps its definition, with new property names. """
        discussion_copy = self.discussion_1.copy()

        definition = self.discussion_1.attributes_definition
        definition_copy = discussion_copy.attributes_definition
        self.assertEqual(len(definition_copy), len(definition))

        names = {d['name'] for d in definition}
        names_copy = {d['name'] for d in definition_copy}
        self.assertEqual(len(names_copy), len(definition))
        self.assertFalse(names & names_copy, 'The property names must not be shared')

        for property_definition, property_definition_copy in zip(definition, definition_copy):
            self.assertEqual(
                {k: v for k, v in property_definition.items() if k != 'name'},
                {k: v for k, v in property_definition_copy.items() if k != 'name'},
            )

        # the original definition is untouched
        self.assertEqual({d['name'] for d in self.discussion_1.attributes_definition}, names)

        # the copy is not mixed up with the original container
        message = self.env['test_orm.message'].create({
            'name': 'Test Message',
            'discussion': discussion_copy.id,
            'author': self.user.id,
        })
        self.assertEqual(set(message.attributes), {d['name'] for d in definition_copy if 'default' in d})
        self.assertFalse(names & set(message.attributes))

    def test_properties_definition_copy_children(self):
        """ The children copied with their container have the new properties. """
        discussion_copy = self.discussion_1.copy()
        self.assertTrue(self.discussion_1.messages, "The test needs messages to copy")
        self.assertEqual(len(discussion_copy.messages), len(self.discussion_1.messages))

        names = {d['name'] for d in self.discussion_1.attributes_definition}
        names_copy = {d['name'] for d in discussion_copy.attributes_definition}
        self.assertTrue(names_copy, "The test needs properties to copy")
        self.assertFalse(names & names_copy)

        messages_names = [
            {p['name'] for p in message_copy.read(['attributes'])[0]['attributes']}
            for message_copy in discussion_copy.messages
        ]
        self.assertTrue(any(messages_names), "No copied message has any property")
        for message_names in messages_names:
            # the copied messages follow the definition of the copied discussion
            self.assertEqual(message_names, names_copy)
        # the original messages are untouched
        self.assertEqual(
            {p['name'] for p in self.message_1.read(['attributes'])[0]['attributes']},
            names,
        )

    def test_properties_field_parameters_raised(self):
        # check that the keys not valid for the given type are raised
        with self.assertRaises(ValueError):
            self.message_1.attributes = [{
                'name': 'discussion_color_code',
                'string': 'Color Code',
                'type': 'char',
                'default': 'blue',
                'value': 'Test',
                'definition_changed': True,
                'selection': [['a', 'A']],  # selection key is not valid for char type
            }]

    def test_properties_field_injection(self):
        for c in '!#"\'- |+/\\':
            with self.assertRaises(ValueError):
                self.message_1.attributes = [{
                    'name': f'discussion_color_code{c}',
                    'type': 'char',
                    'definition_changed': True,
                }]

            with self.assertRaises(ValueError):
                self.discussion_1.attributes_definition = [{
                    'name': f'discussion_color_code{c}',
                    'type': 'char',
                }]

        with self.assertRaises(ValueError):
            self.message_1.attributes = [{
                'name': 'a' * 513,
                'type': 'char',
                'definition_changed': True,
            }]

        with self.assertRaises(ValueError):
            self.discussion_1.attributes_definition = [{
                'name': 'a' * 513,
                'type': 'char',
            }]

    @mute_logger('odoo.fields')
    def test_properties_field_write_batch(self):
        """Test the behavior of the write called in batch.

        Simulate a write operation done by the web client.
        """
        # mix both properties
        properties_values = (self.message_1 | self.message_3).read(['attributes'])
        properties_values = properties_values[0]['attributes'] + properties_values[1]['attributes']

        for properties in properties_values:
            if properties['name'] == 'discussion_color_code':
                properties['value'] = 'orange'
            elif properties['name'] == 'state':
                properties['value'] = 'done'
            elif properties['name'] == 'moderator_partner_id':
                properties['value'] = self.partner_2.id
            properties['definition_changed'] = True

        with self.assertRaises(UserError):
            # Can not write properties on records having different definition
            (self.message_1 | self.message_3).write({'attributes': properties_values})

        self.message_3.discussion = self.message_1.discussion

        (self.message_1 | self.message_3).write({'attributes': properties_values})

        sql_values_1 = self._get_sql_properties(self.message_1)
        sql_values_3 = self._get_sql_properties(self.message_3)

        # definition of both child has been changed
        self.assertEqual(sql_values_1, {'discussion_color_code': 'orange', 'moderator_partner_id': self.partner_2.id, 'state': 'done'})
        self.assertEqual(sql_values_3, {'discussion_color_code': 'orange', 'moderator_partner_id': self.partner_2.id, 'state': 'done'})

    @mute_logger('odoo.models.unlink', 'odoo.fields')
    def test_properties_field_read_batch(self):
        values = self.message_1.read(['attributes'])[0]['attributes']
        self.assertEqual(len(values), 2)
        self.assertEqual(values[0]['type'], 'char')
        self.assertEqual(values[1]['type'], 'many2one')

        self.message_2.attributes = [{
            'name': 'discussion_color_code',
            'type': 'char',
            'string': 'Color Code',
            'default': 'blue',
            'value': 'Test',
        }, {
            'name': 'moderator_partner_id',
            'type': 'many2one',
            'string': 'Partner',
            'comodel': 'test_orm.partner',
            'value': (self.partner_2.id, "Bob"),
        }]

        expected_queries = [
            # read the properties field value
            ''' SELECT "test_orm_message"."id",
                       "test_orm_message"."attributes"
                FROM "test_orm_message"
                WHERE "test_orm_message"."id" IN %s
            ''',
            ''' SELECT "test_orm_message"."id",
                       "test_orm_message"."discussion",
                       "test_orm_message"."body",
                       "test_orm_message"."subject",
                       "test_orm_message"."code",
                       "test_orm_message"."score",
                       "test_orm_message"."reference_id",
                       "test_orm_message"."content",
                       "test_orm_message"."state",
                       "test_orm_message"."author",
                       "test_orm_message"."name",
                       "test_orm_message"."important",
                       "test_orm_message"."label"->>%s,
                       "test_orm_message"."priority",
                       "test_orm_message"."active",
                       "test_orm_message"."create_uid",
                       "test_orm_message"."create_date",
                       "test_orm_message"."write_uid",
                       "test_orm_message"."write_date"
                FROM "test_orm_message"
                WHERE "test_orm_message"."id" IN %s
            ''',
            # read the definition on the definition record
            ''' SELECT "test_orm_discussion"."id",
                       "test_orm_discussion"."name",
                       "test_orm_discussion"."moderator",
                       "test_orm_discussion"."message_concat",
                       "test_orm_discussion"."history",
                       "test_orm_discussion"."attributes_definition",
                       "test_orm_discussion"."create_uid",
                       "test_orm_discussion"."create_date",
                       "test_orm_discussion"."write_uid",
                       "test_orm_discussion"."write_date"
                FROM "test_orm_discussion"
                WHERE "test_orm_discussion"."id" IN %s
            ''',
            # check the many2one existence
            ''' SELECT "test_orm_partner"."id"
                FROM "test_orm_partner"
                WHERE "test_orm_partner"."id" IN %s
            ''',
            ''' SELECT "test_orm_partner"."id",
                       "test_orm_partner"."name",
                       "test_orm_partner"."email",
                       "test_orm_partner"."active",
                       "test_orm_partner"."website",
                       "test_orm_partner"."business_id",
                       "test_orm_partner"."parent_id",
                       "test_orm_partner"."country_id",
                       "test_orm_partner"."state_id",
                       "test_orm_partner"."create_uid",
                       "test_orm_partner"."create_date",
                       "test_orm_partner"."write_uid",
                       "test_orm_partner"."write_date"
                FROM "test_orm_partner"
                WHERE "test_orm_partner"."id" IN %s
            ''',
        ]

        self.env.invalidate_all()
        with self.assertQueryCount(5), self.assertQueries(expected_queries):
            self.message_1.read(['attributes'])

        # read in batch a lot of records
        discussions = [self.discussion_1, self.discussion_2]
        partners = self.env['test_orm.partner'].create([{'name': f'Test {i}'} for i in range(50)])
        messages = self.env['test_orm.message'].create([{
            'name': f'Test Message {i}',
            'discussion': discussions[i % 2].id,
            'author': self.user.id,
            'attributes': [{
                'name': 'partner_id',
                'type': 'many2one',
                'comodel': 'test_orm.partner',
                'value': partner.id,
                'definition_changed': True,
            }],
        } for i, partner in enumerate(partners)])

        self.env.invalidate_all()

        with self.assertQueryCount(5), self.assertQueries(expected_queries):
            values = messages.read(['attributes'])

        # remove some partners in the list
        partners[:20].unlink()
        self.env.invalidate_all()
        # 5 queries instead of 25 queries, thanks to the cache values that has been
        # cleaned (the properties field can trust the cached value, the deleted ids
        # are not in the cache even if they still exists in the database)
        with self.assertQueryCount(5):
            values = messages.read(['attributes'])

    @mute_logger('odoo.fields')
    def test_properties_field_delete(self):
        """Test to delete a property using the flag "definition_deleted"."""
        self.message_1.attributes = [{
            'name': 'discussion_color_code',
            'string': 'Test color code',
            'type': 'char',
            'default': 'blue',
            'value': 'purple',
        }, {
            'name': 'moderator_partner_id',
            'string': 'Partner',
            'type': 'many2one',
            'comodel': 'test_orm.partner',
            'value': [self.partner.id, 'Bob'],
            'definition_deleted': True,
        }]

        sql_definition = self._get_sql_definition(self.discussion_1)
        self.assertEqual(
            sql_definition, [{
                'name': 'discussion_color_code',
                'type': 'char',
                'string': 'Test color code',
                'default': 'blue',
            }])

        self.assertEqual(len(self.message_1.attributes), 1)
        self.assertEqual(self.message_1.attributes, {'discussion_color_code': 'purple'})

    @mute_logger('odoo.fields')
    def test_properties_field_create_batch(self):
        # first create to cache the access rights
        self.env['test_orm.message'].create({'name': 'test'})

        with self.assertQueryCount(2):
            messages = self.env['test_orm.message'].create([{
                'name': 'Test Message',
                'discussion': False,
                'author': self.user.id,
            }, {
                'name': 'Test Message',
                'discussion': False,
                'author': self.user.id,
            }])

        self.env.invalidate_all()
        with self.assertQueryCount(7):
            messages = self.env['test_orm.message'].create([{
                'name': 'Test Message',
                'discussion': self.discussion_1.id,
                'author': self.user.id,
                'attributes': [{
                    # no name, should be automatically generated
                    'string': 'Discussion Color code',
                    'type': 'char',
                    'default': 'blue',
                    'value': 'purple',
                    'definition_changed': True,
                }, {
                    # the name is already set and shouldn't be re-generated
                    'name': 'moderator_partner_id',
                    'string': 'Partner',
                    'type': 'many2one',
                    'comodel': 'test_orm.partner',
                    'value': self.partner.id,
                    'definition_changed': True,
                }],
            }, {
                'name': 'Test Message',
                'discussion': self.discussion_2.id,
                'author': self.user.id,
                'attributes': [{
                    'type': 'selection',
                    'string': 'Status',
                    'selection': [
                        ('draft', 'Draft'),
                        ('progress', 'In Progress'),
                        ('done', 'Done'),
                    ],
                    'default': 'draft',
                    'definition_changed': True,
                }],
            }])

        self.env.invalidate_all()
        sql_definition = self._get_sql_definition(self.discussion_1)
        self.assertEqual(len(sql_definition), 2)

        # check the generated name
        property_color_name = sql_definition[0]['name']
        self.assertTrue(property_color_name, msg="Property name must have been generated")

        self.assertEqual(sql_definition, [
            {
                'name': property_color_name,
                'default': 'blue',
                'string': 'Discussion Color code',
                'type': 'char',
            }, {
                'name': 'moderator_partner_id',
                'type': 'many2one',
                'comodel': 'test_orm.partner',
                'string': 'Partner',
            },
        ])

        self.assertEqual(
            self.discussion_1.attributes_definition[0]['string'], 'Discussion Color code',
            msg='Should have updated the definition record')

        self.assertEqual(len(messages), 2)

        sql_properties_1 = self._get_sql_properties(messages[0])
        self.assertEqual(
            sql_properties_1,
            {'moderator_partner_id': self.partner.id,
             property_color_name: 'purple'})
        sql_properties_2 = self._get_sql_properties(messages[1])
        status_name = self.discussion_2.attributes_definition[0]['name']
        self.assertEqual(
            sql_properties_2,
            {status_name: 'draft'})

        properties_values_1 = messages[0].attributes
        properties_values_2 = messages[1].attributes

        self.assertEqual(len(properties_values_1), 2, msg='Discussion 1 has 2 properties')
        self.assertEqual(len(properties_values_2), 1, msg='Discussion 2 has 1 property')

        self.assertEqual(properties_values_1, {
            'moderator_partner_id': self.partner.id,
            property_color_name: 'purple',
        })
        self.assertEqual(properties_values_2, {status_name: 'draft'},
                         msg='Should have taken the default value')

    def test_properties_field_default(self):
        message = self.env['test_orm.message'].create({
            'name': 'Test Message',
            'discussion': self.discussion_2.id,
            'author': self.user.id,
        })
        self.assertEqual(
            message.attributes,
            {'state': 'draft'},
            msg='Should have taken the default value')

        message.attributes = [{'name': 'state', 'value': None}]
        self.assertEqual(
            message.attributes,
            {},
            msg='Writing None should not reset to the default value')

        # test the case where the definition record come from a default as well
        def default_discussion(_record):
            return self.discussion_2.id

        with patch.object(self.env['test_orm.message']._fields['discussion'], 'default', default_discussion):
            message = self.env['test_orm.message'].create({
                'name': 'Test Message',
                'author': self.user.id,
            })
            self.assertEqual(message.discussion, self.discussion_2)
            self.assertEqual(
                message.attributes,
                {'state': 'draft'},
                msg='Should have taken the default value')

            # the definition record come from a default value
            self.discussion_2.attributes_definition = [{
                'name': 'test',
                'type': 'char',
                'default': 'default char',
            }]
            message = self.env['test_orm.message'] \
                .with_context(default_discussion=self.discussion_2) \
                .create({'name': 'Test Message', 'author': self.user.id})
            self.assertEqual(message.discussion, self.discussion_2)
            self.assertEqual(message.attributes, {'test': 'default char'})

        # test a default many2one
        self.discussion_1.attributes_definition = [
            {
                'name': 'my_many2one',
                'string': 'Partner',
                'comodel': 'test_orm.partner',
                'type': 'many2one',
                # send the value like the web client does
                'default': [self.partner.id, 'Bob'],
            },
        ]
        sql_definition = self._get_sql_definition(self.discussion_1)
        self.assertEqual(sql_definition[0]['default'], self.partner.id)

        read_values = self.discussion_1.read(['attributes_definition'])[0]['attributes_definition']
        self.assertEqual(
            read_values[0]['default'],
            (self.partner.id, self.partner.display_name),
            msg='When reading many2one default, it should return the display name',
        )

        # read the default many2one and deactivate the display_name
        read_values = self.discussion_1.read(['attributes_definition'], load=None)[0]['attributes_definition']
        self.assertEqual(
            read_values[0]['default'],
            self.partner.id,
            msg='If the display_name is deactivate, it should not return the display name',
        )

        message = self.env['test_orm.message'].create({
            'name': 'Test Message',
            'author': self.user.id,
            'discussion': self.discussion_1.id,
        })

        properties = message.read(['attributes'])[0]['attributes']
        self.assertEqual(properties[0]['value'], (self.partner.id, self.partner.display_name))

        self.assertEqual(message.attributes, {'my_many2one': self.partner.id})

        # give a default value and a value for a many2one
        # the default value must be ignored
        property_definition = self.discussion_1.read(['attributes_definition'])[0]['attributes_definition']
        property_definition[0]['value'] = (self.partner_2.id, 'Alice')
        message = self.env['test_orm.message'].create({
            'name': 'Test Message',
            'author': self.user.id,
            'discussion': self.discussion_1.id,
            'attributes': property_definition,
        })
        self.assertEqual(
            message.attributes,
            {'my_many2one': self.partner_2.id},
            msg='Should not take the default value',
        )

        # default value but no parent are set
        record = self.env['test_orm.message'].create({
            'attributes': {'my_many2one': self.partner_2.id},
        })
        self.assertFalse(self._get_sql_properties(record))

        # default value but the parent has no definition
        self.discussion_1.attributes_definition = []
        record = self.env['test_orm.message'].create({
            'discussion': self.discussion_1.id,
            'attributes': {'my_many2one': self.partner_2.id},
        })
        self.assertFalse(self._get_sql_properties(record))

        # default value but the parent has no definition and we create a new property
        self.discussion_1.attributes_definition = []
        record = self.env['test_orm.message'].create({
            'discussion': self.discussion_1.id,
            'attributes': [{
                'name': 'test',
                'type': 'many2one',
                'comodel': 'test_orm.partner',
                'default': self.partner_2.id,
                'definition_changed': True,
            }],
        })
        self.assertEqual(self._get_sql_properties(record), {'test': self.partner_2.id})

        # default value, a parent is set and change the definition
        record = self.env['test_orm.message'].create({
            'discussion': self.discussion_1.id,
            'attributes': [{
                'name': 'test',
                'type': 'many2one',
                'comodel': 'test_orm.partner',
                'default': self.partner_2.id,
            }, {
                'name': 'my_char',
                'type': 'char',
                'default': 'my char',
                'definition_changed': True,
            }],
        })
        self.assertEqual(self._get_sql_properties(record), {'my_char': 'my char', 'test': self.partner_2.id})

        # use the context to set the default value, the default key in the definition is ignored
        # (e.g. when you create a new record in a Kanban view grouped by a property)
        del property_definition[0]['value']
        self.discussion_1.attributes_definition = property_definition
        partner = self.env['test_orm.partner'].create({'name': 'Test Default'})
        message = self.env['test_orm.message'] \
            .with_context({'default_attributes.my_many2one': partner.id}) \
            .create({
                'name': 'Test Message',
                'author': self.user.id,
                'discussion': self.discussion_1.id,
                'attributes': property_definition,
            })

        sql_values = self._get_sql_properties(message)
        self.assertEqual(sql_values, {'my_many2one': partner.id})
        properties = message.read(['attributes'])[0]['attributes']
        self.assertEqual(properties[0]['value'], (partner.id, partner.display_name))

        # "None" is a valid default value
        del property_definition[0]['value']
        message = self.env['test_orm.message'] \
            .with_context({'default_attributes.my_many2one': None}) \
            .create({
                'name': 'Test Message',
                'author': self.user.id,
                'discussion': self.discussion_1.id,
                'attributes': property_definition,
            })

        sql_values = self._get_sql_properties(message)
        self.assertEqual(sql_values, {})
        properties = message.read(['attributes'])[0]['attributes']
        self.assertNotIn('value', properties[0])

    def test_properties_field_read(self):
        """Test the behavior of the read method.

        In comparison with a simple "record.properties", the read method should not
        record a recordset for the many2one, but a tuple with the record id and
        the record display_name.
        """
        properties_values = (self.message_1 | self.message_3).read(['attributes'])

        self.assertEqual(len(properties_values), 2)

        properties_message_1 = properties_values[0]['attributes']
        properties_message_3 = properties_values[1]['attributes']

        self.assertTrue(isinstance(properties_message_1, list))
        self.assertTrue(isinstance(properties_message_3, list))

        self.assertEqual(len(properties_message_1), 2, msg="Message 1 has 2 properties")
        self.assertEqual(len(properties_message_3), 1, msg="Message 3 has 1 property")

        self.assertEqual(
            properties_message_1[0]['name'], 'discussion_color_code',
            msg='First message 1 property should be "discussion_color_code"')
        self.assertEqual(
            properties_message_1[1]['name'], 'moderator_partner_id',
            msg='Second message 1 property should be "moderator_partner_id"')
        self.assertEqual(
            properties_message_3[0]['name'], 'state',
            msg='First message 3 property should be "state"')

        many2one_property = properties_message_1[1]
        self.assertEqual(
            many2one_property['string'], 'Partner',
            msg='Definition must be present when reading child')
        self.assertEqual(
            many2one_property['type'], 'many2one',
            msg='Definition must be present when reading child')
        self.assertEqual(
            many2one_property['comodel'], 'test_orm.partner',
            msg='Definition must be present when reading child')
        self.assertEqual(many2one_property['value'], (self.partner.id, self.partner.display_name))

    def test_properties_field_many2one_basic(self):
        """Test the basic (read, write...) of the many2one property."""
        self.message_2.attributes = [
            {
                "name": "discussion_color_code",
                "type": "char",
                "string": "Color Code",
                "default": "blue",
                "value": False,
            }, {
                "name": "moderator_partner_id",
                "type": "many2one",
                "string": "Partner",
                "comodel": "test_orm.partner",
                "value": self.partner_2.id,
            },
        ]

        self.assertFalse(self.message_2.attributes['discussion_color_code'])
        self.assertEqual(self.message_2.attributes['moderator_partner_id'], self.partner_2)
        sql_values = self._get_sql_properties(self.message_2)
        self.assertEqual(
            sql_values,
            {'moderator_partner_id': self.partner_2.id,
             'discussion_color_code': False})

        # read the many2one
        properties = self.message_2.read(['attributes'])[0]['attributes']
        self.assertEqual(properties[1]['value'], (self.partner_2.id, self.partner_2.display_name))
        self.assertEqual(properties[1]['comodel'], 'test_orm.partner')

        # should not be able to set a transient model
        with self.assertRaises(ValueError):
            self.message_2.attributes = [{
                "name": "moderator_partner_id",
                "type": "many2one",
                "comodel": "test_orm.transient_model",
                "definition_changed": True,
            }]
        with self.assertRaises(ValueError):
            self.discussion_1.attributes_definition = [{
                "name": "moderator_partner_id",
                "type": "many2one",
                "comodel": "test_orm.transient_model",
            }]

    @mute_logger('odoo.models.unlink', 'odoo.fields')
    def test_properties_field_many2one_unlink(self):
        """Test the case where we unlink the many2one record."""
        self.message_2.attributes = [{
            'name': 'moderator_partner_id',
            'value': self.partner.id,
        }]

        # remove the partner on message 2
        self.partner.unlink()
        with self.assertQueryCount(2):
            # 1 query to read the field
            # 1 query to read the definition
            # 2 queries to check if the many2one still exists / display_name
            self.assertIs(self.message_2.read(['attributes'])[0]['attributes'][0].get('value'), None)

        # remove the partner, and use the read method
        self.message_2.attributes = [{
            'name': 'moderator_partner_id',
            'value': self.partner_2.id,
        }]
        self.partner_2.unlink()

        with self.assertQueryCount(1):
            value = self.message_2.read(['attributes'])
            value = value[0]['attributes']
            self.assertFalse(value[1]['value'])
            self.assertEqual(value[1]['comodel'], 'test_orm.partner')

        # many2one properties in a default value
        partner = self.env['test_orm.partner'].create({'name': 'test unlink'})
        self.message_2.attributes = [{
            'name': 'moderator_partner_id',
            'type': 'many2one',
            'comodel': 'test_orm.partner',
            'default': [partner.id, 'Bob'],
            'definition_changed': True,
        }]
        self.assertEqual(
            self.message_2.read(['attributes'])[0]['attributes'],
            [{
                'name': 'moderator_partner_id',
                'type': 'many2one',
                'comodel': 'test_orm.partner',
                'default': (partner.id, partner.display_name),
            }],
        )
        partner.unlink()
        self.assertEqual(
            self.message_2.read(['attributes'])[0]['attributes'],
            [{
                'name': 'moderator_partner_id',
                'type': 'many2one',
                'comodel': 'test_orm.partner',
                'default': False,
            }],
        )

    def test_properties_field_many2one_model_removed(self):
        """Test the case where we uninstall a module, and the model does not exist anymore."""
        # simulate a module uninstall, the model is not available now
        # when reading the model / many2one, it should return False
        self.message_1.attributes = [{
            'name': 'message',
            'value': self.message_3.id,
        }]

        self.env.flush_all()
        self.env.cr.execute(
            """
            UPDATE test_orm_discussion
               SET attributes_definition = '[{"name": "message", "comodel": "wrong_model", "type": "many2one"}]'
             WHERE id = %s
            """, (self.discussion_1.id, ),
        )
        self.env.invalidate_all()

        values = self.discussion_1.read(['attributes_definition'])[0]
        self.assertFalse(values['attributes_definition'][0]['comodel'])

        attributes_definition = self.discussion_1.attributes_definition
        self.assertEqual(
            attributes_definition,
            [{'name': 'message', 'comodel': False, 'type': 'many2one'}],
            msg='The model does not exist anymore, it should return false',
        )

        # read the many2one on the child, should return False as well
        self.assertFalse(self.get_read_dict(self.message_1, 'attributes').get('message'))

        values = self.message_1.read(['attributes'])[0]['attributes']
        self.assertEqual(values[0]['type'], 'many2one', msg='Property type should be preserved')
        self.assertFalse(values[0]['value'])
        self.assertFalse(values[0]['comodel'])

        sql_definition = self._get_sql_definition(self.discussion_1)
        self.assertEqual(
            sql_definition,
            [{'name': 'message', 'comodel': 'wrong_model', 'type': 'many2one'}],
            msg='Do not clean the definition until we write on the field',
        )

        # write on the properties definition must clean the wrong model name
        self.discussion_1.attributes_definition = self.discussion_1.attributes_definition

        sql_definition = self._get_sql_definition(self.discussion_1)
        self.assertEqual(
            sql_definition,
            [{'name': 'message', 'comodel': False, 'type': 'many2one'}],
            msg='Should have cleaned the model key',
        )

    def test_properties_field_domain(self):
        self.discussion_1.attributes_definition = [{
            'name': 'message',
            'comodel': 'test_orm.message',
            'type': 'many2one',
            'domain': "[('name', 'ilike', 'message')]",
        }]

        domain = self.message_1.read(['attributes'])[0]['attributes'][0]['domain']
        self.assertEqual(domain, "[('name', 'ilike', 'message')]")

        # set a wrong domain, it can happen if we uninstall a module
        # and if a field defined in this module was used in the domain
        self.env.flush_all()
        new_properties = json.dumps([{
            'name': 'message',
            'comodel': 'test_orm.message',
            'type': 'many2one',
            'domain': "[('wrong_field', 'ilike', 'test')]",
        }])
        self.env.cr.execute(
            """
            UPDATE test_orm_discussion
               SET attributes_definition = %s
             WHERE id = %s
            """, (new_properties, self.discussion_1.id),
        )
        self.env.invalidate_all()

        definition = self.discussion_1.read(['attributes_definition'])[0]['attributes_definition']
        self.assertNotIn('domain', definition)

        properties = self.message_1.read(['attributes'])[0]['attributes']
        self.assertNotIn('domain', properties)

        sql_definition = self._get_sql_definition(self.discussion_1)
        self.assertIn(
            'domain',
            sql_definition[0],
            msg='The domain should remain in database until we write on the properties definition',
        )

    def test_properties_field_integer_float_boolean(self):
        self.discussion_1.attributes_definition = [
            {
                'name': 'int_value',
                'string': 'Int Value',
                'type': 'integer',
            }, {
                'name': 'float_value',
                'string': 'Float Value',
                'type': 'float',
            }, {
                'name': 'boolean_value',
                'string': 'Boolean Value',
                'type': 'boolean',
            },
        ]

        self.message_1.attributes = [{
            'name': 'int_value',
            'value': 55555555555,
        }, {
            'name': 'float_value',
            'value': 1.337,
        }, {
            'name': 'boolean_value',
            'value': 77777,  # should be converted into True
        }]

        self.env.invalidate_all()

        self.assertEqual(self.get_read_dict(self.message_1, 'attributes'), {
            'int_value': 55555555555,
            'float_value': 1.337,
            'boolean_value': True,
        })

        self.message_1.attributes = [{'name': 'boolean_value', 'value': 0}]
        self.assertEqual(
            self.message_1.attributes['boolean_value'], False,
            msg='Boolean value must have been converted to False')

        # When the user sets the value 0 for the property fields of type integer
        # and float, the system should store the value 0 and shouldn't transform
        # 0 to False (-> unset value).

        self.message_1.attributes = {'int_value': 0, 'float_value': 0}
        data = self.get_read_dict(self.message_1, 'attributes')
        self.assertEqual(data, {
            'int_value': 0,
            'float_value': 0,
        })
        self.assertEqual(self._get_sql_properties(self.message_1), {'int_value': 0, 'float_value': 0})

        self.message_1.attributes = {'int_value': 0, 'float_value': 0, 'boolean_value': False}
        data = self.get_read_dict(self.message_1, 'attributes')
        self.assertEqual(data, {
            'int_value': 0,
            'float_value': 0,
            'boolean_value': False,
        })
        self.assertTrue(isinstance(data['int_value'], int))
        self.assertTrue(isinstance(data['float_value'], int))
        self.assertTrue(isinstance(data['boolean_value'], bool))
        self.assertEqual(self._get_sql_properties(self.message_1), {'int_value': 0, 'float_value': 0, 'boolean_value': False})

    def test_properties_field_search_domain_with_number_edge_case(self):
        """Tests that a condition where we compare a number to 1 or 0 is not wrongly altered"""
        for ftype in ['integer', 'float']:
            def_name = ftype + '_value'
            self.discussion_1.attributes_definition = [
            {
                'name': def_name,
                'string': 'Number value',
                'type': ftype,
            }]
            self.message_1.attributes = [{
                'name': def_name,
                'type': ftype,
                'value': 1,
            }]
            self.message_2.attributes = [{
                'name': def_name,
                'type': ftype,
                'value': 2,
            }]
            self.assertEqual(self.env['test_orm.message'].search_count([('attributes.' + def_name, '=', 1)]), 1)

    def test_properties_field_integer_float_falsy_value_edge_cases(self):
        self.discussion_1.attributes_definition = [
            {
                'name': 'int_value',
                'string': 'Int Value',
                'type': 'integer',
                'default': 42,
            }, {
                'name': 'float_value',
                'string': 'Float Value',
                'type': 'float',
                'default': 0.42,
            },
        ]
        message_1 = self.env['test_orm.message'].create({
            'discussion': self.discussion_1.id,
            'author': self.user.id,
            'attributes': {'int_value': 0, 'float_value': 0},
        })

        # When the user sets the value 0 for the property fields of type integer
        # and float, the system shouldn't consider 0 as a falsy value and fallback
        # to the default value.

        self.assertEqual(message_1.attributes, {
            'int_value': 0,
            'float_value': 0,
        })
        self.assertTrue(isinstance(message_1.attributes['int_value'], int))
        self.assertTrue(isinstance(message_1.attributes['float_value'], int))
        self.assertEqual(self._get_sql_properties(message_1), {'int_value': 0, 'float_value': 0})

    def test_properties_field_selection(self):
        self.message_3.attributes = [{'name': 'state', 'value': 'done'}]
        self.env.invalidate_all()
        self.assertEqual(self.message_3.attributes, {'state': 'done'})

        # the option might have been removed on the definition, write False
        self.message_3.attributes = [{'name': 'state', 'value': 'unknown_selection'}]
        self.env.invalidate_all()
        self.assertEqual(self.get_read_dict(self.message_3, 'attributes'), {'state': False})

        with self.assertRaises(ValueError):
            # check that 2 options can not have the same id
            self.discussion_1.attributes_definition = [
                {
                    'name': 'option',
                    'type': 'selection',
                    'selection': [['a', 'A'], ['b', 'B'], ['a', 'C']],
                },
            ]

        self.message_3.attributes = [{
            'type': 'selection',
            'name': 'new_selection',
            'string': 'My Selection',
            'definition_changed': True,
        }]
        values = self.message_3.read(['attributes'])[0]['attributes'][0]
        self.assertEqual(values.get('name'), 'new_selection')
        self.assertEqual(values.get('selection'), [], 'Selection key should be at least an empty array (never False)')

        self.discussion_1.attributes_definition = [
            {
                'name': 'option',
                'type': 'selection',
                'selection': [['a', 'Label'], ['b', 'Label'], ['c', 'Label']],
            },
        ]

        (self.message_1 | self.message_2 | self.message_3).discussion = self.discussion_1
        (self.message_1 | self.message_2).attributes = [{
            'value': 'a',
            'name': 'option',
        }]
        self.message_3.attributes = [{
            'value': 'b',
            'name': 'option',
        }]
        self.assertEqual(
            (self.message_1 | self.message_2 | self.message_3)
            .filtered_domain([('attributes.option', '=', 'b')]),
             self.message_3)
        self.assertEqual(
            (self.message_1 | self.message_2 | self.message_3)
            .filtered_domain([('attributes.option', '=', 'a')]),
             self.message_1 | self.message_2)
        self.assertFalse(
            (self.message_1 | self.message_2 | self.message_3)
            .filtered_domain([('attributes.option', '=', 'Label')]))

    def test_properties_field_separator(self):
        """Test the separator properties."""
        self.message_1.attributes = [
            {'name': 'boolean_value', 'value': 0, 'type': 'boolean', 'definition_changed': True},
            {'type': 'separator', 'name': 'separator', 'string': 'Group 1'},
            {'name': 'int_value', 'value': 0, 'type': 'integer'},
        ]

        sql_definition = self._get_sql_definition(self.discussion_1)
        self.assertEqual(
            sql_definition,
            [
                {'name': 'boolean_value', 'type': 'boolean'},
                {'name': 'separator', 'type': 'separator', 'string': 'Group 1'},
                {'name': 'int_value', 'type': 'integer'},
            ],
        )

        sql_values = self._get_sql_properties(self.message_1)
        self.assertEqual(
            sql_values, {'int_value': False, 'boolean_value': False},
            msg='Separator should never be stored on the children, only in the definition record')

    def test_properties_field_tags(self):
        """Test the behavior of the tag property.

        The tags properties is basically the same as the selection property,
        but you can select multiple values. It should work like the selection
        (if we remove a value on the definition record, it should remove the value on each
        child the next time we read, etc).

        Each tags has a color index defined on the definition record.
        """
        self.discussion_1.attributes_definition = [
            {
                'name': 'my_tags',
                'string': 'My Tags',
                'type': 'tags',
                'tags': [
                    ('be', 'BE', 1),
                    ('fr', 'FR', 2),
                    ('de', 'DE', 3),
                    ('it', 'IT', 1),
                ],
                'default': ['be', 'de'],
            },
        ]
        message = self.env['test_orm.message'].create(
            {'discussion': self.discussion_1.id, 'author': self.user.id})

        self.assertEqual(message.attributes, {'my_tags': ['be', 'de']})
        self.assertEqual(self._get_sql_properties(message), {'my_tags': ['be', 'de']})

        self.env.invalidate_all()

        # remove the DE tags on the definition
        self.discussion_1.attributes_definition = [
            {
                'name': 'my_tags',
                'string': 'My Tags',
                'type': 'tags',
                'tags': [
                    ('be', 'BE', 1),
                    ('fr', 'FR', 2),
                    ('it', 'IT', 1),
                ],
                'default': ['be', 'de'],
            },
        ]

        # the value must remain in the database until the next write on the child
        self.assertEqual(self._get_sql_properties(message), {'my_tags': ['be', 'de']})
        attributes = message.read(['attributes'])[0]['attributes']
        self.assertEqual(
            attributes[0]['value'],
            ['be'],
            msg='The tag has been removed on the definition, should be removed when reading the child')
        self.assertEqual(
            message.attributes,
            {'my_tags': ['be', 'de']})

        # next write on the child must update the value
        message.attributes = message.read(['attributes'])[0]['attributes']

        self.assertEqual(self._get_sql_properties(message), {'my_tags': ['be']})

        with self.assertRaises(ValueError):
            # it should detect that the tag is duplicated
            self.discussion_1.attributes_definition = [
                {
                    'name': 'my_tags',
                    'type': 'tags',
                    'tags': [
                        ('be', 'BE', 1),
                        ('be', 'FR', 2),
                    ],
                },
            ]

        self.message_3.attributes = [{
            'type': 'tags',
            'name': 'new_tags',
            'string': 'My tags',
            'definition_changed': True,
        }]
        values = self.message_3.read(['attributes'])[0]['attributes'][0]
        self.assertEqual(values.get('name'), 'new_tags')
        self.assertEqual(values.get('tags'), [], 'Tags key should be at least an empty array (never False)')

    @mute_logger('odoo.models.unlink', 'odoo.fields')
    def test_properties_field_many2many_basic(self):
        """Test the basic operation on a many2many properties (read, write...).

        Check also that if we remove some record,
        those are filtered when we read the child.
        """
        partners = self.env['test_orm.partner'].create([
            {'name': f'Partner {i}'}
            for i in range(20)
        ])

        self.discussion_1.attributes_definition = [{
            'name': 'moderator_partner_ids',
            'string': 'Partners',
            'type': 'many2many',
            'comodel': 'test_orm.partner',
        }]

        def name_get(records):
            return list(zip(records._ids, records.mapped('display_name')))

        with self.assertQueryCount(3):
            self.message_1.attributes = [
                {
                    "name": "moderator_partner_ids",
                    "string": "Partners",
                    "type": "many2many",
                    "comodel": "test_orm.partner",
                    "value": list(zip(partners[:10]._ids, partners[:10].mapped('display_name'))),
                },
            ]
            attributes = self.message_1.read(['attributes'])[0]['attributes']
            self.assertEqual(attributes[0]['value'], name_get(partners[:10]))

        partners[:5].unlink()
        with self.assertQueryCount(1):
            attributes = self.message_1.read(['attributes'])[0]['attributes']
            self.assertEqual(attributes[0]['value'], name_get(partners[5:10]))

        partners[5].unlink()
        with self.assertQueryCount(1):
            properties = self.message_1.read(['attributes'])[0]['attributes']
        self.assertEqual(properties[0]['value'], name_get(partners[6:10]))

        # need to wait next write to clean data in database
        # a single read won't clean the removed many2many
        attributes = self.message_1.read(['attributes'])[0]['attributes']
        self.message_1.invalidate_recordset()
        self.message_1.attributes = attributes

        sql_values = self._get_sql_properties(self.message_1)
        self.assertEqual(sql_values, {'moderator_partner_ids': partners[6:10].ids})

        # Check that duplicated ids are removed
        self.env.flush_all()
        moderator_partner_ids = partners[6:10].ids
        moderator_partner_ids += moderator_partner_ids[2:]
        new_value = json.dumps({"moderator_partner_ids": moderator_partner_ids})
        self.env.cr.execute(
            """
            UPDATE test_orm_message
               SET attributes = %s
             WHERE id = %s
            """, (new_value, self.message_1.id),
        )
        self.env.invalidate_all()

        properties = self.message_1.read(['attributes'], load=None)[0]['attributes']
        self.assertEqual(
            properties[0]['value'],
            name_get(partners[6:10]),
            msg='Should removed duplicated ids',
        )

        # write a list with many2many values
        self.message_1.attributes = [{
            'name': 'partner_ids',
            'string': 'Partners',
            'type': 'many2many',
            'comodel': 'test_orm.partner',
            'default': [(partners[8].id, 'Alice')],
            'value': [(partners[9].id, 'Bob')],
            'definition_changed': True,
        }]
        sql_properties = self._get_sql_properties(self.message_1)
        self.assertEqual(sql_properties, {'partner_ids': [partners[9].id]})
        sql_definition = self._get_sql_definition(self.discussion_1)
        self.assertEqual(sql_definition, [{
            'name': 'partner_ids',
            'string': 'Partners',
            'type': 'many2many',
            'comodel': 'test_orm.partner',
            'default': [partners[8].id],
        }])

        properties = self.message_1.read(['attributes'])[0]['attributes']
        self.assertEqual(
            properties,
            [{
                'name': 'partner_ids',
                'string': 'Partners',
                'type': 'many2many',
                'comodel': 'test_orm.partner',
                'default': [(partners[8].id, partners[8].display_name)],
                'value': [(partners[9].id, partners[9].display_name)],
            }])

        # should not be able to set a transient model
        with self.assertRaises(ValueError):
            self.message_2.attributes = [{
                "name": "partner_ids",
                "type": "many2many",
                "comodel": "test_orm.transient_model",
                "definition_changed": True,
            }]
        with self.assertRaises(ValueError):
            self.discussion_1.attributes_definition = [{
                "name": "partner_ids",
                "type": "many2many",
                "comodel": "test_orm.transient_model",
            }]

    @users('test')
    @mute_logger('odoo.addons.base.models.ir_access', 'odoo.fields')
    def test_properties_field_many2many_filtering(self):
        # a user read a properties with a many2many and he doesn't have access to all records
        tags = self.env['test_orm.multi.tag'].create(
            [{'name': f'Test Tag {i}'} for i in range(10)])

        message = self.env['test_orm.message'].create({
            'name': 'Test Message',
            'discussion': self.discussion_1.id,
            'author': self.user.id,
            'attributes': [{
                'name': 'my_tags',
                'type': 'many2many',
                'comodel': 'test_orm.multi.tag',
                'value': tags.ids,
                'definition_changed': True,
            }],
        })

        # restrict access to tags
        self.env['ir.access'].sudo().create({
            'name': 'test_rule_tags',
            'model_id': self.env['ir.model']._get('test_orm.multi.tag').id,
            'operation': 'crud',
            'domain': [('id', 'not in', tags[5:].ids)],
        })

        values = message.read(['attributes'])[0]['attributes'][0]['value']
        self.assertEqual(values, [(tag.id, None if i >= 5 else tag.name) for i, tag in enumerate(tags.sudo())])

        self.assertEqual(message['attributes']['my_tags'], tags)

    def test_properties_field_performance(self):
        self.env.invalidate_all()
        with self.assertQueryCount(5):
            # read to put the partner name in cache
            self.message_1.read(['attributes'])

        with self.assertQueryCount(0, msg='Must read value from cache'):
            self.message_1.attributes

        expected = ["""
            UPDATE "test_orm_message"
            SET "attributes" = "__tmp"."attributes"::"jsonb",
                "write_date" = "__tmp"."write_date"::"timestamp",
                "write_uid" = "__tmp"."write_uid"::"int4"
            FROM (VALUES %s) AS "__tmp"("id", "attributes", "write_date", "write_uid")
            WHERE "test_orm_message"."id" = "__tmp"."id"
        """]
        with self.assertQueryCount(1), self.assertQueries(expected):
            self.message_1.attributes = [
                {
                    "name": "discussion_color_code",
                    "type": "char",
                    "string": "Color Code",
                    "default": "blue",
                    "value": "red",
                },
                {
                    "name": "moderator_partner_id",
                    "type": "many2one",
                    "string": "Partner",
                    "comodel": "test_orm.partner",
                    "value": None,
                },
            ]
            self.message_1.flush_recordset()

        last_message_id = self.env['test_orm.message'].search([], order="id DESC", limit=1).id
        # based on batch optimization, _read_format should not crash on non existing records
        values = self.env['test_orm.message'].browse((self.message_1.id, last_message_id + 1))._read_format(['attributes'])
        self.assertEqual(len(values), 1)
        self.assertEqual(values[0]['id'], self.message_1.id)

    def test_properties_field_change_definition(self):
        """Test the behavior of the field when changing the definition."""

        attributes_definition = self.discussion_1.attributes_definition
        self.message_1.attributes = [
            {
                "name": "discussion_color_code",
                "value": None,
            },
            {
                "name": "moderator_partner_id",
                "value": None,
            },
        ]
        self.env.invalidate_all()
        self.assertEqual(self.get_read_dict(self.message_1, 'attributes'), {})

        # add a property on the definition record
        attributes_definition += [{'name': 'state', 'string': 'State', 'type': 'char'}]
        self.discussion_1.attributes_definition = attributes_definition
        self.message_1.attributes = [{'name': 'state', 'value': 'ready'}]

        self.env.invalidate_all()

        self.assertEqual(self.get_read_dict(self.message_1, 'attributes'), {'state': 'ready'})

        # remove a property from the definition
        # the properties on the child can be remained, until we write on it
        # when reading, the removed property must be filtered
        self.discussion_1.attributes_definition = attributes_definition[:-1]  # remove the state field

        self.assertEqual(self.message_1.attributes, {
            'state': 'ready',
        })

        value = self._get_sql_properties(self.message_1)
        self.assertEqual(value.get('state'), 'ready', msg='The field should be in database')

        self.message_1.attributes = [{'name': 'name', 'value': 'Test name'}]
        value = self._get_sql_properties(self.message_1)
        self.assertFalse(
            value.get('state'),
            msg='After updating an other property, the value must be cleaned')

        # check that we can only set a allowed list of properties type
        with self.assertRaises(ValueError):
            self.discussion_1.attributes_definition = [{'name': 'state', 'type': 'wrong_type'}]

        # check the property ID unicity
        with self.assertRaises(ValueError):
            self.discussion_1.attributes_definition = [
                {'name': 'state', 'type': 'char'},
                {'name': 'state', 'type': 'datetime'},
            ]

    @mute_logger('odoo.fields')
    def test_properties_field_definition_update(self):
        """Test the definition update from the child."""
        self.discussion_1.attributes_definition = []

        self.message_1.attributes = [
            {
                'name': 'my_many2one',
                'string': 'Partner',
                'comodel': 'test_orm.partner',
                'type': 'many2one',
                # send the value like the web client does
                'default': [self.partner.id, 'Bob'],
                'value': [self.partner_2.id, "Test"],
            }, {
                'name': 'my_many2many',
                'string': 'Partner',
                'comodel': 'test_orm.partner',
                'type': 'many2many',
                # send the value like the web client does
                'default': [[self.partner.id, 'Bob'], [self.partner_2.id, 'Test']],
                'value': [[self.partner_2.id, "Test"]],
                'definition_changed': True,
            },
        ]
        self.env.invalidate_all()

        sql_definition = self._get_sql_definition(self.discussion_1)
        expected_definition = [
            {
                'name': 'my_many2one',
                'string': 'Partner',
                'comodel': 'test_orm.partner',
                'type': 'many2one',
                'default': self.partner.id,
            }, {
                'name': 'my_many2many',
                'string': 'Partner',
                'comodel': 'test_orm.partner',
                'type': 'many2many',
                'default': [self.partner.id, self.partner_2.id],
            },
        ]
        self.assertEqual(sql_definition, expected_definition)

        sql_properties = self._get_sql_properties(self.message_1)
        expected_properties = {
            'my_many2one': self.partner_2.id,
            'my_many2many': [self.partner_2.id],
        }
        self.assertEqual(expected_properties, sql_properties)

    @mute_logger('odoo.fields')
    @users('test')
    def test_properties_field_security(self):
        """Check the access right related to the Properties fields."""
        def _mocked_access_domain(records, operation):
            return Domain(records.env.su)

        message = self.message_1.with_user(self.test_user)

        # a user read a properties with a many2one to a record he doesn't have access to
        tag = self.env['test_orm.multi.tag'].create({'name': 'Test Tag'})

        message.attributes = [{
            'name': 'test',
            'type': 'many2one',
            'comodel': 'test_orm.multi.tag',
            'value': [tag.id, 'Tag'],
            'definition_changed': True,
        }]
        values = message.read(['attributes'])[0]['attributes'][0]
        self.assertEqual(values['value'], (tag.id, 'Test Tag'))
        self.env.invalidate_all()
        with patch('odoo.addons.test_base.models.test_orm.TestOrmMultiTag._access_domain', _mocked_access_domain):
            values = message.read(['attributes'])[0]['attributes'][0]
        self.assertEqual(values['value'], (tag.id, None))

        # a user read a properties with a many2one to a record
        # but doesn't have access to its parent
        self.env.invalidate_all()
        with patch('odoo.addons.test_base.models.test_orm.TestOrmDiscussion._access_domain', _mocked_access_domain):
            values = message.read(['attributes'])[0]['attributes'][0]
        self.assertEqual(values['value'], (tag.id, 'Test Tag'))

    @users('test')
    def test_properties_field_update_parent(self):
        """ Check that the user does not get an `AccessError` when modifying the
        parent of a record and thereby making it forbidden. The default values
        of the new property definition should be added should be added even if
        the record is not accessible.
        """
        self.env['ir.access'].sudo().create({
            'name': 'only discussion_1',
            'model_id': self.env['ir.model']._get('test_orm.message').id,
            'operation': 'crud',
            'domain': [('discussion', '=', self.discussion_1.id)],
        })

        message = self.env['test_orm.message'].create({
            'name': 'Test Message',
            'discussion': self.discussion_1.id,
            'author': self.user.id,
        })
        self.env.invalidate_all()

        # this makes message inaccessible, but flush_all() should not crash
        message.discussion = self.discussion_2
        self.env.flush_all()

    @users('test')
    def test_properties_field_no_parent_access(self):
        """We can read the child, but not the definition record.

        Check that the user does not get an `AccessError` when creating a new
        record having a property field whose property definition is stored on
        a record the user does not have access to. The newly created record
        should have the right schema and should be populated with the default
        values stored on the property definition.
        """
        def _mocked_check_access(records, operation):
            if records.env.su:
                return
            msg = ''
            raise AccessError(msg)

        self.env.invalidate_all()
        with patch('odoo.addons.test_base.models.test_orm.TestOrmDiscussion.check_access', _mocked_check_access):
            message = self.env['test_orm.message'].create({
                'name': 'Test Message',
                'discussion': self.discussion_1.id,
                'author': self.user.id,
                'attributes': {
                    'moderator_partner_id': self.partner.id,
                },
            })
            self.assertEqual(message.attributes, {
                'discussion_color_code': 'blue',
                'moderator_partner_id': self.partner.id,
            })

    def test_properties_inherits(self):
        email = self.env['test_orm.emailmessage'].create({
            'discussion': self.discussion_1.id,
            'attributes': [{
                'name': 'discussion_color_code',
                'type': 'char',
                'string': 'Color Code',
                'default': 'blue',
                'value': 'red',
            }],
        })
        email.invalidate_recordset()

        values = email.read(['attributes'])
        self.assertEqual(values[0]['attributes'][0]['value'], 'red')
        values = email.message.read(['attributes'])
        self.assertEqual(values[0]['attributes'][0]['value'], 'red')

    def test_properties_inherits_existing_parent(self):
        """ Creating a record inheriting from an existing parent keeps the
        property values of the parent. """
        values = self.message_1.read(['attributes'])[0]['attributes']
        self.assertTrue(any(prop['value'] for prop in values))
        self.env['test_orm.emailmessage'].create({'message': self.message_1.id})
        self.message_1.invalidate_recordset()
        self.assertEqual(self.message_1.read(['attributes'])[0]['attributes'], values)

    def test_properties_inherits_inaccessible(self):
        """ The default properties of an inherited field that the user cannot
        write are set by the parent model. """
        env = self.env(user=self.ref('base.user_admin'))
        for model in (env['test_orm.emailmessage'], env['test_orm.message']):
            self.patch(model._fields['attributes'], 'groups', NO_ACCESS)
            self.assertFalse(model.has_field_access(model._fields['attributes'], 'write'))

        email = env['test_orm.emailmessage'].create({'discussion': self.discussion_1.id, 'author': self.user.id})
        self.assertEqual(email.sudo().attributes['discussion_color_code'], 'blue')

    def test_properties_server_action_path_traversal(self):
        email = self.env['test_orm.emailmessage'].create({
            'discussion': self.discussion_1.id,
            'attributes': [{
                'name': 'discussion_color_code',
                'type': 'char',
                'string': 'Color Code',
                'default': 'blue',
                'value': 'red',
            },
            {
                'name': 'discussion_color_size',
                'type': 'selection',
                'string': 'Color Size',
                'selection': [
                    ('small', 'Small'),
                    ('medium', 'Medium'),
                    ('large', 'Large'),
                ],
                'default': 'medium',
                'value': 'small',
                'definition_changed': True,
            },
            {
                'name': 'discussion_color_partner_ids',
                'type': 'many2many',
                'comodel': 'test_orm.partner',
                'string': 'Color Partner',
            },
            {
                'name': 'discussion_color_date',
                'type': 'date',
                'string': 'Color Date',
                'definition_changed': True,
            },
            {
                'name': 'discussion_color_datetime',
                'type': 'datetime',
                'string': 'Color Datetime',
                'definition_changed': True,
            }],
        })

        action = self.env['ir.actions.server'].create({
            'name': 'TestAction',
            'model_id': self.env['ir.model']._get_id('test_orm.emailmessage'),
            'model_name': 'test_orm.emailmessage',
            'state': 'object_write',
        })

        action.update_path = 'attributes.discussion_color_code'
        action.update_char_value = 'green'
        self.assertEqual(email['attributes']['discussion_color_code'], 'red')
        action.with_context(active_model='test_orm.emailmessage', active_id=email.id).run()
        self.assertEqual(email['attributes']['discussion_color_code'], 'green')

        action.update_path = 'attributes.discussion_color_size'
        action.value = 'large'
        self.assertEqual(email['attributes']['discussion_color_size'], 'small')
        action.with_context(active_model='test_orm.emailmessage', active_id=email.id).run()
        self.assertEqual(email['attributes']['discussion_color_size'], 'large')

        action.update_path = 'attributes.discussion_color_partner_ids'
        action.resource_ref = self.partner_2
        action.with_context(active_model='test_orm.emailmessage', active_id=email.id).run()
        self.assertEqual(email['attributes']['discussion_color_partner_ids'], self.partner_2)

        # dates are stored as strings in the properties JSON
        action.update_path = 'attributes.discussion_color_date'
        action.update_date_value = '2026-01-31'
        action.with_context(active_model='test_orm.emailmessage', active_id=email.id).run()
        self.assertEqual(email['attributes']['discussion_color_date'], '2026-01-31')

        action.update_path = 'attributes.discussion_color_datetime'
        action.update_datetime_value = '2026-01-31 10:30:00'
        action.with_context(active_model='test_orm.emailmessage', active_id=email.id).run()
        self.assertEqual(email['attributes']['discussion_color_datetime'], '2026-01-31 10:30:00')

    def test_getitem_property(self):
        # read a property that exist nowhere
        with self.assertRaises(KeyError):
            self.message_3['attributes']['____']

        # read a property that exists, but on the wrong record
        with self.assertRaises(KeyError):
            self.message_3['attributes']['moderator_partner_id']

        # read many types
        self.assertEqual(self.message_1['attributes']['discussion_color_code'], 'Test')
        self.assertEqual(self.message_1['attributes']['moderator_partner_id'], self.partner)

        self.assertEqual(self.message_2['attributes']['discussion_color_code'], 'blue')
        self.assertEqual(self.message_2['attributes']['moderator_partner_id'], self.env['test_orm.partner'])

        with self.assertRaises(KeyError):
            self.message_1['attributes']['state']
        with self.assertRaises(KeyError):
            self.message_2['attributes']['state']
        self.assertEqual(self.message_3['attributes']['state'], 'draft')
        self.assertEqual(self.message_3.with_context(property_selection_get_label=True)['attributes']['state'], 'Draft')

        self.message_1.attributes = [{
            'name': 'tags',
            'type': 'tags',
            'tags': [['a', 'A', 0], ['b', 'B', 1], ['c', 'C', 2]],
            'value': ['a', 'b', 'e'],
            'definition_changed': True,
        }]
        self.assertEqual(self.message_1['attributes']['tags'], 'A, B')
        self.assertEqual(self.message_2['attributes']['tags'], False)
        with self.assertRaises(KeyError):
            self.message_3['attributes']['tags']

        self.message_1.attributes = [{
            'name': 'many2many',
            'type': 'many2many',
            'comodel': 'test_orm.partner',
            'value': (self.partner | self.partner_2).ids,
            'definition_changed': True,
        }]
        self.assertEqual(self.message_1['attributes']['many2many'], self.partner | self.partner_2)
        self.assertEqual(self.message_2['attributes']['many2many'], self.env['test_orm.partner'])
        with self.assertRaises(KeyError):
            self.message_3['attributes']['many2many']

        self.message_1.attributes = [{
            # no comodel
            'name': 'many2many',
            'type': 'many2many',
            'value': (self.partner | self.partner_2).ids,
            'definition_changed': True,
        }]
        self.assertEqual(self.message_1['attributes']['many2many'], False)
        self.assertEqual(self.message_2['attributes']['many2many'], False)
        with self.assertRaises(KeyError):
            self.message_3['attributes']['many2many']

        # call __getitem__ on an empty recordset
        self.assertEqual(self.env['test_orm.message']['attributes']['many2many'], False)

        # Test the prefetch on the returned records
        partner_3 = self.env['test_orm.partner'].create({'name': 'bob'})
        self.message_1.attributes = [{
            'name': 'many2many',
            'comodel': 'test_orm.partner',
            'type': 'many2many',
            'value': self.partner.ids,
            'default': partner_3.ids,
            'definition_changed': True,
        }]
        self.message_2['attributes'] = [{
            'name': 'many2many',
            'comodel': 'test_orm.partner',
            'type': 'many2many',
            'value': self.partner_2.ids,
        }]
        messages = self.message_1 | self.message_2 | self.message_3
        self.env.invalidate_all()

        with self.assertQueryCount(7):
            messages[0]['attributes']['many2many']
            messages[1]['attributes']['many2many']

    def test_properties_definition_export_import(self):
        """ The exported definition is the JSON the import reads back. """
        definition = self.discussion_1.attributes_definition
        [[exported]] = self.discussion_1.export_data(['attributes_definition'])['datas']
        self.assertEqual(json.loads(exported), definition)

        discussion = self.env['test_orm.discussion'].browse(
            self.env['test_orm.discussion'].load(
                ['name', 'attributes_definition'], [['Imported', exported]],
            )['ids'],
        )
        self.assertEqual(discussion.attributes_definition, definition)


@tagged('at_install', '-post_install')
class PropertiesSearchCase(TransactionExpressionCase, TestPropertiesMixin):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.messages = cls.message_1 | cls.message_2 | cls.message_3
        cls.env['test_orm.message'].search([('id', 'not in', cls.messages.ids)]).unlink()

    def test_properties_field_search_boolean(self):
        # search on boolean
        self.message_1.attributes = [{
            'name': 'myboolean',
            'type': 'boolean',
            'value': True,
            'definition_changed': True,
        }]
        self.message_2.attributes = {'myboolean': False}
        messages = self._search(self.env['test_orm.message'], [('attributes.myboolean', '=', True)])
        self.assertEqual(messages, self.message_1)
        messages = self._search(self.env['test_orm.message'], [('attributes.myboolean', '!=', False)])
        self.assertEqual(messages, self.message_1)
        messages = self._search(self.env['test_orm.message'], [('attributes.myboolean', '=', False)])
        # message 2 has a falsy boolean properties
        # message 3 doesn't have the properties (key in dict doesn't exist)
        self.assertEqual(messages, self.message_2 | self.message_3)
        messages = self._search(self.env['test_orm.message'], [('attributes.myboolean', '!=', True)])
        self.assertEqual(messages, self.message_2 | self.message_3)

    def test_properties_field_search_char(self):
        # search on text properties
        self.message_1.attributes = [{
            'name': 'mychar',
            'type': 'char',
            'value': 'Test',
            'definition_changed': True,
        }]
        self.message_2.attributes = {'mychar': 'TeSt'}

        messages = self._search(self.env['test_orm.message'], [('attributes.mychar', '=', 'Test')])
        self.assertEqual(messages, self.message_1, "Should be able to search on a properties field")
        messages = self._search(self.env['test_orm.message'], [('attributes.mychar', '=', '"Test"')])
        self.assertFalse(messages)
        messages = self._search(self.env['test_orm.message'], [('attributes.mychar', 'ilike', 'test')])
        self.assertEqual(messages, self.message_1 | self.message_2)
        messages = self.env['test_orm.message'].search([('attributes.mychar', 'not ilike', 'test')])
        self.assertEqual(messages, self.message_3)
        messages = self._search(self.env['test_orm.message'], [('attributes.mychar', 'ilike', '"test"')])
        self.assertFalse(messages)

        for forbidden_char in '! ()"\'.':
            searches = (
                f'mychar{forbidden_char}',
                f'my{forbidden_char}char',
                f'{forbidden_char}mychar',
            )
            for search in searches:
                with self.assertRaises(ValueError), self.assertQueryCount(0):
                    self.env['test_orm.message'].search([(f'attributes.{search}', '=', 'Test')])

        # search falsy properties
        self.message_3.discussion = self.message_2.discussion
        self.message_3.attributes = [{'name': 'mychar', 'value': False}]
        self.assertEqual(self._get_sql_properties(self.message_3), {'mychar': False})
        messages = self._search(self.env['test_orm.message'], [('attributes.mychar', '=', False)])
        self.assertEqual(messages, self.message_3)

        # search falsy properties when the key doesn't exist in the dict
        # message 2 properties is False, message 3 properties doesn't exist in database
        self.message_2.attributes = [{'name': 'mychar', 'value': False}]
        self.env.cr.execute(
            "UPDATE test_orm_message SET attributes = '{}' WHERE id = %s",
            [self.message_3.id],
        )
        messages = self._search(self.env['test_orm.message'], [('attributes.mychar', '=', False)])
        self.assertEqual(messages, self.message_2 | self.message_3)

        messages = self._search(self.env['test_orm.message'], [('attributes.mychar', '!=', False)])
        self.assertEqual(messages, self.message_1)

        # message 1 property contain a string but is not falsy so it's not returned
        # TODO comparing to True makes no sense
        messages = self.env['test_orm.message'].search([('attributes.mychar', '!=', True)])
        self.assertEqual(messages, self.message_2 | self.message_3)

        messages = self.env['test_orm.message'].search([('attributes.mychar', '=', True)])
        self.assertEqual(messages, self.message_1)

        # message 3 is now null instead of being an empty dict
        self.env.cr.execute(
            "UPDATE test_orm_message SET attributes = NULL WHERE id = %s",
            [self.message_3.id],
        )

        messages = self._search(self.env['test_orm.message'], [('attributes.mychar', '=', False)])
        self.assertEqual(messages, self.message_2 | self.message_3)

        messages = self._search(self.env['test_orm.message'], [('attributes.mychar', '!=', False)])
        self.assertEqual(messages, self.message_1)

    def test_properties_field_search_float(self):
        # search on float
        self.message_1.attributes = [{
            'name': 'myfloat',
            'type': 'float',
            'value': 3.14,
            'definition_changed': True,
        }]
        self.message_2.attributes = {'myfloat': 5.55}
        messages = self._search(self.env['test_orm.message'], [('attributes.myfloat', '>', 4.4)])
        self.assertEqual(messages, self.message_2)
        messages = self._search(self.env['test_orm.message'], [('attributes.myfloat', '<', 4.4)])
        self.assertEqual(messages, self.message_1)
        messages = self._search(self.env['test_orm.message'], [('attributes.myfloat', '>', 1.1)])
        self.assertEqual(messages, self.message_1 | self.message_2)
        messages = self._search(self.env['test_orm.message'], [('attributes.myfloat', '<=', 1.1)])
        self.assertFalse(messages)
        messages = self._search(self.env['test_orm.message'], [('attributes.myfloat', '=', 3.14)])
        self.assertEqual(messages, self.message_1)

    def test_properties_field_search_integer(self):
        # search on integer
        self.messages.discussion = self.discussion_1
        self.message_1.attributes = [{
            'name': 'myint',
            'type': 'integer',
            'value': 33,
            'definition_changed': True,
        }]
        self.message_2.attributes = {'myint': 111}
        self.message_3.attributes = {'myint': -2}

        messages = self._search(self.env['test_orm.message'], [('attributes.myint', '>', 4)])
        self.assertEqual(messages, self.message_1 | self.message_2)
        messages = self._search(self.env['test_orm.message'], [('attributes.myint', '<', 4)])
        self.assertEqual(messages, self.message_3)
        messages = self._search(self.env['test_orm.message'], [('attributes.myint', '=', 111)])
        self.assertEqual(messages, self.message_2)
        # search on the JSONified value (operator "->>")
        messages = self._search(self.env['test_orm.message'], [('attributes.myint', 'ilike', '1')])
        self.assertEqual(messages, self.message_2)
        messages = self._search(self.env['test_orm.message'], [('attributes.myint', 'not ilike', '1')])
        self.assertEqual(messages, self.message_1 | self.message_3)

    def test_properties_field_search_many2many(self):
        self.messages.discussion = self.discussion_1
        partners = self.env['test_orm.partner'].create([{'name': 'A'}, {'name': 'B'}, {'name': 'C'}])
        self.message_1.attributes = [{
            'name': 'mymany2many',
            'type': 'many2many',
            'comodel': 'test_orm.partner',
            'value': partners.ids,
            'definition_changed': True,
        }]
        self.message_2.attributes = {'mymany2many': [partners[1].id]}
        self.message_3.attributes = {'mymany2many': [partners[2].id]}

        # NOTE: filtered won't work because each message can point to a
        # different model or even have a different data type
        messages = self.env['test_orm.message'].search(
            [('attributes.mymany2many', 'in', partners[0].ids)])
        self.assertEqual(messages, self.message_1)
        messages = self.env['test_orm.message'].search(
            [('attributes.mymany2many', 'in', partners[1].ids)])
        self.assertEqual(messages, self.message_1 | self.message_2)
        messages = self.env['test_orm.message'].search(
            [('attributes.mymany2many', 'in', partners[2].ids)])
        self.assertEqual(messages, self.message_1 | self.message_3)
        messages = self.env['test_orm.message'].search(
            [('attributes.mymany2many', 'not in', partners[0].ids)])
        self.assertEqual(messages, self.message_2 | self.message_3)

        # IN operator (not supported on many2many and return weird results)
        messages = self.env['test_orm.message'].search(
            [('attributes.mymany2many', 'in', partners[0:2].ids)])
        self.assertEqual(messages, self.message_2)  # should be self.message_1 | self.message_2

    def test_properties_field_search_many2one(self):
        self.messages.discussion = self.discussion_1
        self.message_1.attributes = [{
            'name': 'mypartner',
            'type': 'many2one',
            'comodel': 'test_orm.partner',
            'value': self.partner.id,
            'definition_changed': True,
        }]
        self.message_2.attributes = {'mypartner': self.partner_2.id}
        self.message_3.attributes = {'mypartner': False}

        # NOTE: filtered won't work because each message can point to a
        # different model or even have a different data type
        messages = self.env['test_orm.message'].search(
            [('attributes.mypartner', 'in', [self.partner.id, self.partner_2.id])])
        self.assertEqual(messages, self.message_1 | self.message_2)

        messages = self.env['test_orm.message'].search(
            [('attributes.mypartner', 'not in', [self.partner.id, self.partner_2.id])])
        self.assertEqual(messages, self.message_3)

        messages = self.env['test_orm.message'].search(
            [('attributes.mypartner', 'ilike', self.partner.display_name)])
        self.assertFalse(messages, "The ilike on relational properties is not supported")

    def test_properties_field_search_tags(self):
        self.messages.discussion = self.discussion_1
        self.message_1.attributes = [{
            'name': 'mytags',
            'type': 'tags',
            'value': ['a', 'b'],
            'tags': [['a', 'A', 1], ['b', 'B', 2], ['aa', 'AA', 3]],
            'definition_changed': True,
        }]
        self.message_2.attributes = {'mytags': ['b']}
        self.message_3.attributes = {'mytags': ['aa']}

        messages = self.env['test_orm.message'].search([('attributes.mytags', 'in', 'a')])
        self.assertEqual(messages, self.message_1)
        # the search is done on the JSONified value (operator "->>")
        messages = self.env['test_orm.message'].search([('attributes.mytags', 'ilike', 'a')])
        self.assertEqual(messages, self.message_1 | self.message_3)
        messages = self.env['test_orm.message'].search([('attributes.mytags', 'not ilike', 'a')])
        self.assertEqual(messages, self.message_2)
        messages = self.env['test_orm.message'].search([('attributes.mytags', 'in', 'b')])
        self.assertEqual(messages, self.message_1 | self.message_2)
        messages = self.env['test_orm.message'].search([('attributes.mytags', 'in', 'aa')])
        self.assertEqual(messages, self.message_3)
        messages = self.env['test_orm.message'].search([('attributes.mytags', 'not in', 'b')])
        self.assertEqual(messages, self.message_3)
        # the search is done on the JSONified value (operator "->>")
        messages = self.env['test_orm.message'].search([('attributes.mytags', 'ilike', '["aa"]')])
        self.assertEqual(messages, self.message_3)

        # IN operator on array
        messages = self.env['test_orm.message'].search([('attributes.mytags', 'in', [])])
        self.assertFalse(messages)
        messages = self.env['test_orm.message'].search([('attributes.mytags', 'not in', [])])
        self.assertEqual(messages, self.message_1 | self.message_2 | self.message_3)
        messages = self.env['test_orm.message'].search([('attributes.mytags', 'in', ['a', 'b'])])
        self.assertEqual(messages, self.message_1 | self.message_2)
        messages = self.env['test_orm.message'].search([('attributes.mytags', 'in', ['b', 'a'])])
        self.assertEqual(messages, self.message_1 | self.message_2)
        messages = self.env['test_orm.message'].search([('attributes.mytags', 'in', ['aa'])])
        self.assertEqual(messages, self.message_3)
        messages = self.env['test_orm.message'].search([('attributes.mytags', 'in', ['aa', 'b'])])
        self.assertEqual(messages, self.message_3 | self.message_2)
        messages = self.env['test_orm.message'].search([('attributes.mytags', 'not in', ['a', 'b'])])
        self.assertEqual(messages, self.message_3)

    def test_properties_field_search_unaccent(self):
        if not self.registry.has_unaccent:
            # To enable unaccent feature:
            # CREATE EXTENSION unaccent;
            msg = "unaccent not enabled"
            raise unittest.SkipTest(msg)

        Model = self.env['test_orm.message']
        (self.message_1 | self.message_2).discussion = self.discussion_1
        # search on text properties
        self.message_1.attributes = [{
            'name': 'mychar',
            'type': 'char',
            'value': 'Hélène',
            'definition_changed': True,
        }]
        self.message_2.attributes = {'mychar': 'Helene'}

        result = self._search(Model, [('attributes.mychar', 'ilike', 'Helene')])
        self.assertEqual(self.message_1 | self.message_2, result)

        result = self._search(Model, [('attributes.mychar', 'ilike', 'hélène')])
        self.assertEqual(self.message_1 | self.message_2, result)

        result = self._search(Model, [('attributes.mychar', '=ilike', 'hél%')])
        self.assertEqual(self.message_1 | self.message_2, result)

        result = self._search(Model, [('attributes.mychar', 'not ilike', 'Helene')])
        self.assertNotIn(self.message_1, result)
        self.assertNotIn(self.message_2, result)

        result = self._search(Model, [('attributes.mychar', 'not ilike', 'hélène')])
        self.assertNotIn(self.message_1, result)
        self.assertNotIn(self.message_2, result)

        result = self._search(Model, [('attributes.mychar', 'not ilike', '')])
        self.assertFalse(result)

    def test_properties_field_search_orderby_string(self):
        """Test that we can order record by properties string values."""
        (self.message_1 | self.message_2 | self.message_3).discussion = self.discussion_1
        self.message_1.attributes = [{
            'name': 'mychar',
            'type': 'char',
            'value': 'BB',
            'definition_changed': True,
        }]
        self.message_2.attributes = {'mychar': 'AA'}
        self.message_3.attributes = {'mychar': 'CC'}

        result = self.env['test_orm.message'].search(
            domain=[['attributes.mychar', '!=', False]],
            order='attributes.mychar ASC')
        self.assertEqual(result[0], self.message_2)
        self.assertEqual(result[1], self.message_1)
        self.assertEqual(result[2], self.message_3)

        result = self.env['test_orm.message'].search(
            domain=[['attributes.mychar', '!=', False]],
            order='attributes.mychar DESC')
        self.assertEqual(result[0], self.message_3)
        self.assertEqual(result[1], self.message_1)
        self.assertEqual(result[2], self.message_2)

    def test_properties_field_search_order_integer(self):
        """Test that we can order record by properties integer values."""
        (self.message_1 | self.message_2 | self.message_3).discussion = self.discussion_1
        self.message_1.attributes = [{
            'name': 'myinteger',
            'type': 'integer',
            'value': 22,
            'definition_changed': True,
        }]
        self.message_2.attributes = {'myinteger': 111}
        self.message_3.attributes = {'myinteger': 33}

        result = self.env['test_orm.message'].search(
            domain=[['attributes.myinteger', '!=', False]],
            order='attributes.myinteger ASC')
        self.assertEqual(result[0], self.message_1)
        self.assertEqual(result[1], self.message_3)
        self.assertEqual(result[2], self.message_2)

        result = self.env['test_orm.message'].search(
            domain=[['attributes.myinteger', '!=', False]],
            order='attributes.myinteger DESC')
        self.assertEqual(result[0], self.message_2)
        self.assertEqual(result[1], self.message_3)
        self.assertEqual(result[2], self.message_1)

    def test_properties_field_search_order_injection(self):
        """Check the restriction on the property name."""
        self.message_1.attributes = [{
            'name': 'myinteger',
            'type': 'integer',
            'value': 22,
            'definition_changed': True,
        }]

        for c in '! ()"\'.':
            orders = (
                f'attributes.myinteger{c} ASC',
                f'attributes.my{c}integer ASC',
                f'attribut{c}es.myinteger ASC',
            )

            if c == ' ':
                # allow multiple spaces after the property name
                orders = orders[1:]

            for order in orders:
                with self.assertRaises(UserError), self.assertQueryCount(0):
                    self.env['test_orm.message'].search(domain=[], order=order)

    def test_properties_field_search(self):
        with self.assertRaises(ValueError):
            self.env['test_orm.message'].search([('attributes', '=', '"Test"')])

    def test_properties_field_search_read_false(self):
        Model = self.env['test_orm.message']

        discussion = self.env['test_orm.discussion'].create({
            'name': 'Test Discussion',
            'participants': [Command.link(self.user.id)],
        })

        message = self.env['test_orm.message'].create({
            'name': 'Test Message',
            'discussion': discussion.id,
            'author': self.user.id,
        })

        discussion.attributes_definition = [{
            'name': 'discussion_test',
            'string': 'Discussion Test',
            'type': 'char',
        }]

        message_values = Model.search_read([('id', '=', message.id)])
        self.assertNotIn('value', message_values[0]['attributes'][0], 'Value should not be set')
