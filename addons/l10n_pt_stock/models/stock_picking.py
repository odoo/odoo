from odoo import api, fields, models
from odoo.exceptions import RedirectWarning, UserError, ValidationError
from odoo.fields import Domain
from odoo.tools import format_datetime

from odoo.addons.l10n_pt_stock.models.l10n_pt_at_series import (
    AT_SERIES_MOVEMENT_DOCUMENT_TYPES,
)

# RBC: the Portuguese rules on goods in circulation (Regime de Bens em Circulação, DL 147/2003).

# What a transport document states (RBC art. 4(2), 4(4)), frozen once issued (Despacho 8632/2014 1.11).
L10N_PT_ISSUED_PICKING_FIELDS = {
    'partner_id', 'location_id', 'location_dest_id', 'picking_type_id', 'l10n_pt_start_transport_date', 'company_id',
    'l10n_pt_no_transport_document',
}

SAFT_PT_MOVEMENT_TYPE_MAP = {
    'outgoing': 'GT',
    'internal': 'GA',
    'incoming': 'GD',
}

# The document types an operation type's series may have, by operation code. Receipts issue none: the sender
# does. A supplier return's GD comes from the delivery type's returns series; GA is for own fixed assets, which
# no operation type models.
L10N_PT_STOCK_SERIES_TYPES_BY_CODE = {
    'outgoing': ('outgoing',),
    'internal': ('outgoing',),
}


def _l10n_pt_changed_by_write(records, vals, field_name):
    """The ``records`` whose ``field_name`` writing ``vals`` would change, compared as cached."""
    field = records._fields[field_name]
    value = field.convert_to_cache(vals[field_name], records)
    return records.filtered(lambda record: field.convert_to_cache(record[field_name], record) != value)


def _l10n_pt_refuse_issued_change(records, vals, frozen_fields, target):
    """
    Refuse writing ``vals`` on moves or move lines when it changes the ``frozen_fields`` of an issued
    transfer, or moves goods into one of the ``target`` transfers. Writing back the same value, as
    validation does, is no change.
    """
    env = records.env
    issued = records.filtered(lambda record: record.picking_id._l10n_pt_issued())
    if changed := sorted(
        name for name in frozen_fields & vals.keys() if _l10n_pt_changed_by_write(issued, vals, name)
    ):
        issued.picking_id._l10n_pt_raise_if_issued(
            [records._fields[name]._description_string(env) for name in changed],
        )
    if target and records.filtered(lambda record: record.picking_id not in target):
        target._l10n_pt_raise_if_issued(env._("goods"))


def _l10n_pt_moves_in_full(moves):
    return not any(move.product_uom.compare(move.quantity, move.product_uom_qty) for move in moves)


class PickingType(models.Model):
    _inherit = 'stock.picking.type'

    country_code = fields.Char(related='company_id.account_fiscal_country_id.code')
    # For the "Create and edit" of `l10n_pt_stock_at_series_id`.
    l10n_pt_stock_series_document_types = fields.Json(compute='_compute_l10n_pt_stock_series_document_types')
    l10n_pt_stock_available_at_series_ids = fields.Many2many(
        comodel_name='l10n_pt.at.series',
        compute='_compute_l10n_pt_stock_available_at_series_ids',
    )
    l10n_pt_stock_available_return_at_series_ids = fields.Many2many(
        comodel_name='l10n_pt.at.series',
        compute='_compute_l10n_pt_stock_available_at_series_ids',
    )
    l10n_pt_stock_at_series_id = fields.Many2one(
        comodel_name='l10n_pt.at.series',
        string="Official Series of the Tax Authority",
        domain="[('id', 'in', l10n_pt_stock_available_at_series_ids)]",
        copy=False,
    )
    l10n_pt_stock_return_at_series_id = fields.Many2one(
        comodel_name='l10n_pt.at.series',
        string="AT Series for Returns",
        domain="[('id', 'in', l10n_pt_stock_available_return_at_series_ids)]",
        copy=False,
        help="Return Note (GD) series issued by returns of received goods made with this operation type, "
             "i.e. returns to suppliers.",
    )

    _l10n_pt_at_series_code_unique = models.Constraint(
        'unique(l10n_pt_stock_at_series_id, code)',
        'An AT series cannot be assigned to several Operation Types of the same Type of Operation.',
    )
    _l10n_pt_return_at_series_unique = models.Constraint(
        'unique(l10n_pt_stock_return_at_series_id)',
        'An AT series for returns cannot be assigned to multiple Operation Types.',
    )

    @api.depends('code')
    def _compute_l10n_pt_stock_series_document_types(self):
        for picking_type in self:
            picking_type.l10n_pt_stock_series_document_types = list(
                L10N_PT_STOCK_SERIES_TYPES_BY_CODE.get(picking_type.code, ()),
            )

    @api.depends('code', 'company_id')
    def _compute_l10n_pt_stock_available_at_series_ids(self):
        """The series each field's domain offers, ended ones included, as the constraint accepts them."""
        self.l10n_pt_stock_available_at_series_ids = False
        self.l10n_pt_stock_available_return_at_series_ids = False
        at_series_model = self.env['l10n_pt.at.series'].with_context(active_test=False)
        movement_types = [document_type for document_type, _label in AT_SERIES_MOVEMENT_DOCUMENT_TYPES]
        for company, picking_types in self.filtered(lambda t: t.country_code == 'PT').grouped('company_id').items():
            company_series = at_series_model.search(
                at_series_model._l10n_pt_company_domain(company) & Domain('document_type', 'in', movement_types),
            )
            for picking_type in picking_types:
                document_types = L10N_PT_STOCK_SERIES_TYPES_BY_CODE.get(picking_type.code, ())
                picking_type.l10n_pt_stock_available_at_series_ids = company_series.filtered(
                    lambda s: s.document_type in document_types,
                )
                if picking_type.code == 'outgoing':
                    picking_type.l10n_pt_stock_available_return_at_series_ids = company_series.filtered(
                        lambda s: s.document_type == 'incoming',
                    )

    @api.constrains('l10n_pt_stock_at_series_id', 'l10n_pt_stock_return_at_series_id', 'code', 'company_id')
    def _check_l10n_pt_stock_at_series_id(self):
        at_series_model = self.env['l10n_pt.at.series']
        for picking_type in self.filtered(lambda t: t.country_code == 'PT'):
            all_series = picking_type.l10n_pt_stock_at_series_id | picking_type.l10n_pt_stock_return_at_series_id
            if foreign := all_series - all_series.filtered_domain(at_series_model._l10n_pt_company_domain(picking_type.company_id)):
                raise ValidationError(self.env._(
                    "The AT series %(series)s cannot be used by the operation type %(operation_type)s of "
                    "%(company)s. An operation type uses the series of its own company, or a series of a parent "
                    "company that is not exclusive.",
                    series=foreign.mapped('display_name'),
                    operation_type=picking_type.display_name,
                    company=picking_type.company_id.display_name,
                ))
            return_series = picking_type.l10n_pt_stock_return_at_series_id
            if return_series and (picking_type.code != 'outgoing' or return_series.document_type != 'incoming'):
                raise ValidationError(self.env._(
                    "Only a delivery operation type takes a series for returns, and it must be a "
                    "Return Note (GD) series.",
                ))
            if (
                picking_type.l10n_pt_stock_at_series_id
                and picking_type.l10n_pt_stock_at_series_id.document_type
                not in L10N_PT_STOCK_SERIES_TYPES_BY_CODE.get(picking_type.code, ())
            ):
                raise RedirectWarning(
                    self.env._(
                        "The AT series %(series_name)s cannot be used by this Operation Type: deliveries and "
                        "transfers between warehouses issue Transport Guides (GT), and receipts issue no "
                        "document. Create a new series or view existing series via the Accounting Settings.",
                        series_name=picking_type.l10n_pt_stock_at_series_id.name,
                    ),
                    picking_type.l10n_pt_stock_at_series_id._l10n_pt_action_open(),
                    self.env._('Open the AT Series'),
                )


class StockPicking(models.Model):
    _name = "stock.picking"
    _inherit = ["stock.picking", "l10n_pt.hashed.document.mixin"]

    _l10n_pt_date_field = "l10n_pt_issue_date"
    _l10n_pt_document_type_depends = (
        'picking_type_id', 'company_id', 'location_id', 'location_dest_id', 'return_id', 'partner_id.country_id',
        'l10n_pt_no_transport_document',
    )

    country_code = fields.Char(related='company_id.account_fiscal_country_id.code')
    l10n_pt_document_type = fields.Selection(selection_add=AT_SERIES_MOVEMENT_DOCUMENT_TYPES)
    l10n_pt_start_transport_date = fields.Datetime(
        'Start of Transport',
        tracking=True,
        copy=False,
        help="Date and time the goods leave. A transport document communicated to the AT before its "
             "transfer is validated needs it, still to come. Otherwise validation sets it to the "
             "validation time, unless a later start was entered.",
    )
    # The goods may travel with another document, such as their invoice (RBC art. 2(1)(b)).
    l10n_pt_no_transport_document = fields.Boolean(
        string="Without Transport Document",
        tracking=True,
        copy=False,
        help="Validate this transfer without issuing its transport document, because another document, such as "
             "its invoice, accompanies the goods. An invoice that is the transport document is exempt from "
             "communication to the AT only if it accompanies the goods.",
    )
    l10n_pt_transport_document_reference = fields.Char(
        string="Travels With",
        tracking=True,
        copy=False,
        help="The document that accompanies the goods instead, e.g. FT 2026/00012.",
    )
    l10n_pt_show_no_at_series_warning = fields.Boolean(compute='_compute_l10n_pt_show_no_at_series_warning')
    l10n_pt_documented_elsewhere = fields.Boolean(compute='_compute_l10n_pt_documented_elsewhere')
    # The transport document's date: the validation, or earlier when issued before the goods leave.
    l10n_pt_issue_date = fields.Datetime(string="Issue Date", readonly=True, copy=False)

    ####################################
    # COMPUTES
    ####################################

    @api.depends('l10n_pt_document_type', 'picking_type_id.l10n_pt_stock_at_series_id', 'picking_type_id.l10n_pt_stock_return_at_series_id')
    def _compute_l10n_pt_show_no_at_series_warning(self):
        for picking in self:
            picking.l10n_pt_show_no_at_series_warning = bool(
                picking.l10n_pt_document_type and not picking._l10n_pt_stock_at_series(),
            )

    def _compute_l10n_pt_documented_elsewhere(self):
        # No dependencies to declare: the overrides of `_l10n_pt_documented_elsewhere` decide.
        documented_elsewhere = self._l10n_pt_documented_elsewhere()
        for picking in self:
            picking.l10n_pt_documented_elsewhere = picking in documented_elsewhere

    ####################################
    # CRUD
    ####################################

    def write(self, vals):
        if 'l10n_pt_no_transport_document' in vals and self.filtered(lambda p: (
            p.state in ('done', 'cancel') and p.l10n_pt_no_transport_document != bool(vals['l10n_pt_no_transport_document'])
        )):
            raise UserError(self.env._("Whether a transfer travels with its own transport document cannot be changed once it is done."))
        if issued := self._l10n_pt_issued():
            if vals.get('is_locked') is False and issued.filtered('is_locked'):
                issued._l10n_pt_raise_if_issued(self.env._("lines"))
            for field_name in L10N_PT_ISSUED_PICKING_FIELDS & vals.keys():
                _l10n_pt_changed_by_write(issued, vals, field_name)._l10n_pt_raise_if_issued(
                    self._fields[field_name]._description_string(self.env),
                )
        return super().write(vals)

    ####################################
    # ACTIONS
    ####################################

    def _pre_action_done_hook(self):
        # Only the Validate button asks: `_action_done` called directly has nobody to ask.
        res = super()._pre_action_done_hook()
        if res is True and not self.env.context.get('l10n_pt_skip_no_document_warning'):
            if without_series := self._l10n_pt_without_at_series():
                return without_series._l10n_pt_action_no_document_warning()
        return res

    def _l10n_pt_action_no_document_warning(self):
        wizard = self.env['l10n_pt.stock.no.document.warning'].create({'picking_ids': self.ids})
        return {
            'name': self.env._("No Transport Document"),
            'type': 'ir.actions.act_window',
            'res_model': 'l10n_pt.stock.no.document.warning',
            'res_id': wizard.id,
            'views': [(False, 'form')],
            'target': 'new',
            # Keeps `button_validate_picking_ids` and the validation's options for the wizard
            'context': self.env.context,
        }

    def _action_done(self):
        without_series = self._l10n_pt_without_at_series()
        self._l10n_pt_check_validated_as_issued()
        res = super()._action_done()
        # Every path to `done` comes through here, and the document must be issued before the goods circulate
        # (RBC art. 6(1)).
        if pt_pickings := self.filtered(lambda p: p.country_code == 'PT' and p.state == 'done'):
            pt_pickings._l10n_pt_issue()
            pt_pickings._l10n_pt_compute_missing_hashes()
        without_series.filtered(lambda p: p.state == 'done')._l10n_pt_log_without_transport_document()
        return res

    def action_cancel(self):
        # An issued transport document can only be annulled before its transport starts (AT FAQ 5418-5420) and
        # with a reason (Portaria 302/2016 4.2.3.2.3), which only the form's Cancel button asks for.
        to_annul = self._l10n_pt_issued_not_done()
        to_annul._l10n_pt_check_annullable()
        if self.env.context.get('l10n_pt_cancel_with_reason') and to_annul.filtered(lambda p: not p.l10n_pt_cancel_reason):
            return self._l10n_pt_action_cancel_with_reason(
                default_l10n_pt_notice="\n".join(to_annul.mapped(lambda p: p._l10n_pt_annulment_notice())),
            )
        res = super().action_cancel()
        to_annul._l10n_pt_record_cancellation()
        return res

    def action_print_delivery_slip(self):
        self.ensure_one()
        if self.country_code == 'PT' and self.l10n_pt_document_number and self.l10n_pt_print_version:
            return self.env['ir.actions.act_window']._for_xml_id('l10n_pt_certification.action_open_reprint_wizard')
        return self.env.ref('stock.action_report_delivery').report_action(self)

    ####################################
    # ISSUING
    ####################################

    def _l10n_pt_issue(self, before_transport=False):
        """
        Date and number the transfers that need a transport document, together so that both orders agree
        (Despacho 8632/2014 1.6, 2.1.5).

        :param before_transport: issue ready transfers before their goods leave, to communicate them first.
            They are then signed here, or not issued at all; at validation, `_action_done` signs them.
        :return: the transfers issued
        """
        to_issue = self.filtered(lambda p: (
            p.country_code == 'PT' and not p.l10n_pt_document_number and p._l10n_pt_stock_at_series()
        ))
        now = fields.Datetime.now()
        if before_transport:
            to_issue._l10n_pt_check_issuable_before_transport(now)
        else:
            to_issue.filtered(
                lambda p: not p.l10n_pt_start_transport_date or p.l10n_pt_start_transport_date < now,
            ).l10n_pt_start_transport_date = now
        to_issue.l10n_pt_issue_date = now
        to_issue._set_l10n_pt_document_number()
        if before_transport:
            # Never communicate an unsigned document: when signing fails, nothing is issued.
            try:
                to_issue.with_context(l10n_pt_stock_raise_signing_errors=True)._l10n_pt_compute_missing_hashes()
            except UserError as e:
                raise UserError(self.env._(
                    "The transport documents could not be signed, so they cannot be issued and communicated:\n%(error)s",
                    error=e.args[0],
                )) from e
        return to_issue

    def _l10n_pt_check_issuable_before_transport(self, now):
        """Refuse transfers not fully reserved or without a Start of Transport still to come, all in one error."""
        reasons = []
        for picking in self:
            start = picking.l10n_pt_start_transport_date
            if not start:
                reasons.append(self.env._("%(transfer)s: no Start of Transport was entered", transfer=picking.name))
            elif start <= now:
                reasons.append(self.env._(
                    "%(transfer)s: its Start of Transport, %(date)s, has passed",
                    transfer=picking.name,
                    date=format_datetime(self.env, start),
                ))
            if picking.state != 'assigned' or not _l10n_pt_moves_in_full(
                picking.move_ids.filtered(lambda m: m.state != 'cancel'),
            ):
                reasons.append(self.env._("%(transfer)s: its goods are not all reserved", transfer=picking.name))
        if reasons:
            raise UserError(self.env._(
                "These transfers cannot be issued before their goods leave:\n%(reasons)s\n\nA transport "
                "document states when its goods leave and which goods: enter a Start of Transport still to "
                "come, and issue a transfer once it is ready in full.",
                reasons="\n".join(f"- {reason}" for reason in reasons),
            ))

    def _l10n_pt_stock_at_series(self):
        """The operation type's series for the transfer's document type."""
        self.ensure_one()
        if self.l10n_pt_document_type == 'incoming':
            return self.picking_type_id.l10n_pt_stock_return_at_series_id
        if self.l10n_pt_document_type:
            return self.picking_type_id.l10n_pt_stock_at_series_id
        return self.env['l10n_pt.at.series']

    def _set_l10n_pt_document_number(self):
        # The transfer keeps this series even if its operation type is later given another one (Despacho
        # 8632/2014 1.9, 2.1.5).
        to_number = self.filtered(lambda p: p.country_code == 'PT' and not p.l10n_pt_document_number)
        for pickings in to_number.grouped(lambda p: (p.picking_type_id, p.l10n_pt_document_type)).values():
            pickings.l10n_pt_at_series_id = pickings[0]._l10n_pt_stock_at_series()
        to_number = to_number.filtered('l10n_pt_at_series_id')
        to_number._check_l10n_pt_at_series_id()
        to_number._check_l10n_pt_dates()
        return super()._set_l10n_pt_document_number()

    def _l10n_pt_check_validated_as_issued(self):
        """Refuse to validate a transfer issued beforehand otherwise than in full, as its document states."""
        for picking in self._l10n_pt_issued_not_done():
            moves = picking.move_ids.filtered(lambda m: m.state != 'cancel')
            partial = moves.filtered('picked') and moves.filtered(lambda m: not m.picked)
            if partial or not _l10n_pt_moves_in_full(moves):
                raise UserError(self.env._(
                    "%(document)s was issued for the goods of %(transfer)s: validate it in full, as issued.",
                    document=picking.l10n_pt_document_number,
                    transfer=picking.name,
                ))

    def _l10n_pt_without_at_series(self):
        """The transfers that need a transport document but whose operation type has no AT series for it."""
        return self.filtered(lambda p: (
            p.country_code == 'PT'
            and p.l10n_pt_document_type
            and not p.l10n_pt_document_number
            and not p._l10n_pt_stock_at_series()
        )) - self._l10n_pt_documented_elsewhere()

    def _l10n_pt_documented_elsewhere(self):
        """The transfers documented by another document, never reported as leaving without a transport document."""
        return self.browse()

    def _l10n_pt_log_without_transport_document(self):
        document_types = dict(self._fields['l10n_pt_document_type']._description_selection(self.env))
        self._message_log_batch(bodies={
            picking.id: self.env._(
                "Validated without a transport document: its operation type, %(operation_type)s, has no AT "
                "series for a %(document_type)s.",
                operation_type=picking.picking_type_id.display_name,
                document_type=document_types.get(picking.l10n_pt_document_type, picking.l10n_pt_document_type),
            )
            for picking in self
        })

    def _l10n_pt_issued_not_done(self):
        """The issued transfers not validated yet."""
        return self._l10n_pt_issued().filtered(lambda p: p.state not in ('done', 'cancel'))

    def _l10n_pt_documents_to_annul(self):
        # EXTENDS l10n_pt_certification
        return self._l10n_pt_issued_not_done()

    def _l10n_pt_check_annullable(self):
        """Refuse to annul an issued transport document whose transport has started (AT FAQ 5418, 5419)."""
        now = fields.Datetime.now()
        if started := self.filtered(lambda p: p.l10n_pt_start_transport_date and p.l10n_pt_start_transport_date <= now):
            raise UserError(self.env._(
                "%(documents)s cannot be annulled: its transport has started, after which the AT no longer "
                "allows annulling a transport document. Validate it as issued.",
                documents=started.mapped('l10n_pt_document_number'),
            ))

    def _l10n_pt_annulment_notice(self):
        """What annulling this document means, shown before it is annulled."""
        self.ensure_one()
        return self.env._(
            "%(document)s will be annulled: it stays in its series, as annulled.",
            document=self.l10n_pt_document_number,
        )

    def _l10n_pt_raise_if_issued(self, what):
        """Refuse a change of ``what`` (a label, or a list of field labels) on issued transfers."""
        if issued := self._l10n_pt_issued():
            if not_done := issued.filtered(lambda p: p.state != 'done'):
                raise UserError(self.env._(
                    "%(documents)s was issued as a transport document: its %(what)s can no longer be changed. "
                    "Validate it as issued.",
                    documents=not_done.mapped('l10n_pt_document_number'),
                    what=what,
                ))
            raise UserError(self.env._(
                "%(documents)s was issued as a transport document: its %(what)s can no longer be changed. "
                "Make a return to correct it.",
                documents=issued.mapped('l10n_pt_document_number'),
                what=what,
            ))

    ####################################
    # PRINTING
    ####################################

    def _l10n_pt_check_printable(self):
        """
        Refuse to print a transfer that may still be issued: its first print is stored and served on every
        reprint, and goods must not travel with an unsigned document (Despacho 8632/2014 1.6, 2.1.5).
        """
        not_issued = self.filtered(lambda p: not p.l10n_pt_document_number and p.state not in ('done', 'cancel'))
        if without_series := not_issued.filtered(lambda p: not p._l10n_pt_stock_at_series()):
            raise UserError(self.env._(
                "%(transfers)s will be validated without a transport document, as its operation type has no "
                "AT series: its delivery slip can only be printed once it is validated. To prepare the "
                "goods, print the Picking Operations instead.",
                transfers=without_series.mapped('name'),
            ))
        if not_issued:
            raise UserError(self.env._(
                "A transport document can only be printed once it is issued, when its transfer is "
                "validated or communicated to the AT before its goods leave: %(transfers)s. To prepare "
                "the goods, print the Picking Operations instead.",
                transfers=not_issued.mapped('name'),
            ))
        issued = self.filtered('l10n_pt_document_number')
        issued._l10n_pt_sign_unsigned()
        if unsigned := issued.filtered(lambda p: not p.l10n_pt_inalterable_hash):
            raise UserError(self.env._(
                "%(documents)s could not be signed yet, so it cannot be printed. The signing service may "
                "be unavailable: try again in a moment.",
                documents=unsigned.mapped('l10n_pt_document_number'),
            ))

    def _l10n_pt_sign_unsigned(self):
        """Sign the unsigned issued transfers with the rest of their series; no service call if there are none."""
        if self.filtered(lambda p: p.l10n_pt_document_number and not p.l10n_pt_inalterable_hash):
            self._l10n_pt_compute_missing_hashes()

    def _l10n_pt_get_first_print_copy_labels(self):
        # One for the recipient, the inspection and the sender (RBC art. 5(2), 6(5)).
        if self.l10n_pt_document_number:
            return ['Original', 'Duplicado', 'Triplicado']
        return super()._l10n_pt_get_first_print_copy_labels()

    def _l10n_pt_get_loading_and_unloading_places(self):
        """The partners at whose addresses the goods are loaded and unloaded (RBC art. 2(1)(h)-(i), 4(4))."""
        self.ensure_one()
        company_partner = self.company_id.partner_id
        loading = self.location_id.warehouse_id.partner_id or company_partner
        if self.location_dest_id.warehouse_id:
            unloading = self.location_dest_id.warehouse_id.partner_id or company_partner
        else:
            unloading = self.partner_id
        return loading, unloading

    def _l10n_pt_get_recipient(self):
        """Who the goods are sent to (RBC art. 4(2)(c)): the company itself between its own sites."""
        self.ensure_one()
        if self.location_dest_id.warehouse_id:
            return self.company_id.partner_id
        return self.partner_id.commercial_partner_id

    ####################################
    # AT DOCUMENT HOOKS
    ####################################

    def _l10n_pt_get_document_type(self):
        """
        The movement document this transfer is by its nature (Portaria 302/2016 4.2.3.8, RBC art. 6(1), CIVA
        art. 36(3)), or False when the company issues none for it.
        """
        self.ensure_one()
        if self.l10n_pt_no_transport_document:
            return False
        code = self.picking_type_id.code
        if code == 'outgoing':
            # Goods sent back to their supplier travel under a return note (GD).
            document_type = 'incoming' if self.return_id.picking_type_code == 'incoming' else 'outgoing'
        elif code == 'internal':
            # Only a move between two of the company's sites puts goods in circulation (GT).
            document_type = 'outgoing' if self.location_id.warehouse_id != self.location_dest_id.warehouse_id else False
        else:
            # Receipts and customer returns: the sender issues the transport document.
            return False
        # Goods leaving Portugal are outside the RBC (art. 3(2)(b)-(c)); no country is taken to be Portugal.
        _loading, unloading = self._l10n_pt_get_loading_and_unloading_places()
        if document_type and unloading.country_id and unloading.country_id.code != 'PT':
            return False
        return document_type

    def _l10n_pt_get_product_templates(self):
        # EXTENDS l10n_pt_certification
        return self.move_ids.product_id.product_tmpl_id

    def _l10n_pt_get_saft_doc_type(self):
        self.ensure_one()
        return SAFT_PT_MOVEMENT_TYPE_MAP[self.l10n_pt_document_type]

    def _get_integrity_hash_fields(self):
        if hash_fields := super()._get_integrity_hash_fields():
            return [*hash_fields, 'l10n_pt_issue_date']
        return hash_fields

    def _l10n_pt_series_domain(self, at_series):
        return [
            *super()._l10n_pt_series_domain(at_series),
            ('l10n_pt_document_type', '=', at_series.document_type),
        ]

    def _l10n_pt_document_label(self, at_series):
        return self.env._("transport document"), self.env._("transport documents"), self.env._("Transport documents")

    def _l10n_pt_qr_get_customer(self):
        # The recipient as printed (Portaria 302/2016 4.2.3.11).
        return self._l10n_pt_get_recipient()

    def _l10n_pt_get_tax_details_by_region(self):
        # No taxes: the QR code reads I1:0.
        return {}

    def _calculate_hashes(self, previous_hash=None):
        # A failed signature does not block validation, and is retried later; it blocks issuing before transport.
        try:
            return super()._calculate_hashes(previous_hash=previous_hash)
        except UserError as e:
            if self.env.context.get('l10n_pt_stock_raise_signing_errors'):
                raise
            self._message_log_batch(bodies={p.id: e.args[0] for p in self})
            return {}

    def _l10n_pt_post_hash_hook(self):
        # Signing may be retried long after the transfer was issued: the chatter shows when it finally was.
        self._message_log_batch(bodies={
            picking.id: self.env._("The transport document %(document)s was signed.", document=picking.l10n_pt_document_number)
            for picking in self
        })

    def _cron_l10n_pt_stock_compute_missing_hashes(self):
        self._l10n_pt_compute_missing_hashes(
            self.env['res.company'].search([('account_fiscal_country_id.code', '=', 'PT')]),
        )
