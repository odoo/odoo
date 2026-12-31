# Part of Odoo. See LICENSE file for full copyright and licensing details.

from itertools import chain

from lxml import etree

from odoo import SUPERUSER_ID
from odoo.exceptions import UserError, ValidationError
from odoo.http import request
from odoo.tools.translate import _

from odoo.addons.auth_signup.controllers.main import AuthSignupHome
from odoo.addons.website.controllers.form import WebsiteForm

# The prefix of the fields added to the signup form in the editor, as sent by
# the `website.signup_form` interaction.
FIELD_PREFIX = 'website_signup_field_'


class WebsiteAuthSignupHome(AuthSignupHome):

    def _signup_with_values(self, token, values, do_login):
        """ Save the fields added to the signup form in the editor, which
        `auth_signup` does not handle, as the other website forms do: the ones
        whitelisted on `res.partner` are written on the partner of the user,
        the other ones are logged in its chatter. The form sends them under a
        prefix, so that they are never taken as parameters of `auth_signup`,
        nor its inputs (and the ones of the modules extending it) handled here.
        """
        form, files = request.httprequest.form, request.httprequest.files
        # `do_login` is only set by the signup page, not by the password reset.
        field_names = [
            name for name in dict.fromkeys(
                key.removeprefix(FIELD_PREFIX) for key in chain(form, files) if key.startswith(FIELD_PREFIX)
            )
            if name not in values
        ] if do_login else ()
        if not field_names:
            super()._signup_with_values(token, values, do_login)
            return

        form_values = {}
        for name in field_names:
            # A name can be given to several fields (e.g. the default label of
            # the fields added in the editor), so its files and values are both
            # kept, as in the other website forms.
            name_files = (file for file in files.getlist(FIELD_PREFIX + name) if file.filename)
            form_values.update((f'{name}[{index}]', file) for index, file in enumerate(name_files))
            # The values of a field are joined (e.g. multiple checkboxes) and the
            # "Other" option is not a value.
            if value := ','.join(value for value in form.getlist(FIELD_PREFIX + name) if value and value != '_other'):
                form_values[name] = value
        # Only the field area of the signup form is saved in the editor, not the
        # form: the existing fields put in it are whitelisted here, as the
        # editor does when saving the other forms.
        fields_arch = etree.fromstring(request.env.website.viewref('website.website_signup_fields').arch)
        request.env['ir.model.fields'].with_user(SUPERUSER_ID).formbuilder_whitelist('res.partner', [
            name for name in set(fields_arch.xpath(
                "//*[hasclass('s_website_form_field') and not(hasclass('s_website_form_custom'))]"
                "//*[hasclass('s_website_form_input')]/@name",
            ))
            if name in field_names and name in request.env['res.partner']._fields
        ])
        website_form = WebsiteForm()
        partner_model_sudo = request.env['ir.model'].sudo()._get('res.partner')
        try:
            data = website_form.extract_data(partner_model_sudo, form_values)
        except ValidationError:
            raise UserError(_("The form was not properly filled in.")) from None
        # The fields of the partner are given through the user it is created
        # with, so that they are checked along with it.
        User = request.env['res.users']
        values.update({
            name: value for name, value in data['record'].items()
            if name in User._fields and User._fields[name].inherited
        })
        super()._signup_with_values(token, values, do_login)

        # The user is logged in by `auth_signup`, or will be once its second
        # factor is checked.
        partner_sudo = User.sudo().browse(request.session.uid or request.session['pre_uid']).partner_id
        if data['custom'] or data['meta']:
            partner_sudo._message_log(body=request.env['ir.qweb']._render('website.website_form_custom_log', {
                'custom_label': _("Other Information:"),
                'custom': data['custom'],
                'meta_label': website_form._meta_label,
                'meta': data['meta'],
            }))
        if data['attachments']:
            website_form.insert_attachment(partner_model_sudo, partner_sudo.id, data['attachments'])
