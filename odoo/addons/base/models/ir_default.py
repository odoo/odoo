# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
from datetime import date

from odoo import api, fields, models
from odoo.api import SUPERUSER_ID
from odoo.exceptions import AccessError, ValidationError
from odoo.fields import Domain
from odoo.tools import SQL, format_date, format_datetime, html2plaintext

# Typed field used to edit the default value, by type of the defaulted field.
# Other types are edited with the raw ``json_value``.
VALUE_FIELD_BY_TYPE = {
    'boolean': 'boolean_value',
    'integer': 'integer_value',
    'float': 'float_value',
    'monetary': 'float_value',
    'char': 'char_value',
    'text': 'text_value',
    'html': 'html_value',
    'date': 'date_value',
    'datetime': 'datetime_value',
    'selection': 'selection_value',
    'many2one': 'many2one_value',
}


class IrDefault(models.Model):
    """ User-defined default values for fields. """
    _name = 'ir.default'
    _description = 'Default Value'
    _rec_name = 'field_id'
    _allow_sudo_commands = False
    _clear_cache_name = 'default'

    field_id = fields.Many2one('ir.model.fields', string="Field", required=True,
                               ondelete='cascade', index=True)
    user_id = fields.Many2one('res.users', string='User', ondelete='cascade', index=True,
                              help="If set, action binding only applies for this user.")
    company_id = fields.Many2one('res.company', string='Company', ondelete='cascade', index=True,
                                 help="If set, action binding only applies for this company")
    condition = fields.Char('Condition', help="If set, applies the default upon condition.")
    json_value = fields.Char('Default Value (JSON format)', required=True)

    # typed fields to edit json_value with an input matching the field type
    # technical: name of the field used to edit the value, see VALUE_FIELD_BY_TYPE
    value_field_to_show = fields.Char('Value Field', compute='_compute_value_field_to_show')
    related_model_id = fields.Many2one('ir.model', 'Related Model', compute='_compute_related_model_id')
    boolean_value = fields.Boolean('Boolean Value', compute='_compute_typed_values', inverse='_inverse_typed_values')
    integer_value = fields.Integer('Integer Value', compute='_compute_typed_values', inverse='_inverse_typed_values')
    float_value = fields.Float('Float Value', compute='_compute_typed_values', inverse='_inverse_typed_values')
    char_value = fields.Char('Char Value', compute='_compute_typed_values', inverse='_inverse_typed_values')
    text_value = fields.Text('Text Value', compute='_compute_typed_values', inverse='_inverse_typed_values')
    html_value = fields.Html('Html Value', compute='_compute_typed_values', inverse='_inverse_typed_values')
    date_value = fields.Date('Date Value', compute='_compute_typed_values', inverse='_inverse_typed_values')
    datetime_value = fields.Datetime('Datetime Value', compute='_compute_typed_values', inverse='_inverse_typed_values')
    selection_value = fields.Many2one(
        'ir.model.fields.selection', 'Selection Value', ui_domain="[('field_id', '=', field_id)]",
        compute='_compute_typed_values', inverse='_inverse_typed_values')
    many2one_value = fields.Reference(
        string='Many2one Value', selection='_selection_target_model',
        compute='_compute_typed_values', inverse='_inverse_typed_values')
    value_display = fields.Char('Default Value', compute='_compute_value_display')

    @api.model
    def _get_value_field_name(self, field):
        """ Return the name of the field used to edit the default value of the
        given ``ir.model.fields`` record. """
        field = field.sudo()
        if field.ttype == 'selection' and not field.selection_ids:
            # dynamic selections are not reflected in ir.model.fields.selection
            return 'json_value'
        return VALUE_FIELD_BY_TYPE.get(field.ttype, 'json_value')

    @api.model
    def _selection_target_model(self):
        return [(model.model, model.name) for model in self.env['ir.model'].sudo().search([])]

    @api.depends('field_id')
    def _compute_value_field_to_show(self):
        for default in self:
            default.value_field_to_show = self._get_value_field_name(default.field_id)

    @api.depends('field_id')
    def _compute_related_model_id(self):
        for default in self:
            relation = default.field_id.ttype == 'many2one' and default.field_id.relation
            default.related_model_id = self.env['ir.model']._get(relation)

    @api.depends('json_value', 'field_id')
    def _compute_typed_values(self):
        typed_fnames = set(VALUE_FIELD_BY_TYPE.values())
        for default in self:
            for typed_fname in typed_fnames:
                default[typed_fname] = False
            fname = default.value_field_to_show
            if fname not in typed_fnames or not default.json_value:
                continue
            try:
                default[fname] = default._json_to_typed_value(json.loads(default.json_value))
            except (ValueError, TypeError):
                # json_value does not match the field type (e.g. field_id was just changed)
                pass

    @api.depends('json_value', 'field_id')
    def _compute_value_display(self):
        for default in self:
            fname = default.value_field_to_show
            value = default[fname]
            match fname:
                case 'json_value':
                    display = value
                case 'boolean_value':
                    display = self.env._("Yes") if value else self.env._("No")
                case 'date_value':
                    display = value and format_date(self.env, value)
                case 'datetime_value':
                    display = value and format_datetime(self.env, value)
                case 'html_value':
                    display = value and html2plaintext(value)
                case 'selection_value' | 'many2one_value':
                    # sudo: like web_read for many2one, show the name of records
                    # of other companies; an empty Reference is False
                    display = value and value.sudo().display_name
                case _:
                    display = str(value) if value is not False else ''
            default.value_display = display or ''

    def _inverse_typed_values(self):
        # compute all the values first: writing json_value invalidates the cache
        json_values = []
        for default in self:
            fname = default.value_field_to_show
            if fname != 'json_value':
                json_values.append((default, self._typed_value_to_json(fname, default[fname])))
        for default, json_value in json_values:
            if default.json_value != json_value:
                default.json_value = json_value

    def _json_to_typed_value(self, value):
        """ Return the decoded JSON ``value`` in the format of the typed field. """
        self.ensure_one()
        field = self.field_id.sudo()
        match self.value_field_to_show:
            case 'date_value':
                return fields.Date.to_date(value)
            case 'datetime_value':
                return fields.Datetime.to_datetime(value)
            case 'selection_value':
                return field.selection_ids.filtered(lambda s: s.value == value)[:1]
            case 'many2one_value':
                return value and self.env[field.relation].browse(value).exists()
        return value

    @api.model
    def _typed_value_to_json(self, fname, value):
        """ Return ``value``, in any format of the typed field ``fname``,
        encoded in JSON. """
        field = self._fields[fname]
        value = field.convert_to_record(field.convert_to_cache(value, self), self)
        match fname:
            case 'date_value':
                value = fields.Date.to_string(value)
            case 'datetime_value':
                value = fields.Datetime.to_string(value)
            case 'selection_value':
                value = value.value
            case 'many2one_value':
                value = value.id if value else False
        return json.dumps(value, ensure_ascii=False)

    @api.constrains('json_value', 'field_id')
    def _check_json_format(self):
        for record in self:
            model_name = record.sudo().field_id.model_id.model
            model = self.env[model_name]
            field = model._fields[record.field_id.name]
            try:
                value = json.loads(record.json_value)
                field.convert_to_cache(value, model)
            except json.JSONDecodeError:
                raise ValidationError(self.env._('Invalid JSON format in Default Value field.'))
            except Exception:  # noqa: BLE001
                raise ValidationError(self.env._("Invalid value in Default Value field. Expected type '%(field_type)s' for '%(model_name)s.%(field_name)s'.",
                                        field_type=record.field_id.ttype, model_name=model_name, field_name=record.field_id.name))

    @api.constrains('json_value', 'field_id', 'company_id')
    def _check_value_company(self):
        """ The record of a many2one default must be compatible with the
        default's company, like fields with ``check_company=True``. """
        for record in self:
            field = record.sudo().field_id
            if field.ttype != 'many2one' or not record.company_id:
                continue
            Comodel = self.env[field.relation].sudo()
            if (
                'company_id' not in Comodel._fields
                and type(Comodel)._check_company_domain is models.BaseModel._check_company_domain
            ):
                continue  # the comodel is not company-dependent
            try:
                value = json.loads(record.json_value)
            except ValueError:
                continue  # reported by _check_json_format
            if not isinstance(value, int):
                continue  # reported by _check_json_format
            corecord = Comodel.browse(value)
            domain = corecord._check_company_domain(record.company_id)
            if corecord and corecord != corecord.with_context(active_test=False).filtered_domain(domain):
                raise ValidationError(self.env._(
                    "“%(value)s” cannot be the default value of “%(field)s” for company “%(company)s”: it belongs to another company.",
                    value=corecord.display_name, field=field.field_description, company=record.company_id.name,
                ))

    def _check_accessible_field_id(self):
        forbidden_fields = {'res_model', 'res_id', 'res_field'}
        for ir_field in self.field_id.sudo():
            field = self.env[ir_field.model]._fields[ir_field.name]
            field = field.inherited_field or field
            if field.model_name == 'ir.attachment' and field.name in forbidden_fields:
                raise AccessError(self.env._("You are not allowed to set default values on this field."))
        # using current environment as function is called after checking
        # permissions on the record
        if self.env.su:
            return
        for record in self:
            if field := record.field_id:
                model = self.env[field.model]
                model.check_access('create')
                model.check_field_access(model._fields[field.name], 'write')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            # json_value is required: encode the typed value before inserting
            field = self.env['ir.model.fields'].browse(vals.get('field_id'))
            fname = self._get_value_field_name(field)
            if fname != 'json_value' and fname in vals:
                vals['json_value'] = self._typed_value_to_json(fname, vals[fname])
        # invalidate all company dependent fields since their fallback value in cache may be changed
        self.env.invalidate_all()
        new_defaults = super().create(vals_list)
        new_defaults._check_accessible_field_id()
        return new_defaults

    def write(self, vals):
        if self:
            # invalidate all company dependent fields since their fallback value in cache may be changed
            self.env.invalidate_all()
        new_default = super().write(vals)
        self.check_access('write')
        self._check_accessible_field_id()
        return new_default

    @api.ondelete(at_uninstall=True)
    def _unlink_invalidate_fallbacks(self):
        # invalidate all company dependent fields since their fallback value in cache may be changed
        return self.env.invalidate_all

    @api.model
    def set(self, model_name, field_name, value, user_id=False, company_id=False, condition=False):
        """ Defines a default value for the given field. Any entry for the same
            scope (field, user, company) will be replaced. The value is encoded
            in JSON to be stored to the database.

            :param model_name:
            :param field_name:
            :param value:
            :param user_id: may be ``False`` for all users, ``True`` for the
                            current user, or any user id
            :param company_id: may be ``False`` for all companies, ``True`` for
                               the current user's company, or any company id
            :param condition: optional condition that restricts the
                              applicability of the default value; this is an
                              opaque string, but the client typically uses
                              single-field conditions in the form ``'key=val'``.
        """
        if user_id is True:
            user_id = self.env.uid
        if company_id is True:
            company_id = self.env.company.id

        # check consistency of model_name, field_name, and value
        try:
            model = self.env[model_name]
            field = model._fields[field_name]
            parsed = field.convert_to_cache(value, model)
            if field.type in ('date', 'datetime') and isinstance(value, date):
                value = field.to_string(value)
            json_value = json.dumps(value, ensure_ascii=False)
        except KeyError:
            raise ValidationError(self.env._("Invalid field %(model)s.%(field)s", model=model_name, field=field_name))
        except Exception:
            raise ValidationError(self.env._("Invalid value for %(model)s.%(field)s: %(value)s", model=model_name, field=field_name, value=value))
        if field.type == 'integer' and not (-2**31 < parsed < 2**31-1):
            raise ValidationError(self.env._("Invalid value for %(model)s.%(field)s: %(value)s is out of bounds (integers should be between -2,147,483,648 and 2,147,483,647)", model=model_name, field=field_name, value=value))

        # update existing default for the same scope, or create one
        field = self.env['ir.model.fields']._get(model_name, field_name)
        default = self.search([
            ('field_id', '=', field.id),
            ('user_id', '=', user_id),
            ('company_id', '=', company_id),
            ('condition', '=', condition),
        ], limit=1)
        if default:
            # Avoid clearing the cache if nothing changes
            if default.json_value != json_value:
                default.write({'json_value': json_value})
        else:
            self.create({
                'field_id': field.id,
                'user_id': user_id,
                'company_id': company_id,
                'condition': condition,
                'json_value': json_value,
            })
        return True

    @api.model
    def _get(self, model_name, field_name, user_id=False, company_id=False, condition=False):
        """ Return the default value for the given field, user and company, or
            ``None`` if no default is available.

            :param model_name:
            :param field_name:
            :param user_id: may be ``False`` for all users, ``True`` for the
                            current user, or any user id
            :param company_id: may be ``False`` for all companies, ``True`` for
                               the current user's company, or any company id
            :param condition: optional condition that restricts the
                              applicability of the default value; this is an
                              opaque string, but the client typically uses
                              single-field conditions in the form ``'key=val'``.
        """
        if user_id is True:
            user_id = self.env.uid
        if company_id is True:
            company_id = self.env.company.id

        field = self.env['ir.model.fields']._get(model_name, field_name)
        default = self.search([
            ('field_id', '=', field.id),
            ('user_id', '=', user_id),
            ('company_id', '=', company_id),
            ('condition', '=', condition),
        ], limit=1)
        return json.loads(default.json_value) if default else None

    @api.model
    @api.ormcache('self.env.uid', 'self.env.company.id', 'model_name', 'condition')
    # Note about ormcache invalidation: it is not needed when deleting a field,
    # a user, or a company, as the corresponding defaults will no longer be
    # requested. It must only be done when a user's company is modified.
    def _get_model_defaults(self, model_name, condition=False):
        """ Return the available default values for the given model (for the
            current user), as a dict mapping field names to values.
        """
        self.flush_model()
        query = SQL(""" SELECT f.name, d.json_value
                    FROM ir_default d
                    JOIN ir_model_fields f ON d.field_id=f.id
                    WHERE f.model=%s
                        AND (d.user_id IS NULL OR d.user_id=%s)
                        AND (d.company_id IS NULL OR d.company_id=%s)
                        AND %s
                    ORDER BY d.user_id, d.company_id, d.id
                """,
                model_name,
                self.env.uid,
                # self.env.company is empty when there is no user (controllers with auth=None)
                self.env.company.id or None,
                SQL("d.condition=%s", condition) if condition else SQL("d.condition IS NULL")
        )
        rows = self.env.execute_query(query)
        result = {}
        for row in rows:
            # keep the highest priority default for each field
            if row[0] not in result:
                result[row[0]] = json.loads(row[1])
        return result

    @api.model
    def discard_records(self, records):
        """ Discard all the defaults of many2one fields using any of the given
            records.
        """
        json_vals = [json.dumps(id) for id in records.ids]
        domain = [('field_id.ttype', '=', 'many2one'),
                  ('field_id.relation', '=', records._name),
                  ('json_value', 'in', json_vals)]
        return self.search(domain).unlink()

    @api.model
    def discard_values(self, model_name, field_name, values):
        """ Discard all the defaults for any of the given values. """
        field = self.env['ir.model.fields']._get(model_name, field_name)
        json_vals = [json.dumps(value, ensure_ascii=False) for value in values]
        domain = [('field_id', '=', field.id), ('json_value', 'in', json_vals)]
        return self.search(domain).unlink()

    @api.ormcache('model_name', 'field_name')
    def _get_field_column_fallbacks(self, model_name, field_name):
        company_ids = self.env.execute_query(SQL('SELECT ARRAY_AGG(id) FROM res_company'))[0][0]
        field = self.env[model_name]._fields[field_name]
        self_super = self.with_user(SUPERUSER_ID)
        return json.dumps({
            id_: field.convert_to_column(
                self_super.with_company(id_)._get_model_defaults(model_name).get(field_name),
                self_super.with_company(id_)
            )
            for id_ in company_ids
        })

    def _evaluate_condition_with_fallback(self, model_name, field_expr, operator, value):
        """
        when the field value of the condition is company_dependent without
        customization, evaluate if its fallback value will be kept by
        the condition
        return True/False/None(for unknown)
        """
        field_name, _property_name = fields.parse_field_expr(field_expr)
        model = self.env[model_name]
        field = model._fields[field_name]
        fallback = field.get_company_dependent_fallback(model)
        try:
            record = model.new({field_name: field.convert_to_write(fallback, model)})
            return bool(record.filtered_domain(Domain(field_expr, operator, value)))
        except ValueError:
            return None
