from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    routing_identifier = fields.Char(related='partner_id.routing_identifier', readonly=False)
    routing_identifier_override = fields.Char(related='partner_id.routing_identifier_override', readonly=False)

    def _get_routing_scheme_endpoint(self):
        """Return `(scheme, endpoint)` extracted from `routing_identifier`, or `(False, False)`."""
        self.ensure_one()
        scheme, _sep, endpoint = (self.routing_identifier or '').partition(':')
        return (scheme, endpoint) if scheme and endpoint else (False, False)

    def _get_routing_scheme(self):
        """Return the EAS scheme code extracted from `routing_identifier`, or `False`."""
        return self._get_routing_scheme_endpoint()[0]

    def _get_l10n_de_stnr(self):
        """ The Steuernummer (BT-32) of a DE company, or False. """
        self.ensure_one()
        # l10n_de is not a dependency: use item access since the field may not exist.
        if self.country_code == 'DE' and 'l10n_de_stnr' in self._fields:
            return self['l10n_de_stnr']
        return False
