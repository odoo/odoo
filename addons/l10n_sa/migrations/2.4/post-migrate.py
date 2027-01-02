def migrate(cr, version):
    # Draft SA customer invoices/refunds of companies without VAT can only be Commercial.
    cr.execute("""
        UPDATE account_move move
           SET l10n_sa_invoice_type = 'commercial'
          FROM res_company company
          JOIN res_country country ON country.id = company.account_fiscal_country_id
          JOIN res_partner partner ON partner.id = company.partner_id
         WHERE move.company_id = company.id
           AND country.code = 'SA'
           AND move.state = 'draft'
           AND move.move_type IN ('out_invoice', 'out_refund')
           AND move.l10n_sa_invoice_type IN ('tax', 'simplified')
           AND COALESCE(partner.vat, '') = ''
    """)
