local x = 10
local y = x * 2 + 1
print(x, y, x // 3, x % 3, 2 ^ 10, -x, #"hello")
print(x < y, x > y, x == 10, x ~= y, x <= 10, y >= 21)
print("concat " .. x .. "/" .. y, true and "a" or "b", false and 1 or 2)
print(not nil, not false, not 0, not "")
