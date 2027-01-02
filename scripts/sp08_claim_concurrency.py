#!/usr/bin/env python3
"""Physical claim/accounting races on a separate disposable native company.

The superuser configures isolated fixtures and archives them. Every operational
mutation runs as an ordinary maker, independent approver or finance reviewer.
Native nonbank offsets are synthetic ledger fixtures, never bank execution.
"""
import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import secrets
import sys

from sp06_package import source_fingerprint
from sp06_preservation import closure

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', required=True)
    args = parser.parse_args()
    if not args.database.startswith('mg_mms_sp08_test_'):
        parser.error('Use an isolated mg_mms_sp08_test_* database.')
    sys.path.insert(0, str(ROOT))
    import odoo.init
    from odoo import api, Command, fields, SUPERUSER_ID
    from odoo.exceptions import LockError, UserError
    from odoo.modules.registry import Registry
    from odoo.tools import config
    from psycopg2.errors import SerializationFailure

    config.parse_config(['--addons-path', f'{ROOT}/addons,{ROOT}/custom_addons',
        '--data-dir', str(ROOT / '.runtime/odoo'), '--no-http',
        '--db_host', os.environ.get('MG_DB_HOST', '127.0.0.1'),
        '--db_port', os.environ.get('MG_DB_PORT', '55432'),
        '--db_user', os.environ.get('MG_DB_USER', 'mg_test'), '-d', args.database])
    registry = Registry(args.database)
    modules = sorted(closure(ROOT / 'custom_addons'))
    source = source_fingerprint(modules)
    result = {'passed': False, 'database': args.database, 'custom_modules': modules,
        'custom_source_sha256_before': source, 'started_at_utc': datetime.now(timezone.utc).isoformat(),
        'scope': 'Distinct physical PostgreSQL connections, native ORM and ordinary actors; synthetic NONBANK offsets only.',
        'races': {}}
    company_id = None
    users = []

    def environment(cr, user):
        return api.Environment(cr, user, {'allowed_company_ids': [company_id],
            'tracking_disable': True, 'no_reset_password': True})

    def claim(env, voyage=None):
        if voyage is None:
            voyage = env['mg.voyage'].create({'company_id': company_id, 'partner_id': partner_id,
                'currency_id': currency_id, 'vessel_id': vessel_id, 'origin_id': origin_id,
                'destination_id': destination_id, 'planned_start': fields.Datetime.now(),
                'planned_end': fields.Datetime.now() + timedelta(days=2), 'voyage_type': 'laden'})
        return env['mg.maritime.claim'].create({'voyage_id': voyage.id, 'claim_kind': 'freight',
            'direction': 'receivable', 'partner_id': partner_id, 'currency_id': currency_id,
            'amount': 200, 'contract_reference': 'Explicit synthetic claim clause',
            'basis': 'Filed isolated concurrency facts'})

    def agreed(env):
        rec = claim(env)
        rec.action_submit()
        rec.with_user(approver).action_approve()
        rec.action_prepare()
        rec.action_send_claim('Actual synthetic filing reference')
        proposal = rec.action_propose_agreement(200, 'Actual synthetic agreement reference')
        agreement = env['mg.maritime.claim.agreement'].browse(proposal['res_id'])
        agreement.action_submit()
        agreement.with_user(approver).action_approve()
        rec.action_agree(agreement.id)
        return rec

    def invoice(env):
        move = env['account.move'].create({'company_id': company_id, 'partner_id': partner_id,
            'currency_id': currency_id, 'move_type': 'out_invoice', 'journal_id': sale_journal_id,
            'invoice_date': fields.Date.today(), 'invoice_line_ids': [Command.create({
                'name': 'Synthetic claim invoice for physical race', 'account_id': revenue_id,
                'quantity': 1, 'price_unit': 200, 'tax_ids': [Command.clear()]})]})
        move.action_post()
        return move

    def clear(env, move):
        line = move.line_ids.filtered(lambda row: row.account_id.id == receivable_id)
        assert len(line) == 1
        offset = env['account.move'].create({'company_id': company_id,
            'journal_id': offset_journal_id, 'date': fields.Date.today(),
            'ref': 'SYNTHETIC NONBANK OFFSET: no payment or bank execution',
            'line_ids': [
                Command.create({'name': 'Synthetic clearing', 'account_id': receivable_id,
                    'partner_id': partner_id, 'debit': line.credit, 'credit': line.debit}),
                Command.create({'name': 'Synthetic nonbank offset', 'account_id': offset_id,
                    'debit': line.debit, 'credit': line.credit})]})
        offset.action_post()
        (line | offset.line_ids.filtered(lambda row: row.account_id.id == receivable_id)).reconcile()
        assert move.currency_id.is_zero(move.amount_residual)
        return line

    def pids(first, second):
        ids = [first._cnx.get_backend_pid(), second._cnx.get_backend_pid()]
        assert len(set(ids)) == 2
        return ids

    def stale(cursor, action):
        try:
            action()
        except (LockError, SerializationFailure) as error:
            cursor.rollback()
            return type(error).__name__
        raise AssertionError('A stale physical transaction unexpectedly succeeded.')

    def denied(cursor, action):
        try:
            action()
        except UserError as error:
            cursor.rollback()
            return type(error).__name__
        raise AssertionError('A fresh retry ignored committed claim finality.')

    try:
        with registry.cursor() as cr:
            root = api.Environment(cr, SUPERUSER_ID, {'tracking_disable': True, 'no_reset_password': True})
            token = secrets.token_hex(5)
            company = root['res.company'].create({'name': 'SP08 CLAIM RACE TEST ' + token,
                'iap_enrich_auto_done': True})
            company_id, currency_id = company.id, company.currency_id.id
            root = root(context=dict(root.context, allowed_company_ids=company.ids))
            groups = (root.ref('mg_chartering.group_chartering_manager') |
                root.ref('sales_team.group_sale_salesman_all_leads') |
                root.ref('mg_vessel_management.group_agreement_manager') |
                root.ref('mg_laytime_claims.group_laytime_manager'))
            for role in ('maker', 'approver', 'finance'):
                actor_groups = groups
                if role == 'finance':
                    actor_groups |= (root.ref('mg_laytime_claims.group_claim_finance') |
                                     root.ref('account.group_account_manager'))
                user = root['res.users'].create({'name': 'Synthetic claim race ' + role,
                    'login': 'sp08_claim_race_' + role + '_' + token, 'company_id': company_id,
                    'company_ids': [Command.set(company.ids)], 'group_ids': [Command.set(actor_groups.ids)]})
                users.append(user.id)
            maker, approver, finance = users
            for model in ('mg.maritime.claim', 'mg.maritime.claim.agreement'):
                root['mg.approval.policy'].create({'name': 'Synthetic independent claim race authority',
                    'company_id': company_id, 'model_id': root['ir.model']._get_id(model),
                    'minimum_amount': 0, 'approver_ids': [Command.set([approver])], 'quorum': 1})
            partner = root['res.partner'].create({'name': 'Synthetic claim race counterparty',
                'company_id': company_id})
            partner_id = partner.id
            accounts = root['account.account'].with_company(company).create([
                {'name': name, 'code': code, 'account_type': kind, 'reconcile': reconcile,
                 'company_ids': [Command.set(company.ids)]}
                for name, code, kind, reconcile in (
                    ('Synthetic receivable', 'CRREC', 'asset_receivable', True),
                    ('Synthetic revenue', 'CRREV', 'income', False),
                    ('Synthetic nonbank offset', 'CROFF', 'equity', False))])
            receivable_id, revenue_id, offset_id = accounts.ids
            partner.with_company(company).property_account_receivable_id = receivable_id
            journals = root['account.journal'].create([
                {'name': name, 'code': code, 'type': kind, 'company_id': company_id,
                 'default_account_id': account}
                for name, code, kind, account in (
                    ('Synthetic claim sales', 'CRSL', 'sale', revenue_id),
                    ('Synthetic nonbank offsets', 'CRNB', 'general', offset_id))])
            sale_journal_id, offset_journal_id = journals.ids
            vtype = root['mg.vessel.type'].create({'name': 'Synthetic General Cargo',
                'company_id': company_id, 'block_critical_maintenance': False})
            vessels = root['mg.vessel'].create([
                {'name': 'Synthetic claim race vessel ' + suffix, 'code': 'CR-' + suffix + token,
                 'company_id': company_id, 'vessel_type_id': vtype.id}
                for suffix in ('A', 'B')])
            vessel_id, other_vessel_id = vessels.ids
            ports = root['mg.location'].create([
                {'name': 'Synthetic claim race port ' + suffix, 'code': 'CR-' + suffix + token,
                 'kind': 'port', 'country_id': root.ref('base.tr').id, 'company_id': company_id}
                for suffix in ('LOAD', 'DISCH')])
            origin_id, destination_id = ports.ids
            op = environment(cr, maker)
            claims = [agreed(op) for _ in range(5)]
            pending_proposals = claim(op)
            pending_proposals.action_submit()
            pending_proposals.with_user(approver).action_approve()
            pending_proposals.action_prepare()
            pending_proposals.action_send_claim('Filed proposal race source')
            fin = environment(cr, finance)
            invoices = [invoice(fin) for _ in range(4)]
            claims[4].with_user(finance).action_recognize(invoices[3].id, 'Independent race clearing review')
            reconciled_line = clear(fin, invoices[3])
            anchor = op['mg.voyage'].create({'company_id': company_id, 'partner_id': partner_id,
                'currency_id': currency_id, 'vessel_id': vessel_id, 'origin_id': origin_id,
                'destination_id': destination_id, 'planned_start': fields.Datetime.now(),
                'planned_end': fields.Datetime.now() + timedelta(days=2), 'voyage_type': 'laden'})
            ids = {'claims': [rec.id for rec in claims], 'invoices': [rec.id for rec in invoices],
                'proposal': pending_proposals.id, 'anchor': anchor.id,
                'partial': (reconciled_line.matched_credit_ids | reconciled_line.matched_debit_ids).id}
            cr.commit()

        # First commercial history must prevent an old snapshot rebinding its voyage.
        with registry.cursor() as first, registry.cursor() as second:
            backends = pids(first, second)
            old = environment(second, maker)['mg.voyage'].browse(ids['anchor'])
            old.read(['vessel_id', 'mg_operations_revision'])
            claim(environment(first, maker), environment(first, maker)['mg.voyage'].browse(ids['anchor']))
            first.commit()
            loser = stale(second, lambda: old.write({'vessel_id': other_vessel_id}))
        with registry.cursor() as cr:
            fresh = environment(cr, maker)['mg.voyage'].browse(ids['anchor'])
            retry = denied(cr, lambda: fresh.write({'vessel_id': other_vessel_id}))
        result['races']['first_claim_anchor'] = {'passed': True, 'backend_pids': backends,
            'stale_result': loser, 'fresh_retry': retry}

        # Recognition wins: a stale child editor cannot alter reviewed maturity.
        with registry.cursor() as first, registry.cursor() as second:
            backends = pids(first, second)
            b = environment(second, finance)['account.move'].browse(ids['invoices'][0])
            b.read(['mg_claim_revision'])
            line = b.line_ids.filtered(lambda row: row.account_id.id == receivable_id)
            maturity = line.date_maturity + timedelta(days=1)
            environment(first, finance)['mg.maritime.claim'].browse(ids['claims'][0]).action_recognize(
                ids['invoices'][0], 'Independent review wins physical race')
            first.commit()
            loser = stale(second, lambda: line.write({'date_maturity': maturity}))
        with registry.cursor() as cr:
            move = environment(cr, finance)['account.move'].browse(ids['invoices'][0])
            line = move.line_ids.filtered(lambda row: row.account_id.id == receivable_id)
            retry = denied(cr, lambda: line.write({'date_maturity': maturity}))
        result['races']['recognition_before_child_edit'] = {'passed': True, 'backend_pids': backends,
            'stale_result': loser, 'fresh_retry': retry}

        # Child edit wins: a review with a stale cached line must retry the parent revision.
        with registry.cursor() as first, registry.cursor() as second:
            backends = pids(first, second)
            b = environment(second, finance)['mg.maritime.claim'].browse(ids['claims'][1])
            move = environment(second, finance)['account.move'].browse(ids['invoices'][1])
            move.read(['mg_claim_revision'])
            move.line_ids.read(['date_maturity', 'balance', 'account_id'])
            a = environment(first, finance)['account.move'].browse(ids['invoices'][1])
            line = a.line_ids.filtered(lambda row: row.account_id.id == receivable_id)
            changed_maturity = line.date_maturity + timedelta(days=1)
            line.write({'date_maturity': changed_maturity})
            first.commit()
            loser = stale(second, lambda: b.action_recognize(move.id, 'Stale source review'))
        with registry.cursor() as cr:
            fresh = environment(cr, finance)['mg.maritime.claim'].browse(ids['claims'][1])
            fresh.action_recognize(ids['invoices'][1], 'Fresh corrected source review')
            assert any(row['date_maturity'] == str(changed_maturity)
                for row in fresh.review_id.snapshot['lines'])
            cr.commit()
        result['races']['child_edit_before_recognition'] = {'passed': True, 'backend_pids': backends,
            'stale_result': loser, 'fresh_retry_reads_changed_maturity': True}

        # Two independently agreed claims cannot recognize the same whole invoice.
        with registry.cursor() as first, registry.cursor() as second:
            backends = pids(first, second)
            b = environment(second, finance)['mg.maritime.claim'].browse(ids['claims'][3])
            environment(second, finance)['account.move'].browse(ids['invoices'][2]).read(['mg_claim_revision'])
            environment(first, finance)['mg.maritime.claim'].browse(ids['claims'][2]).action_recognize(
                ids['invoices'][2], 'First whole invoice review')
            first.commit()
            loser = stale(second, lambda: b.action_recognize(ids['invoices'][2], 'Competing invoice review'))
        with registry.cursor() as cr:
            fresh = environment(cr, finance)['mg.maritime.claim'].browse(ids['claims'][3])
            retry = denied(cr, lambda: fresh.action_recognize(ids['invoices'][2], 'Fresh duplicate review'))
        result['races']['whole_invoice_deduplication'] = {'passed': True, 'backend_pids': backends,
            'stale_result': loser, 'fresh_retry': retry}

        # Accounting settlement publishes finality before a stale unreconciliation.
        with registry.cursor() as first, registry.cursor() as second:
            backends = pids(first, second)
            partial = environment(second, finance)['account.partial.reconcile'].browse(ids['partial'])
            partial.read(['amount'])
            (partial.debit_move_id | partial.credit_move_id).move_id.read(['mg_claim_revision'])
            environment(first, finance)['mg.maritime.claim'].browse(ids['claims'][4]).action_settle(
                'Actual native NONBANK reconciliation independently checked')
            first.commit()
            loser = stale(second, partial.unlink)
        with registry.cursor() as cr:
            fresh = environment(cr, finance)['account.partial.reconcile'].browse(ids['partial'])
            retry = denied(cr, fresh.unlink)
        result['races']['settlement_before_unreconciliation'] = {'passed': True, 'backend_pids': backends,
            'stale_result': loser, 'fresh_retry': retry, 'bank_execution_certified': False}

        # Agreement numbering is serialized on the original authorized claim.
        with registry.cursor() as first, registry.cursor() as second:
            backends = pids(first, second)
            b = environment(second, maker)['mg.maritime.claim'].browse(ids['proposal'])
            b.read(['approval_content_revision', 'stage'])
            environment(first, maker)['mg.maritime.claim'].browse(ids['proposal']).action_propose_agreement(
                200, 'First physical agreement proposal')
            first.commit()
            loser = stale(second, lambda: b.action_propose_agreement(190, 'Stale competing proposal'))
        with registry.cursor() as cr:
            fresh = environment(cr, maker)['mg.maritime.claim'].browse(ids['proposal'])
            fresh.action_propose_agreement(190, 'Fresh second agreement proposal')
            assert sorted(fresh.agreement_ids.mapped('version')) == [1, 2]
            cr.commit()
        result['races']['agreement_versions'] = {'passed': True, 'backend_pids': backends,
            'stale_result': loser, 'fresh_retry_versions': [1, 2]}
        assert len(result['races']) == 6
        result['passed'] = True
    except Exception as error:
        result['error'] = type(error).__name__ + ': ' + str(error)
        raise
    finally:
        if company_id:
            with registry.cursor() as cr:
                root = api.Environment(cr, SUPERUSER_ID, {'tracking_disable': True,
                    'no_reset_password': True, 'allowed_company_ids': [company_id]})
                assert root['account.payment'].search_count([('company_id', '=', company_id)]) == 0
                assert root['stock.move'].search_count([('company_id', '=', company_id)]) == 0
                for name in ('mg.maritime.claim', 'mg.vessel', 'mg.approval.policy'):
                    root[name].with_context(active_test=False).search(
                        [('company_id', '=', company_id)]).write({'active': False})
                root['res.users'].browse(users).write({'active': False})
                root['res.company'].browse(company_id).write({'active': False})
                cr.commit()
            result['cleanup'] = {'synthetic_company_and_users_archived': True,
                'no_account_payments_or_stock_moves': True, 'native_nonbank_ledger_history_preserved': True}
        result['custom_source_sha256'] = source_fingerprint(modules)
        if result['custom_source_sha256'] != source:
            result['passed'] = False
        result['completed_at_utc'] = datetime.now(timezone.utc).isoformat()
        output = ROOT / '.runtime/sp08-claim-concurrency.json'
        output.parent.mkdir(exist_ok=True)
        output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
