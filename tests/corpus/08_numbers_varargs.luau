local a, b, c = 1
print(a, b, c)
local x, y = 10, 20
x, y = y, x
print(x, y)
print(0.1 + 0.2, 1/3, 2^53, -0.0 == 0.0)
print(math.huge, -math.huge, 10 // 3, 10.5 % 3, 7 / 2)
local function f(...)
  return select("#", ...), select(2, ...)
end
print(f(1, nil, 3, nil))
local t = table.pack(1, nil, 3)
print(t.n, t[1], t[2], t[3])
print(table.unpack({5, 6, 7}))
local function g(first, ...) return first, ... end
print(g("a", "b", "c"))
local function sum(...)
  local s = 0
  for i = 1, select("#", ...) do s = s + (select(i, ...)) end
  return s
end
print(sum(1,2,3,4,5,6,7,8,9,10))
