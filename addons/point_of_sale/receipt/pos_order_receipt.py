# Part of Odoo. See LICENSE file for full copyright and licensing details.
import base64
import io
import json
import logging
import math
from io import BytesIO

import qrcode
from markupsafe import Markup
from PIL import Image

from odoo import _, api, fields, models, modules
from odoo.tools.image import image_data_uri
from odoo.tools.misc import format_datetime, format_time

_logger = logging.getLogger(__name__)

DOCTYPE = Markup('<!DOCTYPE html>\n')
PAPER_SIZE_STYLES = {
    '58': {'width': 360, 'font_size': 22},
    '80': {'width': 512, 'font_size': 22},
    'tm_u22_76': {'width': 200, 'font_size': 12},
    'tm_u22_70': {'width': 180, 'font_size': 12},
    'tm_u22_58': {'width': 150, 'font_size': 12},
    'tm_u33_76': {'width': 400, 'font_size': 22},
    'tm_u33_70': {'width': 380, 'font_size': 22},
    'tm_p60_60': {'width': 375, 'font_size': 22},
    'tm_l100_40': {'width': 240, 'font_size': 14},
}
LINE_HEIGHT_RATIO = 1.4
TEMPLATE_FONT_SIZE = 22
TEXT_CLASS_RATIOS = {
    'text-small': 0.8,
    'text-normal': 1.0,
    'text-large': 1.4,
    'text-huge': 2.0,
    'text-insane': 2.3,
}


def _get_str_notes(note):
    """
    Mirror method of the JS computeChanges in epson_printer.js
    """
    if not note:
        return ""
    if isinstance(note, list):
        return ", ".join(n if isinstance(n, str) else n.get('text', '') for n in note)
    if isinstance(note, str):
        try:
            parsed = json.loads(note)
            if isinstance(parsed, list):
                return ", ".join(n if isinstance(n, str) else n.get('text', '') for n in parsed)
        except (json.JSONDecodeError, ValueError):
            pass
        return note
    return ""


class PosOrderReceipt(models.AbstractModel):
    _name = 'pos.order.receipt'
    _description = 'Point of Sale Order Receipt Generator'

    def _order_receipt_tz(self):
        """Receipts must use the shop timezone, since the rendering user (self ordering user, public user, OdooBot, ...) can be in a different tz"""
        self.ensure_one()
        return self.company_id.sudo().tz or self.env.context.get('tz') or self.env.user.tz or 'UTC'

    def _order_receipt_preset_datetime(self):
        """Mirror of the JS presetDateTime getter: show only the hour if pickup is same day as order."""
        self.ensure_one()
        if not self.preset_time:
            return False

        receipt_tz = self._order_receipt_tz()
        in_shop_tz = self.with_context(tz=receipt_tz)
        preset_day = fields.Datetime.context_timestamp(in_shop_tz, self.preset_time).date()
        order_day = fields.Datetime.context_timestamp(in_shop_tz, self.date_order).date() if self.date_order else False
        if preset_day == order_day:
            return format_time(self.env, self.preset_time, tz=receipt_tz, time_format='short')
        return format_datetime(self.env, self.preset_time, tz=receipt_tz)

    @api.model
    def _order_receipt_format_currency(self, amount, currency=None):
        if currency:
            return currency.format(amount).replace('\xa0', ' ')  # Wkhtmltoimage does not support non-breaking spaces
        return self.currency_id.format(amount).replace('\xa0', ' ')  # Wkhtmltoimage does not support non-breaking spaces

    def get_receipt_url(self, download=False):
        self.ensure_one()
        url = f'/pos/receipt/{self.id}'
        return f'{url}?download=1' if download else url

    def _get_common_record_data(self):
        company_fields = self.env['res.company']._load_pos_data_fields(self.config_id)
        partner_fields = self.env['res.partner']._load_pos_data_fields(self.config_id)
        preset_fields = self.env['pos.preset']._load_pos_data_fields(self.config_id)
        order_fields = self.env['pos.order']._load_pos_data_fields(self.config_id)
        config_fields = self.env['pos.config']._load_pos_data_fields(self.config_id)
        order_data = self.read(order_fields, load=False)[0]
        foreign_currency = self.payment_ids and self.payment_ids[0].foreign_currency_id
        order_data['amount_return'] = (
            self._order_receipt_format_currency(self.amount_return)
            if self.amount_return else False
        )
        order_data['amount_return_currency'] = (
            self._order_receipt_format_currency(self.amount_return * foreign_currency.rate, foreign_currency)
            if self.amount_return and foreign_currency else False
        )
        return {
            'order': order_data,
            'config': self.config_id.read(config_fields, load=False)[0],
            'company': self.company_id.read(company_fields, load=False)[0],
            'partner': self.partner_id.read(partner_fields, load=False)[0] if self.partner_id else False,
            'preset': self.preset_id.read(preset_fields, load=False)[0] if self.preset_id else False,
        }

    def _get_common_extra_data(self):
        company = self.company_id
        receipt_tz = self._order_receipt_tz()
        return {
            'vat_label': company.country_id.vat_label or _("Tax ID"),
            'preset_datetime': format_datetime(self.env, self.preset_time, tz=receipt_tz) if self.preset_time else False,
            'partner_vat_label': self.partner_id.country_id.vat_label if self.partner_id.country_id else _("Tax ID"),
            'self_invoicing_url': f"{self.env.company.get_base_url()}/pos/ticket",
            'prices': self._order_receipt_generate_taxe_data(),
            'cashier_name': self._order_receipt_generate_cashier_name(),
            'company_state_name': company.state_id.name if company.state_id else False,
            'company_country_name': company.country_id.name if company.country_id else False,
            'formated_date_order': format_datetime(self.env, self.date_order, tz=receipt_tz),
        }

    def _order_receipt_generate_taxe_data(self):
        sign = -1 if self.is_refund_or_negative() else 1
        tax_totals = self._get_order_tax_totals()  # Use account helpers to compute tax totals
        discount_amount = sum(line._get_discount_amount() for line in self.lines.filtered(lambda line: line.discount > 0))
        rounding = tax_totals.get('cash_rounding_base_amount_currency', 0)

        return {
            'same_tax_base': tax_totals['same_tax_base'],
            'discount_amount': self._order_receipt_format_currency(-abs(discount_amount)) if discount_amount else False,
            'rounding_amount': self._order_receipt_format_currency(sign * rounding) if rounding else False,
            'tax_amount': self._order_receipt_format_currency(sign * tax_totals['tax_amount_currency']),
            'total_amount': self._order_receipt_format_currency(sign * tax_totals['total_amount_currency']),
            'subtotal_amount': self._order_receipt_format_currency(sign * tax_totals['base_amount_currency']),
            'taxes': [{
                'name': tax['group_name'],
                'label': tax['group_label'],
                'amount': self._order_receipt_format_currency(sign * tax['tax_amount']),
                'amount_base': self._order_receipt_format_currency(sign * tax['base_amount_currency']),
            } for tax in tax_totals['subtotals'][0]['tax_groups']] if len(tax_totals['subtotals']) > 0 else [],
        }

    def _order_receipt_generate_payment_data(self):
        payment_fields = self.env['pos.payment']._load_pos_data_fields(self.config_id)

        payments = []
        for line in self.payment_ids.filtered(lambda p: not p.is_change):
            data = line.read(payment_fields, load=False)[0]
            data['payment_method_data'] = {'name': line.payment_method_id.name}
            currency = line.foreign_currency_id or self.currency_id
            data['amount'] = self._order_receipt_format_currency(data['amount_currency'] or data['amount'], currency)
            payments.append(data)

        return payments

    def _order_receipt_generate_change_amount(self):
        change_line = self.payment_ids.filtered('is_change')[:1]
        if not change_line:
            return False
        if change_line.foreign_currency_id:
            return self._order_receipt_format_currency(abs(change_line.amount_currency), change_line.foreign_currency_id)
        return self._order_receipt_format_currency(abs(change_line.amount))

    def _order_receipt_generate_combo_line_strings(self, combo_parent):
        return [
            f"{child.qty:g} {child.full_product_name}"
            + (self.env._("(Note: %s)", child.customer_note) if child.customer_note else "")
            for child in combo_parent.combo_line_ids
        ]

    def _order_receipt_generate_line_data(self):
        lines_fields = self.env['pos.order.line']._load_pos_data_fields(self.config_id)
        product_fields = self.env['product.product']._load_pos_data_fields(self.config_id)
        products = self.lines.product_id.with_context(display_default_code=False).read(product_fields, load=False)
        product_by_id = {product['id']: product for product in products}

        preset_id = self.preset_id
        service_fee_product = preset_id.service_fee_product_id if preset_id else None

        show_unit_price = self.config_id.company_id.country_code in self._get_countries_to_display_unit_price()

        lines = []
        for line in self._get_receipt_lines():
            data = line.read(lines_fields, load=False)[0]
            display_price_incl = line.order_id.config_id.iface_tax_included == 'total'

            data['qty'] = int(line.qty) if float(line.qty).is_integer() else line.qty
            data['product_data'] = {**product_by_id[data['product_id']]}
            data['product_data']['display_name'] = (
                line.full_product_name
                if line.extra_tax_data and line.extra_tax_data.get('discount_value')
                else line.product_id.name
            )
            data['product_uom_name'] = line.product_id.uom_id.name
            data['tax_group_labels'] = ' '.join(dict.fromkeys(
                label for label in line.tax_ids_after_fiscal_position.tax_group_id.mapped('pos_receipt_label') if label
            ))
            field = 'price_subtotal_incl' if display_price_incl else 'price_subtotal'
            display_price = sum((line | line.combo_line_ids).mapped(field))
            data['price_subtotal_incl'] = self._order_receipt_format_currency(display_price)
            data['no_discount_price'] = self._order_receipt_format_currency(line._get_price_no_discount(self.config_id))
            data['child_combo_lines'] = self._order_receipt_generate_combo_line_strings(line)
            data['attribute_value_ids'] = line._get_attribute_value_names()

            # Compute line unit price
            if line.combo_line_ids and line.qty:
                line_unit_price = display_price / abs(line.qty)
            else:
                line_unit_price = line._compute_amount_line_all(1)[field]
            data['unit_price'] = self._order_receipt_format_currency(line_unit_price)

            # Compute product unit price
            taxes = line.tax_ids.compute_all(data['product_data']['lst_price'], line.order_id.currency_id, 1)
            product_unit_price = taxes['total_included'] if display_price_incl else taxes['total_excluded']
            data['product_unit_price'] = self._order_receipt_format_currency(product_unit_price)

            if service_fee_product and line.product_id.id == service_fee_product.id:
                is_percent = preset_id.service_fee_type == 'percent'
                # `based on` says which total the percentage is taken from: it has
                # nothing to qualify on a flat amount.
                description = ''
                if is_percent:
                    description = _(" (before discount)") if preset_id.service_fee_based_on == 'pre_discount' else _(" (after discount)")
                data['is_service_fee_line'] = True
                data['service_fee_display_info'] = {
                    'amount': (is_percent and f"{preset_id.service_fee_amount * 100}%") or self._order_receipt_format_currency(line.price_subtotal_incl),
                    'description': description,
                }
            else:
                data['is_service_fee_line'] = False
            data['show_unit_price'] = line.qty not in [1, -1] or show_unit_price
            lines.append(data)

        return lines

    def _get_countries_to_display_unit_price(self):
        # Override this method to include additional country codes where the unit price should be displayed on the receipt.
        return ('SA', 'PE', 'VN', 'TW', 'BR', 'PL', 'AR')

    def _order_receipt_display_combo_lines(self):
        # Override this method to print each combo item on its own line, as a fiscal item of its own
        return False

    def _order_receipt_generate_qr_code(self, qrcode_url):
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_L,
            box_size=4,
            border=0,
        )
        qr.add_data(qrcode_url)
        qr.make(fit=True)

        img = qr.make_image(fill_color="black", back_color="transparent")

        # Convert to base64
        buffer = BytesIO()
        img.save(buffer, format="PNG")
        return image_data_uri(buffer.getvalue())

    def _order_receipt_generate_cashier_name(self):
        return self.user_id.name.split(' ')[0] if self.user_id else ''

    # Used to override inside `pos_loyalty` and `pos_deposit`
    def _is_item_count_excluded_line(self, line):
        return bool(line.combo_line_ids)

    def _get_total_item_count(self):
        total = sum(
            line.qty if line.product_id.uom_id.is_pos_groupable else 1
            for line in self.lines
            if not self._is_item_count_excluded_line(line)
        )
        return int(total) if total.is_integer() else total

    def get_portal_invoice_url(self):
        self.ensure_one()
        return f"{self.env.company.get_base_url()}/pos/ticket?order_uuid={self.uuid}&oscan_order=true"

    def order_receipt_generate_data(self, basic_receipt=False):
        self.ensure_one()

        use_qr_code = self.company_id.point_of_sale_ticket_portal_url_display_mode != 'url' and self.state != 'draft'
        config_logo = image_data_uri(self.config_id.logo) if self.config_id.logo else False
        qr_code_value = self.get_portal_invoice_url()
        use_order_qr_code = self.config_id.iface_printbill and self.state == 'draft'
        order_qr_code_value = f"{self.env.company.get_base_url()}/?order_uuid={self.uuid}&oscan_order=true"
        tip_percentage = [self.config_id.tip_percentage_1, self.config_id.tip_percentage_2, self.config_id.tip_percentage_3] if self.config_id.set_tip_after_payment and self.amount_total > 0 else False

        return {
            **self._get_common_record_data(),
            'lines': self._order_receipt_generate_line_data(),
            'payments': self._order_receipt_generate_payment_data(),
            'image': {
                'logo': config_logo,
                'invoice_qr_code': self._order_receipt_generate_qr_code(qr_code_value) if use_qr_code else False,
                'order_qr_code': self._order_receipt_generate_qr_code(order_qr_code_value) if use_order_qr_code else False,
            },
            'conditions': {
                'basic_receipt': basic_receipt,
                'display_vat': self.company_id.country_id.id in self.env.ref("base.europe").country_ids.ids,
                'display_qr_code': use_qr_code,
                'display_url': self.company_id.point_of_sale_ticket_portal_url_display_mode != 'qr_code',
                'use_self_invoicing': self.company_id.point_of_sale_use_ticket_qr_code,
                'module_pos_restaurant': self.config_id.module_pos_restaurant,
                'display_combo_lines': self._order_receipt_display_combo_lines(),
            },
            'extra_data': {
                **self._get_common_extra_data(),
                'tips_configuration': [
                    [f"{p}%", self._order_receipt_format_currency(self.amount_total * (p / 100))]
                    for p in tip_percentage
                ] if tip_percentage else False,
                'total_item_count': self._get_total_item_count(),
                'change_amount': self._order_receipt_generate_change_amount(),
            },
        }

    def order_receipt_generate_html(self, basic_receipt=False, printer_style=False):
        last_order = self.env['pos.order'].search([], order='id desc', limit=1)
        report_name = 'point_of_sale.pos_order_receipt'
        html = last_order.env['ir.qweb']._render(report_name, values=self.order_receipt_generate_data(basic_receipt))
        if printer_style:
            html = html.replace(Markup('</head>'), printer_style + Markup('</head>'))
        return DOCTYPE + html

    def order_receipt_generate_image(self, basic_receipt=False, width=500, height=0, printer_style=False):
        content = self.order_receipt_generate_html(basic_receipt, printer_style)
        return self.env['ir.actions.report']._run_image_engine(
            'wkhtmltopdf',
            [content],
            width,
            height,
        )[0]

    def _order_receipt_paper_style(self, paper_size):
        return PAPER_SIZE_STYLES.get(paper_size) or PAPER_SIZE_STYLES['80']

    def _order_receipt_paper_style_css(self, paper_size):
        """Mirror method of the JS setIframeSizeFromPrinter in pos_ticket_printer_service.js
        Return the style making the receipt fit the given paper size.

        The receipt template is designed for 80mm paper, smaller printers need
        their own width and font sizes.
        """
        style = self._order_receipt_paper_style(paper_size)
        font_size = style['font_size']
        rules = [f"#pos-receipt {{ width: {style['width']}px !important; font-size: {font_size}px !important; }}"]
        if font_size != TEMPLATE_FONT_SIZE:
            for text_class, ratio in TEXT_CLASS_RATIOS.items():
                size = font_size * ratio
                rules.append(
                    f"#pos-receipt .{text_class} {{ font-size: {size}px !important; "
                    f"line-height: {size * LINE_HEIGHT_RATIO}px !important; }}"
                )
        return Markup("<style>%s</style>") % "\n".join(rules)

    def _order_receipt_generate_paper_image(self, paper_size='80'):
        """Render this receipt as an image fitting the given paper size."""
        return self.order_receipt_generate_image(
            width=self._order_receipt_paper_style(paper_size)['width'],
            printer_style=self._order_receipt_paper_style_css(paper_size),
        )

    def _order_receipt_generate_for_format(self, receipt_format, paper_size='80'):
        """Render this receipt in the format a printer expects.

        See ``_get_backend_receipt_format`` on ``pos.printer`` for the formats.
        """
        self.ensure_one()
        if receipt_format == 'image':
            return self._order_receipt_generate_base64_image(paper_size)
        return self._order_receipt_generate_epos(paper_size)

    def _order_receipt_generate_epos(self, paper_size='80'):
        """Render this receipt as an ePOS document, ready to be sent to an Epson printer."""
        self.ensure_one()
        image = self._order_receipt_generate_paper_image(paper_size)
        if not image and not modules.module.current_test:
            _logger.warning("Could not render the receipt image of order %s.", self.id)
            return False
        return self._image_to_epos_raster_xml(image)

    def _order_receipt_generate_base64_image(self, paper_size='80'):
        """Render this receipt as a base64 image, ready to be sent to an IoT box."""
        self.ensure_one()
        image = self._order_receipt_generate_paper_image(paper_size)
        if not image:
            # Wkhtmltoimage doesn't work in tests, see _run_wkhtmltoimage in ir.actions.report
            if not modules.module.current_test:
                _logger.warning("Could not render the receipt image of order %s.", self.id)
                return False
            image = b'test receipt'
        return base64.b64encode(image).decode()

    # Order changes receipt generation
    def _generate_preparation_changes_by_printer(self):
        changes = {}
        for printer in self.config_id.preparation_printer_ids:
            categ_set = set(printer.product_categories_ids.ids)
            data = self._generate_preparation_change_for_categories(categ_set)
            changes[printer] = self._generate_preparation_receipt_data(data, printer.is_split_per_product)
        return changes

    def _generate_preparation_change_for_categories(self, prep_categ_ids):
        reprint = self.env.context.get('reprint_preparation_receipt')
        changes = {
            "category_count": {},
            "added_quantity": [],
            "removed_quantity": [],
            "note_update": [],
        }

        def _key_maker(prep_line):
            object_key = {
                "product_id": prep_line.product_id.id,
                "combo_parent_id": prep_line.combo_parent_id.id or None,
                "combo_line_ids": sorted(prep_line.combo_line_ids.ids),
                "attribute_value_ids": sorted(prep_line.attribute_value_ids.ids),
            }
            return json.dumps(object_key, sort_keys=True)

        def has_preparation_category(categories):
            product_categ_ids = categories._get_parents().ids
            return any(cat_id in prep_categ_ids for cat_id in product_categ_ids)

        for orderline in self.lines:
            child_categs = orderline.combo_line_ids.product_id.pos_categ_ids
            parent_categs = orderline.product_id.pos_categ_ids
            parent_match = has_preparation_category(parent_categs)
            child_match = has_preparation_category(child_categs)
            has_prepa_category = child_match or parent_match

            if not has_prepa_category:
                continue

            quantity = orderline.prep_line_ids.quantity - orderline.prep_line_ids.cancelled
            if reprint:
                quantity = 0

            quantity_diff = orderline.qty - quantity

            if quantity_diff != 0:
                key = "added_quantity" if quantity_diff > 0 else "removed_quantity"
                data = self._generate_preparation_output_data(orderline, quantity_diff)
                changes[key].append(data)

            elif orderline.note or orderline.customer_note:
                data = self._generate_preparation_output_data(orderline, orderline.qty)
                changes["note_update"].append(data)

        # Detect orderlines deleted from the order since last sent to preparation tools.
        prep_order_lines = self.prep_order_ids.prep_line_ids
        orphan_prep_lines = prep_order_lines.filtered_domain([
            ("pos_order_line_id", "=", False),
        ])

        removed_by_key = {}
        for prep_line in orphan_prep_lines:
            key = _key_maker(prep_line)
            if key not in removed_by_key:
                removed_by_key[key] = {"quantity": 0, "prep_line": prep_line}
            removed_by_key[key]["quantity"] += prep_line.quantity - prep_line.cancelled

        for entry in removed_by_key.values():
            quantity = entry["quantity"]
            prep_line = entry["prep_line"]
            if quantity <= 0:
                continue
            line_data = self._generate_preparation_output_data(prep_line.pos_order_line_id, -quantity)
            changes["removed_quantity"].append(line_data)

        if self.general_customer_note and (reprint or self.general_customer_note != self.last_general_customer_note):
            changes["general_customer_note"] = self.general_customer_note

        if self.internal_note and (reprint or self.internal_note != self.last_internal_note):
            changes["internal_note"] = self.internal_note

        return changes

    def _prepare_preparation_grouped_data(self, changes):
        data_changes = changes.get("data") or []
        if data_changes and any(c.get("group") for c in data_changes):
            combo_parents = {c["uuid"]: c for c in data_changes if c.get("combo_line_ids")}
            child_parent_uuids = {
                c["combo_parent_uuid"]
                for c in data_changes
                if c.get("combo_parent_uuid")
            }

            grouped_data = {}
            for c in data_changes:
                if c.get("combo_line_ids") and c.get("uuid") in child_parent_uuids:
                    continue
                group = c.get("group") or {}
                name = group.get("name", "")
                index = group.get("index", float("inf"))
                if name not in grouped_data:
                    grouped_data[name] = {"name": name, "index": index, "data": []}
                grouped_data[name]["data"].append(c)

            for group in grouped_data.values():
                seen_parents = set()
                new_data = []
                for line in group["data"]:
                    parent_uuid = line.get("combo_parent_uuid")
                    if parent_uuid and parent_uuid not in seen_parents and parent_uuid in combo_parents:
                        seen_parents.add(parent_uuid)
                        new_data.append(dict(combo_parents[parent_uuid]))
                    new_data.append(line)
                group["data"] = new_data

            changes["groupedData"] = sorted(
                grouped_data.values(), key=lambda g: g["index"]
            )
        return changes

    def _split_receipts_per_product(self, receipts_data):
        result = []
        for receipt in receipts_data:
            data = receipt.get("data") or []
            if not data:
                result.append(receipt)
                continue

            children_by_parent_uuid = {}
            for line in data:
                parent_uuid = line.get("combo_parent_uuid")
                if not parent_uuid:
                    continue
                children_by_parent_uuid.setdefault(parent_uuid, []).append(line)

            items = []
            for line in data:
                if line.get("combo_parent_uuid"):
                    continue
                children = children_by_parent_uuid.get(line.get("uuid"), [])
                if children:
                    items.append([line] + children)
                else:
                    items.append([line])
            for item_lines in items:
                parent_line = item_lines[0]
                is_combo = len(item_lines) > 1
                qty = parent_line.get("quantity")
                if qty != int(qty) or not parent_line.get("uom_is_base_unit"):
                    split_receipt = {
                        **receipt,
                        "data": [{**line, "quantity": line["quantity"]} for line in item_lines],
                    }
                    self._prepare_preparation_grouped_data(split_receipt)
                    result.append(split_receipt)
                    continue
                parent_qty = int(qty)
                for _i in range(abs(parent_qty)):
                    ticket_lines = []
                    for line in item_lines:
                        line_qty = int(line["quantity"])
                        per_unit_qty = (line_qty / parent_qty) if is_combo and line.get("combo_parent_uuid") else 1
                        line_qty_per_unit = per_unit_qty if int(line["quantity"]) > 0 else -per_unit_qty
                        ticket_lines.append({**line, "quantity": line_qty_per_unit})
                    split_receipt = {
                        **receipt,
                        "data": ticket_lines,
                    }
                    self._prepare_preparation_grouped_data(split_receipt)
                    result.append(split_receipt)
        return result

    def _generate_preparation_receipt_data(self, order_change, is_split_per_product=False):
        is_empty_change = (
            not order_change["added_quantity"]
            and not order_change["removed_quantity"]
            and not order_change["note_update"]
            and not order_change.get("internal_note")
            and not order_change.get("general_customer_note")
        )

        if is_empty_change:
            return []

        receipts_data = []

        if order_change["added_quantity"]:
            receipts_data.append(
                self._prepare_preparation_grouped_data({
                    "title": _("NEW"),
                    "data": order_change["added_quantity"],
                }),
            )

        if order_change["removed_quantity"]:
            receipts_data.append(
                self._prepare_preparation_grouped_data({
                    "title": _("CANCELLED"),
                    "data": order_change["removed_quantity"],
                }),
            )

        if order_change["note_update"]:
            note_update_title = order_change.get("note_update_title")
            print_note_update_data = order_change.get("print_note_update_data", True)
            receipts_data.append(
                self._prepare_preparation_grouped_data({
                    "title": note_update_title or _("NOTE UPDATE"),
                    "data": order_change["note_update"] if print_note_update_data else [],
                }),
            )

        if not receipts_data and (order_change.get("internal_note") or order_change.get("general_customer_note")):
            receipts_data.append(
                self._prepare_preparation_grouped_data({"title": "", "data": []})
            )

        if is_split_per_product:
            receipts_data = self._split_receipts_per_product(receipts_data)

        receipts = []
        receipt_tz = self._order_receipt_tz()
        for change in receipts_data:
            receipts.append({
                **self._get_common_record_data(),
                "changes": change,
                "extra_data": {
                    **self._get_common_extra_data(),
                    'prefix': _("Order"),
                    'order_label': self.floating_order_name,
                    "reprint": False,
                    "time": format_datetime(self.env, fields.Datetime.now(), tz=receipt_tz, dt_format='HH:mm'),
                    "internal_note": _get_str_notes(order_change.get("internal_note")) or False,
                    "general_customer_note": _get_str_notes(order_change.get("general_customer_note")) or False,
                    "employee_name": self.user_id.name,  # PoS HR not needed, this will only be used by self order.
                    "preset_time": self._order_receipt_preset_datetime(),
                    "customer": self._get_preset_customer_info() if self.preset_id else False,
                },
                "conditions": {
                    "module_pos_restaurant": self.config_id.module_pos_restaurant,
                },
            })

        return receipts

    def _get_preset_customer_info(self):
        partner = self.partner_id
        info = {
            "email": self.email or False,
            "phone": self.mobile or False,
            "address": partner.contact_address_inline or False,
        }
        return info if any(info.values()) else False

    def _generate_preparation_output_data(self, line, quantity):
        product = line.product_id
        attributes = line.attribute_value_ids or self.env["product.template.attribute.value"]
        is_restaurant = self.config_id.module_pos_restaurant
        first_categ = product.pos_categ_ids[:1]

        group = False
        if is_restaurant and line.course_id:
            group = {"name": line.course_id.name, "index": line.course_id.index}
        elif self.config_id.iface_group_by_categ:
            group = self._get_line_category_group(line)

        return {
            "uuid": line.uuid,
            "basic_name": product.name if is_restaurant else product.display_name,
            "product_id": product.id,
            "attribute_value_names": attributes.mapped("name"),
            "quantity": int(quantity) if float(quantity).is_integer() else quantity,
            "note": _get_str_notes(line.note),
            "customer_note": _get_str_notes(line.customer_note),
            "pos_categ_id": first_categ.id,
            "pos_categ_sequence": first_categ.sequence,
            "group": group,
            "combo_line_ids": line.combo_line_ids.ids,
            "combo_parent_uuid": line.combo_parent_id.uuid,
            "uom_is_base_unit": line.product_id.uom_id.id == self.env.ref('uom.product_uom_unit').id
        }

    def _get_line_category_group(self, line):
        categs = line.product_id.pos_categ_ids
        if not categs and line.combo_parent_id:
            categs = line.combo_parent_id.product_id.pos_categ_ids
        if categs:
            best_categ = min(categs, key=lambda c: (c.sequence or 0, c.id))
            return {
                "name": best_categ.name,
                "index": best_categ.sequence or 0,
                "categ_id": best_categ.id,
            }
        return False

    def _get_receipt_lines(self):
        if not self.config_id.iface_group_by_categ:
            return self.lines
        service_fee_product_id = self.preset_id.service_fee_product_id.id if self.preset_id and self.preset_id.service_fee else False

        def get_line_sort_key(line):
            target = line.combo_parent_id or line
            group = self._get_line_category_group(target)
            if group:
                return (group["index"], group.get("categ_id", 0))
            if target.combo_line_ids:
                keys = []
                for child in target.combo_line_ids:
                    child_group = self._get_line_category_group(child)
                    if child_group:
                        keys.append((child_group["index"], child_group.get("categ_id", 0)))
                if keys:
                    return min(keys)
            return (float("inf"), float("inf"))

        return self.lines.sorted(key=lambda l: (
            l.product_id.id == service_fee_product_id,
            get_line_sort_key(l),
            l.id,
        ))

    # Preparation ticket generation
    def _order_change_receipts_generate_html(self):
        last_order = self.env['pos.order'].search([], order='id desc', limit=1)
        report_name = 'point_of_sale.pos_order_change_receipt'
        changes = self._generate_preparation_changes_by_printer()
        rendered = {}

        for printer, data in changes.items():
            rendered[printer] = [last_order.env['ir.qweb']._render(
                report_name,
                values=change,
            ) for change in data]

        return rendered

    def _order_change_receipt_generate_receipts(self):
        data = self._order_change_receipts_generate_html()
        receipts = {}
        for printer, htmls in data.items():
            images = self.env['ir.actions.report']._run_image_engine(
                'wkhtmltopdf',
                htmls,
                500,
                0,
            )
            rasterified = [self._image_to_epos_raster_xml(image) for image in images]
            receipts[printer] = rasterified
        return receipts

    def _canvas_to_raster(self, image_bytes):
        """
        Mirror method of the JS computeChanges in epson_printer.js
        """
        img = Image.open(io.BytesIO(image_bytes)).convert("RGBA")
        width, height = img.size
        pixels = img.load()

        # Width MUST be a multiple of 8 for Epson ePOS raster format
        padded_width = math.ceil(width / 8) * 8

        errors = [[0.0] * height for _ in range(width)]
        raster_data = []

        for y in range(height):
            row = []
            for x in range(width):
                r, g, b, _ = pixels[x, y]
                old_color = r * 0.299 + g * 0.587 + b * 0.114
                old_color += errors[x][y]
                old_color = min(255.0, max(0.0, old_color))

                if old_color < 128:
                    new_color = 0
                    row.append(1)
                else:
                    new_color = 255
                    row.append(0)

                error = old_color - new_color
                if error:
                    if x < width - 1:
                        errors[x + 1][y] += (7 / 16) * error
                    if x > 0 and y < height - 1:
                        errors[x - 1][y + 1] += (3 / 16) * error
                    if y < height - 1:
                        errors[x][y + 1] += (5 / 16) * error
                    if x < width - 1 and y < height - 1:
                        errors[x + 1][y + 1] += (1 / 16) * error

            # Pad row to multiple of 8 with white (0) pixels
            row += [0] * (padded_width - width)
            raster_data.extend(row)

        return "".join(map(str, raster_data)), padded_width, height

    def _image_to_epos_raster_xml(self, image_bytes: bytes):
        # Wkhtmltoimage doesn't works in tests see def _run_wkhtmltoimage in ir.actions.report
        if modules.module.current_test:
            raster_str = "10101010"
            actual_width = 100
            actual_height = 100
        else:
            raster_str, actual_width, actual_height = self._canvas_to_raster(image_bytes)

        # Pack 8 pixels per byte, mirroring JS encodeRaster()
        encoded = bytearray()
        for i in range(0, len(raster_str), 8):
            byte_str = raster_str[i:i + 8].ljust(8, '0')
            encoded.append(int(byte_str, 2))

        b64 = base64.b64encode(bytes(encoded)).decode('ascii')
        return (
            f'<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/">'
            f'<s:Body>'
            f'<epos-print xmlns="http://www.epson-pos.com/schemas/2011/03/epos-print">'
            f'<image width="{actual_width}" height="{actual_height}" align="center">{b64}</image>'
            f'<cut type="feed"/>'
            f'</epos-print>'
            f'</s:Body>'
            f'</s:Envelope>'
        )

    def _order_receipt_generate_raster(self, basic_receipt=False):
        image_bytes = self.order_receipt_generate_image(basic_receipt)
        return self._image_to_epos_raster_xml(image_bytes)
