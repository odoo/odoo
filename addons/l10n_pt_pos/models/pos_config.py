from psycopg2.errors import UniqueViolation

from odoo import api, fields, models
from odoo.exceptions import ConcurrencyError, RedirectWarning

# FT for sales paid later, FR for paid sales to a customer, FS for anonymous ones, NC for refunds.
L10N_PT_POS_DOCUMENT_TYPES = ('out_invoice', 'out_invoice_receipt', 'out_receipt', 'out_refund')


class PosConfig(models.Model):
    _inherit = 'pos.config'

    country_code = fields.Char(related='company_id.account_fiscal_country_id.code')

    def get_limited_partners_loading(self, offset=0):
        partner_ids = super().get_limited_partners_loading(offset)
        if self.country_code != 'PT':
            return partner_ids
        final_consumer = self.env['res.partner']._l10n_pt_final_consumer()
        if final_consumer and (final_consumer.id,) not in partner_ids:
            partner_ids.append((final_consumer.id,))
        return partner_ids

    @api.model
    def _load_pos_data_read(self, records, config):
        data = super()._load_pos_data_read(records, config)
        if data and config.country_code == 'PT':
            data[0]['_l10n_pt_final_consumer_id'] = self.env['res.partner']._l10n_pt_final_consumer().id
        return data

    def _l10n_pt_pos_ensure_at_series(self, date=None):
        """
        The AT series this PoS issues its documents in on ``date``, creating the missing ones: a cashier can
        neither create nor register a series, and the PoS cannot show the series form posting would open.
        """
        date = date or fields.Date.context_today(self)
        # sudo: PoS users have no access to AT series.
        at_series_model = self.env['l10n_pt.at.series'].sudo()
        needed = [
            (config.company_id, config.invoice_journal_id, document_type)
            for config in self.filtered(lambda c: c.country_code == 'PT' and c.invoice_journal_id)
            for document_type in L10N_PT_POS_DOCUMENT_TYPES
        ]
        found = {key: at_series_model._l10n_pt_find(*key, date) for key in needed}
        if missing := [key for key, at_series in found.items() if not at_series]:
            self._l10n_pt_pos_create_at_series(missing, date)
            found.update({key: at_series_model._l10n_pt_find(*key, date) for key in missing})
            if not all(found.values()):
                # Created in their own transaction, after this one's snapshot: the retried request sees them.
                raise ConcurrencyError("AT series created for the PoS in another transaction")
        return at_series_model.union(*found.values()).sudo(False)

    def _l10n_pt_pos_create_at_series(self, keys, date):
        """
        Create the series of ``keys`` ``(company, journal, document_type)`` in their own transaction: they
        must outlive a refusal that rolls back the current one, so that a manager can complete them.
        """
        with self.env.registry.cursor() as cr:
            # sudo: PoS users can neither read nor create AT series.
            env = self.env(cr=cr, su=True)
            for company, journal, document_type in keys:
                company, journal = company.with_env(env), journal.with_env(env)
                if env['l10n_pt.at.series']._l10n_pt_find(company, journal, document_type, date):
                    continue  # committed by a concurrent request meanwhile
                try:
                    with cr.savepoint():
                        env['account.move']._l10n_pt_create_at_series(journal, document_type, date)
                except UniqueViolation as e:
                    # A concurrent request is creating the same series: retry once it has committed.
                    raise ConcurrencyError(f"Concurrent creation of the AT series {document_type} of {journal.code}") from e

    def _l10n_pt_pos_check_at_series(self):
        """Refuse to open without AT validation codes (Portaria 195/2020), rather than fail every sale at sync."""
        # sudo: whoever opens the PoS may not be allowed to read the series it checks.
        if missing_code := self._l10n_pt_pos_ensure_at_series().sudo().filtered(lambda s: not s.at_code):
            raise RedirectWarning(
                self.env._(
                    "This Point of Sale issues its documents in AT series that have no AT validation code yet: "
                    "%(series)s. Register them with the AT, or enter the validation codes obtained from the "
                    "Portal das Finanças, before opening the Point of Sale.",
                    series=missing_code.mapped('document_identifier'),
                ),
                {
                    'type': 'ir.actions.act_window',
                    'name': self.env._("AT Series"),
                    'res_model': 'l10n_pt.at.series',
                    'view_mode': 'list,form',
                    'views': [(False, 'list'), (self.env.ref('l10n_pt_certification.view_l10n_pt_at_series_form').id, 'form')],
                    'domain': [('id', 'in', missing_code.ids)],
                },
                self.env._("Open the AT Series"),
            )

    def _l10n_pt_pos_verify_config(self):
        self._l10n_pt_pos_check_at_series()
        # A shared product may hold only the taxes of other companies.
        company_taxes = self.env['account.tax']._check_company_domain(self.company_id)
        if incorrect_products := self.env['product.product'].search([
            '|', ('default_code', '=', False), ('taxes_id', 'not any', company_taxes),
            ('combo_ids', '=', False),
            ('product_tmpl_id', 'any', self.env['product.template']._load_pos_data_domain({}, self)),
        ]):
            raise RedirectWarning(
                self.env._("All products should have one tax and an internal reference."),
                {
                    'type': 'ir.actions.act_window',
                    'name': self.env._("Incorrect Products"),
                    'res_model': 'product.product',
                    'view_mode': 'list',
                    'views': [(self.env.ref('l10n_pt_pos.product_product_view_list').id, 'list'), (False, 'form')],
                    'domain': [('id', 'in', incorrect_products.ids)],
                },
                self.env._("Incorrect products"),
            )

        if missing_payment_mechanism := self.payment_method_ids.filtered(lambda pm: not pm.l10n_pt_pos_payment_mechanism):
            raise RedirectWarning(
                self.env._("All payment methods available for this Point of Sale should have a payment mechanism."),
                {
                    'type': 'ir.actions.act_window',
                    'name': self.env._("Payment Methods"),
                    'res_model': 'pos.payment.method',
                    'view_mode': 'list',
                    'views': [[False, 'list'], [False, 'form']],
                    'domain': [('id', 'in', missing_payment_mechanism.ids)],
                },
                self.env._("See Payment Methods"),
            )

    def open_ui(self):
        if self.country_code == 'PT':
            self._l10n_pt_pos_verify_config()
        return super().open_ui()
