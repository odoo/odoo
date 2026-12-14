from odoo import SUPERUSER_ID, api
from odoo.tools import SQL
from odoo.tools.misc import split_every


def migrate(cr, version):
    # The label of the journal items without product is their description.
    cr.execute("""
        UPDATE account_move_line
           SET label = name
         WHERE label IS NULL
           AND product_id IS NULL
    """)

    # The label of the journal items with a product starts with the product name, in the language
    # of their journal entry. The names are computed once per product and language.
    cr.execute("""
        SELECT COALESCE(partner.lang, commercial_partner.lang, ''),
               ARRAY_AGG(DISTINCT line.product_id)
          FROM account_move_line line
          JOIN account_move move
            ON move.id = line.move_id
     LEFT JOIN res_partner partner
            ON partner.id = move.partner_id
     LEFT JOIN res_partner commercial_partner
            ON commercial_partner.id = move.commercial_partner_id
         WHERE line.label IS NULL
           AND line.product_id IS NOT NULL
      GROUP BY 1
    """)
    product_ids_by_lang = cr.fetchall()
    if not product_ids_by_lang:
        return

    env = api.Environment(cr, SUPERUSER_ID, {})
    Product = env['product.product'].with_context(active_test=False, display_default_code=True)
    product_names = [
        (product.id, lang, product.display_name)
        for lang, product_ids in product_ids_by_lang
        for product in Product.with_context(lang=lang or None).browse(product_ids)
    ]
    cr.execute("""
        CREATE TEMPORARY TABLE account_move_line_label_product_name (
            product_id int,
            lang varchar,
            product_name text
        ) ON COMMIT DROP
    """)
    for rows in split_every(1000, product_names):
        cr.execute(SQL(
            "INSERT INTO account_move_line_label_product_name VALUES %s",
            SQL(", ").join(SQL("(%s, %s, %s)", *row) for row in rows),
        ))

    # Same as `_get_label`
    cr.execute("""
        WITH line_label AS (
            SELECT line.id,
                   CASE
                       WHEN split_part(line.name, E'\\n', 1) = names.product_name
                           THEN line.name
                       ELSE CONCAT_WS(E'\\n', names.product_name, NULLIF(line.name, ''))
                   END AS label
              FROM account_move_line line
              JOIN account_move move
                ON move.id = line.move_id
         LEFT JOIN res_partner partner
                ON partner.id = move.partner_id
         LEFT JOIN res_partner commercial_partner
                ON commercial_partner.id = move.commercial_partner_id
              JOIN account_move_line_label_product_name names
                ON names.product_id = line.product_id
               AND names.lang = COALESCE(partner.lang, commercial_partner.lang, '')
             WHERE line.label IS NULL
        )
        UPDATE account_move_line line
           SET label = line_label.label
          FROM line_label
         WHERE line_label.id = line.id
    """)
