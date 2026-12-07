# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models
from odoo.modules.db import FunctionStatus
from odoo.tools import SQL, sql


class IrAttachment(models.Model):
    _inherit = 'ir.attachment'

    def init(self):
        if not self.env.registry.has_trigram:
            return

        index_name = 'ir_attachment_index_content_applicant_trgm_idx'
        indexable = self.env.registry.has_unaccent == FunctionStatus.INDEXABLE
        indexed_field = self.env.registry.unaccent(SQL('index_content')) if indexable else SQL('index_content')

        if self.env.registry.unaccent_function_name == 'immutable_unaccent':
            index_def, _comment = sql.index_definition(self.env.cr, index_name)
            if index_def and indexable and 'immutable_unaccent(' not in index_def:
                # Index created before immutable_unaccent existed.
                # Searches no longer use it, rebuild it
                sql.drop_index(self.env.cr, index_name, self._table)

        self.env.cr.execute(SQL('''
            CREATE INDEX IF NOT EXISTS %(index_name)s
                ON ir_attachment USING gin (%(indexed_field)s gin_trgm_ops)
                WHERE res_model = 'hr.applicant'
        ''', index_name=SQL.identifier(index_name), indexed_field=indexed_field))
