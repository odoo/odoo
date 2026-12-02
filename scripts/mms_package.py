#!/usr/bin/env python3
"""Create a source-only MG-MMS package from the actual maritime dependency closure."""
import argparse
import ast
from hashlib import sha256
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'dist/mg-mms19-sp00-sp01.zip')
    parser.add_argument('--evidence', action='store_true', help='Include only final allowlisted local verification evidence')
    args = parser.parse_args()
    custom = {p.parent.name: p for p in (ROOT / 'custom_addons').glob('*/__manifest__.py')}
    selected, visiting = set(), set()

    def visit(module):
        if module in visiting:
            raise ValueError('Circular addon dependency at ' + module)
        if module.startswith('mg_') and module not in custom:
            raise ValueError('Missing custom dependency: ' + module)
        if module in selected or module not in custom:
            return
        visiting.add(module)
        for dependency in ast.literal_eval(custom[module].read_text()).get('depends', []):
            visit(dependency)
        visiting.remove(module)
        selected.add(module)

    if 'mg_maritime_suite' not in custom:
        raise SystemExit('The real mg_maritime_suite manifest must exist before packaging')
    visit('mg_maritime_suite')
    entries = {}
    mandatory = [ROOT / name for name in ('AGENTS.md', 'MG_MMS_README.md', 'BACKLOG.md',
                 'DECISIONS.md', 'CHANGELOG.md', 'LICENSE', 'docs/INDEX.md')]
    for number in range(1, 31):
        candidates = list((ROOT / 'docs').glob(f'{number:02d}_*.md'))
        if len(candidates) != 1:
            raise SystemExit(f'Exactly one substantive numbered document is required for {number:02d}')
        mandatory.extend(candidates)
    missing = [str(path.relative_to(ROOT)) for path in mandatory if not path.is_file()]
    if missing:
        raise SystemExit('Missing mandatory release files: ' + ', '.join(missing))
    paths = mandatory[:]
    if args.evidence:
        for name in ('mms-environment.json', 'mms-static.json', 'mms-validation.json',
                     'mms-backup-restore.json', 'mms-preservation.json', 'mms-traceability.json',
                     'mms-legacy-final64.log', 'mms-install.log', 'mms-upgrade.log'):
            evidence_path = ROOT / '.runtime' / name
            if not evidence_path.is_file():
                raise SystemExit('Missing final verification evidence: ' + name)
            entries['verification/' + name] = evidence_path.read_bytes()
        # Only screenshot files explicitly exported to the dedicated evidence directory.
        for image in (ROOT / 'docs/evidence').glob('mms-*'):
            if image.suffix in ('.png', '.json'):
                paths.append(image)

    for module in sorted(selected):
        paths.extend(custom[module].parent.rglob('*'))
    for folder in ('deployment', 'migration'):
        paths.extend((ROOT / folder).rglob('*'))
    paths.extend((ROOT / 'docs').glob('[0-9][0-9]_*.md'))
    paths.extend((ROOT / 'docs').glob('*sources.json'))
    paths.extend((ROOT / 'docs').glob('mms-*.mmd'))
    for name in ('requirements.json', 'foundation_as_built.md'):
        paths.append(ROOT / 'docs' / name)
    paths.extend((ROOT / 'scripts').glob('mms_*'))
    for name in ('runtime_setup.py', 'runtime_odoo.sh', 'runtime_postgres.sh', 'check_addons.py'):
        paths.append(ROOT / 'scripts' / name)
    for name in ('AGENTS.md', 'README.md', 'MG_MMS_README.md', 'BACKLOG.md',
                 'DECISIONS.md', 'CHANGELOG.md', 'LICENSE', 'requirements.txt', '.github/workflows/mg-mms.yml'):
        paths.append(ROOT / name)
    for path in sorted(set(paths)):
        if path.is_file() and '__pycache__' not in path.parts and path.suffix not in ('.pyc', '.pyo'):
            entries[str(path.relative_to(ROOT))] = path.read_bytes()
    entries['PACKAGE_SCOPE.json'] = (json.dumps({
        'product': 'MG-MMS 19', 'phases': ['MG-SP00', 'MG-SP01'],
        'custom_modules': sorted(selected),
        'contents': 'Addon sources and documentation; install into an existing Odoo19 checkout.',
        'omitted': ['Odoo runtime', 'Enterprise proprietary source', 'virtualenv',
                    'database', 'filestore', 'credentials', 'historical land application'],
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
    print(json.dumps({'archive': str(args.output), 'modules': sorted(selected),
                      'files': len(entries), 'bytes': args.output.stat().st_size,
                      'sha256': digest}, indent=2))


if __name__ == '__main__':
    main()
