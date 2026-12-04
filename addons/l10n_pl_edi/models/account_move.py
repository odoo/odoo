import base64
import contextlib
import logging
import os
import re
from xml.dom.minidom import parseString

from dateutil.relativedelta import relativedelta
from hashlib import sha256
from lxml import etree
from stdnum.pl.nip import compact
from decimal import Decimal

from odoo import Command, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare, float_is_zero, float_repr, format_date, mute_logger, OrderedSet

from odoo.addons.l10n_pl_edi.tools.ksef_api_service import KsefApiService

_logger = logging.getLogger(__name__)


class AccountMove(models.Model):
    _inherit = 'account.move'

    l10n_pl_edi_status = fields.Selection([
        ('sent', 'Sent (In Progress)'),
        ('accepted', 'Accepted'),
        ('rejected', 'Rejected'),
        ('fetch_ready', 'Fetch Ready'),
        ('fetched', 'Fetched'),
        ('fetch_failed', 'Fetch Failed'),
    ], string='KSeF Status', readonly=True, copy=False)
    l10n_pl_edi_ref = fields.Char(string='KSeF Reference Number', readonly=True, copy=False)
    l10n_pl_edi_register = fields.Boolean(related='company_id.l10n_pl_edi_register')
    l10n_pl_edi_header = fields.Html(
        help='User description of the current state, with hints to make the flow progress',
        readonly=True,
        copy=False,
    )
    l10n_pl_edi_number = fields.Char(string='KSeF Number', readonly=True, index=True, copy=False)
    l10n_pl_edi_session_id = fields.Char(string='KSeF Session Number used for sending', copy=False, readonly=True)
    l10n_pl_edi_attachment_file = fields.Binary(copy=False, attachment=True)
    l10n_pl_edi_attachment_id = fields.Many2one(
        comodel_name='ir.attachment',
        string="KSeF Attachment",
        compute=lambda self: self._compute_linked_attachment_id('l10n_pl_edi_attachment_id', 'l10n_pl_edi_attachment_file'),
        depends=['l10n_pl_edi_attachment_file'],
    )
    l10n_pl_edi_upo_file = fields.Binary(copy=False, attachment=True)
    l10n_pl_edi_upo_id = fields.Many2one(
        comodel_name='ir.attachment',
        string="UPO Attachment",
        compute=lambda self: self._compute_linked_attachment_id('l10n_pl_edi_upo_id', 'l10n_pl_edi_upo_file'),
        depends=['l10n_pl_edi_upo_file'],
    )

    _sql_constraints = [(
        'unique_l10n_pl_edi_number_company_id_move_type',
        'UNIQUE(l10n_pl_edi_number, company_id, move_type)',
        'The KSeF number must be unique per company per move_type'
    )]

    def _l10n_pl_edi_check_mandatory_fields(self):
        errors = {}
        if not self:
            return errors
        company = self.company_id
        if not company.vat:
            errors['vat_missing'] = {'message': self.env._("You must have a VAT number to be able to issue e-invoices\n")}
        if not company.country_id or not company.street or not company.city:
            errors['address_problem'] = {'message': self.env._("Please complete the address of your company\n")}
        untaxed_lines = self.invoice_line_ids.filtered(lambda line: line.display_type == 'product' and not line.tax_tag_ids)
        if untaxed_lines:
            errors['tax_missing'] = {'message': self.env._(
                "These lines have no tax mapped to a KSeF tax rate: %(lines)s\n"
                "If no VAT applies, use the 0%% or the exempt tax.\n",
                lines=", ".join(untaxed_lines.mapped(lambda line: line.name or line.product_id.display_name or ''))
            )}
        return errors

    def _l10n_pl_edi_get_ksef_invoice_type(self):
        """
        Determines the specific TRodzajFaktury for KSeF.
        """
        self.ensure_one()

        # 1. Handle Corrections (Credit Notes)
        if self.move_type == 'out_refund':
            origin_inv = self.reversed_entry_id
            if not origin_inv:
                return 'KOR'

            origin_type = origin_inv._l10n_pl_edi_get_ksef_invoice_type()
            if origin_type == 'ZAL':
                return 'KOR_ZAL'
            elif origin_type == 'ROZ':
                return 'KOR_ROZ'
            else:
                return 'KOR'

        # 2. Handle Sales Invoices
        elif self.move_type == 'out_invoice':
            has_dp_lines = any(line._get_downpayment_lines() for line in self.invoice_line_ids)

            if has_dp_lines:
                # Check for Settlement (ROZ): Contains Regular lines AND Negative Downpayment lines
                has_regular_lines = any(not line._get_downpayment_lines() for line in self.invoice_line_ids)
                has_deducted_dp = any(line._get_downpayment_lines() and float_compare(line.price_subtotal, 0.0, precision_rounding=line.currency_id.rounding) == -1 for line in self.invoice_line_ids)

                if has_regular_lines and has_deducted_dp:
                    return 'ROZ'

                # If it's not ROZ but has downpayment lines (and they are positive), it is ZAL
                return 'ZAL'

        # Default to Standard VAT invoice
        return 'VAT'

    def _l10n_pl_edi_get_related_invoices(self):
        """
        Returns a list of related invoice numbers for ZAL and ROZ types.
        Safely checks for Sale Order links.
        """
        self.ensure_one()
        ksef_type = self._l10n_pl_edi_get_ksef_invoice_type()
        related_numbers = OrderedSet()

        if ksef_type in ['ROZ', 'ZAL'] and hasattr(self.line_ids, 'sale_line_ids'):
            sale_orders = self.line_ids.sale_line_ids.order_id

            for so in sale_orders:
                previous_invoices = so.invoice_ids.filtered(
                    lambda x: x.id != self.id and x.state == 'posted'
                )

                for prev in previous_invoices:
                    # Recursively check the type of the previous invoice
                    if prev._l10n_pl_edi_get_ksef_invoice_type() == 'ZAL':
                        related_numbers.add(prev.name)

        return list(related_numbers)

    def _l10n_pl_edi_get_xml_values(self):
        """
        Prepares a dictionary of values to be passed to the QWeb template.
        """
        self.ensure_one()

        def get_vat_country(vat):
            if not vat or vat[:2].isdecimal():
                return False
            return vat[:2].upper()

        def get_vat_number(vat):
            vat_country, vat_number = self.env['res.partner']._split_vat(vat)
            if vat_country == 'PL':
                return compact(vat)
            return vat_number

        def get_address(partner):
            return re.sub(r'\n+', r' ', partner._display_address(True))

        def get_tags(code):
            return self.env['account.account.tag']._get_tax_tags(code, self.env.ref('base.pl').id)

        def get_tag_names(line):
            return line.tax_tag_ids.with_context(lang='en_US').mapped(lambda x: re.sub(r'^[+-]', r'', x.name or ''))

        def get_amounts_from_tag(tax_tag_string):
            lines = self.line_ids.filtered(lambda line: line.tax_tag_ids & get_tags(tax_tag_string))
            if 'OSS' in tax_tag_string:
                lines = lines.filtered(lambda line: line.tax_ids if 'Base' in tax_tag_string else not line.tax_ids)
            return -sum(lines.mapped('amount_currency'))

        def get_amounts_from_tag_in_PLN_currency(tax_group_id):
            conversion_line = self.invoice_line_ids.sorted(lambda line: abs(line.balance), reverse=True)[0] if self.invoice_line_ids else None
            conversion_rate = abs(conversion_line.balance / conversion_line.amount_currency) if self.currency_id != self.env.ref('base.PLN') and conversion_line else 1
            return get_amounts_from_tag(tax_group_id) * conversion_rate

        def get_base_amounts_from_tag(tax_tag_string):
            lines = self.line_ids.filtered(lambda line: line.tax_tag_ids & get_tags(tax_tag_string))
            if 'OSS' in tax_tag_string:
                lines = lines.filtered(lambda line: line.tax_ids if 'Base' in tax_tag_string else not line.tax_ids)
            return -self.direction_sign * sum(lines.mapped('price_subtotal'))

        def get_base_amount_reverse_charge():
            return get_base_amounts_from_tag("K_31")

        def get_base_amount_outside_country():
            # P_13_8 excludes the amounts already reported in P_13_5 (OSS) and P_13_9 (np II)
            excluded_tags = get_tags('K_12') | get_tags('OSS_Base')
            lines = self.line_ids.filtered(lambda line: line.tax_tag_ids & get_tags('K_11') and not line.tax_tag_ids & excluded_tags)
            return -self.direction_sign * sum(lines.mapped('price_subtotal'))

        def compute_p_12(tag_names):
            """
                Determines the KSeF tax rate code (P_12) based on the line's tax.
                Prioritizes tax amount for standard rates, and Tags/Names for special 0% cases.
                Mapping was determined by looking at the Tax Report lines.
            """
            # "0 WDT": Intra-Community supply of goods (K_21)
            if 'K_21' in tag_names:
                return "0 WDT"
            # "0 EX": Export of goods in case of 0% rate for export of goods (K_22)
            if 'K_22' in tag_names:
                return "0 EX"
            # "oo": Supply of goods, taxable person acquiring (K_31)
            if 'K_31' in tag_names:
                return "oo"
            # Services included in art. 100.1.4 (K_12)
            if 'K_12' in tag_names:
                return "np II"
            # Supply of goods/services, out of the country (K_11, OSS)
            if 'K_11' in tag_names or any('OSS' in tag for tag in tag_names):
                return "np I"
            # "zw": Supply of goods/services, domestic, exempt (K_10) - must fill P_19
            if 'K_10' in tag_names:
                return "zw"
            # "0 KR": Supply of goods/services, domestic, 0% (K_13)
            if 'K_13' in tag_names:
                return "0 KR"
            # "23": Supply of goods/services, domestic, 23% (K_19)
            if 'K_19' in tag_names:
                return "23"
            # "8": Supply of goods/services, domestic, 8% (K_17)
            if 'K_17' in tag_names:
                return "8"
            # "5": Supply of goods/services, domestic, 5% (K_15)
            if 'K_15' in tag_names:
                return "5"
            # No tax? It's exempt
            return "zw"

        ksef_type = self._l10n_pl_edi_get_ksef_invoice_type()
        invoice_lines_vals = []
        sign = -1 if 'KOR' in ksef_type else 1

        invoice_lines_tag_names = [
            {tag_name for tag_name in get_tag_names(line) if tag_name}
            for line in self.invoice_line_ids
        ]
        invoice_tag_names = set().union(*invoice_lines_tag_names)

        invoice_lines_vals = [
            {
                'NrWierszaFa': index + 1,
                'UU_ID': f"odoo-line-{line.id}",
                'P_7': line.name,
                'P_8A': line.product_uom_id.name or 'szt.',
                'P_8B': line.quantity * sign,
                'P_9A': float_repr(line.price_unit, 8),
                'P_11': float_repr(line.price_subtotal * sign, 2),
                'P_12': compute_p_12(tag_names),
            }
            for index, line in enumerate(self.invoice_line_ids)
            if (tag_names := invoice_lines_tag_names[index])
        ]

        tax_summary_vals = {}

        for group in self.tax_totals.get('groups_by_subtotal', {}).values():
            tax_rate_str = str(int((group['tax_group_amount_type'] == 'percent' and group['tax_group_amount']) or 0))
            tax_summary_vals[tax_rate_str] = {
                'net': float_repr(group['tax_group_base_amount'], 2),
                'tax': float_repr(group['tax_group_amount'], 2),
            }

        correction_info = {}
        if 'KOR' in ksef_type:
            origin = self.reversed_entry_id
            origin_ksef_id = origin.l10n_pl_edi_number if origin else False

            correction_info = {
                'PrzyczynaKorekty': self.ref or 'Korekta',
                'TypKorekty': '1',
                'NrFaKorygowanej': origin.name if origin else 'BRAK',
                'DataWystFaKorygowanej': origin.invoice_date if origin else self.invoice_date,
                'NrKSeFFaKorygowanej': origin_ksef_id,
            }

        return {
            'invoice': self,
            'DataWytworzeniaFa': fields.Datetime.now().strftime('%Y-%m-%dT%H:%M:%SZ'),
            'seller': self.company_id,
            'seller_address': get_address(self.company_id.partner_id),
            'buyer': self.commercial_partner_id,
            'buyer_address': get_address(self.commercial_partner_id),
            'invoice_lines': invoice_lines_vals,
            'tax_summary_vals': tax_summary_vals,
            'float_repr': float_repr,
            'float_is_zero': float_is_zero,
            'get_vat_country': get_vat_country,
            'get_vat_number': get_vat_number,
            'get_amounts_from_tag': get_amounts_from_tag,
            'get_amounts_from_tag_in_PLN_currency': get_amounts_from_tag_in_PLN_currency,
            'get_base_amounts_from_tag': get_base_amounts_from_tag,
            'get_base_amount_reverse_charge': get_base_amount_reverse_charge,
            'get_base_amount_outside_country': get_base_amount_outside_country,
            'invoice_type': ksef_type,
            'related_invoices': self._l10n_pl_edi_get_related_invoices(),
            'correction_info': correction_info,
            'special_transactions': {'OSS_Base', 'OSS_Tax', 'Triangular Sale', 'K_21', 'K_12'} & invoice_tag_names,
            'triangular_transaction': '1' if 'Triangular Sale' in invoice_tag_names else '2',
            'prefiks_podatnika': bool({'K_21', 'K_12', 'Triangular Sale'} & invoice_tag_names),
            'reverse_charge': any(invoice_line_vals['P_12'] in ('np II', 'oo') for invoice_line_vals in invoice_lines_vals),
        }

    def _l10n_pl_edi_render_xml(self):
        """
        Renders the QWeb template, removes empty lines.
        """
        self.ensure_one()
        qweb_template = self.env.ref('l10n_pl_edi.fa3_xml_template')
        ksef_values = self._l10n_pl_edi_get_xml_values()
        xml_content = self.env['ir.qweb']._render(qweb_template.id, ksef_values)
        return "\n".join([line for line in xml_content.splitlines() if line.strip()])

    def _l10n_pl_edi_get_qr_host(self):
        mode = self.env['ir.config_parameter'].sudo().get_param(
            'l10n_pl_edi_ksef.mode', 'prod'
        )
        return f"qr{'' if mode == 'prod' else '-test'}.ksef.mf.gov.pl"

    def _l10n_pl_edi_get_qr_hash(self):
        self.ensure_one()
        xml_content = self._l10n_pl_edi_get_xml_bytes()
        return base64.urlsafe_b64encode(
            sha256(xml_content).digest()
        ).decode().rstrip('=') if xml_content else ''

    def _l10n_pl_edi_get_xml_bytes(self):
        self.ensure_one()
        return base64.b64decode(self.l10n_pl_edi_attachment_file) if self.l10n_pl_edi_attachment_file else b''

    def _l10n_pl_edi_get_qr_xml_values(self):
        """ Return the seller NIP and the issue date (P_1) of the stored KSeF XML.

        The QR codes must match the XML they are hashed from, not the current Odoo records.
        """
        self.ensure_one()
        xml_content = self._l10n_pl_edi_get_xml_bytes()
        if not xml_content:
            return None, None
        try:
            root = etree.fromstring(xml_content)
        except etree.XMLSyntaxError:
            return None, None
        seller_nip = root.findtext('{*}Podmiot1/{*}DaneIdentyfikacyjne/{*}NIP')
        invoice_date = root.findtext('{*}Fa/{*}P_1')
        return seller_nip, fields.Date.to_date(invoice_date) if invoice_date else None

    def _l10n_pl_edi_generate_qr_link(self):
        self.ensure_one()
        if self.country_code != 'PL':
            return ''
        invoice_hash = self._l10n_pl_edi_get_qr_hash()
        seller_nip, invoice_date = self._l10n_pl_edi_get_qr_xml_values()
        if not invoice_hash or not seller_nip or not invoice_date:
            return ''
        host = self._l10n_pl_edi_get_qr_host()
        return f"https://{host}/invoice/{seller_nip}/{invoice_date:%d-%m-%Y}/{invoice_hash}"

    def _l10n_pl_edi_generate_qr(self):
        self.ensure_one()
        return base64.b64encode(
            self.env['ir.actions.report'].barcode(
                barcode_type='QR',
                value=self._l10n_pl_edi_generate_qr_link(),
                width=180,
                height=180,
                quiet=0,
            )
        )

    def _l10n_pl_edi_handle_ksef_unavailable(self, error, xml_content=None, session_id=None):
        """ Hook called when the online sending of the invoice failed because KSeF is unavailable
        (connection error, timeout or 5xx answer, see KSeFUnavailableError).

        :param error: the KSeFUnavailableError raised.
        :param xml_content: the XML bytes sent to KSeF when the sending itself failed (KSeF may have
            received them), None when the session could not be opened.
        :param session_id: the KSeF session used by that sending, None when it could not be opened.
        :return: True if the invoice was handled otherwise, False to report the sending error.
        """
        self.ensure_one()
        return False

    def _l10n_pl_edi_get_status_mapping(self):
        """
        Returns a dictionary mapping KSeF status codes to (odoo_status, message).
        """
        return {
            100: ('sent', self.env._("KSeF Status: Invoice accepted for further processing (Code: 100).")),
            150: ('sent', self.env._("KSeF Status: Processing in progress (Code: 150).")),
            200: ('accepted', self.env._("KSeF Status: Success (Code: 200). Invoice accepted.")),
            405: ('rejected', self.env._("KSeF Status: Rejected (Code: 405). Processing canceled.")),
            410: ('rejected', self.env._("KSeF Status: Rejected (Code: 410). Incorrect scope of permissions.")),
            415: ('rejected', self.env._("KSeF Status: Rejected (Code: 415). It is not possible to send an invoice with an attachment.")),
            430: ('rejected', self.env._("KSeF Status: Rejected (Code: 430). Invoice file verification error.")),
            435: ('rejected', self.env._("KSeF Status: Rejected (Code: 435). File decryption error.")),
            440: ('rejected', self.env._("KSeF Status: Rejected (Code: 440). Duplicate invoice.")),
            450: ('rejected', self.env._("KSeF Status: Rejected (Code: 450). Invoice document semantics verification error.")),
            500: ('rejected', self.env._("KSeF Status: Error (Code: 500). Unknown error.")),
            550: ('rejected', self.env._("KSeF Status: Rejected (Code: 550). Processing was canceled by KSeF.")),
        }

    def action_l10n_pl_edi_update_invoice_status(self):
        self.ensure_one()

        self.env['res.company']._with_locked_records(self)
        if self.l10n_pl_edi_status != 'sent':
            return {
                'type': 'ir.actions.client',
                'tag': 'reload',
            }

        def ask_status_api():

            if not self.l10n_pl_edi_ref:
                return {
                    'l10n_pl_edi_header': self.env._("This invoice does not have a KSeF Invoice Reference Number. It may not have been sent yet."),
                }

            service = KsefApiService(self.company_id)
            try:
                response = service.get_invoice_status(
                    self.l10n_pl_edi_ref,
                    session_id=self.l10n_pl_edi_session_id,
                )
            except UserError as e:
                return {
                    'l10n_pl_edi_header': self.env._("Failed to check KSeF status: %s", e),
                }

            status_info = response.get('status', {})
            status_code = status_info.get('code')
            status_description = status_info.get('description', self.env._("No description provided."))

            if values := self._l10n_pl_edi_get_status_mapping().get(status_code):
                new_status, message = values
                if status_code == 500:
                    message = f"{message} {status_description}"
            else:
                return {
                    'l10n_pl_edi_header': self.env._(
                        "Unknown status received from KSeF (Code: %(code)s): %(description)s",
                        code=status_code,
                        description=status_description,
                    ),
                }

            return {
                'l10n_pl_edi_status': new_status,
                'l10n_pl_edi_header': message,
                'l10n_pl_edi_number': response.get('ksefNumber', False),
            }

        res = ask_status_api()

        message = res.get('l10n_pl_edi_header')
        new_status = res.get('l10n_pl_edi_status', self.l10n_pl_edi_status)
        if message and (new_status != self.l10n_pl_edi_status):
            self.with_context(no_new_invoice=True).sudo().message_post(body=message)

        self.update(res)
        # Only refresh an existing PDF: storing a first one would make Send & Print skip its own
        # rendering, which flags the invoice as sent. The report already shows the KSeF QR codes.
        if self.l10n_pl_edi_status == 'accepted' and self.invoice_pdf_report_id:
            try:
                self._l10n_pl_edi_store_pdf()
            except Exception:  # noqa: BLE001
                _logger.exception("Could not render the KSeF invoice visualization for %s", self.display_name)
                self.message_post(body=self.env._("The KSeF invoice was accepted, but its PDF visualization could not be generated."))
        return {
            'type': 'ir.actions.client',
            'tag': 'reload',
        }

    def _l10n_pl_edi_store_pdf(self):
        self.ensure_one()
        old_pdf = self.invoice_pdf_report_id
        content = self.env['ir.actions.report'].with_company(self.company_id)._render_qweb_pdf(
            'account.account_invoices', res_ids=self.ids,
        )[0]
        if old_pdf:
            # Detach the old PDF like a reset to draft does, but leave the KSeF XML linked.
            attachment_name, attachment_extension = os.path.splitext(old_pdf.name)
            old_pdf.sudo().write({
                'res_field': False,
                'name': self.env._(
                    '%(attachment_name)s (detached by %(user)s on %(date)s)%(attachment_extension)s',
                    attachment_name=attachment_name,
                    attachment_extension=attachment_extension,
                    user=self.env.user.name,
                    date=format_date(self.env, fields.Date.context_today(self)),
                ),
            })
        new_pdf = self.env['ir.attachment'].sudo().create({
            'name': self._get_invoice_report_filename(),
            'raw': content,
            'mimetype': 'application/pdf',
            'res_model': self._name,
            'res_id': self.id,
            'res_field': 'invoice_pdf_report_file',
        })
        self.invalidate_recordset(fnames=['invoice_pdf_report_id', 'invoice_pdf_report_file'])
        if old_pdf and self.message_main_attachment_id == old_pdf:
            self.message_main_attachment_id = new_pdf

    def action_l10n_pl_edi_get_invoice_UPO(self):
        self.ensure_one()
        if not self.l10n_pl_edi_ref:
            raise UserError(self.env._("This invoice does not have a KSeF Invoice Reference Number. It may not have been sent yet."))

        # It's good practice to only allow UPO download for accepted invoices
        if self.l10n_pl_edi_status != 'accepted':
            raise UserError(self.env._("You can only download a UPO for an 'Accepted' invoice. Please update the status first."))

        service = KsefApiService(self.company_id)

        try:
            upo_xml_content = service.get_invoice_upo(
                self.l10n_pl_edi_ref,
                session_id=self.l10n_pl_edi_session_id,
            )
        except UserError as e:
            self.message_post(body=self.env._("Failed to download UPO: %s", str(e)))
            return None

        if not upo_xml_content:
            raise UserError(self.env._("The KSeF service returned empty UPO content."))

        dom = parseString(upo_xml_content)
        pretty_xml_bytes = dom.toprettyxml(indent="  ", encoding="utf-8")

        if self.l10n_pl_edi_upo_id:
            self.l10n_pl_edi_upo_file.raw = pretty_xml_bytes
        else:
            self.l10n_pl_edi_upo_id = self.env['ir.attachment'].create({
                'name': f"UPO-{self.name.replace('/', '_')}.xml",
                'description': self.env._('KSeF Official Confirmation of Receipt (UPO)'),
                'type': 'binary',
                'mimetype': 'application/xml',
                'raw': pretty_xml_bytes,
                'res_id': self.id,
                'res_model': self._name,
                'res_field': 'l10n_pl_edi_upo_file',
            })

        self.sudo().with_context(no_new_invoice=True).message_post(
            body=self.env._("The KSeF Official Confirmation of Receipt (UPO) has been downloaded and attached."),
            attachment_ids=self.l10n_pl_edi_upo_id.ids,
        )

        return {
            'type': 'ir.actions.act_url',
            'url': f'/web/content/{self.l10n_pl_edi_upo_id.id}?download=true',
            'target': '_blank',
        }

    def action_l10n_pl_edi_import_from_ksef(self):
        self._l10n_pl_edi_download_bills_from_ksef()
        return {
            'type': 'ir.actions.client',
            'tag': 'reload',
        }

    def _cron_l10n_pl_edi_check_invoice_status(self):
        """get all moves that are in state sent run action_update_invoice_status on all of them"""
        for move in self.env['account.move'].search([('l10n_pl_edi_status', '=', 'sent')]):
            move.action_l10n_pl_edi_update_invoice_status()

    def button_draft(self):
        """
            When going from canceled => draft, we ensure to clear the edi fields
            so that the invoice can be resent if required.
        """
        # EXTEND account
        res = super().button_draft()
        moves = self.filtered(lambda move: move.country_code == 'PL' and move.l10n_pl_edi_status == 'rejected')
        moves.write(dict.fromkeys((
            'l10n_pl_edi_status',
            'l10n_pl_edi_number',
            'l10n_pl_edi_ref',
            'l10n_pl_edi_session_id',
            'l10n_pl_edi_header',
        ), False))
        return res

    @api.depends('l10n_pl_edi_status')
    def _compute_show_reset_to_draft_button(self):
        """
            Invoices currently or correctly sent to the KSeF cannot be reset to draft.
        """
        # EXTENDS 'account'
        super()._compute_show_reset_to_draft_button()
        for move in self:
            move.show_reset_to_draft_button = (
                move.l10n_pl_edi_status not in ('sent', 'accepted')
                and move.show_reset_to_draft_button
            )

    def _get_fields_to_detach(self):
        # EXTENDS account
        return super()._get_fields_to_detach() + ['l10n_pl_edi_attachment_file', 'l10n_pl_edi_upo_file']

    @api.model
    def l10n_pl_edi_get_ksef_bill_vals_from_xml(self, xml_content):

        p13_to_tax_name_map = {
            'P_13_1': '23',
            'P_13_2': '8',
            'P_13_3': '5',
            'P_13_6_1': '0 KR',
            'P_13_6_2': '0 WDT',
            'P_13_6_3': '0 EX',
            'P_13_7': 'zw',
            'P_13_8': 'np I',
            'P_13_9': 'np II',
            'P_13_10': 'oo',
        }

        p12_to_tax_xml_id_map = {
            "23": "vz_kraj_23",
            "8": "vz_kraj_8",
            "5": "vz_kraj_5",
            "0 KR": "vz_kraj_0",
            "zw": "vz_kraj_zw",
            "oo": "vz_stal",
            "0 WDT": "vz_unia",
            "np II": "vz_nabu",
            "0 EX": "vz_imp_tow",
            "np I": "vz_impu",
        }

        def get_tax_amount_from_p12(tax_name):
            """ Derive the tax rate (as a percentage) from the KSeF P_12 code,
                without relying on a specific tax record existing in the database.
            """
            if tax_name in ("0 KR", "0 WDT", "0 EX", "zw", "oo", "np I", "np II"):
                return 0.0
            with contextlib.suppress(ValueError):
                return float(tax_name)

        def get_tax_fallback(tax_name, fiscal_position):
            tax_amount = get_tax_amount_from_p12(tax_name)
            domain = [
                ('type_tax_use', '=', 'purchase'),
                ('amount_type', '=', 'percent'),
                ('price_include', '=', False),
                ('amount', '=', tax_amount),
                *self.env['account.tax']._check_company_domain(self.env.company)
            ]
            matching_taxes = self.env['account.tax'].search(domain, order='sequence')
            mapped_tax = None
            if matching_taxes:
                if fiscal_position:
                    mapped_taxes = fiscal_position.map_tax(matching_taxes)
                    mapped_tax = mapped_taxes[0] if mapped_taxes else matching_taxes[0]
                else:
                    mapped_tax = matching_taxes[0]
            return mapped_tax

        def get_tax(tax_name):
            if xml_id := p12_to_tax_xml_id_map.get(tax_name):
                if tax := self.env['account.chart.template'].ref(xml_id, raise_if_not_found=False):
                    return tax
                raise UserError(self.env._("Purchase tax corresponding to '%s' required for the KSeF import was not found in the system.", tax_name))

        def line_amount(line):
            return line['quantity'] * line['price_unit']

        def merge_opposite_variation_lines(variation_lines, currency):
            """ A correction can list a line of the original invoice twice: as it was before
                (StanPrzed) and as it is after. Keep one line with the difference, described
                as after. """
            before_lines, after_lines, variation = [], [], 0.0
            for line in variation_lines:
                target_group = before_lines if line['is_before'] else after_lines
                sign = -1 if line['is_before'] else 1
                target_group.append(line)
                variation += sign * line_amount(line)

            if not before_lines:
                return variation_lines
            if not after_lines:
                return [{**before_lines[-1], 'quantity': -before_lines[-1]['quantity']}]

            variation = currency.round(variation)
            if currency.is_zero(variation):
                return []
            variation_line = {
                **after_lines[-1],
                'quantity': 1.0 if variation > 0 else -1.0,
                'price_unit': abs(variation),
            }
            return [variation_line]

        def merge_variations_by_original_line(lines, currency):
            """ Find the lines that describe the same line of the original invoice, as it was
                before the correction and as it is after: by line number when the invoice
                repeats it, as in the official examples, else by description. Lines with
                different VAT rates are never merged. """
            numbers_repeat = len({line['number'] for line in lines}) < len(lines)
            lines_by_original_line = {}
            for line in lines:
                original_line_key = (line['number'] if numbers_repeat else line['name'], line['tax_name'])
                lines_by_original_line.setdefault(original_line_key, []).append(line)

            merged_lines = []
            for variation_lines in lines_by_original_line.values():
                merged_lines += merge_opposite_variation_lines(variation_lines, currency)
            return merged_lines

        def search_original_bill(data, partner):
            """ The bill a credit note reverses: the supplier's bill matching every number the
                correction gives (invoice number, KSeF number). A correction of several invoices
                links the first. """
            original_bill_refs = next(iter(data['corrected_invoices']), {})
            original_bill_domain = [
                (field, '=', ref)
                for field, ref in [
                    ('ref', original_bill_refs.get('number')),
                    ('l10n_pl_edi_number', original_bill_refs.get('ksef_number')),
                ]
                if ref
            ]
            if not original_bill_domain:
                return self.env['account.move']
            return self.search([
                *original_bill_domain,
                *self._check_company_domain(self.env.company),
                ('move_type', '=', 'in_invoice'),
                ('partner_id', '=', partner.id),
            ], limit=1)

        def parse_fa3_bill_xml(xml_content):
            root = etree.fromstring(xml_content)

            def get_value(node, xpath):
                res_node = node.find(xpath)
                return res_node.text if res_node is not None else None

            def get_variation_lines(invoice_node, lines):
                """ On a correction, the lines that carry the variation. A line brought to zero
                    is cancelled: only its line before the correction counts. When no line is
                    left, e.g. a discount on a period's purchases, the totals give one line per
                    VAT rate. """
                lines = [line for line in lines if line_amount(line)]
                if lines:
                    return lines

                variation_name = get_value(invoice_node, '{*}PrzyczynaKorekty') or self.env._("Variation")
                total_lines = []
                for total_field, tax_name in p13_to_tax_name_map.items():
                    if net_total := float(get_value(invoice_node, f'{{*}}{total_field}') or 0.0):
                        total_lines.append({
                            'name': variation_name,
                            'quantity': -1.0 if net_total < 0 else 1.0,
                            'price_unit': abs(net_total),
                            'tax_name': tax_name,
                            'is_before': False,
                            'number': None,
                        })
                return total_lines

            invoice_node = root.find('{*}Fa')
            vendor_node = root.find('{*}Podmiot1')

            vendor_nip = get_value(vendor_node, '{*}DaneIdentyfikacyjne/{*}NIP')
            vendor_name = get_value(vendor_node, '{*}DaneIdentyfikacyjne/{*}Nazwa')
            vendor_country = get_value(vendor_node, '{*}Adres/{*}KodKraju')

            invoice_date = get_value(invoice_node, '{*}P_1')
            invoice_date_due = get_value(invoice_node, '{*}Platnosc/{*}TerminPlatnosci/{*}Termin')
            invoice_number = get_value(invoice_node, '{*}P_2')
            currency_code = get_value(invoice_node, '{*}KodWaluty')
            invoice_type = get_value(invoice_node, '{*}RodzajFaktury') or ''
            amount_total = float(get_value(invoice_node, '{*}P_15') or 0.0)
            correction_nodes = invoice_node.findall('{*}DaneFaKorygowanej')
            corrected_invoices = [{
                'ksef_number': get_value(node, '{*}NrKSeFFaKorygowanej'),
                'number': get_value(node, '{*}NrFaKorygowanej'),
            } for node in correction_nodes]
            move_line_nodes = invoice_node.findall("{*}FaWiersz")

            lines = []
            for line_node in move_line_nodes:
                name = get_value(line_node, '{*}P_7') or '/'
                tax_name = get_value(line_node, '{*}P_12') or ''

                if P_9A := get_value(line_node, '{*}P_9A'):
                    price_unit = float(P_9A)
                elif P_9B := get_value(line_node, '{*}P_9B'):
                    tax_amount = get_tax_amount_from_p12(tax_name)
                    if tax_amount is None:
                        raise UserError(self.env._("Tax corresponding to '%s' required to derive the net unit price from gross price during KSeF import could not be interpreted.", tax_name))
                    price_unit = float(P_9B) * (1 - tax_amount / (100 + tax_amount))
                else:
                    price_unit = 0.0

                if P_10 := get_value(line_node, '{*}P_10'):
                    price_unit = float(Decimal(str(price_unit)) - Decimal(P_10))

                quantity = float(get_value(line_node, '{*}P_8B') or 0.0)
                if not quantity and (P_11 := get_value(line_node, '{*}P_11')):
                    # a correction of the value only, e.g. a discount granted after the sale
                    quantity = -1.0 if float(P_11) < 0 else 1.0
                    price_unit = abs(float(P_11))

                lines.append(
                    {
                        'name': name,
                        'uom_name': get_value(line_node, '{*}P_8A') or '',
                        'quantity': quantity,
                        'price_unit': price_unit,
                        'tax_name': tax_name,
                        'is_before': get_value(line_node, '{*}StanPrzed') == '1',
                        'number': get_value(line_node, '{*}NrWierszaFa'),
                    }
                )

            if invoice_type.startswith('KOR'):
                lines = get_variation_lines(invoice_node, lines)

            return {
                'vendor_nip': vendor_nip,
                'vendor_name': vendor_name,
                'vendor_country': vendor_country,
                'invoice_date': invoice_date,
                'invoice_date_due': invoice_date_due,
                'invoice_number': invoice_number,
                'currency_code': currency_code,
                'is_correction': invoice_type.startswith('KOR'),
                # a correction invoice decreasing the amount is a credit note
                'is_refund': invoice_type.startswith('KOR') and amount_total < 0,
                'corrected_invoices': corrected_invoices,
                'correction_reason': get_value(invoice_node, '{*}PrzyczynaKorekty'),
                'lines': lines,
            }

        def get_ksef_bill_vals(data):
            nip = data['vendor_nip']
            vat = f"PL{nip}"
            partner_vat_domain_vals = (nip, vat)
            partner = self.env['res.partner'].search(
                [
                    ('vat', 'in', partner_vat_domain_vals),
                    *self.env['res.partner']._check_company_domain(self.env.company),
                    '|',
                    ('country_id.code', '=', data['vendor_country']),
                    ('country_id', '=', False),
                ], limit=1,
            )
            if not partner:
                partner = self.env['res.partner'].create(
                    {
                        'name': data['vendor_name'],
                        'vat': vat,
                        'country_id': self.env['res.country'].search([('code', '=', data['vendor_country'])]).id,
                    },
                )

            currency = self.env['res.currency'].with_context(active_test=False).search(
                [('name', '=', data['currency_code'])], limit=1,
            )
            if not currency:
                raise UserError(self.env._("Currency '%s' from the KSeF bill was not found.", data['currency_code']))
            if not currency.active:
                currency.sudo().active = True

            fiscal_position = self.env['account.fiscal.position']._get_fiscal_position(partner)

            move_vals = {
                'move_type': 'in_refund' if data['is_refund'] else 'in_invoice',
                'partner_id': partner.id,
                'invoice_date': data['invoice_date'],
                'invoice_date_due': data['invoice_date_due'],
                'ref': data['invoice_number'],
                'currency_id': currency.id,
                'invoice_line_ids': [],
            }
            original_bill = search_original_bill(data, partner) if data['is_correction'] else self.env['account.move']
            original_bill_name = original_bill.name or original_bill.ref
            reason = data['correction_reason']
            if original_bill and data['is_refund']:
                move_vals['reversed_entry_id'] = original_bill.id
                move_vals['ref'] = (
                    self.env._("Reversal of: %(move_name)s, %(reason)s", move_name=original_bill_name, reason=reason)
                    if reason
                    else self.env._("Reversal of: %s", original_bill_name)
                )
            elif original_bill and 'debit_origin_id' in self._fields:
                move_vals['debit_origin_id'] = original_bill.id
                move_vals['ref'] = f'{original_bill_name}, {reason}' if reason else original_bill_name

            if data['is_correction']:
                data['lines'] = merge_variations_by_original_line(data['lines'], currency)
            for line in data['lines']:

                tax_name = line['tax_name']
                mapped_tax = get_tax(tax_name) or get_tax_fallback(tax_name, fiscal_position)
                if not mapped_tax:
                    raise UserError(self.env._("Purchase tax corresponding to '%s' required for the KSeF import was not found in the system.", line['tax_name']))

                move_vals['invoice_line_ids'].append(
                    Command.create(
                        {
                            'name': line['name'],
                            'quantity': -line['quantity'] if data['is_refund'] else line['quantity'],
                            'price_unit': line['price_unit'],
                            'tax_ids': [Command.set(mapped_tax.ids)],
                        }
                    )
                )

            return move_vals

        return get_ksef_bill_vals(parse_fa3_bill_xml(xml_content))

    @api.model
    def _cron_l10n_pl_edi_download_bills(self):
        for company in self.env['res.company'].search([('l10n_pl_edi_access_token', '!=', False)]):
            blocking_error = self.with_company(company)._l10n_pl_edi_download_bills_from_ksef()
            if blocking_error:
                break

    @api.model
    def _l10n_pl_edi_download_bills_from_ksef(self):
        service = KsefApiService(self.env.company)
        blocking_error = self._fetch_bills_metadata(service)
        to_process = self.search([
            ('l10n_pl_edi_number', '!=', False),
            ('move_type', '=', 'in_invoice'),
            ('l10n_pl_edi_status', '=', 'fetch_ready'),
            *self._check_company_domain(self.env.company),
        ])
        blocking_error = blocking_error or self._fetch_bills_data(service, to_process)
        return blocking_error

    def _handle_download_bills_from_ksef_error(self, error):
        if not (delay := error.get('retry_after')):
            raise UserError(error.get('message'))

        cron = self.env.ref('l10n_pl_edi.cron_l10n_pl_edi_ksef_download_bills')
        cron._trigger(at=fields.Datetime.now() + relativedelta(seconds=delay))
        return True

    def _fetch_bills_metadata(self, service):

        last_processed_move = self.search([
            ('l10n_pl_edi_number', '!=', False),
            ('move_type', 'in', ('in_invoice', 'in_refund')),
            ('invoice_date', '!=', False),
            *self._check_company_domain(self.env.company),
        ], order='invoice_date DESC', limit=1)

        if last_processed_move:
            date_from = fields.Datetime.to_datetime(last_processed_move.invoice_date)
        else:
            date_from = fields.Datetime.from_string("2026-01-31 00:00:00")  # The date it became mandatory

        tomorrow = fields.Datetime.now() + relativedelta(days=1)
        date_to = min(date_from + relativedelta(months=2), tomorrow)

        query = {
            'subjectType': 'Subject2',
            'dateRange': {
                'from': date_from.isoformat(),
                'to': date_to.isoformat(),
                'dateType': 'Invoicing',
            },
        }

        blocking_error = False
        page_offset = 0
        page_size = 200
        has_more = True
        invoice_numbers = OrderedSet()

        while has_more:
            response = service.query_invoice_metadata(query, page_size, page_offset)
            if response.get('error'):
                blocking_error = self._handle_download_bills_from_ksef_error(response['error'])
                break

            invoice_numbers.update(invoice['ksefNumber'] for invoice in response['invoices'])
            has_more = response['hasMore'] or date_to < tomorrow

            if response['hasMore']:
                page_offset += 1
            elif date_to < tomorrow:
                # Exhaust the current window before moving to the next one.
                date_from = date_to
                date_to = min(date_from + relativedelta(months=2), tomorrow)
                query['dateRange']['from'] = date_from.isoformat()
                query['dateRange']['to'] = date_to.isoformat()
                page_offset = 0

        already_processed = set(self.env['account.move'].search([
            ('l10n_pl_edi_number', 'in', list(invoice_numbers)),
            ('move_type', 'in', ('in_invoice', 'in_refund')),
            *self._check_company_domain(self.env.company),
        ]).mapped('l10n_pl_edi_number'))

        if to_process := [invoice_nr for invoice_nr in invoice_numbers if invoice_nr not in already_processed]:

            for move in self.create([
                {
                    'move_type': 'in_invoice',
                    'l10n_pl_edi_number': invoice_nr,
                    'l10n_pl_edi_status': 'fetch_ready',
                } for invoice_nr in to_process
            ]):
                move.message_post(body=self.env._("Fetching Bill from KSeF ..."))

        return blocking_error

    def _fetch_bills_data(self, service, bills_to_fetch):
        for bill in bills_to_fetch:
            invoice_nr = bill.l10n_pl_edi_number
            response = service.get_invoice_by_ksef_number(invoice_nr)
            try:
                if response.get('error'):
                    return self._handle_download_bills_from_ksef_error(response['error'])

                bill_data = self.l10n_pl_edi_get_ksef_bill_vals_from_xml(response['xml_content'])
                with mute_logger('odoo.sql_db'), self.env.cr.savepoint():
                    bill.write({
                        'l10n_pl_edi_status': 'fetched',
                        'l10n_pl_edi_header': 'Fetched From KSeF',
                        **bill_data
                    })
                    bill._l10n_pl_edi_log_original_bill()
                    bill.message_post(body=self.env._("Bill Fetched Successfully from KSeF"))
            except UserError as e:
                bill.l10n_pl_edi_status = 'fetch_failed'
                bill.message_post(body=self.env._("KSeF XML failed. Reason: %s", str(e)))
            except Exception:  # noqa: BLE001
                bill.l10n_pl_edi_status = 'fetch_failed'
                bill.message_post(body=self.env._("KSeF XML failed. Something went wrong"))
            finally:
                if response.get('xml_content'):
                    attachment = self.env['ir.attachment'].sudo().create({
                        'description': self.env._('KSeF Fetched Invoice XML'),
                        'name': f"KSeF-{bill.l10n_pl_edi_number.replace('/', '_')}.xml",
                        'type': 'binary',
                        'mimetype': 'application/xml',
                        'raw': response['xml_content'],
                        'res_id': bill.id,
                        'res_model': bill._name,
                        'res_field': 'l10n_pl_edi_attachment_file',
                    })
                    bill.invalidate_recordset(fnames=[
                        'l10n_pl_edi_attachment_id',
                        'l10n_pl_edi_attachment_file',
                    ])
                    bill.sudo().with_context(no_new_invoice=True).message_post(
                        body=self.env._("The fetched KSeF XML has been attached."),
                        attachment_ids=attachment.ids,
                    )
            if bill.l10n_pl_edi_status == 'fetched':
                try:
                    bill._l10n_pl_edi_store_pdf()
                except Exception:  # noqa: BLE001
                    _logger.exception("Could not render the KSeF bill visualization for %s", bill.display_name)
                    bill.message_post(body=self.env._(
                        "The KSeF XML was imported, but its PDF visualization could not be generated."
                    ))

    def _l10n_pl_edi_log_original_bill(self):
        """Link an imported credit note and its original bill in both chatters,
        as the credit note wizard does: the 18.0 form doesn't show the link."""
        for credit_note in self.filtered('reversed_entry_id'):
            original_bill = credit_note.reversed_entry_id
            credit_note._message_log(body=self.env._(
                "This entry has been reversed from %s",
                original_bill._get_html_link(),
            ))
            original_bill._message_log(body=self.env._(
                "This entry has been %s",
                credit_note._get_html_link(title=self.env._("reversed")),
            ))

    def _decode_fa3_ksef(self, invoice, file_data, new):
        xml_content = file_data.get('content')
        move_vals = self.l10n_pl_edi_get_ksef_bill_vals_from_xml(xml_content)

        if move_vals:
            invoice.write(move_vals)
            invoice._l10n_pl_edi_log_original_bill()
            return True

        return False

    def _get_edi_decoder(self, file_data, new=False):
        if file_data.get('type') == 'xml' and file_data.get('xml_tree') is not None:
            tree = file_data['xml_tree']
            kod_node = tree.find('.//{*}KodFormularza')
            if kod_node is not None and kod_node.get('kodSystemowy') == 'FA (3)':
                return self._decode_fa3_ksef

        return super()._get_edi_decoder(file_data, new=new)
