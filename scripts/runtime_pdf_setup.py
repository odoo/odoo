#!/usr/bin/env python3
"""Prepare the pinned native PDF renderer in the disposable development runtime.

No system installation, Odoo vendor edit or runtime binary is committed. The
release packages are fetched from wkhtmltopdf's public packaging repository and
verified before extraction. Odoo.sh supplies its own renderer separately.
"""
from hashlib import sha256
import os
from pathlib import Path
import platform
import subprocess
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = {
    'bookworm': '98ba0d157b50d36f23bd0dedf4c0aa28c7b0c50fcdcdc54aa5b6bbba81a3941d',
    'jammy': '4f723b2691ad8638a9df960e0421d346d7315083e3583a334f33362280ddba15',
}


def main():
    release = platform.freedesktop_os_release()
    if platform.system() != 'Linux' or platform.machine() not in ('x86_64', 'amd64'):
        raise SystemExit('Configure a supported native PDF renderer for this development platform.')
    distribution = release.get('ID')
    if distribution not in ('debian', 'ubuntu'):
        raise SystemExit('This helper supports Debian/Ubuntu amd64 development runtimes only.')
    variant = 'jammy' if distribution == 'ubuntu' else 'bookworm'
    directory = ROOT / '.runtime/pdf-tools'
    directory.mkdir(parents=True, exist_ok=True)
    archive = directory / ('wkhtmltox-' + variant + '-amd64.deb')
    expected = PACKAGES[variant]
    if not archive.exists() or sha256(archive.read_bytes()).hexdigest() != expected:
        url = ('https://github.com/wkhtmltopdf/packaging/releases/download/0.12.6.1-3/'
            'wkhtmltox_0.12.6.1-3.' + variant + '_amd64.deb')
        with urllib.request.urlopen(url, timeout=45) as response:
            content = response.read(25 * 1024 * 1024)
        if sha256(content).hexdigest() != expected:
            raise SystemExit('The downloaded native PDF renderer checksum does not match the pinned package.')
        archive.write_bytes(content)
    extracted = directory / ('package-' + variant)
    subprocess.run(['dpkg-deb', '-x', str(archive), str(extracted)], check=True)
    binary = extracted / 'usr/local/bin/wkhtmltopdf'
    version = subprocess.check_output([str(binary), '--version'], text=True).strip()
    if version != 'wkhtmltopdf 0.12.6.1 (with patched qt)':
        raise SystemExit('The extracted PDF renderer is not the expected patched-Qt build.')
    target = ROOT / '.venv/bin'
    target.mkdir(parents=True, exist_ok=True)
    for name in ('wkhtmltopdf', 'wkhtmltoimage'):
        link = target / name
        if link.is_symlink():
            link.unlink()
        elif link.exists():
            raise SystemExit('Refusing to overwrite an existing development renderer binary: ' + name)
        link.symlink_to(os.path.relpath(extracted / 'usr/local/bin' / name, target))
    print(version + '; verified package SHA256 ' + expected)


if __name__ == '__main__':
    main()
