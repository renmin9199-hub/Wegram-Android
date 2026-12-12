"""Shared, local-only sample accounts and helpers for production SQL fixtures."""

import ast
import re


# Owner IDs intentionally share peer and message IDs to expose cross-account writes.
FIRST_OWNER = 101
SECOND_OWNER = 202
SHARED_PEER = 303
OTHER_PEER = 404
MESSAGE_TIME = 1_700_000_000

STRING = r'"(?:\\.|[^"\\])*"'
TERM = re.compile(STRING + r"|[A-Z][A-Z_0-9]*")


def java_string_literals(expression):
    return "".join(ast.literal_eval(item) for item in re.findall(STRING, expression))


def java_sql_constants(source, names):
    assignment = re.compile(r"^\s*private static final String (\w+)\s*=\s*("
                            + r"(?:" + STRING + r'|[^";])+);', re.M)
    expressions = dict(assignment.findall(source))

    def read(name):
        expression = expressions[name].strip()
        position = 0
        parts = []
        for term in TERM.finditer(expression):
            separator = expression[position:term.start()].strip()
            if separator != ("+" if parts else ""):
                raise ValueError(f"Unsupported Java expression for {name}")
            token = term.group()
            parts.append(ast.literal_eval(token) if token.startswith('"') else read(token))
            position = term.end()
        if not parts or expression[position:].strip():
            raise ValueError(f"Unsupported Java expression for {name}")
        return "".join(parts)

    return {name: read(name) for name in names}
