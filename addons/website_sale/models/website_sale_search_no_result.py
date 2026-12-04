# Part of Odoo. See LICENSE file for full copyright and licensing details.

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.tools import SQL

# Shorter terms are too vague to be worth a keyword, unless the system parameter lowers it.
MIN_TERM_LENGTH = 3
# Longer terms are pasted text, not something to add as a keyword.
MAX_TERM_LENGTH = 100
# Terms not searched for this long are deleted.
RETENTION_DAYS = 90


class WebsiteSaleSearchNoResult(models.Model):
    _name = 'website.sale.search.no.result'
    _description = "eCommerce Search Without Results"
    _order = 'count desc, last_search_date desc, id desc'
    _rec_name = 'term'

    term = fields.Char(required=True, readonly=True)
    website_id = fields.Many2one('website', required=True, readonly=True, ondelete='cascade')
    count = fields.Integer(string="Searches", default=1, readonly=True)
    last_search_date = fields.Datetime(
        string="Last Search", default=fields.Datetime.now, required=True, readonly=True, index=True,
    )
    active = fields.Boolean(default=True)

    _website_term_uniq = models.Constraint(
        'UNIQUE(website_id, term)',
        "A search term is logged once per website.",
    )

    @api.model
    def _normalize_term(self, term):
        return ' '.join((term or '').split()).lower()

    @api.model
    def _get_min_term_length(self):
        """Some scripts write whole words in one or two characters (e.g. 鰻 for eel, 寿司 for
        sushi), the minimum can then be lowered with a system parameter."""
        min_length = self.env['ir.config_parameter'].sudo().get_int(
            'website_sale.search_no_result_min_length', MIN_TERM_LENGTH,
        )
        return max(min_length, 1)

    @api.model
    def _log_search(self, website, term):
        """Count a search of `term` on `website` that found no product.

        A new term gets a line, a known term is counted once more and reopened if it was archived.
        The upsert is done in a single query to be safe from concurrent searches. From a read-only
        route (e.g. `/website/search`), it is done in a new cursor after the request, like the
        `res.device` logs.
        """
        term = self._normalize_term(term)
        if not self._get_min_term_length() <= len(term) <= MAX_TERM_LENGTH:
            return
        query = SQL(
            """
            INSERT INTO website_sale_search_no_result AS search
                   (website_id, term, count, last_search_date, active,
                    create_uid, create_date, write_uid, write_date)
            VALUES (%(website_id)s, %(term)s, 1, %(now)s, TRUE,
                    %(uid)s, %(now)s, %(uid)s, %(now)s)
            ON CONFLICT (website_id, term) DO UPDATE
               SET count = search.count + 1,
                   last_search_date = EXCLUDED.last_search_date,
                   active = TRUE,
                   write_uid = EXCLUDED.write_uid,
                   write_date = EXCLUDED.write_date
            """,
            website_id=website.id,
            term=term,
            now=fields.Datetime.now(),
            uid=self.env.uid,
        )

        def log_in_new_cursor():
            with self.env.registry.cursor() as cr:
                cr.execute(query)

        if self.env.cr.readonly:
            # Run once the request's cursor is committed and closed
            self.env.cr.postcommit.add(log_in_new_cursor)
        else:
            # Write the pending ORM changes (e.g. archiving the line) first, so that they don't
            # overwrite the values set by the query.
            self.flush_model()
            self.env.cr.execute(query)
            self.invalidate_model()

    def action_open_add_products(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Add "%(term)s" to products', term=self.term),
            'res_model': 'website.sale.search.add.products',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_search_id': self.id},
        }

    @api.autovacuum
    def _gc_old_searches(self):
        limit_date = fields.Datetime.now() - relativedelta(days=RETENTION_DAYS)
        self.with_context(active_test=False).search([
            ('last_search_date', '<', limit_date),
        ]).unlink()
