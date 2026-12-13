"""claudefuscator - a register VM obfuscator for Luau."""
import random

from . import parser, compiler, serialize, emit

__version__ = "0.1.0"


def obfuscate_source(source, seed=None, luau_ast=None):
    ast = parser.parse_source(source, luau_ast=luau_ast)
    return _run(ast, seed)


def obfuscate_file(path, seed=None, luau_ast=None):
    ast = parser.parse_file(path, luau_ast=luau_ast)
    return _run(ast, seed)


def _run(ast, seed):
    if seed is None:
        seed = random.randrange(1, 0xFFFFFFFF)
    rng = random.Random(seed)
    proto = compiler.Compiler().compile_program(ast)
    opperm = serialize.make_opperm(rng)
    key = rng.randrange(1, 0xFFFFFFFF)
    enc = serialize.serialize(proto, key, opperm)
    return emit.emit(enc, key, opperm)
