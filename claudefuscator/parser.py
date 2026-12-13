"""Parse Luau source into a JSON AST by shelling out to the `luau-ast` CLI.

The `luau-ast` binary ships with Luau (https://github.com/luau-lang/luau). We
look for it in this order:
  1. the --luau-ast path passed on the command line (resolve_luau_ast arg)
  2. $CLAUDEFUSCATOR_LUAU_AST
  3. `luau-ast` on $PATH
"""
import json
import os
import shutil
import subprocess


def resolve_luau_ast(explicit=None):
    cand = explicit or os.environ.get("CLAUDEFUSCATOR_LUAU_AST") or shutil.which("luau-ast")
    if not cand:
        raise FileNotFoundError(
            "could not find `luau-ast`. Pass --luau-ast PATH, set "
            "CLAUDEFUSCATOR_LUAU_AST, or put luau-ast on your PATH."
        )
    if not os.path.isfile(cand) or not os.access(cand, os.X_OK):
        raise FileNotFoundError("luau-ast is not an executable file: %s" % cand)
    return cand


def parse_file(path, luau_ast=None):
    exe = resolve_luau_ast(luau_ast)
    proc = subprocess.run([exe, path], capture_output=True, text=True)
    if proc.returncode != 0:
        # luau-ast prints syntax errors on stderr
        msg = proc.stderr.strip() or proc.stdout.strip() or "luau-ast failed"
        raise SyntaxError(msg)
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as e:
        raise RuntimeError("could not parse luau-ast output as JSON: %s" % e)


def parse_source(source, luau_ast=None):
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".luau", delete=False) as f:
        f.write(source)
        tmp = f.name
    try:
        return parse_file(tmp, luau_ast)
    finally:
        os.unlink(tmp)
