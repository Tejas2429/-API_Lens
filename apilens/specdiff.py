"""Compare tracked facets of two local API Lens contract snapshots."""
from argparse import ArgumentParser
from dataclasses import asdict, dataclass
import json
from pathlib import Path

from .contracts import load_contracts, Contract, ROOT

EXAMPLES = ROOT / "data" / "examples"


@dataclass(frozen=True)
class Change:
    impact: str
    service: str
    method: str
    path: str
    field: str
    before: object
    after: object
    detail: str


def compare_contracts(old: list[Contract], new: list[Contract]) -> dict:
    def to_index(rows):
        entries = {(op.service, op.method, op.path): op for op in rows}
        if len(entries) != len(rows):
            raise ValueError("Ambiguous snapshots: more than one operation per provider, method and path.")
        return entries

    left, right = to_index(old), to_index(new)
    changes = []
    for key in sorted(left.keys() | right.keys()):
        a, b = left.get(key), right.get(key)

        def report(impact, field, before, after, detail):
            changes.append(Change(impact, *key, field, before, after, detail))

        if a is None:
            report("additive", "operation", None, b.operation_id, "New operation.")
            continue
        if b is None:
            report("potential_break", "operation", a.operation_id, None, "Operation removed or moved.")
            continue

        if a.base_url != b.base_url:
            report("potential_break", "base_url", a.base_url, b.base_url, "Review the target before reusing a draft.")
        if a.authentication != b.authentication:
            order = {"None": 0, "Conditional": 1, "Required": 2}
            known = a.authentication in order and b.authentication in order
            impact = "potential_break" if known and order[b.authentication] > order[a.authentication] else "review"
            report(impact, "authentication", a.authentication, b.authentication, "Authentication requirement changed.")
        if sorted(a.auth_schemes) != sorted(b.auth_schemes):
            report("review", "auth_schemes", sorted(a.auth_schemes), sorted(b.auth_schemes), "Authentication schemes changed.")
        for field, detail in {
            "deprecated": "Deprecation flag changed.",
            "request_body": "Presence of a request body changed; full body schema is not compared.",
            "operation_id": "Operation ID changed; generated clients may be affected.",
        }.items():
            if getattr(a, field) != getattr(b, field):
                report("review", field, getattr(a, field), getattr(b, field), detail)
        before = {(p.location, p.name): p for p in a.parameters}
        after = {(p.location, p.name): p for p in b.parameters}
        for pid in sorted(before.keys() | after.keys()):
            x, y = before.get(pid), after.get(pid)
            label = ".".join(pid)
            if x is None:
                report("potential_break" if y.required else "additive", label, None,
                       "required" if y.required else "optional", "Parameter added.")
                continue
            if y is None:
                report("potential_break", label, "required" if x.required else "optional", None,
                       "Parameter removed; an existing request may still send it.")
                continue
            if x.required != y.required:
                report("potential_break" if y.required else "additive", label + ".required",
                       x.required, y.required, "Required status changed.")
            for fld in ("type", "scalar"):
                orig, changed = getattr(x, fld), getattr(y, fld)
                if orig != changed:
                    report("potential_break" if fld == "type" or not changed else "review",
                           label + "." + fld, orig, changed, "Draft parameter contract changed.")
            x_choices = {json.dumps(v, sort_keys=True) for v in x.choices}
            y_choices = {json.dumps(v, sort_keys=True) for v in y.choices}
            if x_choices != y_choices:
                narrowed = bool(y_choices and (not x_choices or x_choices - y_choices))
                report("potential_break" if narrowed else "additive", label + ".choices",
                       x.choices, y.choices, "Allowed values changed.")
            for fld, lower_tighter in (("minimum", False), ("maximum", True), ("max_length", True), ("min_length", False)):
                orig, changed = getattr(x, fld), getattr(y, fld)
                if orig == changed:
                    continue
                shrank = changed is not None and (orig is None or (changed < orig if lower_tighter else changed > orig))
                report("potential_break" if shrank else "additive", label + "." + fld, orig, changed, "Allowed range changed.")
            for fld, bound in (("exclusive_min", "minimum"), ("exclusive_max", "maximum")):
                if getattr(x, fld) != getattr(y, fld) and (getattr(x, bound) is not None or getattr(y, bound) is not None):
                    report("potential_break" if getattr(y, fld) else "additive", label + "." + fld,
                           getattr(x, fld), getattr(y, fld), "Boundary inclusiveness changed.")
    order = {"potential_break": 0, "review": 1, "additive": 2}
    changes.sort(key=lambda c: (order[c.impact], c.service, c.path, c.method, c.field))
    return {"summary": {impact: sum(c.impact == impact for c in changes) for impact in order},
            "operations_before": len(left), "operations_after": len(right),
            "changes": [asdict(c) for c in changes],
            "scope": "API Lens contract fields only. No claim of general OpenAPI compatibility."}


def demo_compare() -> dict:
    return compare_contracts(load_contracts(EXAMPLES / "inventory-before.json"),
                             load_contracts(EXAMPLES / "inventory-after.json"))


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("before", nargs="?", type=Path)
    cli.add_argument("after", nargs="?", type=Path)
    cli.add_argument("--out", type=Path)
    cli.add_argument("--fail-on-break", action="store_true", help="Exit 2 if a potential breaking change is detected")
    args = cli.parse_args()
    if bool(args.before) != bool(args.after):
        cli.error("Supply both snapshots or neither to run the fictional demo.")
    try:
        result = compare_contracts(load_contracts(args.before), load_contracts(args.after)) if args.before else demo_compare()
        report = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
        if args.out:
            with args.out.open("x", encoding="utf-8") as file:
                file.write(report)
        else:
            print(report, end="")
    except (OSError, ValueError) as error:
        cli.error(str(error))
    if args.fail_on_break and result["summary"]["potential_break"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
