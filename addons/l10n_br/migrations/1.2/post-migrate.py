# Part of Odoo. See LICENSE file for full copyright and licensing details.


def migrate(cr, version):
    # Brazilian tax reports are now inactive by default: keep them active for the companies already using them
    cr.execute(
        """
        WITH br_company AS (
            SELECT id AS company_id
              FROM res_company
             WHERE account_fiscal_country_id = (SELECT id FROM res_country WHERE code = 'BR')
             UNION
            SELECT company_id
              FROM account_fiscal_position
             WHERE country_id = (SELECT id FROM res_country WHERE code = 'BR')
               AND foreign_vat IS NOT NULL
        ),
        selection AS (
            SELECT jsonb_object_agg(company_id::text, 'True') AS selection
              FROM br_company
        )
        UPDATE account_report r
           SET active_selection = s.selection || COALESCE(r.active_selection, '{}'::jsonb)
          FROM selection s, ir_model_data d
         WHERE d.module = 'l10n_br'
           AND d.model = 'account.report'
           AND d.res_id = r.id
           AND s.selection IS NOT NULL
        """
    )
