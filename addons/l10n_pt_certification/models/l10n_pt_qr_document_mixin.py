import re
from collections import defaultdict

import qrcode
import qrcode.image.svg

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_repr
from odoo.tools.misc import format_date

from odoo.addons.l10n_pt_certification.const import (
    L10N_PT_GENERIC_NIF,
    PT_CERTIFICATION_NUMBER,
)
from odoo.addons.l10n_pt_certification.utils import hashing as pt_hash_utils


class L10nPtQrDocumentMixin(models.AbstractModel):
    """
    Signature and QR code of the Portuguese documents that are signed.

    Models implement ``_l10n_pt_get_saft_doc_type``, and name in ``_l10n_pt_hash_field`` the field holding their
    signature (``account.move`` uses core's ``inalterable_hash``). The other hooks have defaults.
    """
    _name = 'l10n_pt.qr.document.mixin'
    _description = "Portuguese AT Document (QR code)"
    _inherit = ['l10n_pt.document.mixin']

    l10n_pt_hashed_on = fields.Datetime(string="Hashed On", readonly=True, copy=False)

    # Field holding the document's signature.
    _l10n_pt_hash_field = 'l10n_pt_inalterable_hash'

    l10n_pt_qr_code_str = fields.Char(
        string="Portuguese QR Code",
        compute='_compute_l10n_pt_qr_code_str',
        store=True,
    )
    l10n_pt_inalterable_hash_short = fields.Char(
        string="Short version of the Portuguese hash",
        compute='_compute_l10n_pt_inalterable_hash_short',
    )

    ####################################
    # ISSUED DOCUMENT LOCK
    ####################################

    def _l10n_pt_issued_locked_fields(self):
        # EXTENDS l10n_pt_certification (mixin)
        return super()._l10n_pt_issued_locked_fields() | {'l10n_pt_hashed_on', 'l10n_pt_qr_code_str'}

    ####################################
    # SIGNATURE
    ####################################

    def _l10n_pt_get_hash_values(self):
        """The values the document is signed over, read by both signing and verification so they cannot drift apart."""
        self.ensure_one()
        return {
            'date': self._l10n_pt_get_document_date(),
            'system_entry_date': self.l10n_pt_hashed_on,
            'document_number': self._l10n_pt_get_document_number(),
            'gross_total': self._l10n_pt_get_gross_total(),
        }

    def _l10n_pt_sign(self, previous_signature):
        """
        Sign ``self`` through the IAP signing service, chained after ``previous_signature`` (without key version),
        and record its SystemEntryDate.

        :return: {record: '$version$signature'}
        """
        self._l10n_pt_unlocked().l10n_pt_hashed_on = fields.Datetime.now()
        docs_to_sign = [{
            'id': record.id,
            # By number, not by date: dates tie routinely (transfers validated together).
            'sorting_key': record._l10n_pt_get_sequence_number(),
            **pt_hash_utils.format_hash_values(record._l10n_pt_get_hash_values()),
            'previous_signature': previous_signature,
        } for record in self]
        return pt_hash_utils.sign_records(self.env, docs_to_sign, self._name)

    ####################################
    # HOOKS (to be implemented by models)
    ####################################

    def _l10n_pt_get_saft_doc_type(self):
        """SAF-T (PT) document type code used in the QR code ``D:`` field."""
        raise NotImplementedError

    def _l10n_pt_get_document_number(self):
        """The document number to sign, apart so that tests can patch it."""
        self.ensure_one()
        return self.l10n_pt_document_number

    def _l10n_pt_get_gross_total(self):
        """The gross total signed: 0 for documents without amounts (e.g. transfers)."""
        return 0.0

    def _l10n_pt_qr_get_totals(self):
        """The ``(N, O)`` amounts (tax total, grand total), formatted for the QR code."""
        self.ensure_one()
        return "0.00", "0.00"

    def _l10n_pt_qr_get_customer(self):
        """The customer of ``B:`` and ``C:``, the SAF-T's ``CustomerTaxID`` (QR code specification v1.1, section 4)."""
        self.ensure_one()
        return self.partner_id

    def _l10n_pt_qr_get_withholding_amount(self):
        """The tax withheld at source, in document currency, for the ``P:`` field."""
        self.ensure_one()
        return 0.0

    def _l10n_pt_qr_rate_date(self):
        """The date whose exchange rate converts the QR amounts to EUR."""
        self.ensure_one()
        return self._l10n_pt_get_document_date()

    ####################################
    # SHARED LOGIC
    ####################################

    def _l10n_pt_get_inalterable_hash(self):
        self.ensure_one()
        return self[self._l10n_pt_hash_field]

    @api.depends(lambda self: (self._l10n_pt_hash_field,))
    def _compute_l10n_pt_inalterable_hash_short(self):
        """
        The 1st, 11th, 21st and 31st characters of the signature. Empty rather than an error when the stored hash
        was altered, so that prints and integrity checks still run.
        """
        for record in self:
            if inalterable_hash := record._l10n_pt_get_inalterable_hash():
                __, hash_str = pt_hash_utils.split_inalterable_hash(inalterable_hash)
                record.l10n_pt_inalterable_hash_short = (
                    hash_str[0] + hash_str[10] + hash_str[20] + hash_str[30] if len(hash_str) > 30 else ''
                )
            else:
                record.l10n_pt_inalterable_hash_short = False

    def _l10n_pt_amount_to_eur(self, amount):
        """A document in another currency is signed, coded in the QR and exported in EUR (Despacho 8632/2014 2.1.7)."""
        self.ensure_one()
        return self.currency_id._convert(
            amount, self.env.ref('base.EUR'), self.company_id, self._l10n_pt_qr_rate_date(),
        )

    def _l10n_pt_qr_format_amount(self, amount):
        """Convert an amount to EUR, with 2 decimals as the SAF-T (PT) requires."""
        self.ensure_one()
        return float_repr(self._l10n_pt_amount_to_eur(amount), 2)

    def _l10n_pt_get_tax_region(self, tax_group):
        """The region a tax is levied in: the company's own for a tax valid in all regions."""
        region = tax_group.l10n_pt_tax_region
        return self.company_id.l10n_pt_region_code if not region or region == 'PT-ALL' else region

    def _l10n_pt_get_tax_details_by_region(self):
        """
        The base and VAT per tax region and category, in document currency, the company's region first (I block).

        :return: {tax_region: {tax_category: {'base': base, 'vat': vat}}}
        """
        self.ensure_one()
        company_region = self.company_id.l10n_pt_region_code
        res = defaultdict(lambda: defaultdict(lambda: {'base': 0.0, 'vat': 0.0}))
        groups = [group for subtotal in self.tax_totals['subtotals'] for group in subtotal['tax_groups']]
        # Browsed together, to share one prefetch.
        tax_groups = self.env['account.tax.group'].browse([group['id'] for group in groups])
        for group, tax_group in zip(groups, tax_groups):
            details = res[self._l10n_pt_get_tax_region(tax_group)][tax_group.l10n_pt_tax_category]
            details['base'] += group['base_amount_currency']
            details['vat'] += group['tax_amount_currency']
        return {
            region: dict(details)
            for region, details in sorted(res.items(), key=lambda item: item[0] != company_region)
        }

    def _l10n_pt_qr_add_tax_details(self, qr_code_dict):
        """
        Add a block (I, J, K) per tax region, with its base and VAT per category, or ``I1:0`` for a document
        without VAT (QR code specification v1.1, sections 3 and 4). The bases not subject to VAT (category ``L``)
        are added up over the regions into ``L:``.
        """
        self.ensure_one()
        details_by_region = self._l10n_pt_get_tax_details_by_region()
        if not details_by_region:
            qr_code_dict['I1'] = "0"
            return
        not_subject_base = 0.0
        for letter, (region, details) in zip('IJK', details_by_region.items()):
            qr_code_dict[f'{letter}1'] = region
            if details.get('E'):
                qr_code_dict[f'{letter}2'] = self._l10n_pt_qr_format_amount(details['E']['base'])
            for i, tax_category in enumerate(('R', 'I', 'N')):
                if category_details := details.get(tax_category):
                    qr_code_dict[f'{letter}{i * 2 + 3}'] = self._l10n_pt_qr_format_amount(category_details['base'])
                    qr_code_dict[f'{letter}{i * 2 + 4}'] = self._l10n_pt_qr_format_amount(category_details['vat'])
            if details.get('L'):
                not_subject_base += details['L']['base']
        if not_subject_base:
            qr_code_dict['L'] = self._l10n_pt_qr_format_amount(not_subject_base)

    def _l10n_pt_verify_prerequisites_qr_code(self):
        """Raise, naming everything missing, if the document lacks what its QR code is built from."""
        self.ensure_one()
        if not self._l10n_pt_country_ok():
            return
        errors = []
        if not self.company_id._l10n_pt_has_valid_vat():
            errors.append(self.env._("- The `VAT` of your company should be defined and match the following format: PT123456789"))
        if not self.l10n_pt_atcud:
            errors.append(self.env._("- The `ATCUD` is not defined. Please verify the AT series"))
        if not self._l10n_pt_get_inalterable_hash():
            errors.append(self.env._("- The `hash` is not defined. You can contact the support"))
        if errors:
            header = self.env._("Some fields required for the generation of the document are missing or invalid. Please verify them:")
            raise UserError("\n".join([header, *errors]))

    def _l10n_pt_qr_common_values(self):
        """The QR code fields every document fills the same way, keyed as in the QR code."""
        self.ensure_one()
        company_vat = re.sub(r'\D', '', self.company_id.vat)
        customer = self._l10n_pt_qr_get_customer()
        return {
            'A': company_vat,
            'B': (customer and customer._l10n_pt_get_vat()) or L10N_PT_GENERIC_NIF,
            'C': customer.country_id.code or 'Desconhecido',
            'E': 'A' if self._l10n_pt_is_cancelled() else 'N',
            'F': format_date(self.env, self._l10n_pt_get_document_date(), date_format='yyyyMMdd'),
            'G': self.l10n_pt_document_number,
            'R': PT_CERTIFICATION_NUMBER,
        }

    @api.depends(lambda self: (self._l10n_pt_hash_field,))
    def _compute_l10n_pt_qr_code_str(self):
        """
        E.g.: A:509445535*B:123456823*C:BE*D:FT*E:N*F:20220103*G:FT 01P2022/1*H:0*I1:PT*I7:325.20*I8:74.80*N:74.80*O:400.00*P:0.00*Q:P0FE*R:2230
        """
        for record in self.filtered(lambda r: (
            r._l10n_pt_country_ok()
            and r._l10n_pt_get_inalterable_hash()
            and not r.l10n_pt_qr_code_str  # Skip if already computed
        )):
            record._l10n_pt_verify_prerequisites_qr_code()
            qr_code_dict = record._l10n_pt_qr_common_values()
            qr_code_dict['D'] = record._l10n_pt_get_saft_doc_type()
            qr_code_dict['H'] = record.l10n_pt_atcud
            record._l10n_pt_qr_add_tax_details(qr_code_dict)
            qr_code_dict['N'], qr_code_dict['O'] = record._l10n_pt_qr_get_totals()
            if withholding_amount := record._l10n_pt_qr_get_withholding_amount():
                qr_code_dict['P'] = record._l10n_pt_qr_format_amount(withholding_amount)
            qr_code_dict['Q'] = record.l10n_pt_inalterable_hash_short
            # Stored unencoded: `_l10n_pt_qr_code_svg` draws it as is.
            record.l10n_pt_qr_code_str = '*'.join(f"{key}:{value}" for key, value in sorted(qr_code_dict.items()))

    def _l10n_pt_qr_code_svg(self):
        """
        The QR code as SVG, to the AT's specification (v1.1, section 2): error correction M, byte mode, version 9 or
        above, quiet zone of 5 modules. To print with the code at least 30 mm wide and the quiet zone 0.25 cm.
        """
        self.ensure_one()
        if not self.l10n_pt_qr_code_str:
            return False
        qr = qrcode.QRCode(version=9, error_correction=qrcode.constants.ERROR_CORRECT_M, border=5)
        # Left to itself, the encoder would pick alphanumeric mode for a string without lowercase letters.
        qr.add_data(qrcode.util.QRData(self.l10n_pt_qr_code_str.encode(), mode=qrcode.util.MODE_8BIT_BYTE))
        qr.make(fit=True)  # version 9, or the smallest above it that holds the string
        return qr.make_image(image_factory=qrcode.image.svg.SvgPathImage).to_string().decode()
