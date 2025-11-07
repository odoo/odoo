import re
from collections import defaultdict

import qrcode
import qrcode.image.svg
from stdnum.pt import nif

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Domain
from odoo.tools import SQL, float_repr
from odoo.tools.misc import format_date

from odoo.addons.l10n_pt_certification.const import (
    L10N_PT_GENERIC_NIF,
    PT_CERTIFICATION_NUMBER,
    PT_DOCUMENT_TYPE_DESIGNATIONS,
)
from odoo.addons.l10n_pt_certification.utils import hashing as pt_hash_utils

# The document number pattern of the SAF-T (PT) XSD (InvoiceNo, DocumentNumber, PaymentRefNo), as is.
L10N_PT_DOCUMENT_NUMBER_RE = r'^[^ ]+ [^/^ ]+/[0-9]+$'
INTEGRITY_HASH_BATCH_SIZE = 1000


def l10n_pt_shared_series_access_error(env, error):
    """
    The error to show instead of ``error``, an access error met while checking a chain of AT series
    shared across branches: the company to select as well. ``ir.rule`` attaches it to the error, as
    ``context``, only when the user may select that company; without it, None.
    """
    suggested_company = (getattr(error, 'context', None) or {}).get('suggested_company')
    if not suggested_company:
        return None
    return UserError(env._(
        "This company has AT Series shared across branches, and other companies also have hashed documents under this series. "
        "To generate the report, please also select %s in the company selector.", suggested_company['display_name']))


class L10nPtDocumentMixin(models.AbstractModel):
    """
    Shared numbering & identity layer for Portuguese documents subject to AT requirements.

    Groups the mechanisms that are common to every AT-regulated document
    (``account.move``, ``account.payment``, ``sale.order``, ``stock.picking``):
    the document type, the AT series, the unique document number, the ATCUD and the print version.

    Models mixing this in must implement the hooks:
      - ``_l10n_pt_get_document_date``: the document's issuing date/datetime.
      - ``_l10n_pt_get_document_type``: the AT type the document is issued as.
    Models that are signed may also override ``_l10n_pt_get_gross_total``, which defaults to 0.
    They must also extend ``l10n_pt_document_type`` with the types they own, via ``selection_add``,
    and list in ``_l10n_pt_document_type_depends`` the fields that determine that type.
    """
    _name = 'l10n.pt.document.mixin'
    _description = "Portuguese AT Document (numbering & identity)"

    # Field holding the document's issuing date, for series-wide aggregates and the date warning.
    # Overridden per model, as `sequence.mixin` does with `_sequence_date_field`.
    _l10n_pt_date_field = "date"

    # Fields whose change may still alter the document type, before the document is issued.
    # Overridden per model, and fed to `_compute_l10n_pt_document_type`'s dynamic `depends`.
    _l10n_pt_document_type_depends = ()

    l10n_pt_document_type = fields.Selection(
        # To be extended by each model with the document types it owns, via `selection_add`.
        selection=[],
        string="PT Document Type",
        compute='_compute_l10n_pt_document_type',
        store=True,
        help="Type of Portuguese document, as recognized by the AT. It selects the AT series, is "
             "encoded in the document number and in the QR code, and is printed on every page.",
    )
    l10n_pt_at_series_id = fields.Many2one(
        comodel_name="l10n_pt.at.series",
        string="AT Series",
        copy=False,
        index='btree_not_null',
    )
    l10n_pt_document_number = fields.Char(
        # Labelled apart from other localizations' document numbers on the same models; the PT views
        # show it as "Document Number".
        string="PT Document Number",
        copy=False,
        # Allocated by `_set_l10n_pt_document_number`; never editable by hand, on any model.
        readonly=True,
        help="Internal identifier for Portuguese documents, made up of the document type code, "
             "the series name, and the number of the document within the series.",
    )
    l10n_pt_atcud = fields.Char(
        string='ATCUD',
        compute='_compute_l10n_pt_atcud',
        store=True,
        help="Unique document code formed by the AT series validation code and the number of the document.",
    )
    l10n_pt_print_version = fields.Selection(
        selection=[
            ('original', 'Original print'),
            ('reprint', 'Reprint'),
        ],
        string="Version of Printed Document",
        copy=False,
    )
    l10n_pt_cancel_reason = fields.Char(
        string="Reason for Cancellation",
        copy=False,
        readonly=True,
        help="Reason given by the user for cancelling this document.",
    )
    # Who issued the document, and when and by whom it was cancelled: the SAF-T (PT) reports the
    # current status of every document with its date and user (Portaria 302/2016 4.1.4.3.2,
    # 4.1.4.3.4, 4.1.4.12; FAQ 2763).
    l10n_pt_issue_user_id = fields.Many2one(
        comodel_name='res.users',
        string="Issued By",
        copy=False,
        readonly=True,
        help="User who issued this document, i.e. gave it its number.",
    )
    # The SystemEntryDate of a document that is not signed (a receipt); signed ones record it when signed.
    l10n_pt_issued_on = fields.Datetime(string="Issued On", copy=False, readonly=True)
    l10n_pt_cancel_date = fields.Datetime(string="Cancelled On", copy=False, readonly=True)
    l10n_pt_cancel_user_id = fields.Many2one(
        comodel_name='res.users',
        string="Cancelled By",
        copy=False,
        readonly=True,
    )
    l10n_pt_show_future_date_warning = fields.Boolean(compute='_compute_l10n_pt_show_future_date_warning')
    l10n_pt_at_series_missing_at_code = fields.Boolean(
        string='AT Series missing validation code',
        compute='_compute_l10n_pt_at_series_missing_at_code',
        help="The AT Series used does not have a validation code. It must be registered with the AT before sending/printing.",
    )

    ####################################
    # HOOKS (to be implemented by models)
    ####################################

    def _l10n_pt_country_ok(self):
        """Whether the record requires Portuguese AT handling."""
        self.ensure_one()
        return self.company_id.account_fiscal_country_id.code == 'PT'

    def _l10n_pt_get_document_date(self):
        """The document's issuing date/datetime (move.date, sale.date_order, picking.date_done, ...)."""
        raise NotImplementedError

    def _l10n_pt_get_document_type(self):
        """
        The AT document type this record is issued as, taken from the model's own selection.

        Only called for records that pass ``_l10n_pt_country_ok`` and are not issued yet.
        """
        raise NotImplementedError

    def _l10n_pt_is_cancelled(self):
        """Whether the document is cancelled (annulled), as its prints and QR code must say."""
        self.ensure_one()
        return self.state == 'cancel'

    def _l10n_pt_document_is_open(self):
        """Whether the document can still be edited, i.e. a date warning is still actionable."""
        self.ensure_one()
        return self.state == 'draft'

    def _l10n_pt_get_document_number(self):
        """The document number to be signed. Split out to allow patching in tests."""
        self.ensure_one()
        return self.l10n_pt_document_number

    def _l10n_pt_is_numbered(self):
        """
        Whether the document holds its number in its series, issued or not. A model that takes the
        number before issuing the document (an invoice, see ``account.move``) extends it.
        """
        self.ensure_one()
        return bool(self.l10n_pt_document_number)

    @api.model
    def _l10n_pt_numbered_domain(self):
        """The domain of the documents that hold their number in their series: see ``_l10n_pt_is_numbered``."""
        return Domain('l10n_pt_document_number', '!=', False)

    def _l10n_pt_get_gross_total(self):
        """Gross total signed in the hash (0 for documents without a monetary total, e.g. transfers)."""
        return 0.0

    ####################################
    # SHARED LOGIC
    ####################################

    @api.depends(lambda self: self._l10n_pt_document_type_depends)
    def _compute_l10n_pt_document_type(self):
        for record in self:
            current_type = record.l10n_pt_document_type
            if current_type and record._l10n_pt_is_numbered():
                record.l10n_pt_document_type = current_type
            elif record._l10n_pt_country_ok():
                record.l10n_pt_document_type = record._l10n_pt_get_document_type()
            else:
                record.l10n_pt_document_type = False

    def _l10n_pt_series_document_types(self):
        """
        AT series document types owned by this model.

        Defaults to the model's own ``l10n_pt_document_type`` selection, which each module extends
        in lockstep with ``l10n_pt.at.series.document_type``.
        """
        return self._fields['l10n_pt_document_type'].get_values(self.env)

    @api.depends('l10n_pt_document_number')
    def _compute_l10n_pt_atcud(self):
        for record in self:
            if record._l10n_pt_country_ok() and not record.l10n_pt_atcud and record.l10n_pt_document_number:
                # The sequential number is the sequence of numeric characters right after the "/" of
                # the document number, leading zeros included (Portaria 195/2020 art. 3(3)): the QR code
                # specification's FT AB2019/0035 has ATCUD CSDF7T5H-0035.
                sequence = record.l10n_pt_document_number.rsplit('/', 1)[-1]
                record.l10n_pt_atcud = f"{record.l10n_pt_at_series_id._get_at_code()}-{sequence}"
            else:
                record.l10n_pt_atcud = record.l10n_pt_atcud or False

    @api.depends('l10n_pt_at_series_id.at_code')
    def _compute_l10n_pt_at_series_missing_at_code(self):
        for record in self:
            record.l10n_pt_at_series_missing_at_code = (
                record._l10n_pt_country_ok()
                and record.l10n_pt_at_series_id
                and not record.l10n_pt_at_series_id.at_code
            )

    def _l10n_pt_assign_document_number(self, number):
        """Store a freshly allocated number. Overridden where the number also lives elsewhere."""
        self.ensure_one()
        self.l10n_pt_document_number = number

    def _set_l10n_pt_document_number(self):
        """
        Allocate the next document number of the AT series, in chronological order.

        Allocating consumes a ``no_gap`` sequence, so it is deliberately an explicit action rather
        than a compute: it must happen once, at the exact point the document is issued.
        """
        records = self.filtered(
            lambda r: r._l10n_pt_country_ok() and r.l10n_pt_at_series_id and not r._l10n_pt_is_numbered(),
        )
        records.company_id._l10n_pt_check_company_vat()
        records._l10n_pt_take_series_numbers()
        records._l10n_pt_record_issue()
        self._check_l10n_pt_document_number()

    def _l10n_pt_take_series_numbers(self):
        """
        Take the next numbers of the AT series of ``self``, in chronological order, and hand each to
        ``_l10n_pt_assign_document_number``.
        """
        # A number makes the document issued, and its ATCUD needs the series' AT validation code.
        if series_without_code := self.l10n_pt_at_series_id.filtered(lambda s: not s.at_code):
            raise series_without_code[:1]._l10n_pt_missing_at_code_warning()
        self.company_id._l10n_pt_check_system_clock()
        # `sorted` is stable, so pre-sorting on `id` deterministically breaks ties between documents
        # sharing a date. Documents with no date yet (a transport document is numbered before it
        # moves) keep that `id` order.
        records = self.sorted('id')
        undated = records.filtered(lambda r: not r._l10n_pt_get_document_date())
        ordered = list((records - undated).sorted(key=lambda r: r._l10n_pt_get_document_date())) + list(undated)
        for record in ordered:
            # sudo: numbering is the module's act, whoever triggers the issue, e.g. the customer opening
            # a quotation's portal page as the public user, who has no access to sequences.
            record._l10n_pt_assign_document_number(
                record.l10n_pt_at_series_id._l10n_pt_get_document_number_sequence().sudo().next_by_id(),
            )

    def _l10n_pt_get_product_templates(self):
        """The products the documents of ``self`` hold, as templates; none by default (e.g. a receipt)."""
        return self.env['product.template']

    def _l10n_pt_record_issue(self):
        """
        Record who issued the documents of ``self``, and when. The issuer is the SAF-T's SourceID, a
        person who authenticated (Portaria 3(c)): the user issuing them or, when that is no internal
        person -- the superuser of an online payment's post-processing, of a mail or a cron; the portal
        or public user of a customer's request -- each document's responsible person
        (`_l10n_pt_get_responsible_issuer`). With none, the acting user is recorded.
        """
        issuer = self.env['res.users'].browse(self.env.context.get('l10n_pt_issue_user_id')) or self.env.user
        issued_on = fields.Datetime.now()
        for user, records in self._l10n_pt_grouped_by_person(issuer).items():
            records.write({'l10n_pt_issue_user_id': user.id, 'l10n_pt_issued_on': issued_on})
            records._l10n_pt_freeze_product_names(user)
            records._l10n_pt_name_products_in_labels()

    def _l10n_pt_name_products_in_labels(self):
        """
        Label the lines of the documents of ``self`` by their products' names, now settled, before the
        documents are printed and locked (`l10n.pt.priced.line.mixin._l10n_pt_name_product_in_label`).
        None by default: a transfer's slip prints the product apart from its description.
        """
        return

    def _l10n_pt_freeze_product_names(self, user):
        """
        From its first issued Portuguese document on, a product keeps one name for Portugal (Despacho
        8632/2014 3.3.5): give the products of the documents of ``self``, issued by ``user``, their name
        in Portuguese, else in the language of ``user``, else of the document's company, else in English.
        Only issuing counts: a posted invoice is not issued yet, and one reset to draft never was, since
        an issued invoice cannot be reset (`account.move.button_draft`).
        """
        for company, records in self.grouped('company_id').items():
            # sudo: the languages are read whoever triggers the issue, e.g. the public user of a portal page.
            langs = [user.sudo().lang, company.sudo().partner_id.lang]
            records._l10n_pt_get_product_templates()._l10n_pt_freeze_name(langs)

    def _l10n_pt_grouped_by_person(self, user):
        """
        ``self`` grouped by the person to record as acting on them, the SAF-T's SourceID of an issue or
        a cancellation (Portaria 3(c)): ``user`` if an internal person, else each document's responsible
        person (`_l10n_pt_get_responsible_issuer`), else ``user``.
        """
        if self._l10n_pt_is_person(user):
            return {user: self} if self else {}
        return self.grouped(lambda r: r._l10n_pt_get_responsible_issuer() or user)

    @api.model
    def _l10n_pt_is_person(self, user):
        """Whether ``user`` is an internal person, who can be recorded as a document's issuer."""
        return bool(user) and not user._is_superuser() and user._is_internal()

    def _l10n_pt_get_responsible_issuer(self):
        """
        The internal person answering for the document when no person issues or cancels it
        (`_l10n_pt_grouped_by_person`), or no user. To override per model.
        """
        self.ensure_one()
        return self.env['res.users']

    def _l10n_pt_first_person(self, users):
        """The first of ``users`` who is an internal person, or no user."""
        return next((user for user in users if self._l10n_pt_is_person(user)), self.env['res.users'])

    def _l10n_pt_record_cancellation(self):
        """
        Record when and by whom the issued documents of ``self`` were cancelled: the cancelling user, or
        each document's responsible person when no person cancels it, as for its issuer.
        """
        cancelled = self.filtered(lambda r: r.l10n_pt_document_number and r._l10n_pt_country_ok())
        cancel_date = fields.Datetime.now()
        for user, records in cancelled._l10n_pt_grouped_by_person(self.env.user).items():
            records.write({'l10n_pt_cancel_date': cancel_date, 'l10n_pt_cancel_user_id': user.id})

    def _l10n_pt_get_first_print_copy_labels(self):
        """The copies the document's first print is made of, by their print-version label."""
        self.ensure_one()
        return ['Original']

    def _l10n_pt_get_document_type_designation(self):
        """The document type as printed: its AT designation, in Portuguese whatever the language."""
        self.ensure_one()
        return PT_DOCUMENT_TYPE_DESIGNATIONS.get(self.l10n_pt_document_type, '')

    def _l10n_pt_get_sequence_number(self):
        """The document's position within its series -- the order the signature chain must follow."""
        self.ensure_one()
        return int(self.l10n_pt_document_number.split('/')[-1])

    def _check_l10n_pt_document_number(self):
        for record in self.filtered(lambda r: r._l10n_pt_country_ok() and r.l10n_pt_at_series_id):
            number = record.l10n_pt_document_number
            if number and not re.match(L10N_PT_DOCUMENT_NUMBER_RE, number):
                raise ValidationError(self.env._(
                    "The document number (%s) is invalid. It must start with the internal code "
                    "of the document type, a space, the name of the series followed by a slash and the number of the "
                    "document within the series (e.g. NE 2025A/1). Please check if the series selected fulfill these "
                    "requirements.", number,
                ))

    def _l10n_pt_update_print_version(self):
        """Count a print of the documents of ``self``: the first is the Original, every other a reprint."""
        for record in self.filtered(lambda r: r._l10n_pt_country_ok()):
            record.l10n_pt_print_version = 'reprint' if record.l10n_pt_print_version else 'original'

    @api.depends(lambda self: ('state', self._l10n_pt_date_field))
    def _compute_l10n_pt_show_future_date_warning(self):
        """
        No other document may be issued with the current or previous date within the same series as
        a document issued in the future, so warn as soon as a future date is entered.
        """
        today = fields.Date.today()
        for record in self:
            document_date = record._l10n_pt_country_ok() and record._l10n_pt_get_document_date()
            record.l10n_pt_show_future_date_warning = bool(
                document_date
                and record._l10n_pt_document_is_open()
                and fields.Date.to_date(document_date) > today,
            )

    def _check_l10n_pt_dates(self):
        """
        According to the Portuguese tax authority:
        "When the document issuing date is later than the current date, or superior than the date on the system,
        no other document may be issued with the current or previous date within the same series"

        Documents therefore have to be issued in chronological order within their series: a document may
        never be dated before the latest document already issued in the same series.
        """
        records = self.filtered(lambda r: r._l10n_pt_country_ok() and r.l10n_pt_at_series_id)
        series = records.l10n_pt_at_series_id
        if not series:
            return

        # A document occupies a position in its series as soon as it is numbered; cancelled documents
        # keep the number they consumed, so they still count towards the series' latest date.
        # sudo: the series' chronology must be evaluated over every document it contains, regardless
        # of which companies the current user has selected.
        max_date_per_series = dict(self.env[self._name].sudo()._read_group(
            domain=[
                ('l10n_pt_at_series_id', 'in', series.ids),
                *self._l10n_pt_numbered_domain(),
                # Exclude the documents being checked, so the rule holds whether they are numbered
                # before or after the check.
                ('id', 'not in', records.ids),
            ],
            groupby=['l10n_pt_at_series_id'],
            aggregates=[f'{self._l10n_pt_date_field}:max'],
        ))

        for record in records:
            max_document_date = max_date_per_series.get(record.l10n_pt_at_series_id)
            document_date = record._l10n_pt_get_document_date()
            if max_document_date and document_date and document_date < max_document_date:
                raise UserError(self.env._(
                    "You cannot issue a document dated earlier than the last document issued in this "
                    "AT series (%(series)s).",
                    series=record.l10n_pt_at_series_id.display_name,
                ))

    def _check_l10n_pt_at_series_id(self):
        for record in self.filtered(lambda r: r._l10n_pt_country_ok()):
            if not record.l10n_pt_at_series_id:
                raise UserError(self.env._("Please select a series for this document."))
            series = record.l10n_pt_at_series_id
            if record.l10n_pt_document_type and record.l10n_pt_document_type != series.document_type:
                raise UserError(self.env._("The series does not match the document type."))
            record_date = fields.Date.to_date(record._l10n_pt_get_document_date())
            if not series.active or not series._l10n_pt_is_valid_on(record_date):
                raise UserError(self.env._("An inactive series cannot be used."))

    @api.ondelete(at_uninstall=False)
    def _unlink_except_l10n_pt_issued(self):
        # An issued document stays in the database, annulled ones included, so that its series has
        # no gap (DL 28/2019 art. 7(4)-(5), Despacho 8632/2014 1.9). Core leaves some of them
        # deletable: an unsigned cancelled invoice, any receipt, a quotation.
        # A draft invoice that took its number may be deleted: it leaves a gap, which blocks issuing
        # the later invoices of its series until they are resequenced (`account.move._l10n_pt_issue`).
        if issued := self.filtered(lambda r: r.l10n_pt_document_number and r._l10n_pt_country_ok()):
            raise UserError(self.env._(
                "Documents issued in Portugal cannot be deleted (%(documents)s). Cancel them instead: "
                "a cancelled document stays in its series.",
                documents=issued.mapped('l10n_pt_document_number'),
            ))


class L10nPtQrDocumentMixin(models.AbstractModel):
    """
    Shared QR-code layer for Portuguese documents that carry a signature.

    Every AT-regulated document prints an informational QR code built from the same fields, and the
    signature's short form is one of them (``Q:``). Which field holds that signature differs:
    ``sale.order`` and ``stock.picking`` sign into ``l10n_pt_inalterable_hash``, while
    ``account.move`` rides core accounting's ``inalterable_hash``. ``_l10n_pt_hash_field`` names it.

    Models mixing this in must implement:
      - ``_l10n_pt_get_saft_doc_type``: the SAF-T (PT) type code printed in ``D:``.
    They may override:
      - ``_l10n_pt_qr_get_customer``: the customer of ``B:`` and ``C:``, the document's partner by default.
      - ``_l10n_pt_qr_get_totals``: the ``N:`` and ``O:`` amounts, 0 by default.
      - ``_l10n_pt_get_tax_details_by_region``: the base and VAT per tax region and category,
        filled from ``tax_totals`` by default and overridden to nothing by documents that carry
        no amounts.
      - ``_l10n_pt_qr_get_withholding_amount``: the ``P:`` amount, 0 by default.
      - ``_l10n_pt_qr_rate_date``: the date whose exchange rate converts amounts to EUR.
    """
    _name = 'l10n.pt.qr.document.mixin'
    _description = "Portuguese AT Document (QR code)"
    _inherit = ['l10n.pt.document.mixin']

    # Indexed for the latest SystemEntryDate, read before issuing any document (`_l10n_pt_check_system_clock`).
    l10n_pt_hashed_on = fields.Datetime(string="Hashed On", readonly=True, copy=False, index='btree_not_null')

    # Field holding the document's signature. Overridden per model, as `_l10n_pt_date_field` is.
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
    # SIGNATURE
    ####################################

    def _l10n_pt_get_hash_values(self):
        """
        The exact values this document is signed over.

        Signing and verification both read this, so they cannot drift apart: changing what a
        document is signed over means changing it here, which changes both sides at once. Rendering
        the values into the signed message is ``pt_hash_utils.format_hash_values``, equally shared.
        """
        self.ensure_one()
        return {
            'date': self._l10n_pt_get_document_date(),
            'system_entry_date': self.l10n_pt_hashed_on,
            'document_number': self._l10n_pt_get_document_number(),
            'gross_total': self._l10n_pt_get_gross_total(),
        }

    def _l10n_pt_sign(self, previous_signature):
        """
        Sign the documents of ``self`` through the IAP signing service, in chain after
        ``previous_signature`` (the bare signature of the document before them), and record their
        SystemEntryDate. Shared by the signed documents and ``account.move``.

        :return: {record: signature}
        """
        self.l10n_pt_hashed_on = fields.Datetime.now()
        docs_to_sign = [{
            'id': record.id,
            # The chain follows the series' numbering, not the document date: dates tie routinely
            # (a batch of transfers validated together shares one `date_done`).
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

    def _l10n_pt_qr_get_totals(self):
        """The ``(N, O)`` amounts (tax total, grand total), formatted for the QR code."""
        self.ensure_one()
        return "0.00", "0.00"

    def _l10n_pt_qr_get_customer(self):
        """
        The customer whose NIF and country the QR code holds in ``B:`` and ``C:``: the SAF-T's
        ``CustomerTaxID`` of the document (QR code specification v1.1, section 4).
        """
        self.ensure_one()
        return self.partner_id

    def _l10n_pt_qr_get_withholding_amount(self):
        """The tax withheld at source on the document, in document currency, for the ``P:`` field."""
        self.ensure_one()
        return 0.0

    def _l10n_pt_qr_rate_date(self):
        """
        The date whose exchange rate converts the QR amounts to EUR.

        Defaults to the document date, which is also what the signature and the ``F:`` field use.
        """
        self.ensure_one()
        return self._l10n_pt_get_document_date()

    ####################################
    # SHARED LOGIC
    ####################################

    def _l10n_pt_get_inalterable_hash(self):
        """The document's signature, wherever this model happens to keep it."""
        self.ensure_one()
        return self[self._l10n_pt_hash_field]

    @api.depends(lambda self: (self._l10n_pt_hash_field,))
    def _compute_l10n_pt_inalterable_hash_short(self):
        """
        The 1st, 11th, 21st and 31st characters of the signature, as printed and coded in the QR code.
        A signature not of the form ``$version$signature`` (altered data) gives an empty one rather
        than an error, so that whatever reads it (prints, integrity checks) still runs.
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
        """
        Convert an amount to EUR at the rate of `_l10n_pt_qr_rate_date`. A document in another
        currency is signed, coded in the QR and exported in EUR (Despacho 8632/2014 2.1.7), all
        converted here.
        """
        self.ensure_one()
        return self.currency_id._convert(
            amount, self.env.ref('base.EUR'), self.company_id, self._l10n_pt_qr_rate_date(),
        )

    def _l10n_pt_qr_format_amount(self, amount):
        """Convert an amount to EUR, and format it to 2 decimals as SAF-T (PT) requires."""
        self.ensure_one()
        return float_repr(self._l10n_pt_amount_to_eur(amount), 2)

    def _l10n_pt_get_tax_region(self, tax_group):
        """The region a tax of ``tax_group`` is levied in: a tax valid in all regions (PT, PT-AC,
        PT-MA) is levied in the company's own."""
        region = tax_group.l10n_pt_tax_region
        return self.company_id.l10n_pt_region_code if not region or region == 'PT-ALL' else region

    def _l10n_pt_get_tax_details_by_region(self):
        """
        The document's base and VAT amounts, per tax region and AT tax category, in document
        currency. The company's own region comes first, as the QR code's I block.

        :return: {tax_region: {tax_category: {'base': base, 'vat': vat}}}
        """
        self.ensure_one()
        company_region = self.company_id.l10n_pt_region_code
        res = defaultdict(lambda: defaultdict(lambda: {'base': 0.0, 'vat': 0.0}))
        groups = [group for subtotal in self.tax_totals['subtotals'] for group in subtotal['tax_groups']]
        # Browsed together, the tax groups share one prefetch: their regions and categories are read at once.
        tax_groups = self.env['account.tax.group'].browse([group['id'] for group in groups])
        for group, tax_group in zip(groups, tax_groups):
            details = res[self._l10n_pt_get_tax_region(tax_group)][tax_group.l10n_pt_tax_category]
            details['base'] += group['base_amount_currency']
            details['vat'] += group['tax_amount_currency']
        # `sorted` is stable: the other regions keep the order of the tax groups.
        return {
            region: dict(details)
            for region, details in sorted(res.items(), key=lambda item: item[0] != company_region)
        }

    def _l10n_pt_qr_add_tax_details(self, qr_code_dict):
        """
        Add one block per tax region to the QR code: its region, then its base and VAT per tax
        category, in the I, J and K blocks; a document without VAT has the single entry ``I1:0``
        (QR code specification v1.1, sections 3 and 4). Tax groups know three regions (PT, PT-AC,
        PT-MA), the three blocks the QR code has room for. The bases not subject to VAT (category
        ``L``, see ``PT_QR_NOT_SUBJECT_EXEMPTION_REASONS``) are added up over the regions into
        ``L:``.
        """
        self.ensure_one()
        details_by_region = self._l10n_pt_get_tax_details_by_region()
        if not details_by_region:
            qr_code_dict['I1:'] = "0*"
            return
        not_subject_base = 0.0
        for letter, (region, details) in zip('IJK', details_by_region.items()):
            qr_code_dict[f'{letter}1:'] = f"{region}*"
            if details.get('E'):
                qr_code_dict[f'{letter}2:'] = f"{self._l10n_pt_qr_format_amount(details['E']['base'])}*"
            for i, tax_category in enumerate(('R', 'I', 'N')):
                if category_details := details.get(tax_category):
                    qr_code_dict[f'{letter}{i * 2 + 3}:'] = f"{self._l10n_pt_qr_format_amount(category_details['base'])}*"
                    qr_code_dict[f'{letter}{i * 2 + 4}:'] = f"{self._l10n_pt_qr_format_amount(category_details['vat'])}*"
            if details.get('L'):
                not_subject_base += details['L']['base']
        if not_subject_base:
            qr_code_dict['L:'] = f"{self._l10n_pt_qr_format_amount(not_subject_base)}*"

    def _l10n_pt_verify_prerequisites_qr_code(self):
        """
        Raise if the document lacks what its QR code is built from (a valid NIF of its company, its
        ATCUD and its signature), naming everything that is missing.
        """
        self.ensure_one()
        if not self._l10n_pt_country_ok():
            return
        company_vat = self.company_id.vat
        company_vat_ok = company_vat and nif.is_valid(company_vat)
        hash_value = self._l10n_pt_get_inalterable_hash()
        atcud = self.l10n_pt_atcud
        if company_vat_ok and hash_value and atcud:
            return
        errors = [self.env._("Some fields required for the generation of the document are missing or invalid. Please verify them:")]
        if not company_vat_ok:
            errors.append(self.env._("- The `VAT` of your company should be defined and match the following format: PT123456789"))
        if not atcud:
            errors.append(self.env._("- The `ATCUD` is not defined. Please verify the AT series"))
        if not hash_value:
            errors.append(self.env._("- The `hash` is not defined. You can contact the support"))
        raise UserError("\n".join(errors))

    def _l10n_pt_qr_common_values(self):
        """
        The QR code fields every Portuguese document fills the same way, keyed as in the QR code:
        the NIFs of the company and the customer, the customer's country, the status, the date and
        the number of the document, and the certificate number.
        """
        self.ensure_one()
        company_vat = re.sub(r'\D', '', self.company_id.vat)
        customer = self._l10n_pt_qr_get_customer()
        return {
            'A:': f"{company_vat}*",
            'B:': f"{(customer and customer._l10n_pt_get_vat()) or L10N_PT_GENERIC_NIF}*",
            'C:': f"{customer.country_id.code if customer and customer.country_id else 'Desconhecido'}*",
            'E:': f"{'A' if self._l10n_pt_is_cancelled() else 'N'}*",
            'F:': f"{format_date(self.env, self._l10n_pt_get_document_date(), date_format='yyyyMMdd')}*",
            'G:': f"{self.l10n_pt_document_number}*",
            'R:': f"{PT_CERTIFICATION_NUMBER}",
        }

    @api.depends(lambda self: (self._l10n_pt_hash_field,))
    def _compute_l10n_pt_qr_code_str(self):
        """
        Generate the informational QR code for Portugal.
        E.g.: A:509445535*B:123456823*C:BE*D:FT*E:N*F:20220103*G:FT 01P2022/1*H:0*I1:PT*I7:325.20*I8:74.80*N:74.80*O:400.00*P:0.00*Q:P0FE*R:2230
        """
        for record in self.filtered(lambda r: (
            r._l10n_pt_country_ok()
            and r._l10n_pt_get_inalterable_hash()
            and not r.l10n_pt_qr_code_str  # Skip if already computed
        )):
            record._l10n_pt_verify_prerequisites_qr_code()
            qr_code_dict = record._l10n_pt_qr_common_values()
            qr_code_dict['D:'] = f"{record._l10n_pt_get_saft_doc_type()}*"
            qr_code_dict['H:'] = f"{record.l10n_pt_atcud}*"
            record._l10n_pt_qr_add_tax_details(qr_code_dict)
            n_amount, o_amount = record._l10n_pt_qr_get_totals()
            qr_code_dict['N:'] = f"{n_amount}*"
            qr_code_dict['O:'] = f"{o_amount}*"
            if withholding_amount := record._l10n_pt_qr_get_withholding_amount():
                qr_code_dict['P:'] = f"{record._l10n_pt_qr_format_amount(withholding_amount)}*"
            qr_code_dict['Q:'] = f"{record.l10n_pt_inalterable_hash_short}*"
            # Stored unencoded, as the content the QR code encodes (`_l10n_pt_qr_code_svg` draws it as
            # is): it is URL-encoded only where it goes into a URL.
            record.l10n_pt_qr_code_str = ''.join(f"{key}{value}" for key, value in sorted(qr_code_dict.items()))

    def _l10n_pt_qr_code_svg(self):
        """
        The document's QR code as an SVG image, drawn to the AT's QR specification (v1.1, section 2):
        error correction M, byte mode, version 9 or above. The image is the code and a quiet zone of
        5 modules, no more: whoever prints it sizes it so that the code is at least 30 mm wide and
        the quiet zone at least 0.25 cm.
        """
        self.ensure_one()
        if not self.l10n_pt_qr_code_str:
            return False
        qr = qrcode.QRCode(version=9, error_correction=qrcode.constants.ERROR_CORRECT_M, border=5)
        # Byte mode whatever the characters: left to itself, the encoder would pick alphanumeric
        # mode for a string without lowercase letters
        qr.add_data(qrcode.util.QRData(self.l10n_pt_qr_code_str.encode(), mode=qrcode.util.MODE_8BIT_BYTE))
        qr.make(fit=True)  # version 9, or the smallest above it that holds the string
        return qr.make_image(image_factory=qrcode.image.svg.SvgPathImage).to_string().decode()


class L10nPtHashedDocumentMixin(models.AbstractModel):
    """
    Shared signing & QR-code layer for Portuguese documents that must be cryptographically
    secured (``sale.order`` and ``stock.picking``; ``account.move`` keeps riding the base
    ``account`` hashing framework and is intentionally not built on this mixin).

    On top of the numbering and QR layers, this groups: the inalterability hash (RSA signature
    chained with the previous document), the write-lock protecting hashed fields, the batch signing
    routine and the chain-walking integrity report.

    Models mixing this in must implement, in addition to ``_l10n_pt_get_document_date``:
      - ``_l10n_pt_document_label``: how the integrity report names this document family.
    They may override the hooks ``_l10n_pt_get_gross_total``, ``_l10n_pt_post_hash_hook`` and
    ``_l10n_pt_series_domain``, plus those of ``l10n.pt.qr.document.mixin``.
    """
    _name = 'l10n.pt.hashed.document.mixin'
    _description = "Portuguese AT Document (signed & QR code)"
    _inherit = ['l10n.pt.qr.document.mixin']

    l10n_pt_inalterable_hash = fields.Char(string="Inalterability Hash", readonly=True, copy=False)
    # The chain follows this integer, never the document-number string, which sorts .../100000
    # before .../99999 (`account.move` chains on core's `sequence_number` instead).
    l10n_pt_sequence_number = fields.Integer(
        string="Number in Series",
        compute='_compute_l10n_pt_sequence_number',
        store=True,
        copy=False,
    )

    _l10n_pt_series_sequence_idx = models.Index('(l10n_pt_at_series_id, l10n_pt_sequence_number)')

    ####################################
    # HOOKS (to be implemented by models)
    ####################################

    def _l10n_pt_series_domain(self, at_series):
        """The records of this model that ``at_series`` numbers: one signature chain."""
        return [('l10n_pt_at_series_id', '=', at_series.id)]

    def _l10n_pt_post_hash_hook(self):
        """Per-recordset action to run right after the hash has been assigned."""

    @api.depends('l10n_pt_document_number')
    def _compute_l10n_pt_sequence_number(self):
        for record in self:
            record.l10n_pt_sequence_number = record._l10n_pt_get_sequence_number() if record.l10n_pt_document_number else 0

    ####################################
    # WRITE LOCK
    ####################################

    def _l10n_pt_protected_fields(self):
        """Fields that cannot be modified once the document is hashed."""
        return self._get_integrity_hash_fields() + ['l10n_pt_inalterable_hash', 'l10n_pt_at_series_id']

    def write(self, vals):
        for record in self.filtered(lambda r: r._l10n_pt_country_ok() and r.l10n_pt_inalterable_hash):
            violated_fields = set(vals).intersection(record._l10n_pt_protected_fields())
            if violated_fields:
                raise UserError(self.env._(
                    "This document is protected by a hash. "
                    "Therefore, you cannot edit the following fields: %s.",
                    [field['string'] for field in self.fields_get(violated_fields, ['string']).values()],
                ))
        return super().write(vals)

    ####################################
    # HASH
    ####################################

    def _get_integrity_hash_fields(self):
        """The signed fields of a PT document, locked once it is hashed; models add their own."""
        if not self._l10n_pt_country_ok():
            return []
        return ['l10n_pt_hashed_on', 'name', 'l10n_pt_document_number']

    def _calculate_hashes(self, previous_hash=None):
        if not self or not self[0]._l10n_pt_country_ok():
            return {}
        return self._l10n_pt_sign(previous_hash)

    def _l10n_pt_compute_missing_hashes(self, company=None):
        """
        Compute the hash/ATCUD for all records that do not have one yet
        (because they were not printed/previewed yet).

        Called on records (a print, a send), it signs the series of each record's own company,
        whichever company is active; called on the model, those of ``company``, the active one by
        default.
        """
        companies = company or self.company_id or self.env.company
        # sudo: a series shared across branches is one chain: documents of companies the user may
        # not access are numbered and signed with the others, and the last signature is read from them.
        documents = self.sudo()
        for at_series in self._l10n_pt_get_companies_series(companies):
            series_domain = Domain(self._l10n_pt_series_domain(at_series))
            # Numbering is what issues a document: unnumbered drafts stay out of the chain.
            records = documents.search(
                series_domain & Domain('l10n_pt_document_number', '!=', False) & Domain('l10n_pt_inalterable_hash', '=', False),
                order='l10n_pt_sequence_number',
            )
            if not records:
                continue

            records._set_l10n_pt_document_number()

            previous_record = documents.search(
                Domain(self._l10n_pt_chain_domain(at_series)), order='l10n_pt_sequence_number desc', limit=1,
            )
            __, previous_hash = pt_hash_utils.split_inalterable_hash(previous_record.l10n_pt_inalterable_hash)
            records_hashes = records._calculate_hashes(previous_hash)
            for record, l10n_pt_inalterable_hash in records_hashes.items():
                record.l10n_pt_inalterable_hash = l10n_pt_inalterable_hash
            self.browse([record.id for record in records_hashes])._l10n_pt_post_hash_hook()

    def _l10n_pt_get_companies_series(self, companies):
        """The AT series of this model's document types that any of ``companies`` may use, expired ones included."""
        # `active` on l10n_pt.at.series is a validity window (date_end >= today), not an archive
        # flag, but the ORM still injects it into every search. Expired series must stay visible
        # here: documents issued before a series ended still have to be signed and verified.
        at_series_model = self.env['l10n_pt.at.series'].with_context(active_test=False)
        return at_series_model.search(
            Domain.OR(at_series_model._l10n_pt_company_domain(company) for company in companies)
            & Domain('document_type', 'in', self._l10n_pt_series_document_types()),
        )

    ####################################
    # INTEGRITY REPORT
    ####################################

    def _l10n_pt_chain_domain(self, at_series):
        """The hashed records of ``at_series`` that make up this model's signature chain."""
        return [*self._l10n_pt_series_domain(at_series), ('l10n_pt_inalterable_hash', '!=', False)]

    def _l10n_pt_document_label(self, at_series):
        """
        How this document family is named in the integrity report, as
        ``(singular, plural, sentence_plural)``, translated -- e.g. ``("sales order", "sales orders", "Sales Orders")``.

        A series can hold more than one family on the same model (a ``sale.order`` is a quotation or
        a sales order depending on its series), hence the argument.
        """
        raise NotImplementedError

    def _l10n_pt_verify_hashed_document(self, record, previous_hash, public_keys):
        """
        Whether ``record``'s signature still matches the values it was signed over, under the key
        version stored in its hash.

        :param public_keys: {key version: public key}, as ``get_public_keys`` returns them
        """
        __, previous_hash = pt_hash_utils.split_inalterable_hash(previous_hash)
        try:
            public_key = pt_hash_utils.get_public_key(public_keys, record.l10n_pt_inalterable_hash)
            if not public_key:
                return False
            message = pt_hash_utils.get_message_to_hash(record._l10n_pt_get_hash_values(), previous_hash)
            return pt_hash_utils.verify_integrity(message, record.l10n_pt_inalterable_hash, public_key)
        except AccessError as e:
            if shared_series_error := l10n_pt_shared_series_access_error(self.env, e):
                raise shared_series_error from e
            raise

    def _l10n_pt_check_hash_integrity(self, company):
        """
        Walk every AT series chain of this model for ``company`` and report each one's integrity.

        Shared by every signed document family: only the records of a series (``_l10n_pt_series_domain``)
        and the wording (``_l10n_pt_document_label``) differ. Called from the per-model entry points on
        ``res.company``.
        """
        self.env[self._name]._l10n_pt_compute_missing_hashes(company)

        results = []

        # The public keys come from IAP: fetched once, and only if there is a signature to check.
        public_keys = None
        for at_series in self._l10n_pt_get_companies_series(company):
            singular, plural, sentence_plural = self._l10n_pt_document_label(at_series)
            # sudo: a series shared across branches chains documents of companies the user may not
            # see; only their ids are read here, and each is then verified with the user's rights.
            query = self.sudo()._search(
                domain=self._l10n_pt_chain_domain(at_series),
                order="l10n_pt_sequence_number",
            )

            first_record = last_record = corrupted_record = self.browse()

            self.env.execute_query(SQL("DECLARE l10n_pt_hashed_documents CURSOR FOR %s", query.select()))
            # The walk stops at the first corrupted document: the report names that one.
            while not corrupted_record and (record_ids := self.env.execute_query(
                SQL("FETCH %s FROM l10n_pt_hashed_documents", INTEGRITY_HASH_BATCH_SIZE),
            )):
                self.env.invalidate_all()
                records = self.browse([record_id[0] for record_id in record_ids])
                if not records and not last_record:
                    # Unreachable: the loop body only runs on a non-empty fetch, so `records` is
                    # never empty here, and a series with nothing hashed reports nothing at all.
                    results.append({
                        'series_at_code': at_series.at_code,
                        'status': 'no_data',
                        'msg_cover': self.env._('No %(doc_type)s found for this AT series.', doc_type=plural),
                    })
                    continue

                if public_keys is None:
                    public_keys = company._get_hash_versioning_list()
                for record in records:
                    if not self._l10n_pt_verify_hashed_document(record, last_record.l10n_pt_inalterable_hash, public_keys):
                        corrupted_record = record
                        break
                    first_record = first_record or record
                    last_record = record

            self.env.execute_query(SQL("CLOSE l10n_pt_hashed_documents"))
            if corrupted_record:
                results.append({
                    'series_document_identifier': at_series.document_identifier,
                    'series_at_code': at_series._get_at_code(),
                    'status': 'corrupted',
                    'msg_cover': self.env._(
                        "Corrupted data on %(doc_type)s with id %(id)s (%(name)s).",
                        doc_type=singular,
                        id=corrupted_record.id,
                        name=corrupted_record.l10n_pt_document_number,
                    ),
                })
            elif first_record and last_record:
                results.append({
                    'series_document_identifier': at_series.document_identifier,
                    'series_at_code': at_series._get_at_code(),
                    'status': 'verified',
                    'msg_cover': self.env._("%(doc_type)s are correctly hashed", doc_type=sentence_plural),
                    'first_hash': first_record.l10n_pt_inalterable_hash,
                    'first_name': first_record.name,
                    'first_document_number': first_record.l10n_pt_document_number,
                    'first_date': first_record._l10n_pt_get_document_date(),
                    'last_hash': last_record.l10n_pt_inalterable_hash,
                    'last_name': last_record.name,
                    'last_document_number': last_record.l10n_pt_document_number,
                    'last_date': last_record._l10n_pt_get_document_date(),
                })

        return {
            'results': results,
            'printing_date': format_date(self.env, fields.Date.context_today(company)),
        }
