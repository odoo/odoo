#!/usr/bin/env python3
"""Package the actual19-addon maritime closure and source-bound SP08 evidence.

The deterministic archive excludes vendor/Enterprise runtimes, databases,
credentials and private fixtures. --evidence requires complete local native
gates on the current addon bytes; it does not claim Enterprise/Odoo.sh or UAT.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import subprocess
import zipfile

from sp06_package import mixed_addon_closure, source_fingerprint
from sp06_preservation import closure

ROOT = Path(__file__).resolve().parents[1]
PROOFS = {
    'sp08-maritime-validation.json': ROOT / '.runtime/sp08-maritime-validation.json',
    'sp08-mixed-validation.json': ROOT / '.runtime/sp08-mixed-validation.json',
    'sp08-concurrency.json': ROOT / '.runtime/sp08-concurrency.json',
    'sp08-preservation.json': ROOT / '.runtime/sp08-preservation.json',
    'sp08-ui.json': ROOT / '.runtime/sp08-ui/results.json',
    'sp08-static.json': ROOT / '.runtime/sp08-static.json',
    'sp08-traceability.json': ROOT / '.runtime/sp08-traceability.json',
    'sp08-environment.json': ROOT / '.runtime/sp08-environment.json',
}


def evidence(modules):
    expected = source_fingerprint(modules)
    values = {name: json.loads(path.read_text()) for name, path in PROOFS.items()}
    for name in ('sp08-maritime-validation.json', 'sp08-concurrency.json', 'sp08-ui.json'):
        proof = values[name]
        if not proof.get('passed') or proof.get('custom_source_sha256') != expected or proof.get('custom_source_sha256_before') != expected:
            raise RuntimeError('Missing, failed or obsolete native evidence: ' + name)
    preserve = values['sp08-preservation.json']
    race = values['sp08-concurrency.json']
    if not all(race.get(key, {}).get('passed') for key in
               ('calculation', 'submission', 'revision', 'first_voyage_anchor', 'first_port_anchor')):
        raise RuntimeError('All five physical concurrency cases must pass.')
    if not preserve.get('passed') or preserve.get('target_custom_source_sha256') != expected:
        raise RuntimeError('Released-source preservation does not bind current addon bytes.')
    mixed = values['sp08-mixed-validation.json']
    if not mixed.get('passed') or mixed.get('custom_source_sha256') != source_fingerprint(sorted(mixed_addon_closure())):
        raise RuntimeError('Native mixed-suite regression is missing or obsolete.')
    for name in ('sp08-maritime-validation.json', 'sp08-mixed-validation.json'):
        for mode in ('install', 'upgrade'):
            run = values[name].get('runs', {}).get(mode, {})
            if run.get('failed') != 0 or run.get('errors') != 0 or not run.get('methods') or run.get('missing_test_modules'):
                raise RuntimeError('A native clean/upgrade gate did not complete: ' + name + '/' + mode)
    ui = values['sp08-ui.json']
    if len(ui.get('scenarios', [])) != 4 or ui.get('page_errors') or not ui.get('cleanup', {}).get('no_financial_or_stock_transactions'):
        raise RuntimeError('The actual bilingual browser gate and cleanup are incomplete.')
    if values['sp08-static.json'].get('errors') or values['sp08-traceability.json'].get('errors'):
        raise RuntimeError('Static or native translation/traceability checks failed.')
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', action='store_true')
    parser.add_argument('--output', type=Path, default=ROOT / 'dist/mg-mms19-sp08.zip')
    args = parser.parse_args()
    modules = sorted(closure(ROOT / 'custom_addons'))
    if len(modules) != 19 or not {'mg_laytime_claims', 'mg_maritime_documents'} <= set(modules):
        raise RuntimeError('The package must contain the actual19-addon SP08 maritime closure.')
    proofs = evidence(modules) if args.evidence else {}
    files = {}
    def include(path, name=None):
        if path.is_symlink() or not path.is_file() or '__pycache__' in path.parts or path.suffix in ('.pyc', '.pyo'):
            return
        target = name or path.relative_to(ROOT).as_posix()
        pure = PurePosixPath(target)
        if pure.is_absolute() or '..' in pure.parts or any(part in ('.runtime', '.git', '.venv', 'node_modules') for part in pure.parts):
            raise RuntimeError('Unsafe archive path: ' + target)
        if target in files:
            raise RuntimeError('Duplicate archive path: ' + target)
        files[target] = path.read_bytes()
    for module in modules:
        for path in sorted((ROOT / 'custom_addons' / module).rglob('*')):
            include(path)
    for name in ('AGENTS.md', 'README.md', 'MG_MMS_README.md', 'BACKLOG.md', 'DECISIONS.md', 'CHANGELOG.md', 'LICENSE', 'requirements.txt', '.gitignore'):
        include(ROOT / name)
    for directory in ('scripts', 'deployment', 'migration', '.github/workflows'):
        for path in sorted((ROOT / directory).rglob('*')):
            if path.suffix in ('.py', '.sh', '.mjs', '.md', '.yml', '.yaml', '.txt'):
                include(path)
    for path in sorted((ROOT / 'docs').glob('*.md')):
        include(path)
    for name in ('requirements.json', 'benchmark_sources.json', 'dependencies.mmd'):
        include(ROOT / 'docs' / name)
    tracked = subprocess.check_output(['git', 'ls-files', '-z', '--', 'docs/evidence'], cwd=ROOT).split(b'\0')
    for item in tracked:
        if item and not item.decode().split('/')[-1].startswith('sp08-'):
            include(ROOT / item.decode())
    if args.evidence:
        if (ROOT / 'docs/evidence/sp08-ci-result.json').is_file():
            include(ROOT / 'docs/evidence/sp08-ci-result.json')
        for name, path in PROOFS.items():
            include(path, 'docs/evidence/' + name)
        for key in ('desktop-en', 'desktop-ar', 'mobile-en', 'mobile-ar'):
            for screen in ('calculation', 'approved'):
                include(ROOT / ('.runtime/sp08-ui/' + key + '-' + screen + '.png'),
                    'docs/evidence/sp08-ui/' + key + '-' + screen + '.png')
    manifest = {name: sha256(content).hexdigest() for name, content in sorted(files.items())}
    content_digest = sha256(''.join(name + '\0' + digest + '\n' for name, digest in manifest.items()).encode()).hexdigest()
    metadata = {'product': 'MG-MMS19', 'phase': 'MG-SP08 common-code slice',
        'status': 'Verified' if args.evidence else 'Implemented — Not Verified',
        'phase_status': 'In Progress',
        'capability_boundary': 'Reviewed contractual laytime subset only; full claim dispute/recognition/settlement lifecycle remains Not Implemented',
        'custom_modules': modules, 'custom_source_sha256': source_fingerprint(modules),
        'content_tree_sha256': content_digest, 'files': manifest,
        'edition_boundary': 'Community19 common code; Enterprise/Odoo.sh, legal/provider integrations and owner acceptance are separate gates'}
    files['MG_MMS19_BUILD.json'] = (json.dumps(metadata, indent=2) + '\n').encode()
    args.output.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(args.output, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, content in sorted(files.items()):
            entry = zipfile.ZipInfo(name, (2026, 12, 14, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, content)
    with zipfile.ZipFile(args.output) as archive:
        if archive.testzip() or len(archive.namelist()) != len(files):
            raise RuntimeError('Archive CRC/count verification failed.')
        for name, digest in manifest.items():
            if sha256(archive.read(name)).hexdigest() != digest:
                raise RuntimeError('Archived bytes do not match reviewed payload: ' + name)
    digest = sha256(args.output.read_bytes()).hexdigest()
    args.output.with_suffix('.zip.sha256').write_text(digest + '  ' + args.output.name + '\n')
    print(json.dumps({'path': str(args.output), 'files': len(files), 'bytes': args.output.stat().st_size,
        'zip_sha256': digest, 'content_tree_sha256': content_digest, 'all_entry_bytes_and_crc_verified': True}, indent=2))


if __name__ == '__main__':
    main()
