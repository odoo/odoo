import json
import logging
from collections import defaultdict
from datetime import timedelta

import requests

from odoo import api, fields, models
from odoo.tools import SQL, index_exists, split_every

_logger = logging.getLogger(__name__)


class BankAccountVerification(models.Model):
    _name = 'l10n_pl.bank.account.verification'
    _description = 'PL Bank Account Verification'

    verification_status = fields.Selection(
        selection=[
            ('valid', 'Valid'),
            ('invalid', 'Invalid'),  # Bank account not referenced (in gov files) for partner's vat number
            ('incomplete_partner', 'Incomplete partner'),  # Inside Odoo, no IAP call
            ('incorrect_data', 'Wrong data format'),  # Inside Odoo, no IAP call
            ('not_found_partner', 'Partner not found'),  # TODO remove in master
            ('pending', 'Pending validation'),  # IAP called -> error but not due to bad args, try again later
            ('error', 'Error'),  # IAP called -> bad args or vat or bank account not right format, NO LATER TRY
        ],
        string="Verification Status",
        readonly=True,
        required=True,
        help="Flag the payment verification status with one of the following:\n"
            "- Valid: The partner VAT is linked to the bank account used for this payment.\n"
            "- Invalid: The partner VAT is not linked to the bank account used for this payment.\n"
            "- Incomplete partner: The partner has no VAT and/or no bank account, or vat has not the right format.\n"
            "- Wrong data format: The vat and/or the bank account have not the right format.\n"
            "- Partner not found: Partner VAT not found in Government files.\n"
            "- Pending validation: For technical reasons, it will be checked again automatically later.\n"
            "- Error: An error occurred during check with IAP.\n"
    )
    # stored in UTC, timestamp when the verification is created or modified
    verification_timestamp = fields.Datetime("Verification Timestamp", readonly=True)
    # Data validity date, if IAP respond without error the answer are valid for the date requested
    verification_date = fields.Date(index=False)
    # TODO rename to digest in master
    # digest when request to iap is 'valid', False if 'invalid' or any other status, requestId when request to PL API
    verification_request_id = fields.Char("Correlation ID", readonly=True)
    partner_bank_id = fields.Many2one('res.partner.bank', readonly=True, string="Bank Account")
    # We need to store the bank account number itself to prevent changes on the res.partner.bank record
    partner_bank_account_number = fields.Char(
        compute='_compute_partner_bank_account_number',
        readonly=True,
        store=True,
        index=False,
    )
    partner_id = fields.Many2one('res.partner', readonly=True, string="Partner")
    # We need to store the partner VAT itself to prevent changes on the res.partner record
    partner_vat = fields.Char(
        compute='_compute_partner_vat',
        readonly=True,
        store=True,
        index=False,
    )

    def _auto_init(self):
        super()._auto_init()
        if not index_exists(self.env.cr, 'l10n_pl_unique_bank_account_verificattion'):
            self.env.cr.execute("""
                CREATE UNIQUE INDEX l10n_pl_unique_bank_account_verificattion
                                 ON l10n_pl_bank_account_verification(verification_date, partner_bank_account_number, partner_vat)
            """)

    @api.autovacuum
    def _gc_bank_account_verification(self):
        self.env.cr.execute("""
            SELECT tc.table_name,
                   kcu.column_name
              FROM information_schema.table_constraints AS tc
              JOIN information_schema.key_column_usage AS kcu USING (constraint_name, table_schema)
              JOIN information_schema.constraint_column_usage AS ccu USING (constraint_name)
             WHERE tc.constraint_type = 'FOREIGN KEY'
               AND ccu.table_schema = 'public'
               AND ccu.table_name = 'l10n_pl_bank_account_verification'
        """)
        table_column = self.env.cr.fetchall()
        if not table_column:
            return

        query = SQL(
            "DELETE FROM l10n_pl_bank_account_verification WHERE %s",
            SQL(" AND ").join(
                SQL(
                    "NOT EXISTS (SELECT 1 FROM %(table)s WHERE %(column)s = l10n_pl_bank_account_verification.id)",
                    table=SQL.identifier(table_name),
                    column=SQL.identifier(column_name),
                )
                for table_name, column_name in table_column
            )
        )
        self.env.cr.execute(query)

    @api.depends('partner_bank_id')
    def _compute_partner_bank_account_number(self):
        for verification in self:
            # Only write at creation, to prevent account number changes
            if not verification.partner_bank_account_number:
                verification.partner_bank_account_number = verification.partner_bank_id.sanitized_account_number

    @api.depends('partner_id')
    def _compute_partner_vat(self):
        for verification in self:
            # Only write at creation, to prevent VAT changes
            if not verification.partner_vat:
                verification.partner_vat = verification.partner_id.vat

    @api.model
    def _cron_check_pending_verification(self):
        pending_verifications = self.search([('verification_status', '=', 'pending')])
        if pending_verifications:
            self._l10n_pl_get_verification(
                [(verif.partner_id, verif.partner_bank_id) for verif in pending_verifications],
                fields.Date.context_today(self.with_context(tz='Europe/Warsaw')),
            )

    def _l10n_pl_get_verification(self, partners_to_banks, date):
        """
        :param partners_to_banks: list(tuple(partner, bank)): partner banks to get verification for, associated with partner
        :param date: date the verifications must be valid for
        :returns: A recordset of l10n_pl.bank.account.verification for all res.partner.bank in param
        """
        def verification_key(verif):
            match verif:
                case dict():
                    return verif['partner_id'], verif.get('partner_vat'), verif.get('partner_bank_id'), verif.get('partner_bank_account_number')
                case tuple((partner, bank)):
                    return partner.id, partner.vat, bank.id, bank.sanitized_account_number
                case _:
                    return verif.partner_id.id, verif.partner_vat, verif.partner_bank_id.id, verif.partner_bank_account_number

        incomplete_partners = self.env['res.partner']
        partner_banks = []
        for partner, bank in dict.fromkeys(partners_to_banks):
            if not bank or partner.vat in [False, '/', 'na', 'NA']:
                incomplete_partners |= partner
            else:
                partner_banks.append((partner, bank))

        verifications = self.browse()
        vals_list = []

        # A partner without VAT or bank account keeps the same verification, whatever the date
        if incomplete_partners:
            verifications |= self.search([
                ('partner_id', 'in', incomplete_partners.ids),
                ('verification_status', '=', 'incomplete_partner'),
            ])
            if partners_to_create := incomplete_partners - verifications.partner_id:
                vals_list += self._get_creation_vals('incomplete_partner', partner_ids=partners_to_create.ids)

        # Verifications on the same data that don't need a new check: checked for the date, with data IAP can't check,
        # or pending but checked less than 30 seconds ago. Older pending ones are checked again.
        key2checked = key2pending = {}
        if partner_banks:
            partners = self.env['res.partner'].union(*(partner for partner, _bank in partner_banks))
            banks = self.env['res.partner.bank'].union(*(bank for _partner, bank in partner_banks))
            existing = self.search([
                ('partner_id', 'in', partners.ids),
                ('partner_vat', 'in', partners.mapped('vat')),
                ('partner_bank_id', 'in', banks.ids),
                ('partner_bank_account_number', 'in', banks.mapped('sanitized_account_number')),
                '|',
                '&', ('verification_status', 'in', ['valid', 'invalid', 'error']), ('verification_date', '=', date),
                ('verification_status', 'in', ['incorrect_data', 'pending']),
            ])
            verifications |= existing
            pending_to_check = existing.filtered(lambda verif: (
                verif.verification_status == 'pending'
                and verif.verification_timestamp < fields.Datetime.now() - timedelta(seconds=30)
            ))
            key2checked = (existing - pending_to_check).grouped(verification_key)
            key2pending = pending_to_check.grouped(verification_key)

        to_check = defaultdict(set)  # {(vat, bank_account): set(res.partner.bank)}
        for partner, bank in partner_banks:
            if verification_key((partner, bank)) in key2checked:
                continue
            vat = partner.vat.removeprefix('pl').removeprefix('PL')
            bank_account = bank.sanitized_account_number.removeprefix('pl').removeprefix('PL')
            if len(vat) == 10 and vat.isdigit() and len(bank_account) == 26 and bank_account.isdigit():
                to_check[vat, bank_account].add(bank)
            else:
                vals_list += self._get_creation_vals('incorrect_data', partner_banks=bank)

        # IAP supports 500 combinations per request
        for combinations in split_every(500, to_check):
            response = False
            try:
                response = self._make_request(list(combinations))
                response_content = self._handle_response(response)
            except (requests.RequestException, ValueError, json.decoder.JSONDecodeError) as e:
                status, error_message = self._handle_error(response, e)
                _logger.warning("Error while making request with combinations %s, and date %s", combinations, date)
                _logger.warning(error_message)
                vals_list += self._get_creation_vals(
                    status,
                    partner_banks=[bank for combination in combinations for bank in to_check[combination]],
                    # pending verifications are not dated, they will be checked again later
                    date=date if status == 'error' else False,
                )
            else:
                iap_date = fields.Date.from_string(response_content['validity_date'])
                key2previous_verifs = dict()
                if iap_date != date:
                    # iap doesn't have today's data, we need to check if verifications already exists for this date
                    bank_ids = [bank.id for combination in combinations for bank in to_check[combination]]
                    banks = self.env['res.partner.bank'].browse(bank_ids)
                    previous_verifs = self.search([
                        ('partner_id', 'in', banks.partner_id.ids),
                        ('partner_vat', 'in', banks.partner_id.mapped('vat')),
                        ('partner_bank_id', 'in', banks.ids),
                        ('partner_bank_account_number', 'in', banks.mapped('sanitized_account_number')),
                        ('verification_status', 'in', ['valid', 'invalid', 'error']),
                        ('verification_date', '=', iap_date),
                    ])
                    key2previous_verifs = previous_verifs.grouped(verification_key)
                    verifications |= previous_verifs
                for val in response_content['combinations']:
                    bank = next(iter(to_check[val['vat'], val['bank_account']]))
                    previous_verif = key2previous_verifs.get(verification_key((bank.partner_id, bank)))
                    if not previous_verif:
                        vals_list += self._get_creation_vals(
                            'valid' if val['hash'] else 'invalid',
                            partner_banks=bank,
                            digest=val['hash'],
                            date=response_content['validity_date'],
                        )
                    elif previous_verif.verification_status == 'error':
                        # verif in error and now (in)valid
                        previous_verif.sudo().write({
                            'verification_status': 'valid' if val['hash'] else 'invalid',
                            'verification_timestamp': fields.Datetime.now(),
                            'verification_request_id': val['hash'],
                        })

        # Payments reference the pending verifications: refresh them instead of creating new ones
        to_create = []
        for vals in vals_list:
            if pending_verifications := key2pending.get(verification_key(vals)):
                pending_verifications.sudo().write(vals)
            else:
                to_create.append(vals)

        return verifications | self.sudo().create(to_create).sudo(self.env.su)

    @api.model
    def _make_request(self, combinations, date=False):
        """Send request to IAP and returns the response"""
        db_uuid = self.env['ir.config_parameter'].sudo().get_str('database.uuid')
        url = 'https://iap-services.odoo.com/api/l10n_pl_edi/1/check_vat'
        return requests.post(url, json={'db_uuid': db_uuid, 'combinations': combinations}, timeout=20)

    @api.model
    def _handle_response(self, response):
        """
        Handle response given by the API
        :param response: The response received by the API
        :return: Response content or raise an error
        """
        if response.status_code == 200:
            return response.json()

        response.raise_for_status()

    @api.model
    def _handle_error(self, response, err):
        if isinstance(err, requests.exceptions.ConnectionError):
            return 'pending', "Cannot reach IAP server"
        if response in [False, None]:
            return 'error', str(err)
        try:
            content = json.loads(response.content.decode())
            code = content.get('code', 'bad_arg')
            msg = content.get('message', "Unknown error")
            return 'pending' if code == 'try_again' else 'error', msg
        except (json.decoder.JSONDecodeError, AttributeError):
            return 'error', str(err)

    def _get_creation_vals(self, status, partner_banks=[], partner_ids=[], date=False, digest=False):
        """
        Build a list of creation vals. partner_banks should always be provided, only empty in case
        the partner has no bank account linked and then 'partner_ids' arg should be filled (one or the other)
        :param status: status, see verification_status selection
        :param partner_banks: list of bank accounts: can only be empty when partners have no bank account linked
        :param partner_ids: list of partner **ids** that have no bank account linked
        :param date: date of the data validity (only provided for verifications with 'valid' or 'invalid' state)
        :param digest: the digest of the combination
        :returns: list of creation vals
        """
        assert bool(partner_ids) ^ bool(partner_banks), "only partner_banks or partners, not both"
        assert status != 'valid' or digest, "digest is required for valid verification"
        assert status not in ('invalid', 'valid') or date, "date is required for valid and invalid verification"
        create_vals = []
        default_vals = {
            'verification_status': status,
            'verification_timestamp': fields.Datetime.now(),
            'verification_date': date,
        }

        # partners with a linked bank account, having a valid vat
        for partner_bank in partner_banks:
            vals = dict(default_vals)
            vals.update({
                'partner_bank_id': partner_bank.id,
                'partner_bank_account_number': partner_bank.sanitized_account_number,
                'partner_id': partner_bank.partner_id.id,
                'partner_vat': partner_bank.partner_id.vat,
                'verification_request_id': digest
            })
            create_vals.append(vals)

        # partners with no bank account or no valid vat
        for partner_id in partner_ids:
            vals = dict(default_vals)
            vals['partner_id'] = partner_id
            create_vals.append(vals)

        return create_vals
