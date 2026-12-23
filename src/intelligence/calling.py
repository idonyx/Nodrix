"""Only explicit, read-only tools can be exposed to chat completions."""
import json

TOOLS = {
    "read_diff": {},
    "search_knowledge": {"query": {"type": "string", "minLength": 1, "maxLength": 4096}},
}


def schemas(names):
    if (not isinstance(names, list) or not 1 <= len(names) <= len(TOOLS)
            or not all(isinstance(n, str) and n in TOOLS for n in names)
            or len(set(names)) != len(names)):
        raise ValueError
    return [{"type": "function", "function": {"name": name, "parameters": {
        "type": "object", "properties": TOOLS[name], "required": list(TOOLS[name]),
        "additionalProperties": False}}} for name in names]


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def parse_calls(calls, names, seen):
    if not isinstance(calls, list) or not calls or len(calls) + len(seen) > 5:
        raise ValueError
    parsed = []
    for call in calls:
        key, fn = call["id"], call["function"]
        if (call["type"] != "function" or not isinstance(key, str) or not 0 < len(key) <= 128
                or key in seen or set(fn) != {"name", "arguments"}):
            raise ValueError
        name, raw = fn["name"], fn["arguments"]
        if name not in names:
            raise PermissionError
        if not isinstance(raw, str) or len(raw) > 32768:
            raise ValueError
        args = json.loads(raw, object_pairs_hook=unique)
        if not isinstance(args, dict) or args.keys() != TOOLS[name].keys():
            raise ValueError
        if name == "search_knowledge":
            query = args["query"]
            if not isinstance(query, str) or not query.strip() or len(query) > 4096:
                raise ValueError
        seen.add(key)
        parsed.append((key, name, args))
    return parsed
