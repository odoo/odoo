"""Declarative XML formats: UBL (UblFormat) and CII (CiiFormat, see cii.py).

A format is a frozen value: its identifiers, the section building each part of the document and the
rule packs checking it. Formats are derived from one another by copy (`XmlFormat.derive`), never by
inheritance, so a change to the sections of a format cannot reach another format, unless both
reference the same section on purpose.

    BIS3 = UblFormat(code='ubl_bis3', ..., sections={...}, rule_packs=(NL_RULES, ...))
    XRECHNUNG = BIS3.derive(code='xrechnung', sections={'buyer_reference': LeitwegBuyerReference()}, rule_packs=(DE_RULES,))

Sections are stateless objects. Specialise one by subclassing it, then select the subclass in the
formats that need it. A section reads its inputs from the `XmlContext`, never from other formats.

A module adding a node to the lines of a format doesn't replace its lines section: it adds a line section,
run on every line once the document is built. Line sections compose: two modules adding two line
sections to the same format both reach its lines, whatever lines section the format has.

    fmt.derive(code=fmt.code, line_sections={'accounting_cost': BuyerAccountingCost()})
"""
from dataclasses import dataclass, field, replace
from types import MappingProxyType

from lxml import etree

from odoo.addons.account_edi_ubl_cii.tools import CreditNote, Invoice
from odoo.addons.account_edi_ubl_cii.ubl_format.reading import InvoiceImport

NSMAP = MappingProxyType({
    'cac': "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    'cbc': "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    'ext': "urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2",
})


@dataclass(frozen=True)
class DocKind:
    """ The kind of document being exported.

    A format adding its own kind (e.g. the PINT AE invoice out of scope of tax, type code 480) declares
    a new DocKind with the same `family` and `process` as the kind it specialises: every section asking
    "is this a credit note?" or "is this self-billing?" keeps working without knowing the new kind.

    :param code:        Unique name of the kind.
    :param family:      'invoice', 'credit_note' or 'order': the UBL document and its line/quantity tags.
    :param process:     'billing', 'selfbilling' or 'ordering': the business process (IBT-023 / BT-23).
    :param type_code:   Default UNCL1001 type code (BT-3, the OrderTypeCode of an order).
    """
    code: str
    family: str
    process: str
    type_code: int

    @property
    def is_credit_note(self):
        return self.family == 'credit_note'

    @property
    def is_self_billing(self):
        return self.process == 'selfbilling'


INVOICE = DocKind('invoice', 'invoice', 'billing', 380)
CREDIT_NOTE = DocKind('credit_note', 'credit_note', 'billing', 381)
SELF_INVOICE = DocKind('self_invoice', 'invoice', 'selfbilling', 389)
SELF_CREDIT_NOTE = DocKind('self_credit_note', 'credit_note', 'selfbilling', 261)

DEFAULT_KINDS = MappingProxyType({kind.code: kind for kind in (INVOICE, CREDIT_NOTE, SELF_INVOICE, SELF_CREDIT_NOTE)})

# DocKind family -> the template of its document (see account.tools.dict_to_xml).
DEFAULT_TEMPLATES = MappingProxyType({'invoice': Invoice, 'credit_note': CreditNote})


@dataclass(frozen=True, eq=False)
class DocumentLine:
    """ A line of the exported document, as built by the lines section of the format (see
    `XmlContext.add_line`).

    :param node:        The line element: InvoiceLine, CreditNoteLine, DebitNoteLine or OrderLine.
    :param base_line:   The base line the line reports, None for a line reporting none (e.g. the line of
                        a prepayment of a ZATCA final invoice).
    :param index:       The position of the line in the document, from 1.
    """
    node: dict
    base_line: dict | None
    index: int

    @property
    def record(self):
        """ The record of the base line: an account.move.line, a pos.order.line, a sale.order.line, ...
        Not a record for the lines Odoo adds (e.g. a tax emptying line).
        """
        return self.base_line.get('record') if self.base_line else None


class XmlContext:
    """ What a section may read while building: the format, the Odoo builder providing data helpers
    (taxes, partners, ...) and the export values computed by the format's Preparation.
    """

    def __init__(self, fmt, builder, vals):
        self.format = fmt
        self.builder = builder
        self.vals = vals
        self.lines = []

    @property
    def env(self):
        return self.builder.env

    @property
    def document_node(self):
        return self.vals['document_node']

    @property
    def invoice(self):
        return self.vals.get('invoice')

    @property
    def order(self):
        return self.vals.get('order')

    @property
    def supplier(self):
        return self.vals['supplier']

    @property
    def customer(self):
        return self.vals['customer']

    @property
    def company(self):
        return self.vals['company']

    @property
    def currency(self):
        return self.vals['currency']

    @property
    def kind(self):
        """ The DocKind of the exported document, None when it's not an account.move. """
        code = self.builder._get_document_type(self.vals)
        kinds = self.format.kinds if self.format else DEFAULT_KINDS
        return kinds.get(code)

    def section(self, name):
        return self.format.sections[name]

    def add_line(self, node, base_line, index):
        """ Registers the line `node` built by the lines section, for the line sections of the format.
        Returns `node`.
        """
        self.lines.append(DocumentLine(node, base_line, index))
        return node

    def memo(self, key, compute):
        """ The value `compute()` computed once per export: e.g. a total read by several sections. """
        memo = self.vals.setdefault('_ubl_memo', {})
        if key not in memo:
            memo[key] = compute()
        return memo[key]


class Preparation:
    """ Computes the export values of an invoice once, before any section is built: the document kind,
    the parties, the currency and the base lines.

    It calls the builder's `_ubl_add_values_*` hooks, so that a module adjusting them for every UBL
    format reaches this one too (e.g. account_peppol exports on behalf of the parent company).
    """

    def prepare(self, builder, invoice):
        vals = {'invoice': invoice.with_context(lang=invoice.partner_id.lang)}
        builder._ubl_add_values_document_type(vals)
        builder._ubl_add_values_company(vals, invoice.company_id)
        builder._ubl_add_values_currency(vals, invoice.currency_id)
        if invoice.is_sale_document():
            customer = invoice.partner_id
            supplier = invoice.company_id.partner_id
            delivery = invoice.partner_shipping_id or customer
        else:
            customer = invoice.company_id.partner_id
            supplier = invoice.partner_id
            delivery = customer.child_ids.filtered(lambda p: p.type == 'delivery')[:1] or customer
        builder._ubl_add_values_supplier(vals, supplier)
        builder._ubl_add_values_customer(vals, customer)
        builder._ubl_add_values_delivery(vals, delivery)

        base_lines, vals['tax_lines'] = invoice._get_rounded_base_and_tax_lines()
        vals['base_lines'] = builder._preprocess_base_lines(invoice, base_lines)
        return vals


class Finalization:
    """ Turns the rendered document into the bytes of the file, e.g. after signing it. """

    def finalize(self, ctx, xml_tree):
        return etree.tostring(xml_tree, xml_declaration=True, encoding='UTF-8')


class Section:
    """ Builds one part of the document, in place in `ctx.document_node`. """

    def build(self, ctx):
        raise NotImplementedError


class LineSection:
    """ Builds one part of every line of the document, in place in `line.node` (see DocumentLine), once
    the sections have built the document. The line templates order the nodes it adds.
    """

    def build(self, ctx, line):
        raise NotImplementedError


class RulePack:
    """ A set of validation rules, named after the specification defining them (e.g. 'NL-R-002').

    `check` returns {constraint_key: error message or falsy}.
    """
    name = None

    def applies(self, ctx):
        return True

    def check(self, ctx):
        raise NotImplementedError


class Excluding(RulePack):
    """ `rule_pack` without the rules a format doesn't apply, by constraint key. """

    def __init__(self, rule_pack, *keys):
        self.rule_pack = rule_pack
        self.keys = frozenset(keys)
        self.name = rule_pack.name

    def applies(self, ctx):
        return self.rule_pack.applies(ctx)

    def check(self, ctx):
        return {key: error for key, error in self.rule_pack.check(ctx).items() if key not in self.keys}


@dataclass(frozen=True)
class XmlFormat:
    """ An XML format: identifiers, sections and rule packs. UblFormat and CiiFormat only add their
    namespaces; the defaults of `kinds`, `preparation` and `templates` are the UBL invoice's.

    :param code:                The `invoice_edi_format` value.
    :param customization_ids:   Process ('billing', 'selfbilling') -> CustomizationID (BT-24). A process
                                missing from the mapping is not supported by the format.
    :param profile_ids:         Process -> ProfileID (BT-23).
    :param sections:            Section name -> Section.
    :param line_sections:       Line section name -> LineSection, run on every line of the document.
    :param rule_packs:          Rule packs run on the built document.
    :param kinds:               DocKind code -> DocKind supported by the format.
    :param preparation:         The Preparation computing the export values.
    :param templates:           DocKind family -> the template of the document.
    :param namespaces:          Prefix -> namespace, added to the UBL ones (NSMAP).
    :param family_namespaces:   DocKind family -> {prefix -> namespace}, replacing `namespaces` for the
                                documents of that family.
    :param finalization:        The Finalization turning the rendered document into bytes.
    :param readers:             Reader name -> Reader, reading a document into a record (see reading.py).
                                A format without readers doesn't import documents.
    :param line_readers:        Line reader name -> LineReader, run on every line of the document read by
                                the 'lines' reader.
    :param document_import:     The pipeline running the readers: InvoiceImport, or OrderImport for an order.
    """
    code: str
    customization_ids: MappingProxyType
    profile_ids: MappingProxyType
    sections: MappingProxyType
    line_sections: MappingProxyType = field(default=MappingProxyType({}))
    rule_packs: tuple = ()
    kinds: MappingProxyType = field(default=DEFAULT_KINDS)
    preparation: Preparation = field(default_factory=Preparation)
    templates: MappingProxyType = field(default=DEFAULT_TEMPLATES)
    namespaces: MappingProxyType = field(default=MappingProxyType({}))
    family_namespaces: MappingProxyType = field(default=MappingProxyType({}))
    finalization: Finalization = field(default_factory=Finalization)
    readers: MappingProxyType = field(default=MappingProxyType({}))
    line_readers: MappingProxyType = field(default=MappingProxyType({}))
    document_import: InvoiceImport = field(default_factory=InvoiceImport)

    def __post_init__(self):
        for attr in (
            'customization_ids', 'profile_ids', 'sections', 'line_sections', 'kinds', 'templates', 'namespaces',
            'family_namespaces', 'readers', 'line_readers',
        ):
            object.__setattr__(self, attr, MappingProxyType(dict(getattr(self, attr))))

    def derive(
        self, *, code, customization_ids=None, profile_ids=None, sections=None, line_sections=None,
        rule_packs=None, kinds=None, preparation=None, templates=None, namespaces=None, family_namespaces=None,
        finalization=None, readers=None, line_readers=None, document_import=None,
    ):
        """ A new format, copy of this one with the given changes.

        `sections`, `line_sections`, `kinds`, `templates`, `namespaces`, `family_namespaces`, `readers` and
        `line_readers` are merged into the copied ones, the other parameters replace them. A section, a
        line section, a reader or a line reader given as None is removed.
        """
        def merge(current, changes):
            return {name: value for name, value in {**current, **(changes or {})}.items() if value is not None}

        return replace(
            self,
            code=code,
            customization_ids=self.customization_ids if customization_ids is None else customization_ids,
            profile_ids=self.profile_ids if profile_ids is None else profile_ids,
            sections=merge(self.sections, sections),
            line_sections=merge(self.line_sections, line_sections),
            rule_packs=self.rule_packs if rule_packs is None else tuple(rule_packs),
            kinds={**self.kinds, **(kinds or {})},
            preparation=self.preparation if preparation is None else preparation,
            templates={**self.templates, **(templates or {})},
            namespaces={**self.namespaces, **(namespaces or {})},
            family_namespaces={**self.family_namespaces, **(family_namespaces or {})},
            finalization=self.finalization if finalization is None else finalization,
            readers=merge(self.readers, readers),
            line_readers=merge(self.line_readers, line_readers),
            document_import=self.document_import if document_import is None else document_import,
        )

    def customization_id(self, process):
        return self.customization_ids.get(process)

    def profile_id(self, process):
        return self.profile_ids.get(process)

    def prepare(self, builder, record):
        """ The export values of `record` (an invoice, an order), the `vals` of the XmlContext. """
        return self.preparation.prepare(builder, record)

    def nsmap(self, kind):
        """ The namespaces of a document of this kind. """
        return {
            **self.namespaces,
            **self.family_namespaces.get(kind.family, {}),
        }

    def render(self, ctx):
        """ Builds the whole document in `ctx.document_node`: each section in the order of `sections`
        (see EN16931_UBL), then each line section on every line the lines section registered.
        """
        kind = ctx.kind
        ctx.vals['document_node'] = {
            '_template': self.templates[kind.family],
            '_nsmap': self.nsmap(kind),
        }
        ctx.lines = []
        for section in self.sections.values():
            if isinstance(section, Section):
                section.build(ctx)
        for line_section in self.line_sections.values():
            for line in ctx.lines:
                line_section.build(ctx, line)
        return ctx.document_node

    def finalize(self, ctx, xml_tree):
        """ The bytes of the file of the rendered document `xml_tree` (see Finalization). """
        return self.finalization.finalize(ctx, xml_tree)

    def import_document(self, builder, record, file_data):
        """ Fills `record` from the document of `file_data`: an invoice without lines (see reading.py), or
        an order (see order_reading.py).
        """
        if not self.readers:
            raise NotImplementedError(f"The format {self.code} has no readers: it doesn't import documents.")
        self.document_import.run(self, builder, record, file_data)

    def check(self, ctx):
        constraints = {}
        for rule_pack in self.rule_packs:
            if rule_pack.applies(ctx):
                constraints.update(rule_pack.check(ctx))
        return constraints


class UblFormat(XmlFormat):
    """ A UBL format: the UBL namespaces, the default one named after the root element of the template of
    the document (Invoice, CreditNote, Order).
    """

    def nsmap(self, kind):
        document = self.templates[kind.family]['_tag']
        return {
            None: f"urn:oasis:names:specification:ubl:schema:xsd:{document}-2",
            **NSMAP,
            **super().nsmap(kind),
        }
