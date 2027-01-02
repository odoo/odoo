# Part of Odoo. See LICENSE file for full copyright and licensing details.

import inspect
import logging
from datetime import UTC, datetime, time

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import format_datetime
from odoo.tools.date_utils import end_of, start_of

_logger = logging.getLogger(__name__)


def report_section(*, id=None, name=None, parent=None, sequence=1, foldability="collapsed"):
    """Decorator for defining a report section.

    Section methods receive ``options``, including the parent ``record_id`` when unfolding.

    :param str id: Unique section ID (required).
    :param str name: Section display name.
    :param str parent: Parent section ID, if nested.
    :param int sequence: Display order.
    :param str foldability: "static", "collapsed", or "expanded".
    """
    if not id:
        msg = "report_section: 'id' is required."
        raise ValueError(msg)

    def decorator(fn):
        fn._rs_id = id
        fn._rs_name = name
        fn._rs_parent = parent
        fn._rs_sequence = sequence
        fn._rs_foldability = foldability
        return fn

    return decorator


class PosReportHandler(models.AbstractModel):
    """Define report sections and shared hooks for display and export."""

    _name = 'pos.report.handler'
    _description = 'POS Report Handler'

    def _get_filters(self):
        """Return filter definitions used to initialize the report options."""
        return []

    def _get_options(self, previous_options):
        """Build the report options. Override it to add more of them."""
        options = {}
        self._init_options_date_range(options, previous_options)
        self._init_options_records(options, previous_options)
        self._init_options_toggles(options, previous_options)
        return options

    def _init_options_date_range(self, options, previous_options):
        date_filter = next((f for f in self._get_filters() if f['type'] == 'date_range'), None)
        if not date_filter:
            return
        if previous_options.get('date_from') and previous_options.get('date_to'):
            options['date_range_type'] = previous_options.get('date_range_type') or 'custom'
            options['date_from'] = previous_options['date_from']
            options['date_to'] = previous_options['date_to']
            return

        # The period follows the user's timezone, but orders are stored in UTC.
        period = date_filter['default']
        today = fields.Date.context_today(self)
        date_from = datetime.combine(start_of(today, period), time.min, self.env.tz)
        date_to = datetime.combine(end_of(today, period), time.max, self.env.tz)
        options['date_range_type'] = period
        options['date_from'] = fields.Datetime.to_string(date_from.astimezone(UTC))
        options['date_to'] = fields.Datetime.to_string(date_to.astimezone(UTC))

    def _init_options_records(self, options, previous_options):
        for report_filter in self._get_filters():
            if report_filter['type'] not in ('multi_select', 'single_select'):
                continue
            key = report_filter['key']
            model = self.env[report_filter['model']].with_context(active_test=False)
            # Search instead of browse, to drop deleted records and those the user cannot access.
            if report_filter['type'] == 'multi_select':
                options[key] = model.search([('id', 'in', previous_options.get(key) or [])]).ids
            else:
                options[key] = model.search([('id', '=', previous_options.get(key))]).id

    def _init_options_toggles(self, options, previous_options):
        options['unfold_all'] = bool(previous_options.get('unfold_all'))
        for report_filter in self._get_filters():
            if report_filter['type'] == 'extra_option':
                options[report_filter['key']] = bool(previous_options.get(report_filter['key']))

    def _get_filter_descriptions(self, options):
        """Build readable filter descriptions from options."""
        descriptions = []

        if options.get('date_from'):
            descriptions.append({
                'label': _('Start Date'),
                'value': format_datetime(self.env, options['date_from'], tz=self.env.context.get('tz')),
            })
        if options.get('date_to'):
            descriptions.append({
                'label': _('End Date'),
                'value': format_datetime(self.env, options['date_to'], tz=self.env.context.get('tz')),
            })

        return descriptions

    def _get_extension_data(self, options):
        """Return report-specific data for frontend extensions."""
        return {}

    def _get_export_context(self, report, options, export_context):
        """Customize the export context or add reports to the export."""
        return [export_context]

    def _write_xlsx_extra_header(self, sheet, export_context, row, write_cell, formats):
        """Write report-specific content and return the next free row."""
        return row

    def _get_currency(self, options):
        return self.env.company.currency_id

    def _get_sections_columns(self):
        """Map section IDs to column definitions inherited by their child lines."""
        return {}

    def _get_report_name(self, options):
        """Return a custom report title, or False to use the report name."""
        return False

    def _get_pdf_templates(self):
        """Return QWeb template ids overriding individual PDF fragments."""
        return {}

    def _get_xlsx_section_columns(self, section):
        """Columns used to render ``section`` in the XLSX export."""
        return section.get('columns') or self._get_sections_columns().get(section.get('section_id', ''), [])

    def _get_xlsx_row_value(self, line, column):
        """Value written for ``line`` under ``column``, numbers stay numeric for Excel formulas."""
        col_type = column.get('type')
        if col_type == 'percentage':
            return line['raw_values'].get(column['id']) or None
        if col_type in ('monetary', 'integer', 'quantity', 'float'):
            return line['raw_values'].get(column['id'])
        return line['values'].get(column['id'])

    def _get_sections_data(self, options):
        """Return section data with metadata (columns, foldability, etc.)"""
        options = self._with_request_cache(options)
        sections = []
        columns_by_section = self._get_sections_columns()
        for fn in self._get_section_methods():
            for line in self._normalize_lines(options, fn, fn(self, options), expand=True):
                line['columns'] = columns_by_section.get(fn._rs_id, [])
                sections.append(line)
        return sections

    def _with_request_cache(self, options):
        """Share one ``_cache`` dict between all sections of a request (copied into child options)."""
        return options if '_cache' in options else {**options, '_cache': {}}

    def _get_cached(self, key, options, compute):
        """Return the value of key for this report request, calling compute only the first time.

        The value is shared by all sections of the request and dropped afterwards.
        """
        cache = options.get('_cache')
        if cache is None:
            return compute()
        if key not in cache:
            cache[key] = compute()
        return cache[key]

    def _get_children_for_section(self, options, section_id):
        """Recursively fetch and expand all children of the given section."""
        return self._get_unfold_lines(options, section_id, expand=True)

    def _get_unfold_lines(self, options, section_id, expand=False):
        """Return direct child lines for the section and options record_id."""
        options = self._with_request_cache(options)
        children = self._get_section_methods(section_id)
        if not children:
            return []

        result = []
        for fn in children:
            result.extend(self._normalize_lines(options, fn, fn(self, options), expand))
        return result

    @api.ormcache('parent_section_id', cache='stable')
    def _get_section_methods(self, parent_section_id=None):
        """Find decorated sections under the given parent, ordered by sequence."""
        sections = [
            method
            for _, method in inspect.getmembers(self.__class__, inspect.isfunction)
            if hasattr(method, '_rs_id')
        ]

        if parent_section_id is not None:
            return sorted(
                (method for method in sections if method._rs_parent == parent_section_id),
                key=lambda method: method._rs_sequence,
            )

        return sorted(
            (method for method in sections if method._rs_parent is None),
            key=lambda method: method._rs_sequence,
        )

    def _normalize_lines(self, options, fn, lines, expand=False):
        """Normalize and shape lines returned by a section method, expanding them when ``expand`` is set."""
        if not lines:
            return []
        if not isinstance(lines, list):
            lines = [lines]

        structural_keys = {
            'record_id', 'section_id', 'name',
            'foldability', 'sequence', 'lines', 'columns',
        }
        result = []
        for line in lines:
            if not line:
                continue
            values = {k: v for k, v in line.items() if k not in structural_keys}

            child_options = {**options, 'record_id': line.get('record_id')}
            foldability = line.get('foldability', fn._rs_foldability)
            children = None

            # Keep empty parent lines when they have reportable children.
            has_values = any(value.strip() if isinstance(value, str) else value for value in values.values())
            if not has_values:
                children = self._get_children_for_section(child_options, fn._rs_id)
                if not children:
                    continue

            if not expand or not (options.get('unfold_all') or foldability == 'expanded'):
                children = []
            elif children is None:
                children = self._get_children_for_section(child_options, fn._rs_id)

            result.append({
                'section_id': fn._rs_id,
                'record_id': line.get('record_id'),
                'name': line.get('name', fn._rs_name),
                'sequence': line.get('sequence', fn._rs_sequence),
                'foldability': foldability,
                'values': values,
                'lines': children,
            })
        return result

    def _register_hook(self):
        try:
            self._validate_sections()
        except ValidationError as error:
            # A bad section must not prevent the database from loading.
            _logger.error("Invalid section in %s: %s", self._name, error)
        return super()._register_hook()

    def _validate_sections(self):
        """Reject duplicate section IDs and missing parent sections."""
        sections = {}
        for _name, fn in inspect.getmembers(self.__class__, inspect.isfunction):
            if not hasattr(fn, '_rs_id'):
                continue

            sid = fn._rs_id
            if sid in sections:
                raise ValidationError(_(
                    "Duplicate section ID '%(section)s' found on method '%(method)s'.",
                    section=sid, method=fn.__name__,
                ))
            sections[sid] = fn

        for sid, fn in sections.items():
            parent = fn._rs_parent

            if parent is not None and parent not in sections:
                raise ValidationError(_(
                    "Section '%(section)s' (method '%(method)s') references parent '%(parent)s' which does not exist.",
                    section=sid, method=fn.__name__, parent=parent,
                ))
