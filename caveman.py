#!/usr/bin/env python3
"""
caveman.py — compress code to pure logic before feeding to LLMs.
Strips docstrings, comments, blank lines, type annotations.
Shows compression ratio. Skips noise dirs.
"""

import ast
import sys
import os
import json
import argparse

SKIP_DIRS = {'.git', '__pycache__', 'node_modules', '.venv', 'venv', '.mypy_cache', 'dist', 'build', '.tox'}
SUPPORTED = {'.py', '.js', '.ts', '.go', '.sh', '.json'}


def strip_type_annotations(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            node.returns = None
            for arg in node.args.args + node.args.posonlyargs + node.args.kwonlyargs:
                arg.annotation = None
            if node.args.vararg:
                node.args.vararg.annotation = None
            if node.args.kwarg:
                node.args.kwarg.annotation = None
        elif isinstance(node, ast.AnnAssign):
            pass  # handled by parent
    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign) and node.value:
            node.annotation = ast.Constant(value='_')


def compress_python(source, strip_types=False):
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)):
            if (node.body and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)):
                node.body.pop(0)
                if not node.body:
                    node.body.append(ast.Pass())
    if strip_types:
        strip_type_annotations(tree)
    ast.fix_missing_locations(tree)
    text = ast.unparse(tree)
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    return ' '.join(lines)


def compress_generic(source):
    lines = []
    for line in source.splitlines():
        stripped = line.split('#')[0].split('//')[0].strip()
        if stripped:
            lines.append(stripped)
    return ' '.join(lines)


def compress_json(source):
    try:
        obj = json.loads(source)
        return json.dumps(obj, separators=(',', ':'))
    except json.JSONDecodeError:
        return compress_generic(source)


def compress_file(path, strip_types=False):
    _, ext = os.path.splitext(path)
    try:
        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            source = f.read()
    except OSError:
        return None, 0, 0
    original = len(source)
    if ext == '.py':
        try:
            compressed = compress_python(source, strip_types)
        except SyntaxError:
            compressed = compress_generic(source)
    elif ext == '.json':
        compressed = compress_json(source)
    else:
        compressed = compress_generic(source)
    return compressed, original, len(compressed)


def main():
    parser = argparse.ArgumentParser(description='Compress code to dense logic stream')
    parser.add_argument('target', help='File or directory to compress')
    parser.add_argument('--strip-types', action='store_true', help='Also strip Python type annotations')
    parser.add_argument('--stats', action='store_true', help='Show per-file compression ratios')
    parser.add_argument('--output', help='Write output to file instead of stdout')
    args = parser.parse_args()

    out_parts = []
    total_orig = 0
    total_comp = 0

    if os.path.isfile(args.target):
        compressed, orig, comp = compress_file(args.target, args.strip_types)
        if compressed:
            out_parts.append(compressed)
            total_orig, total_comp = orig, comp
            if args.stats:
                ratio = (1 - comp / orig) * 100 if orig else 0
                print(f"[{os.path.basename(args.target)}] {orig:,} → {comp:,} chars ({ratio:.1f}% reduction)",
                      file=sys.stderr)
    elif os.path.isdir(args.target):
        for root, dirs, files in os.walk(args.target):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for fname in sorted(files):
                _, ext = os.path.splitext(fname)
                if ext not in SUPPORTED:
                    continue
                path = os.path.join(root, fname)
                compressed, orig, comp = compress_file(path, args.strip_types)
                if compressed:
                    rel = os.path.relpath(path, args.target)
                    out_parts.append(f"--- {rel} ---")
                    out_parts.append(compressed)
                    total_orig += orig
                    total_comp += comp
                    if args.stats:
                        ratio = (1 - comp / orig) * 100 if orig else 0
                        print(f"[{rel}] {orig:,} → {comp:,} ({ratio:.1f}%)", file=sys.stderr)
    else:
        print(f"Error: {args.target} not found", file=sys.stderr)
        sys.exit(1)

    if args.stats and total_orig:
        ratio = (1 - total_comp / total_orig) * 100
        print(f"\nTOTAL: {total_orig:,} → {total_comp:,} chars ({ratio:.1f}% reduction)", file=sys.stderr)

    output = '\n'.join(out_parts)
    if args.output:
        with open(args.output, 'w') as f:
            f.write(output)
        print(f"Written to {args.output}", file=sys.stderr)
    else:
        print(output)


if __name__ == '__main__':
    main()
