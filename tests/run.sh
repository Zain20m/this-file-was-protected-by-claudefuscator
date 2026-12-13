#!/bin/bash
# Correctness harness: for every tests/corpus/*.luau, run the original and the
# obfuscated version under luau and diff their stdout. Also compile-checks the
# obfuscated output. Exit non-zero if any sample differs or fails.
#
# Needs `luau` and `luau-ast`. Point at them with LUAU / LUAU_AST, or put them
# on PATH. Set SEEDS to try several build seeds per sample (default "1").
set -u
here="$(cd "$(dirname "$0")" && pwd)"
root="$(dirname "$here")"
LUAU="${LUAU:-luau}"
LUAU_AST="${LUAU_AST:-luau-ast}"
export CLAUDEFUSCATOR_LUAU_AST="$LUAU_AST"
SEEDS="${SEEDS:-1}"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

pass=0; fail=0
for src in "$here"/corpus/*.luau; do
  name="$(basename "$src")"
  if ! "$LUAU" "$src" > "$tmp/orig.txt" 2>&1; then
    echo "SKIP  $name (original does not run under luau)"; continue
  fi
  for seed in $SEEDS; do
    out="$tmp/$name.$seed.luau"
    if ! python3 "$root/claudefuscator.py" "$src" --seed "$seed" -o "$out" 2>"$tmp/err.txt"; then
      echo "FAIL  $name seed=$seed (obfuscation error)"; cat "$tmp/err.txt"; fail=$((fail+1)); continue
    fi
    if ! "$LUAU" "$out" > "$tmp/obf.txt" 2>&1; then
      echo "FAIL  $name seed=$seed (obfuscated does not run)"; cat "$tmp/obf.txt"; fail=$((fail+1)); continue
    fi
    if diff -q "$tmp/orig.txt" "$tmp/obf.txt" >/dev/null; then
      pass=$((pass+1))
    else
      echo "FAIL  $name seed=$seed (output differs)"; diff "$tmp/orig.txt" "$tmp/obf.txt" | head -20; fail=$((fail+1))
    fi
  done
done
echo "-----------------------------------------"
echo "pass=$pass fail=$fail"
[ "$fail" -eq 0 ]
