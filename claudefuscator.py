#!/usr/bin/env python3
"""claudefuscator CLI.

    python3 claudefuscator.py input.luau -o output.luau [--seed N] [--luau-ast PATH]

Needs the `luau-ast` binary (ships with Luau) to parse. Find it via --luau-ast,
the CLAUDEFUSCATOR_LUAU_AST env var, or PATH.
"""
import argparse
import sys

from claudefuscator import obfuscate_file


def main(argv=None):
    ap = argparse.ArgumentParser(description="Register VM obfuscator for Luau.")
    ap.add_argument("input", help="input .luau/.lua file")
    ap.add_argument("-o", "--output", help="output file (default: stdout)")
    ap.add_argument("--seed", type=int, default=None,
                    help="build seed (default: random). Same seed + input = same output.")
    ap.add_argument("--luau-ast", default=None, help="path to the luau-ast binary")
    args = ap.parse_args(argv)

    try:
        out = obfuscate_file(args.input, seed=args.seed, luau_ast=args.luau_ast)
    except Exception as e:
        print("claudefuscator: %s: %s" % (type(e).__name__, e), file=sys.stderr)
        return 1

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(out)
    else:
        sys.stdout.write(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
