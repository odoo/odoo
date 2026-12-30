# Part of Odoo. See LICENSE file for full copyright and licensing details.

from base64 import b32encode
from hashlib import sha256

from odoo import api, fields, models, _, Command
from odoo.exceptions import ValidationError


def format_epson_certified_domain(serial_number):
    """Epson printers can be configured to use a wildcard certificate,
    for a domain name derived from the printer serial number.

    :param serial_number: The printer serial number or an IP address.
    :return: The corresponding domain name, or the original IP address.
    """
    if "." in serial_number:
        # If the field is provided an epson serial number, convert it to a domain name
        # Note: serial numbers should not contain dots, as IPs or URLs would.
        return serial_number

    epson_domain = "omnilinkcert.epson.biz"

    sha256_hash = sha256(serial_number.encode()).digest()
    base32_text = b32encode(sha256_hash).decode().rstrip("=")
    return f"{base32_text.lower()}.{epson_domain}"


DEFAULT_PAPER_SIZE = '80'
DEFAULT_PRINTER_DPI = '203'

RECEIPT_WIDTHS = {
    '80': {'203': 576, '180': 512, '160': 448, '80': 224},
    '76': {'203': 504, '180': 448, '160': 400, '80': 200},
    '70': {'203': 480, '180': 400, '160': 376, '80': 176},
    '60': {'203': 432, '180': 376, '160': 336, '80': 168},
    '58': {'203': 384, '180': 360, '160': 296, '80': 144},
    '40': {'203': 280, '180': 248, '160': 216, '80': 104},
}


class PosPrinter(models.Model):
    _name = 'pos.printer'

    _description = 'Point of Sale Printer'
    _inherit = ['pos.load.mixin']

    name = fields.Char('Printer Name', required=True, default='Printer', help='An internal identification of the printer')
    printer_type = fields.Selection(
        string='Printer Type',
        default='epson_epos',
        selection=[
            ('epson_epos', 'ePoS'),
        ]
    )
    use_type = fields.Selection(selection=[
        ('preparation', "Preparation"),
        ('receipt', "Receipt"),
    ], string="Type", default="preparation")
    product_categories_ids = fields.Many2many('pos.category', 'printer_category_rel', 'printer_id', 'category_id', string='Printed Product Categories')
    receipt_pos_config_ids = fields.Many2many('pos.config', 'pos_config_receipt_printer_rel', 'printer_id', 'config_id')
    preparation_pos_config_ids = fields.Many2many('pos.config', 'pos_config_printer_rel', 'printer_id', 'config_id')
    pos_config_ids = fields.Many2many(
        'pos.config', string="Point of Sale",
        compute='_compute_pos_config_ids', inverse='_inverse_pos_config_ids',
    )
    printer_ip = fields.Char(
        string='Printer IP Address',
        help=(
            "Local IP address of an Epson receipt printer, or its serial number if the "
            "'Automatic Certificate Update' option is enabled in the printer settings. "
            "It can also be the IP address of a Zebra network printer."
        ),
    )
    use_lna = fields.Boolean(string="Use Local Network Access")
    use_cashdrawer = fields.Boolean(string='Link Cashdrawer', help="Automatically open the cashdrawer.")
    paper_size = fields.Selection(string="Paper Size", selection=[
        ('40', '40mm'),
        ('58', '58mm'),
        ('60', '60mm'),
        ('70', '70mm'),
        ('label', '70mm - label'),
        ('76', '76mm'),
        ('80', '80mm'),
    ], required=True, default=DEFAULT_PAPER_SIZE)
    printer_dpi = fields.Selection(string="Printer DPI", selection=[
        ('80', '80 dpi'),
        ('160', '160 dpi'),
        ('180', '180 dpi'),
        ('203', '203 dpi'),
    ], required=True, compute='_compute_printer_dpi', store=True, readonly=False, precompute=True,
        help="Print resolution, see the manual of the printer. "
             "If the right side of the receipt is cut off, choose a lower value.")
    receipt_width = fields.Integer(compute='_compute_receipt_style')
    receipt_font_size = fields.Integer(compute='_compute_receipt_style')
    timeout = fields.Integer(string="Connection Timeout (ms)", default=15000, help="Time in milliseconds before considering that the printer is not responding.")
    is_split_per_product = fields.Boolean(string='Split per product', help="Print one ticket for each product instead of one ticket grouping all products of the order.")

    @api.depends('paper_size')
    def _compute_printer_dpi(self):
        for printer in self:
            is_impact = printer.paper_size in ('70', '76')
            printer.printer_dpi = '80' if is_impact else DEFAULT_PRINTER_DPI

    @api.depends('paper_size', 'printer_dpi')
    def _compute_receipt_style(self):
        for printer in self:
            widths = RECEIPT_WIDTHS.get(printer.paper_size, RECEIPT_WIDTHS[DEFAULT_PAPER_SIZE])
            printer.receipt_width = widths.get(printer.printer_dpi, widths[DEFAULT_PRINTER_DPI])
            if printer.printer_dpi == '80':
                printer.receipt_font_size = 12
            elif printer.paper_size == '40':
                printer.receipt_font_size = 14
            else:
                printer.receipt_font_size = 22

    @api.depends('receipt_pos_config_ids', 'preparation_pos_config_ids')
    def _compute_pos_config_ids(self):
        for printer in self:
            printer.pos_config_ids = printer.receipt_pos_config_ids | printer.preparation_pos_config_ids

    def _inverse_pos_config_ids(self):
        """Store the linked POS configs in the relation matching the printer type."""
        for printer in self:
            if printer.use_type == 'receipt':
                printer.receipt_pos_config_ids = printer.pos_config_ids
                printer.preparation_pos_config_ids = [Command.clear()]
            else:
                printer.preparation_pos_config_ids = printer.pos_config_ids
                printer.receipt_pos_config_ids = [Command.clear()]

    def write(self, vals):
        res = super().write(vals)
        if 'use_type' in vals and 'pos_config_ids' not in vals:
            self._inverse_pos_config_ids()
        return res

    @api.onchange('use_type')
    def _onchange_use_type(self):
        """Disable use_cashdrawer when printer type is preparation"""
        for rec in self:
            if rec.use_type == "preparation" and rec.use_cashdrawer:
                rec.use_cashdrawer = False

    def _can_print_backend_receipt(self):
        self.ensure_one()
        return self.printer_type == 'epson_epos' and self.paper_size != 'label'

    def _get_backend_receipt_format(self):
        self.ensure_one()
        return 'epos'

    def _get_backend_print_data(self):
        self.ensure_one()
        printer_fields = ['name', 'printer_type', 'printer_ip', 'use_lna', 'paper_size', 'timeout']
        return self.read(printer_fields, load=False)[0]

    @api.model
    def _load_pos_data_domain(self, data):
        config = data['pos.config']
        return [('id', 'in', config.preparation_printer_ids.ids + config.receipt_printer_ids.ids)]

    @api.model
    def _load_pos_data_fields(self, config):
        return ['id', 'name', 'product_categories_ids', 'printer_type', 'use_type', 'use_lna', 'printer_ip', 'paper_size', 'receipt_width', 'receipt_font_size', 'use_cashdrawer', 'timeout', 'is_split_per_product']

    @api.constrains('printer_ip')
    def _constrains_printer_ip(self):
        for record in self:
            if record.printer_type == 'epson_epos' and not record.printer_ip:
                raise ValidationError(_("Printer IP Address cannot be empty."))

    @api.onchange("printer_ip")
    def _onchange_printer_ip(self):
        for rec in self:
            if rec.printer_ip:
                rec.printer_ip = format_epson_certified_domain(rec.printer_ip)
