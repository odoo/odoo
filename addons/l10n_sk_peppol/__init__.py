from odoo.tools.sql import column_exists, create_column

from . import models
from . import wizard


def _l10n_sk_peppol_pre_init_hook(env):
    if not column_exists(env.cr, "res_partner", "l10n_sk_dic"):
        create_column(env.cr, "res_partner", "l10n_sk_dic", "varchar")


def _l10n_sk_peppol_post_init_hook(env):
    env.cr.execute("""
        UPDATE res_partner updated_partner
           SET l10n_sk_dic = selected_partner.l10n_sk_dic
          FROM (
                    SELECT p.id, COALESCE(c.income_tax_id, SUBSTRING(p.vat FROM 3)) AS l10n_sk_dic
                      FROM res_partner p
                 LEFT JOIN res_company c ON p.id = c.partner_id
                     WHERE p.l10n_sk_dic IS NULL AND (c.income_tax_id IS NOT NULL OR p.vat ILIKE 'SK%')
               ) selected_partner
         WHERE updated_partner.id = selected_partner.id;
    """)
