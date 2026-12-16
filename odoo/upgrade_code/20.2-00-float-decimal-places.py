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
import itertools


def _decimal_places(value, source):
    """ Return the source of ``decimal_places`` for the node of a ``digits`` value. """
    if isinstance(value, ast.Tuple) and len(value.elts) == 2:
        places = value.elts[1]
        # (16, False) rounds to 0 decimal places
        if isinstance(places, ast.Constant) and places.value is False:
            return '0'
        return ast.get_source_segment(source, places)
    # digits=0 and digits=False meant a numeric column without rounding; the str check keeps '' out
    if isinstance(value, ast.Constant) and not isinstance(value.value, str) and value.value in (0, False):
        return 'fields.EXACT'
    # a decimal precision name, or a variable left for the summary
    return ast.get_source_segment(source, value)


def _digits_nodes(call):
    """ Yield (node to replace, digits value, replacement prefix) for the digits of a Float call. """
    for keyword in call.keywords:
        if keyword.arg == 'digits':
            yield keyword, keyword.value, 'decimal_places='
    if len(call.args) > 1:
        # the second positional argument was digits, it is now decimal_places
        yield call.args[1], call.args[1], ''


def _replace(source, edits):
    """ Return ``source`` with each (node, text) edit applied; ast columns are utf-8 byte offsets. """
    data = source.encode()
    # byte offset of each line start: starts[i] is the sum of the lengths of lines 0..i-1;
    # bytes.splitlines breaks on \r and \n only, as ast does, unlike str.splitlines
    starts = [0, *itertools.accumulate(map(len, data.splitlines(keepends=True)))]
    # from the end of the file, so that an edit doesn't shift the offsets of those still to apply
    for node, text in sorted(edits, key=lambda edit: (edit[0].lineno, edit[0].col_offset), reverse=True):
        start = starts[node.lineno - 1] + node.col_offset
        end = starts[node.end_lineno - 1] + node.end_col_offset
        data = data[:start] + text.encode() + data[end:]
    return data.decode()


def upgrade(file_manager):
    # cheap text filter before parsing; the ast check below decides
    files = [file for file in file_manager if file.path.suffix == '.py' and 'Float(' in file.content]
    to_check = []
    for fileno, file in enumerate(files):
        file_manager.print_progress(fileno, len(files))
        try:
            tree = ast.parse(file.content)
        except SyntaxError:
            continue
        edits = []
        for call in ast.walk(tree):
            # fields.Float(...) or Float(...) after "from odoo.fields import Float"
            if not (isinstance(call, ast.Call) and ast.unparse(call.func) in ('fields.Float', 'Float')):
                continue
            for node, value, prefix in _digits_nodes(call):
                edits.append((node, prefix + _decimal_places(value, file.content)))
                if not isinstance(value, (ast.Tuple, ast.Constant)) or ast.unparse(call.func) == 'Float':
                    # a variable may hold a pair or 0, a bare Float needs EXACT imported
                    to_check.append(f"{file.path}:{node.lineno}")
        if edits:
            file.content = _replace(file.content, edits)
    if to_check:
        file_manager.add_to_summary(
            f"{__name__}, Float(digits=...) -> Float(decimal_places=...), check the value:\n "
            + "\n ".join(to_check) + "\n",
        )
