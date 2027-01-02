# Part of Odoo. See LICENSE file for full copyright and licensing details.
from collections import defaultdict

from odoo import models, fields, api, Command, _
from odoo.exceptions import UserError, RedirectWarning, ValidationError
from odoo.fields import Domain
from odoo.tools import SQL, float_round, formatLang
from dateutil.relativedelta import relativedelta
import logging
_logger = logging.getLogger(__name__)


class AccountMove(models.Model):
    _inherit = 'account.move'

    @api.model
    def _l10n_ar_get_document_number_parts(self, document_number, document_type_code):
        # import shipments
        if document_type_code in ['66', '67']:
            pos = invoice_number = '0'
        else:
            pos, invoice_number = document_number.split('-')
        return {'invoice_number': int(invoice_number), 'point_of_sale': int(pos)}

    l10n_ar_afip_responsibility_type_id = fields.Many2one(
        'l10n_ar.afip.responsibility.type', string='ARCA Responsibility Type', help='Defined by ARCA to'
        ' identify the type of responsibilities that a person or a legal entity could have and that impacts in the'
        ' type of operations and requirements they need.')

    # Mostly used on reports
    l10n_ar_afip_concept = fields.Selection(
        compute='_compute_l10n_ar_afip_concept', selection='_get_afip_invoice_concepts', string="ARCA Concept",
        help="A concept is suggested regarding the type of the products on the invoice.")
    l10n_ar_afip_service_start = fields.Date(string='ARCA Service Start Date')
    l10n_ar_afip_service_end = fields.Date(string='ARCA Service End Date')
    l10n_ar_fx_note_id = fields.Many2one(
        'account.move', string="FX Note", readonly=True, copy=False, ondelete='set null', index='btree_not_null')
    l10n_ar_fx_note_pending = fields.Boolean(
        string="FX Note Pending", compute='_compute_l10n_ar_fx_note_pending',
        compute_sql='_compute_sql_l10n_ar_fx_note_pending', compute_sudo=True)

    def _is_manual_document_number(self):
        """ Document number should be manual input by user when the journal use documents and

        * if sales journal and not a ARCA pos (liquido producto case)
        * if purchase journal and not a ARCA pos (regular case of vendor bills)

        All the other cases the number should be automatic set, wiht only one exception, for pre-printed/online ARCA
        POS type, the first numeber will be always set manually by the user and then will be computed automatically
        from there """
        if self.country_code != 'AR':
            return super()._is_manual_document_number()

        # NOTE: There is a corner case where 2 sales documents can have the same number for the same DOC from a
        # different vendor, in that case, the user can create a new Sales Liquido Producto Journal
        return self.l10n_latam_use_documents and self.journal_id.type in ['purchase', 'sale'] and \
            not self.journal_id.l10n_ar_is_pos

    @api.constrains('move_type', 'journal_id')
    def _check_moves_use_documents(self):
        """ Do not let to create not invoices entries in journals that use documents """
        not_invoices = self.filtered(lambda x: x.company_id.account_fiscal_country_id.code == "AR" and x.journal_id.type in ['sale', 'purchase'] and x.l10n_latam_use_documents and not x.is_invoice())
        if not_invoices:
            raise ValidationError(_("The selected Journal can't be used in this transaction, please select one that doesn't use documents as these are just for Invoices."))

    @api.constrains('move_type', 'l10n_latam_document_type_id')
    def _check_invoice_type_document_type(self):
        """ LATAM module define that we are not able to use debit_note or invoice document types in an invoice refunds,
        However for Argentinian Document Type's 99 (internal type = invoice) we are able to used in a refund invoices.

        In this method we exclude the argentinian documents that can be used as invoice and refund from the generic
        constraint """
        docs_used_for_inv_and_ref = self.filtered(
            lambda x: x.country_code == 'AR' and
            x.l10n_latam_document_type_id.code in self._get_l10n_ar_codes_used_for_inv_and_ref() and
            x.is_refund())

        super(AccountMove, self - docs_used_for_inv_and_ref)._check_invoice_type_document_type()

    @api.depends('journal_id.l10n_ar_is_pos', 'journal_id.l10n_ar_afip_pos_system')
    def _compute_alerts(self):
        # EXTENDS 'account'
        super()._compute_alerts()

    def _get_afip_invoice_concepts(self):
        """ Return the list of values of the selection field. """
        return [('1', 'Products / Definitive export of goods'), ('2', 'Services'), ('3', 'Products and Services'),
                ('4', '4-Other (export)')]

    @api.depends('invoice_line_ids', 'invoice_line_ids.product_id', 'invoice_line_ids.product_id.type', 'journal_id')
    def _compute_l10n_ar_afip_concept(self):
        recs_afip, remaining = self.partitioned(lambda x: x.company_id.account_fiscal_country_id.code == "AR" and x.l10n_latam_use_documents)
        for rec in recs_afip:
            rec.l10n_ar_afip_concept = rec._get_concept()
        remaining.l10n_ar_afip_concept = ''

    @api.depends(
        'state',
        'line_ids.matched_debit_ids.exchange_move_id.state',
        'line_ids.matched_credit_ids.exchange_move_id.state',
        'line_ids.matched_debit_ids.exchange_move_id.l10n_ar_fx_note_id.state',
        'line_ids.matched_credit_ids.exchange_move_id.l10n_ar_fx_note_id.state',
        'line_ids.matched_debit_ids.exchange_move_id.reversal_move_ids.state',
        'line_ids.matched_credit_ids.exchange_move_id.reversal_move_ids.state',
    )
    def _compute_l10n_ar_fx_note_pending(self):
        pending_ids = set(self._search(Domain('id', 'in', self._origin.ids) & Domain('l10n_ar_fx_note_pending', '=', True)))
        for move in self:
            move.l10n_ar_fx_note_pending = move._origin.id in pending_ids

    def _compute_sql_l10n_ar_fx_note_pending(self, table):
        free_exchange_moves = Domain('state', '=', 'posted') & (
            Domain('l10n_ar_fx_note_id', '=', False) | Domain('l10n_ar_fx_note_id.state', '=', 'cancel')
        ) & Domain('reversal_move_ids', 'not any', Domain('state', '=', 'posted'))
        AccountMoveLine = self.env['account.move.line']
        invoice_lines = AccountMoveLine._search(Domain('account_type', '=', 'asset_receivable'))
        invoice_lines.add_where(SQL("%s = %s", invoice_lines.table.move_id, table.id))
        invoice_partials = Domain('debit_move_id', 'in', invoice_lines) | Domain('credit_move_id', 'in', invoice_lines)
        query = AccountMoveLine._search(Domain('account_type', '=', 'asset_receivable') & Domain(
            'move_id', 'any', free_exchange_moves & Domain('exchange_diff_partial_ids', 'any', invoice_partials)))
        return SQL(
            "COALESCE(%s = 'out_invoice' AND %s = 'posted' AND %s AND %s = 'AR' AND %s != 0, FALSE)",
            table.move_type,
            table.state,
            table.journal_id.l10n_latam_use_documents,
            table.company_id.account_fiscal_country_id.code,
            query.subselect(SQL("SUM(%s)", query.table.balance)),
        )

    def _get_concept(self):
        """ Method to get the concept of the invoice considering the type of the products on the invoice """
        self.ensure_one()
        invoice_lines = self.invoice_line_ids.filtered(lambda x: x.display_type not in ('line_section', 'line_subsection', 'line_note'))
        product_types = set([x.product_id.type for x in invoice_lines if x.product_id])
        consumable = {'consu'}
        service = set(['service'])
        # on expo invoice you can mix services and products
        expo_invoice = self.l10n_latam_document_type_id.code in ['19', '20', '21']

        # WSFEX 1668 - If Expo invoice and we have a "IVA Liberado – Ley Nº 19.640" (Zona Franca) partner
        # then ARCA concept to use should be type "Others (4)"
        is_zona_franca = self.partner_id.l10n_ar_afip_responsibility_type_id == self.env.ref("l10n_ar.res_IVA_LIB")
        # Default value "product"
        afip_concept = '1'
        if expo_invoice and is_zona_franca:
            afip_concept = '4'
        elif product_types == service:
            afip_concept = '2'
        elif product_types - consumable and product_types - service and not expo_invoice:
            afip_concept = '3'
        return afip_concept

    @api.model
    def _get_l10n_ar_codes_used_for_inv_and_ref(self):
        """ List of document types that can be used as an invoice and refund. This list can be increased once needed
        and demonstrated. As far as we've checked document types of wsfev1 don't allow negative amounts so, for example
        document 61 could not be used as refunds. """
        return ['99', '186', '188', '189', '60']

    def _l10n_ar_is_refund_invoice(self):
        """ This method is used to check if the document type is in the list of document types that can be used as
        an invoice and refund and if the move type is 'in_refund' or 'out_refund'. """
        return self.l10n_latam_document_type_id.code in self._get_l10n_ar_codes_used_for_inv_and_ref() \
            and self.is_refund()

    def _get_l10n_latam_documents_domain(self):
        self.ensure_one()
        domain = super()._get_l10n_latam_documents_domain()
        if self.journal_id.company_id.account_fiscal_country_id.code == "AR":
            letters = self.journal_id._get_journal_letter(counterpart_partner=self.partner_id.commercial_partner_id)
            domain = Domain(domain)
            domain &= Domain('l10n_ar_letter', '=', False) | Domain('l10n_ar_letter', 'in', letters)
            domain &= Domain(self.journal_id._get_journal_codes_domain())
            if self.is_refund():
                domain = Domain('code', 'in', self._get_l10n_ar_codes_used_for_inv_and_ref()) | domain
        return domain

    def _check_argentinean_invoice_taxes(self):

        # check vat on companies thats has it (Responsable inscripto)
        for inv in self.filtered(lambda x: x.company_id.l10n_ar_company_requires_vat):
            purchase_aliquots = 'not_zero'
            # we require a single vat on each invoice line except from some purchase documents
            if inv.move_type in ['in_invoice', 'in_refund'] and inv.l10n_latam_document_type_id.purchase_aliquots == 'zero':
                purchase_aliquots = 'zero'
            for line in inv.mapped('invoice_line_ids').filtered(lambda x: x.display_type not in ('line_section', 'line_subsection', 'line_note')):
                vat_taxes = line.tax_ids.filtered(lambda x: x.tax_group_id.l10n_ar_vat_afip_code)
                if len(vat_taxes) != 1:
                    raise UserError(_("There should be a single tax from the “VAT“ tax group per line, but this is not the case for line “%s”. Please add a tax to this line or check the tax configuration's advanced options for the corresponding field “Tax Group”.", line.name))

                elif purchase_aliquots == 'zero' and vat_taxes.tax_group_id.l10n_ar_vat_afip_code != '0':
                    raise UserError(_('On invoice id “%s” you must use VAT Not Applicable on every line.', inv.id))
                elif purchase_aliquots == 'not_zero' and vat_taxes.tax_group_id.l10n_ar_vat_afip_code == '0':
                    raise UserError(_('On invoice id “%s” you must use a VAT tax that is not VAT Not Applicable', inv.id))

    def _set_afip_service_dates(self):
        for rec in self.filtered(lambda m: m.invoice_date and m.l10n_ar_afip_concept in ['2', '3', '4']):
            if not rec.l10n_ar_afip_service_start:
                rec.l10n_ar_afip_service_start = rec.invoice_date + relativedelta(day=1)
            if not rec.l10n_ar_afip_service_end:
                rec.l10n_ar_afip_service_end = rec.invoice_date + relativedelta(day=1, days=-1, months=+1)

    def _set_afip_responsibility(self):
        """ We save the information about the receptor responsability at the time we validate the invoice, this is
        necessary because the user can change the responsability after that any time """
        for rec in self:
            rec.l10n_ar_afip_responsibility_type_id = rec.commercial_partner_id.l10n_ar_afip_responsibility_type_id.id

    @api.onchange('partner_id')
    def _onchange_afip_responsibility(self):
        if self.company_id.account_fiscal_country_id.code == 'AR' and self.l10n_latam_use_documents and self.partner_id \
           and not self.partner_id.l10n_ar_afip_responsibility_type_id:
            return {'warning': {
                'title': _('Missing Partner Configuration'),
                'message': _('Please configure the ARCA Responsibility for "%s" in order to continue',
                    self.partner_id.name)}}

    @api.onchange('partner_id')
    def _onchange_partner_journal(self):
        """ This method is used when the invoice is created from the sale or subscription """
        expo_journals = ['FEERCEL', 'FEEWS', 'FEERCELP']
        for rec in self.filtered(lambda x: x.company_id.account_fiscal_country_id.code == "AR" and x.journal_id.type == 'sale'
                                 and x.l10n_latam_use_documents and x.partner_id.l10n_ar_afip_responsibility_type_id):
            res_code = rec.partner_id.l10n_ar_afip_responsibility_type_id.code
            domain = [
                *self.env['account.journal']._check_company_domain(rec.company_id),
                ('l10n_latam_use_documents', '=', True),
                ('type', '=', 'sale'),
            ]
            journal = self.env['account.journal']
            msg = False
            if res_code in ['8', '9', '10'] and rec.journal_id.l10n_ar_afip_pos_system not in expo_journals:
                # if it is a foreign partner and journal is not for expo, we try to change it to an expo journal
                journal = journal.search(domain + [('l10n_ar_afip_pos_system', 'in', expo_journals)], limit=1)
            elif res_code not in ['8', '9', '10'] and rec.journal_id.l10n_ar_afip_pos_system in expo_journals:
                # if it is NOT a foreign partner and journal is for expo, we try to change it to a local journal
                journal = journal.search(domain + [('l10n_ar_afip_pos_system', 'not in', expo_journals)], limit=1)
                msg = _('You are trying to create an invoice for domestic partner but you don\'t have a domestic market journal')
            if journal:
                rec.journal_id = journal.id
            elif msg:
                # Throw an error to user in order to proper configure the journal for the type of operation
                action = self.env.ref('account.action_account_journal_form')
                raise RedirectWarning(msg, action.id, _('Go to Journals'))

    def _compute_l10n_latam_document_type(self):
        """We correct the default document type in vendor bills in case the partner is foreign (code 8)
        so that it is always 'Foreign invoices and receipts'.
        """
        super()._compute_l10n_latam_document_type()
        foreign_vendor_bills = self.filtered(lambda x: (
            x.company_id.account_fiscal_country_id.code == "AR"
            and x.state == 'draft'
            and x.move_type in ['in_invoice', 'in_refund']
            and x.l10n_latam_document_type_id
            and x.partner_id.l10n_ar_afip_responsibility_type_id.code == '8'))
        doctype_fa_exterior = self.env.ref('l10n_ar.fa_exterior', raise_if_not_found=False)
        if doctype_fa_exterior:
            foreign_vendor_bills.l10n_latam_document_type_id = doctype_fa_exterior

    def _post(self, soft=True):
        ar_invoices = self.filtered(lambda x: x.company_id.account_fiscal_country_id.code == "AR" and x.l10n_latam_use_documents)
        # We make validations here and not with a constraint because we want validation before sending electronic
        # data on l10n_ar_edi
        ar_invoices._check_argentinean_invoice_taxes()
        reposted = ar_invoices.filtered('posted_before')
        posted = super()._post(soft=soft)

        posted_ar_invoices = posted & ar_invoices
        posted_ar_invoices._set_afip_responsibility()
        posted_ar_invoices._set_afip_service_dates()
        posted_ar_invoices._l10n_ar_reverse_fx_note_exchange_moves(reposted)
        return posted

    def button_draft(self):
        res = super().button_draft()
        self.search([('reversed_entry_id.l10n_ar_fx_note_id', 'in', self.ids), ('state', '=', 'posted')])._unlink_or_reverse()
        return res

    def _reverse_moves(self, default_values_list=None, cancel=False):
        if not default_values_list:
            default_values_list = [{} for move in self]
        for move, default_values in zip(self, default_values_list):
            default_values.update({
                'l10n_ar_afip_service_start': move.l10n_ar_afip_service_start,
                'l10n_ar_afip_service_end': move.l10n_ar_afip_service_end,
            })
        return super()._reverse_moves(default_values_list=default_values_list, cancel=cancel)

    def action_l10n_ar_generate_fx_note(self):
        AccountMove = self.env['account.move']
        net_per_invoice = {}
        for invoice in self.filtered('l10n_ar_fx_note_pending'):
            exchange_moves = invoice.line_ids.filtered(lambda line: line.account_type == 'asset_receivable').exchange_move_ids
            exchange_moves = exchange_moves.filtered(
                lambda move: move.state == 'posted' and move.l10n_ar_fx_note_id.state in (False, 'cancel')
                and 'posted' not in move.reversal_move_ids.mapped('state'))
            receivables = exchange_moves.line_ids.filtered(lambda line: line.account_type == 'asset_receivable')
            net = invoice.company_currency_id.round(sum(receivables.mapped('balance')))
            if net:
                net_per_invoice[invoice] = (net, exchange_moves)
        if not net_per_invoice:
            raise UserError(self.env._("None of the selected invoices have an exchange difference pending an FX Note."))

        notes = AccountMove
        for invoice, (net, exchange_moves) in net_per_invoice.items():
            note = AccountMove.create(invoice._l10n_ar_prepare_fx_note_vals(net))
            difference = abs(net) - note.amount_total
            all_taxes_kept = note.invoice_line_ids.tax_ids == invoice.invoice_line_ids.tax_ids
            if all_taxes_kept and not note.currency_id.is_zero(difference):
                line = note.invoice_line_ids.sorted('price_unit')[-1]
                line.price_unit += difference * line.price_unit / line.price_total
            exchange_moves.l10n_ar_fx_note_id = note
            notes |= note
        return notes._get_records_action(name=self.env._("FX Notes"), context={})

    def _l10n_ar_prepare_fx_note_vals(self, net):
        """Return the create values of the FX Note of this invoice, one line per tax combination."""
        self.ensure_one()
        currency = self.company_currency_id
        base_per_taxes = defaultdict(float)
        for line in self.invoice_line_ids.filtered(lambda line: line.display_type == 'product'):
            # A fixed amount cannot be prorated, so its share stays as exchange difference
            taxes = line.tax_ids.filtered(lambda tax: tax.tax_group_id.l10n_ar_vat_afip_code or tax.amount_type != 'fixed')
            base_per_taxes[taxes] -= line.balance
        ratio = abs(net) / self.amount_total_signed
        account = self.env['account.move.line']._get_exchange_account(self.company_id, -net)
        return {
            'move_type': 'out_invoice' if net > 0 else 'out_refund',
            'debit_origin_id': self.id if net > 0 else False,
            'reversed_entry_id': self.id if net < 0 else False,
            'partner_id': self.partner_id.id,
            'journal_id': self.journal_id.id,
            'currency_id': currency.id,
            'invoice_payment_term_id': False,
            'invoice_line_ids': [
                Command.create({
                    'name': self.env._("FX difference - %(invoice)s", invoice=self.name),
                    'account_id': account.id,
                    'price_unit': taxes._adapt_price_unit_to_another_taxes(
                        base * ratio, self.env['product.product'], self.env['account.tax'], taxes,
                        document_tax_mode=self.company_id.account_price_include,
                    ),
                    'tax_ids': [Command.set(taxes.ids)],
                })
                for taxes, base in base_per_taxes.items() if base
            ],
        }

    def _l10n_ar_reverse_fx_note_exchange_moves(self, reposted):
        """Reverse the exchange moves of each posted FX Note up to its total and reconcile the reversals with it."""
        exchange_moves = self.search([
            ('l10n_ar_fx_note_id', 'in', self.ids),
            ('reversal_move_ids', 'not any', [('state', '=', 'posted')]),
        ])
        for note, to_reverse in exchange_moves.grouped('l10n_ar_fx_note_id').items():
            reversals = to_reverse._reverse_moves([{'date': note.date, 'ref': note.name} for _move in to_reverse])
            receivables = reversals.line_ids.filtered(lambda line: line.account_type == 'asset_receivable')
            net = sum(receivables.mapped('balance'))
            unconfirmed = note.company_currency_id.round(net + note.amount_total_signed)
            if net * unconfirmed > 0:
                # The part of the exchange difference that the note does not confirm is put back
                exchange_account = self.env['account.move.line']._get_exchange_account(note.company_id, unconfirmed)
                reversals[0].line_ids = [
                    Command.create({
                        'name': self.env._("Exchange difference not included in the FX Note"),
                        'account_id': account.id,
                        'partner_id': note.commercial_partner_id.id,
                        'balance': balance,
                    })
                    for account, balance in ((receivables[0].account_id, -unconfirmed), (exchange_account, unconfirmed))
                ]
            reversals._post(soft=False)
            if note not in reposted:
                invoice = note.debit_origin_id or note.reversed_entry_id
                invoice.message_post(body=self.env._(
                    "FX Note %(note)s generated for exchange difference %(entries)s.",
                    note=note._get_html_link(),
                    entries=to_reverse.mapped('name'),
                ))
            (note.line_ids | reversals.line_ids).filtered(
                lambda line: line.account_type == 'asset_receivable' and not line.reconciled).reconcile()

    @api.onchange('l10n_latam_document_type_id', 'l10n_latam_document_number', 'partner_id')
    def _inverse_l10n_latam_document_number(self):
        super()._inverse_l10n_latam_document_number()

        to_review = self.filtered(lambda x: (
            x.journal_id.l10n_ar_is_pos
            and x.l10n_latam_document_type_id
            and x.l10n_latam_document_number
            and (x.l10n_latam_manual_document_number or not x.highest_name)
            and x.l10n_latam_document_type_id.country_id.code == 'AR'
        ))
        for rec in to_review:
            number = rec.l10n_latam_document_type_id._format_document_number(rec.l10n_latam_document_number)
            current_pos = int(number.split("-")[0])
            if current_pos != rec.journal_id.l10n_ar_afip_pos_number:
                invoices = self.search([('journal_id', '=', rec.journal_id.id), ('posted_before', '=', True)], limit=1)
                # If there is no posted before invoices the user can change the POS number (x.l10n_latam_document_number)
                if (not invoices):
                    rec.journal_id.l10n_ar_afip_pos_number = current_pos
                    rec.journal_id._onchange_set_short_name()
                # If not, avoid that the user change the POS number
                else:
                    raise UserError(_('The document number can not be changed for this journal, you can only modify'
                                      ' the POS number if there is not posted (or posted before) invoices'))

    def _get_alerts(self):
        # EXTENDS 'account'
        alerts = super()._get_alerts()
        journal = self.journal_id
        if journal.l10n_ar_is_pos and journal.l10n_ar_afip_pos_system == 'II_IM':
            alerts['l10n_ar_apos_sys_preprinted_warning'] = {
                'level': 'warning',
                'message': _(
                    'Headers and footers are omitted from the printed PDF for Pre-Printed Journals. '
                    'If you need them included on the PDF, please select an Online (not sent to ARCA) '
                    'or Electronic Invoice (sent to ARCA) journal instead.'
                )
            }
        return alerts

    def _get_formatted_sequence(self, number=0):
        return "%s %05d-%08d" % (self.l10n_latam_document_type_id.doc_code_prefix,
                                 self.journal_id.l10n_ar_afip_pos_number, number)

    def _get_starting_sequence(self):
        """ If use documents then will create a new starting sequence using the document type code prefix and the
        journal document number with a 8 padding number """
        if self.l10n_latam_use_documents and self.company_id.account_fiscal_country_id.code == "AR":
            if self.l10n_latam_document_type_id:
                return self._get_formatted_sequence()
        return super()._get_starting_sequence()

    def _get_last_sequence_domain(self, relaxed=False):
        condition = super()._get_last_sequence_domain(relaxed)
        if self.company_id.account_fiscal_country_id.code == "AR" and self.l10n_latam_use_documents:
            condition = SQL("%s AND l10n_latam_document_type_id = %s", condition, self.l10n_latam_document_type_id.id or 0)
        return condition

    def _l10n_ar_get_amounts(self, base_lines=None):
        """ Method used to prepare data to present amounts and taxes related amounts when creating an
        electronic invoice for argentinean and the txt files for digital VAT books. Only take into account the argentinean taxes """
        self.ensure_one()
        base_lines = base_lines or []
        profits_tax_group = self.env['account.chart.template'].with_company(self.company_id).ref(
            'tax_group_percepcion_ganancias',
            raise_if_not_found=False,
        )
        if not profits_tax_group:
            raise RedirectWarning(
                message=_(
                    "A required tax group could not be found (XML ID: %s).\n"
                    "Please reload your chart template in order to reinstall the required tax group.\n\n"
                    "Note: You might have to relink your existing taxes to this new tax group.",
                    'tax_group_percepcion_ganancias',
                ),
                action=self.env.ref('account.action_account_config').id,
                button_text=_("Accounting Settings"),
            )

        def tax_grouping_by_have_vat_afip_code(_arg_base_line, arg_tax_data):
            arg_tax_data = arg_tax_data or {'tax': self.env['account.tax']}
            return {'have_vat_afip_code': bool(arg_tax_data['tax'].tax_group_id.l10n_ar_vat_afip_code)}

        def tax_grouping_by_have_vat_afip_not_012(_arg_base_line, arg_tax_data):
            arg_tax_data = arg_tax_data or {'tax': self.env['account.tax']}
            return {'have_vat_afip_not_012': arg_tax_data['tax'].tax_group_id.l10n_ar_vat_afip_code not in (False, '0', '1', '2')}

        def tax_grouping_by_vat_afip_code(_arg_base_line, arg_tax_data):
            arg_tax_data = arg_tax_data or {'tax': self.env['account.tax']}
            return {'vat_afip_code': arg_tax_data['tax'].tax_group_id.l10n_ar_vat_afip_code}

        def tax_grouping_by_tribute_afip_code(_arg_base_line, arg_tax_data):
            arg_tax_data = arg_tax_data or {'tax': self.env['account.tax']}
            return {'tribute_afip_code': arg_tax_data['tax'].tax_group_id.l10n_ar_tribute_afip_code}

        def tax_grouping_by_in_profits_group(_arg_base_line, arg_tax_data):
            arg_tax_data = arg_tax_data or {'tax': self.env['account.tax']}
            return {'in_profits_group': arg_tax_data['tax'].tax_group_id == profits_tax_group}

        def tax_grouping_by_tribute_09_non_profit(_arg_base_line, arg_tax_data):
            arg_tax_data = arg_tax_data or {'tax': self.env['account.tax']}
            return {'tribute_09_non_profit': arg_tax_data['tax'].tax_group_id.l10n_ar_tribute_afip_code == '09' and
                                             arg_tax_data['tax'].tax_group_id != profits_tax_group}

        have_vat_afip_code_base_lines_aggregated_values = self.env['account.tax']._aggregate_base_lines_tax_details(base_lines, tax_grouping_by_have_vat_afip_code)
        have_vat_afip_not_012_base_lines_aggregated_values = self.env['account.tax']._aggregate_base_lines_tax_details(base_lines, tax_grouping_by_have_vat_afip_not_012)
        vat_afip_code_base_lines_aggregated_values = self.env['account.tax']._aggregate_base_lines_tax_details(base_lines, tax_grouping_by_vat_afip_code)
        tribute_afip_code_base_lines_aggregated_values = self.env['account.tax']._aggregate_base_lines_tax_details(base_lines, tax_grouping_by_tribute_afip_code)
        in_profits_group_base_lines_aggregated_values = self.env['account.tax']._aggregate_base_lines_tax_details(base_lines, tax_grouping_by_in_profits_group)
        tribute_09_non_profit_base_lines_aggregated_values = self.env['account.tax']._aggregate_base_lines_tax_details(base_lines, tax_grouping_by_tribute_09_non_profit)

        have_vat_afip_code_aggregated_tax_details = self.env['account.tax']._aggregate_base_lines_aggregated_values(have_vat_afip_code_base_lines_aggregated_values)
        have_vat_afip_not_012_aggregated_tax_details = self.env['account.tax']._aggregate_base_lines_aggregated_values(have_vat_afip_not_012_base_lines_aggregated_values)
        vat_afip_code_aggregated_tax_details = self.env['account.tax']._aggregate_base_lines_aggregated_values(vat_afip_code_base_lines_aggregated_values)
        tribute_afip_code_aggregated_tax_details = self.env['account.tax']._aggregate_base_lines_aggregated_values(tribute_afip_code_base_lines_aggregated_values)
        in_profits_group_aggregated_tax_details = self.env['account.tax']._aggregate_base_lines_aggregated_values(in_profits_group_base_lines_aggregated_values)
        tribute_09_non_profit_aggregated_tax_details = self.env['account.tax']._aggregate_base_lines_aggregated_values(tribute_09_non_profit_base_lines_aggregated_values)

        res = {
            'vat_amount': 0,
            'vat_taxable_amount': 0,
            'vat_exempt_base_amount': 0,
            'vat_untaxed_base_amount': 0,
            'not_vat_taxes_amount': 0,
            'iibb_perc_amount': 0,
            'mun_perc_amount': 0,
            'intern_tax_amount': 0,
            'other_taxes_amount': 0,
            'profits_perc_amount': 0,
            'vat_perc_amount': 0,
            'other_perc_amount': 0,
        }

        for grouping_key, values in have_vat_afip_code_aggregated_tax_details.items():
            if grouping_key['have_vat_afip_code']:
                res['vat_amount'] = values['tax_amount_currency']
            else:
                res['not_vat_taxes_amount'] = values['tax_amount_currency']

        for grouping_key, values in have_vat_afip_not_012_aggregated_tax_details.items():
            if grouping_key['have_vat_afip_not_012']:
                res['vat_taxable_amount'] = values['base_amount_currency']

        for grouping_key, values in vat_afip_code_aggregated_tax_details.items():
            if grouping_key['vat_afip_code'] == '2':
                res['vat_exempt_base_amount'] = values['base_amount_currency']
            elif grouping_key['vat_afip_code'] == '1':
                res['vat_untaxed_base_amount'] = values['base_amount_currency']

        for grouping_key, values in tribute_afip_code_aggregated_tax_details.items():
            if grouping_key['tribute_afip_code'] == '07':
                res['iibb_perc_amount'] = values['tax_amount_currency']
            elif grouping_key['tribute_afip_code'] == '08':
                res['mun_perc_amount'] = values['tax_amount_currency']
            elif grouping_key['tribute_afip_code'] == '04':
                res['intern_tax_amount'] = values['tax_amount_currency']
            elif grouping_key['tribute_afip_code'] == '99':
                res['other_taxes_amount'] = values['tax_amount_currency']
            elif grouping_key['tribute_afip_code'] == '06':
                res['vat_perc_amount'] = values['tax_amount_currency']

        for grouping_key, values in in_profits_group_aggregated_tax_details.items():
            if grouping_key['in_profits_group']:
                res['profits_perc_amount'] = values['tax_amount_currency']

        for grouping_key, values in tribute_09_non_profit_aggregated_tax_details.items():
            if grouping_key['tribute_09_non_profit']:
                res['tribute_09_non_profit'] = values['tax_amount_currency']

        if self.l10n_latam_document_type_id.l10n_ar_letter == 'C':
            res['vat_taxable_amount'] = self.amount_untaxed

        if self.is_refund() and self.l10n_latam_document_type_id.code in self._get_l10n_ar_codes_used_for_inv_and_ref():
            for amount_key, amount_value in res.items():
                res[amount_key] = amount_value * -1

        for amount_key, amount_value in res.items():
            res[amount_key] = float_round(amount_value, precision_digits=2)

        return res

    def _get_vat(self, base_lines=None):
        """ Applies on wsfe web service and in the VAT digital books """
        # if we are on a document that works invoice and refund and it's a refund, we need to export it as negative

        def tax_grouping_by_vat_afip_code(_arg_base_line, arg_tax_data):
            arg_tax_data = arg_tax_data or {'tax': self.env['account.tax']}
            return {'vat_afip_code': arg_tax_data['tax'].tax_group_id.l10n_ar_vat_afip_code}

        res = []
        base_lines = base_lines or self._get_rounded_base_and_tax_lines()[0]
        vat_afip_code_base_lines_aggregated_values = self.env['account.tax']._aggregate_base_lines_tax_details(base_lines, tax_grouping_by_vat_afip_code)
        vat_afip_code_aggregated_tax_details = self.env['account.tax']._aggregate_base_lines_aggregated_values(vat_afip_code_base_lines_aggregated_values)
        amount_sign = 1

        if self.is_refund() and self.l10n_latam_document_type_id.code in self._get_l10n_ar_codes_used_for_inv_and_ref():
            amount_sign = -1

        for grouping_key, values in vat_afip_code_aggregated_tax_details.items():
            base_imp = float_round(amount_sign * values['base_amount_currency'], precision_digits=2)
            importe = float_round(amount_sign * values['tax_amount_currency'], precision_digits=2)
            if grouping_key['vat_afip_code'] not in (False, '0', '1', '2') and (base_imp or importe):
                res.append({
                    'Id': grouping_key['vat_afip_code'],
                    'BaseImp': base_imp,
                    'Importe': importe,
                })
                if grouping_key['vat_afip_code'] == '3':
                    res[-1]['Importe'] = 0.0

        return res

    def _get_name_invoice_report(self):
        self.ensure_one()
        if self.l10n_latam_use_documents and self.company_id.account_fiscal_country_id.code == 'AR':
            return 'l10n_ar.report_invoice_document'
        return super()._get_name_invoice_report()

    def _apply_refund_adjustments(self, tax_totals):
        """Helper method to adjust tax totals for refund invoices that share the same AFIP codes as the invoice
        it is reversing."""
        for suffix in ('', '_currency'):
            for prefix in ('base', 'tax', 'total'):
                field = f'{prefix}_amount{suffix}'
                if tax_totals[field]:
                    tax_totals[field] *= -1
            for subtotal in tax_totals['subtotals']:
                for prefix in ('base', 'tax'):
                    field = f'{prefix}_amount{suffix}'
                    if subtotal[field]:
                        subtotal[field] *= -1
                for tax_group in subtotal['tax_groups']:
                    for prefix in ('display_base', 'base', 'tax'):
                        field = f'{prefix}_amount{suffix}'
                        if tax_group[field]:
                            tax_group[field] *= -1

    def _l10n_ar_get_invoice_totals_for_report(self):
        """If the invoice document type indicates that vat should not be detailed in the printed report (result of
        _l10n_ar_include_vat()) then we overwrite tax_totals field so that includes taxes in the total amount, otherwise
         it would be showing amount_untaxed in the amount_total.
         Also, if the invoice is a refund and share the same ARCA code as the invoice it is reversing, we apply
         adjustments to the tax totals to reflect the amounts in negative."""
        self.ensure_one()
        tax_totals = self.tax_totals
        if self._l10n_ar_is_refund_invoice():
            self._apply_refund_adjustments(tax_totals)
        include_vat = self._l10n_ar_include_vat()
        if not include_vat:
            return tax_totals

        tax_group_ids = {
            tax_group['id']
            for subtotal in tax_totals['subtotals']
            for tax_group in subtotal['tax_groups']
        }
        tax_group_ids_to_exclude = self.env['account.tax.group']\
            .browse(tax_group_ids)\
            .filtered(lambda tax_group: (
                self._l10n_ar_is_tax_group_other_national_ind_tax(tax_group)
                or self._l10n_ar_is_tax_group_vat(tax_group)
                or (self._l10n_ar_is_transparency_document() and self._l10n_ar_is_tax_group_iibb_perception(tax_group))
            )).ids
        if tax_group_ids_to_exclude:
            tax_totals = self.env['account.tax']._exclude_tax_groups_from_tax_totals_summary(tax_totals, tax_group_ids_to_exclude)

        return tax_totals

    def _l10n_ar_get_invoice_custom_tax_summary_for_report(self):
        """ Get a new tax details for RG 5614/2024 to show ARCA VAT and Other National Internal Taxes. """
        if not self._l10n_ar_is_transparency_document():
            return []

        base_lines, _tax_lines = self._get_rounded_base_and_tax_lines()

        def grouping_function(base_line, tax_data):
            if not tax_data:
                return None
            tax_group = tax_data['tax'].tax_group_id
            skip = False
            name = None
            if self._l10n_ar_is_tax_group_other_national_ind_tax(tax_group):
                name = _("Other National Ind. Taxes %s", base_line['currency_id'].symbol)
            elif self._l10n_ar_is_tax_group_vat(tax_group):
                name = _("VAT Content %s", base_line['currency_id'].symbol)
            elif self._l10n_ar_is_tax_group_iibb_perception(tax_group):
                name = tax_data['tax'].invoice_label or tax_data['tax'].name
            else:
                skip = True
            return {
                'name': name,
                'skip': skip,
            }

        AccountTax = self.env['account.tax']
        base_lines_aggregated_values = AccountTax._aggregate_base_lines_tax_details(base_lines, grouping_function)
        values_per_grouping_key = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_values)
        results = []
        for grouping_key, values in values_per_grouping_key.items():
            if (
                grouping_key
                and not grouping_key['skip']
            ):
                results.append({
                    'name': grouping_key['name'],
                    'tax_amount_currency': values['tax_amount_currency'],
                    'formatted_tax_amount_currency': formatLang(self.env, values['tax_amount_currency']),
                })
        return results

    def _l10n_ar_include_vat(self):
        self.ensure_one()
        return self.l10n_latam_document_type_id.l10n_ar_letter in ['B', 'C', 'X', 'R']

    def _l10n_ar_is_transparency_document(self):
        self.ensure_one()
        return self.l10n_latam_document_type_id.code in ('6', '7', '8')

    @api.model
    def _l10n_ar_is_tax_group_other_national_ind_tax(self, tax_group):
        return tax_group.l10n_ar_tribute_afip_code in ('01', '04')

    @api.model
    def _l10n_ar_is_tax_group_vat(self, tax_group):
        return bool(tax_group.l10n_ar_vat_afip_code)

    @api.model
    def _l10n_ar_is_tax_group_iibb_perception(self, tax_group):
        return tax_group.l10n_ar_tribute_afip_code == '07'
