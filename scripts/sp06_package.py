#!/usr/bin/env python3
"""Package the actual SP06 maritime addon closure and allowlisted release evidence.

The archive contains installable native addons, implementation documentation and
review evidence. It does not contain an Odoo runtime, database or credentials.
Use --evidence only after actual clean-install, upgrade, regression, preservation,
concurrency and browser evidence has been recorded for the final addon bytes.
"""
import argparse
import ast
from hashlib import sha256
import json
from pathlib import Path
import posixpath
import re
from urllib.parse import unquote, urlsplit
import zipfile

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED_PARTS = {'.git', '.venv', '.runtime', '__pycache__', 'node_modules'}
EXCLUDED_NAMES = {'.env', '.pgpass', 'odoo.conf'}
EVIDENCE_FILES = (
    'sp06-environment.json', 'sp06-static.json', 'sp06-traceability.json',
    'sp06-plan.json', 'sp06-validation.json', 'sp06-concurrency.json',
    'sp06-preservation.json', 'sp06-mixed-result.json', 'sp06-ui.json',
)
OPTIONAL_EVIDENCE_FILES = ('sp06-ci-result.json', 'sp06-mixed-final.log')


def source_fingerprint(modules):
    digest = sha256()
    for module in sorted(modules):
        for path in sorted((ROOT / 'custom_addons' / module).rglob('*')):
            if packageable(path):
                digest.update(str(path.relative_to(ROOT)).encode() + b'\0' + path.read_bytes() + b'\0')
    return digest.hexdigest()


def packageable(path):
    return (path.is_file() and not path.is_symlink()
            and not EXCLUDED_PARTS.intersection(path.relative_to(ROOT).parts)
            and path.name not in EXCLUDED_NAMES and path.suffix not in ('.pyc', '.pyo'))


def validate_index(entries):
    """The shipped documentation index must resolve within the shipped archive."""
    for link in re.findall(r'\[[^\]]*\]\(([^)]+)\)', entries['docs/INDEX.md'].decode()):
        target = urlsplit(link.strip('<>'))
        if target.scheme or target.netloc or not target.path:
            continue
        resolved = posixpath.normpath(posixpath.join('docs', unquote(target.path)))
        if resolved not in entries and not any(name.startswith(resolved.rstrip('/') + '/') for name in entries):
            raise SystemExit('The packaged documentation index has a missing local target: ' + resolved)


def mixed_addon_closure():
    """Derive regression coverage from both real suite manifests."""
    manifests = {path.parent.name: ast.literal_eval(path.read_text())
                 for path in (ROOT / 'custom_addons').glob('*/__manifest__.py')}
    selected, visiting = set(), set()

    def visit(name):
        if name in visiting:
            raise SystemExit('Circular mixed-regression dependency: ' + name)
        if name in selected:
            return
        if name not in manifests:
            if name.startswith('mg_'):
                raise SystemExit('Missing mixed-regression dependency: ' + name)
            return
        visiting.add(name)
        for dependency in manifests[name].get('depends', []):
            visit(dependency)
        visiting.remove(name)
        selected.add(name)

    visit('mg_maritime_suite')
    visit('mg_logistics_suite')
    return selected


def check_evidence(entries, selected):
    for name in EVIDENCE_FILES:
        path = ROOT / '.runtime' / name
        if not path.is_file():
            raise SystemExit('Missing final SP06 release evidence: ' + name)
        entries['verification/' + name] = path.read_bytes()
    result = json.loads(entries['verification/sp06-validation.json'])
    if result.get('mode') != 'all' or not {'install', 'upgrade'} <= result.keys():
        raise SystemExit('A complete clean-install and upgrade validation is required for a release package.')
    covered = result.get('plan', {}).get('custom_modules', [])
    if not selected <= set(covered):
        raise SystemExit('Validation did not cover the packaged addon closure.')
    if source_fingerprint(covered) != result.get('custom_source_sha256'):
        raise SystemExit('Addon sources changed since recorded SP06 validation; rerun validation.')
    plan = json.loads(entries['verification/sp06-plan.json'])
    if plan != result.get('plan'):
        raise SystemExit('The final validation and dependency plan differ.')
    for kind in ('install', 'upgrade'):
        outcome = result[kind]
        if outcome.get('failed') or outcome.get('errors') or not outcome.get('methods'):
            raise SystemExit('Refusing to package an unsuccessful or empty Odoo test result.')
        logfile = Path(outcome['log'])
        if not logfile.is_file():
            raise SystemExit('Missing actual Odoo run logfile: ' + str(logfile))
        text = logfile.read_text()
        totals = re.findall(r'(\d+) failed, (\d+) error\(s\) of (\d+) tests', text)
        if not totals or tuple(map(int, totals[-1])) != (0, 0, outcome['methods']):
            raise SystemExit('The actual Odoo logfile does not match the recorded result: ' + kind)
        entries['verification/sp06-' + kind + '.log'] = logfile.read_bytes()
    for name in ('sp06-concurrency.json', 'sp06-preservation.json', 'sp06-ui.json'):
        proof = json.loads(entries['verification/' + name])
        if proof.get('passed') is not True:
            raise SystemExit('Unsuccessful required release evidence: ' + name)
        modules_key = 'target_custom_modules' if name == 'sp06-preservation.json' else 'custom_modules'
        hash_key = 'target_custom_source_sha256' if name == 'sp06-preservation.json' else 'custom_source_sha256'
        if (set(proof.get(modules_key, [])) != set(selected)
                or proof.get(hash_key) != source_fingerprint(selected)):
            raise SystemExit('Release proof does not cover the final addon sources: ' + name)
    mixed = json.loads(entries['verification/sp06-mixed-result.json'])
    if (mixed.get('failed') != 0 or mixed.get('errors') != 0
            or type(mixed.get('methods')) is not int or mixed['methods'] <= 0):
        raise SystemExit('A nonempty successful mixed legacy regression is required.')
    expected_modules = mixed_addon_closure()
    recorded_modules = mixed.get('custom_modules', [])
    if (not isinstance(recorded_modules, list)
            or len(recorded_modules) != len(expected_modules)
            or set(recorded_modules) != expected_modules):
        raise SystemExit('Mixed regression must cover both actual suite dependency closures.')
    expected_tests = {name for name in expected_modules
                      if list((ROOT / 'custom_addons' / name / 'tests').glob('test_*.py'))}
    recorded_tests = mixed.get('test_modules', [])
    if (not expected_tests or not isinstance(recorded_tests, list)
            or len(recorded_tests) != len(expected_tests)
            or set(recorded_tests) != expected_tests):
        raise SystemExit('Mixed regression must include every test-bearing module in both suites.')
    if source_fingerprint(expected_modules) != mixed.get('custom_source_sha256'):
        raise SystemExit('Addon sources changed since mixed regression; rerun the mixed validation.')
    mixed_log = ROOT / '.runtime/sp06-mixed-final.log'
    recorded_log = Path(mixed.get('log', ''))
    if not recorded_log.is_absolute():
        recorded_log = ROOT / '.runtime' / recorded_log
    if recorded_log.resolve() != mixed_log.resolve() or not mixed_log.is_file():
        raise SystemExit('Mixed regression must reference its actual allowlisted final logfile.')
    mixed_text = mixed_log.read_text()
    mixed_totals = re.findall(r'(\d+) failed, (\d+) error\(s\) of (\d+) tests', mixed_text)
    if not mixed_totals or tuple(map(int, mixed_totals[-1])) != (0, 0, mixed['methods']):
        raise SystemExit('The actual mixed-regression logfile does not match its recorded result.')
    missing_tests = [name for name in sorted(expected_tests) if not re.search(
        r'odoo\.tests\.stats: ' + re.escape(name) + r': [1-9]\d* tests', mixed_text)]
    if missing_tests:
        raise SystemExit('Mixed-regression test modules did not execute: ' + ', '.join(missing_tests))
    entries['verification/sp06-mixed-final.log'] = mixed_log.read_bytes()
    for name in OPTIONAL_EVIDENCE_FILES:
        path = ROOT / '.runtime' / name
        if path.is_file():
            entries['verification/' + name] = path.read_bytes()
    return {'custom_source_sha256': result['custom_source_sha256'],
        'install_methods': result['install']['methods'], 'upgrade_methods': result['upgrade']['methods'],
        'mixed_regression_methods': mixed['methods']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'dist/mg-mms19-sp06.zip')
    parser.add_argument('--evidence', action='store_true', help='Require all final SP06 release evidence')
    args = parser.parse_args()
    manifests = {p.parent.name: p for p in (ROOT / 'custom_addons').glob('*/__manifest__.py')}
    selected, visiting = set(), set()

    def visit(name):
        if name in visiting:
            raise SystemExit('Circular addon dependency: ' + name)
        if name in selected:
            return
        if name not in manifests:
            if name.startswith('mg_'):
                raise SystemExit('Missing custom dependency: ' + name)
            return
        visiting.add(name)
        for dependency in ast.literal_eval(manifests[name].read_text()).get('depends', []):
            visit(dependency)
        visiting.remove(name)
        selected.add(name)

    visit('mg_maritime_suite')
    required_modules = {'mg_chartering', 'mg_voyage_estimation', 'mg_vessel_management',
        'mg_maritime_suite', 'mg_maritime_security', 'mg_maritime_audit', 'mg_voyage_control', 'mg_general_cargo'}
    if len(selected) != 16 or not required_modules <= selected:
        raise SystemExit('Release must contain the documented 16-addon SP06 maritime closure.')
    if {'mg_land_transport', 'mg_container', 'mg_logistics_accounting', 'mg_logistics_suite'} & selected:
        raise SystemExit('Legacy land/container accounting must remain outside the maritime package.')
    paths = []
    required = ('AGENTS.md', 'README.md', 'MG_MMS_README.md', 'BACKLOG.md', 'DECISIONS.md',
        'CHANGELOG.md', 'LICENSE', 'requirements.txt', 'docs/INDEX.md',
        'docs/00_ENVIRONMENT_ASSESSMENT.md', 'docs/sp06_design.md',
        '.github/workflows/mg-mms.yml', '.github/workflows/mg-mms-sp02.yml',
        '.github/workflows/mg-mms-sp03.yml', '.github/workflows/mg-mms-sp04.yml', '.github/workflows/mg-mms-sp05.yml',
        '.github/workflows/mg-mms-sp06.yml')
    for name in required:
        path = ROOT / name
        if not packageable(path):
            raise SystemExit('Missing release document or workflow: ' + name)
        paths.append(path)
    for number in range(1, 31):
        candidates = list((ROOT / 'docs').glob(f'{number:02}_*.md'))
        if len(candidates) != 1:
            raise SystemExit(f'Exactly one numbered document required: {number:02}')
        paths.extend(candidates)
    for module in selected:
        paths.extend(manifests[module].parent.rglob('*'))
    for folder in ('deployment', 'migration'):
        paths.extend((ROOT / folder).rglob('*'))
    for pattern in ('sp02*.md', 'sp03*.md', 'sp04*.md', 'sp05*.md', 'sp06*.md', 'mms-*.mmd', '*sources.json',
                    'requirements.json', 'foundation_as_built.md'):
        paths.extend((ROOT / 'docs').glob(pattern))
    for prefix in ('sp06-', 'sp05-', 'sp04-', 'sp03-', 'sp02-', 'mms-'):
        paths.extend((ROOT / 'docs/evidence').glob(prefix + '*'))
    for pattern in ('sp02_*', 'sp03_*', 'sp04_*', 'sp05_*', 'sp06_*', 'mms_*', 'runtime_*.py', 'runtime_*.sh', 'check_addons.py'):
        paths.extend((ROOT / 'scripts').glob(pattern))
    entries = {str(path.relative_to(ROOT)): path.read_bytes()
               for path in sorted(set(paths)) if packageable(path)}
    outcomes = check_evidence(entries, selected) if args.evidence else None
    validate_index(entries)
    entries['PACKAGE_SCOPE.json'] = (json.dumps({
        'product': 'MG-MMS 19', 'delivery': 'MG-SP06 cumulative source release',
        'custom_modules': sorted(selected), 'packaged_addon_source_sha256': source_fingerprint(selected),
        'evidence_required_and_checked': args.evidence, 'actual_test_outcomes': outcomes,
        'contents': 'Native addon sources and review evidence; install into an existing Odoo19 runtime.',
        'excluded': ['Enterprise proprietary source', 'production data', 'credentials',
            'database/filestore backups', 'virtualenv', 'legacy land profile'],
        'acceptance_boundary': 'Community common-code tests do not establish Enterprise/Odoo.sh or owner acceptance.',
    }, indent=2) + '\n').encode()
    rows = [{'path': name, 'type': 'blob', 'mode': ('100755' if name.startswith('scripts/') and name.endswith(('.py', '.sh')) else '100644'), 'bytes': len(data),
             'sha256': sha256(data).hexdigest()} for name, data in sorted(entries.items())]
    tree_json = json.dumps(rows, sort_keys=True, separators=(',', ':')).encode()
    entries['SOURCE_TREE.json'] = (json.dumps({'format': 'MG-MMS content tree v1',
        'scope': 'All archive payload entries except this tree and SHA256SUMS.json; not a Git tree SHA.',
        'tree_sha256': sha256(tree_json).hexdigest(), 'entries': rows}, indent=2) + '\n').encode()
    hashes = {name: sha256(data).hexdigest() for name, data in sorted(entries.items())}
    entries['SHA256SUMS.json'] = (json.dumps(hashes, indent=2) + '\n').encode()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.output, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(entries.items()):
            info = zipfile.ZipInfo(name, date_time=(2026, 12, 11, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o755 if name.startswith('scripts/') and name.endswith(('.py', '.sh')) else 0o644) << 16
            archive.writestr(info, data)
    with zipfile.ZipFile(args.output) as archive:
        if archive.testzip() is not None or set(archive.namelist()) != set(entries):
            raise SystemExit('Archive integrity or entry verification failed.')
        stored_hashes = json.loads(archive.read('SHA256SUMS.json'))
        if stored_hashes != hashes or any(sha256(archive.read(name)).hexdigest() != value for name, value in hashes.items()):
            raise SystemExit('Archive SHA256 entry verification failed.')
        tree = json.loads(archive.read('SOURCE_TREE.json'))
        if sha256(json.dumps(tree['entries'], sort_keys=True, separators=(',', ':')).encode()).hexdigest() != tree['tree_sha256']:
            raise SystemExit('Archive content-tree checksum failed.')
        for row in tree['entries']:
            if len(archive.read(row['path'])) != row['bytes'] or sha256(archive.read(row['path'])).hexdigest() != row['sha256']:
                raise SystemExit('Archive content-tree entry failed: ' + row['path'])
    digest = sha256(args.output.read_bytes()).hexdigest()
    args.output.with_suffix('.zip.sha256').write_text(f'{digest}  {args.output.name}\n')
    print(json.dumps({'archive': str(args.output), 'custom_modules': sorted(selected),
        'files': len(entries), 'bytes': args.output.stat().st_size, 'sha256': digest,
        'content_tree_sha256': sha256(tree_json).hexdigest(), 'evidence_checked': args.evidence}, indent=2))


if __name__ == '__main__':
    main()
