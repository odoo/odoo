from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain
from odoo.tools import SQL
from odoo.tools.misc import format_date

from odoo.addons.l10n_pt_certification.models.l10n_pt_document_mixin import (
    l10n_pt_shared_series_access_error,
)
from odoo.addons.l10n_pt_certification.utils import hashing as pt_hash_utils

INTEGRITY_HASH_BATCH_SIZE = 1000


class L10nPtHashedDocumentMixin(models.AbstractModel):
    """
    Signature chain, write lock and integrity report of ``sale.order`` and ``stock.picking``; ``account.move``
    uses core's hashing instead.

    Models implement ``_l10n_pt_document_label``.
    """
    _name = 'l10n_pt.hashed.document.mixin'
    _description = "Portuguese AT Document (signed & QR code)"
    _inherit = ['l10n_pt.qr.document.mixin']

    l10n_pt_inalterable_hash = fields.Char(string="Inalterability Hash", readonly=True, copy=False)
    # The chain follows this integer: as a string, the document number sorts .../100000 before .../99999.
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

    def _l10n_pt_documents_to_annul(self):
        """The documents of ``self`` that cancelling annuls, which needs a reason."""
        return self._l10n_pt_issued()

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
    # CANCELLATION
    ####################################

    def _l10n_pt_action_cancel_with_reason(self, **context):
        """The wizard asking for the reason of the cancellation, which then cancels ``self``."""
        action = self.env['ir.actions.actions']._for_xml_id('l10n_pt_certification.action_l10n_pt_cancel')
        action['context'] = {'active_model': self._name, 'active_ids': self.ids, **context}
        return action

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
        Sign the numbered documents not signed yet, series by series: on records, those of their own companies; on
        the model, those of ``company`` (one or several).
        """
        companies = company or self.company_id
        # sudo: a series shared across branches is one chain, whichever companies the user may access.
        documents = self.sudo()
        for at_series in self._l10n_pt_get_companies_series(companies):
            series_domain = Domain(self._l10n_pt_series_domain(at_series))
            # Numbering issues a document: unnumbered drafts stay out of the chain.
            records = documents.search(
                series_domain & Domain('l10n_pt_document_number', '!=', False) & Domain('l10n_pt_inalterable_hash', '=', False),
                order='l10n_pt_sequence_number',
            )
            if not records:
                continue

            previous_record = documents.search(
                Domain(self._l10n_pt_chain_domain(at_series)), order='l10n_pt_sequence_number desc', limit=1,
            )
            __, previous_hash = pt_hash_utils.split_inalterable_hash(previous_record.l10n_pt_inalterable_hash)
            records_hashes = records._calculate_hashes(previous_hash)
            for record, l10n_pt_inalterable_hash in records_hashes.items():
                record.l10n_pt_inalterable_hash = l10n_pt_inalterable_hash
            self.browse([record.id for record in records_hashes])._l10n_pt_post_hash_hook()

    def _l10n_pt_get_companies_series(self, companies):
        """The AT series of this model's document types that any of ``companies`` may use, ended ones included."""
        # `active` is a validity window, not an archive flag: the documents of an ended series still have to be
        # signed and verified.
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
        The document family's name in the integrity report, translated: ``(singular, plural, sentence_plural)``,
        e.g. ``("sales order", "sales orders", "Sales Orders")``. A model can hold several, one per series.
        """
        raise NotImplementedError

    def _l10n_pt_verify_hashed_document(self, record, previous_hash, public_keys):
        """
        Whether the signature matches the document's values, under the key version stored in its hash.

        :param public_keys: {key version: public key}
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
        """Verify each AT series chain of this model for ``company``, for the integrity report."""
        self.env[self._name]._l10n_pt_compute_missing_hashes(company)

        results = []

        # Fetched from IAP once, and only if there is a signature to check.
        public_keys = None
        for at_series in self._l10n_pt_get_companies_series(company):
            singular, _plural, sentence_plural = self._l10n_pt_document_label(at_series)
            # sudo: a shared series chains documents of companies the user may not see; only ids are read here, each
            # document is then verified with the user's rights.
            query = self.sudo()._search(
                domain=self._l10n_pt_chain_domain(at_series),
                order="l10n_pt_sequence_number",
            )

            first_record = last_record = corrupted_record = self.browse()

            self.env.execute_query(SQL("DECLARE l10n_pt_hashed_documents CURSOR FOR %s", query.select()))
            # Stop at the first corrupted document: the report names that one.
            while not corrupted_record and (record_ids := self.env.execute_query(
                SQL("FETCH %s FROM l10n_pt_hashed_documents", INTEGRITY_HASH_BATCH_SIZE),
            )):
                self.env.invalidate_all()
                records = self.browse([record_id[0] for record_id in record_ids])
                if public_keys is None:
                    public_keys = pt_hash_utils.get_public_keys(self.env)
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
