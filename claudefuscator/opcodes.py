"""Opcode table for the claudefuscator VM.

Canonical opcode names and their numeric ids. The numeric ids here are only the
*internal* canonical order; every build renumbers them with a seeded permutation
(see serialize.py), so the ids that actually appear in an emitted script differ
from build to build. The compiler and the VM template both refer to opcodes by
name, never by a hard-coded number.

The VM is register based, in the spirit of Lua 5.1. Operands are called A, B, C.
Unless stated otherwise an operand that names a register holds a plain value.
"Captured" locals (locals referenced by a nested function) live in a one-slot
cell table instead; the compiler emits CELL* ops for those.
"""

# name -> (nargs_used, doc). nargs_used is how many of A,B,C are meaningful;
# it is informational only.
OPCODES = [
    # data movement
    ("MOVE",      "R[A] = R[B]"),
    ("LOADK",     "R[A] = K[B]"),
    ("LOADBOOL",  "R[A] = (B ~= 0)"),
    ("LOADNIL",   "R[A], R[A+1], ..., R[B] = nil  (B is last reg, inclusive)"),
    ("LOADVARG",  "R[A], ..., R[A+B-2] = ... ; B==0 -> all varargs, set top"),

    # globals / environment
    ("GETGLOBAL", "R[A] = ENV[K[B]]"),
    ("SETGLOBAL", "ENV[K[B]] = R[A]"),

    # upvalues (always cells)
    ("GETUPVAL",  "R[A] = UP[B][1]"),
    ("SETUPVAL",  "UP[B][1] = R[A]"),

    # cells (captured locals)
    ("MKCELL",    "R[A] = new cell"),
    ("CELLGET",   "R[A] = R[B][1]"),
    ("CELLSET",   "R[A][1] = R[B]"),

    # tables
    ("NEWTABLE",  "R[A] = {}"),
    ("GETTABLE",  "R[A] = R[B][R[C]]"),
    ("SETTABLE",  "R[A][R[B]] = R[C]"),
    ("SETLIST",   "R[A][B + i] = R[A+1+i] for i in 0..C-1 ; C==0 -> up to top"),
    ("SELF",      "R[A+1] = R[B]; R[A] = R[B][R[C]]"),

    # arithmetic / concat (binary)
    ("ADD",       "R[A] = R[B] + R[C]"),
    ("SUB",       "R[A] = R[B] - R[C]"),
    ("MUL",       "R[A] = R[B] * R[C]"),
    ("DIV",       "R[A] = R[B] / R[C]"),
    ("MOD",       "R[A] = R[B] % R[C]"),
    ("POW",       "R[A] = R[B] ^ R[C]"),
    ("IDIV",      "R[A] = R[B] // R[C]"),
    ("CONCAT",    "R[A] = R[B] .. R[C]"),

    # unary
    ("UNM",       "R[A] = -R[B]"),
    ("NOT",       "R[A] = not R[B]"),
    ("LEN",       "R[A] = #R[B]"),

    # comparisons (produce booleans)
    ("EQ",        "R[A] = (R[B] == R[C])"),
    ("LT",        "R[A] = (R[B] < R[C])"),
    ("LE",        "R[A] = (R[B] <= R[C])"),

    # control flow
    ("JMP",       "pc += sBx (stored in B)"),
    ("JMPIF",     "if truthy(R[A]) then pc += sBx (stored in C)"),
    ("JMPIFNOT",  "if not truthy(R[A]) then pc += sBx (stored in C)"),

    # calls
    ("CALL",      "R[A](R[A+1..A+B-1]) -> R[A..A+C-2]; B==0 use top; C==0 multret"),
    ("RETURN",    "return R[A..A+B-2]; B==0 -> up to top; B==1 -> no values"),

    # closures
    ("CLOSURE",   "R[A] = closure(protos[B]) binding upvalues per proto.upvals"),

    # numeric for
    ("FORPREP",   "R[A] -= R[A+2]; pc += sBx (stored in B)"),
    ("FORLOOP",   "R[A] += R[A+2]; if in range pc += sBx (stored in B)"),

    # generic for
    ("TFORLOOP",  "call R[A](R[A+1],R[A+2]) -> R[A+3..A+2+C]; if R[A+3]~=nil: "
                  "R[A+2]=R[A+3], pc += sBx (stored in B)"),
]

NAMES = [n for n, _ in OPCODES]
CANON = {n: i for i, n in enumerate(NAMES)}  # name -> canonical id
NUM_OPCODES = len(NAMES)
