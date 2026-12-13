local out = {}
for i = 1, 20 do
  if i % 15 == 0 then out[#out+1] = "FizzBuzz"
  elseif i % 3 == 0 then out[#out+1] = "Fizz"
  elseif i % 5 == 0 then out[#out+1] = "Buzz"
  else out[#out+1] = tostring(i) end
end
print(table.concat(out, " "))
local n, acc = 10, 1
while n > 0 do acc = acc * n; n = n - 1 end
print("10! =", acc)
local s = 0
repeat s = s + 1 until s >= 5
print("repeat", s)
local down = {}
for i = 10, 1, -2 do down[#down+1] = i end
print(table.concat(down, " "))
local kept = {}
for i = 1, 10 do
  if i == 3 then continue end
  if i == 7 then break end
  kept[#kept+1] = i
end
print(table.concat(kept, " "))
