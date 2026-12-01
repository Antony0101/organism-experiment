#!/usr/bin/env python3
"""Build the current-code reference, public API inventory and bookmarked PDF.

Run from any directory with an interpreter that can import this checkout and
NumPy. PDF rendering additionally needs reportlab and markdown-it-py; pypdf and
PyMuPDF are used only by the independent artifact inspection command.
"""
from __future__ import annotations

import argparse
import ast
from concurrent.futures import ThreadPoolExecutor
import dataclasses as dc
import hashlib
import html
import importlib
import inspect
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import textwrap
from datetime import datetime
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
CHAPTERS = ['00-overview.md', '01-core.md', '02-simulation.md', '03-persistence-editor.md']
OPTIONAL_GUI = {'simworld.editor.gui_dpg', 'simworld.editor.gui_panels'}
SPECIAL_METHODS = {'__getitem__', '__setitem__', '__contains__', '__iter__', '__len__', '__enter__', '__exit__'}


def targets_in(target):
    if isinstance(target, (ast.Tuple, ast.List)):
        for item in target.elts:
            yield from targets_in(item)
    else:
        yield target


def cleaned(value):
    text = str(value)
    text = re.sub(r'<dataclasses\._MISSING_TYPE object at 0x[0-9a-fA-F]+>', '<MISSING>', text)
    text = re.sub(r'<object object at 0x[0-9a-fA-F]+>', '<sentinel>', text)
    return re.sub(r' at 0x[0-9a-fA-F]+', '', text)


def describe_value(value):
    if hasattr(value, 'names') and callable(value.names):
        return f'{type(value).__name__}: ' + repr(value.names())
    if inspect.ismodule(value):
        return 'module ' + value.__name__
    if inspect.isclass(value) or inspect.isfunction(value):
        return f'{value.__module__}.{value.__qualname__}'
    text = cleaned(repr(value))
    return text if len(text) < 1200 else text[:1197] + '...'


def signature(obj, node=None, *, constructor=False):
    if obj is not None:
        try:
            return cleaned(inspect.signature(obj))
        except (TypeError, ValueError):
            pass
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        args = ast.unparse(node.args)
        if constructor:
            args = re.sub(r'^(self|cls)(, )?', '', args)
        suffix = ' -> ' + ast.unparse(node.returns) if node.returns else ''
        return f'({args}){suffix}'
    return '(*args, **kwargs)'


def source_members(path):
    """Inventory owned definitions, without importing optional GUI modules."""
    tree = ast.parse(path.read_text(), filename=str(path))
    rel = path.relative_to(ROOT).as_posix()
    module_name = rel[:-3].replace('/', '.')
    if path.name == '__init__.py':
        module_name = module_name.removesuffix('.__init__')
    module = None if module_name in OPTIONAL_GUI else importlib.import_module(module_name)
    exports = list(getattr(module, '__all__', [])) if module is not None else []
    entries = []
    for node in tree.body:
        if not isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) or node.name.startswith('_'):
            continue
        obj = getattr(module, node.name, None) if module is not None else None
        entry = {'name': node.name, 'line': node.lineno, 'doc': ast.get_docstring(node) or '',
                 'kind': 'class' if isinstance(node, ast.ClassDef) else 'function'}
        if isinstance(node, ast.ClassDef):
            init = next((n for n in node.body if isinstance(n, ast.FunctionDef) and n.name == '__init__'), None)
            entry['signature'] = signature(obj, init, constructor=True)
            entry['bases'] = [ast.unparse(n) for n in node.bases]
            entry['fields'] = []
            if obj is not None and dc.is_dataclass(obj):
                for field in dc.fields(obj):
                    default = ('required' if field.default is dc.MISSING else describe_value(field.default))
                    if field.default_factory is not dc.MISSING:
                        default = 'factory=' + getattr(field.default_factory, '__qualname__', cleaned(field.default_factory))
                    entry['fields'].append({'name': field.name, 'type': cleaned(field.type), 'default': default,
                                            'init': field.init, 'metadata': {str(k): describe_value(v) for k, v in field.metadata.items()}})
            entry['methods'] = []
            for child in node.body:
                if not isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                if child.name.startswith('_') and child.name not in SPECIAL_METHODS:
                    continue
                decorators = [ast.unparse(d) for d in child.decorator_list]
                member = getattr(obj, child.name, None) if obj is not None else None
                entry['methods'].append({'name': child.name, 'signature': signature(member, child),
                                         'doc': ast.get_docstring(child) or '', 'line': child.lineno,
                                         'property': 'property' in decorators,
                                         'decorators': decorators})
            attributes = {}
            field_names = {f['name'] for f in entry['fields']}
            for child in node.body:
                if not isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                for assignment in ast.walk(child):
                    if not isinstance(assignment, (ast.Assign, ast.AnnAssign)):
                        continue
                    targets = assignment.targets if isinstance(assignment, ast.Assign) else [assignment.target]
                    for target in (part for target in targets for part in targets_in(target)):
                        if not isinstance(target, ast.Attribute) or not isinstance(target.value, ast.Name) or target.value.id != 'self':
                            continue
                        if target.attr.startswith('_') or target.attr in field_names or target.attr in attributes:
                            continue
                        annotation = ast.unparse(assignment.annotation) if isinstance(assignment, ast.AnnAssign) else 'not annotated'
                        attributes[target.attr] = {'name': target.attr, 'type': annotation, 'line': assignment.lineno}
            entry['attributes'] = list(attributes.values())
        else:
            entry['signature'] = signature(obj, node)
        entries.append(entry)
    constants = {}
    for node in tree.body:
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        for target in (part for target in targets for part in targets_in(target)):
            if not isinstance(target, ast.Name) or target.id.startswith('_'):
                continue
            name = target.id
            value = getattr(module, name, None) if module is not None else None
            constants[name] = describe_value(value) if module is not None else ast.unparse(node.value)
    aliases = []
    if path.name == '__init__.py':
        for name in exports:
            obj = getattr(module, name)
            target = getattr(obj, '__module__', '')
            if target:
                target += '.' + getattr(obj, '__qualname__', name)
            else:
                target = describe_value(obj)
            aliases.append({'name': name, 'target': target})
    return {'module': module_name, 'source': rel, 'doc': ast.get_docstring(tree) or '',
            'imported_for_inventory': module is not None, 'exports': exports, 'entries': entries,
            'constants': constants, 'aliases': aliases}


def make_inventory():
    import simworld
    import numpy
    paths = sorted(p for p in (ROOT / 'simworld').rglob('*.py') if p.name != '__main__.py')
    modules = [source_members(p) for p in paths]
    hashes = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
              for p in sorted((ROOT / 'simworld').rglob('*.py'))}
    digest = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
    counts = {'modules': len(modules), 'classes': 0, 'functions': 0, 'methods_properties': 0, 'data_fields': 0}
    for module in modules:
        for entry in module['entries']:
            counts['classes' if entry['kind'] == 'class' else 'functions'] += 1
            counts['methods_properties'] += len(entry.get('methods', []))
            counts['data_fields'] += len(entry.get('fields', []))
    return {'package_version': simworld.__version__, 'python': sys.version.split()[0], 'numpy': numpy.__version__,
            'date': datetime.now(ZoneInfo('Asia/Kolkata')).strftime('%-d %B %Y'),
            'source_digest': digest, 'source_hashes': hashes, 'counts': counts, 'modules': modules}


def markdown_api(inventory):
    def table_code(value):
        return str(value).replace('|', r'\|').replace('\n', ' ')
    notes = {}
    for path in sorted(HERE.glob('api-notes-*.json')):
        additions = json.loads(path.read_text())
        duplicates = notes.keys() & additions.keys()
        if duplicates:
            raise ValueError(f'Duplicate API notes: {sorted(duplicates)}')
        notes.update(additions)
    known_paths = set()
    lines = ['# Public API reference', '',
             'This catalog is generated from this checkout. It includes every non-underscore top-level '
             'function/class defined in the scanned modules, their declared public methods/properties, '
             'explicit container protocols, dataclass fields, public instance attribute names and public constants. '
             'Package re-exports are mapped to their owners. Inherited methods are documented at the base class; '
             'generated dataclass equality/repr methods and private helpers are not repeated.', '',
             'A public-looking name is a discoverable interface, not an additional compatibility guarantee. '
             'The root package and editor __all__ lists define their advertised import surfaces. '
             'Signatures come from runtime inspection where possible and source AST for optional GUI modules. '
             'A missing annotation does not imply that every input type is valid. See the narrative chapters '
             'and source validation for behavior. `<sentinel>` marks an internal omitted-value marker; '
             '`<factory>` marks a dataclass default factory. Do not pass those printed markers as strings.', '']
    for module in inventory['modules']:
        lines += ['## ' + module['module'], '', 'Source: `' + module['source'] + '`.', '']
        if module['doc']:
            lines += [module['doc'], '']
        if module['aliases']:
            lines += ['Public re-exports:', '', '| Import name | Defined by / value |', '| --- | --- |']
            lines += [f"| `{a['name']}` | `{table_code(a['target'])}` |" for a in module['aliases']]
            lines += ['']
        if module['constants']:
            lines += ['Public constants and aliases:', '']
            for name, value in module['constants'].items():
                lines += [f'- `{name} = {value}`']
            lines += ['']
        for entry in module['entries']:
            lines += ['### ' + entry['name'], '', '```python-signature', entry['name'] + entry['signature'], '```', '']
            entry_path = module['module'] + '.' + entry['name']
            known_paths.add(entry_path)
            if entry_path in notes:
                lines += [notes[entry_path], '']
            elif entry['doc']:
                lines += [entry['doc'], '']
            if entry.get('bases'):
                lines += ['Bases: ' + ', '.join('`' + b + '`' for b in entry['bases']) + '. Inherited interfaces are documented with their defining base.', '']
            lines += [f"Source location: `{module['source']}:{entry['line']}`.", '']
            if entry.get('fields'):
                lines += ['Data fields:', '', '| Field | Type | Default / construction |', '| --- | --- | --- |']
                for field in entry['fields']:
                    suffix = '' if field['init'] else '; excluded from constructor'
                    lines += [f"| `{field['name']}` | `{table_code(field['type'])}` | `{table_code(field['default'])}`{suffix} |"]
                lines += ['']
                metadata = [f"- `{f['name']}`: " + ', '.join(f'{k}={v}' for k,v in f['metadata'].items())
                            for f in entry['fields'] if f['metadata']]
                if metadata:
                    lines += ['Field metadata (hints are not automatic runtime validation):', '', *metadata, '']
            if entry.get('attributes'):
                lines += ['Public instance attributes discovered in source assignments: ' + ', '.join('`' + a['name'] + '`' for a in entry['attributes']) + '. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.', '']
            for method in entry.get('methods', []):
                label = entry['name'] + '.' + method['name']
                member_path = module['module'] + '.' + label
                known_paths.add(member_path)
                lines += ['#### ' + label, '']
                if method['property']:
                    lines += ['Property (read access).', '']
                else:
                    lines += ['```python-signature', label + method['signature'], '```', '']
                if member_path in notes:
                    lines += [notes[member_path], '']
                elif method['doc']:
                    lines += [method['doc'], '']
                elif entry['kind'] == 'class' and method['name'] in ('do', 'undo'):
                    lines += [('Apply this command through the command stack so history and validation are coordinated.'
                               if method['name'] == 'do' else 'Reverse this command through history; direct calls bypass history coordination.'), '']
                else:
                    lines += ['Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.', '']
                lines += [f"Source: `{module['source']}:{method['line']}`.", '']
    missing = notes.keys() - known_paths
    if missing:
        raise ValueError(f'API notes refer to missing interfaces: {sorted(missing)}')
    return '\n'.join(lines)


def check_examples():
    examples = []
    pattern = re.compile(r'^```python\s*\n(.*?)^```\s*$', re.M | re.S)
    for name in CHAPTERS:
        path = HERE / name
        content = path.read_text()
        for match in pattern.finditer(content):
            examples.append((name, content.count('\n', 0, match.start()) + 1, match.group(1)))
    def run(item):
        name, line, code = item
        env = dict(os.environ)
        env['PYTHONPATH'] = str(ROOT)
        env['PYTHONDONTWRITEBYTECODE'] = '1'
        with tempfile.TemporaryDirectory(prefix='simworld-reference-example-') as tmp:
            env['XDG_CONFIG_HOME'] = str(Path(tmp) / 'config')
            try:
                result = subprocess.run([sys.executable, '-c', code], cwd=tmp, env=env,
                                        capture_output=True, text=True, timeout=60)
                return {'chapter': name, 'line': line, 'passed': result.returncode == 0,
                        'error': (result.stdout + result.stderr)[-5000:] if result.returncode else ''}
            except subprocess.TimeoutExpired:
                return {'chapter': name, 'line': line, 'passed': False, 'error': 'Timed out after 60s'}
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(run, examples))
    (HERE / 'example-verification.json').write_text(json.dumps(results, indent=2) + '\n')
    failures = [r for r in results if not r['passed']]
    print(f'Runnable examples: {len(results)-len(failures)}/{len(results)} passed', flush=True)
    if failures:
        raise RuntimeError(json.dumps(failures, indent=2))
    return len(results)


def render_pdf(inventory, output):
    from markdown_it import MarkdownIt
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer,
                                   PageBreak, Preformatted, LongTable, TableStyle, KeepTogether)
    from reportlab.platypus.tableofcontents import TableOfContents

    font_dir = Path('/usr/share/fonts/truetype/dejavu')
    for name, filename in [('Body','DejaVuSans.ttf'), ('Body-Bold','DejaVuSans-Bold.ttf'),
                           ('Body-Italic','DejaVuSans.ttf'), ('Mono','DejaVuSansMono.ttf'),
                           ('Mono-Bold','DejaVuSansMono-Bold.ttf')]:
        pdfmetrics.registerFont(TTFont(name, str(font_dir / filename)))
    pdfmetrics.registerFontFamily('Body', normal='Body', bold='Body-Bold', italic='Body-Italic', boldItalic='Body-Bold')
    pdfmetrics.registerFontFamily('Mono', normal='Mono', bold='Mono-Bold', italic='Mono', boldItalic='Mono-Bold')
    ink, accent, pale = colors.HexColor('#172B3A'), colors.HexColor('#136F82'), colors.HexColor('#F0F5F7')
    width, height = A4
    styles = {
        'body': ParagraphStyle('body', fontName='Body', fontSize=9.1, leading=13.6, textColor=ink, spaceAfter=7),
        'cell': ParagraphStyle('cell', fontName='Body', fontSize=7.5, leading=11, textColor=ink, spaceAfter=2),
        'code': ParagraphStyle('code', fontName='Mono', fontSize=7.1, leading=10, textColor=ink,
                               backColor=pale, borderPadding=7, spaceBefore=3, spaceAfter=8),
        'h1': ParagraphStyle('h1', fontName='Body-Bold', fontSize=23, leading=29, textColor=ink,
                             spaceBefore=10, spaceAfter=18, keepWithNext=True),
        'h2': ParagraphStyle('h2', fontName='Body-Bold', fontSize=14, leading=19, textColor=accent,
                             spaceBefore=16, spaceAfter=9, keepWithNext=True),
        'h3': ParagraphStyle('h3', fontName='Body-Bold', fontSize=11, leading=15, textColor=ink,
                             spaceBefore=12, spaceAfter=6, keepWithNext=True),
        'h4': ParagraphStyle('h4', fontName='Body-Bold', fontSize=9.4, leading=13, textColor=accent,
                             spaceBefore=9, spaceAfter=5, keepWithNext=True),
        'cover': ParagraphStyle('cover', fontName='Body-Bold', fontSize=36, leading=44, textColor=ink, spaceAfter=20),
    }
    def esc(text):
        return html.escape(text).replace('\n', ' ')
    def inline(token):
        if token.children is None:
            return esc(token.content)
        parts = []
        link_stack = []
        for child in token.children:
            t = child.type
            if t == 'text': parts.append(esc(child.content))
            elif t == 'code_inline': parts.append('<font name="Mono" size="8">' + esc(child.content) + '</font>')
            elif t in ('softbreak', 'hardbreak'): parts.append(' ' if t == 'softbreak' else '<br/>')
            elif t == 'strong_open': parts.append('<b>')
            elif t == 'strong_close': parts.append('</b>')
            elif t == 'em_open': parts.append('<i>')
            elif t == 'em_close': parts.append('</i>')
            elif t == 'link_open':
                href = child.attrGet('href') or ''
                active = href.startswith(('http://','https://'))
                link_stack.append(active)
                if active:
                    parts.append('<link href="' + html.escape(href, quote=True) + '" color="#136F82">')
            elif t == 'link_close':
                if link_stack.pop(): parts.append('</link>')
            elif t == 'image': parts.append(esc(child.content))
            elif t == 'html_inline': parts.append(esc(child.content))
        return ''.join(parts)
    class ReferenceDoc(BaseDocTemplate):
        def __init__(self, path):
            super().__init__(str(path), pagesize=A4, leftMargin=48, rightMargin=48,
                             topMargin=54, bottomMargin=48, title='simworld — Developer and Public API Reference',
                             author='simworld project', subject='Current implementation, concepts and public interfaces')
            self.section = ''
            frame = Frame(48, 48, width-96, height-102, id='body', leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
            self.addPageTemplates(PageTemplate(id='reference', frames=[frame], onPage=self.decorate))
        def decorate(self, canvas, doc):
            canvas.saveState()
            canvas.setFillColor(accent)
            canvas.rect(0, height-7, width, 7, fill=1, stroke=0)
            if doc.page > 1:
                canvas.setFont('Body', 7.3)
                canvas.setFillColor(ink)
                canvas.drawString(48, height-32, 'simworld  |  Developer reference')
                canvas.drawRightString(width-48, height-32, 'Version ' + inventory['package_version'])
            canvas.setStrokeColor(colors.HexColor('#D2DDE1'))
            canvas.line(48, 36, width-48, 36)
            canvas.setFont('Body', 7.2)
            canvas.setFillColor(ink)
            canvas.drawString(48, 24, 'Current code • ' + inventory['date'])
            canvas.drawRightString(width-48, 24, str(doc.page))
            canvas.restoreState()
        def afterFlowable(self, flowable):
            if isinstance(flowable, Paragraph) and hasattr(flowable, 'ref_level'):
                level, text, key = flowable.ref_level, flowable.getPlainText(), flowable.ref_key
                self.canv.bookmarkPage(key)
                if level <= 2:
                    self.canv.addOutlineEntry(text, key, level, closed=level > 0)
                if level <= 1:
                    self.notify('TOCEntry', (level, text, self.page, key))
                if level == 0:
                    self.section = text
    md = MarkdownIt('commonmark').enable('table')
    story = [Spacer(1, 72), Paragraph('simworld', styles['cover']),
             Paragraph('Developer and<br/>Public API Reference', ParagraphStyle('subtitle', parent=styles['h1'], fontSize=24, leading=32)),
             Spacer(1, 25), Paragraph('ECS • World • Systems • Brains • Actions<br/>Grids • Pathfinding • Persistence • Editor', styles['h2']),
             Spacer(1, 28), Paragraph('A practical guide to the implementation, followed by a generated public interface catalog.', styles['body']),
             Paragraph(f"Version {inventory['package_version']}  |  {inventory['date']}<br/>Python {inventory['python']}  |  NumPy {inventory['numpy']}", styles['body']),
             Spacer(1, 20), Paragraph('Source snapshot: <font name="Mono" size="8">' + inventory['source_digest'][:24] + '</font>', styles['body']),
             PageBreak(), Paragraph('Contents', styles['h1'])]
    toc = TableOfContents()
    toc.levelStyles = [ParagraphStyle('toc0', parent=styles['body'], fontName='Body-Bold', fontSize=10, leading=15, spaceBefore=8),
                       ParagraphStyle('toc1', parent=styles['body'], fontSize=8.4, leading=12, leftIndent=14, spaceBefore=1)]
    story += [toc]
    heading_serial = 0
    for filename in [*CHAPTERS, '04-api-reference.md']:
        tokens = md.parse((HERE / filename).read_text())
        index = 0
        list_stack = []
        while index < len(tokens):
            token = tokens[index]
            if token.type == 'heading_open':
                level = int(token.tag[1:])
                content = tokens[index+1]
                if level == 1:
                    story.append(PageBreak())
                heading_serial += 1
                paragraph = Paragraph(inline(content), styles['h' + str(min(level,4))])
                paragraph.ref_level, paragraph.ref_key = level-1, f'heading-{heading_serial}'
                story.append(paragraph)
                index += 3
                continue
            if token.type in ('bullet_list_open', 'ordered_list_open'):
                list_stack.append({'ordered': token.type == 'ordered_list_open', 'next': int(token.attrGet('start') or 1)})
            elif token.type in ('bullet_list_close', 'ordered_list_close'):
                list_stack.pop()
            elif token.type == 'list_item_open':
                token.meta['prefix'] = (str(list_stack[-1]['next']) + '. ' if list_stack[-1]['ordered'] else '• ')
                if list_stack[-1]['ordered']:
                    list_stack[-1]['next'] += 1
            elif token.type == 'paragraph_open':
                content = tokens[index+1]
                prefix = ''
                if index and tokens[index-1].type == 'list_item_open':
                    prefix = tokens[index-1].meta['prefix']
                style = styles['body']
                if list_stack:
                    style = ParagraphStyle('list-body', parent=style, leftIndent=12*len(list_stack))
                story.append(Paragraph(esc(prefix) + inline(content), style))
                index += 3
                continue
            elif token.type in ('fence', 'code_block'):
                # Physical wrapping preserves the original source in Markdown.
                code = token.content.rstrip('\n')
                max_chars = int((width-110) / pdfmetrics.stringWidth('M','Mono',7.1))
                wrapped = []
                for line in code.splitlines():
                    if len(line) <= max_chars:
                        wrapped.append(line)
                    else:
                        indent = ' ' * min(len(line)-len(line.lstrip())+4, 16)
                        wrapped.extend(textwrap.wrap(line, width=max_chars, subsequent_indent=indent,
                                                    replace_whitespace=False, drop_whitespace=False, break_long_words=True))
                story.append(Preformatted('\n'.join(wrapped), styles['code']))
            elif token.type == 'table_open':
                rows, row = [], []
                index += 1
                while tokens[index].type != 'table_close':
                    cell = tokens[index]
                    if cell.type == 'tr_open': row = []
                    elif cell.type == 'inline': row.append(Paragraph(inline(cell), styles['cell']))
                    elif cell.type == 'tr_close': rows.append(row)
                    index += 1
                if rows:
                    n = len(rows[0])
                    ratios = [0.24,0.28,0.48] if n == 3 else [1/n]*n
                    table = LongTable(rows, colWidths=[(width-96)*v for v in ratios], repeatRows=1, hAlign='LEFT')
                    table.setStyle(TableStyle([
                        ('BACKGROUND',(0,0),(-1,0),pale), ('VALIGN',(0,0),(-1,-1),'TOP'),
                        ('LINEBELOW',(0,0),(-1,0),0.7,accent),
                        ('LINEBELOW',(0,1),(-1,-1),0.25,colors.HexColor('#DFE7EB')),
                        ('LEFTPADDING',(0,0),(-1,-1),6), ('RIGHTPADDING',(0,0),(-1,-1),6),
                        ('TOPPADDING',(0,0),(-1,-1),5), ('BOTTOMPADDING',(0,0),(-1,-1),5)]))
                    story += [table, Spacer(1,8)]
            elif token.type == 'hr':
                story.append(Spacer(1,10))
            index += 1
    ReferenceDoc(output).multiBuild(story)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inventory-only', action='store_true')
    parser.add_argument('--render-only', action='store_true', help='Render existing sources/inventory without importing the model or executing examples.')
    parser.add_argument('--skip-examples', action='store_true')
    parser.add_argument('--output', type=Path, default=ROOT / 'docs/simworld-developer-reference.pdf')
    args = parser.parse_args()
    if args.render_only:
        inventory = json.loads((HERE / 'api-inventory.json').read_text())
        render_pdf(inventory, args.output)
        print(f'PDF: {args.output} ({args.output.stat().st_size:,} bytes)', flush=True)
        return
    inventory = make_inventory()
    (HERE / 'api-inventory.json').write_text(json.dumps(inventory, indent=2, ensure_ascii=False) + '\n')
    (HERE / '04-api-reference.md').write_text(markdown_api(inventory) + '\n')
    print('API inventory:', json.dumps(inventory['counts']), flush=True)
    if not args.skip_examples:
        check_examples()
    if not args.inventory_only:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        render_pdf(inventory, args.output)
        print(f'PDF: {args.output} ({args.output.stat().st_size:,} bytes)', flush=True)


if __name__ == '__main__':
    main()
