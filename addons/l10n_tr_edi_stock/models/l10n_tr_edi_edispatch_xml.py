from odoo import api, fields, models
from odoo.tools import SQL


class L10nTrNilveraEdispatchXml(models.Model):
    """ The e-Dispatch XML fetched from Nilvera, available to be linked to a receipt.

    They are stored in attachments not linked to any record, which are only readable by the superuser.
    """
    _name = 'l10n_tr.nilvera.edispatch.xml'
    _description = "Fetched e-Dispatch XML"
    _auto = False
    _order = 'id desc'
    _rec_names_search = ('name', 'description')

    name = fields.Char(readonly=True)
    description = fields.Char(string="Customer", readonly=True)
    company_id = fields.Many2one('res.company', readonly=True)
    picking_id = fields.Many2one('stock.picking', readonly=True)

    @property
    def _table_sql(self):
        query = self.env['ir.attachment'].sudo()._search([
            ('res_model', '=', 'stock.picking'),
            ('res_field', '=', 'l10n_tr_nilvera_edispatch_xml_file'),
        ])
        table = query.table
        return query.subselect(
            table.id,
            table.name,
            table.description,
            table.company_id,
            SQL("NULLIF(%s, 0) AS picking_id", table.res_id),
        )

    @api.depends('name', 'description')
    def _compute_display_name(self):
        for xml in self:
            xml.display_name = f"{xml.description} - {xml.name}" if xml.description else xml.name
