#!/usr/bin/env python3
"""Build a reproducible source-only staging bundle; never certifies production."""
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]

def build():
    if subprocess.run(['git', 'diff', '--quiet', 'HEAD', '--', 'custom_addons', 'docs', 'deployment/INSTALL_AR.md', 'LICENSE', 'scripts/build_staging_bundle.py'], cwd=ROOT).returncode:
        raise RuntimeError('Commit package inputs before building a source-bound archive')
    manifests = {p.parent.name: p for p in (ROOT / 'custom_addons').glob('*/__manifest__.py')}
    selected, visiting, native = set(), set(), set()
    def visit(name):
        if name in visiting:
            raise RuntimeError('Circular dependency: ' + name)
        if name in selected:
            return
        if name not in manifests:
            if name.startswith('mg_'):
                raise RuntimeError('Missing custom dependency: ' + name)
            native.add(name)
            return
        visiting.add(name)
        for dep in ast.literal_eval(manifests[name].read_text())['depends']:
            visit(dep)
        visiting.remove(name)
        selected.add(name)
    for module in ('mg_maritime_suite', 'mg_bunker'):
        visit(module)
    tracked = subprocess.check_output(['git', 'ls-files', '-z'], cwd=ROOT).decode().split('\0')
    for name in selected:
        if manifests[name].relative_to(ROOT).as_posix() not in tracked:
            raise RuntimeError('Untracked module manifest: ' + name)
    entries = {}
    def include(relative, target=None):
        path = ROOT / relative
        if path.is_symlink() or not path.is_file():
            raise RuntimeError('Missing or symlinked input: ' + relative)
        entries[target or relative] = path.read_bytes()
    for relative in tracked:
        parts = Path(relative).parts
        if len(parts) > 2 and parts[0] == 'custom_addons' and parts[1] in selected:
            if set(parts) & {'.runtime', '.git', '__pycache__', 'node_modules', '.venv'}:
                raise RuntimeError('Unsafe addon member: ' + relative)
            if Path(relative).suffix in ('.pyc', '.pyo') or Path(relative).name.startswith('.env'):
                raise RuntimeError('Unsafe addon member: ' + relative)
            include(relative)
        elif relative.startswith('docs/') and Path(relative).suffix in ('.md', '.json', '.mmd'):
            include(relative)
    for name in ('LICENSE', 'AGENTS.md', 'BACKLOG.md', 'CHANGELOG.md', 'DECISIONS.md', 'MG_MMS_README.md'):
        include(name)
    include('deployment/INSTALL_AR.md')
    include('deployment/INSTALL_AR.md', 'README_AR.md')
    manifest = {'status': 'Staging candidate — not production approved',
                'source_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT).decode().strip(),
                'odoo_version': '19.0', 'roots': ['mg_maritime_suite', 'mg_bunker'],
                'custom_modules': sorted(selected), 'native_dependencies': sorted(native),
                'enterprise_odoo_sh_verified': False, 'production_deployment_authorized': False,
                'files_sha256': {name: hashlib.sha256(data).hexdigest() for name, data in sorted(entries.items())}}
    entries['DEPLOYMENT_MANIFEST.json'] = (json.dumps(manifest, ensure_ascii=False, indent=2)+'\n').encode()
    out = ROOT / 'dist/mg-mms19-staging.zip'
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(entries.items()):
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    with zipfile.ZipFile(out) as archive:
        assert archive.testzip() is None
        assert len(archive.namelist()) == len(set(archive.namelist()))
        for name, digest in manifest['files_sha256'].items():
            assert hashlib.sha256(archive.read(name)).hexdigest() == digest
        for name in archive.namelist():
            assert not name.startswith('/') and '..' not in Path(name).parts
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    out.with_suffix('.zip.sha256').write_text(digest+'  '+out.name+'\n')
    print(json.dumps({'archive':str(out),'modules':len(selected),'files':len(entries),'sha256':digest},indent=2))

if __name__ == '__main__':
    build()
