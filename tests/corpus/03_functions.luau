local function fact(n) if n <= 1 then return 1 end return n * fact(n-1) end
print(fact(6))
local function vararg(...)
  local t = {...}
  local sum = 0
  for _, v in ipairs(t) do sum = sum + v end
  return sum, select("#", ...)
end
print(vararg(1,2,3,4,5))
local function multi() return 1, 2, 3 end
local a, b, c = multi()
print(a, b, c)
print(multi())
print((multi()))
local t = {multi(), multi()}
print(#t)
local function adder(x) return function(y) return x + y end end
local add5 = adder(5)
print(add5(10), add5(100))
