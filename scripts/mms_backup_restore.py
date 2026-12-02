#!/usr/bin/env python3
"""Rehearse DB + filestore restore using owned disposable Odoo base fixtures.

This is a local infrastructure test, not a production recovery certification.
It uses the existing isolated PostgreSQL16 development container and records
evidence without reading any pre-existing business database.
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import uuid


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path, default=ROOT / '.runtime/mms-backup-restore.json')
    args = parser.parse_args()
    token = uuid.uuid4().hex[:12]
    source = 'mg_mms_backup_test_' + token
    restored = 'mg_mms_restore_test_' + token
    work = ROOT / '.runtime' / ('mms-backup-' + token)
    work.mkdir(parents=True)
    names = (source, restored)
    envvars = os.environ.copy()
    envvars['MG_DB_NAME'] = source
    user = os.environ.get('MG_DB_USER', 'mg_test')
    container = os.environ.get('MG_PG_CONTAINER', 'mg-logistics-postgres')
    docker = ['docker', '--host=unix:///run/codex-docker/docker.sock']
    # Use the documented managed daemon, not an inherited context's remote host.
    for key in ('DOCKER_HOST', 'DOCKER_CONTEXT', 'DOCKER_TLS', 'DOCKER_TLS_VERIFY', 'DOCKER_CERT_PATH'):
        envvars.pop(key, None)
    result = {'started_at_utc': datetime.now(timezone.utc).isoformat(),
              'scope': 'Owned local Odoo19 base DB + attachment filestore only',
              'source_database': source, 'restored_database': restored,
              'passed': False, 'production_accessed': False}
    sys.path.insert(0, str(ROOT))
    import odoo.init  # noqa: F401
    from odoo import api, SUPERUSER_ID
    from odoo.modules.registry import Registry
    from odoo.tools import config
    import psycopg2
    from psycopg2 import sql

    database_args = {'host': os.environ.get('MG_DB_HOST', '127.0.0.1'),
                     'port': os.environ.get('MG_DB_PORT', '55432'), 'user': user,
                     'dbname': 'postgres', 'connect_timeout': 5}
    # Passwords may be supplied through the normal libpq environment; never log them.
    config.parse_config([
        '--addons-path', f'{ROOT / "addons"},{ROOT / "custom_addons"}',
        '--data-dir', str(ROOT / '.runtime/odoo'),
        '--db_host', database_args['host'], '--db_port', str(database_args['port']),
        '--db_user', user, '--database', source, '--no-http',
    ])
    filestore_root = ROOT / '.runtime/odoo/filestore'

    def restore_assertion(database, attachment_id, expected):
        registry = Registry(database)
        with registry.cursor() as cursor:
            env = api.Environment(cursor, SUPERUSER_ID, {})
            attachment = env['ir.attachment'].browse(attachment_id)
            payload = base64.b64decode(attachment.datas)
            if payload != expected:
                raise AssertionError('Restored attachment bytes differ from committed source')
            return {'attachment_id': attachment_id,
                    'sha256': sha256(payload).hexdigest(),
                    'filestore_object_present': bool(attachment.store_fname),
                    'company_rows': env['res.company'].search_count([]),
                    'user_rows': env['res.users'].with_context(active_test=False).search_count([])}

    try:
        subprocess.run(['bash', str(ROOT / 'scripts/runtime_odoo.sh'), '-i', 'base',
            '--without-demo=True', '--stop-after-init', '--no-http', '--http-port=18179',
            '--logfile', str(work / 'base-init.log')], env=envvars, check=True,
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        registry = Registry(source)
        payload = ('MG-MMS RESTORE FIXTURE ' + token).encode()
        with registry.cursor() as cursor:
            env = api.Environment(cursor, SUPERUSER_ID, {})
            attachment = env['ir.attachment'].create({
                'name': 'MG-MMS backup exercise fixture', 'type': 'binary',
                'datas': base64.b64encode(payload), 'res_model': 'res.company',
                'res_id': env.company.id, 'mimetype': 'text/plain'})
            attachment_id = attachment.id
            cursor.commit()
        before = restore_assertion(source, attachment_id, payload)
        dump = work / 'database.dump'
        with dump.open('wb') as output:
            subprocess.run(docker + ['exec', container, 'pg_dump', '-U', user,
                           '--format=custom', '--no-owner', '--no-acl', source],
                           env=envvars, stdout=output, stderr=subprocess.PIPE, check=True)
        store = work / 'filestore.tar.gz'
        with tarfile.open(store, 'w:gz') as archive:
            archive.add(filestore_root / source, arcname='filestore')
        administration = psycopg2.connect(**database_args)
        try:
            administration.autocommit = True
            with administration.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE DATABASE {} OWNER {}').format(
                    sql.Identifier(restored), sql.Identifier(user)))
        finally:
            administration.close()
        with dump.open('rb') as input_data:
            subprocess.run(docker + ['exec', '-i', container, 'pg_restore', '-U', user,
                           '--no-owner', '--no-acl', '--exit-on-error', '-d', restored],
                           env=envvars, stdin=input_data, stdout=subprocess.DEVNULL,
                           stderr=subprocess.PIPE, check=True)
        # This archive is generated by this process. Extract with data-only rules.
        extraction = work / 'restore-store'
        extraction.mkdir()
        with tarfile.open(store, 'r:gz') as archive:
            archive.extractall(extraction, filter='data')
        shutil.copytree(extraction / 'filestore', filestore_root / restored)
        after = restore_assertion(restored, attachment_id, payload)
        if before != after:
            raise AssertionError('Restored baseline model counts differ from source')
        result.update(passed=True, source_evidence=before, restored_evidence=after,
                      dump_sha256=sha256(dump.read_bytes()).hexdigest(),
                      filestore_archive_sha256=sha256(store.read_bytes()).hexdigest())
    except Exception as exc:
        # CalledProcessError args are built above without credentials; no stderr dump.
        result['error'] = type(exc).__name__ + ': ' + str(exc)
    finally:
        cleanup = []
        for database in names:
            try:
                administration = psycopg2.connect(**database_args)
                administration.autocommit = True
                with administration.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP DATABASE IF EXISTS {} WITH (FORCE)').format(sql.Identifier(database)))
                administration.close()
                shutil.rmtree(filestore_root / database, ignore_errors=True)
                cleanup.append(database)
            except Exception as exc:
                result['cleanup_error'] = type(exc).__name__
                result['passed'] = False
        result['owned_databases_removed'] = cleanup
        result['completed_at_utc'] = datetime.now(timezone.utc).isoformat()
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(result, indent=2) + '\n')
        print(json.dumps(result, indent=2))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
