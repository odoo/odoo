#!/usr/bin/env python3
"""Validate and render MG-MMS documentation and executable-test references."""
import argparse
import ast
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
STATUSES = {'Not Implemented', 'In Progress', 'Blocked',
            'Implemented — Not Verified', 'Verified', 'Accepted'}


def cell(value):
    if isinstance(value, list):
        value = '; '.join(str(item) for item in value)
    return str(value).replace('|', '\\|').replace('\n', ' ')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--render', action='store_true')
    parser.add_argument('--runtime-po', action='store_true',
                        help='Read every custom PO with the actual Odoo19 importer.')
    parser.add_argument('--report', type=Path, default=ROOT / '.runtime/mms-traceability.json')
    args = parser.parse_args()
    register = json.loads((ROOT / 'docs/requirements.json').read_text())
    rows = register['requirements']
    errors = []
    ids = [row['id'] for row in rows]
    if len(ids) != len(set(ids)):
        errors.append('Duplicate requirement IDs')
    if set(row['section'] for row in rows) != set(range(1, 53)):
        errors.append('Register must cover every section01–52')
    tests = {}
    for path in (ROOT / 'custom_addons').glob('*/tests/test_*.py'):
        tree = ast.parse(path.read_text())
        for cls in (node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)):
            for node in cls.body:
                if isinstance(node, ast.FunctionDef) and node.name.startswith('test_'):
                    tests[cls.name + '.' + node.name] = str(path.relative_to(ROOT))
    for row in rows:
        if row['status'] not in STATUSES:
            errors.append('Invalid status: ' + row['id'])
        for key in ('module', 'model', 'business_rule', 'acceptance'):
            if not row.get(key):
                errors.append(f'Missing {key}: {row["id"]}')
        for name in row.get('test_ids', []):
            if name not in tests:
                errors.append(f'Executable test reference not found: {row["id"]}: {name}')
        for evidence in row.get('evidence', []):
            if evidence.startswith(('http://', 'https://')):
                continue
            if not (ROOT / evidence).exists():
                errors.append(f'Evidence path not found: {row["id"]}: {evidence}')
    if args.render:
        lines = ['# 27 · Requirements traceability', '',
            'Generated from `requirements.json` by `scripts/mms_traceability.py --render`.', '',
            'This register covers every section of the controlling maritime brief. Current-phase',
            'requirements are detailed; future capability families are grouped and must be decomposed',
            'before their implementation slice. It is not a claim that every future field has a test.',
            'Statuses refer to the stated acceptance criterion. Accepted requires owner UAT.', '',
            '| Requirement | Phase | Module / model | Status | Business rule and acceptance | Tests / evidence |',
            '|---|---|---|---|---|---|']
        for row in rows:
            evidence = [f'`{name}`' for name in row.get('test_ids', [])]
            evidence += [f'[{path}]({"../" + path if not path.startswith("http") else path})'
                         for path in row.get('evidence', [])]
            lines.append('| ' + ' | '.join(map(cell, [row['id'] + ' · ' + row['title'],
                row['phase'], str(row['module']) + ' / ' + str(row['model']), row['status'],
                row['business_rule'] + ' Acceptance: ' + row['acceptance'], evidence])) + ' |')
        (ROOT / 'docs/27_REQUIREMENTS_TRACEABILITY.md').write_text('\n'.join(lines) + '\n')
    missing = [str(number).zfill(2) for number in range(1, 31)
               if not list((ROOT / 'docs').glob(f'{number:02}_*.md'))]
    if missing:
        errors.append('Missing required numbered documents: ' + ', '.join(missing))
    po_entries = 0
    if args.runtime_po:
        sys.path.insert(0, str(ROOT))
        import odoo.init  # noqa: F401
        from odoo.tools.translate import PoFileReader
        for path in (ROOT / 'custom_addons').glob('*/i18n/*.po'):
            try:
                po_entries += len(list(PoFileReader(str(path))))
            except Exception as exc:
                errors.append(f'Odoo PO importer rejected {path.relative_to(ROOT)}: {type(exc).__name__}: {exc}')
    summary = {'requirements': len(rows), 'brief_sections': 52, 'executable_test_references':
        sum(len(row.get('test_ids', [])) for row in rows), 'available_test_methods': len(tests),
        'runtime_po_entries_read': po_entries, 'errors': errors,
        'scope': 'Traceability, file presence and importer checks; actual test execution is independent.'}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return int(bool(errors))


if __name__ == '__main__':
    raise SystemExit(main())
