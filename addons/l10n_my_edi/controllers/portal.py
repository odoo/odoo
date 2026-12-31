# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.http import request

from odoo.addons.account.controllers.portal import PortalAccount


class PortalAccountMy(PortalAccount):

    def _prepare_my_account_rendering_values(self, *args, **kwargs):
        # EXTENDS 'portal'
        rendering_values = super()._prepare_my_account_rendering_values(*args, **kwargs)
        rendering_values.update({
            'l10n_my_identification_types': dict(rendering_values['partner_sudo']._fields['l10n_my_identification_type']._description_selection(request.env)),
            'l10n_my_edi_industrial_classifications': request.env['l10n_my_edi.industry_classification'].sudo().search([]),
        })
        return rendering_values

    def _validate_address_values(self, address_values, partner_sudo, *args, **kwargs):
        # EXTENDS 'portal'
        id_type = None
        if (
            partner_sudo
            and not partner_sudo.l10n_my_identification_number
            and partner_sudo._is_main_contact()
        ):
            # Until there is an ID number, the type is only the default one: it can be changed
            id_type = address_values.pop('l10n_my_identification_type', None)
        res = super()._validate_address_values(address_values, partner_sudo, *args, **kwargs)
        if id_type:
            address_values['l10n_my_identification_type'] = id_type
        return res
