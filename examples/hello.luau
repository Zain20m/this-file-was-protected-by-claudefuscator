local function greet(who)
	return "hello, " .. who
end
for _, name in ipairs({ "world", "luau", "claude" }) do
	print(greet(name))
end
