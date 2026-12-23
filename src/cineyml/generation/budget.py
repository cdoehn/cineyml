"""Kosten je Bestellung. Beträge bleiben Dezimaltexte, auch in JSON und YAML."""

import re
from decimal import Decimal

from ..project.data import ProjectError


def amount(value):
    raw = str(value)
    if not re.fullmatch(r"(?:0|[1-9]\d{0,14})(?:\.\d{1,9})?", raw):
        raise ProjectError(
            "Betrag als nichtnegative Dezimalzahl mit höchstens neun Nachkommastellen angeben."
        )
    return Decimal(raw)


def currency(code):
    if not isinstance(code, str) or not re.fullmatch("[A-Z]{3}", code):
        raise ProjectError("Währung mit drei Großbuchstaben angeben, beispielsweise EUR.")
    return code


def limits(field):
    if not isinstance(field.value, dict):
        field.fail("Erwarte Beträge nach Währung.")
    return {currency(k): str(amount(v)) for k, v in field.value.items()}


def quote(route, key="pricing"):
    if key not in route.value:
        return {}
    f = route[key]
    f.fields(("currency",), ("maximum", "estimate"))
    return {
        "currency": currency(f["currency"].text()),
        **{key: str(amount(f.value[key])) for key in ("maximum", "estimate") if key in f.value},
    }


def costs(runs):
    rows = []
    totals = {}
    for run in runs:
        if run["adapter"] == "csound":
            continue
        for order in run["orders"]:
            usage = order.get("usage", {})
            price = order["pricing"]
            billed = usage.get("cost")
            code = usage.get("currency") or price.get("currency")
            maximum = price.get("maximum")
            settled = billed is not None or order["state"] == "rejected"
            pending = None if settled else maximum
            unknown = not settled and maximum is None
            rows.append(
                dict(
                    run=run["id"],
                    job=run["job"],
                    adapter=run["adapter"],
                    account=run["account"],
                    reference=order["reference"],
                    status=order["state"],
                    currency=code,
                    cost=billed,
                    estimate=price.get("estimate"),
                    reserved=pending,
                    unknown=unknown,
                    usage=usage,
                )
            )
            total = totals.setdefault(
                code or "unknown",
                dict(actual=Decimal(0), reserved=Decimal(0), estimated=Decimal(0), unknown=0),
            )
            if billed is not None:
                total["actual"] += amount(billed)
            if pending is not None:
                total["reserved"] += amount(pending)
            if not settled and price.get("estimate") is not None:
                total["estimated"] += amount(price["estimate"])
            total["unknown"] += int(unknown)
    return {
        "orders": rows,
        "totals": {
            unit: {k: str(v) if isinstance(v, Decimal) else v for k, v in values.items()}
            for unit, values in totals.items()
        },
    }


def decision(request, runs):
    if request["adapter"] == "csound":
        return {"allowed": True, "local": True}
    price = request["pricing"]
    unit = price.get("currency")
    maximum = price.get("maximum")
    rows = costs(runs)["orders"]
    budget = {
        "allowed": True,
        "currency": unit,
        "maximum": maximum,
        "estimate": price.get("estimate"),
    }
    for scope in ("project", "job"):
        selected = [
            r
            for r in rows
            if (scope == "project" or r["job"] == request["job"]) and r["currency"] in (None, unit)
        ]
        limits_by_unit = request["limits"][scope]
        bound = limits_by_unit.get(unit)
        paid = sum((amount(r["cost"]) for r in selected if r["cost"] is not None), Decimal(0))
        pending = sum(
            (amount(r["reserved"]) for r in selected if r["reserved"] is not None), Decimal(0)
        )
        unknown = any(r["unknown"] for r in selected)
        remaining = amount(bound) - paid - pending if bound is not None else None
        if limits_by_unit and unit is None:
            budget["allowed"] = False
            budget["reason"] = "Währung für das Budget fehlt."
        elif remaining is not None and (unknown or maximum is None or amount(maximum) > remaining):
            budget["allowed"] = False
            budget["reason"] = "Budget überschritten oder eine belastbare Preisobergrenze fehlt."
        budget[scope] = dict(
            limit=bound,
            actual=str(paid),
            reserved=str(pending),
            unknown=unknown,
            remaining=str(remaining) if remaining is not None and not unknown else None,
        )
    return budget
