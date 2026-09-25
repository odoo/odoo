from odoo import api, fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    l10n_tr_nilvera_customer_alias_id = fields.Many2one(
        comodel_name='l10n_tr.nilvera.alias',
        string="eInvoice Alias",
        compute='_compute_nilvera_customer_alias_id',
        domain="[('partner_id', '=', id)]",
        copy=False,
        store=True,
        readonly=False,
        help="Specifies the alias provided by Nilvera, used when sending electronic invoices. \n"
        "It helps make sure your customer is correctly recognized by the GİB when e-invoices are sent. \n"
        "This ID is needed for your invoices to be processed correctly and comply with Turkish tax rules.",
    )

    @api.depends('l10n_tr_nilvera_customer_status')
    def _compute_nilvera_customer_alias_id(self):
        # The alias of e-Invoice taxpayers is set by `_check_nilvera_customer`.
        for record in self:
            if record.l10n_tr_nilvera_customer_status != 'einvoice':
                record.l10n_tr_nilvera_customer_alias_id = False

    def _l10n_tr_nilvera_get_alias_fields(self):
        # EXTENDS 'l10n_tr_nilvera'
        return {
            **super()._l10n_tr_nilvera_get_alias_fields(),
            'Invoice': 'l10n_tr_nilvera_customer_alias_id',
        }
