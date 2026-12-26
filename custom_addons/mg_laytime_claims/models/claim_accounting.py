"""Native accounting finality for reviewed commercial claims."""
from odoo import api, Command, fields, models, _
from odoo.exceptions import AccessError, UserError

ACTIVE = ('recognized', 'settled', 'closed')


class Move(models.Model):
    _inherit = 'account.move'

    mg_claim_revision = fields.Integer(default=0, readonly=True, copy=False)

    def _mg_claim_touch(self):
        self.check_access('write')
        self.lock_for_update()
        for rec in self:
            # Integrity metadata only. Original ACL/rules remain in force;
            # bypass business posting hooks for this private counter alone.
            models.Model.write(rec, {'mg_claim_revision': rec.mg_claim_revision + 1})
        self.flush_recordset(['mg_claim_revision'])

    def _mg_claim_guard(self, settled=False):
        if not self:
            return
        self.check_access('read')
        self.lock_for_update(allow_referencing=True)
        # Existence-only historical dependency check after native authorization.
        # No hidden claim identity or financial terms are returned.
        if self.env['mg.maritime.claim.review'].sudo().with_context(active_test=False).search_count([
                ('invoice_id', 'in', self.ids),
                ('claim_id.stage', 'in', ('settled', 'closed') if settled else ACTIVE)], limit=1):
            raise UserError(_('Reopen the claim accounting review with a reason before changing its financial source.'))
        # Publish a physical parent revision for child-only writes as well.
        # A concurrent recognition must retry its PostgreSQL repeatable-read
        # snapshot even when the edit only changes line analytics or maturity.
        self._mg_claim_touch()

    @api.model_create_multi
    def create(self, vals_list):
        if 'default_mg_claim_revision' in self.env.context or any('mg_claim_revision' in v for v in vals_list):
            raise AccessError(_('Claim integrity metadata is server controlled.'))
        return super().create(vals_list)

    def write(self, vals):
        if 'mg_claim_revision' in vals:
            raise AccessError(_('Claim integrity metadata is server controlled.'))
        if {'state', 'partner_id', 'currency_id', 'company_id', 'move_type', 'invoice_line_ids', 'line_ids',
                'date', 'invoice_date', 'invoice_date_due', 'name', 'ref', 'payment_reference', 'partner_bank_id',
                'fiscal_position_id', 'invoice_payment_term_id', 'amount_total', 'amount_untaxed',
                'amount_tax', 'amount_residual', 'payment_state'} & vals.keys():
            self._mg_claim_guard()
        return super().write(vals)

    def unlink(self):
        self._mg_claim_guard()
        return super().unlink()


class Line(models.Model):
    _inherit = 'account.move.line'

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            move = vals.get('move_id', self.env.context.get('default_move_id'))
            if move:
                self.env['account.move'].browse(move)._mg_claim_guard()
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('move_id'):
            self.env['account.move'].browse(vals['move_id'])._mg_claim_guard()
        if {'full_reconcile_id', 'matched_debit_ids', 'matched_credit_ids'} & vals.keys():
            self.move_id._mg_claim_guard(settled=True)
        if {'move_id', 'balance', 'debit', 'credit', 'amount_currency', 'currency_id', 'account_id', 'partner_id',
                'quantity', 'price_unit', 'discount', 'tax_ids', 'tax_line_id', 'display_type',
                'analytic_distribution', 'date_maturity', 'amount_residual', 'amount_residual_currency',
                'reconciled'} & vals.keys():
            self.move_id._mg_claim_guard()
        return super().write(vals)

    def unlink(self):
        self.move_id._mg_claim_guard()
        return super().unlink()


class Partial(models.Model):
    _inherit = 'account.partial.reconcile'

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            ids = [vals.get(k, self.env.context.get('default_' + k)) for k in ('debit_move_id', 'credit_move_id')]
            self.env['account.move.line'].browse([i for i in ids if i]).move_id._mg_claim_guard(settled=True)
        return super().create(vals_list)

    def write(self, vals):
        if not self or not vals:
            return super().write(vals)
        self.check_access('write')
        lines = self.debit_move_id | self.credit_move_id
        lines |= self.env['account.move.line'].browse([vals[k] for k in ('debit_move_id', 'credit_move_id') if vals.get(k)])
        lines.move_id._mg_claim_guard(settled=True)
        return super().write(vals)

    def unlink(self):
        if not self:
            return super().unlink()
        self.check_access('unlink')
        (self.debit_move_id | self.credit_move_id).move_id._mg_claim_guard(settled=True)
        return super().unlink()


class Full(models.Model):
    _inherit = 'account.full.reconcile'

    def _mg_target_lines(self, vals):
        def linked_ids(field):
            ids = []
            for command in vals.get(field) or []:
                if command[0] == Command.LINK:
                    ids.append(command[1])
                elif command[0] == Command.SET:
                    ids.extend(command[2])
            return ids
        partials = self.env['account.partial.reconcile'].browse(linked_ids('partial_reconcile_ids'))
        return self.env['account.move.line'].browse(linked_ids('reconciled_line_ids')) | partials.debit_move_id | partials.credit_move_id

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._mg_target_lines(vals).move_id._mg_claim_guard(settled=True)
        return super().create(vals_list)

    def write(self, vals):
        if not self or not vals:
            return super().write(vals)
        self.check_access('write')
        (self.reconciled_line_ids | self._mg_target_lines(vals)).move_id._mg_claim_guard(settled=True)
        return super().write(vals)

    def unlink(self):
        if not self:
            return super().unlink()
        self.check_access('unlink')
        self.reconciled_line_ids.move_id._mg_claim_guard(settled=True)
        return super().unlink()
