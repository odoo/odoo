def migrate(cr, version):
    cr.execute("""
        DROP INDEX IF EXISTS account_move_sanitize_payment_ref_idx;
    """)
