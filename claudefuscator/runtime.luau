-- claudefuscator VM runtime.
-- The emitter prepends, in this chunk and above this body:
--   * local OP_<NAME> = <shuffled id>   for every opcode
--   * local __CF_SEED = <u32>
--   * local __CF_BLOB = "<encrypted bytes as \xHH>"
-- Those locals are captured below as upvalues.

local band, bxor, lshift, rshift = bit32.band, bit32.bxor, bit32.lshift, bit32.rshift
local schar, sbyte, ssub, sunpack = string.char, string.byte, string.sub, string.unpack
local tpack, tunpack = table.pack, table.unpack

-- ---- decrypt the blob (reverse of the xorshift32 keystream) -------------
local function decrypt(blob, seed)
	local state = band(seed, 0xffffffff)
	if state == 0 then state = 0x1D872B41 end
	local n = #blob
	local out = table.create and table.create(n) or {}
	for i = 1, n do
		local x = state
		x = bxor(x, band(lshift(x, 13), 0xffffffff))
		x = bxor(x, rshift(x, 17))
		x = bxor(x, band(lshift(x, 5), 0xffffffff))
		state = band(x, 0xffffffff)
		out[i] = schar(bxor(sbyte(blob, i), band(state, 0xff)))
	end
	return table.concat(out)
end

-- ---- byte reader --------------------------------------------------------
local P, pos

local function readU()
	local result, shift = 0, 1
	while true do
		local b = sbyte(P, pos)
		pos = pos + 1
		result = result + (b % 128) * shift
		if b < 128 then break end
		shift = shift * 128
	end
	return result
end

local function readS()
	local z = readU()
	local half = (z - (z % 2)) / 2
	if z % 2 == 0 then
		return half
	else
		return -half - 1
	end
end

local function readByte()
	local b = sbyte(P, pos)
	pos = pos + 1
	return b
end

local function readStr(n)
	local s = ssub(P, pos, pos + n - 1)
	pos = pos + n
	return s
end

local function readNum()
	local v = sunpack("<d", P, pos)
	pos = pos + 8
	return v
end

local function readProto()
	local p = {}
	p.np = readU()
	p.va = readU() ~= 0
	p.ms = readU()
	local nk = readU()
	local K = {}
	for i = 0, nk - 1 do
		local tag = readByte()
		if tag == 0 then
			K[i] = nil
		elseif tag == 1 then
			K[i] = false
		elseif tag == 2 then
			K[i] = true
		elseif tag == 3 then
			K[i] = readNum()
		else
			K[i] = readStr(readU())
		end
	end
	p.k = K
	local nc = readU()
	local code = {}
	for i = 0, nc - 1 do
		local op = readByte()
		local a = readS()
		local b = readS()
		local c = readS()
		code[i] = { op, a, b, c }
	end
	p.code = code
	p.nc = nc
	local nu = readU()
	local up = {}
	for i = 0, nu - 1 do
		local kind = readByte()
		local idx = readU()
		up[i] = { kind, idx }
	end
	p.up = up
	p.nu = nu
	local np = readU()
	local protos = {}
	for i = 0, np - 1 do
		protos[i] = readProto()
	end
	p.protos = protos
	return p
end

-- ---- the interpreter ----------------------------------------------------
local ENV = (getfenv and getfenv(0)) or _G

local exec

local function makeclosure(proto, upvals)
	return function(...)
		return exec(proto, upvals, tpack(...))
	end
end

function exec(proto, upvals, args)
	local R = {}
	local K = proto.k
	local code = proto.code
	local protos = proto.protos
	local np = proto.np
	for i = 0, np - 1 do
		R[i] = args[i + 1]
	end
	local VA, VAn = nil, 0
	if proto.va then
		VAn = args.n - np
		if VAn < 0 then VAn = 0 end
		VA = {}
		for i = 1, VAn do
			VA[i] = args[np + i]
		end
	end

	local pc = 0
	local top = 0
	while true do
		local ins = code[pc]
		pc = pc + 1
		local op = ins[1]
		local a = ins[2]

		if op == OP_MOVE then
			R[a] = R[ins[3]]
		elseif op == OP_LOADK then
			R[a] = K[ins[3]]
		elseif op == OP_LOADBOOL then
			R[a] = ins[3] ~= 0
		elseif op == OP_LOADNIL then
			for i = a, ins[3] do R[i] = nil end
		elseif op == OP_LOADVARG then
			local b = ins[3]
			if b == 0 then
				for i = 0, VAn - 1 do R[a + i] = VA[i + 1] end
				top = a + VAn
			else
				for i = 0, b - 2 do R[a + i] = VA[i + 1] end
			end
		elseif op == OP_GETGLOBAL then
			R[a] = ENV[K[ins[3]]]
		elseif op == OP_SETGLOBAL then
			ENV[K[ins[3]]] = R[a]
		elseif op == OP_GETUPVAL then
			R[a] = upvals[ins[3]][1]
		elseif op == OP_SETUPVAL then
			upvals[ins[3]][1] = R[a]
		elseif op == OP_MKCELL then
			R[a] = {}
		elseif op == OP_CELLGET then
			R[a] = R[ins[3]][1]
		elseif op == OP_CELLSET then
			R[a][1] = R[ins[3]]
		elseif op == OP_NEWTABLE then
			R[a] = {}
		elseif op == OP_GETTABLE then
			R[a] = R[ins[3]][R[ins[4]]]
		elseif op == OP_SETTABLE then
			R[a][R[ins[3]]] = R[ins[4]]
		elseif op == OP_SETLIST then
			local b, c = ins[3], ins[4]
			local count = (c == 0) and (top - (a + 1)) or c
			local t = R[a]
			for i = 0, count - 1 do
				t[b + i] = R[a + 1 + i]
			end
		elseif op == OP_SELF then
			local o = R[ins[3]]
			R[a + 1] = o
			R[a] = o[K[ins[4]]]
		elseif op == OP_ADD then
			R[a] = R[ins[3]] + R[ins[4]]
		elseif op == OP_SUB then
			R[a] = R[ins[3]] - R[ins[4]]
		elseif op == OP_MUL then
			R[a] = R[ins[3]] * R[ins[4]]
		elseif op == OP_DIV then
			R[a] = R[ins[3]] / R[ins[4]]
		elseif op == OP_MOD then
			R[a] = R[ins[3]] % R[ins[4]]
		elseif op == OP_POW then
			R[a] = R[ins[3]] ^ R[ins[4]]
		elseif op == OP_IDIV then
			R[a] = R[ins[3]] // R[ins[4]]
		elseif op == OP_CONCAT then
			R[a] = R[ins[3]] .. R[ins[4]]
		elseif op == OP_UNM then
			R[a] = -R[ins[3]]
		elseif op == OP_NOT then
			R[a] = not R[ins[3]]
		elseif op == OP_LEN then
			R[a] = #R[ins[3]]
		elseif op == OP_EQ then
			R[a] = R[ins[3]] == R[ins[4]]
		elseif op == OP_LT then
			R[a] = R[ins[3]] < R[ins[4]]
		elseif op == OP_LE then
			R[a] = R[ins[3]] <= R[ins[4]]
		elseif op == OP_JMP then
			pc = pc + ins[3]
		elseif op == OP_JMPIF then
			local v = R[a]
			if v ~= nil and v ~= false then pc = pc + ins[4] end
		elseif op == OP_JMPIFNOT then
			local v = R[a]
			if v == nil or v == false then pc = pc + ins[4] end
		elseif op == OP_CALL then
			local b, c = ins[3], ins[4]
			local fn = R[a]
			local argn = (b == 0) and (top - (a + 1)) or (b - 1)
			local rets
			if argn <= 0 then
				rets = tpack(fn())
			else
				rets = tpack(fn(tunpack(R, a + 1, a + argn)))
			end
			if c == 0 then
				for i = 0, rets.n - 1 do R[a + i] = rets[i + 1] end
				top = a + rets.n
			else
				for i = 0, c - 2 do R[a + i] = rets[i + 1] end
			end
		elseif op == OP_RETURN then
			local b = ins[3]
			if b == 0 then
				return tunpack(R, a, top - 1)
			elseif b == 1 then
				return
			else
				return tunpack(R, a, a + b - 2)
			end
		elseif op == OP_CLOSURE then
			local cp = protos[ins[3]]
			local newups = {}
			local desc = cp.up
			for i = 0, cp.nu - 1 do
				local d = desc[i]
				if d[1] == 0 then
					newups[i] = R[d[2]]
				else
					newups[i] = upvals[d[2]]
				end
			end
			R[a] = makeclosure(cp, newups)
		elseif op == OP_FORPREP then
			R[a] = R[a] - R[a + 2]
			pc = pc + ins[3]
		elseif op == OP_FORLOOP then
			local step = R[a + 2]
			local idx = R[a] + step
			R[a] = idx
			local limit = R[a + 1]
			if (step >= 0 and idx <= limit) or (step < 0 and idx >= limit) then
				pc = pc + ins[3]
			end
		elseif op == OP_TFORLOOP then
			local f, s, ctrl = R[a], R[a + 1], R[a + 2]
			local c = ins[4]
			local res = tpack(f(s, ctrl))
			for i = 0, c - 1 do R[a + 3 + i] = res[i + 1] end
			if R[a + 3] ~= nil then
				R[a + 2] = R[a + 3]
				pc = pc + ins[3]
			end
		else
			error("claudefuscator: bad opcode " .. tostring(op))
		end
	end
end

P = decrypt(__CF_BLOB, __CF_SEED)
pos = 1
local mainproto = readProto()
return makeclosure(mainproto, {})(...)
