"""Compile a Luau AST (from luau-ast JSON) into claudefuscator VM bytecode.

The VM is register based (Lua 5.1 flavoured). Each function becomes a Proto.
Low, contiguous registers hold locals; temporaries sit above them. Expressions
evaluate onto the top of that register stack. Locals that a nested function
captures live in one-slot cell tables so closures share them; capture is
decided up front by a static pass.

Supported: locals / multiple + compound assignment, globals, functions (named,
local, anonymous, methods with implicit self), closures + upvalues, varargs and
multiple results, plain and method calls, tables (array / record / general,
trailing multi-value), indexing, every arithmetic / concat / comparison /
logical / unary operator, string interpolation, if / while / repeat / numeric
for / generic for / break / continue / do blocks, and `if a then b else c`.

Anything else raises CompileError rather than miscompiling.
"""

from .opcodes import CANON

MULTI = ("AstExprCall", "AstExprVarargs")

BINOP = {
    "Add": "ADD", "Sub": "SUB", "Mul": "MUL", "Div": "DIV",
    "FloorDiv": "IDIV", "Mod": "MOD", "Pow": "POW", "Concat": "CONCAT",
}


class CompileError(Exception):
    pass


class Proto:
    def __init__(self, name="?"):
        self.name = name
        self.code = []
        self.consts = []
        self._kmap = {}
        self.protos = []
        self.numparams = 0
        self.is_vararg = False
        self.upvals = []          # ('local', reg) | ('upval', idx)
        self.maxstack = 2

    def k(self, value):
        if value is None:
            key = ("nil", None)
        elif isinstance(value, bool):
            key = ("bool", value)
        elif isinstance(value, (int, float)):
            key = ("num", float(value))
        elif isinstance(value, str):
            key = ("str", value)
        else:
            raise CompileError("bad constant %r" % (value,))
        if key in self._kmap:
            return self._kmap[key]
        i = len(self.consts)
        self.consts.append(value)
        self._kmap[key] = i
        return i


class Block:
    def __init__(self, nactive, is_loop):
        self.nactive = nactive
        self.is_loop = is_loop
        self.breaks = []
        self.continues = []


class FuncState:
    def __init__(self, parent, proto):
        self.parent = parent
        self.proto = proto
        self.freereg = 0
        self.nactive = 0
        self.active = []
        self.blocks = []
        self.upnames = []         # parallel to proto.upvals: lid per upvalue


class Compiler:
    def __init__(self):
        self.captured = set()

    # ===== entry ==========================================================
    def compile_program(self, ast):
        self._analyze_captures(ast)
        proto = Proto("main")
        proto.is_vararg = True
        self.fs = FuncState(None, proto)
        self._enter(is_loop=False)
        for st in ast["root"]["body"]:
            self._stat(st)
        self._leave()
        self._emit("RETURN", 0, 1, 0)
        return proto

    # ===== capture analysis ===============================================
    def _analyze_captures(self, ast):
        owner = {}
        counter = [0]

        def declare(lid, fn):
            owner[lid] = fn

        def reference(lid, fn):
            o = owner.get(lid)
            if o is not None and o != fn:
                self.captured.add(lid)

        def walk(node, fn):
            if isinstance(node, list):
                for x in node:
                    walk(x, fn)
                return
            if not isinstance(node, dict):
                return
            t = node.get("type")
            if t == "AstExprFunction":
                counter[0] += 1
                myfn = counter[0]
                if node.get("self"):
                    declare(node["self"]["location"], myfn)
                for a in node.get("args", []):
                    declare(a["location"], myfn)
                walk(node.get("body"), myfn)
                return
            if t == "AstStatLocal":
                walk(node.get("values"), fn)
                for v in node["vars"]:
                    declare(v["location"], fn)
                return
            if t == "AstStatLocalFunction":
                declare(node["name"]["location"], fn)
                walk(node.get("func"), fn)
                return
            if t == "AstStatFor":
                walk(node.get("from"), fn)
                walk(node.get("to"), fn)
                walk(node.get("step"), fn)
                declare(node["var"]["location"], fn)
                walk(node.get("body"), fn)
                return
            if t == "AstStatForIn":
                walk(node.get("values"), fn)
                for v in node["vars"]:
                    declare(v["location"], fn)
                walk(node.get("body"), fn)
                return
            if t == "AstExprLocal":
                reference(node["local"]["location"], fn)
                return
            for v in node.values():
                walk(v, fn)

        walk(ast["root"]["body"], 0)

    # ===== low level ======================================================
    def _emit(self, op, a=0, b=0, c=0):
        self.fs.proto.code.append([CANON[op], a, b, c])
        return len(self.fs.proto.code) - 1

    def _pc(self):
        return len(self.fs.proto.code)

    def _patch(self, pc, target, slot):
        self.fs.proto.code[pc][slot] = target - (pc + 1)

    # jump offset lives in field b (index 2) for JMP/FOR*/TFOR*, and in field
    # c (index 3) for the conditional jumps.
    _JMP_C = {CANON["JMPIF"], CANON["JMPIFNOT"]}

    def _patch_jump(self, pc, target=None):
        if target is None:
            target = self._pc()
        op = self.fs.proto.code[pc][0]
        slot = 3 if op in self._JMP_C else 2
        self.fs.proto.code[pc][slot] = target - (pc + 1)

    def _reserve(self, n=1):
        r = self.fs.freereg
        self.fs.freereg += n
        if self.fs.freereg > self.fs.proto.maxstack:
            self.fs.proto.maxstack = self.fs.freereg
        return r

    def _settop(self, reg):
        self.fs.freereg = reg

    # ===== scopes =========================================================
    def _enter(self, is_loop=False):
        b = Block(self.fs.nactive, is_loop)
        self.fs.blocks.append(b)
        return b

    def _leave(self):
        b = self.fs.blocks.pop()
        while self.fs.active and self.fs.active[-1]["reg"] >= b.nactive:
            self.fs.active.pop()
        self.fs.nactive = b.nactive
        self.fs.freereg = b.nactive
        return b

    def _new_local(self, lid, name):
        reg = self.fs.nactive
        self.fs.nactive += 1
        if self.fs.nactive > self.fs.proto.maxstack:
            self.fs.proto.maxstack = self.fs.nactive
        self.fs.freereg = self.fs.nactive
        ent = {"lid": lid, "reg": reg, "captured": lid in self.captured, "name": name}
        self.fs.active.append(ent)
        return ent

    def _find_local(self, fs, lid):
        for v in reversed(fs.active):
            if v["lid"] == lid:
                return v
        return None

    def _resolve_upval(self, fs, lid):
        for i, d in enumerate(fs.upnames):
            if d == lid:
                return i
        if fs.parent is None:
            return None
        loc = self._find_local(fs.parent, lid)
        if loc is not None:
            fs.proto.upvals.append(("local", loc["reg"]))
            fs.upnames.append(lid)
            return len(fs.proto.upvals) - 1
        pidx = self._resolve_upval(fs.parent, lid)
        if pidx is None:
            return None
        fs.proto.upvals.append(("upval", pidx))
        fs.upnames.append(lid)
        return len(fs.proto.upvals) - 1

    # ===== statements =====================================================
    def _stat(self, st):
        m = getattr(self, "_st_" + st["type"], None)
        if m is None:
            raise CompileError("unsupported statement: %s" % st["type"])
        m(st)

    def _st_AstStatBlock(self, st):
        self._enter()
        for s in st["body"]:
            self._stat(s)
        self._leave()

    def _st_AstStatTypeAlias(self, st):
        pass  # type declarations have no runtime effect

    def _st_AstStatTypeFunction(self, st):
        pass

    def _st_AstStatExpr(self, st):
        e = st["expr"]
        if e["type"] != "AstExprCall":
            raise CompileError("expression statement must be a call")
        base = self.fs.freereg
        self._call(e, 0)        # zero results wanted
        self._settop(base)

    def _st_AstStatLocal(self, st):
        vars_ = st["vars"]
        base = self.fs.freereg
        self._exprlist(st.get("values", []), len(vars_), base)
        # the values now sit in base .. base+len-1; make them locals
        ents = []
        for i, v in enumerate(vars_):
            ent = self._new_local(v["location"], v["name"])
            ents.append(ent)
        # box captured ones in place
        for ent in ents:
            if ent["captured"]:
                self._box_in_place(ent["reg"])

    def _box_in_place(self, reg):
        scratch = self.fs.freereg
        if scratch >= self.fs.proto.maxstack:
            self.fs.proto.maxstack = scratch + 1
        self._emit("MOVE", scratch, reg, 0)
        self._emit("MKCELL", reg, 0, 0)
        self._emit("CELLSET", reg, scratch, 0)

    def _st_AstStatLocalFunction(self, st):
        ent = self._new_local(st["name"]["location"], st["name"]["name"])
        if ent["captured"]:
            self._emit("MKCELL", ent["reg"], 0, 0)
        tmp = self.fs.freereg
        self._closure(st["func"], tmp)
        if ent["captured"]:
            self._emit("CELLSET", ent["reg"], tmp, 0)
        else:
            self._emit("MOVE", ent["reg"], tmp, 0)
        self._settop(self.fs.nactive)

    def _st_AstStatFunction(self, st):
        # function name(...) ... end  where name is a global / local / index chain
        base = self.fs.freereg
        self._closure(st["func"], base)
        self.fs.freereg = base + 1
        self._store_lvalue(st["name"], base)
        self._settop(base)

    def _st_AstStatReturn(self, st):
        lst = st["list"]
        base = self.fs.freereg
        if len(lst) == 0:
            self._emit("RETURN", base, 1, 0)
            return
        if len(lst) == 1 and lst[0]["type"] in MULTI:
            self._multi(lst[0], None, base)
            self._emit("RETURN", base, 0, 0)   # B=0 -> up to top
            self._settop(base)
            return
        self._exprlist_open(lst, base)
        if lst[-1]["type"] in MULTI:
            self._emit("RETURN", base, 0, 0)
        else:
            self._emit("RETURN", base, len(lst) + 1, 0)
        self._settop(base)

    def _st_AstStatAssign(self, st):
        targets = st["vars"]
        values = st["values"]
        # 1. evaluate table/key subexpressions of index targets, keep them live
        prepared = []
        for tgt in targets:
            if tgt["type"] in ("AstExprIndexName", "AstExprIndexExpr"):
                objr = self._reserve(1)
                self._expr(tgt["expr"], objr)
                if tgt["type"] == "AstExprIndexName":
                    keyr = self._reserve(1)
                    self._emit("LOADK", keyr, self.fs.proto.k(tgt["index"]), 0)
                else:
                    keyr = self._reserve(1)
                    self._expr(tgt["index"], keyr)
                prepared.append(("index", objr, keyr))
            else:
                prepared.append((tgt["type"], tgt))
        # 2. evaluate all RHS values into a contiguous block
        vbase = self.fs.freereg
        self._exprlist(values, len(targets), vbase)
        # 3. store
        for i, prep in enumerate(prepared):
            vr = vbase + i
            if prep[0] == "index":
                _, objr, keyr = prep
                self._emit("SETTABLE", objr, keyr, vr)
            else:
                self._store_simple(prep[1], vr)
        self._settop(self.fs.nactive)

    def _st_AstStatCompoundAssign(self, st):
        op = BINOP[st["op"]]
        tgt = st["var"]
        if tgt["type"] in ("AstExprIndexName", "AstExprIndexExpr"):
            objr = self._reserve(1)
            self._expr(tgt["expr"], objr)
            keyr = self._reserve(1)
            if tgt["type"] == "AstExprIndexName":
                self._emit("LOADK", keyr, self.fs.proto.k(tgt["index"]), 0)
            else:
                self._expr(tgt["index"], keyr)
            cur = self._reserve(1)
            self._emit("GETTABLE", cur, objr, keyr)
            rhs = self._reserve(1)
            self._expr(st["value"], rhs)
            self._emit(op, cur, cur, rhs)
            self._emit("SETTABLE", objr, keyr, cur)
            self._settop(self.fs.nactive)
        else:
            cur = self._reserve(1)
            self._expr(tgt, cur)
            rhs = self._reserve(1)
            self._expr(st["value"], rhs)
            self._emit(op, cur, cur, rhs)
            self._store_simple(tgt, cur)
            self._settop(self.fs.nactive)

    def _st_AstStatIf(self, st):
        self._expr_at_top(st["condition"])
        cond = self.fs.freereg - 1
        jfalse = self._emit("JMPIFNOT", cond, 0, 0)
        self._settop(self.fs.nactive)
        self._enter()
        for s in st["thenbody"]["body"]:
            self._stat(s)
        self._leave()
        els = st.get("elsebody")
        if els is None:
            self._patch_jump(jfalse)
        else:
            jend = self._emit("JMP", 0, 0, 0)
            self._patch_jump(jfalse)
            if els["type"] == "AstStatIf":
                self._st_AstStatIf(els)
            else:
                self._enter()
                for s in els["body"]:
                    self._stat(s)
                self._leave()
            self._patch_jump(jend)

    def _st_AstStatWhile(self, st):
        top = self._pc()
        self._expr_at_top(st["condition"])
        cond = self.fs.freereg - 1
        jexit = self._emit("JMPIFNOT", cond, 0, 0)
        self._settop(self.fs.nactive)
        blk = self._enter(is_loop=True)
        for s in st["body"]["body"]:
            self._stat(s)
        self._leave()
        self._emit("JMP", 0, top - (self._pc() + 1), 0)
        exit_pc = self._pc()
        self._patch_jump(jexit, exit_pc)
        for pc in blk.breaks:
            self._patch_jump(pc, exit_pc)
        for pc in blk.continues:
            self._patch_jump(pc, top)

    def _st_AstStatRepeat(self, st):
        top = self._pc()
        blk = self._enter(is_loop=True)   # body locals stay in scope for cond
        for s in st["body"]["body"]:
            self._stat(s)
        cont_pc = self._pc()
        self._expr_at_top(st["condition"])
        cond = self.fs.freereg - 1
        # repeat until cond: loop back while cond is false
        self._emit("JMPIFNOT", cond, 0, top - (self._pc() + 1))
        self._settop(self.fs.nactive)
        self._leave()
        exit_pc = self._pc()
        for pc in blk.breaks:
            self._patch_jump(pc, exit_pc)
        for pc in blk.continues:
            self._patch_jump(pc, cont_pc)

    def _st_AstStatFor(self, st):
        self._enter(is_loop=True)
        blk = self.fs.blocks[-1]
        ctrl = self.fs.nactive
        # hidden control locals: index, limit, step
        self.fs.nactive += 3
        self.fs.freereg = self.fs.nactive
        if self.fs.nactive > self.fs.proto.maxstack:
            self.fs.proto.maxstack = self.fs.nactive
        self._expr(st["from"], ctrl)
        self._expr(st["to"], ctrl + 1)
        if st.get("step") is not None:
            self._expr(st["step"], ctrl + 2)
        else:
            self._emit("LOADK", ctrl + 2, self.fs.proto.k(1.0), 0)
        self.fs.freereg = self.fs.nactive
        # loop variable local
        var = self._new_local(st["var"]["location"], st["var"]["name"])
        jprep = self._emit("FORPREP", ctrl, 0, 0)
        body = self._pc()
        # expose index as the loop var each iteration
        if var["captured"]:
            self._emit("MKCELL", var["reg"], 0, 0)
            self._emit("CELLSET", var["reg"], ctrl, 0)
        else:
            self._emit("MOVE", var["reg"], ctrl, 0)
        for s in st["body"]["body"]:
            self._stat(s)
        cont_pc = self._pc()
        forloop = self._emit("FORLOOP", ctrl, 0, 0)
        self._patch_jump(jprep, forloop)
        self._patch_jump(forloop, body)
        exit_pc = self._pc()
        for pc in blk.breaks:
            self._patch_jump(pc, exit_pc)
        for pc in blk.continues:
            self._patch_jump(pc, cont_pc)
        self._leave()

    def _st_AstStatForIn(self, st):
        self._enter(is_loop=True)
        blk = self.fs.blocks[-1]
        ctrl = self.fs.nactive
        # hidden: f, s, control  (3)
        self.fs.nactive += 3
        self.fs.freereg = self.fs.nactive
        if self.fs.nactive > self.fs.proto.maxstack:
            self.fs.proto.maxstack = self.fs.nactive
        self._exprlist(st["values"], 3, ctrl)
        self.fs.freereg = self.fs.nactive
        nvars = len(st["vars"])
        # hidden result registers for TFORLOOP output
        rbase = self.fs.nactive
        self.fs.nactive += nvars
        self.fs.freereg = self.fs.nactive
        if self.fs.nactive > self.fs.proto.maxstack:
            self.fs.proto.maxstack = self.fs.nactive
        # loop variable locals
        varents = [self._new_local(v["location"], v["name"]) for v in st["vars"]]
        jtest = self._emit("JMP", 0, 0, 0)
        body = self._pc()
        for k, ent in enumerate(varents):
            if ent["captured"]:
                self._emit("MKCELL", ent["reg"], 0, 0)
                self._emit("CELLSET", ent["reg"], rbase + k, 0)
            else:
                self._emit("MOVE", ent["reg"], rbase + k, 0)
        for s in st["body"]["body"]:
            self._stat(s)
        cont_pc = self._pc()
        tfor = self._emit("TFORLOOP", ctrl, 0, nvars)
        self._patch_jump(jtest, tfor)
        self._patch_jump(tfor, body)
        exit_pc = self._pc()
        for pc in blk.breaks:
            self._patch_jump(pc, exit_pc)
        for pc in blk.continues:
            self._patch_jump(pc, cont_pc)
        self._leave()

    def _st_AstStatBreak(self, st):
        blk = self._nearest_loop()
        pc = self._emit("JMP", 0, 0, 0)
        blk.breaks.append(pc)

    def _st_AstStatContinue(self, st):
        blk = self._nearest_loop()
        pc = self._emit("JMP", 0, 0, 0)
        blk.continues.append(pc)

    def _nearest_loop(self):
        for b in reversed(self.fs.blocks):
            if b.is_loop:
                return b
        raise CompileError("break/continue outside loop")

    # ===== lvalue stores ==================================================
    def _store_lvalue(self, name, vr):
        t = name["type"]
        if t in ("AstExprGlobal", "AstExprLocal"):
            self._store_simple(name, vr)
        elif t == "AstExprIndexName":
            objr = self._reserve(1)
            self._expr(name["expr"], objr)
            keyr = self._reserve(1)
            self._emit("LOADK", keyr, self.fs.proto.k(name["index"]), 0)
            self._emit("SETTABLE", objr, keyr, vr)
            self._settop(vr + 1)
        elif t == "AstExprIndexExpr":
            objr = self._reserve(1)
            self._expr(name["expr"], objr)
            keyr = self._reserve(1)
            self._expr(name["index"], keyr)
            self._emit("SETTABLE", objr, keyr, vr)
            self._settop(vr + 1)
        else:
            raise CompileError("bad function name lvalue: %s" % t)

    def _store_simple(self, tgt, vr):
        t = tgt["type"]
        if t == "AstExprLocal":
            loc = self._find_local(self.fs, tgt["local"]["location"])
            if loc is None:
                idx = self._resolve_upval(self.fs, tgt["local"]["location"])
                if idx is None:
                    raise CompileError("cannot resolve local for assignment")
                self._emit("SETUPVAL", vr, idx, 0)
            elif loc["captured"]:
                self._emit("CELLSET", loc["reg"], vr, 0)
            else:
                self._emit("MOVE", loc["reg"], vr, 0)
        elif t == "AstExprGlobal":
            self._emit("SETGLOBAL", vr, self.fs.proto.k(tgt["global"]), 0)
        else:
            raise CompileError("bad simple lvalue: %s" % t)

    # ===== expression lists ===============================================
    def _exprlist(self, exprs, want, base):
        """Evaluate exprs to exactly `want` values at base..base+want-1."""
        self._settop(base)
        n = len(exprs)
        if n == 0:
            if want > 0:
                self._reserve(want)
                self._emit("LOADNIL", base, base + want - 1, 0)
            return
        for i in range(n - 1):
            r = self._reserve(1)
            self._expr(exprs[i], r)
        last = exprs[-1]
        slot = self.fs.freereg
        need = want - (n - 1)
        if last["type"] in MULTI:
            if need <= 0:
                self._multi(last, 0, slot)
                self._settop(base + want if want > 0 else base)
            else:
                self._multi(last, need, slot)
                self._settop(base + want)
        else:
            r = self._reserve(1)
            self._expr(last, r)
            if need > 1:
                self._reserve(need - 1)
                self._emit("LOADNIL", r + 1, r + need - 1, 0)
            self._settop(base + want)

    def _exprlist_open(self, exprs, base):
        """Evaluate all exprs contiguously from base; last may be multi (top)."""
        self._settop(base)
        n = len(exprs)
        for i in range(n - 1):
            r = self._reserve(1)
            self._expr(exprs[i], r)
        last = exprs[-1]
        slot = self.fs.freereg
        if last["type"] in MULTI:
            self._multi(last, None, slot)
        else:
            r = self._reserve(1)
            self._expr(last, r)

    # ===== expressions ====================================================
    def _expr_at_top(self, e):
        r = self._reserve(1)
        self._expr(e, r)
        return r

    def _expr(self, e, dst):
        m = getattr(self, "_ex_" + e["type"], None)
        if m is None:
            raise CompileError("unsupported expression: %s" % e["type"])
        m(e, dst)

    def _ex_AstExprConstantNil(self, e, dst):
        self._emit("LOADNIL", dst, dst, 0)

    def _ex_AstExprConstantBool(self, e, dst):
        self._emit("LOADBOOL", dst, 1 if e["value"] else 0, 0)

    def _ex_AstExprConstantNumber(self, e, dst):
        self._emit("LOADK", dst, self.fs.proto.k(float(e["value"])), 0)

    def _ex_AstExprConstantString(self, e, dst):
        self._emit("LOADK", dst, self.fs.proto.k(e["value"]), 0)

    def _ex_AstExprGroup(self, e, dst):
        self._expr(e["expr"], dst)

    def _ex_AstExprTypeAssertion(self, e, dst):
        self._expr(e["expr"], dst)

    def _ex_AstExprVarargs(self, e, dst):
        self._emit("LOADVARG", dst, 2, 0)   # exactly one value

    def _ex_AstExprLocal(self, e, dst):
        lid = e["local"]["location"]
        loc = self._find_local(self.fs, lid)
        if loc is not None:
            if loc["captured"]:
                self._emit("CELLGET", dst, loc["reg"], 0)
            else:
                self._emit("MOVE", dst, loc["reg"], 0)
            return
        idx = self._resolve_upval(self.fs, lid)
        if idx is None:
            raise CompileError("unresolved local %s" % e["local"].get("name"))
        self._emit("GETUPVAL", dst, idx, 0)

    def _ex_AstExprGlobal(self, e, dst):
        self._emit("GETGLOBAL", dst, self.fs.proto.k(e["global"]), 0)

    def _ex_AstExprIndexName(self, e, dst):
        save = self.fs.freereg
        objr = self._reserve(1) if dst < self.fs.nactive else dst
        self._expr(e["expr"], objr)
        if self.fs.freereg <= objr:
            self._settop(objr + 1)
        keyr = self._reserve(1)
        self._emit("LOADK", keyr, self.fs.proto.k(e["index"]), 0)
        self._emit("GETTABLE", dst, objr, keyr)
        self._settop(save)

    def _ex_AstExprIndexExpr(self, e, dst):
        save = self.fs.freereg
        objr = self._reserve(1)
        self._expr(e["expr"], objr)
        keyr = self._reserve(1)
        self._expr(e["index"], keyr)
        self._emit("GETTABLE", dst, objr, keyr)
        self._settop(save)

    def _ex_AstExprUnary(self, e, dst):
        save = self.fs.freereg
        r = self._reserve(1)
        self._expr(e["expr"], r)
        op = {"Minus": "UNM", "Not": "NOT", "Len": "LEN"}[e["op"]]
        self._emit(op, dst, r, 0)
        self._settop(save)

    def _ex_AstExprBinary(self, e, dst):
        op = e["op"]
        if op in ("And", "Or"):
            self._logical(e, dst)
            return
        save = self.fs.freereg
        lr = self._reserve(1)
        self._expr(e["left"], lr)
        rr = self._reserve(1)
        self._expr(e["right"], rr)
        if op in BINOP:
            self._emit(BINOP[op], dst, lr, rr)
        elif op == "CompareEq":
            self._emit("EQ", dst, lr, rr)
        elif op == "CompareNe":
            self._emit("EQ", dst, lr, rr)
            self._emit("NOT", dst, dst, 0)
        elif op == "CompareLt":
            self._emit("LT", dst, lr, rr)
        elif op == "CompareLe":
            self._emit("LE", dst, lr, rr)
        elif op == "CompareGt":
            self._emit("LT", dst, rr, lr)
        elif op == "CompareGe":
            self._emit("LE", dst, rr, lr)
        else:
            raise CompileError("unknown binary op %s" % op)
        self._settop(save)

    def _logical(self, e, dst):
        save = self.fs.freereg
        self._expr(e["left"], dst)
        if e["op"] == "And":
            j = self._emit("JMPIFNOT", dst, 0, 0)
        else:
            j = self._emit("JMPIF", dst, 0, 0)
        self._expr(e["right"], dst)
        self._patch_jump(j)
        self._settop(save)

    def _ex_AstExprIfElse(self, e, dst):
        save = self.fs.freereg
        self._expr_at_top(e["condition"])
        cond = self.fs.freereg - 1
        self._settop(save)
        jfalse = self._emit("JMPIFNOT", cond, 0, 0)
        self._expr(e["trueExpr"], dst)
        jend = self._emit("JMP", 0, 0, 0)
        self._patch_jump(jfalse)
        self._expr(e["falseExpr"], dst)
        self._patch_jump(jend)
        self._settop(save)

    def _ex_AstExprInterpString(self, e, dst):
        save = self.fs.freereg
        strings = e["strings"]
        exprs = e["expressions"]
        acc = self._reserve(1)
        self._emit("LOADK", acc, self.fs.proto.k(strings[0]), 0)
        for i, sub in enumerate(exprs):
            fbase = self._reserve(1)
            self._emit("GETGLOBAL", fbase, self.fs.proto.k("tostring"), 0)
            ar = self._reserve(1)
            self._expr(sub, ar)
            self._emit("CALL", fbase, 2, 2)
            self._settop(fbase + 1)
            self._emit("CONCAT", acc, acc, fbase)
            self._settop(acc + 1)
            lit = self._reserve(1)
            self._emit("LOADK", lit, self.fs.proto.k(strings[i + 1]), 0)
            self._emit("CONCAT", acc, acc, lit)
            self._settop(acc + 1)
        if dst != acc:
            self._emit("MOVE", dst, acc, 0)
        self._settop(save)

    def _ex_AstExprTable(self, e, dst):
        save = self.fs.freereg
        if dst >= self.fs.nactive:
            tbl = dst
            self._settop(dst + 1)
        else:
            tbl = self._reserve(1)
        self._emit("NEWTABLE", tbl, 0, 0)
        items = e["items"]
        arr = 0
        for idx, item in enumerate(items):
            kind = item["kind"]
            if kind == "item":
                islast = idx == len(items) - 1
                if islast and item["value"]["type"] in MULTI:
                    start = arr + 1
                    vbase = self.fs.freereg
                    self._multi(item["value"], None, vbase)
                    self._emit("SETLIST", tbl, start, 0)
                    self._settop(tbl + 1)
                else:
                    arr += 1
                    vr = self._reserve(1)
                    self._expr(item["value"], vr)
                    kr = self._reserve(1)
                    self._emit("LOADK", kr, self.fs.proto.k(float(arr)), 0)
                    self._emit("SETTABLE", tbl, kr, vr)
                    self._settop(tbl + 1)
            elif kind == "record":
                vr = self._reserve(1)
                self._expr(item["value"], vr)
                kr = self._reserve(1)
                self._emit("LOADK", kr, self.fs.proto.k(item["key"]["value"]), 0)
                self._emit("SETTABLE", tbl, kr, vr)
                self._settop(tbl + 1)
            elif kind == "general":
                kr = self._reserve(1)
                self._expr(item["key"], kr)
                vr = self._reserve(1)
                self._expr(item["value"], vr)
                self._emit("SETTABLE", tbl, kr, vr)
                self._settop(tbl + 1)
            else:
                raise CompileError("unknown table item kind %s" % kind)
        if dst != tbl:
            self._emit("MOVE", dst, tbl, 0)
        self._settop(save)

    def _ex_AstExprFunction(self, e, dst):
        self._closure(e, dst)

    def _ex_AstExprCall(self, e, dst):
        save = self.fs.freereg
        base = self._reserve(1)
        self._call_at(e, base)
        if dst != base:
            self._emit("MOVE", dst, base, 0)
        self._settop(save)

    # ===== calls ==========================================================
    def _call(self, e, nresults):
        base = self.fs.freereg
        self._reserve(1)
        self._call_core(e, base, nresults)

    def _call_at(self, e, base):
        # base already reserved; place one result at base
        self._call_core(e, base, 1)

    def _multi(self, e, want, base):
        """Evaluate a multi-value expr at base; want=None -> multret (top)."""
        if e["type"] == "AstExprVarargs":
            self._settop(base)
            self._reserve(1)
            if want is None:
                self._emit("LOADVARG", base, 0, 0)
                self._settop(base)
            else:
                if want > 0:
                    self._settop(base + want)
                self._emit("LOADVARG", base, want + 1, 0)
                if want == 0:
                    self._settop(base)
            return
        # call
        self._settop(base)
        self._reserve(1)
        self._call_core(e, base, want)

    def _call_core(self, e, base, nresults):
        """Compile a call. Function/args are laid out from `base`. Results
        (nresults fixed, or None for multret) land at base.. ."""
        self._settop(base)
        is_method = e.get("self")
        if is_method:
            fn = e["func"]            # AstExprIndexName op ':'
            self._reserve(1)          # base reserved for method
            self._expr(fn["expr"], base)   # object into base
            self._emit("SELF", base, base, self.fs.proto.k(fn["index"]))
            self._settop(base + 2)    # method @base, self @base+1
            argstart = base + 2
            self_count = 1
        else:
            self._reserve(1)
            self._expr(e["func"], base)
            self._settop(base + 1)
            argstart = base + 1
            self_count = 0
        args = e["args"]
        nargs = len(args)
        multret_tail = nargs > 0 and args[-1]["type"] in MULTI
        for i in range(nargs - 1 if multret_tail else nargs):
            r = self._reserve(1)
            self._expr(args[i], r)
        if multret_tail:
            tailbase = self.fs.freereg
            self._multi(args[-1], None, tailbase)
            b = 0                     # up to top
        else:
            total = self_count + nargs
            b = total + 1
        c = 0 if nresults is None else nresults + 1
        self._emit("CALL", base, b, c)
        if nresults is None:
            self._settop(base)
        else:
            self._settop(base + nresults)

    # ===== closures =======================================================
    def _closure(self, fnode, dst):
        child = Proto(fnode.get("debugname") or "fn")
        child.is_vararg = bool(fnode.get("vararg"))
        parent_fs = self.fs
        cfs = FuncState(parent_fs, child)
        self.fs = cfs
        self._enter(is_loop=False)
        params = []
        if fnode.get("self"):
            params.append(fnode["self"])
        params.extend(fnode.get("args", []))
        child.numparams = len(params)
        param_ents = [self._new_local(p["location"], p["name"]) for p in params]
        for ent in param_ents:
            if ent["captured"]:
                self._box_in_place(ent["reg"])
        for s in fnode["body"]["body"]:
            self._stat(s)
        self._emit("RETURN", 0, 1, 0)
        self._leave()
        self.fs = parent_fs
        parent_fs.proto.protos.append(child)
        pidx = len(parent_fs.proto.protos) - 1
        self._emit("CLOSURE", dst, pidx, 0)
