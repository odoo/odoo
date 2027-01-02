# Part of Odoo. See LICENSE file for full copyright and licensing details.
import logging
from datetime import date
from dateutil.relativedelta import relativedelta

from odoo import Command, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.addons.account.models.chart_template import template

_logger = logging.getLogger(__name__)


class AccountChartTemplate(models.AbstractModel):
    _inherit = "account.chart.template"

    @api.model
    def _install_demo(self, companies):
        if not isinstance(companies, models.BaseModel):
            companies = self.env['res.company'].browse(companies)
        in_without_state = companies.filtered(lambda c: c.chart_template == "in" and not c.state_id)
        if in_without_state:
            _logger.warning('Error while loading Indian-Accounting demo data in the companies "%s". State is not set in the company.', companies.mapped('name'))
        return super()._install_demo(companies - in_without_state)

    @template(template='in', model='res.company', demo=True)
    def _l10n_in_res_company_demo(self):
        return {
            self.env.company.id: {
                'account_use_credit_limit': True,
                'account_credit_limit': 10000,
                'l10n_in_gst_registration_type': 'regular',
                'l10n_in_tcs_feature': True,
                'l10n_in_tds_feature': True,
                'l10n_in_edi_production_env': False,
            },
        }

    @template(template='in', model='res.partner.category', demo=True)
    def _l10n_in_res_partner_category_demo(self):
        return {
            'res_partner_category_registered': {
                'name': 'Registered',
                'color': 2,
            },
            'res_partner_category_unregistered': {
                'name': 'Unregistered',
                'color': 3,
            },
        }

    @template(template='in', model='res.partner', demo=True)
    def _l10n_in_res_partner_demo(self):
        company = self.env.company
        inter_state_ref = 'base.state_in_ts'
        intra_state_ref = 'base.state_in_gj'
        default_partner_dict = {'country_id': 'base.in', 'company_id': company.id}
        return {
            'res_partner_registered_customer': {
                **default_partner_dict,
                'name': 'B2B Customer (Within State)',
                'category_id': 'res_partner_category_registered',
                'l10n_in_gst_treatment': 'regular',
                'street': '201, Second Floor, IT Tower 4',
                'street2': 'InfoCity Gate - 1, Infocity',
                'city': 'Gandhinagar',
                'state_id': 'base.state_in_gj',
                'zip': '382010',
                'vat': '24AABCT1332L2ZD',
            },
            'res_partner_registered_customer_inter_state': {
                **default_partner_dict,
                'name': 'B2B Customer (Outside State)',
                'category_id': 'res_partner_category_registered',
                'l10n_in_gst_treatment': 'regular',
                'street': 'floor-1, Maddikunta-Ankanpally Village',
                'street2': 'Post box No 2, NH-65',
                'city': 'Hyderabad',
                'state_id': inter_state_ref,
                'zip': '500014',
                'vat': '36AAACM4154G1ZO',
            },
            'res_partner_unregistered_customer':{
                **default_partner_dict,
                'name': 'B2C Customer (Within State)',
                'category_id': 'res_partner_category_unregistered',
                'l10n_in_gst_treatment': 'unregistered',
                'street': 'B105, yogeshwar Tower',
                'state_id': intra_state_ref,
                'city': 'Rajkot',
                'zip': '360001'
            },
            'res_partner_unregistered_customer_inter_state':{
                **default_partner_dict,
                'name': 'B2C Customer (Outside State)',
                'category_id': 'res_partner_category_unregistered',
                'l10n_in_gst_treatment': 'unregistered',
                'street': '80, Sarojini Devi Road',
                'city': 'Hyderabad',
                'state_id': inter_state_ref,
                'zip': '500003'
            },
            'res_partner_registered_supplier_1': {
                **default_partner_dict,
                'name': 'Supplier',
                'category_id': 'res_partner_category_registered',
                'l10n_in_gst_treatment': 'regular',
                'street': '19, Ground Floor',
                'street2': 'Survey Road,Vadipatti',
                'city': 'Madurai',
                'state_id': 'base.state_in_tn',
                'zip': '625218',
                'vat': '33AAACC6789G1DB',
            },
            'res_partner_registered_supplier_2': {
                **default_partner_dict,
                'name': 'Odoo In Private Limited',
                'category_id': 'res_partner_category_registered',
                'l10n_in_gst_treatment': 'regular',
                'street': '401, Fourth Floor, IT Tower 4',
                'street2': 'InfoCity Gate - 1, Infocity',
                'city': 'Hyderabad',
                'state_id': inter_state_ref,
                'zip': '500014',
                'vat': '36AACCT6304M1ZB',
            },
            'res_partner_sez': {
                'name': 'Coolware SEZ Unit',
                'l10n_in_gst_treatment': 'special_economic_zone',
                'street': 'Plot 102',
                'street2': 'Gift City',
                'city': 'Gandhinagar',
                'zip': '382335',
                'state_id': intra_state_ref,
                'country_id': 'base.in',
                'vat': '24AAACC1234F1Z7',
            },
        }

    @template(model='account.move', demo=True)
    def _get_demo_data_move(self, template_code):
        if template_code == "in":
            # We set every invoice to previous month's date because we want to align it with default return period of GSTR-1
            previous_month_date = fields.Date.context_today(self) - relativedelta(months=1)
            return {
                # Demo for GSTR-1
                # Demo of B2B (business-to-business) Taxable supplies made to other registered person.
                self.company_xmlid('demo_invoice_b2b_sec_4a_1'): {
                    'move_type': 'out_invoice',
                    'partner_id': 'res_partner_registered_customer',
                    'invoice_user_id': 'base.user_demo',
                    'invoice_date_due': previous_month_date,
                    'invoice_date': previous_month_date,
                    'journal_id': 'sale',
                    'invoice_line_ids': [
                        Command.create({
                            'product_id': 'product.consu_delivery_01',
                            'quantity': 5,
                            'price_unit': 50000.0,
                            'tax_ids': [Command.set(['sgst_sale_18'])],
                        }),
                        Command.create({
                            'product_id': 'product.consu_delivery_02',
                            'quantity': 2,
                            'price_unit': 40000.0,
                            'tax_ids': [Command.set(['sgst_sale_18'])],
                        }),
                    ],
                },
                self.company_xmlid('demo_invoice_b2b_sec_4b_1'): {
                    'move_type': 'out_invoice',
                    'partner_id': 'res_partner_registered_customer_inter_state',
                    'invoice_user_id': 'base.user_demo',
                    'invoice_payment_term_id': 'account.account_payment_term_15days',
                    'invoice_date': previous_month_date,
                    'journal_id': 'sale',
                    'invoice_line_ids': [
                        Command.create({
                            'product_id': 'product.consu_delivery_01',
                            'quantity': 1,
                            'price_unit': 50000.0,
                            'tax_ids': [Command.set(['igst_sale_18_rc'])],
                        }),
                        Command.create({
                            'product_id': 'product.consu_delivery_02',
                            'quantity': 1,
                            'price_unit': 40000.0,
                            'tax_ids': [Command.set(['igst_sale_18_rc'])],
                        }),
                    ],
                },
                # This invoice is reversed later.
                self.company_xmlid('demo_invoice_b2b_sec_4a_2'): {
                    'move_type': 'out_invoice',
                    'partner_id': 'res_partner_registered_customer',
                    'invoice_user_id': 'base.user_demo',
                    'invoice_date_due': previous_month_date,
                    'invoice_date': previous_month_date,
                    'journal_id': 'sale',
                    'invoice_line_ids': [
                        Command.create({
                            'product_id': 'product.consu_delivery_01',
                            'quantity': 3,
                            'price_unit': 50000.0,
                            'tax_ids': [Command.set(['sgst_sale_18'])],
                        }),
                    ],
                },
                #  Demo of B2CL (business to consumer - Large) Taxable supplies made to other unregistered Person and invoice value is more than INR 1 lakh.
                self.company_xmlid('demo_invoice_b2cl_1'): {
                    'move_type': 'out_invoice',
                    'partner_id': 'res_partner_unregistered_customer_inter_state',
                    'invoice_user_id': 'base.user_demo',
                    'invoice_payment_term_id': 'account.account_payment_term_30days',
                    'invoice_date': previous_month_date,
                    'journal_id': 'sale',
                    'invoice_line_ids': [
                        Command.create({
                            'product_id': 'product.consu_delivery_01',
                            'quantity': 2,
                            'price_unit': 50000.0,
                            'tax_ids': [Command.set(['igst_sale_18'])],
                        }),
                        Command.create({
                            'product_id': 'product.consu_delivery_02',
                            'quantity': 3,
                            'price_unit': 40000.0,
                            'tax_ids': [Command.set(['igst_sale_18'])],
                        }),
                    ],
                },
                self.company_xmlid('demo_invoice_b2cl_2'): {
                    'move_type': 'out_invoice',
                    'partner_id': 'res_partner_unregistered_customer_inter_state',
                    'invoice_user_id': 'base.user_demo',
                    'invoice_date_due': previous_month_date,
                    'invoice_date': previous_month_date,
                    'l10n_in_gst_treatment': 'consumer',
                    'journal_id': 'sale',
                    'invoice_line_ids': [
                        Command.create({
                            'product_id': 'product.consu_delivery_02',
                            'quantity': 3,
                            'price_unit': 40000.0,
                            'tax_ids': [Command.set(['igst_sale_18'])],
                        }),
                    ],
                },
                # Demo of Exports, SEZ/SEZ and deemed exports.
                self.company_xmlid('demo_invoice_export'): {
                    'move_type': 'out_invoice',
                    'partner_id': 'base.res_partner_3',
                    'invoice_user_id': 'base.user_demo',
                    'invoice_payment_term_id': 'account.account_payment_term_end_following_month',
                    'invoice_date': previous_month_date,
                    'l10n_in_shipping_bill_number': '999704',
                    'l10n_in_shipping_bill_date': previous_month_date,
                    'l10n_in_shipping_port_code_id': 'l10n_in.port_code_inixy1',
                    'journal_id': 'sale',
                    'invoice_line_ids': [
                        Command.create({
                            'product_id': 'product.consu_delivery_01',
                            'quantity': 2,
                            'price_unit': 50000.0,
                            'tax_ids': [Command.set(['igst_sale_18_exp'])],
                        }),
                        Command.create({
                            'product_id': 'product.consu_delivery_02',
                            'quantity': 5,
                            'price_unit': 40000.0,
                            'tax_ids': [Command.set(['igst_sale_18_exp'])],
                        }),
                    ]
                },
                self.company_xmlid('demo_invoice_sez'): {
                    'move_type': 'out_invoice',
                    'partner_id': 'res_partner_sez',
                    'invoice_user_id': 'base.user_demo',
                    'invoice_payment_term_id': 'account.account_payment_term_21days',
                    'invoice_date': previous_month_date,
                    'journal_id': 'sale',
                    'invoice_line_ids': [
                        Command.create({
                            'product_id': 'product.consu_delivery_01',
                            'quantity': 2,
                            'price_unit': 50000.0,
                            'tax_ids': [Command.set(['igst_sale_18'])],
                        }),
                        Command.create({
                            'product_id': 'product.consu_delivery_02',
                            'quantity': 1,
                            'price_unit': 40000.0,
                            'tax_ids': [Command.set(['igst_sale_18'])],
                        }),
                    ]
                },
                self.company_xmlid('demo_invoice_deemed_exp'): {
                    'move_type': 'out_invoice',
                    'partner_id': 'res_partner_registered_customer_inter_state',
                    'invoice_user_id': 'base.user_demo',
                    'invoice_date_due': previous_month_date,
                    'invoice_date': previous_month_date,
                    'l10n_in_gst_treatment': 'deemed_export',
                    'journal_id': 'sale',
                    'invoice_line_ids': [
                        Command.create({
                            'product_id': 'product.consu_delivery_01',
                            'quantity': 4,
                            'price_unit': 50000.0,
                            'tax_ids': [Command.set(['igst_sale_18'])],
                        }),
                        Command.create({
                            'product_id': 'product.consu_delivery_02',
                            'quantity': 1,
                            'price_unit': 40000.0,
                            'tax_ids': [Command.set(['igst_sale_18'])],
                        }),
                    ],
                },
                # Demo of B2CS (business to consumer small) Taxable supplies made to other unregistered Person and below INR 1 lakh invoice value.
                self.company_xmlid('demo_invoice_b2cs'): {
                    'move_type': 'out_invoice',
                    'partner_id': 'res_partner_unregistered_customer',
                    'invoice_user_id': 'base.user_demo',
                    'invoice_date_due': previous_month_date,
                    'invoice_date': previous_month_date,
                    'l10n_in_gst_treatment': 'consumer',
                    'journal_id': 'sale',
                    'invoice_line_ids': [
                        Command.create({
                            'product_id': 'product.consu_delivery_01',
                            'quantity': 1,
                            'price_unit': 50000.0,
                            'tax_ids': [Command.set(['sgst_sale_18'])],
                        }),
                    ],
                },
                # Demo of Nil Rated, Exempted and Non GST supplies.
                self.company_xmlid('demo_invoice_nil_rated'): {
                    'move_type': 'out_invoice',
                    'partner_id': 'res_partner_unregistered_customer_inter_state',
                    'invoice_user_id': 'base.user_demo',
                    'invoice_date_due': previous_month_date,
                    'invoice_date': previous_month_date,
                    'l10n_in_gst_treatment': 'consumer',
                    'journal_id': 'sale',
                    'invoice_line_ids': [
                        Command.create({
                            'name': self.env._('Clay Lamps'),
                            'quantity': 1,
                            'price_unit': 65000.0,
                            'tax_ids': [Command.set(['nil_rated_sale'])],
                        }),
                    ]
                },
                self.company_xmlid('demo_invoice_exempt'): {
                    'move_type': 'out_invoice',
                    'partner_id': 'res_partner_unregistered_customer_inter_state',
                    'invoice_user_id': 'base.user_demo',
                    'invoice_payment_term_id': 'account.account_payment_term_15days',
                    'invoice_date': previous_month_date,
                    'l10n_in_gst_treatment': 'consumer',
                    'journal_id': 'sale',
                    'invoice_line_ids': [
                        Command.create({
                            'name': self.env._('Fire Wood'),
                            'quantity': 1,
                            'price_unit': 52000.0,
                            'tax_ids': [Command.set(['exempt_sale'])],
                        }),
                    ]
                },
                self.company_xmlid('demo_invoice_ngst'): {
                    'move_type': 'out_invoice',
                    'partner_id': 'res_partner_unregistered_customer_inter_state',
                    'invoice_user_id': 'base.user_demo',
                    'invoice_date_due': previous_month_date,
                    'invoice_date': previous_month_date,
                    'journal_id': 'sale',
                    'invoice_line_ids': [
                        Command.create({
                            'name': self.env._('NON-GST'),
                            'quantity': 1,
                            'price_unit': 75000.0,
                            'tax_ids': [Command.set(['non_gst_supplies_sale'])],
                        }),
                    ]
                },
                # Demo of credit note for registered person (b2b).
                self.company_xmlid('demo_invoice_cdnr'): {
                    'move_type': 'out_refund',
                    'partner_id': 'res_partner_registered_customer',
                    'invoice_user_id': 'base.user_demo',
                    'invoice_date_due': previous_month_date,
                    'invoice_date': previous_month_date,
                    'reversed_entry_id': 'demo_invoice_b2b_sec_4a_2',
                    'journal_id': 'sale',
                    'invoice_line_ids': [
                        Command.create({
                            'product_id': 'product.consu_delivery_01',
                            'quantity': 3,
                            'price_unit': 50000.0,
                            'tax_ids': [Command.set(['sgst_sale_18'])],
                        }),
                    ]
                },
                # Demo of credit note for unregistered person (b2c).
                self.company_xmlid('demo_invoice_cdnur'): {
                    'move_type': 'out_refund',
                    'partner_id': 'res_partner_unregistered_customer_inter_state',
                    'invoice_user_id': 'base.user_demo',
                    'invoice_date_due': previous_month_date,
                    'invoice_date': previous_month_date,
                    'l10n_in_gst_treatment': 'consumer',
                    'reversed_entry_id': 'demo_invoice_b2cl_2',
                    'journal_id': 'sale',
                    'invoice_line_ids': [
                        Command.create({
                            'product_id': 'product.consu_delivery_02',
                            'quantity': 3,
                            'price_unit': 40000.0,
                            'tax_ids': [Command.set(['igst_sale_18'])],
                        }),
                    ]
                },
                # Demo data for GSTR-2B
                # Demo of Purchase Received From Registered Taxpayers
                self.company_xmlid('demo_bill_b2b_1'): {
                    'move_type': 'in_invoice',
                    'partner_id': 'res_partner_registered_supplier_1',
                    'invoice_user_id': 'base.user_demo',
                    'invoice_payment_term_id': 'account.account_payment_term_immediate',
                    'invoice_date': previous_month_date,
                    'invoice_line_ids': [
                        Command.create({
                            'product_id': 'product.consu_delivery_01',
                            'quantity': 10,
                            'price_unit': 20000.0,
                            'tax_ids': [Command.set(['sgst_purchase_18'])],
                        }),
                        Command.create({
                            'product_id': 'product.consu_delivery_02',
                            'quantity': 5,
                            'price_unit': 22000.0,
                            'tax_ids': [Command.set(['sgst_purchase_18'])],
                        }),
                    ]
                },
                self.company_xmlid('demo_bill_b2b_2'): {
                    'move_type': 'in_invoice',
                    'partner_id': 'res_partner_registered_supplier_2',
                    'invoice_user_id': 'base.user_demo',
                    'invoice_payment_term_id': 'account.account_payment_term_15days',
                    'invoice_date': previous_month_date,
                    'invoice_line_ids': [
                        Command.create({
                            'product_id': 'product.consu_delivery_01',
                            'quantity': 7,
                            'price_unit': 20000.0,
                            'tax_ids': [Command.set(['igst_purchase_18'])],
                        }),
                        Command.create({
                            'product_id': 'product.consu_delivery_02',
                            'quantity': 5,
                            'price_unit': 22000.0,
                            'tax_ids': [Command.set(['igst_purchase_18'])],
                        }),
                    ]
                },
                self.company_xmlid('demo_bill_b2b_3'): {
                    'move_type': 'in_invoice',
                    'partner_id': 'res_partner_registered_supplier_1',
                    'invoice_user_id': 'base.user_demo',
                    'invoice_date_due': previous_month_date,
                    'invoice_date': previous_month_date,
                    'invoice_line_ids': [
                        Command.create({
                            'product_id': 'product.consu_delivery_01',
                            'quantity': 5,
                            'price_unit': 20000.0,
                            'tax_ids': [Command.set(['igst_purchase_18'])],
                        }),
                        Command.create({
                            'product_id': 'product.consu_delivery_02',
                            'quantity': 2,
                            'price_unit': 22000.0,
                            'tax_ids': [Command.set(['igst_purchase_18'])],
                        }),
                    ]
                },
                self.company_xmlid('demo_bill_b2b_4'): {
                    'move_type': 'in_invoice',
                    'partner_id': 'res_partner_registered_supplier_2',
                    'invoice_user_id': 'base.user_demo',
                    'invoice_date_due': previous_month_date,
                    'invoice_date': previous_month_date,
                    'invoice_line_ids': [
                        Command.create({
                            'product_id': 'product.consu_delivery_01',
                            'quantity': 6,
                            'price_unit': 20000.0,
                            'tax_ids': [Command.set(['sgst_purchase_18'])],
                        }),
                        Command.create({
                            'product_id': 'product.consu_delivery_02',
                            'quantity': 2,
                            'price_unit': 22000.0,
                            'tax_ids': [Command.set(['sgst_purchase_18'])],
                        }),
                    ]
                },
                # Details of Credit/Debit Notes for Registered Taxpayers
                self.company_xmlid('demo_bill_cdnr'): {
                    'move_type': 'in_refund',
                    'partner_id': 'res_partner_registered_supplier_1',
                    'invoice_user_id': 'base.user_demo',
                    'invoice_date_due': previous_month_date,
                    'invoice_date': previous_month_date,
                    'invoice_line_ids': [
                        Command.create({
                            'product_id': 'product.consu_delivery_01',
                            'quantity': 5,
                            'price_unit': 20000.0,
                            'tax_ids': [Command.set(['igst_purchase_18'])],
                        }),
                        Command.create({
                            'product_id': 'product.consu_delivery_02',
                            'quantity': 2,
                            'price_unit': 22000.0,
                            'tax_ids': [Command.set(['igst_purchase_18'])],
                        }),
                    ]
                },
                self.company_xmlid('demo_bill_dbnr'): {
                    'move_type': 'in_invoice',
                    'partner_id': 'res_partner_registered_supplier_1',
                    'invoice_user_id': 'base.user_demo',
                    'invoice_date_due': previous_month_date,
                    'invoice_date': previous_month_date,
                    'debit_origin_id': 'demo_bill_b2b_4',
                    'invoice_line_ids': [
                        Command.create({
                            'product_id': 'product.consu_delivery_01',
                            'quantity': 2,
                            'price_unit': 20000.0,
                            'tax_ids': [Command.set(['sgst_purchase_18'])],
                        }),
                        Command.create({
                            'product_id': 'product.consu_delivery_02',
                            'quantity': 1,
                            'price_unit': 22000.0,
                            'tax_ids': [Command.set(['sgst_purchase_18'])],
                        }),
                    ]
                },
                # Supplies received from compounding dealer and exempt/nil/non GST Supplies
                self.company_xmlid('demo_bill_exempt'): {
                    'move_type': 'in_invoice',
                    'partner_id': 'res_partner_registered_customer',
                    'invoice_user_id': 'base.user_demo',
                    'invoice_date_due': previous_month_date,
                    'invoice_date': previous_month_date,
                    'invoice_line_ids': [
                        Command.create({
                            'name': self.env._('Fire Wood'),
                            'quantity': 1,
                            'price_unit': 32000.0,
                            'tax_ids': [Command.set(['exempt_sale'])],
                        }),
                    ]
                },
                self.company_xmlid('demo_bill_nil_rated'): {
                    'move_type': 'in_invoice',
                    'partner_id': 'res_partner_unregistered_customer_inter_state',
                    'invoice_user_id': 'base.user_demo',
                    'invoice_date_due': previous_month_date,
                    'invoice_date': previous_month_date,
                    'invoice_line_ids': [
                        Command.create({
                            'name': self.env._('Clay Lamps'),
                            'quantity': 1,
                            'price_unit': 30000.0,
                            'tax_ids': [Command.set(['nil_rated_sale'])],
                        }),
                    ]
                },
                # Demo of IMP(Import) of supplies.
                self.company_xmlid('demo_bill_imp_of_supplies'): {
                    'move_type': 'in_invoice',
                    'partner_id': 'base.res_partner_3',
                    'invoice_user_id': 'base.user_demo',
                    'invoice_payment_term_id': 'account.account_payment_term_end_following_month',
                    'invoice_date': previous_month_date,
                    'invoice_line_ids': [
                        Command.create({
                            'product_id': 'product.consu_delivery_01',
                            'quantity': 10,
                            'price_unit': 20000.0,
                            'tax_ids': [Command.set(['igst_purchase_18'])],
                        }),
                    ]
                },
                # Demo bill with TDS entry
                self.company_xmlid('demo_bill_with_tds_entry'): {
                    'ref': 'MYS-91021146',
                    'move_type': 'in_invoice',
                    'partner_id': 'res_partner_registered_supplier_2',
                    'invoice_user_id': False,
                    'invoice_date': previous_month_date,
                    'invoice_line_ids': [
                        Command.create({
                            'name': self.env._('Integrated Managed Infrastructure Service'),
                            'quantity': 1,
                            'account_id': 'p2112',
                            'price_unit': 69132.78,
                            'tax_ids': [Command.set(['sgst_purchase_18', 'tds_10_us_393_1_6_iii_b'])],
                        }),
                    ],
                },
                **self._get_l10n_in_demo_msme_bills(),
            }
        return super()._get_demo_data_move(template_code)

    def _get_l10n_in_demo_msme_period_start(self):
        """ Start of the last complete half of the fiscal year: the period the MSME report opens on. """
        date = fields.Date.context_today(self) - relativedelta(months=6)
        period_start = self.env.company.compute_fiscalyear_dates(date)['date_from']
        if date >= period_start + relativedelta(months=6):
            period_start += relativedelta(months=6)
        return period_start

    def _get_l10n_in_demo_msme_bills(self):
        """ Bills of MSE suppliers in the period of the MSME report, covering each of its columns.
        The paid ones are matched with bank transactions labelled with their number
        (see _get_l10n_in_demo_msme_transactions).
        """
        period_start = self._get_l10n_in_demo_msme_period_start()
        period_end = period_start + relativedelta(months=6, days=-1)

        def bill(invoice_date, price_unit):
            return {
                'move_type': 'in_invoice',
                'partner_id': 'res_partner_registered_supplier_1',
                'invoice_user_id': 'base.user_demo',
                'invoice_date': invoice_date,
                'invoice_line_ids': [
                    Command.create({
                        'product_id': 'product.consu_delivery_01',
                        'quantity': 1,
                        'price_unit': price_unit,
                        'tax_ids': [Command.set(['igst_purchase_18'])],
                    }),
                ],
            }

        return {
            # Half paid within 45 days, the rest outstanding for more than 45 days
            self.company_xmlid('demo_bill_msme_1'): bill(period_start + relativedelta(days=5), 40000.0),
            # Paid after 45 days
            self.company_xmlid('demo_bill_msme_2'): bill(period_start + relativedelta(days=10), 15000.0),
            # Outstanding for 45 days or less
            self.company_xmlid('demo_bill_msme_3'): bill(period_end - relativedelta(days=15), 25000.0),
        }

    def _get_l10n_in_demo_msme_transactions(self):
        """ Payments of the MSME demo bills (amounts including 18% GST), labelled with the bill number so that they
        are matched with the bills. The first two bills are the first ones posted in the opening month of the period.
        """
        period_start = self._get_l10n_in_demo_msme_period_start()
        fiscal_year = self.env.company.compute_fiscalyear_dates(period_start)
        bill_prefix = f"BILL/{fiscal_year['date_from']:%y}-{fiscal_year['date_to']:%y}/{period_start.month:02}"
        return {
            # Half of the bill, within 45 days
            'demo_bank_statement_line_msme_1': {
                'journal_id': 'bank',
                'date': period_start + relativedelta(days=25),
                'partner_id': 'res_partner_registered_supplier_1',
                'payment_ref': f'{bill_prefix}/0001',
                'amount': -23600.00,
            },
            # After 45 days
            'demo_bank_statement_line_msme_2': {
                'journal_id': 'bank',
                'date': period_start + relativedelta(days=70),
                'partner_id': 'res_partner_registered_supplier_1',
                'payment_ref': f'{bill_prefix}/0002',
                'amount': -17700.00,
            },
        }

    @template(model='account.bank.statement', demo=True)
    def _get_demo_data_statement(self, template_code):
        return {} if template_code == 'in' else super()._get_demo_data_statement(template_code)

    @template(model='account.bank.statement.line', demo=True)
    def _get_demo_data_transactions(self, template_code):
        if template_code != 'in':
            return super()._get_demo_data_transactions(template_code)
        last_day = int(self.env.company.fiscalyear_last_day)
        last_month = int(self.env.company.fiscalyear_last_month)
        move_date = fields.Date.context_today(self) - relativedelta(months=1)  # This date is set for all moves
        if move_date > date(move_date.year, last_month, last_day):
            fiscal_year = "%s-%s" % (move_date.strftime('%y'), (move_date + relativedelta(years=1)).strftime('%y'))
        else:
            fiscal_year = "%s-%s" % ((move_date + relativedelta(years=-1)).strftime('%y'), move_date.strftime('%y'))
        return {
            'demo_bank_statement_line_0': {
                'journal_id': 'bank',
                'payment_ref': 'Capital',
                'amount': 100000.00,
            },
            'demo_bank_statement_line_1': {
                'journal_id': 'bank',
                'payment_ref': f'INV/{fiscal_year}/0001',
                'amount': 200000.00,
            },
            'demo_bank_statement_line_2': {
                'journal_id': 'bank',
                'payment_ref': f'INV/{fiscal_year}/0002',
                'amount': 90000.00,
            },
            'demo_bank_statement_line_3': {
                'journal_id': 'bank',
                'payment_ref': 'Rent',
                'amount': -20000.00,
            },
            'demo_bank_statement_line_4': {
                'journal_id': 'bank',
                'payment_ref': f'BILL/{fiscal_year}/{move_date.month:02}/0001',
                'amount': -110000.00,
            },
            'demo_bank_statement_line_5': {
                'journal_id': 'bank',
                'payment_ref': f'INV/{fiscal_year}/0009',
                'amount': 59000.00,
            },
            'demo_bank_statement_line_6': {
                'journal_id': 'bank',
                'payment_ref': 'Bank Charges',
                'amount': -5400.00,
            },
            'demo_bank_statement_line_7': {
                'journal_id': 'bank',
                'payment_ref': f'BILL/{fiscal_year}/{move_date.month:02}/0005',
                'amount': -32000.00,
            },
            **self._get_l10n_in_demo_msme_transactions(),
        }

    @template(model='ir.attachment', demo=True)
    def _get_demo_data_attachment(self, template_code):
        return {} if template_code == 'in' else super()._get_demo_data_attachment(template_code)

    @template(model='mail.message', demo=True)
    def _get_demo_data_mail_message(self, template_code):
        return {} if template_code == 'in' else super()._get_demo_data_mail_message(template_code)

    @template(model='mail.activity', demo=True)
    def _get_demo_data_mail_activity(self, template_code):
        return {} if template_code == 'in' else super()._get_demo_data_mail_activity(template_code)

    def _post_load_demo_data(self, template_code):
        if template_code == "in":
            # here the order of inv post is reversed so that we get correct order in UI
            invoices = (
                self.ref('demo_invoice_cdnur'),
                self.ref('demo_invoice_cdnr'),
                self.ref('demo_invoice_ngst'),
                self.ref('demo_invoice_exempt'),
                self.ref('demo_invoice_nil_rated'),
                self.ref('demo_invoice_b2cs'),
                self.ref('demo_invoice_deemed_exp'),
                self.ref('demo_invoice_sez'),
                self.ref('demo_invoice_export'),
                self.ref('demo_invoice_b2cl_2'),
                self.ref('demo_invoice_b2cl_1'),
                self.ref('demo_invoice_b2b_sec_4a_2'),
                self.ref('demo_invoice_b2b_sec_4b_1'),
                self.ref('demo_invoice_b2b_sec_4a_1'),
                self.ref('demo_bill_b2b_1'),
                self.ref('demo_bill_b2b_2'),
                self.ref('demo_bill_b2b_3'),
                self.ref('demo_bill_b2b_4'),
                self.ref('demo_bill_cdnr'),
                self.ref('demo_bill_dbnr'),
                self.ref('demo_bill_exempt'),
                self.ref('demo_bill_nil_rated'),
                self.ref('demo_bill_imp_of_supplies'),
                self.ref('demo_bill_with_tds_entry'),
                *(self.ref(f'demo_bill_msme_{i}') for i in range(1, 4)),
            )
            # Register the PAN entity of the demo supplier as an MSE (Form MSME-1)
            self.ref('res_partner_registered_supplier_1').l10n_in_pan_entity_id.write({
                'msme_type': 'micro',
                'msme_number': 'UDYAM-TN-01-1232131',
            })
            for move in invoices:
                try:
                    move.action_post()
                except (UserError, ValidationError):
                    _logger.exception('Error while posting demo data')
            if (bill := self.ref('demo_bill_with_tds_entry')).state == 'posted':
                try:
                    wizard = self.env['account.payment.register'].with_context(
                        active_model='account.move',
                        active_ids=bill.ids,
                    ).create({})
                    wizard._create_payments()
                except (UserError, ValidationError):
                    _logger.exception('Error while creating TDS Entry for demo data')
        else:
            super()._post_load_demo_data(template_code)
