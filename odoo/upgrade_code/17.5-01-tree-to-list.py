import ast
import io
import re
import tokenize

REG_XML_PROTECTED = re.compile(r'<!--.*?-->|<!\[CDATA\[.*?\]\]>', re.DOTALL)
REG_TREE_TO_LIST_XML_MODE = re.compile(
    r"""(<field[^>]* name=["'](view_mode|name|binding_view_types)["'][^>]*>([^<>]+,)?\s*)tree(\s*(,[^<>]+)?</field>)""",
)
REG_TREE_TO_LIST_TAG = re.compile(r'<(/?)tree(?=[ \t\n\r/>])')
REG_TREE_TO_LIST_SEP = re.compile(
    r"""(?P<url>[a-zA-Z][a-zA-Z0-9+.-]*://[^\s"'<>)]+)|(?P<prefix>[,/])tree(?=[ \t\n\r,>/])""",
)
REG_TREE_TO_LIST_TAG_LEGACY = re.compile(r'(\n(?:[^:\n]|:(?!//))+)([<,/])tree([ \n\r,>/])')
REG_TREE_TO_LIST_XPATH = re.compile(r"""(<xpath[^>]* expr=['"])([^<>]*/)?tree(/|[\['"])""")
REG_TREE_TO_LIST_REF = re.compile(r'tree_view_ref')
REG_TREE_TO_LIST_MODE = re.compile(r"""(mode=['"][^'"]*)tree([^'"]*['"])""")
REG_TREE_TO_LIST_VIEW_MODE = re.compile(r"""(['"]view_mode['"][^'":=]*[:=].*['"]([^'"]+,)?\s*)tree(\s*(,[^'"]+)?['"])""")
REG_TREE_TO_LIST_VIEW = re.compile(r"""(['"]views['"][^'":]*[:=].*['"])tree(['"])""")
REG_TREE_TO_LIST_STRING = re.compile(r"""([ '">)])tree( [vV]iews?[ '"<.)])""")
REG_TREE_TO_LIST_CAPITAL_STRING = re.compile(r"""([ '">)])Tree( [vV]iews?[ '"<.)])""")
REG_TREE_TO_LIST_ENV_REF = re.compile(r"""(self\.env\.ref\(.*['"])tree(['"])""")


def _replace_sep(match):
    url = match.group('url')
    if url is not None:
        return url
    return f"{match.group('prefix')}list"


def _apply_common_patterns(content):
    content = content.replace(' tree view ', ' list view ')
    content = REG_TREE_TO_LIST_XML_MODE.sub(r'\1list\4', content)
    content = REG_TREE_TO_LIST_TAG.sub(r'<\1list', content)
    content = REG_TREE_TO_LIST_SEP.sub(_replace_sep, content)
    content = REG_TREE_TO_LIST_XPATH.sub(r'\1\2list\3', content)
    content = REG_TREE_TO_LIST_REF.sub('list_view_ref', content)
    content = REG_TREE_TO_LIST_MODE.sub(r'\1list\2', content)
    content = REG_TREE_TO_LIST_VIEW_MODE.sub(r'\1list\3', content)
    content = REG_TREE_TO_LIST_VIEW.sub(r'\1list\2', content)
    content = REG_TREE_TO_LIST_STRING.sub(r'\1list\2', content)
    content = REG_TREE_TO_LIST_CAPITAL_STRING.sub(r'\1List\2', content)
    return REG_TREE_TO_LIST_ENV_REF.sub(r'\1list\2', content)


def transform_xml(content):
    if 'tree' not in content and 'Tree' not in content:
        return content

    parts = []
    cursor = 0
    for match in REG_XML_PROTECTED.finditer(content):
        if match.start() > cursor:
            parts.append(_apply_common_patterns(content[cursor:match.start()]))
        parts.append(match.group(0))
        cursor = match.end()
    if cursor < len(content):
        parts.append(_apply_common_patterns(content[cursor:]))
    return ''.join(parts)


def _utf8_col_to_offset(lines, line_starts, lineno, byte_offset):
    line = lines[lineno - 1]
    char_offset = len(line.encode('utf-8')[:byte_offset].decode('utf-8'))
    return line_starts[lineno - 1] + char_offset


def _collect_python_docstring_spans(content, line_starts, lines):
    tree = ast.parse(content)
    spans = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if (
                node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value.value, str)
            ):
                expr = node.body[0].value
                start = _utf8_col_to_offset(lines, line_starts, expr.lineno, expr.col_offset)
                end = _utf8_col_to_offset(lines, line_starts, expr.end_lineno, expr.end_col_offset)
                spans.append((start, end))
    return sorted(spans)


def _is_inside_spans(start, end, spans):
    return any(span_start <= start and end <= span_end for span_start, span_end in spans)


def transform_python(content):
    if 'tree' not in content and 'Tree' not in content:
        return content

    lines = content.splitlines(keepends=True)
    line_starts = [0]
    for line in lines:
        line_starts.append(line_starts[-1] + len(line))

    try:
        docstring_spans = _collect_python_docstring_spans(content, line_starts, lines)
        tokens = list(tokenize.generate_tokens(io.StringIO(content).readline))
    except (SyntaxError, IndentationError, tokenize.TokenError):
        return content

    protected_spans = list(docstring_spans)
    string_spans = []
    for tok in tokens:
        start = line_starts[tok.start[0] - 1] + tok.start[1]
        end = line_starts[tok.end[0] - 1] + tok.end[1]
        if tok.type == tokenize.COMMENT:
            if not _is_inside_spans(start, end, docstring_spans):
                protected_spans.append((start, end))
        elif tok.type in (tokenize.STRING, tokenize.FSTRING_MIDDLE):
            if not _is_inside_spans(start, end, docstring_spans):
                string_spans.append((start, end))

    placeholder_prefix = '\x00TREE_TO_LIST_'
    while placeholder_prefix in content:
        placeholder_prefix += '_'

    events = (
        [(start, end, 'protected') for start, end in protected_spans]
        + [(start, end, 'string') for start, end in string_spans]
    )
    events.sort(key=lambda item: item[0])

    saved_protected = []
    parts = []
    cursor = 0
    for start, end, kind in events:
        if start > cursor:
            parts.append(content[cursor:start])
        segment = content[start:end]
        if kind == 'protected':
            placeholder = f'{placeholder_prefix}{len(saved_protected)}\x00'
            saved_protected.append((placeholder, segment))
            parts.append(placeholder)
        else:
            parts.append(transform_xml(segment))
        cursor = end
    if cursor < len(content):
        parts.append(content[cursor:])

    masked = ''.join(parts)
    masked = REG_TREE_TO_LIST_REF.sub('list_view_ref', masked)
    masked = REG_TREE_TO_LIST_VIEW_MODE.sub(r'\1list\3', masked)
    masked = REG_TREE_TO_LIST_VIEW.sub(r'\1list\2', masked)
    masked = REG_TREE_TO_LIST_ENV_REF.sub(r'\1list\2', masked)

    for placeholder, original in saved_protected:
        masked = masked.replace(placeholder, original)
    return masked


def transform_js(content):
    if 'tree' not in content and 'Tree' not in content:
        return content

    content = content.replace(' tree view ', ' list view ')
    content = REG_TREE_TO_LIST_XML_MODE.sub(r'\1list\4', content)
    content = REG_TREE_TO_LIST_TAG_LEGACY.sub(r'\1\2list\3', content)
    content = REG_TREE_TO_LIST_XPATH.sub(r'\1\2list\3', content)
    content = REG_TREE_TO_LIST_REF.sub('list_view_ref', content)
    content = REG_TREE_TO_LIST_MODE.sub(r'\1list\2', content)
    content = REG_TREE_TO_LIST_VIEW_MODE.sub(r'\1list\3', content)
    content = REG_TREE_TO_LIST_VIEW.sub(r'\1list\2', content)
    content = REG_TREE_TO_LIST_STRING.sub(r'\1list\2', content)
    content = REG_TREE_TO_LIST_CAPITAL_STRING.sub(r'\1List\2', content)
    return REG_TREE_TO_LIST_ENV_REF.sub(r'\1list\2', content)


def upgrade(file_manager):
    files = [file for file in file_manager if file.path.suffix in ('.xml', '.js', '.py')]
    if not files:
        return

    for fileno, file in enumerate(files, start=1):
        suffix = file.path.suffix
        if suffix == '.xml':
            file.content = transform_xml(file.content)
        elif suffix == '.py':
            file.content = transform_python(file.content)
        else:
            file.content = transform_js(file.content)

        file_manager.print_progress(fileno, len(files))
