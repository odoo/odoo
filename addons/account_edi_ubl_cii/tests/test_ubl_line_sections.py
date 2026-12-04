from contextlib import contextmanager
from unittest.mock import patch

from lxml import etree

from odoo import fields
from odoo.tests import tagged

from odoo.addons.account_edi_ubl_cii.tests.common import (
    TestUblBis3Common,
    TestUblCiiBECommon,
)
from odoo.addons.account_edi_ubl_cii.ubl_format import LineReader, LineSection


class LineNote(LineSection):
    """ A note per line, with the position of the line and the name of its product. """

    def build(self, ctx, line):
        line.node['cbc:Note'] = {'_text': f'{line.index}: {line.record.product_id.name}'}


class BuyerAccountingCost(LineSection):
    """ BT-133: the buyer's accounting reference of the line. """

    def build(self, ctx, line):
        line.node['cbc:AccountingCost'] = {'_text': f'AC-{line.index}'}


class BuyerAccountingCostReader(LineReader):
    """ BT-133, as the label of the line. """

    def read(self, ictx, line):
        if accounting_cost := line.tree.findtext('./{*}AccountingCost'):
            line.create_values['name'] = accounting_cost


class SellerItemId(LineSection):
    """ BT-155 of a Factur-X line: the seller's identifier of the item, numbered after the line. """

    def build(self, ctx, line):
        line.node['ram:SpecifiedTradeProduct']['ram:SellerAssignedID'] = {'_text': f'ITEM-{line.index}'}


class SellerItemIdReader(LineReader):
    """ BT-155 of a Factur-X line, as the label of the line. """

    def read(self, ictx, line):
        if item_id := line.tree.findtext('./{*}SpecifiedTradeProduct/{*}SellerAssignedID'):
            line.create_values['name'] = item_id


@contextmanager
def with_derived_format(builder, **changes):
    """ The format of `builder` derived with `changes`, as a module overriding `_xml_format` would. """
    builder_class = type(builder)
    fmt = builder._xml_format()
    derived = fmt.derive(code=fmt.code, **changes)
    with patch.object(builder_class, '_xml_format', lambda self: derived):
        yield derived


@tagged('post_install_l10n', 'post_install', '-at_install', *TestUblBis3Common.extra_tags)
class TestUblLineSections(TestUblBis3Common, TestUblCiiBECommon):

    _test_user_groups = None  # FIXME list needed groups

    def setUp(self):
        super().setUp()
        tax_21 = self.percent_tax(21.0)
        self.invoice = self._create_invoice(
            invoice_date=fields.Date.from_string('2019-02-01'),
            partner_id=self.partner_be,
            invoice_line_ids=[
                self._prepare_invoice_line(product_id=self._create_product(name='Desk', lst_price=100.0, taxes_id=tax_21)),
                self._prepare_invoice_line(product_id=self._create_product(name='Chair', lst_price=50.0, taxes_id=tax_21)),
            ],
            post=True,
        )

    def _export_lines(self, builder, invoice, line_tag):
        xml_content, errors = builder._export_invoice(invoice)
        self.assertFalse(errors)
        return etree.fromstring(xml_content).findall(f'./{{*}}{line_tag}')

    def _assert_line_sections_reach_every_line(self, builder):
        with with_derived_format(builder, line_sections={'note': LineNote(), 'accounting_cost': BuyerAccountingCost()}):
            line_nodes = self._export_lines(builder, self.invoice, 'InvoiceLine')

        self.assertEqual(
            [(node.findtext('./{*}Note'), node.findtext('./{*}AccountingCost')) for node in line_nodes],
            [('1: Desk', 'AC-1'), ('2: Chair', 'AC-2')],
        )
        # The template of the line orders the nodes the line sections add.
        tags = [etree.QName(child).localname for child in line_nodes[0]]
        self.assertEqual(tags[:5], ['ID', 'Note', 'InvoicedQuantity', 'LineExtensionAmount', 'AccountingCost'])

    def test_line_sections_en16931(self):
        self._assert_line_sections_reach_every_line(self.env['account.edi.xml.ubl_bis3'])

    def test_line_sections_ubl_21(self):
        self._assert_line_sections_reach_every_line(self.env['account.edi.xml.ubl_21'])

    def test_line_sections_credit_note(self):
        reversal = self.invoice._reverse_moves()
        reversal.action_post()
        builder = self.env['account.edi.xml.ubl_bis3']
        with with_derived_format(builder, line_sections={'accounting_cost': BuyerAccountingCost()}):
            line_nodes = self._export_lines(builder, reversal, 'CreditNoteLine')
        self.assertEqual([node.findtext('./{*}AccountingCost') for node in line_nodes], ['AC-1', 'AC-2'])

    def test_line_section_removed(self):
        fmt = self.env['account.edi.xml.ubl_bis3']._xml_format()
        fmt = fmt.derive(code=fmt.code, line_sections={'note': LineNote(), 'accounting_cost': BuyerAccountingCost()})
        fmt = fmt.derive(code=fmt.code, line_sections={'note': None})
        self.assertEqual(list(fmt.line_sections), ['accounting_cost'])

    def test_line_readers(self):
        builder = self.env['account.edi.xml.ubl_bis3']
        with with_derived_format(builder, line_sections={'accounting_cost': BuyerAccountingCost()}):
            xml_content, _errors = builder._export_invoice(self.invoice)
        attachment = self.env['ir.attachment'].create({
            'mimetype': 'application/xml',
            'name': 'invoice.xml',
            'raw': xml_content,
        })
        with with_derived_format(builder, line_readers={'accounting_cost': BuyerAccountingCostReader()}):
            bill = self._import_invoice_as_attachment_on(attachment=attachment)
        self.assertRecordValues(bill.invoice_line_ids, [
            {'name': 'AC-1', 'price_unit': 100.0},
            {'name': 'AC-2', 'price_unit': 50.0},
        ])

    def test_line_sections_and_readers_facturx(self):
        builder = self.env['account.edi.xml.cii']
        with with_derived_format(builder, line_sections={'item_id': SellerItemId()}):
            xml_content, _errors = builder._export_invoice(self.invoice)
        line_nodes = etree.fromstring(xml_content).findall('./{*}SupplyChainTradeTransaction/{*}IncludedSupplyChainTradeLineItem')
        self.assertEqual(
            [node.findtext('./{*}SpecifiedTradeProduct/{*}SellerAssignedID') for node in line_nodes],
            ['ITEM-1', 'ITEM-2'],
        )

        attachment = self.env['ir.attachment'].create({
            'mimetype': 'application/xml',
            'name': 'factur-x.xml',
            'raw': xml_content,
        })
        with with_derived_format(builder, line_readers={'item_id': SellerItemIdReader()}):
            bill = self._import_invoice_as_attachment_on(attachment=attachment)
        self.assertRecordValues(bill.invoice_line_ids, [
            {'name': 'ITEM-1', 'price_unit': 100.0},
            {'name': 'ITEM-2', 'price_unit': 50.0},
        ])
