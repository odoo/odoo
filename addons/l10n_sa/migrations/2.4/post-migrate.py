def migrate(cr, version):
    # Draft SA customer invoices/refunds of companies without VAT can only be Commercial.
    cr.execute("""
        UPDATE account_move am
           SET l10n_sa_invoice_type = 'commercial'
          FROM res_company c
          JOIN res_country co ON co.id = c.account_fiscal_country_id
          JOIN res_partner p ON p.id = c.partner_id
         WHERE am.company_id = c.id
           AND co.code = 'SA'
           AND am.state = 'draft'
           AND am.move_type IN ('out_invoice', 'out_refund')
           AND am.l10n_sa_invoice_type IN ('tax', 'simplified')
           AND COALESCE(p.vat, '') = ''
    """)
