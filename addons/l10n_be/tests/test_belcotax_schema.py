# Part of Odoo. See LICENSE file for full copyright and licensing details.

from decimal import Decimal

from odoo.tests import BaseCase, tagged

from odoo.addons.l10n_be.models import belcotax_schema


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestBelcotaxSchema(BaseCase):

    def test_validator(self):
        amount = {'type': 'number', 'minimum': 0, 'multipleOf': Decimal('0.01')}
        self.assertFalse(belcotax_schema.validate(amount, Decimal('0.29')))
        self.assertTrue(belcotax_schema.validate(amount, Decimal('0.295')))
        self.assertTrue(belcotax_schema.validate(amount, Decimal('-1')))
        self.assertTrue(belcotax_schema.validate(amount, '1'))
        enum = {'type': 'string', 'oneOf': [{'const': '0'}, {'const': '1'}]}
        self.assertFalse(belcotax_schema.validate(enum, '1'))
        self.assertTrue(belcotax_schema.validate(enum, '2'))
        language = belcotax_schema.get_resource_schemas()[belcotax_schema.CONTACT_SCHEMA]['properties']['l']
        self.assertFalse(belcotax_schema.validate(language, 'nl'))
        self.assertTrue(belcotax_schema.validate(language, 'en'))

    def test_fiche_schemas(self):
        schema = belcotax_schema.get_fiche_schemas(2026)['281.50']
        self.assertEqual(belcotax_schema.get_schema_id(schema), 'urn:f:d:2026:50:9')
        fiche = {'$s': 'urn:f:d:2026:50:9', 'k': 'f', 'b': 'p', 'c': 'c', 'd': 'o', '2060': Decimal('50.00')}
        self.assertFalse(belcotax_schema.validate(schema, fiche))
        self.assertTrue(belcotax_schema.validate(schema, {**fiche, '9999': 1}))

    def test_resource_schemas(self):
        schemas = belcotax_schema.get_resource_schemas()
        self.assertEqual(set(schemas), {
            belcotax_schema.DELETE_FICHE_SCHEMA,
            belcotax_schema.CONTACT_SCHEMA,
            belcotax_schema.ORGANISATION_SCHEMA,
            belcotax_schema.PERSON_SCHEMA,
        })
        # Resources of the example file of Belcotax-on-web
        for resource in (
            {'$s': 'urn:r:d:c:1:fr', 'k': 'testContactData', 'fn': ['FirstName1'], 'ln': ['LastName1'], 'e': 'test@test.be', 'l': 'nl'},
            {'$s': 'urn:r:d:o:1:fr', 'k': 'testOrganisation', 'i': {'cbein': '0308357159'}, 'n': {'fr': 'Finances'}, 'f': 'FPS',
             'a': {'n': '33', 's': 'Boulevard du Roi Albert II', 'c': 'Schaerbeek', 'p': '1030', 'l': '150'}},
            {'$s': 'urn:r:d:p:1:fr', 'k': 'testPersonWithNn', 'i': {'ssin': '99090999997'}, 'fn': ['FirstName'], 'ln': ['LastName'],
             'a': {'n': '33', 's': 'Boulevard du Roi Albert II', 'c': 'Schaerbeek', 'p': '1030', 'l': '150'}},
        ):
            schema = schemas[belcotax_schema.get_schema_id({'$id': resource['$s']})]
            self.assertFalse(belcotax_schema.validate(schema, resource), resource['k'])
        address_errors = belcotax_schema.validate(schemas[belcotax_schema.ORGANISATION_SCHEMA], {
            '$s': 'urn:r:d:o:1:fr', 'k': 'o', 'n': {'fr': 'Finances'}, 'a': {'s': 'Rue de la Loi'},
        })
        self.assertEqual(address_errors, ["/a: the property l is required"])
