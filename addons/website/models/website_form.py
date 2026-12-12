# Part of Odoo. See LICENSE file for full copyright and licensing details.

from ast import literal_eval
from collections import defaultdict
from lxml import html

from odoo import SUPERUSER_ID, api, fields, models
from odoo.exceptions import ValidationError
from odoo.fields import Domain
from odoo.http import request
from odoo.tools.misc import hmac


class Website(models.Model):
    _inherit = 'website'

    @api.model
    def _get_website_form_signature(self, model_name, values):
        signed_fields = self._get_website_form_signature_fields(model_name)
        field_values = tuple((name, str(values[name])) for name in sorted(signed_fields) if values.get(name))
        if not field_values:
            return None
        return hmac(self.sudo().env, 'website_form_signature', str((model_name, field_values)))

    @api.model
    def _get_website_form_signature_fields(self, model_name):
        if model_name == 'mail.mail':
            return ('email_to', 'email_cc', 'email_bcc')
        return ()

    def _website_form_last_record(self):
        if request and request.session.get('form_builder_model_model'):
            return request.env[request.session['form_builder_model_model']].browse(request.session['form_builder_id'])
        return False


class IrModel(models.Model):
    _inherit = 'ir.model'

    website_form_access = fields.Boolean('Allowed to use in forms', help='Enable the form builder feature for this model.')
    website_form_default_field_id = fields.Many2one('ir.model.fields', 'Field for custom form data', ui_domain="[('model', '=', model), ('ttype', '=', 'text')]", help="Specify the field which will contain meta and custom form fields datas.")
    website_form_label = fields.Char("Label for form action", help="Form action label. Ex: crm.lead could be 'Send an e-mail' and project.issue could be 'Create an Issue'.", translate=True)
    website_form_key = fields.Char(help='Used in FormBuilder Registry')

    def _get_form_writable_fields(self, property_origins=None):
        """
        Restriction of "authorized fields" (fields which can be used in the
        form builders) to fields which have actually been opted into form
        builders and are writable. By default no field is writable by the
        form builder.
        """
        if self.model == "mail.mail":
            included = {'email_from', 'email_to', 'email_cc', 'email_bcc', 'body', 'reply_to', 'subject'}
        else:
            included = {
                field.name
                for field in self.env['ir.model.fields'].sudo().search([
                    ('model_id', '=', self.id),
                    ('website_form_blacklisted', '=', False)
                ])
            }
        return {
            k: v for k, v in self.get_authorized_fields(self.model, property_origins).items()
            if k in included or '_property' in v and v['_property']['field'] in included
        }

    @api.model
    def get_authorized_fields(self, model_name, property_origins):
        """ Return the fields of the given model name as a mapping like method `fields_get`. """
        model = self.env[model_name]
        fields_get = model.fields_get(attributes=[
            'required', 'domain', 'readonly', 'type', 'relation', 'manual',
            'definition_record', 'definition_record_field', 'string', 'selection', 'currency_field',
        ])

        field_details_translated = {}
        if (with_lang := self.env.context.get('additional_lang')) and with_lang != self.env.context.get('lang'):
            field_details_translated = self.env[model_name].with_context(lang=with_lang).fields_get(
                attributes=['string', 'selection'],
            )

        for val in model._inherits.values():
            fields_get.pop(val, None)

        # Unrequire fields with default values
        default_values = model.with_user(SUPERUSER_ID).default_get(list(fields_get))
        for field in [f for f in fields_get if f in default_values]:
            fields_get[field]['required'] = False

        dummy_record = model.sudo().new({})

        def set_currency_info(field_description):
            currency_field_name = field_description.get('currency_field')
            currency_field = fields_get.get(currency_field_name)
            readonly = not currency_field or currency_field.get('readonly')
            field_description['currency_field_readonly'] = readonly
            if readonly:
                currency = currency_field_name in model._fields and dummy_record[currency_field_name]
                field_description['default_currency_id'] = (currency or self.env.company.currency_id).id

        # Remove readonly, JSON, and magic fields
        # Remove string domains which are supposed to be evaluated
        # (e.g. "[('product_id', '=', product_id)]")
        # Expand properties fields
        for field in list(fields_get):
            if field_translations := field_details_translated.get(field):
                fields_get[field]['string_in_website_lang'] = field_translations.get('string')
                if fields_get[field].get('selection'):
                    fields_get[field]['selection'] = field_translations.get('selection')
            if 'domain' in fields_get[field] and isinstance(fields_get[field]['domain'], str):
                del fields_get[field]['domain']
            if not fields_get[field].get('readonly') and fields_get[field].get('type') == 'monetary':
                set_currency_info(fields_get[field])
            if fields_get[field].get('readonly') or field in models.MAGIC_COLUMNS or \
                    fields_get[field]['type'] in ('many2one_reference', 'json', 'reference', 'serialized'):
                del fields_get[field]
            elif fields_get[field]['type'] == 'properties':
                property_field = fields_get[field]
                del fields_get[field]
                if property_origins is not None:
                    # Add property pseudo-fields
                    # The properties of a property field are defined in a
                    # definition record (e.g. properties inside a project.task
                    # are defined inside its related project.project)
                    properties_definitions = []
                    definition_record = property_field['definition_record']
                    if definition_record in property_origins:
                        definition_record_field = property_field['definition_record_field']
                        relation_field = fields_get[definition_record]
                        definition_model = self.env[relation_field['relation']]
                        if not property_origins[definition_record].isdigit():
                            # Do not fail on malformed forms.
                            continue
                        definition_record = definition_model.browse(int(property_origins[definition_record]))
                        if not definition_record.exists():
                            continue
                        properties_definitions = definition_record[definition_record_field]
                    else:
                        # If the properties field does not depend on a parent record
                        # (e.g. res.partner and mailing.contact), In that case
                        # property definitions must be taken from properties.base.definition,
                        # which stores property definitions for models without a parent.
                        # Only admins can read the base definition, we use sudo
                        # after checking that the user can read the model
                        model.check_access('read')
                        properties_definitions = self.env['properties.base.definition'].sudo() \
                            ._get_definition_for_property_field(model_name, field) \
                            .properties_definition
                    for property_definition in properties_definitions:
                        if ((
                            property_definition['type'] in ['many2one', 'many2many']
                            and 'comodel' not in property_definition
                        ) or (
                            property_definition['type'] == 'selection'
                            and not property_definition['selection']
                        ) or (
                            property_definition['type'] == 'tags'
                            and not property_definition['tags']
                        ) or (property_definition['type'] == 'separator')):
                            # Ignore non-fully defined properties
                            continue
                        property_definition['_property'] = {
                            'field': field,
                        }
                        property_definition['required'] = False
                        if 'domain' in property_definition and isinstance(property_definition['domain'], str):
                            property_definition['domain'] = literal_eval(property_definition['domain'])
                            try:
                                property_definition['domain'] = list(Domain(property_definition['domain']))
                            except ValueError:
                                continue
                        if not property_definition.get('readonly') and property_definition.get('type') == 'monetary':
                            set_currency_info(property_definition)

                        fields_get[property_definition.get('name')] = property_definition

        return fields_get

    @api.model
    def get_compatible_form_models(self):
        if not self.env.user.has_group('website.group_website_restricted_editor'):
            return []
        return self.sudo().search_read(
            [('website_form_access', '=', True)],
            ['id', 'model', 'name', 'website_form_label', 'website_form_key'],
        )


class IrModelFields(models.Model):
    """ fields configuration for form builder """
    _inherit = 'ir.model.fields'

    def init(self):
        # set all existing unset website_form_blacklisted fields to ``true``
        #  (so that we can use it as a whitelist rather than a blacklist)
        self.env.cr.execute('UPDATE ir_model_fields'
                         ' SET website_form_blacklisted=true'
                         ' WHERE website_form_blacklisted IS NULL')
        # add an SQL-level default value on website_form_blacklisted to that
        # pure-SQL ir.model.field creations (e.g. in _reflect) generate
        # the right default value for a whitelist (aka fields should be
        # blacklisted by default)
        self.env.cr.execute('ALTER TABLE ir_model_fields '
                         ' ALTER COLUMN website_form_blacklisted SET DEFAULT true')

    @api.ondelete(at_uninstall=False)
    def _check_if_used_in_website_form(self):
        if self.env.context.get('force_delete'):
            return
        """Prevent field deletion if used in a website form."""
        if not self:
            return

        fields_by_model = defaultdict(list)
        for field in self:
            fields_by_model[field.model].append(field.name)

        def _form_domain(field_name):
            return Domain.OR([
                [(field_name, 'ilike', f'data-model_name="{model}"')]
                for model in fields_by_model
            ])

        def _check(source_html, display_name):
            arch_parsed = html.fromstring(source_html)
            for model, fnames in fields_by_model.items():
                for fname in fnames:
                    xpath = f'//form[@data-model_name="{model}"]//*[@name="{fname}"]'
                    if arch_parsed.xpath(xpath):
                        raise ValidationError(self.env._(
                            "The field '%(field)s' cannot be deleted because it is referenced in a website view.\n"
                            "Model: %(model)s\n"
                            "View: %(view)s",
                            field=fname,
                            model=model,
                            view=display_name,
                        ))

        # Scan `ir.ui.view.arch_db` (always first in `_get_html_fields`) plus
        # stored HTML columns where a `<form>` can still exist in the database:
        # - sanitization disabled (`sanitize=False`, e.g. blog.post.content);
        # - forms allowed (`sanitize_form=False`, e.g. product.template.website_description);
        # - `sanitize_overridable=True`: users in `base.group_sanitize_override`
        #   bypass `html_sanitize`, so `<form>` may be stored even when
        #   `sanitize` and `sanitize_form` are True (e.g. event.sponsor.website_description).
        # Other HTML fields strip `<form>` on every write and need not be scanned.
        for model_name, field_name in self.env['website']._get_html_fields():
            field = self.env[model_name]._fields[field_name]
            if field.type == 'html' and field.sanitize and field.sanitize_form and not field.sanitize_overridable:
                continue
            records = self.env[model_name].sudo().with_context(active_test=False).search(_form_domain(field_name))
            for record in records:
                _check(record[field_name], record.display_name)

    @api.model
    def formbuilder_whitelist(self, model, fields):
        """
        :param str model: name of the model on which to whitelist fields
        :param list(str) fields: list of fields to whitelist on the model
        :return: nothing of import
        """
        # postgres does *not* like ``in [EMPTY TUPLE]`` queries
        if not fields:
            return False

        # only allow users who can change the website structure
        if not self.env.user.has_group('website.group_website_designer'):
            return False

        unexisting_fields = [field for field in fields if field not in self.env[model]._fields.keys()]
        if unexisting_fields:
            raise ValueError("Unable to whitelist field(s) %r for model %r." % (unexisting_fields, model))

        # the ORM only allows writing on custom fields and will trigger a
        # registry reload once that's happened. We want to be able to
        # whitelist non-custom fields and the registry reload absolutely
        # isn't desirable, so go with a method and raw SQL
        self.env.cr.execute(
            "UPDATE ir_model_fields"
            " SET website_form_blacklisted=false"
            " WHERE model=%s AND name in %s AND website_form_blacklisted", (model, tuple(fields)))
        return True

    website_form_blacklisted = fields.Boolean(
        'Blacklisted in web forms', default=True, index=True,
        help='Blacklist this field for web forms'
    )
