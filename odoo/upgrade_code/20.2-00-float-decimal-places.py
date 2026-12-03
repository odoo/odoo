"""
```diff
-fields.Float(digits=(16, 2))
+fields.Float(decimal_places=2)
-fields.Float(digits=0)
+fields.Float(decimal_places=fields.EXACT)
-fields.Float(digits='Product Price')
+fields.Float(decimal_places='Product Price')
```
"""

import ast


def _decimal_places(value, source):
    """ Return the source of ``decimal_places`` for the node of a ``digits`` value. """
    if isinstance(value, ast.Tuple) and len(value.elts) == 2:
        places = value.elts[1]
        # (16, False) rounds to 0 decimal places
        if isinstance(places, ast.Constant) and places.value is False:
            return '0'
        return ast.get_source_segment(source, places)
    if isinstance(value, ast.Constant) and not isinstance(value.value, str) and value.value in (0, False):
        return 'fields.EXACT'
    return ast.get_source_segment(source, value)


def _offset(lines, lineno, col):
    # ast columns are utf-8 byte offsets
    return sum(map(len, lines[:lineno - 1])) + len(lines[lineno - 1].encode()[:col].decode())


def upgrade(file_manager):
    files = [file for file in file_manager if file.path.suffix == '.py' and 'digits=' in file.content]
    to_check = []
    for fileno, file in enumerate(files):
        file_manager.print_progress(fileno, len(files))
        try:
            tree = ast.parse(file.content)
        except SyntaxError:
            continue
        edits = []
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and ast.unparse(node.func) in ('fields.Float', 'Float')):
                continue
            for keyword in node.keywords:
                if keyword.arg != 'digits':
                    continue
                if not isinstance(keyword.value, (ast.Tuple, ast.Constant)) or ast.unparse(node.func) == 'Float':
                    # a variable may hold a pair or 0, a bare Float needs EXACT imported
                    to_check.append(f"{file.path}:{keyword.lineno}")
                edits.append((keyword, f"decimal_places={_decimal_places(keyword.value, file.content)}"))
        if not edits:
            continue
        content = file.content
        lines = content.splitlines(keepends=True)
        for keyword, text in sorted(edits, key=lambda e: (e[0].lineno, e[0].col_offset), reverse=True):
            start = _offset(lines, keyword.lineno, keyword.col_offset)
            end = _offset(lines, keyword.end_lineno, keyword.end_col_offset)
            content = content[:start] + text + content[end:]
        file.content = content
    if to_check:
        file_manager.add_to_summary(
            f"{__name__}, Float(digits=...) -> Float(decimal_places=...), check the value:\n "
            + "\n ".join(to_check) + "\n"
        )
