#!/usr/bin/env python3
"""Build an isolated development Python environment without editing Odoo requirements."""
from pathlib import Path
import subprocess
import sys
import venv

root = Path(__file__).resolve().parents[1]
target = root / ".venv"
venv.create(target, with_pip=True)
runtime = root / ".runtime"
runtime.mkdir(exist_ok=True)
# LDAP authentication is optional and requires system OpenLDAP headers. The test
# suite does not install auth_ldap. psycopg2-binary uses the same psycopg2 API.
requirements = runtime / "requirements.txt"
requirements.write_text("".join(
    line for line in (root / "requirements.txt").read_text().splitlines(True)
    if not line.startswith(("psycopg2=", "python-ldap="))
))
psycopg_version = "2.9.9" if sys.version_info < (3, 13) else "2.9.10"
subprocess.run([
    str(target / "bin/python"), "-m", "pip", "install", "--no-cache-dir",
    "-r", str(requirements), f"psycopg2-binary=={psycopg_version}",
], check=True)
subprocess.run([sys.executable, str(root / 'scripts/runtime_pdf_setup.py')], check=True)
