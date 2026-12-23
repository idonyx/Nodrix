import json
import math
import re
from collections import Counter

from .graph import schema, within_limits

ID = r"[A-Za-z_][A-Za-z_0-9]*"
TOKEN = re.compile(
    ID
    + r'|->|==|!=|>=|<=|-?[0-9]+(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]+)?|"(?:[^"\\]|\\.)*"|.'
)
BP = {
    "or": 10,
    "and": 20,
    "==": 30,
    "!=": 30,
    ">": 30,
    ">=": 30,
    "<": 30,
    "<=": 30,
    "contains": 30,
}
RESERVED = set(BP) | set("node with if else not true false null".split())
SIMPLE = {"==": "eq", ">": "gt", "contains": "contains"}


def unique(items):
    if len(dict(items)) != len(items):
        raise ValueError("Повтор ключа")
    return dict(items)


def number(s):
    v = float(s)
    if not math.isfinite(v):
        raise ValueError
    return v


decoder = json.JSONDecoder(
    object_pairs_hook=unique, parse_float=number, parse_constant=number
)


class Problem(Exception):
    pass


class Line:
    def __init__(self, line, text):
        self.line = line
        self.text = text
        self.advance(0)
        self.ops = 0

    def advance(self, pos):
        self.pos = re.compile(r"[ \t]*").match(self.text, pos).end()
        m = TOKEN.match(self.text, self.pos)
        self.token = m[0] if m else ""

    def fail(self, message="Ошибка синтаксиса", code="DSL_SYNTAX", mark=None):
        line, pos, token = mark or self.mark()
        raise Problem(
            dict(
                code=code,
                message=message,
                path="source",
                line=line,
                endLine=line,
                column=pos + 1,
                endColumn=pos + 1 + len(token),
            )
        )

    def mark(self):
        return self.line, self.pos, self.token

    def take(self, expected=None):
        t = self.token
        if not t or expected is not None and t != expected:
            self.fail(f"Ожидалось {expected or 'выражение'}")
        self.advance(self.pos + len(t))
        return t

    def name(self):
        if not re.fullmatch(ID, self.token) or self.token in RESERVED:
            self.fail("Ожидалось имя")
        return self.take()

    def obj(self):
        if self.token != "{":
            self.fail("Ожидался JSON-объект")
        try:
            v, end = decoder.raw_decode(self.text, self.pos)
        except json.JSONDecodeError as e:
            self.fail("Ошибка JSON", mark=(self.line, e.pos, "?"))
        check_depth(v)
        self.advance(end)
        return v

    def expr(self, minimum=0, depth=0):
        if depth > 32:
            self.fail("Слишком глубокое выражение", "DSL_LIMIT")
        t = self.token
        if t == "(":
            self.take()
            x = self.expr(0, depth + 1)
            self.take(")")
        elif t == "not":
            self.take()
            self.ops += 1
            x = dict(op=t, arg=self.expr(40, depth))
        elif t in ("true", "false", "null") or t and t[0] in '"-0123456789':
            x = dict(literal=decoder.decode(t))
            check_depth(x)
            self.take()
        else:
            parts = [self.name()]
            self.take(".")
            parts.append(self.name())
            while self.token == ".":
                self.take()
                parts.append(self.name())
            x = dict(path=".".join(parts))
        compared = False
        while BP.get(self.token, -1) >= minimum:
            power = BP[self.token]
            if power == 30:
                if compared:
                    self.fail("Цепочка сравнений запрещена")
                compared = True
            self.ops += 1
            if self.ops > 256:
                self.fail("Слишком много операций", "DSL_LIMIT")
            op = self.take()
            x = dict(left=x, op=op, right=self.expr(power + 1, depth))
        return x


def check_depth(value, level=0):
    if isinstance(value, (list, dict)):
        if level >= 32:
            raise RecursionError
        for item in value.values() if isinstance(value, dict) else value:
            check_depth(item, level + 1)
    elif isinstance(value, str):
        value.encode()


def normalize(x):
    if x.get("op") in SIMPLE and "path" in x["left"] and "literal" in x["right"]:
        return dict(
            path=x["left"]["path"], op=SIMPLE[x["op"]], value=x["right"]["literal"]
        )
    return dict(expr=x)


def parse(source):
    nodes = {}
    edges = []
    marks = []
    references = []
    conditions = []
    p = Line(1, "")
    try:
        try:
            if len(source.encode()) > 131072:
                p.fail("Текст больше 128 КиБ", "DSL_LIMIT")
            for i, text in enumerate(source.replace("\r\n", "\n").split("\n"), 1):
                p = Line(i, text)
                if not p.token:
                    continue
                if p.token == "node":
                    p.take()
                    marks.append(p.mark())
                    if p.token in nodes:
                        p.fail("Повтор имени узла", "DSL_DUPLICATE")
                    key = p.name()
                    n = nodes[key] = dict(id=key, type=p.name(), config=p.obj())
                    if p.token == "with":
                        p.take()
                        opts = p.obj()
                        if opts.keys() - {"timeoutSec", "retry"}:
                            p.fail("Неизвестный параметр with")
                        n.update(opts)
                else:
                    branch = p.token == "if"
                    if branch:
                        p.take()
                    references.append(p.mark())
                    a = p.name()
                    if branch:
                        p.take("(")
                        x = p.expr()
                        if not within_limits(x):
                            p.fail("Превышен предел условия", "DSL_LIMIT")
                        p.take(")")
                        conditions.append((references[-1], normalize(x)))
                    p.take("->")
                    references.append(p.mark())
                    edges.append({"from": a, "to": p.name()})
                    if branch:
                        edges[-1]["when"] = True
                        p.take("else")
                        references.append(p.mark())
                        edges.append({"from": a, "to": p.name(), "when": False})
                if p.token:
                    p.fail("Лишний текст")
            for mark in references:
                if mark[2] not in nodes:
                    p.fail("Неизвестный узел", "DSL_REFERENCE", mark)
            for mark, cfg in conditions:
                n = nodes[mark[2]]
                if n["type"] != "branch" or n["config"]:
                    p.fail("Ожидался branch без условия", mark=mark)
                n["config"] = cfg
            graph = dict(schemaVersion=1, nodes=list(nodes.values()), edges=edges)
            error = next(schema.iter_errors(graph), None)
            if error:
                p.fail("Проверьте тип и параметры узла", mark=marks[error.path[1]])
            return dict(definition=graph, issues=[])
        except RecursionError:
            p.fail("Превышена глубина", "DSL_LIMIT")
        except ValueError:
            p.fail("Некорректное значение JSON или повтор ключа")
    except Problem as e:
        return dict(definition=None, issues=[e.args[0]])


def dump(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def expression(cfg):
    if "expr" in cfg:
        return cfg["expr"]
    op = next(k for k, v in SIMPLE.items() if v == cfg["op"])
    return dict(op=op, left=dict(path=cfg["path"]), right=dict(literal=cfg["value"]))


def render(x):
    if "path" in x:
        return x["path"]
    if "literal" in x:
        return dump(x["literal"])
    if "arg" in x:
        return f"(not {render(x['arg'])})"
    return f"({render(x['left'])} {x['op']} {render(x['right'])})"


def format(definition):
    lines = []
    gates = {}
    for e in definition["edges"]:
        if "when" in e:
            gates.setdefault(e["from"], {})[e["when"]] = e["to"]
    nodes = {n["id"]: n for n in definition["nodes"]}
    counts = Counter(e["from"] for e in definition["edges"])
    for key, targets in gates.items():
        if (
            key not in nodes
            or nodes[key]["type"] != "branch"
            or set(targets) != {True, False}
            or counts[key] != 2
        ):
            raise ValueError("Невозможно напечатать неполную развилку")
    for n in definition["nodes"]:
        k = n["id"]
        cfg = {} if k in gates else n["config"]
        opts = {f: n[f] for f in ("timeoutSec", "retry") if f in n}
        lines.append(
            f"node {k} {n['type']} {dump(cfg)}"
            + (" with " + dump(opts) if opts else "")
        )
    for e in definition["edges"]:
        a = e["from"]
        if "when" not in e:
            lines.append(f"{a} -> {e['to']}")
        elif e["when"]:
            cond = render(expression(nodes[a]["config"]))
            lines.append(f"if {a} ({cond}) -> {e['to']} else {gates[a][False]}")
    return dict(source="".join(line + "\n" for line in lines))
