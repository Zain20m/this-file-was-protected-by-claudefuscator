local name = "world"
print(`hello {name}, {1 + 2} and {string.upper("hi")}`)
print(string.format("%d-%05.2f-%s", 42, 3.14159, "x"))
print(("abcdef"):sub(2, 4), ("ABC"):lower(), #"test")
print(math.floor(3.7), math.ceil(3.2), math.max(1,9,4), math.min(5,2,8))
print(math.sqrt(144), math.abs(-7))
local parts = {}
for w in string.gmatch("a,bb,ccc", "[^,]+") do parts[#parts+1] = w end
print(table.concat(parts, "|"))
print(tostring(nil), tostring(true), tostring(123), type({}), type(print))
