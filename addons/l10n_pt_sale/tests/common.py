from odoo import Command, fields
from odoo.tests import new_test_user

from odoo.addons.l10n_pt_certification.tests.common import TestL10nPtCommon
from odoo.addons.l10n_pt_sale.models.l10n_pt_at_series import (
    AT_SERIES_WORKING_DOCUMENT_SAFT_TYPE_MAP,
)

SALE_REPORT = 'sale.action_report_saleorder'

# A customer's portal signature: a 1x1 PNG.
SIGNATURE = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII='


class TestL10nPtSaleCommon(TestL10nPtCommon):
    """
    A quotation (OR) is issued -- numbered, signed and locked -- when it first reaches the customer or
    another document. Confirming an unissued one makes it the sales order (NE), in place; confirming an
    issued one leaves it as issued and confirms a new sales order copied from it.

    ``confirm()`` is the back-office Confirm, ``accept()`` the customer's signature on the portal,
    ``confirm_in_place()`` core's `action_confirm` called directly, ``issue()`` a first print.
    """

    @classmethod
    def get_default_groups(cls):
        return super().get_default_groups() | cls.quick_ref('sales_team.group_sale_manager')

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        # ==== Users ====
        cls.salesman = new_test_user(
            cls.env,
            login='pt_salesman',
            groups='base.group_user,sales_team.group_sale_salesman',
            company_id=cls.company_pt.id,
            company_ids=[Command.set((cls.company_pt + cls.branch_pt).ids)],
        )

        # ==== AT series: quotations and sales orders, for 2026 ====
        cls.series_or = cls.series_factory(document_type='quotation')
        cls.series_ne = cls.series_factory(document_type='sales_order')

        # ==== Online payments: a provider paying into the bank journal of the RG series ====
        cls.payment_provider = cls.env['payment.provider'].create({
            'name': "Dummy Provider",
            'code': 'none',
            'state': 'test',
            'is_published': True,
            'company_id': cls.company_pt.id,
            'payment_method_ids': [Command.set(cls.env.ref('payment.payment_method_unknown').ids)],
        })
        cls._create_dummy_payment_method_for_provider(provider=cls.payment_provider, journal=cls.series_rg.journal_id)

    # -------------------------------------------------------------------------
    # Factories
    # -------------------------------------------------------------------------

    @classmethod
    def series_factory(cls, **overrides):
        """``TestL10nPtCommon.series_factory``; a quotation or sales order series has no journal."""
        if prefix := AT_SERIES_WORKING_DOCUMENT_SAFT_TYPE_MAP.get(overrides.get('document_type')):
            overrides = {'prefix': prefix, 'journal_id': False, **overrides}
        return super().series_factory(**overrides)

    @classmethod
    def make_order(cls, lines=None, partner=None, date_order=None, pricelist=None, company=None, **vals):
        """
        A quotation of ``company_pt`` to ``partner_pt``, dated now, with one 100.00 line of ``product_a`` at
        the PT normal VAT rate; ``lines`` are the values of each line over those defaults, records allowed.
        Its salesperson is ``salesman``, or nobody in a company that user has no access to.
        """
        company = company or cls.company_pt
        partner = cls.partner_pt if partner is None else partner
        line_defaults = {
            'product_id': cls.product_a,
            'product_uom_qty': 1,
            'price_unit': 100.0,
            'tax_ids': cls._default_sale_tax(company),
        }

        def line_vals(line):
            if line.get('display_type'):
                return line
            return cls._line_vals('sale.order.line', line_defaults, line)

        return cls.env['sale.order'].with_company(company).create({
            'company_id': company.id,
            'partner_id': partner.id,
            'date_order': date_order or fields.Datetime.now(),
            'user_id': cls.salesman.id if company in cls.salesman.company_ids else False,
            **({'pricelist_id': pricelist.id} if pricelist else {}),
            'order_line': [Command.create(line_vals(line)) for line in (lines or [{}])],
            **vals,
        })

    @classmethod
    def confirm(cls, quotation):
        """Confirm ``quotation`` from its form; return the sales order: itself, or its copy if it was issued."""
        action = quotation.action_l10n_pt_confirm()
        # Confirmed in place, the form gets what `action_confirm` returns, which may be another action.
        if isinstance(action, dict) and action.get('res_model') == 'sale.order' and action.get('res_id'):
            return quotation.browse(action['res_id'])
        return quotation

    @classmethod
    def confirm_in_place(cls, quotation):
        """Confirm ``quotation`` itself, by core's `action_confirm`, as over RPC."""
        quotation.action_confirm()
        return quotation

    @classmethod
    def accept(cls, quotation, signer="Cliente PT"):
        """
        The customer signs ``quotation`` on its portal page, as `/my/orders/<id>/accept` does; return the
        sales order confirmed.
        """
        orders_before = quotation.l10n_pt_sales_order_ids
        quotation.write({'signed_by': signer, 'signed_on': fields.Datetime.now(), 'signature': SIGNATURE})
        quotation.with_context(sale_include_signature=True)._validate_order()
        return (quotation.l10n_pt_sales_order_ids - orders_before) or quotation

    @classmethod
    def send(cls, orders):
        """Open the send wizard of ``orders``, as the Send button does."""
        return orders.action_quotation_send()

    @classmethod
    def cancel(cls, records, reason="Cliente desistiu"):
        """Cancel orders as the Cancel button does, giving ``reason`` for the issued ones."""
        if records._name != 'sale.order':
            return super().cancel(records, reason)
        action = records.action_cancel()
        if isinstance(action, dict) and action.get('res_model') == 'l10n_pt.cancel':
            wizard = records.env['l10n_pt.cancel'].with_context(action['context']).create({'l10n_pt_cancel_reason': reason})
            wizard.button_cancel()
        return records

    @classmethod
    def pay_online(cls, order, amount=None, automatic_invoice=False, user=None):
        """
        A transaction paying ``amount`` (all) of ``order``, confirmed and post-processed as
        `/payment/status/poll` does; as ``user`` through sudo if given. ``automatic_invoice`` also invoices it.
        """
        cls.env['ir.config_parameter'].sudo().set_param('sale.automatic_invoice', str(automatic_invoice))
        transaction = cls.env['payment.transaction'].sudo().create({
            'provider_id': cls.payment_provider.id,
            'payment_method_id': cls.env.ref('payment.payment_method_unknown').id,
            'reference': f"{order.name}-{len(order.sudo().transaction_ids) + 1}",
            'amount': order.amount_total if amount is None else amount,
            'currency_id': order.currency_id.id,
            'partner_id': order.partner_id.id,
            'operation': 'online_redirect',
            'sale_order_ids': [Command.set(order.ids)],
        })
        processed = transaction.with_user(user).sudo() if user else transaction
        processed._set_done()
        processed._post_process()
        return transaction

    @classmethod
    def invoice(cls, orders, method='delivered', amount=None):
        """
        The invoices of the Create Invoice wizard for ``orders``: regular (``delivered``), or a down payment
        (``percentage``, ``fixed``) of ``amount``.
        """
        invoices_before = orders.invoice_ids
        orders.env['sale.advance.payment.inv'].with_context(
            active_model='sale.order',
            active_ids=orders.ids,
        ).create({
            'advance_payment_method': method,
            **({'amount': amount} if method == 'percentage' else {}),
            **({'fixed_amount': amount} if method == 'fixed' else {}),
        }).create_invoices()
        return orders.invoice_ids - invoices_before

    @classmethod
    def print_pdf(cls, records, report=None):
        return super().print_pdf(records, report or (SALE_REPORT if records._name == 'sale.order' else None))

    @classmethod
    def preview(cls, records, report=None):
        return super().preview(records, report or (SALE_REPORT if records._name == 'sale.order' else None))
