import re

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Domain

from odoo.addons.l10n_pt_certification.const import PT_DOCUMENT_TYPE_DESIGNATIONS

# Context value letting the module's own code write what issued documents lock (`_l10n_pt_unlocked`).
# An object, compared with `is`: a context received over RPC only holds JSON values, so no client can forge it.
BYPASS_ISSUED_LOCK = object()

# The document number pattern of the SAF-T (PT) XSD (InvoiceNo, DocumentNumber, PaymentRefNo), as is.
L10N_PT_DOCUMENT_NUMBER_RE = r'^[^ ]+ [^/^ ]+/[0-9]+$'


def l10n_pt_shared_series_access_error(env, error):
    """The error asking to also select the company ``ir.rule`` suggests in ``error``, or None if it suggests none."""
    suggested_company = (getattr(error, 'context', None) or {}).get('suggested_company')
    if not suggested_company:
        return None
    return UserError(env._(
        "This company has AT Series shared across branches, and other companies also have hashed documents under this series. "
        "To generate the report, please also select %s in the company selector.", suggested_company['display_name']))


class L10nPtDocumentMixin(models.AbstractModel):
    """
    Numbering and identity of the documents regulated by the AT: type, series, number, ATCUD, print version.

    Models implement ``_l10n_pt_get_document_type``, add their types to ``l10n_pt_document_type`` with
    ``selection_add``, and set ``_l10n_pt_document_type_depends`` and ``_l10n_pt_date_field``.
    """
    _name = 'l10n_pt.document.mixin'
    _description = "Portuguese AT Document (numbering & identity)"

    # Field holding the document's issuing date or datetime.
    _l10n_pt_date_field = "date"

    # Fields that determine the document type, until the document is numbered.
    _l10n_pt_document_type_depends = ()

    l10n_pt_document_type = fields.Selection(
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
        # Labelled apart from other localizations' document numbers on the same models.
        string="PT Document Number",
        copy=False,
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
    # The SAF-T (PT) reports each document's status with its date and user (Portaria 302/2016 4.1.4.3.2, 4.1.4.3.4,
    # 4.1.4.12; FAQ 2763).
    l10n_pt_issue_user_id = fields.Many2one(
        comodel_name='res.users',
        string="Issued By",
        copy=False,
        readonly=True,
        help="User who issued this document, i.e. gave it its number.",
    )
    # SystemEntryDate of an unsigned document (a receipt); signed ones use `l10n_pt_hashed_on`.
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
        """The document's issuing date or datetime."""
        self.ensure_one()
        return self[self._l10n_pt_date_field]

    def _l10n_pt_get_document_type(self):
        """The AT document type to issue the record as. Only called for PT records not issued yet."""
        raise NotImplementedError

    def _l10n_pt_is_cancelled(self):
        """Whether the document is cancelled (annulled), as its prints and QR code must say."""
        self.ensure_one()
        return self.state == 'cancel'

    def _l10n_pt_document_is_open(self):
        """Whether the document can still be edited."""
        self.ensure_one()
        return self.state == 'draft'

    def _l10n_pt_issued(self):
        """The documents of ``self`` holding their PT document number."""
        return self.filtered(lambda r: r.l10n_pt_document_number and r._l10n_pt_country_ok())

    def _l10n_pt_is_numbered(self):
        """Whether the document holds its number in its series. To extend where it is numbered before it is issued."""
        self.ensure_one()
        return bool(self.l10n_pt_document_number)

    @api.model
    def _l10n_pt_numbered_domain(self):
        """``_l10n_pt_is_numbered`` as a domain."""
        return Domain('l10n_pt_document_number', '!=', False)

    ####################################
    # ISSUED DOCUMENT LOCK
    ####################################

    def _l10n_pt_issued_locked_fields(self):
        """The fields an issued document locks, `state` apart (see `_l10n_pt_is_state_locked`). To extend."""
        return {
            'company_id', 'l10n_pt_at_series_id', 'l10n_pt_document_type', 'l10n_pt_document_number', 'l10n_pt_atcud',
            'l10n_pt_print_version', 'l10n_pt_issue_user_id', 'l10n_pt_issued_on', 'l10n_pt_cancel_reason',
            'l10n_pt_cancel_date', 'l10n_pt_cancel_user_id',
        }

    def _l10n_pt_is_state_locked(self, new_state):
        """Whether the issued document cannot be written to ``new_state``, another state than its own."""
        self.ensure_one()
        # An annulled document stays annulled.
        return self._l10n_pt_is_cancelled()

    def _l10n_pt_unlocked(self):
        """``self``, able to write what issued documents lock. For the write itself: do not return it."""
        return self.with_context(l10n_pt_bypass_issued_lock=BYPASS_ISSUED_LOCK)

    def write(self, vals):
        self._l10n_pt_check_issued_lock(vals)
        return super().write(vals)

    def _l10n_pt_check_issued_lock(self, vals):
        """
        Refuse changing what the documents already issued in ``self`` state (Despacho 8632/2014 1.9, 1.11). Writing
        back the same value is no change, and neither stored computes nor SQL come through here.
        """
        if self.env.context.get('l10n_pt_bypass_issued_lock') is BYPASS_ISSUED_LOCK:
            return
        field_names = (self._l10n_pt_issued_locked_fields() | {'state'}) & vals.keys()
        if not field_names:
            return
        for record in self._l10n_pt_issued():
            changed = {
                name for name in field_names
                if (field := record._fields[name]).convert_to_cache(vals[name], record)
                != field.convert_to_cache(record[name], record)
            }
            if 'state' in changed and not record._l10n_pt_is_state_locked(vals['state']):
                changed.remove('state')
            if changed:
                raise UserError(self.env._(
                    "%(document)s was issued: these fields can no longer be changed (%(fields)s).",
                    document=record.l10n_pt_document_number,
                    fields=[field['string'] for field in self.fields_get(sorted(changed), ['string']).values()],
                ))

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
        """The AT series document types this model owns: by default, its own selection."""
        return self._fields['l10n_pt_document_type'].get_values(self.env)

    @api.depends('l10n_pt_document_number')
    def _compute_l10n_pt_atcud(self):
        for record in self:
            if record._l10n_pt_country_ok() and not record.l10n_pt_atcud and record.l10n_pt_document_number:
                # The digits right after the "/", leading zeros included (Portaria 195/2020 art. 3(3)).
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
        """Store a freshly allocated number. To override where it also lives elsewhere."""
        self.ensure_one()
        self.l10n_pt_document_number = number

    def _set_l10n_pt_document_number(self):
        """
        Number and issue the documents of ``self``, in chronological order. An explicit action, not a compute:
        it consumes a ``no_gap`` sequence, exactly once.
        """
        records = self.filtered(
            lambda r: r._l10n_pt_country_ok() and r.l10n_pt_at_series_id and not r._l10n_pt_is_numbered(),
        )
        records.company_id._l10n_pt_check_company_vat()
        records._l10n_pt_take_series_numbers()
        records._l10n_pt_record_issue()
        self._check_l10n_pt_document_number()

    def _l10n_pt_take_series_numbers(self):
        """Take the next numbers of the AT series of ``self``, in chronological order."""
        # The ATCUD needs the series' AT validation code.
        if series_without_code := self.l10n_pt_at_series_id.filtered(lambda s: not s.at_code):
            raise series_without_code[:1]._l10n_pt_missing_at_code_warning()
        for record in self.sorted(lambda r: (r._l10n_pt_get_document_date(), r.id)):
            # sudo: whoever triggers the issue numbers the document, e.g. the public user on a quotation's portal page.
            record._l10n_pt_assign_document_number(
                record.l10n_pt_at_series_id._l10n_pt_get_document_number_sequence().sudo().next_by_id(),
            )

    def _l10n_pt_get_product_templates(self):
        """The product templates on the documents of ``self``; none by default."""
        return self.env['product.template']

    def _l10n_pt_record_issue(self):
        """
        Record who issued the documents of ``self``, and when. The issuer is the SAF-T's SourceID, a person who
        authenticated (Portaria 363/2010 art. 3(c)).
        """
        issuer = self.env['res.users'].browse(self.env.context.get('l10n_pt_issue_user_id')) or self.env.user
        issued_on = fields.Datetime.now()
        for user, records in self._l10n_pt_grouped_by_person(issuer).items():
            records._l10n_pt_unlocked().write({'l10n_pt_issue_user_id': user.id, 'l10n_pt_issued_on': issued_on})
            records._l10n_pt_freeze_product_names(user)
            records._l10n_pt_name_products_in_labels()

    def _l10n_pt_name_products_in_labels(self):
        """Make the line labels name their products, before the documents are printed and locked. Nothing by default."""
        return

    def _l10n_pt_freeze_product_names(self, user):
        """
        From its first issued PT document on, a product keeps one name for Portugal (Despacho 8632/2014 3.3.5): in
        Portuguese, else in the language of ``user``, else of the document's company, else in English.
        """
        for company, records in self.grouped('company_id').items():
            # sudo: whoever triggers the issue, e.g. the public user of a portal page.
            langs = [user.sudo().lang, company.sudo().partner_id.lang]
            records._l10n_pt_get_product_templates()._l10n_pt_freeze_name(langs)

    def _l10n_pt_grouped_by_person(self, user):
        """
        Group ``self`` by the person to record as issuing or cancelling it: ``user`` if an internal person, else
        each document's responsible person, else ``user``.
        """
        if self._l10n_pt_is_person(user):
            return {user: self} if self else {}
        return self.grouped(lambda r: r._l10n_pt_get_responsible_issuer() or user)

    @api.model
    def _l10n_pt_is_person(self, user):
        """Whether ``user`` is an internal person, who can be recorded as a document's issuer."""
        return bool(user) and not user._is_superuser() and user._is_internal()

    def _l10n_pt_get_responsible_issuer(self):
        """The internal person answering for the document when no person issues or cancels it, if any. To override."""
        self.ensure_one()
        return self.env['res.users']

    def _l10n_pt_first_person(self, users):
        """The first internal person among ``users``, or no user."""
        return next((user for user in users if self._l10n_pt_is_person(user)), self.env['res.users'])

    def _l10n_pt_record_cancellation(self):
        cancel_date = fields.Datetime.now()
        # Cancelling again changes nothing to who annulled the document, nor when.
        to_record = self._l10n_pt_issued().filtered(lambda r: not r.l10n_pt_cancel_date)
        for user, records in to_record._l10n_pt_grouped_by_person(self.env.user).items():
            records._l10n_pt_unlocked().write({'l10n_pt_cancel_date': cancel_date, 'l10n_pt_cancel_user_id': user.id})

    def _l10n_pt_get_first_print_copy_labels(self):
        """The print-version labels of the copies the first print is made of."""
        self.ensure_one()
        return ['Original']

    def _l10n_pt_get_document_type_designation(self):
        """The AT designation of the document type, in Portuguese whatever the language."""
        self.ensure_one()
        return PT_DOCUMENT_TYPE_DESIGNATIONS.get(self.l10n_pt_document_type, '')

    def _l10n_pt_get_sequence_number(self):
        """The document's position in its series, which the signature chain follows."""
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
        """The first print is the Original, every other a reprint."""
        for record in self.filtered(lambda r: r._l10n_pt_country_ok()):
            record._l10n_pt_unlocked().l10n_pt_print_version = 'reprint' if record.l10n_pt_print_version else 'original'

    @api.depends(lambda self: ('state', self._l10n_pt_date_field))
    def _compute_l10n_pt_show_future_date_warning(self):
        """Once a document is dated in the future, no other can be issued before that date in its series: warn early."""
        today = fields.Date.today()
        for record in self:
            document_date = record._l10n_pt_country_ok() and record._l10n_pt_get_document_date()
            record.l10n_pt_show_future_date_warning = bool(
                document_date
                and record._l10n_pt_document_is_open()
                and fields.Date.to_date(document_date) > today,
            )

    def _l10n_pt_last_date_per_series(self):
        """
        The latest date of the other documents numbered in the AT series of ``self``.

        :return: {at_series: date}, without the series that hold no other document
        """
        # Cancelled documents keep their number, so they count too.
        # sudo: the chronology covers every document of the series, whichever companies the user has selected.
        return dict(self.env[self._name].sudo()._read_group(
            domain=[
                ('l10n_pt_at_series_id', 'in', self.l10n_pt_at_series_id.ids),
                *self._l10n_pt_numbered_domain(),
                ('id', 'not in', self.ids),
            ],
            groupby=['l10n_pt_at_series_id'],
            aggregates=[f'{self._l10n_pt_date_field}:max'],
        ))

    def _check_l10n_pt_dates(self):
        """PT requirement: no document may be dated before the latest one issued in its series."""
        records = self.filtered(lambda r: r._l10n_pt_country_ok() and r.l10n_pt_at_series_id)
        if not records:
            return

        max_date_per_series = records._l10n_pt_last_date_per_series()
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
            if not series.filtered_domain(series._l10n_pt_company_domain(record.company_id)):
                raise UserError(self.env._(
                    "The AT series %(series)s cannot be used by %(company)s. A company uses its own series, or "
                    "a series of a parent company that is not exclusive.",
                    series=series.display_name,
                    company=record.company_id.display_name,
                ))
            record_date = fields.Date.to_date(record._l10n_pt_get_document_date())
            if not series.active or not series._l10n_pt_is_valid_on(record_date):
                raise UserError(self.env._("An inactive series cannot be used."))

    @api.ondelete(at_uninstall=False)
    def _unlink_except_l10n_pt_issued(self):
        # An issued document, annulled or not, stays in the database (DL 28/2019 art. 7(4)-(5), Despacho 8632/2014 1.9).
        # A numbered draft invoice may be deleted: the gap blocks issuing the later ones until they are resequenced.
        if issued := self._l10n_pt_issued():
            raise UserError(self.env._(
                "Documents issued in Portugal cannot be deleted (%(documents)s). Cancel them instead: "
                "a cancelled document stays in its series.",
                documents=issued.mapped('l10n_pt_document_number'),
            ))
