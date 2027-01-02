# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict

from odoo import api, models


class ProductCatalogLineMixin(models.AbstractModel):
    _inherit = 'product.catalog.line.mixin'

    def _consider_in_catalog(self, parent_record, *, section_id=None, **kwargs) -> bool:
        # Only consider the lines in the current section (if any)
        return super()._consider_in_catalog(parent_record, **kwargs) and (
            not parent_record._has_sections() or self._is_in_section(section_id)
        )

    def _is_in_section(self, section_id=None) -> bool:
        """Check if line belongs to given section or subsection in catalog."""
        self.ensure_one()

        section_id = section_id or self.env.context.get('section_id')
        if not section_id:
            # Line should not belong to any section.
            return not self.parent_id

        return self.browse(section_id)._is_line_in_section(self)

    def _get_product_catalog_lines_data(self, parent_record, **kwargs) -> dict:
        """Override of `product` to add the subtotal."""
        vals = super()._get_product_catalog_lines_data(parent_record, **kwargs)

        if parent_record._has_sections() and parent_record._show_prices():
            vals["subtotal"] = sum(self.mapped("price_subtotal"))

        return vals

    # TODO VFE make (sub)section mixin
    def _is_line_in_section(self, line):
        """Return whether the line is a direct or indirect child of the section."""
        self.ensure_one()
        is_direct_child = line.parent_id == self
        is_indirect_child = (
            self.display_type == "line_section"
            and line.parent_id
            and line.parent_id.display_type == "line_subsection"
            and line.parent_id.parent_id == self
        )
        return is_direct_child or is_indirect_child

    @api.model
    def _assign_section_line_ids(self, records, lines):
        """Assign section lines to the records in the current compute batch.

        Group all document lines by section and subsection in a single pass
        to avoid scanning the entire document for each section.
        """
        line_ids_by_section = defaultdict(list)
        for line in lines:
            parent = line.parent_id
            if not parent:
                continue
            line_ids_by_section[parent.id].append(line.id)
            if parent.display_type == "line_subsection":
                section = parent.parent_id
                if section.display_type == "line_section":
                    line_ids_by_section[section.id].append(line.id)
        sections_with_lines = records.filtered(lambda line: line.id in line_ids_by_section)
        # Assign empty values in batch to avoid individual assignments
        # for product lines and empty sections.
        (records - sections_with_lines).section_line_ids = False
        for section in sections_with_lines:
            section.section_line_ids = records.browse(line_ids_by_section[section.id])
