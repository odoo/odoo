from collections import defaultdict

from odoo import fields
from odoo.tools import SQL

# Starts with a line break, so that the queries reading the column directly display it as the label
# of the line. The invisible separator makes it unambiguous, as it can't be typed.
PRODUCT_LABEL_SEPARATOR = "\n\u2063"
# Marks the end of the internal reference in the product label, so that the label can be displayed
# without it even if the internal reference of the product changed. Invisible as well.
DEFAULT_CODE_MARKER = "\u2060"
# Replaces a missing description after the product label, to tell it apart from an empty one.
NO_DESCRIPTION_MARKER = "\u2064"


class MoveLineNameField(fields.Text):
    """Description of the journal items, whose column also holds the label of their product.

    The description and the product label are two distinct values sharing the `name` column, as
    ``<product label><PRODUCT_LABEL_SEPARATOR><description>``, the description being replaced by
    `NO_DESCRIPTION_MARKER` if there is none. The product label is stored when the product is set
    on the line, so that the line keeps displaying it even if the product is renamed afterwards.

    The ORM only exposes the description as the value of the field, and writing it keeps the
    product label. The product label is accessed through :meth:`get_product_label` and
    :meth:`set_product_label`. Queries should read the `label` of the lines rather than the column,
    see `account.move.line._compute_sql_label`.
    """

    @staticmethod
    def _split(column_value):
        if column_value and PRODUCT_LABEL_SEPARATOR in column_value:
            product_label, _separator, description = column_value.partition(PRODUCT_LABEL_SEPARATOR)
            return product_label, None if description == NO_DESCRIPTION_MARKER else description
        return None, column_value

    @staticmethod
    def _join(product_label, description):
        if not product_label:
            return description
        if description is None:
            description = NO_DESCRIPTION_MARKER
        return f"{product_label}{PRODUCT_LABEL_SEPARATOR}{description}"

    @staticmethod
    def description_to_sql(column):
        """Return the SQL expression of the description held by the given column, without the
        product label, for the queries displaying the description apart from the product.
        """
        return SQL(
            """NULLIF(CASE
                WHEN strpos(%(column)s, %(separator)s) > 0
                THEN NULLIF(substr(%(column)s, strpos(%(column)s, %(separator)s) + %(length)s), %(no_description)s)
                ELSE %(column)s
            END, '')""",
            column=column,
            separator=PRODUCT_LABEL_SEPARATOR,
            length=len(PRODUCT_LABEL_SEPARATOR),
            no_description=NO_DESCRIPTION_MARKER,
        )

    def _description_groupable(self, env):
        # Grouping reads the column, product label included: the lines are grouped by `label`.
        return False

    def convert_to_record(self, value, record):
        return super().convert_to_record(self._split(value)[1], record)

    def write(self, records, value):
        description = self.convert_to_cache(value, records)
        ids_by_product_label = defaultdict(list)
        for record_id, product_label in zip(records._ids, self._get_product_labels(records)):
            ids_by_product_label[product_label].append(record_id)
        for product_label, ids in ids_by_product_label.items():
            super().write(records.browse(ids), self._join(product_label, description))

    def _get_product_labels(self, records):
        # New records never hold a product label: it is only stored with the records.
        cache = self._get_cache(records.env)
        if missing_ids := [id_ for id_ in records._ids if id_ and id_ not in cache]:
            records.browse(missing_ids).fetch([self.name])
        return [self._split(cache.get(id_))[0] if id_ else None for id_ in records._ids]

    def get_column_value(self, record):
        """Return the value of the column of the record, holding both its product label and
        description.
        """
        record.ensure_one()
        record[self.name]  # noqa: B018 make sure the value is in cache
        value = self._get_cache(record.env)[record.id]
        # Like the value of the field, an empty description is kept as such.
        return False if value is None else value

    def get_product_label(self, record):
        return self._split(self.get_column_value(record))[0]

    def set_product_label(self, records, product_label):
        for record in records:
            description = self.convert_to_cache(record[self.name], record)
            super().write(record, self._join(product_label, description))
        records.modified([self.name])
