from odoo import api, models


class AccountJournal(models.Model):
    _inherit = 'account.journal'

    @api.model
    def _get_view_cache_key(self, view_id=None, view_type='form', **options):
        key = super()._get_view_cache_key(view_id, view_type, **options)
        return key + (self.env.company.country_code,)

    @api.model
    def _get_view(self, view_id=None, view_type='form', **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type == 'form' and self.env.company.country_code == 'IN':
            # In India, the self billing option of a purchase journal flags it as a self invoice journal
            for node in arch.iterfind(".//field[@name='is_self_billing']"):
                node.set('string', self.env._("Self Invoice"))
                node.set('help', self.env._(
                    "On a purchase journal, the bills are self invoices raised under reverse charge for "
                    "supplies from unregistered persons or import of services, to be registered on the IRP."
                ))
        return arch, view
