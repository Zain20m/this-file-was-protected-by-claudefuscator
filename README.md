# this-file-was-protected-by-claudefuscator

**claudefuscator** is a VM-based obfuscator for [Luau](https://luau.org/). It
compiles a Luau script to bytecode for a small custom register virtual machine,
encrypts that bytecode, and emits a single `.luau` file that carries the VM plus
the encrypted program. The original identifiers, structure, and string
constants are gone from the output; what ships is an interpreter and an opaque
blob.

```
--// This file was protected by claudefuscator
local OP_MOVE = 18
local OP_LOADK = 34
...
local __CF_SEED = 123
local __CF_BLOB = "\x7a\xc4\x19\x05..."   -- the whole program, encrypted
...the VM...
```

Running that file produces exactly the same output as running the original.

## How it works

The pipeline is four stages:

1. **Parse** — the source is parsed into a JSON AST with the `luau-ast` CLI
   (ships with Luau), so claudefuscator never has to carry its own parser.
2. **Compile** (`claudefuscator/compiler.py`) — the AST is compiled to bytecode
   for a register VM in the spirit of Lua 5.1. Each function becomes a *proto*
   (bytecode, constants, child protos, upvalue descriptors). Locals live in
   registers; locals that a nested function captures are boxed in one-slot
   "cells" so closures share them, exactly like real upvalues. Multiple
   results, varargs, and the "up to top" call/return positions are all handled.
3. **Serialize + encrypt** (`claudefuscator/serialize.py`) — the proto tree is
   flattened to a byte stream (LEB128 integers, zig-zag signed operands,
   8-byte doubles). Every build renumbers the opcodes with a seeded permutation
   and XORs the whole stream with a `xorshift32` keystream keyed by the build.
   Two builds of the same script share no bytes.
4. **Emit** (`claudefuscator/emit.py`) — the VM runtime (`runtime.luau`) is
   written out with the per-build opcode constants, the keystream seed, and the
   encrypted blob rendered as `\xHH` escapes.

The VM (`claudefuscator/runtime.luau`) decrypts the blob, parses the protos, and
interprets them. Calls use native Lua calls, so VM closures and host functions
(`print`, `table.*`, metamethods, `__call`, …) are invoked uniformly and all
metamethods work for free.

## Usage

```sh
# needs the luau-ast binary on PATH, or pass --luau-ast / set CLAUDEFUSCATOR_LUAU_AST
python3 claudefuscator.py input.luau -o output.luau
python3 claudefuscator.py input.luau -o output.luau --seed 1234   # reproducible build
```

Same `--seed` + same input gives byte-identical output; omit `--seed` for a
random build each time.

## What is supported

The full core of the language:

- locals, multiple assignment, compound assignment (`+=`, `..=`, …), globals
- functions: named, local, anonymous, and methods (`function t:m()` with implicit
  `self`); closures and upvalues; varargs and multiple return values
- plain and method calls, including multi-value argument/return positions
- tables: array, record, and `[expr]` keys, with trailing multi-value fields
- every arithmetic / floor-div / concat / comparison / logical / unary operator,
  and all metamethods (handled natively by the VM)
- `if` / `elseif` / `else`, `while`, `repeat … until`, numeric `for`, generic
  `for … in`, `break`, `continue`, `do … end`
- `if a then b else c` expressions and string interpolation (`` `x {y}` ``)

Type annotations and `type` declarations are stripped (they have no runtime
effect). Anything the compiler does not understand raises a clear error instead
of producing a wrong program.

## Limitations

- **Speed.** The output runs through an interpreter written in Luau, so it is
  far slower than the original (expect ~50× on tight numeric loops). This is a
  protection tool, not a performance tool.
- **Size.** Every output embeds the VM (~11 KB) plus the encrypted program.
- **Globals** are read and written through the running environment
  (`getfenv(0)`), which is how the standard `luau` CLI exposes globals.
- This is obfuscation, not encryption of secrets: a determined analyst with the
  file can still recover behaviour by reversing the VM. It raises the cost of
  reading your script; it does not make it impossible. Do not ship real secrets
  (keys, tokens) inside a script and assume they are hidden.

## Testing

`tests/run.sh` obfuscates every script in `tests/corpus/`, runs the original and
the obfuscated version under `luau`, and diffs their output (across several
build seeds). It is the correctness gate.

```sh
LUAU=/path/to/luau LUAU_AST=/path/to/luau-ast SEEDS="1 2 3 4 5" bash tests/run.sh
```

The corpus covers basics and operators, control flow, functions and varargs,
closures and shared upvalues, tables and OOP, strings and math, operator
metamethods, and number/vararg edge cases.

## License

MIT. See [LICENSE](LICENSE).
