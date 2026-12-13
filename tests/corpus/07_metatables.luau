local V = {}
V.__index = V
V.__add = function(a, b) return setmetatable({x=a.x+b.x, y=a.y+b.y}, V) end
V.__eq = function(a, b) return a.x==b.x and a.y==b.y end
V.__lt = function(a, b) return (a.x^2+a.y^2) < (b.x^2+b.y^2) end
V.__concat = function(a, b) return tostring(a.x)..","..tostring(a.y) end
V.__len = function() return 2 end
V.__call = function(self, k) return self[k] end
V.__tostring = function(self) return "V("..self.x..","..self.y..")" end
local function v(x,y) return setmetatable({x=x,y=y}, V) end
local p, q = v(1,2), v(3,4)
local r = p + q
print(r.x, r.y, #r)
print(p == v(1,2), p == q, p < q, q < p)
print(p .. "")
print(tostring(r))
print(p("x"), p("y"))
