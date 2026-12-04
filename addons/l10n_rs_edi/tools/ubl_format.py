"""RS eFaktura: the Serbian UBL 2.1 of the SEF (Sistem elektronskih faktura).

* https://www.efaktura.gov.rs/

It derives from the generic UBL_21. Compared to it:
* the parties are identified by their PIB (endpoint scheme 9948), their registration number (MB) and,
  for a public body, its JBKJS;
* a credit note references the invoice it reverses;
* the InvoicePeriod gives the date of the tax obligation (DescriptionCode);
* the unit code of the "unit" is H87 (piece), not C62.
"""
from odoo.tools.business_data import split_vat

from odoo.addons.account_edi_ubl_cii.ubl_format.ubl_21 import UBL_21, Ubl21Header, Ubl21Lines, Ubl21Party

RS_CUSTOMIZATION_ID = 'urn:cen.eu:en16931:2017#compliant#urn:mfin.gov.rs:srbdt:2022#conformant#urn:mfin.gov.rs:srbdtext:2022'


class RsHeader(Ubl21Header):
    """ The reference to the reversed invoice and the date of the tax obligation. """

    def build(self, ctx):
        super().build(ctx)
        invoice = ctx.invoice
        if invoice.move_type == 'out_refund' and invoice.reversed_entry_id:
            ctx.document_node['cac:BillingReference'] = {
                'cbc:ID': {'_text': invoice.reversed_entry_id.name},
                'cbc:IssueDate': {'_text': invoice.reversed_entry_id.invoice_date},
            }
        ctx.document_node['cac:InvoicePeriod'] = {
            'cbc:DescriptionCode': {
                '_text': '0' if invoice.move_type == 'out_refund' else invoice.l10n_rs_tax_date_obligations_code,
            },
        }


class RsParty(Ubl21Party):
    """ The PIB as endpoint, the JBKJS of a public body and the registration number (MB). """

    def party_node(self, ctx, partner):
        party_node = super().party_node(ctx, partner)
        vat_country, vat_number = split_vat(partner.vat, default_country_code='RS')
        party_node['cbc:EndpointID'] = {
            '_text': vat_number,
            'schemeID': '9948',
        }
        if partner.country_code == 'RS' and partner.l10n_rs_edi_public_funds:
            party_node['cac:PartyIdentification'] = {
                'cbc:ID': {
                    '_text': f'JBKJS: {partner.l10n_rs_edi_public_funds}',
                },
            }
        if vat_country == 'RS' and partner._check_vat_number(vat_country, vat_number):
            party_node['cac:PartyTaxScheme']['cbc:CompanyID'] = {'_text': vat_country + vat_number}
        party_node['cac:PartyLegalEntity']['cbc:CompanyID'] = {'_text': partner.l10n_rs_edi_registration_number}
        return party_node


class RsLines(Ubl21Lines):
    """ The SEF uses H87 (piece) instead of C62 (one) as unit code. """

    def quantity_node(self, ctx, vals):
        quantity_node = super().quantity_node(ctx, vals)
        if quantity_node['unitCode'] == 'C62':
            quantity_node['unitCode'] = 'H87'
        return quantity_node


RS_EFAKTURA = UBL_21.derive(
    code='ubl_rs',
    customization_ids={'billing': RS_CUSTOMIZATION_ID},
    sections={
        'header': RsHeader(),
        'supplier_party': RsParty('supplier'),
        'customer_party': RsParty('customer'),
        'lines': RsLines(),
    },
)
