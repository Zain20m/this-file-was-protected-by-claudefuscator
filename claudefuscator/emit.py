"""Assemble the final protected Luau script."""

import os

from .opcodes import NAMES, CANON

_RUNTIME = os.path.join(os.path.dirname(__file__), "runtime.luau")

BANNER = (
    "--// This file was protected by claudefuscator\n"
    "--// https://github.com/Zain20m/this-file-was-protected-by-claudefuscator\n"
    "--// A register VM obfuscator. The original source has been compiled to\n"
    "--// bytecode for the interpreter below; identifiers and structure are gone.\n"
)


def _blob_literal(enc):
    return '"' + "".join("\\x%02x" % b for b in enc) + '"'


def emit(enc, seed, opperm):
    with open(_RUNTIME, "r", encoding="utf-8") as f:
        body = f.read()

    op_lines = []
    for name in NAMES:
        op_lines.append("local OP_%s = %d" % (name, opperm[CANON[name]]))

    parts = [
        BANNER,
        "\n".join(op_lines),
        "local __CF_SEED = %d" % (seed & 0xFFFFFFFF),
        "local __CF_BLOB = %s" % _blob_literal(enc),
        "",
        body,
    ]
    return "\n".join(parts)
