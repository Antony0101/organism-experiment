"""Structured views of the existing rule grammar, without evaluating a rule."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
import re

from ..brains import DEFAULT_ALIASES, _CLAUSE, _compile_when, _split_clauses
from ..errors import ConfigError
from ..registry import COMPONENTS
from .errors import ValidationError
from .policy_schemas import _json_copy
from .selection_tools import _equal

__all__ = ["ConditionClause", "condition_rows", "validate_condition_rows", "condition_summary",
           "rule_data", "replace_rule_conditions"]

_WORDS = {"<": "is less than", "<=": "is at most", ">": "is greater than",
          ">=": "is at least", "==": "equals", "!=": "does not equal"}


@dataclass(frozen=True)
class ConditionClause:
    lhs: str | int | float
    op: str
    rhs: str | int | float


def _aliases(aliases):
    if aliases is None:
        aliases = {}
    aliases = _json_copy(aliases, "Rule aliases")
    if not isinstance(aliases, dict):
        raise ValidationError("Rule aliases must be a dictionary or null.")
    return {**DEFAULT_ALIASES, **aliases}


def _rows(rows):
    if isinstance(rows, (str, bytes, dict)) or rows is None:
        raise ValidationError("Condition rows must be a sequence of ConditionClause values or clause dictionaries.")
    try:
        rows = tuple(rows)
    except TypeError as error:
        raise ValidationError("Condition rows must be a sequence.") from error
    result = []
    for row in rows:
        if isinstance(row, ConditionClause):
            row = {"lhs": row.lhs, "op": row.op, "rhs": row.rhs}
        if not isinstance(row, dict) or row.keys() != {"lhs", "op", "rhs"}:
            raise ValidationError("Each condition row needs exactly lhs, op and rhs.")
        row = _json_copy(row, "Rule condition")
        if not isinstance(row["op"], str) or row["op"] not in _WORDS:
            raise ValidationError("Choose one of <, <=, >, >=, == or != for a condition.")
        for operand in ("lhs", "rhs"):
            value = row[operand]
            if type(value) not in (str, int, float):
                raise ValidationError(f"Condition {operand} must be an existing operand, quoted string or finite number.")
        result.append(row)
    return result


def _operand(value, aliases, world, depth=0):
    if not isinstance(value, str):
        return
    text = value.strip()
    if text in aliases:
        if depth >= 5:
            raise ValidationError("Rule aliases exceed five nested aliases; check for a cycle.")
        _operand(aliases[text], aliases, world, depth + 1)
        return
    # The engine parser has already checked the grammar. This only prevents an
    # overflowing numeric string from introducing an infinite structured value.
    try:
        number = float(text)
    except ValueError:
        pass
    else:
        if not isfinite(number):
            raise ValidationError("Condition numbers must be finite.")
    if world is None:
        return
    if text.startswith("field:"):
        name = text[6:]
        if name not in world.layers:
            raise ValidationError(f"Condition layer {name!r} does not exist; choose an existing layer.")
        if world.layers[name].shape:
            raise ValidationError(f"Condition layer {name!r} must contain scalar cells.")
    elif re.fullmatch(r"[A-Za-z_]\w*\.[A-Za-z_]\w*", text):
        name, field = text.split(".")
        if name not in COMPONENTS or field not in {item.name for item in COMPONENTS.get(name).fields}:
            raise ValidationError(f"Condition field {text!r} is not a registered component field.")


def validate_condition_rows(rows, aliases=None, world=None) -> list[dict]:
    """Return canonical clauses accepted by the engine's existing parser.

    With a world, new structured operands must name existing scalar layers and
    registered component fields. A selected entity need not have that component:
    the engine's missing-component comparison still returns false.
    """
    prepared, effective = _rows(rows), _aliases(aliases)
    try:
        _compile_when(prepared, effective)
    except (ConfigError, TypeError, ValueError, RecursionError) as error:
        raise ValidationError(f"Unsupported rule condition; keep it in Advanced view. {error}") from error
    for row in prepared:
        _operand(row["lhs"], effective, world)
        _operand(row["rhs"], effective, world)
    return prepared


def condition_rows(when, aliases=None) -> tuple[ConditionClause, ...]:
    """Read AND strings, clause dictionaries or lists without rewriting them.

    Operand strings remain strings, including quoted literals and numeric text;
    numeric operands in dictionary clauses retain their original Python type.
    Unsupported grammar raises instead of losing data through a partial parse.
    """
    clauses = []
    source = [] if when is None else when if isinstance(when, list) else [when]
    for clause in source:
        if isinstance(clause, str):
            for part in _split_clauses(clause):
                match = _CLAUSE.fullmatch(part)
                if match is None:
                    raise ValidationError(f"Unsupported rule condition {clause!r}; keep the original in Advanced view.")
                lhs, op, rhs = match.groups()
                clauses.append(ConditionClause(lhs, op, rhs))
        elif isinstance(clause, dict) and clause.keys() == {"lhs", "op", "rhs"}:
            clauses.append(ConditionClause(clause["lhs"], clause["op"], clause["rhs"]))
        else:
            raise ValidationError("Unsupported rule condition; keep the original in Advanced view.")
    canonical = validate_condition_rows(clauses, aliases)
    return tuple(ConditionClause(**row) for row in canonical)


def condition_summary(rows) -> str:
    """Describe the conjunction without evaluating any operand or random value."""
    rows = _rows(rows)
    if not rows:
        return "Always"
    return " and ".join(f"{row['lhs']} {_WORDS[row['op']]} {row['rhs']}" for row in rows)


def rule_data(params) -> tuple[list[dict], dict]:
    """Detach a rule list and its effective aliases, honoring engine precedence.

    A non-null outer aliases value overrides an envelope's aliases, including an
    explicitly empty dictionary. Returned aliases include the built-in names.
    Unknown envelope members require Advanced view rather than being discarded.
    """
    params = _json_copy(params, "Rule parameters")
    if not isinstance(params, dict) or "rules" not in params:
        raise ValidationError("Rule parameters need a rules list or rules/aliases envelope.")
    rules = params["rules"]
    aliases = params.get("aliases")
    if isinstance(rules, dict):
        unknown = rules.keys() - {"rules", "aliases"}
        if unknown:
            raise ValidationError(f"Unsupported rule envelope keys {sorted(unknown)!r}; keep the original in Advanced view.")
        if aliases is None:
            aliases = rules.get("aliases")
        rules = rules.get("rules", [])
    if not isinstance(rules, list) or any(not isinstance(rule, dict) or "do" not in rule for rule in rules):
        raise ValidationError("Each rule must be a dictionary with its existing do specification.")
    return rules, _aliases(aliases)


def replace_rule_conditions(params, index, rows) -> dict:
    """Replace only one when; unchanged rows preserve its exact raw form."""
    copied = _json_copy(params, "Rule parameters")
    rules, aliases = rule_data(copied)
    if type(index) is not int or not 0 <= index < len(rules):
        raise ValidationError("Choose an existing rule index to edit conditions.")
    current = condition_rows(rules[index].get("when"), aliases)
    prepared = validate_condition_rows(rows, aliases)
    old = [{"lhs": row.lhs, "op": row.op, "rhs": row.rhs} for row in current]
    if _equal(old, prepared):
        return copied
    target = copied["rules"]
    if isinstance(target, dict):
        target = target["rules"]
    target[index]["when"] = prepared
    return copied
