import datetime
import hashlib
import logging
import uuid
from zoneinfo import ZoneInfo

import requests
from lxml import etree

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools.business_data import split_vat
from odoo.tools.xml_utils import cleanup_xml_node

from odoo.addons.certificate.tools import CertificateAdapter

_logger = logging.getLogger(__name__)

NAMESPACES = {'tns': 'http://www.apis-it.hr/fin/2012/types/f73'}


class AccountMove(models.Model):
    _inherit = 'account.move'

    l10n_hr_fiscalization_jir = fields.Char(
        string="JIR",
        help="Unique identifier of the invoice (JIR)",
        readonly=True,
        copy=False,
    )
    l10n_hr_fiscalization_zki = fields.Char(
        string="ZKI",
        help="Protective code of the issuer (ZKI)",
        readonly=True,
        copy=False,
    )
    l10n_hr_old_payment_method_type = fields.Char(string="Old Payment Method", copy=False)
    l10n_hr_fiscalization_payment_method_change_date = fields.Datetime(
        string="Payment Method Change Date",
        readonly=True,
        copy=False,
    )
    l10n_hr_payment_method_type = fields.Selection(
        selection_add=[
            ('G', 'Gotovina'),   # Cash - direct fiscalization only
            ('K', 'Kartice'),    # Card - direct fiscalization only
        ],
    )

    # -------------------------------------------------------------------------
    # Helpers
    # -------------------------------------------------------------------------

    def _l10n_hr_is_fiscalized(self):
        self.ensure_one()
        return self.l10n_hr_fiscalization_status == '0' and self.l10n_hr_fiscalization_jir

    def _l10n_hr_get_fiscalization_url(self):
        urls = {
            'prod': 'https://cis.porezna-uprava.hr:8449/FiskalizacijaService',
            'test': 'https://cistest.apis-it.hr:8449/FiskalizacijaServiceTest',
        }
        return urls[self.company_id.l10n_hr_fiscalization_mode]

    def _find_text(self, element, xpath):
        found = element.find(xpath, namespaces=NAMESPACES)
        return found.text if found is not None else None

    def _get_cis_error(self, element):
        """Return all the CIS errors of element as "code - message", joined by "; "."""
        return "; ".join(
            " - ".join(filter(None, (
                self._find_text(error_el, "tns:SifraGreske"),
                self._find_text(error_el, "tns:PorukaGreske"),
            )))
            for error_el in element.iterfind(".//tns:Greska", namespaces=NAMESPACES)
        )

    def _l10n_hr_get_fiscalization_qr_code(self):
        """Return the URL for the fiscalization QR code printed on the invoice.

        The URL holds the JIR (or the ZKI if there is no JIR yet), the issue time
        in Zagreb time and the invoice total.
        """
        self.ensure_one()

        id_key = 'jir' if self.l10n_hr_fiscalization_jir else 'zki'
        identifier = self.l10n_hr_fiscalization_jir or self.l10n_hr_fiscalization_zki
        formatted_date = self._l10n_hr_format_datetime(
            self.l10n_hr_invoice_sending_time, date_format='%Y%m%d_%H%M'
        )
        amount_str = f'{self.amount_total_signed:.2f}'.replace('.', '')
        return f"https://porezna.gov.hr/rn?{id_key}={identifier}&datv={formatted_date}&izn={amount_str}"

    def _l10n_hr_format_datetime(self, dt, date_format='%d.%m.%YT%H:%M:%S'):
        """Convert a datetime to Croatian local time (Europe/Zagreb) and format it."""
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.UTC)
        return dt.astimezone(ZoneInfo('Europe/Zagreb')).strftime(date_format)

    def _l10n_hr_datetime_to_odoo(self, hr_datetime_str):
        """Convert Croatian datetime string (dd.MM.yyyyThh:mm:ss) to Odoo datetime."""
        dt_local = datetime.datetime.strptime(
            hr_datetime_str, '%d.%m.%YT%H:%M:%S',
        ).replace(tzinfo=ZoneInfo('Europe/Zagreb'))
        return dt_local.astimezone(datetime.UTC).replace(tzinfo=None)

    def _l10n_hr_get_oib(self, partner):
        """Return the partner's OIB: the personal OIB, or the number from the VAT."""
        oib = partner.l10n_hr_personal_oib or (partner.vat and split_vat(partner.vat)[1])
        return oib if oib and len(oib) == 11 and oib.isdigit() else False

    def _l10n_hr_split_fiscalization_number(self):
        """Return the (invoice number, sales outlet id, sequence number) of the
        fiscalization number."""
        parts = str(self.l10n_hr_fiscalization_number).split("/")
        if len(parts) < 3:
            raise UserError(self.env._(
                "Invoice number format is not valid for fiscalization. "
                "It should be like INV-2026-0001/1/1."
            ))
        return parts[:3]

    def _l10n_hr_get_cis_payment_method(self, payment_method):
        """Return the CIS code of a payment method: 'Ostalo' is Z in eReporting but O in CIS."""
        return 'O' if payment_method == 'Z' else payment_method

    @api.constrains('l10n_hr_payment_method_type')
    def _check_l10n_hr_payment_method_type_change(self):
        for move in self:
            if (
                move._l10n_hr_is_fiscalized()
                and move.l10n_hr_payment_method_type != move.l10n_hr_old_payment_method_type
                and fields.Date.context_today(move, move.l10n_hr_invoice_sending_time) != fields.Date.context_today(move)
            ):
                raise UserError(self.env._("The payment method of a fiscalized invoice can only be changed on the day it was fiscalized."))

    @api.ondelete(at_uninstall=False)
    def _l10n_hr_fiscalization_unlink_except_fiscalized(self):
        if self.filtered(lambda m: m.company_id.country_code == 'HR' and m._l10n_hr_is_fiscalized()):
            raise UserError(self.env._("You cannot delete a move that has been fiscalized."))

    # -------------------------------------------------------------------------
    # Request data
    # -------------------------------------------------------------------------

    def _l10n_hr_generate_zki(self):
        """Generate ZKI (Zaštitni kod izdavatelja) per official spec.

        The payload is a concatenation of OIB, creation datetime, three-part
        invoice number, and total amount; signed with RSA-SHA256 then MD5-hashed.
        """

        invoice_ref, sales_outlet_id, invoice_sequence_number = (
            self._l10n_hr_split_fiscalization_number()
        )
        concatenated_string = (
            self._l10n_hr_get_oib(self.company_id.partner_id)
            + self._l10n_hr_format_datetime(self.l10n_hr_invoice_sending_time)
            + invoice_ref
            + sales_outlet_id
            + invoice_sequence_number
            + f"{self.amount_total_signed:.2f}"
        )

        certificate = self.company_id.l10n_hr_fiscalization_certificate
        signature = certificate.sudo()._sign(concatenated_string, formatting='raw')
        # MD5 is mandated by the CIS ZKI specification; the RSA signature above provides the security.
        return hashlib.md5(signature, usedforsecurity=False).hexdigest()

    def _l10n_hr_prepare_fiscalization_request(self):
        """Return the dict of text values used to render the fiscalization request XML."""
        if not self.l10n_hr_operator_oib:
            raise UserError(self.env._("Operator OIB is required. Please set the Fiscal User on the invoice."))
        if not (oib := self._l10n_hr_get_oib(self.company_id.partner_id)):
            raise UserError(self.env._("Company's OIB is required for fiscalization."))
        if not self.l10n_hr_payment_method_type:
            raise UserError(self.env._("Select a valid payment method type to fiscalize this invoice."))
        certificate = self.company_id.l10n_hr_fiscalization_certificate.sudo()
        if not certificate:
            raise UserError(self.env._("Set the Fiscalization RDC Certificate in the company Fiscalization settings."))
        if certificate.date_start and certificate.date_start > fields.Datetime.now():
            raise UserError(self.env._(
                "The fiscalization certificate is not valid yet. It can be used from %s.",
                certificate.date_start,
            ))

        invoice_number, sales_outlet_id, invoice_sequence_number = self._l10n_hr_split_fiscalization_number()

        # Amounts are in company currency; the minus sign makes sales positive and credit notes negative.
        currency = self.company_currency_id
        pdv_taxes, pnp_taxes, other_taxes = [], [], []
        base_lines = self.line_ids.filtered('tax_ids')
        tax_lines = self.line_ids.filtered('tax_line_id')

        for tax in base_lines.tax_ids:
            base_amount = sum(base_lines.filtered(lambda line: tax in line.tax_ids).mapped('balance'))
            tax_amount = sum(tax_lines.filtered(lambda line: line.tax_line_id == tax).mapped('balance'))
            entry = {
                'rate': f'{tax.amount:.2f}',
                'base_amount': f'{currency.round(-base_amount):.2f}',
                'tax_amount': f'{currency.round(-tax_amount):.2f}',
            }
            tax_group = tax.tax_group_id.l10n_hr_fiscalization_tax_group_id
            if tax_group == 'pdv':
                pdv_taxes.append(entry)
            elif tax_group == 'pnp':
                pnp_taxes.append(entry)
            else:
                other_taxes.append({**entry, 'name': tax.name})

        return {
            'message_id': str(uuid.uuid4()),
            'timestamp': self._l10n_hr_format_datetime(fields.Datetime.now()),
            'oib': oib,
            'recipient_oib': (
                self._l10n_hr_get_oib(self.commercial_partner_id)
                if self.commercial_partner_id.has_vat
                and self.l10n_hr_payment_method_type in ('G', 'K')
                else None
            ),
            'vat_applicable': 'true' if self.company_id.vat else 'false',
            'invoice_sending_time': self._l10n_hr_format_datetime(self.l10n_hr_invoice_sending_time),
            'sequence_identifier': self.company_id.l10n_hr_fiscalization_sequence_identifier,
            'invoice_number': invoice_number,
            'sales_outlet_id': sales_outlet_id,
            'invoice_sequence_number': invoice_sequence_number,
            'pdv': pdv_taxes,
            'pnp': pnp_taxes,
            'other_taxes': other_taxes,
            'amount_total': f'{self.amount_total_signed:.2f}',
            'payment_method': self._l10n_hr_get_cis_payment_method(self.l10n_hr_payment_method_type),
            'operator_oib': self.l10n_hr_operator_oib,
            'zki': self.l10n_hr_fiscalization_zki or self._l10n_hr_generate_zki(),
            'is_subsequent_delivery': 'false',
        }

    # -------------------------------------------------------------------------
    # CIS communication
    # -------------------------------------------------------------------------

    def _l10n_hr_render_signed_request(self, template, element_id, request_data):
        """Render the CIS request template and sign its element_id element.

        :return: the signed XML document, as bytes.
        """
        root = cleanup_xml_node(self.env['ir.qweb']._render(template, request_data))
        xpath = f"//tns:{element_id}"
        matches = root.xpath(xpath, namespaces=NAMESPACES)
        if not matches:
            # The rendered template is wrong.
            raise UserError(self.env._("Error signing XML: expected element '%s' not found", xpath))
        request_el = matches[0]
        request_el.set('Id', element_id)
        self.company_id.l10n_hr_fiscalization_certificate.sudo()._l10n_hr_sign_xml_element(request_el)
        return etree.tostring(root, encoding='utf-8', xml_declaration=True)

    def _l10n_hr_get_ca_certificates(self):
        """Return the FINA CA certificates used to verify the CIS server.

        In production, the certificates set on the company are used; in test mode,
        the demo ones created from data/certificate_data.xml.
        """
        company = self.company_id
        if company.l10n_hr_fiscalization_mode != 'prod':
            ca_certificates = (
                self.env.ref('l10n_hr_fiscalization.demo_ca_intermediate')
                | self.env.ref('l10n_hr_fiscalization.demo_ca_root')
            )
        else:
            ca_certificates = company.l10n_hr_fiscalization_ca_intermediate | company.l10n_hr_fiscalization_ca_root
            if len(ca_certificates) != 2:
                raise UserError(self.env._(
                    "TA CA certificates are not configured. Set both 'TA CA Intermediate' "
                    "and 'TA CA Root' on the company Fiscalization settings."
                ))
        return ca_certificates.sudo()

    def _l10n_hr_send_cis_request(self, template, element_id, request_data):
        """Render and sign the CIS request, then POST it to the Tax Authority.

        :return: (response_xml, error): the parsed SOAP response when the CIS
            answered with HTTP 200, otherwise None and a readable error.
        """
        self.ensure_one()
        company = self.company_id
        xml_doc = self._l10n_hr_render_signed_request(template, element_id, request_data)

        try:
            # The adapter loads the FINA CAs in memory to verify the CIS server.
            with requests.Session() as session:
                session.mount('https://', CertificateAdapter(ca_certificates=self._l10n_hr_get_ca_certificates()))
                response = session.post(
                    url=self._l10n_hr_get_fiscalization_url(),
                    data=xml_doc,
                    headers={'Content-Type': 'text/xml; charset=UTF-8', 'SOAPAction': ''},
                    timeout=60,
                )
            response_xml = etree.fromstring(response.content)
        except Exception as e:  # noqa: BLE001
            _logger.exception(
                "Fiscalization web service call failed for company %s",
                company.display_name,
            )
            return None, str(e)

        if response.status_code != 200:
            error = f"HTTP Error: {response.status_code} - {response.reason}"
            if detail := self._get_cis_error(response_xml):
                error += f" - {detail}"
            _logger.warning(
                "CIS rejected the request for %s (company %s): %s",
                self.display_name,
                company.display_name,
                error,
            )
            return None, error
        return response_xml, None

    # -------------------------------------------------------------------------
    # Business flows
    # -------------------------------------------------------------------------

    def _l10n_hr_change_payment_method_type(self, new_payment_method):
        """Ask the CIS to change the payment method of a fiscalized invoice (PromijeniNacPlacZahtjev).

        Only allowed on the day the invoice was fiscalized. Raises a UserError
        when it is refused.
        """
        self.ensure_one()
        if fields.Date.context_today(self, self.l10n_hr_invoice_sending_time) != fields.Date.context_today(self):
            raise UserError(self.env._(
                "Invoice data can only be changed on the same day the invoice was fiscalized."
            ))

        response_xml, error = self._l10n_hr_send_cis_request(
            'l10n_hr_fiscalization.template_invoice_payment_method_change_request',
            'PromijeniNacPlacZahtjev',
            {
                **self._l10n_hr_prepare_fiscalization_request(),
                'payment_method': self._l10n_hr_get_cis_payment_method(self.l10n_hr_old_payment_method_type),
                'changed_payment_method': self._l10n_hr_get_cis_payment_method(new_payment_method),
            },
        )
        if response_xml is None:
            raise UserError(error)
        # The response confirms success or failure only: it never contains a JIR.
        if response_xml.find('.//tns:PromijeniNacPlacOdgovor', namespaces=NAMESPACES) is None:
            raise UserError(self._get_cis_error(response_xml) or self.env._("Unknown error"))

        vals = {'l10n_hr_old_payment_method_type': new_payment_method}
        if timestamp := self._find_text(response_xml, './/tns:DatumVrijeme'):
            vals['l10n_hr_fiscalization_payment_method_change_date'] = self._l10n_hr_datetime_to_odoo(timestamp)
        self.write(vals)

    def _l10n_hr_check_fiscalization_status(self):
        """Check that the CIS holds the same data as the invoice (ProvjeraZahtjev).

        :return: a readable error message, or None when the data matches.
        """
        self.ensure_one()
        if not self._l10n_hr_is_fiscalized():
            return self.env._("Only fiscalized invoices can be checked. Send invoice to Fiscalization first.")

        response_xml, error = self._l10n_hr_send_cis_request(
            'l10n_hr_fiscalization.template_invoice_check_fisicalization_status',
            'ProvjeraZahtjev',
            self._l10n_hr_prepare_fiscalization_request(),
        )
        if response_xml is not None:
            # Collect the errors as "code: message"; v100 means "data is identical".
            blocking_errors = []
            for error_el in response_xml.findall('.//tns:Greska', namespaces=NAMESPACES):
                code = self._find_text(error_el, './/tns:SifraGreske')
                if code and code != 'v100':
                    message = self._find_text(error_el, './/tns:PorukaGreske')
                    blocking_errors.append(f"{code}: {message or ''}".strip())
            if blocking_errors or response_xml.find('.//tns:ProvjeraOdgovor', namespaces=NAMESPACES) is None:
                error = '; '.join(blocking_errors) or "Unknown error"

        return f"Failed: {error}" if error else None

    def l10n_hr_fiscalize_invoice(self):
        """Fiscalize the invoice with the Croatian Tax Authority (RacunZahtjev).

        Once fiscalized, only a changed payment method type can be sent again.
        """
        self.ensure_one()
        _ = self.env._

        if self._l10n_hr_is_fiscalized():
            if self.l10n_hr_payment_method_type == self.l10n_hr_old_payment_method_type:
                raise UserError(_(
                    "Invoice %(invoice)s has already been fiscalized with JIR: %(jir)s",
                    invoice=self.name,
                    jir=self.l10n_hr_fiscalization_jir,
                ))
            self._l10n_hr_change_payment_method_type(self.l10n_hr_payment_method_type)
            return

        request_data = self._l10n_hr_prepare_fiscalization_request()

        response_xml, error = self._l10n_hr_send_cis_request(
            'l10n_hr_fiscalization.template_invoice_fisicalization',
            'RacunZahtjev',
            request_data,
        )
        jir = self._find_text(response_xml, ".//tns:Jir") if response_xml is not None else None
        if not jir:
            error = error or self._get_cis_error(response_xml) or "Unknown error"
            self.write({
                'l10n_hr_fiscalization_status': '1',
                'l10n_hr_fiscalization_error': error,
            })
            raise UserError(_("Fiscalization Error: %s", error))

        _logger.info(
            "Invoice %s fiscalized (company %s), JIR %s",
            self.display_name,
            self.company_id.display_name,
            jir,
        )
        self.write({
            'l10n_hr_fiscalization_status': '0',
            'l10n_hr_fiscalization_jir': jir,
            'l10n_hr_fiscalization_zki': request_data['zki'],
            'l10n_hr_fiscalization_error': False,
            'l10n_hr_old_payment_method_type': self.l10n_hr_payment_method_type,
        })

    def action_check_fiscalization_status(self):
        self.ensure_one()
        error = self._l10n_hr_check_fiscalization_status()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'message': error or self.env._("Invoice is properly fiscalized."),
                'type': 'danger' if error else 'success',
            },
        }
