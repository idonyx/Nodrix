import connectors
import engine
import intelligence
import runner
import json

from jsonschema import Draft202012Validator

from .db import ROOT


def read(name):
    return json.loads((ROOT / "contracts" / name).read_text(encoding="utf8"))


def fixture(name):
    return read(f"fixtures/{name}.json")


schema = Draft202012Validator(read("v1.schema.json"))
hello = fixture("hello/definition")


plan = engine.plan


def execute(request, ports):
    inputs = request["inputs"]
    match request["type"]:
        case "input":
            output = inputs
        case "note":
            output = request["config"]
        case "report":
            output = {}
            for name, value in inputs.items():
                if output.keys() & value.keys():
                    output = inputs
                    break
                output.update(value)
            if set(output) == {"summary", "sources", "text"} and not output["sources"]:
                del output["sources"]
        case "branch":
            return engine.execute(request, ports)
        case "world_action" | "pr_diff":
            return connectors.execute(request, ports)
        case "test" | "apply_patch_test":
            return runner.execute(request, ports)
        case _:
            return intelligence.execute(request, ports)
    return dict(output=output, artifacts=[])
