import json
from collections import deque
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

from jsonschema import Draft202012Validator

schema = Draft202012Validator(
    json.loads(
        (Path(__file__).resolve().parents[2] / "contracts/v1.schema.json").read_text(
            "utf8"
        )
    )
)


def invalid(code, message, path="definition", node=None):
    issue = dict(code=code, message=message, path=path)
    if node is not None:
        issue["nodeId"] = node
    return dict(order=[], issues=[issue])


def within_limits(tree):
    pending = [(tree, 0)]
    operations = 0
    while pending:
        item, depth = pending.pop()
        if depth > 32:
            return False
        if not isinstance(item, dict):
            continue
        operations += int("op" in item)
        if operations > 256:
            return False
        pending.extend(
            (item[key], depth + 1) for key in ("arg", "left", "right") if key in item
        )
    return True


def validate(definition):
    if isinstance(definition, dict) and isinstance(definition.get("nodes"), list):
        for i, node in enumerate(definition["nodes"]):
            if (
                isinstance(node, dict)
                and isinstance(node.get("config"), dict)
                and not within_limits(node["config"].get("expr"))
            ):
                return invalid(
                    "DSL_LIMIT", "Превышен предел условия", f"nodes[{i}].config.expr"
                )
    error = next(schema.iter_errors(definition), None)
    if error:
        return invalid("SCHEMA", "Проверьте тип и параметры", error.json_path)
    nodes = {n["id"]: n for n in definition["nodes"]}
    if not nodes:
        return invalid("EMPTY", "Пустой граф")
    if len(nodes) != len(definition["nodes"]):
        return invalid("DUPLICATE", "Повтор имени узла")
    roots = [k for k, n in nodes.items() if n["type"] == "input"]
    if len(roots) != 1:
        return invalid("INPUT", "Нужен один input")
    parents = {k: set() for k in nodes}
    children = {k: {} for k in nodes}
    for i, e in enumerate(definition["edges"]):
        a, b = e["from"], e["to"]
        path = f"edges[{i}]"
        if a not in nodes or b not in nodes:
            return invalid("REFERENCE", f"Неизвестный узел {a} -> {b}", path)
        if b in children[a]:
            return invalid("DUPLICATE_EDGE", f"Повтор связи {a} -> {b}", path)
        if ("when" in e) != (nodes[a]["type"] == "branch"):
            return invalid("WHEN", "Проверьте условие связи", path)
        parents[b].add(a)
        children[a][b] = e.get("when")
    degree = {k: len(v) for k, v in parents.items()}
    queue = deque(k for k in nodes if not degree[k])
    # Group targets in declaration order without sorting each adjacency list.
    outgoing = {k: [] for k in nodes}
    for target, sources in parents.items():
        for source in sources:
            outgoing[source].append(target)
    order = []
    while queue:
        k = queue.popleft()
        order.append(k)
        for b in outgoing[k]:
            degree[b] -= 1
            if not degree[b]:
                queue.append(b)
    if len(order) != len(nodes):
        try:
            TopologicalSorter({k: list(v) for k, v in children.items()}).prepare()
        except CycleError as exc:
            cycle = list(reversed(exc.args[1]))
            return invalid(
                "CYCLE", "Цикл в графе: " + " -> ".join(cycle), "edges", cycle[0]
            )
    for k, n in nodes.items():
        if not parents[k] and k != roots[0]:
            return invalid("UNREACHABLE", "Нет пути от input", "nodes", k)
        if n["type"] == "branch":
            if sorted(children[k].values()) != [False, True]:
                return invalid("BRANCH", "Нужны два выхода true и false", "edges", k)
            cfg = n["config"]
            stack = [cfg.get("expr", cfg)]
            while stack:
                x = stack.pop()
                if "path" in x and x["path"].split(".")[0] not in parents[k]:
                    return invalid(
                        "PATH", "Путь должен начинаться с родителя", "config", k
                    )
                stack.extend(x[key] for key in ("left", "right", "arg") if key in x)
    if parents[roots[0]]:
        return invalid("INPUT", "У input не должно быть входов", "edges", roots[0])
    if len(nodes) == 1:
        return invalid("OUTPUT", "Нет выхода")
    return dict(order=order, issues=[])
