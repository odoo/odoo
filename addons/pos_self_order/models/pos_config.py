# Part of Odoo. See LICENSE file for full copyright and licensing details.
import base64
import uuid
import zipfile
from io import BytesIO
from urllib.parse import unquote

import qrcode
import qrcode.image.svg

from odoo import _, api, fields, models, release
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain


class PosConfig(models.Model):
    _inherit = "pos.config"

    def _self_order_kiosk_default_languages(self):
        return self.sudo().env["res.lang"]._get_active_langs().sorted('name')

    def _self_order_default_user(self):
        users = self.env["res.users"].search(['|', ('company_ids', 'in', self.env.company.id), ('company_id', '=', False)])
        for user in users:
            if user.sudo().has_group("point_of_sale.group_pos_manager"):
                return user
        return False

    status = fields.Selection(
        [("inactive", "Inactive"), ("active", "Active")],
        string="Status",
        compute="_compute_status",
        store=False,
    )
    self_ordering_url = fields.Char(compute="_compute_self_ordering_url")
    self_ordering_mode = fields.Selection(
        [("nothing", "Disable"), ("consultation", "QR menu"), ("mobile", "QR menu + Ordering"), ("kiosk", "Kiosk")],
        string="Self Ordering Mode",
        default="nothing",
        help="Choose the self ordering mode",
        required=True,
    )
    self_ordering_service_mode = fields.Selection(
        [("counter", "Pickup zone"), ("table", "Table"), ("dynamic_qr", "Dynamic QR")],
        string="Self Ordering Service Mode",
        default="counter",
        help="Choose the kiosk mode",
        required=True,
    )
    self_ordering_default_language_id = fields.Many2one(
        "res.lang",
        string="Default Language",
        help="Default language for the kiosk mode",
        default=lambda self: self.env["res.lang"].search(
            [("code", "=", self.env.lang)], limit=1
        ),
    )
    self_ordering_available_language_ids = fields.Many2many(
        "res.lang",
        string="Available Languages",
        help="Languages available for the kiosk mode",
        default=_self_order_kiosk_default_languages,
    )
    self_ordering_image_home_ids = fields.Many2many(
        'ir.attachment',
        string="Add Media",
        help="Media items to display on the self order screen",
        bypass_search_access=True,
    )
    self_ordering_image_background_ids = fields.Many2many(
        'ir.attachment',
        string="Set background image",
        help="Image to be displayed in the background",
        relation="pos_self_order_background_rels",
        bypass_search_access=True,
    )
    self_ordering_default_user_id = fields.Many2one(
        "res.users",
        string="Default User",
        help="Access rights of this user will be used when visiting self order website when no session is open.",
        default=_self_order_default_user,
    )
    self_ordering_pay_after = fields.Selection(
        selection=lambda self: self._compute_selection_pay_after(),
        string="Pay After:",
        default="meal",
        help="Choose when the customer will pay",
        required=True,
    )
    self_ordering_image_brand = fields.Image(
        string="Self Order Kiosk Image Brand",
        help="Image to display on the self order screen",
        max_width=1200,
        max_height=250,
    )
    self_ordering_image_brand_name = fields.Char(
        string="Self Order Kiosk Image Brand Name",
        help="Name of the image to display on the self order screen",
    )
    has_paper = fields.Boolean("Has paper", default=True)
    self_ordering_primary_color = fields.Char(string="Color", default=lambda self: self.env.company.email_secondary_color)
    self_ordering_category_layout = fields.Selection(
        [("top", "Top bar"), ("side", "Side panel")],
        string="Category layout",
        default="top",
    )
    public_access_token = fields.Char(
        copy=False,
        default=lambda self: uuid.uuid4().hex[:16],
        init_storage='_init_column_public_access_token',
        help="Token given to the self-order apps. Unlike the access token, it can be known by anyone.",
    )

    _unique_public_access_token = models.Constraint(
        'unique(public_access_token)',
        'The public access token must be unique',
    )

    def _init_column_public_access_token(self):
        """ Generate a different token for each existing config. """
        self.env.cr.execute("""
            UPDATE pos_config
               SET public_access_token = left(replace(gen_random_uuid()::text, '-', ''), 16)
             WHERE public_access_token IS NULL
        """)

    def _notify_self_order(self, name, message):
        """Notify the self-order apps, which only know the public token."""
        self.ensure_one()
        token = self.public_access_token
        self.env['bus.bus']._sendone(token, f'{token}-{name}', message)

    def _notify_device_response(self, name, message):
        if self.self_ordering_mode == 'kiosk':
            self._notify_self_order(name, message)
        else:
            super()._notify_device_response(name, message)

    @api.model
    def _load_pos_self_data_fields(self, pos_config_id):
        return ['id', 'name', 'company_id', 'journal_id', 'payment_method_ids', 'limit_categories',
            'iface_available_categ_ids', 'module_pos_restaurant', 'self_ordering_mode',
            'self_ordering_service_mode', 'self_ordering_default_language_id', 'self_ordering_available_language_ids',
            'self_ordering_image_home_ids', 'self_ordering_default_user_id', 'self_ordering_pay_after',
            'self_ordering_image_brand', 'self_ordering_image_brand_name', 'currency_id', 'has_paper',
            'floor_ids', 'fiscal_position_ids', 'receipt_header', 'receipt_footer', 'current_session_id',
            'pricelist_id', 'available_pricelist_ids', 'default_fiscal_position_id', 'use_pricelist', 'module_pos_restaurant',
            'rounding_method', 'cash_rounding', 'only_round_cash_method',
            'available_preset_ids', 'default_preset_id', 'use_presets', 'iface_tax_included',
            'status', 'self_ordering_image_background_ids', 'preparation_printer_ids',
            'receipt_printer_ids', 'use_order_printer', 'pos_snooze_ids', 'self_ordering_primary_color',
            'logo', 'receipt_address', 'phone', 'email', 'website', 'tip_product_id', 'module_pos_discount',
            'iface_group_by_categ', 'use_course_allocation', 'self_ordering_category_layout',
        ]

    @api.model_create_multi
    def create(self, vals_list):
        self._prepare_self_order_splash_screen(vals_list, is_new=True)
        pos_config_ids = super().create(vals_list)
        pos_config_ids._ensure_public_attachments()
        pos_config_ids._prepare_self_order_custom_btn()
        return pos_config_ids

    @api.model
    def _prepare_self_order_splash_screen(self, vals_list, is_new=False):
        for vals in vals_list:
            if not vals.get('self_ordering_mode'):
                return True

            if not vals.get('self_ordering_image_home_ids'):
                vals['self_ordering_image_home_ids'] = [(0, 0, {
                    'name': image_name,
                    'type': 'url',
                    'url': f'/pos_self_order/static/img/{image_name}',
                    'res_model': 'pos.config',
                }) for image_name in ['landing_01.jpg', 'landing_02.jpg', 'landing_03.jpg']]

            if is_new and not vals.get('self_ordering_image_background_ids'):
                vals['self_ordering_image_background_ids'] = [(0, 0, {
                    'name': "background.jpg",
                    'type': 'url',
                    'url': '/pos_self_order/static/img/kiosk_background.jpg',
                    'res_model': 'pos.config',
                })]

        return True

    def _prepare_self_order_custom_btn(self):
        for record in self:
            exists = record.env['pos_self_order.custom_link'].search_count([
                ('pos_config_ids', 'in', record.id),
                ('url', '=', f'/pos-self/{record.id}/products')
            ])

            if not exists:
                record.env['pos_self_order.custom_link'].create({
                    'name': _('Order Now'),
                    'url': f'/pos-self/{record.id}/products',
                    'pos_config_ids': [(4, record.id)],
                })

    def write(self, vals):
        self._prepare_self_order_splash_screen([vals])
        product_delivery_template = self.env.ref('pos_self_order.product_delivery_template', raise_if_not_found=False)
        if (
            vals.get('self_ordering_mode') in ('kiosk', 'mobile')
            and product_delivery_template
            and not product_delivery_template.active
        ):
            product_delivery_template.active = True
        for record in self:
            mode = vals.get('self_ordering_mode', record.self_ordering_mode)

            if vals.get('self_ordering_mode') == 'kiosk' or (vals.get('pos_self_ordering_mode') == 'mobile' and vals.get('pos_self_ordering_service_mode') == 'counter'):
                vals['self_ordering_pay_after'] = 'each'

            if (not vals.get('module_pos_restaurant') and not record.module_pos_restaurant) and vals.get('self_ordering_mode') == 'mobile':
                vals['self_ordering_pay_after'] = 'each'

            if (
                mode == 'mobile'
                and (
                    vals.get('self_ordering_service_mode') == 'counter'
                    or (record.self_ordering_service_mode == 'counter' and vals.get('self_ordering_service_mode') not in ('table', 'dynamic_qr'))
                )
            ):
                vals['self_ordering_pay_after'] = 'each'

            elif (
                mode == 'mobile'
                and (
                    vals.get('self_ordering_service_mode') == 'dynamic_qr'
                    or (record.self_ordering_service_mode == 'dynamic_qr' and vals.get('self_ordering_service_mode') not in ('table', 'counter'))
                )
            ):
                vals['self_ordering_pay_after'] = 'meal'

            elif mode == 'mobile' and vals.get('self_ordering_pay_after') == 'meal':
                vals['self_ordering_service_mode'] = 'table'

        res = super().write(vals)
        self._ensure_public_attachments()
        self._prepare_self_order_custom_btn()
        if vals.keys() & self._get_kiosk_reload_fields():
            for config in self.filtered(lambda c: c.self_ordering_mode == 'kiosk' and c.has_active_session):
                config._notify_self_order('CONFIG_UPDATED', {'write_date': config.write_date})
        return res

    @api.model
    def _get_kiosk_reload_fields(self):
        return {
            'self_ordering_mode', 'self_ordering_service_mode', 'self_ordering_pay_after',
            'self_ordering_default_language_id', 'self_ordering_available_language_ids',
            'self_ordering_image_home_ids', 'self_ordering_image_background_ids',
            'self_ordering_image_brand', 'self_ordering_image_brand_name',
            'limit_categories', 'iface_available_categ_ids', 'payment_method_ids',
            'use_presets', 'available_preset_ids', 'default_preset_id',
            'use_pricelist', 'pricelist_id', 'available_pricelist_ids', 'iface_tax_included',
        }

    def _get_paid_orders_config_domain(self):
        kiosk_domain = Domain('config_id.self_ordering_mode', '=', 'kiosk') & Domain('config_id.company_id', '=', self.company_id.id)
        return super()._get_paid_orders_config_domain() | kiosk_domain

    def _ensure_public_attachments(self):
        attachments = self.self_ordering_image_background_ids | self.self_ordering_image_home_ids
        attachments = attachments.filtered(lambda a: not a.public)
        if attachments:
            attachments.sudo().write({"public": True})

    def _compute_selection_pay_after(self):
        selection_each_label = _("Each Order")
        if not release.version_info[-1]:
            selection_each_label = f"{selection_each_label} {_('(require Odoo Enterprise)')}"
        return [("meal", _("Meal")), ("each", selection_each_label)]

    @api.constrains('self_ordering_default_user_id')
    def _check_default_user(self):
        for record in self:
            if (
                record.self_ordering_mode != 'nothing' and (
                not record.self_ordering_default_user_id or (
                record.self_ordering_default_user_id
                and not record.self_ordering_default_user_id.sudo().has_group("point_of_sale.group_pos_user")
                and not record.self_ordering_default_user_id.sudo().has_group("point_of_sale.group_pos_manager")))
            ):
                raise UserError(_("The Self-Order default user must be a POS user"))

    def _get_qr_code_data(self):
        self.ensure_one()

        table_qr_code = []
        if self.self_ordering_mode == 'mobile' and self.module_pos_restaurant and self.self_ordering_service_mode == 'table':
            table_qr_code.extend([{
                    'name': floor.name,
                    'type': 'table',
                    'tables': [
                        {
                            'identifier': table.identifier,
                            'id': table.id,
                            'name': table.table_number,
                            'url': self._get_self_order_url(table.id),
                        }
                        for table in floor.table_ids.filtered("active")
                    ]
                }
                for floor in self.floor_ids]
            )
        else:
            # Here we use "range" to determine the number of QR codes to generate from
            # this list, which will then be inserted into a PDF.
            table_qr_code.extend([{
                'name': _('Generic'),
                'type': 'default',
                'tables': [{
                    'id': i,
                    'url': self._get_self_order_url(),
                } for i in range(0, 6)]
            }])

        return table_qr_code

    def _get_self_order_route(self, table_id: int | None = None, order=None) -> str:
        self.ensure_one()
        base_route = f"/pos-self/{self.id}"

        if self.self_ordering_mode == 'consultation':
            return base_route

        extra_params = ""
        if self.self_ordering_mode == 'mobile':
            if order:
                extra_params += f"&order_identifier={order.access_token}"
            if table_id:
                table = self.env["restaurant.table"].search([("active", "=", True), ("id", "=", table_id)], limit=1)
                if table:
                    extra_params += f"&table_identifier={table.identifier}"

        return f"{base_route}?access_token={self.public_access_token}{extra_params}"

    def _get_self_order_url(self, table_id: int | None = None) -> str:
        self.ensure_one()
        long_url = self.get_base_url() + self._get_self_order_route(table_id=table_id)
        return self.env['link.tracker'].search_or_create([{
            'url': long_url,
            'title': f"Self Order {self.name}" if not table_id else f"Self Order {self.name} - Table id {table_id}",
        }]).short_url

    def get_dynamic_qr_url(self, order_id: int) -> str:
        self.ensure_one()
        order = self.env['pos.order'].browse(order_id)
        if (
            self.self_ordering_mode != 'mobile'
            or self.self_ordering_service_mode != 'dynamic_qr'
            or self.self_ordering_pay_after != 'meal'
            or not order.exists()
            or order.config_id != self
            or order.state != 'draft'
            or not order.table_id
            or (order.preset_id and order.preset_id.service_at != 'table')
        ):
            return False
        order._ensure_access_token()
        return self.get_base_url() + self._get_self_order_route(order=order)

    def preview_self_order_app(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_url",
            "url": self._get_self_order_route(),
            "target": "new",
        }

    def _load_self_data_models(self):
        return ['pos.session', 'pos.preset', 'resource.calendar.attendance', 'pos.order', 'pos.order.line', 'pos.payment', 'pos.payment.method', 'res.partner',
            'pos.printer', 'pos.category', 'product.template', 'product.product', 'product.combo', 'product.combo.item', 'res.company', 'account.tax',
            'account.tax.group', 'res.country', 'product.category', 'product.pricelist', 'product.pricelist.item', 'res.currency', 'account.fiscal.position',
            'res.lang', 'product.attribute', 'product.attribute.custom.value', 'product.template.attribute.line', 'product.template.attribute.value', 'product.tag',
            'decimal.precision', 'uom.uom', 'pos_self_order.custom_link', 'restaurant.floor', 'restaurant.table', 'account.cash.rounding',
            'res.country', 'res.country.state', 'mail.template', 'pos.snooze', 'pos.prep.order', 'pos.prep.line', 'ir.ui.view']

    @api.model
    def _load_pos_self_data_domain(self, data):
        return [('id', '=', data['pos.config'].id)]

    @api.model
    def _load_pos_self_data_read(self, records, config):
        read_records = super()._load_pos_self_data_read(records, config)
        if not read_records:
            return read_records
        record = read_records[0]
        record['_self_ordering_image_home_ids'] = config.self_ordering_image_home_ids.read(['mimetype'])
        record['_self_ordering_image_background_ids'] = config.self_ordering_image_background_ids.ids
        record['_self_order_pos'] = True
        record['_default_user_lang'] = config.self_ordering_default_user_id.lang
        google_places_api_key = self.env['ir.config_parameter'].sudo().get_str('google_address_autocomplete.google_places_api_key')
        record['_has_google_places_api_key'] = bool(google_places_api_key)
        record['_base_url'] = config.get_base_url()
        return read_records

    def load_self_data(self):
        metadata = self._load_self_metadata()
        return self._read_pos_self_data_from_metadata(metadata, self)

    def _load_self_metadata(self):
        models = self._load_self_data_models()
        records = {}
        fields = self._load_pos_self_data_fields(self)
        domain = [('id', '=', self.id)]
        records['pos.config'] = {
            'domain': domain,
            'fields': fields,
            'records': self.search(domain, limit=1),
            'relations': self._load_data_relations(fields),
        }
        for model in models:
            try:
                self.env[model]._load_pos_self_metadata(records, {})
            except AccessError:
                records[model] = {
                    **self.env[model]._load_pos_self_data_domain_and_relations(records),
                    'records': self.env[model],
                }
        return records

    def _compute_self_ordering_url(self):
        for record in self:
            record.self_ordering_url = record.get_base_url() + record._get_self_order_route()

    def _can_use_cash_payment_method(self, cash_method):
        self.ensure_one()
        return (
                    not cash_method.payment_provider and
                    (
                        self.self_ordering_mode == 'kiosk' or
                        not cash_method.config_ids.filtered(lambda config: config != self and config.self_ordering_mode != 'kiosk')
                    )
                ) or \
            super()._can_use_cash_payment_method(cash_method)

    def close_ui(self):
        if self.self_ordering_mode == "kiosk":
            return self.action_close_kiosk_session()
        return super().close_ui()

    def action_close_kiosk_session(self):
        if self.current_session_id and self.current_session_id.order_ids:
            self.current_session_id.order_ids.filtered(lambda o: o.state == 'draft').unlink()

        self._notify_self_order('STATUS', {'status': 'closed'})
        return self.current_session_id.close_session_from_ui()

    def _compute_status(self):
        for record in self:
            record.status = 'active' if record.current_session_id else 'inactive'

    def action_open_wizard(self):
        self.ensure_one()

        if not self.current_session_id:
            res = self._check_before_creating_new_session()
            if res:
                return res
            session = self.env['pos.session'].create({'user_id': self.env.uid, 'config_id': self.id})
            session.set_opening_control(0, "")
            self._notify_self_order('STATUS', {'status': 'open'})

        return {
            'type': 'ir.actions.act_url',
            'name': _('Self Order'),
            'target': 'new',
            'url': self.get_kiosk_url(),
        }

    def get_kiosk_url(self):
        return self.self_ordering_url

    def has_valid_self_payment_method(self):
        """ Checks if the POS config has a valid payment method (terminal or online). """
        self.ensure_one()
        domain = self.payment_method_ids._load_pos_self_data_domain({'pos.config': self})
        return bool(self.payment_method_ids.filtered_domain(domain))

    @api.model
    def load_onboarding_kiosk_scenario(self):
        if not bool(self.env.company.chart_template):
            return

        journal, payment_methods_ids = self._create_journal_and_payment_methods()
        restaurant_categories = self.get_record_by_ref([
            'pos_restaurant.food',
            'pos_restaurant.drinks',
        ])
        not_cash_payment_methods_ids = self.env['pos.payment.method'].search([
            ('type', '!=', 'cash'),
            ('id', 'in', payment_methods_ids),
        ]).ids
        config = self.env['pos.config'].create({
            'name': _('Kiosk'),
            'company_id': self.env.company.id,
            'journal_id': journal.id,
            'payment_method_ids': not_cash_payment_methods_ids,
            'limit_categories': True,
            'iface_available_categ_ids': restaurant_categories,
            'module_pos_restaurant': True,
        })
        config.write({
            'self_ordering_mode': 'kiosk',
            'self_ordering_pay_after': 'each',
        })

    def _load_restaurant_demo_data(self, with_demo_data=True):
        self.ensure_one()
        super()._load_restaurant_demo_data(with_demo_data)
        if with_demo_data:
            self.self_ordering_mode = 'mobile'

    def _generate_single_qr_code__(self, url):  # noqa: PLW3201
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_L,
            box_size=10,
            border=4,
        )
        qr.add_data(url)
        qr.make(fit=True)
        return {
            'png': qr.make_image(fill_color="black", back_color="transparent"),
            'svg': qr.make_image(fill_color="black", back_color="transparent", image_factory=qrcode.image.svg.SvgImage),
        }

    def get_pos_qr_order_data(self):
        url_form = "https://www.odoo.com/app/point-of-sale-restaurant-qr-code"
        table_data = []
        if self.self_ordering_mode not in ['mobile', 'consultation']:
            return {
                'success': False,
                'error': 'INVALID_SELF_ORDERING_MODE',
            }

        table_ids = None
        if self.module_pos_restaurant:
            table_ids = self.floor_ids.table_ids

        if table_ids and self.self_ordering_mode == 'mobile':
            for table in table_ids:
                url = self._get_self_order_url(table_id=table.id)
                table_data.append({
                    'url': url,
                    'name': f"{table.floor_id.name} - {table.table_number}",
                })
        else:
            url = self._get_self_order_url()
            table_data.append({
                'url': url,
                'name': "generic",
            })

        zip_buffer = BytesIO()
        with zipfile.ZipFile(zip_buffer, "w", 0) as zip_file:
            for index, qr_data in enumerate(table_data, start=1):
                images = self._generate_single_qr_code__(unquote(qr_data['url']))
                with zip_file.open(f"{qr_data['name']} ({index}).png", "w") as buf:
                    images['png'].save(buf, format="PNG")
                with zip_file.open(f"{qr_data['name']} ({index}).svg", "w") as buf:
                    buf.write(images['svg'].to_string())
        zip_buffer.seek(0)

        return {
            'success': True,
            'table_data': table_data,
            'self_ordering_mode': self.self_ordering_mode,
            'db_name': self.env.cr.dbname,
            'redirect_url': url_form,
            'zip_archive': base64.b64encode(zip_buffer.read()).decode('utf-8'),
        }

    def notify_session_state_changed(self):
        self.ensure_one()
        if self.self_ordering_mode == 'mobile':
            self._notify_self_order("SESSION_STATE_CHANGED", {})
