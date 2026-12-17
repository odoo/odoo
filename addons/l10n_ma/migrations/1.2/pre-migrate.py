# Part of Odoo. See LICENSE file for full copyright and licensing details.


def migrate(cr, version):
    # Fill the new supplier type in SQL, as its compute would go through every partner.
    cr.execute("""
        ALTER TABLE res_partner ADD COLUMN IF NOT EXISTS l10n_ma_supplier_type varchar;
        UPDATE res_partner
           SET l10n_ma_supplier_type = CASE WHEN is_company THEN 'company' ELSE 'individual' END;
    """)
