#!/usr/bin/env python3
"""Inspect the MG-MMS checkout without exposing credentials or business records."""
from __future__ import annotations

import argparse
import ast
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit, urlunsplit


ROOT = Path(__file__).resolve().parents[1]
ENTERPRISE_MODULES = ('web_enterprise', 'account_asset', 'documents', 'sign', 'hr_payroll')
PRESERVED_MODELS = ('mg.vessel', 'mg.voyage', 'mg.shipment', 'mg.location',
                    'mg.company.mixin', 'mg.approval.mixin', 'mg.audit.event')


def git(*args):
    try:
        return subprocess.check_output(['git', *args], cwd=ROOT, text=True,
                                       stderr=subprocess.DEVNULL).strip()
    except subprocess.CalledProcessError:
        return None


def safe_remote(value):
    if not value:
        return None
    if '://' in value:
        parsed = urlsplit(value)
        return urlunsplit((parsed.scheme, parsed.hostname or '', parsed.path, '', ''))
    # Do not expose SSH usernames or arbitrary local paths.
    if ':' in value and '@' in value.split(':', 1)[0]:
        host, path = value.split(':', 1)
        return host.rsplit('@', 1)[-1] + ':' + path
    return '[local remote omitted]'


def literal_assignments(node):
    values = {}
    for statement in node.body:
        if isinstance(statement, ast.Assign):
            for target in statement.targets:
                if isinstance(target, ast.Name):
                    try:
                        values[target.id] = ast.literal_eval(statement.value)
                    except (ValueError, TypeError, SyntaxError):
                        pass
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / '.runtime/mms-environment.json')
    parser.add_argument('--enterprise-addons', type=Path,
                        help='Optional separately licensed checkout, inspected for manifests only')
    args = parser.parse_args()
    release = literal_assignments(ast.parse((ROOT / 'odoo/release.py').read_text()))
    # version_info uses module constants, so inspect its first two integer elements.
    for node in ast.walk(ast.parse((ROOT / 'odoo/release.py').read_text())):
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'version_info' for t in node.targets):
            version = '.'.join(str(ast.literal_eval(v)) for v in node.value.elts[:2])
            break
    else:
        version = None
    addon_roots = [ROOT / 'addons', ROOT / 'custom_addons']
    if args.enterprise_addons:
        addon_roots.append(args.enterprise_addons.resolve())
    manifest_paths = {p.parent.name: p for directory in addon_roots if directory.is_dir()
                      for p in directory.glob('*/__manifest__.py')}
    custom = {}
    defined = set()
    for path in sorted((ROOT / 'custom_addons').glob('*/__manifest__.py')):
        manifest = ast.literal_eval(path.read_text())
        custom[path.parent.name] = {'version': manifest.get('version'),
                                    'depends': manifest.get('depends', []),
                                    'installable': manifest.get('installable', True)}
        for source in path.parent.rglob('*.py'):
            for node in ast.walk(ast.parse(source.read_text())):
                if isinstance(node, ast.ClassDef):
                    name = literal_assignments(node).get('_name')
                    if isinstance(name, str):
                        defined.add(name)
    present = {name: name in manifest_paths for name in ENTERPRISE_MODULES}
    report = {
        'assessed_at_utc': datetime.now(timezone.utc).isoformat(),
        'scope': 'MG-SP00 repository and development capability assessment; no production records read',
        'git': {'branch': git('branch', '--show-current'), 'base_commit': git('rev-parse', 'HEAD'),
                'origin': safe_remote(git('remote', 'get-url', 'origin')),
                'tracked_changes_present': bool(git('diff', '--name-only'))},
        'odoo': {'series': version, 'target_series': '19.0', 'series_matches': version == '19.0',
                 'python': '.'.join(map(str, sys.version_info[:3])),
                 'edition_evidence': 'Enterprise source detected' if present['web_enterprise'] else 'Community source only',
                 'enterprise_modules': present},
        'custom_addons': custom,
        'preserved_model_definitions': {name: name in defined for name in PRESERVED_MODELS},
        'standard_application_manifests': {name: name in manifest_paths for name in
            ('crm', 'sale', 'purchase', 'stock', 'account', 'analytic', 'maintenance', 'hr', 'project')},
        'blocked_acceptance': ([] if present['web_enterprise'] else [
            'Odoo 19 Enterprise installation and optional Assets/Documents/Sign/Payroll integration require licensed source',
            'Odoo.sh build, staging UAT and production acceptance require project access and separate release approval']),
        'safety': 'No environment values, remote userinfo, API keys, DB credentials or business rows are included.',
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'report': str(args.output), 'odoo_series': version,
                      'enterprise_present': present['web_enterprise'], 'custom_addons': len(custom),
                      'branch': report['git']['branch']}, indent=2))
    return 0 if report['odoo']['series_matches'] and all(report['preserved_model_definitions'].values()) else 1


if __name__ == '__main__':
    sys.exit(main())
