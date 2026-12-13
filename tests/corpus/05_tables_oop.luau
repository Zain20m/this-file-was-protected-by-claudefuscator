local Account = {}
Account.__index = Account
function Account.new(balance) return setmetatable({balance = balance}, Account) end
function Account:deposit(x) self.balance = self.balance + x return self end
function Account:get() return self.balance end
local acc = Account.new(100)
acc:deposit(50):deposit(25)
print("balance", acc:get())
local t = {1, 2, 3, x = "ex", ["y z"] = 9, [10] = "ten"}
print(t[1], t[2], t[3], t.x, t["y z"], t[10])
local nested = {a = {b = {c = 42}}}
print(nested.a.b.c)
local keys = {}
for k in pairs({p=1,q=2,r=3}) do keys[#keys+1] = k end
table.sort(keys)
print(table.concat(keys, ","))
