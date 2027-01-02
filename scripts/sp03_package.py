#!/usr/bin/env python3
"""Package SP03 sources from the actual maritime addon dependency closure."""
import argparse
import ast
from hashlib import sha256
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'dist/mg-mms19-sp03.zip')
    parser.add_argument('--evidence', action='store_true', help='Require final SP03 validation evidence')
    args = parser.parse_args()
    manifests = {p.parent.name: p for p in (ROOT / 'custom_addons').glob('*/__manifest__.py')}
    selected, visiting = set(), set()

    def visit(name):
        if name in visiting:
            raise ValueError('Circular addon dependency: ' + name)
        if name in selected:
            return
        if name not in manifests:
            if name.startswith('mg_'):
                raise ValueError('Missing custom dependency: ' + name)
            return
        visiting.add(name)
        for dep in ast.literal_eval(manifests[name].read_text()).get('depends', []):
            visit(dep)
        visiting.remove(name)
        selected.add(name)

    visit('mg_maritime_suite')
    if not {'mg_vessel_management', 'mg_maritime_suite', 'mg_maritime_security', 'mg_maritime_audit'} <= selected:
        raise SystemExit('The actual maritime suite must include SP03 security and audit before release.')
    if {'mg_land_transport', 'mg_container', 'mg_logistics_accounting', 'mg_logistics_suite'} & selected:
        raise SystemExit('Legacy land/container accounting must remain outside the maritime source package.')
    paths = []
    required = ('AGENTS.md', 'MG_MMS_README.md', 'BACKLOG.md', 'DECISIONS.md',
                'CHANGELOG.md', 'LICENSE', 'docs/INDEX.md', 'docs/00_ENVIRONMENT_ASSESSMENT.md', 'docs/sp03_design.md')
    for name in required:
        path = ROOT / name
        if not path.is_file():
            raise SystemExit('Missing release document: ' + name)
        paths.append(path)
    for number in range(1, 31):
        candidates = list((ROOT / 'docs').glob(f'{number:02}_*.md'))
        if len(candidates) != 1:
            raise SystemExit(f'Exactly one numbered document required: {number:02}')
        paths += candidates
    for module in selected:
        paths.extend(manifests[module].parent.rglob('*'))
    for folder in ('deployment', 'migration'):
        paths.extend((ROOT / folder).rglob('*'))
    for pattern in ('sp02*.md', 'sp03*.md', 'mms-*.mmd', '*sources.json', 'requirements.json', 'foundation_as_built.md'):
        paths.extend((ROOT / 'docs').glob(pattern))
    paths.extend((ROOT / 'docs/evidence').glob('sp03-*'))
    paths.extend((ROOT / 'docs/evidence').glob('sp02-*'))
    paths.extend((ROOT / 'docs/evidence').glob('mms-*'))
    for pattern in ('sp02_*', 'sp03_*', 'mms_*', 'runtime_*.py', 'runtime_*.sh', 'check_addons.py'):
        paths.extend((ROOT / 'scripts').glob(pattern))
    for name in ('README.md', 'requirements.txt', '.github/workflows/mg-mms.yml',
                 '.github/workflows/mg-mms-sp02.yml', '.github/workflows/mg-mms-sp03.yml'):
        paths.append(ROOT / name)
    entries = {}
    for path in sorted(set(paths)):
        if path.is_file() and '__pycache__' not in path.parts and path.suffix not in ('.pyc', '.pyo'):
            entries[str(path.relative_to(ROOT))] = path.read_bytes()
    if args.evidence:
        for name in ('sp03-environment.json', 'sp03-static.json', 'sp03-traceability.json',
                     'sp03-plan.json', 'sp03-validation.json', 'sp03-upgrade.log'):
            path = ROOT / '.runtime' / name
            if not path.is_file():
                raise SystemExit('Missing final SP03 evidence: ' + name)
            entries['verification/' + name] = path.read_bytes()
        result = json.loads((ROOT / '.runtime/sp03-validation.json').read_text())
        if result.get('mode') != 'all' or not {'install', 'upgrade'} <= result.keys():
            raise SystemExit('A complete clean-install and upgrade validation is required for a release package.')
        if not selected <= set(result['plan']['custom_modules']):
            raise SystemExit('The validation did not cover the actual packaged addon closure.')
        fingerprint = sha256()
        for module in sorted(result['plan']['custom_modules']):
            for source in sorted((ROOT / 'custom_addons' / module).rglob('*')):
                if source.is_file() and '__pycache__' not in source.parts and source.suffix not in ('.pyc', '.pyo'):
                    fingerprint.update(str(source.relative_to(ROOT)).encode() + b'\0' + source.read_bytes() + b'\0')
        if fingerprint.hexdigest() != result.get('custom_source_sha256'):
            raise SystemExit('Custom addon sources changed since the recorded SP03 validation; rerun validation.')
        for kind in ('install', 'upgrade'):
            if kind in result:
                outcome = result[kind]
                if outcome.get('failed') or outcome.get('errors') or not outcome.get('methods'):
                    raise SystemExit('Refusing to package an unsuccessful or empty test result.')
                logfile = Path(outcome['log'])
                if not logfile.is_file():
                    raise SystemExit('Missing actual run logfile: ' + str(logfile))
                entries['verification/sp03-' + kind + '.log'] = logfile.read_bytes()
        for name in ('sp03-ci-result.json', 'sp03-concurrency.json', 'sp03-preservation.json', 'sp03-mixed-result.json', 'sp03-mixed-final.log'):
            path = ROOT / '.runtime' / name
            if path.is_file():
                entries['verification/' + name] = path.read_bytes()
    entries['PACKAGE_SCOPE.json'] = (json.dumps({
        'product': 'MG-MMS 19', 'delivery': 'MG-SP03 cumulative source release',
        'custom_modules': sorted(selected),
        'contents': 'Native addon sources and review evidence; install into existing Odoo19.',
        'excluded': ['Enterprise proprietary source', 'production data', 'credentials',
                     'database/filestore backups', 'virtualenv', 'legacy land profile'],
        'acceptance_boundary': 'Common-code tests do not establish Enterprise/Odoo.sh or owner acceptance.',
    }, indent=2) + '\n').encode()
    hashes = {name: sha256(data).hexdigest() for name, data in entries.items()}
    entries['SHA256SUMS.json'] = (json.dumps(hashes, indent=2) + '\n').encode()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.output, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    with zipfile.ZipFile(args.output) as archive:
        assert archive.testzip() is None
        assert all(sha256(archive.read(name)).hexdigest() == digest for name, digest in hashes.items())
    digest = sha256(args.output.read_bytes()).hexdigest()
    args.output.with_suffix('.zip.sha256').write_text(f'{digest}  {args.output.name}\n')
    print(json.dumps({'archive': str(args.output), 'custom_modules': sorted(selected),
                      'files': len(entries), 'bytes': args.output.stat().st_size,
                      'sha256': digest}, indent=2))


if __name__ == '__main__':
    main()
