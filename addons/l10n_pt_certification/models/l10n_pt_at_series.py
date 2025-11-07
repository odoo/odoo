import re

from odoo import api, fields, models
from odoo.exceptions import RedirectWarning, UserError, ValidationError
from odoo.fields import Domain
from odoo.tools.misc import format_date

AT_SERIES_ACCOUNTING_DOCUMENT_TYPES = [
    ('out_invoice', 'Invoice (FT)'),
    ('out_receipt', 'Simplified Invoice (FS)'),
    ('out_invoice_receipt', 'Invoice/Receipt (FR)'),
    ('out_refund', 'Credit Note (NC)'),
    ('debit_note', 'Debit Note (ND)'),
    ('payment_receipt', 'Payment Receipt (RG)'),
]
# The AT's rules for a series identifier (series integration manual, "Aspetos Específicos" §1.3.2):
# at most 35 characters, and not starting with "AT".
AT_SERIES_NAME_MAX_LENGTH = 35


class L10nPtATSeries(models.Model):
    """An AT series registered with the Portal das Finanças, in which one type of document is numbered."""
    _name = "l10n_pt.at.series"
    _description = "Mapping between Odoo Series and the Official Series for the Autoridade Tributária (AT)"
    _check_company_auto = True
    _check_company_domain = models.check_company_domain_parent_of
    _rec_name = 'document_identifier'

    name = fields.Char(
        required=True,
        help="The name of the series will be part of the document number sequence.",
    )
    training_series = fields.Boolean("Training Series")
    date_start = fields.Date("Start Date", required=True, default=fields.Date.today)
    date_end = fields.Date("End Date")
    active = fields.Boolean(compute='_compute_active', search='_search_active')
    company_exclusive_series = fields.Boolean(
        string="Exclusive Series",
        help="If checked, this series will only be used by one company and not shared across branches",
    )
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    journal_id = fields.Many2one(
        'account.journal',
        help="This series will be available for account moves belonging to this, and only this, journal.",
        check_company=True,
        domain="[('type', 'in', ('sale', 'bank', 'credit', 'cash'))]",
    )

    prefix = fields.Char(
        string="Prefix",
        required=True,
        help="The internal code of the document type that will be combined with the Series Name to form "
             "the unique identification of documents.",
    )
    document_type = fields.Selection(
        string="Document Type",
        selection=AT_SERIES_ACCOUNTING_DOCUMENT_TYPES,
        required=True,
        help="Customer Invoices require an Invoice (FT) series, and Sales Receipts require a Simplified Invoice (FS) series.",
    )
    document_type_name = fields.Char("Type Name", compute="_compute_document_type_name")
    # Whitelist for the `filterable_selection` widget on `document_type`.
    available_document_types = fields.Json(compute='_compute_available_document_types')
    at_code = fields.Char("AT Validation Code", copy=False)
    document_identifier = fields.Char(
        "Document Identifier",
        compute='_compute_document_identifier',
        help="The unique identification of documents of this series and type made up of the document type prefix and "
             "the series name, followed by '/' and the number of the document.",
        store=True,
    )

    # Case-insensitive, as the series' number sequence is keyed on its lowercased name.
    _type_per_series_name_uniq = models.UniqueIndex(
        '(document_type, lower(name), company_id)',
        "This document type already exists for this series name in this company (names are not case-sensitive).",
    )
    _prefix_per_series_uniq = models.Constraint(
        'unique(prefix, name, company_id)',
        "This prefix has already been used in this series name in this company.",
    )
    _at_code_uniq = models.Constraint(
        'unique(at_code)',
        "The AT code must be unique.",
    )

    @api.depends('date_end')
    def _compute_active(self):
        today = fields.Date.today()
        for at_series in self:
            at_series.active = at_series.date_end >= today if at_series.date_end else True

    def _search_active(self, operator, value):
        if operator != 'in':
            return NotImplemented
        return Domain('date_end', '=', False) | Domain('date_end', '>=', fields.Date.today())

    def _l10n_pt_is_valid_on(self, date):
        """Whether the validity window covers ``date``; ``active`` only checks that it is still open today."""
        if not self:
            return False
        self.ensure_one()
        return (
            (not self.date_start or self.date_start <= date)
            and (not self.date_end or self.date_end >= date)
        )

    @api.model
    def _l10n_pt_validity_domain(self, date, prefix=''):
        """
        ``_l10n_pt_is_valid_on`` as a domain.

        :param prefix: path to the series from another model, e.g. ``'l10n_pt_at_series_id.'``
        """
        return (
            (Domain(f'{prefix}date_start', '=', False) | Domain(f'{prefix}date_start', '<=', date))
            & (Domain(f'{prefix}date_end', '=', False) | Domain(f'{prefix}date_end', '>=', date))
        )

    @api.model
    def _l10n_pt_company_domain(self, company):
        """The series ``company`` may use: its own exclusive ones, its parents' shared ones and its own."""
        return (
            (Domain('company_id', '=', company.id) & Domain('company_exclusive_series', '=', True))
            | (Domain('company_id', 'in', company.parent_ids.ids) & Domain('company_exclusive_series', '=', False))
        )

    @api.model
    def _l10n_pt_find(self, company, journal, document_type, date):
        return self.search([
            *self._l10n_pt_company_domain(company),
            *self._l10n_pt_validity_domain(date),
            ('journal_id', '=', journal.id),
            ('document_type', '=', document_type),
            ('active', '=', True),
        ], limit=1)

    @api.depends('document_type')
    def _compute_document_type_name(self):
        for series in self:
            series.document_type_name = dict(series._fields['document_type']._description_selection(self.env)).get(series.document_type)

    @api.depends_context('l10n_pt_series_document_types')
    def _compute_available_document_types(self):
        self.available_document_types = (
            self.env.context.get('l10n_pt_series_document_types')
            or self._fields['document_type'].get_values(self.env)
        )

    @api.depends('prefix', 'name')
    def _compute_document_identifier(self):
        """E.g. "FT 2025", whose first document is FT 2025/00001."""
        for series in self:
            series.document_identifier = ' '.join(filter(None, [series.prefix, series.name]))

    @api.constrains('name')
    def _check_name(self):
        for series in self:
            if not re.match(r'^[a-zA-Z0-9]+$', series.name):
                raise ValidationError(self.env._(
                    "The name of the series (%s) is invalid. It must consist of only letters and numbers (e.g. 2025, 2025B).",
                    series.name,
                ))
            if len(series.name) > AT_SERIES_NAME_MAX_LENGTH:
                raise ValidationError(self.env._(
                    "The name of the series (%(name)s) is too long: the AT accepts at most %(max)s characters.",
                    name=series.name, max=AT_SERIES_NAME_MAX_LENGTH,
                ))
            if series.name[:2].upper() == 'AT':
                raise ValidationError(self.env._(
                    "The name of the series (%s) is invalid: the AT does not accept series names starting with \"AT\".",
                    series.name,
                ))

    @api.model
    def _l10n_pt_proposed_name(self, name):
        """
        Make a proposed name acceptable to the AT: cut from the start, to keep the year at the end, and not starting
        with "AT" (``ATV2026`` becomes ``2026ATV``).
        """
        name = name[-AT_SERIES_NAME_MAX_LENGTH:]
        if name[:2].upper() == 'AT':
            letters, rest = re.match(r'([a-zA-Z]*)(.*)', name).groups()
            name = rest + letters
        return name

    @api.constrains('prefix')
    def _check_prefix(self):
        for series in self:
            if not re.match(r'^[a-zA-Z0-9]+$', series.prefix):
                raise ValidationError(self.env._(
                    "The prefix of the series (%s) is invalid. It must consist of only letters and numbers (e.g. INV, RINV).",
                    series.prefix,
                ))

    @api.constrains('document_type', 'journal_id')
    def _check_journal_requirements(self):
        for series in self.filtered(lambda s: not s.journal_id):
            if series.document_type == 'payment_receipt':
                raise ValidationError(self.env._("A Payment Journal is required when you have Payment Receipt lines."))
            if series.document_type in dict(AT_SERIES_ACCOUNTING_DOCUMENT_TYPES):
                raise ValidationError(self.env._("A Sales Journal is required for account move document types (FT, FS, FR, NC, ND)."))

    def _get_at_code(self):
        """The validation code, for an ATCUD; also given once the series has ended, for documents numbered before."""
        self.ensure_one()
        if not self.at_code:
            raise self._l10n_pt_missing_at_code_warning()
        return self.at_code

    def _l10n_pt_missing_at_code_warning(self):
        """No document may be issued in a series before the AT validates it (Portaria 195/2020)."""
        self.ensure_one()
        return RedirectWarning(
            self.env._(
                "The AT series %(series)s has no AT validation code yet. Register it with the AT, or enter "
                "the code obtained from the Portal das Finanças, before issuing documents in it.",
                series=self.document_identifier,
            ),
            self._l10n_pt_action_open(),
            self.env._('Open the AT Series'),
        )

    def _l10n_pt_action_open(self):
        self.ensure_one()
        return {
            'name': self.env._('AT Series'),
            'type': 'ir.actions.act_window',
            'res_model': 'l10n_pt.at.series',
            'res_id': self.id,
            'view_mode': 'form',
            'views': [(self.env.ref('l10n_pt_certification.view_l10n_pt_at_series_form').id, 'form')],
            'target': 'new',
        }

    @api.model
    def _l10n_pt_action_new(self, document_types, **defaults):
        """
        Open the form of a new series.

        :param document_types: the document types to choose from; preset when there is only one
        :param defaults: values to prefill, by field name
        """
        return {
            'name': self.env._('New AT Series'),
            'type': 'ir.actions.act_window',
            'res_model': 'l10n_pt.at.series',
            'view_mode': 'form',
            'views': [(self.env.ref('l10n_pt_certification.view_l10n_pt_at_series_form').id, 'form')],
            'context': {
                'l10n_pt_series_document_types': document_types,
                **{f'default_{field}': value for field, value in defaults.items()},
            },
            'target': 'new',
        }

    def _l10n_pt_get_document_number_sequence(self):
        """The gapless number sequence of the series, created if needed."""
        self.ensure_one()

        sequence_code = f'l10n_pt_certification.{self.document_type}_{self.name.lower()}_sequence'

        # sudo: users issuing documents have no access to sequences.
        sequence_sudo = self.env['ir.sequence'].sudo()
        if not (sequence := sequence_sudo.search([
            ('code', '=', sequence_code),
            ('company_id', '=', self.company_id.id),
        ])):
            sequence = sequence_sudo.create({
                'name': f'{self.document_identifier} Sequence',
                'implementation': 'no_gap',
                'padding': 5,
                'prefix': f'{self.document_identifier}/',
                'company_id': self.company_id.id,
                'code': sequence_code,
            })
        return sequence.sudo(False)

    @api.onchange('company_exclusive_series')
    def _onchange_company_exclusive_series(self):
        if not self.company_exclusive_series:
            self.company_id = self.env.company

    @api.model
    def default_get(self, fields):
        defaults = super().default_get(fields)
        document_types = self.env.context.get('l10n_pt_series_document_types') or []
        if 'document_type' in fields and not defaults.get('document_type') and len(document_types) == 1:
            defaults['document_type'] = document_types[0]
        return defaults

    @api.model
    def _l10n_pt_document_models(self):
        """Every concrete model built on the document mixin."""
        return [
            model_name
            for model_name in self.env.registry.descendants(['l10n_pt.document.mixin'], '_inherit')
            if not self.env[model_name]._abstract
        ]

    def _l10n_pt_get_used(self):
        """The series in which a document was numbered: frozen and kept (FAQ 4327, Despacho 8632/2014 1.9)."""
        used_ids = set()
        for model_name in self._l10n_pt_document_models():
            # sudo: a series shared across branches holds documents of companies the user may not see.
            documents = self.env[model_name].sudo()
            [(series,)] = documents._read_group(
                [('l10n_pt_at_series_id', 'in', self.ids), *documents._l10n_pt_numbered_domain()],
                aggregates=['l10n_pt_at_series_id:recordset'],
            )
            used_ids.update(series.ids)
        return self.filtered(lambda s: s.id in used_ids)

    def _l10n_pt_check_closing(self, date_end):
        """
        A used series is closed by its end date (Despacho 8632/2014 1.9, 2.5.1), from its last document's date on. The
        date can move while the series is open, but not be removed, nor reopen a series that has ended.
        """
        date_end = fields.Date.to_date(date_end)
        last_document_dates = {}
        for model_name in self._l10n_pt_document_models():
            # sudo: a series shared across branches holds documents of companies the user may not see.
            documents = self.env[model_name].sudo()
            for series, last_date in documents._read_group(
                [('l10n_pt_at_series_id', 'in', self.ids), *documents._l10n_pt_numbered_domain()],
                groupby=['l10n_pt_at_series_id'],
                aggregates=[f'{documents._l10n_pt_date_field}:max'],
            ):
                if last_date := fields.Date.to_date(last_date):
                    last_document_dates[series.id] = max(last_document_dates.get(series.id, last_date), last_date)
        for at_series in self:
            if not at_series.active:
                raise UserError(self.env._("The series %(series)s has ended and cannot be reopened.", series=at_series.document_identifier))
            if not date_end and at_series.date_end:
                raise UserError(self.env._("The end date of the series %(series)s cannot be removed.", series=at_series.document_identifier))
            last_date = last_document_dates.get(at_series.id)
            if date_end and last_date and date_end < last_date:
                raise UserError(self.env._(
                    "The series %(series)s cannot end before its last document, dated %(date)s.",
                    series=at_series.document_identifier,
                    date=format_date(self.env, last_date),
                ))

    def write(self, vals):
        # `date_end` stays writable: it is how a used series is closed.
        protected_fields = {'prefix', 'name', 'document_type', 'date_start', 'training_series', 'journal_id', 'company_exclusive_series', 'company_id'}
        if protected_fields & vals.keys() or {'at_code', 'date_end'} & vals.keys():
            used_series = self._l10n_pt_get_used()
            if used_series and protected_fields & vals.keys():
                raise UserError(self.env._("You cannot change the properties of a series in which documents were already issued."))
            if 'at_code' in vals and used_series.filtered('at_code'):
                raise UserError(self.env._("You cannot change the AT Validation Code of a series in which documents were already issued."))
            if 'date_end' in vals:
                used_series._l10n_pt_check_closing(vals['date_end'])
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_used(self):
        if used_series := self._l10n_pt_get_used():
            raise UserError(self.env._(
                "You cannot delete a series in which documents were already issued (%(series)s). "
                "Set its End Date to close it.",
                series=used_series.mapped('document_identifier'),
            ))

    def get_formview_action(self, access_uid=None):
        # The form only works in a dialog: show the editable list of its journal's series instead.
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id(
            'l10n_pt_certification.l10n_pt_at_series_action',
        )
        action['domain'] = [('journal_id', '=', self.journal_id.id)]
        return action
