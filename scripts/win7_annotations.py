"""Lower runtime type expressions for the CPython 3.8 distribution."""
import ast
import re


GENERIC_TYPES = {
    'dict': 'Dict', 'list': 'List', 'set': 'Set', 'tuple': 'Tuple',
    'frozenset': 'FrozenSet', 'type': 'Type', 'Counter': 'Counter',
    'deque': 'Deque', 'Mapping': 'Mapping', 'MutableMapping': 'MutableMapping',
    'Sequence': 'Sequence', 'Iterable': 'Iterable', 'Iterator': 'Iterator',
    'Callable': 'Callable', 'Awaitable': 'Awaitable', 're.Pattern': 'Pattern', 're.Match': 'Match',
}


class LegacyTypes(ast.NodeTransformer):
    def visit_BinOp(self, node):
        if not isinstance(node.op, ast.BitOr):
            return self.generic_visit(node)
        members = []

        def collect(member):
            if isinstance(member, ast.BinOp) and isinstance(member.op, ast.BitOr):
                collect(member.left)
                collect(member.right)
            else:
                members.append(self.visit(member))

        collect(node)
        return ast.Subscript(value=self.typing('Union'), slice=ast.Tuple(elts=members))

    def visit_Subscript(self, node):
        generic = GENERIC_TYPES.get(ast.unparse(node.value))
        if generic:
            node.value = self.typing(generic)
        return self.generic_visit(node)

    @staticmethod
    def typing(name):
        return ast.Attribute(value=ast.Name(id='_win7_typing'), attr=name)


def type_expressions(tree):
    for node in ast.walk(tree):
        if isinstance(node, (ast.arg, ast.AnnAssign)) and node.annotation is not None:
            yield node.annotation
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.returns is not None:
            yield node.returns
    for node in tree.body:
        if isinstance(node, ast.Assign) and (
            isinstance(node.value, ast.Subscript) and ast.unparse(node.value.value) == 'Annotated'
            or any(isinstance(target, ast.Name) and target.id == 'NumberCitation' for target in node.targets)
        ):
            yield node.value


def lower_types(source):
    """Keep executable code and existing line locations in the copied bundle."""
    tree = ast.parse(source)
    lines = source.encode('utf-8').splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    changes = []
    for node in type_expressions(tree):
        replacement = ast.unparse(LegacyTypes().visit(ast.parse(ast.unparse(node), mode='eval').body))
        if '_win7_typing.' not in replacement:
            continue
        start = offsets[node.lineno - 1] + node.col_offset
        end = offsets[node.end_lineno - 1] + node.end_col_offset
        extra_lines = node.end_lineno - node.lineno
        if extra_lines:
            replacement = '(' + replacement + '\n' * extra_lines + ')'
        changes.append((start, end, replacement.encode('utf-8')))
    if changes:
        prefix = 1 if ast.get_docstring(tree, clean=False) is not None else 0
        while prefix < len(tree.body) and getattr(tree.body[prefix], 'module', None) == '__future__':
            prefix += 1
        index = tree.body[prefix].lineno - 1
        if index and not lines[index - 1].strip():
            changes.append((offsets[index - 1], offsets[index], b'import typing as _win7_typing\n'))
        else:
            changes.append((offsets[index], offsets[index], b'import typing as _win7_typing\n'))
    encoded = source.encode('utf-8')
    for start, end, replacement in sorted(changes, reverse=True):
        encoded = encoded[:start] + replacement + encoded[end:]
    return re.sub(r'^from typing import (Annotated\b.*)$', r'from typing_extensions import \1',
                  encoded.decode('utf-8'), flags=re.MULTILINE)
