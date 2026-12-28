"""CLI команда для автогенерации API документации из docstrings."""

import ast
import contextlib
from pathlib import Path

import click


def _extract_module_docs(file_path: Path) -> dict:
    """
    Извлечь документацию из Python-файла через AST.

    :param file_path: Путь к .py файлу. Type: Path
    :return: Словарь с module_doc, classes, functions. Type: dict
    """
    source = file_path.read_text(encoding='utf-8')
    tree = ast.parse(source)

    result = {
        'module_doc': ast.get_docstring(tree) or '',
        'classes': [],
        'functions': [],
    }

    for node in ast.iter_child_nodes(tree):
        if isinstance(node, ast.ClassDef):
            cls_info = {
                'name': node.name,
                'doc': ast.get_docstring(node) or '',
                'methods': [],
            }
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and (
                    not item.name.startswith('_') or item.name == '__init__'
                ):
                    cls_info['methods'].append(
                        {
                            'name': item.name,
                            'doc': ast.get_docstring(item) or '',
                            'args': _format_args(item.args),
                        }
                    )
            result['classes'].append(cls_info)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not node.name.startswith('_'):
                result['functions'].append(
                    {
                        'name': node.name,
                        'doc': ast.get_docstring(node) or '',
                        'args': _format_args(node.args),
                    }
                )

    return result


def _format_args(args: ast.arguments) -> str:
    """
    Форматировать аргументы функции в строку.

    :param args: AST arguments node. Type: ast.arguments
    :return: Строка аргументов. Type: str
    """
    parts = []
    num_args = len(args.args)
    num_defaults = len(args.defaults)
    default_offset = num_args - num_defaults

    for i, arg in enumerate(args.args):
        if arg.arg in ('self', 'cls'):
            continue
        name = arg.arg
        if arg.annotation:
            name += f': {ast.unparse(arg.annotation)}'
        default_idx = i - default_offset
        if 0 <= default_idx < len(args.defaults):
            with contextlib.suppress(Exception):
                name += f' = {ast.unparse(args.defaults[default_idx])}'
        parts.append(name)

    if args.vararg:
        parts.append(f'*{args.vararg.arg}')
    if args.kwarg:
        parts.append(f'**{args.kwarg.arg}')

    return ', '.join(parts)


def generate_api_docs(package_dir: str | None = None) -> str:
    """
    Генерация API документации из docstrings всех модулей unfpy.

    :param package_dir: Путь к пакету unfpy. Type: str or None
    :return: Markdown-строка с API reference. Type: str
    """
    if package_dir is None:
        package_dir = str(Path(__file__).parent.parent)

    root = Path(package_dir)
    lines = ['# API Reference (auto-generated)', '', '']

    packages = {}
    for py_file in sorted(root.rglob('*.py')):
        if py_file.name in ('__init__.py', '__main__.py'):
            continue
        rel = py_file.relative_to(root)
        if str(rel).startswith('cli'):
            continue

        pkg = str(rel.parent).replace('\\', '/')
        pkg = 'unfpy' if pkg == '.' else f'unfpy/{pkg}'

        packages.setdefault(pkg, []).append(py_file)

    for pkg_name in sorted(packages):
        lines.append(f'## {pkg_name}')
        lines.append('')

        for py_file in packages[pkg_name]:
            full_module = 'unfpy.' + str(py_file.relative_to(root)).replace('\\', '.').replace('/', '.')[:-3]

            try:
                docs = _extract_module_docs(py_file)
            except SyntaxError:
                continue

            if not docs['classes'] and not docs['functions']:
                continue

            lines.append(f'### {full_module}')
            lines.append('')
            if docs['module_doc']:
                lines.append(docs['module_doc'])
                lines.append('')

            for cls in docs['classes']:
                lines.append(f'#### class `{cls["name"]}`')
                lines.append('')
                if cls['doc']:
                    lines.append(cls['doc'])
                    lines.append('')
                for method in cls['methods']:
                    sig = f'`{method["name"]}({method["args"]})`'
                    lines.append(f'- {sig}')
                    if method['doc']:
                        for doc_line in method['doc'].split('\n'):
                            doc_line = doc_line.strip()
                            if doc_line:
                                lines.append(f'  {doc_line}')
                    lines.append('')

            for func in docs['functions']:
                sig = f'`{func["name"]}({func["args"]})`'
                lines.append(f'#### {sig}')
                lines.append('')
                if func['doc']:
                    lines.append(func['doc'])
                    lines.append('')

    return '\n'.join(lines)


@click.command('docs')
@click.option('--output', '-o', default='docs/api_reference_generated.md', help='Путь для сохранения файла.')
def docs(output):
    """Генерация API документации из docstrings."""
    md = generate_api_docs()
    out_path = Path(output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(md, encoding='utf-8')
    click.echo(f'API docs saved: {output} ({len(md)} bytes)')
