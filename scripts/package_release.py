#!/usr/bin/env python3
"""Package only MG addon sources, guides, and final verification evidence."""
from hashlib import sha256
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'dist' / 'mg-logistics-suite-19.0.1.0.0.zip'


def main():
    files = [ROOT / 'MG_LOGISTICS_README.md', ROOT / 'LICENSE']
    for folder in ('custom_addons', 'docs', 'scripts'):
        files.extend(p for p in (ROOT / folder).rglob('*') if p.is_file()
                     and '__pycache__' not in p.parts and p.suffix not in ('.pyc', '.pyo'))
    evidence = ('release-tests.log', 'clean-release-install.log', 'concurrency.json',
                'static-check.json', 'localization-full-import-check.log')
    entries = {str(p.relative_to(ROOT)): p.read_bytes() for p in sorted(set(files))}
    for name in evidence:
        path = ROOT / '.runtime' / name
        if not path.is_file():
            raise SystemExit(f'Missing release evidence: {name}')
        entries['verification/' + name] = path.read_bytes()
    manifest = {name: sha256(data).hexdigest() for name, data in entries.items()}
    entries['SHA256SUMS.json'] = (json.dumps(manifest, indent=2) + '\n').encode()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUTPUT, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    with zipfile.ZipFile(OUTPUT) as archive:
        assert archive.testzip() is None
        for name, digest in manifest.items():
            assert sha256(archive.read(name)).hexdigest() == digest
    checksum = sha256(OUTPUT.read_bytes()).hexdigest()
    OUTPUT.with_suffix('.zip.sha256').write_text(f'{checksum}  {OUTPUT.name}\n')
    print(json.dumps({'archive': str(OUTPUT), 'files': len(entries),
                      'bytes': OUTPUT.stat().st_size, 'sha256': checksum}, indent=2))


if __name__ == '__main__':
    main()
