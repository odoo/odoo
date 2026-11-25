# Part of Odoo. See LICENSE file for full copyright and licensing details.

from lxml import etree

from odoo.addons.base.tests.test_ir_ui_view import ViewCase

CARD = """
    <templates>
        <t t-name="card"><field name="name"/></t>
    </templates>
"""


class TestHierarchyView(ViewCase):

    def assertValidHierarchy(self, arch):
        return self.assertValid(arch, model='res.partner')

    def assertInvalidHierarchy(self, arch, expected_message):
        self.assertInvalid(arch, expected_message, model='res.partner')

    def test_valid(self):
        view = self.assertValidHierarchy(f'<hierarchy parent_field="parent_id" label="Contacts">{CARD}</hierarchy>')
        result = self.env['res.partner'].get_views([(view.id, 'hierarchy')])
        fields = result['models']['res.partner']['fields']
        self.assertIn('parent_id', fields)
        arch = etree.fromstring(result['views']['hierarchy']['arch'])
        self.assertEqual(
            {node.get('name') for node in arch.xpath('/hierarchy/field')},
            {'parent_id'},
            "the parent field is added to the arch",
        )

    def test_card_id(self):
        card_view = self.View.create({
            'name': 'partner card',
            'model': 'res.partner',
            'type': 'card',
            'arch': f'<card>{CARD}</card>',
        })
        view = self.assertValidHierarchy(f'<hierarchy parent_field="parent_id" card_id="{card_view.id}"/>')
        result = self.env['res.partner'].get_views([(view.id, 'hierarchy')])
        arch = etree.fromstring(result['views']['hierarchy']['arch'])
        self.assertEqual(len(arch.xpath("/hierarchy/card/templates/t[@t-name='card']")), 1)

    def test_invalid_card_id(self):
        self.assertInvalidHierarchy(
            '<hierarchy parent_field="parent_id" card_id="partner_card"/>',
            "Invalid card_id 'partner_card' in hierarchy view, it must be a view id",
        )

    def test_no_card(self):
        self.assertInvalidHierarchy(
            '<hierarchy parent_field="parent_id"/>',
            "Hierarchy view must have a card_id attribute or a templates tag",
        )

    def test_two_templates(self):
        self.assertInvalidHierarchy(
            f'<hierarchy parent_field="parent_id">{CARD}{CARD}</hierarchy>',
            "Hierarchy view can contain only one templates tag",
        )

    def test_invalid_child_node(self):
        self.assertInvalidHierarchy(
            f'<hierarchy parent_field="parent_id"><div/>{CARD}</hierarchy>',
            "Hierarchy child can only be field or template, got div",
        )

    def test_no_parent_field(self):
        self.assertInvalidHierarchy(
            f'<hierarchy>{CARD}</hierarchy>',
            "Hierarchy view must have a parent_field attribute",
        )

    def test_invalid_parent_field(self):
        for parent_field_name, expected_message in [
            ('unknown_field', "Field 'unknown_field' set as parent_field does not exist on model 'res.partner'"),
            ('child_ids', "Field 'child_ids' set as parent_field must be a many2one field"),
            ('country_id', "Field 'country_id' set as parent_field must target the model of the view 'res.partner'"),
        ]:
            with self.subTest(parent_field_name=parent_field_name):
                self.assertInvalidHierarchy(
                    f'<hierarchy parent_field="{parent_field_name}">{CARD}</hierarchy>',
                    expected_message,
                )

    def test_invalid_attribute(self):
        self.assertInvalidHierarchy(
            f'<hierarchy parent_field="parent_id" child_field="child_ids">{CARD}</hierarchy>',
            "Invalid attributes (child_field) in hierarchy view.",
        )
