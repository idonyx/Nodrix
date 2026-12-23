import operator

from .dsl import expression

ORDER = {">": operator.gt, ">=": operator.ge, "<": operator.lt, "<=": operator.le}


def boolean(value):
    if type(value) is not bool:
        raise ValueError
    return value


def equal(a, b):
    if type(a) in (float, int) and type(b) in (float, int):
        return a == b
    return type(a) is type(b) and a == b


def evaluate(tree, inputs):
    if "literal" in tree:
        return tree["literal"]
    if "path" in tree:
        value = inputs
        for key in tree["path"].split("."):
            if not isinstance(value, dict):
                raise ValueError
            value = value[key]
        return value
    op = tree["op"]
    if op == "not":
        return not boolean(evaluate(tree["arg"], inputs))
    a = evaluate(tree["left"], inputs)
    if op == "and":
        return boolean(a) and boolean(evaluate(tree["right"], inputs))
    if op == "or":
        return boolean(a) or boolean(evaluate(tree["right"], inputs))
    b = evaluate(tree["right"], inputs)
    if op in ORDER and type(a) in (float, int) and type(b) in (float, int):
        return ORDER[op](a, b)
    if op == "==":
        return equal(a, b)
    if op == "!=":
        return not equal(a, b)
    if op == "contains":
        if isinstance(a, str) and isinstance(b, str):
            return b in a
        if isinstance(a, list):
            return any(equal(item, b) for item in a)
    raise ValueError


def execute(request, ports):
    try:
        if request["type"] != "branch":
            raise ValueError
        selected = boolean(evaluate(expression(request["config"]), request["inputs"]))
        return dict(output=dict(selected=selected), artifacts=[])
    except (ValueError, TypeError, KeyError, StopIteration, RecursionError):
        return dict(
            error=dict(
                code="INVALID_INPUT",
                message=f"{request['nodeId']}: проверьте поля и типы условия",
                retryable=False,
            )
        )
