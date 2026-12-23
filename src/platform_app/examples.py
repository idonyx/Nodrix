import json

from jsonschema import Draft202012Validator

from .db import ROOT


def read(name):
    return json.loads((ROOT / "contracts" / name).read_text(encoding="utf8"))


def fixture(name):
    return read(f"fixtures/{name}.json")


schema = Draft202012Validator(read("v1.schema.json"))
hello = fixture("hello/definition")
sources = {fixture(req)["source"]: fixture(res) for req, res in [
    ("hello/source", "hello/parsed"),
    ("dsl/duplicate-request", "dsl/duplicate-response"),
    ("dsl/reference-request", "dsl/reference-response"),
]}


# shortcut: replace this fixture adapter with engine at M1a integration.
def validate(definition):
    if definition == hello or definition == fixture("demo-pr/definition"):
        return dict(order=[node["id"] for node in definition["nodes"]], issues=[])
    if definition == fixture("invalid-cycle"):
        code, message = "CYCLE", "Цикл в графе"
    elif not definition["nodes"]:
        code, message = "EMPTY", "Пустой граф"
    else:
        raise NotImplementedError
    return dict(order=[], issues=[dict(code=code, path="definition", message=message)])


def plan(snapshot, now):
    if snapshot["definition"] != hello:
        return None
    for node in snapshot["nodes"]:
        if node["status"] != "succeeded":
            return dict(ready=[node["nodeId"]], skipped=[], retryAt=None)
    return dict(ready=[], skipped=[], retryAt=None, terminal="succeeded")


def execute(request, ports):
    match request["type"]:
        case "input":
            output = request["inputs"]
        case "note":
            output = request["config"]
        case "report":
            output = next(iter(request["inputs"].values()))
        case _:
            raise NotImplementedError
    return dict(output=output, artifacts=[])
