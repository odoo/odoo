def migrate(cr, version):
    # Create the column of the stored label beforehand, so the ORM doesn't compute it for every
    # journal item when updating the module. It is filled in post-migrate.
    cr.execute("""
        ALTER TABLE account_move_line
         ADD COLUMN IF NOT EXISTS label text
    """)
