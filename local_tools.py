"""Local Python implementations behind the LangChain tools. They do not call Gemini."""
import csv
import json
import re
import config
from rag import get_kb

_assumed = lambda msg: msg  # readability helper for assumption strings


# ---------- data loading ----------
def _load_csv(name):
    with open(config.DATA_DIR / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))

SOLAR = _load_csv("solar_potential_ph.csv")
APPLIANCES = _load_csv("appliances.csv")
PROGRAMS = json.loads((config.DATA_DIR / "programs.json").read_text(encoding="utf-8"))


# ---------- helpers ----------
def _num(value, name, minimum=None, maximum=None):
    try:
        if isinstance(value, str):  # accept "6,000", "PHP 6000", "₱6,000"
            value = re.sub(r"(?i)php|₱|,|\s", "", value)
        v = float(value)
        if v != v or v in (float("inf"), float("-inf")):
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError(f"'{name}' must be a number")
    if minimum is not None and v < minimum:
        raise ValueError(f"'{name}' must be at least {minimum}")
    if maximum is not None and v > maximum:
        raise ValueError(f"'{name}' must be at most {maximum}")
    return v


def _tokens(text):
    return set(re.findall(r"[a-z0-9]+", str(text).lower()))


def _find_appliance(name):
    name_l = str(name).lower().strip()
    for row in APPLIANCES:
        if row["appliance"] == name_l:
            return row
    # Whole words only, so "ac" is not found inside "machine".
    for row in APPLIANCES:
        if re.search(rf"\b{re.escape(row['appliance'])}s?\b", name_l):
            return row
    aliases = {"aircon": "air conditioner", "ac": "air conditioner", "aircondition": "air conditioner",
               "fridge": "refrigerator", "ref": "refrigerator", "tv": "television", "fan": "electric fan",
               "bulb": "led bulb", "led": "led bulb", "light": "led bulb", "iron": "electric iron",
               "chest": "freezer", "incandescent": "incandescent bulb"}
    for word in re.findall(r"[a-z]+", name_l):
        for tok in (word, word.removesuffix("s")):
            if tok in aliases:
                return next(r for r in APPLIANCES if r["appliance"] == aliases[tok])
    if len(name_l) >= 3:
        for row in APPLIANCES:
            if re.search(rf"\b{re.escape(name_l)}\b", row["appliance"]):
                return row
    return None


def _find_city(city):
    c = str(city).lower().strip()
    if c in ("", "city"):
        return None
    for row in SOLAR:
        full = row["city"].lower()
        base = full.removesuffix(" city")
        if c in (full, base) or re.search(rf"\b{re.escape(base)}\b", c) or (len(c) >= 4 and full.startswith(c + " ")):
            return row
    return None


def _rate(args, session):
    if args.get("rate_php_per_kwh") not in (None, ""):
        return _num(args["rate_php_per_kwh"], "rate_php_per_kwh", 1, 100), None
    if session and session.profile.get("rate_php_per_kwh"):
        return float(session.profile["rate_php_per_kwh"]), None
    return config.DEFAULT_RATE_PHP_PER_KWH, f"Assumed rate PHP {config.DEFAULT_RATE_PHP_PER_KWH}/kWh (ask the user for their real all-in rate)."


# ---------- tools ----------
def search_knowledge_base(args, session=None):
    query = str(args.get("query", "")).strip()
    hits = get_kb().search(query)
    if not hits:
        return {"found": False, "message": "No relevant information in the knowledge base. Do not invent an answer; tell the user and suggest DOE, ERC, their utility, or an accredited installer."}
    return {"found": True, "results": [
        {"topic": f'{h["doc"]} / {h["section"]}', "text": h["text"], "source_note": h["source_note"], "score": h["score"]}
        for h in hits]}


def estimate_electricity_bill(args, session=None):
    try:
        items = args.get("appliances")
        if not isinstance(items, list) or not items:
            return {"error": "Provide a non-empty 'appliances' list with name and hours_per_day."}
        rate, rate_note = _rate(args, session)
        rows, unresolved, assumptions = [], [], []
        if rate_note:
            assumptions.append(rate_note)
        for it in items:
            name = str(it.get("name", "appliance"))
            if it.get("hours_per_day") in (None, ""):
                unresolved.append(f"{name}: hours_per_day missing")
                continue
            hours = _num(it["hours_per_day"], "hours_per_day", 0, 24)
            qty = _num(it.get("quantity", 1), "quantity", 1, 1000)
            days = _num(it.get("days_per_month", 30), "days_per_month", 1, 31)
            if it.get("watts") not in (None, ""):
                watts = _num(it["watts"], "watts", 1, 20000)
            else:
                row = _find_appliance(name)
                if not row:
                    unresolved.append(f"{name}: watts missing and no typical value known")
                    continue
                watts = float(row["typical_watts"])
                assumptions.append(f"{name}: used typical {watts:.0f} W (dataset value, check the appliance label).")
            kwh = watts * hours * qty * days / 1000
            rows.append({"appliance": name, "watts": watts, "quantity": qty, "hours_per_day": hours,
                         "kwh_per_month": round(kwh, 1), "cost_php_per_month": round(kwh * rate, 2)})
        if not rows:
            return {"error": "Could not compute any appliance.", "unresolved": unresolved}
        total_kwh = sum(r["kwh_per_month"] for r in rows)
        total_cost = sum(r["cost_php_per_month"] for r in rows)
        for r in rows:
            r["share_of_total_pct"] = round(100 * r["kwh_per_month"] / total_kwh, 1) if total_kwh else 0
        return {"rate_php_per_kwh": rate, "items": rows, "total_kwh_per_month": round(total_kwh, 1),
                "total_cost_php_per_month": round(total_cost, 2), "unresolved": unresolved,
                "assumptions": assumptions, "note": "Estimate only; real bills include other charges and actual use varies."}
    except ValueError as e:
        return {"error": str(e)}


def solar_payback(args, session=None):
    try:
        rate, rate_note = _rate(args, session)
        profile = session.profile if session else {}
        # What the user just gave wins over what was remembered earlier.
        monthly_kwh, bill = args.get("monthly_kwh"), args.get("monthly_bill_php")
        if monthly_kwh in (None, "") and bill in (None, ""):
            monthly_kwh, bill = profile.get("monthly_kwh"), profile.get("monthly_bill_php")
        assumptions = [rate_note] if rate_note else []
        if monthly_kwh in (None, "") and bill in (None, ""):
            return {"error": "Need the monthly bill in PHP or the monthly kWh. Ask the user."}
        monthly_kwh = _num(monthly_kwh, "monthly_kwh", 1, 100000) if monthly_kwh not in (None, "") else _num(bill, "monthly_bill_php", 1, 10_000_000) / rate
        city_arg = args.get("city") or profile.get("city")
        row = _find_city(city_arg) if city_arg else None
        if row:
            psh = float(row["peak_sun_hours"])
            assumptions.append(f"Peak sun hours {psh} for {row['city']} (approximate planning value).")
        else:
            psh = config.DEFAULT_PEAK_SUN_HOURS
            assumptions.append(f"Assumed {psh} peak sun hours" + (f" ('{city_arg}' not in dataset)." if city_arg else " (no city given)."))
        pr = config.SYSTEM_PERFORMANCE_RATIO
        daily_per_kw = psh * pr
        if args.get("system_size_kw") not in (None, ""):
            size = _num(args["system_size_kw"], "system_size_kw", 0.1, 1000)
        else:
            size = round(max(0.5, 0.7 * monthly_kwh / 30.4 / daily_per_kw) * 2) / 2
            assumptions.append(f"Suggested size aims to cover about 70% of {monthly_kwh:.0f} kWh/month.")
        if args.get("system_cost_php") not in (None, ""):
            cost = _num(args["system_cost_php"], "system_cost_php", 1000, 1e9)
        else:
            cost = size * config.DEFAULT_SOLAR_COST_PER_KW_PHP
            assumptions.append(f"Assumed installed cost PHP {config.DEFAULT_SOLAR_COST_PER_KW_PHP:,}/kW (rough planning figure; get real quotes).")
        self_ratio = _num(args.get("self_consumption_pct", 70), "self_consumption_pct", 0, 100) / 100
        gen = size * daily_per_kw * 30.4
        self_use = min(gen * self_ratio, monthly_kwh)
        export = max(gen - self_use, 0)
        savings = self_use * rate + export * rate * config.EXPORT_CREDIT_RATIO
        assumptions.append(f"{self_ratio*100:.0f}% of solar output used at home; exported energy credited at about {config.EXPORT_CREDIT_RATIO*100:.0f}% of the retail rate (assumption).")
        out = {"system_size_kw": size, "estimated_cost_php": round(cost), "monthly_generation_kwh": round(gen, 1),
               "monthly_savings_php": round(savings, 2), "yearly_savings_php": round(savings * 12),
               "simple_payback_years": round(cost / (savings * 12), 1) if savings > 0 else None,
               "assumptions": assumptions,
               "note": "Rough estimate, not a quotation or guarantee. Ignores financing, panel degradation, and rate changes."}
        if size > 100:
            out["warning"] = "Above the 100 kW net-metering limit; check current ERC/DOE rules."
        return out
    except ValueError as e:
        return {"error": str(e)}


def appliance_upgrade_savings(args, session=None):
    try:
        if args.get("hours_per_day") in (None, ""):
            return {"error": "hours_per_day is required. Ask the user how many hours per day it runs."}
        hours = _num(args["hours_per_day"], "hours_per_day", 0, 24)
        rate, rate_note = _rate(args, session)
        assumptions = [rate_note] if rate_note else []
        label = str(args.get("appliance", "appliance"))
        old, new, cost = args.get("old_watts"), args.get("new_watts"), args.get("upgrade_cost_php")
        row = _find_appliance(label)
        if old in (None, "") or new in (None, ""):
            if not row:
                return {"error": f"No typical values for '{label}'. Provide old_watts and new_watts."}
            # Fill in only what the user did not give.
            old = row["typical_watts"] if old in (None, "") else old
            new = row["efficient_watts"] if new in (None, "") else new
            assumptions.append(f"Comparing {old} W with {new} W; values not given by you are approximate dataset values ({row['efficient_type']}).")
            if cost in (None, ""):
                cost = row["extra_cost_php"]
                assumptions.append(f"Assumed extra cost PHP {cost} (approximate).")
        old = _num(old, "old_watts", 1, 20000)
        new = _num(new, "new_watts", 1, 20000)
        kwh_saved = (old - new) * hours * 365 / 1000
        if kwh_saved <= 0:
            return {"appliance": label, "annual_kwh_saved": 0, "message": "The new appliance would not use less power than the old one, so no savings.", "assumptions": assumptions}
        yearly = kwh_saved * rate
        cost = _num(cost, "upgrade_cost_php", 0, 1e9) if cost not in (None, "") else None
        return {"appliance": label, "old_watts": old, "new_watts": new, "hours_per_day": hours,
                "annual_kwh_saved": round(kwh_saved, 1), "annual_savings_php": round(yearly),
                "payback_years": round(cost / yearly, 1) if cost else None,
                "assumptions": assumptions, "note": "Estimate; actual savings depend on real usage and the appliance."}
    except ValueError as e:
        return {"error": str(e)}


def find_energy_programs(args, session=None):
    query = str(args.get("query", "")).strip()
    q = _tokens(query)
    if not q:
        return {"error": "Provide a 'query' such as 'discount for low income' or 'solar net metering'."}
    scored = []
    for p in PROGRAMS:
        words = _tokens(" ".join([p["name"], p["who"], p["summary"], " ".join(p["keywords"])]))
        kw = _tokens(" ".join(p["keywords"]))
        score = len(q & words) + 2 * len(q & kw)
        if score:
            scored.append((score, p))
    scored.sort(key=lambda s: s[0], reverse=True)
    if not scored:
        return {"found": False, "message": "No matching program in the dataset. Suggest checking DOE, ERC, NEA, or the user's distribution utility."}
    return {"found": True, "programs": [p for _, p in scored[:3]],
            "note": "Program details change; eligibility is decided by the implementing agency or utility."}


def get_solar_potential(args, session=None):
    city = args.get("city") or (session.profile.get("city") if session else None)
    if not city:
        return {"error": "No city given. Ask the user which city or municipality."}
    row = _find_city(city)
    if not row:
        return {"found": False, "message": f"'{city}' is not in the dataset.",
                "available_cities": [r["city"] for r in SOLAR],
                "suggestion": "Use the nearest listed city as a rough guide, or check Global Solar Atlas."}
    psh = float(row["peak_sun_hours"])
    return {"found": True, "city": row["city"], "region": row["region"], "peak_sun_hours": psh,
            "kwh_per_day_per_kw": round(psh * config.SYSTEM_PERFORMANCE_RATIO, 2),
            "note": "Approximate planning value compiled by the team (not measured). Real output depends on roof angle, shade, and equipment."}


ALLOWED_PROFILE_KEYS = {
    "city": str, "household_type": str, "goal": str, "owns_roof": str, "appliances_note": str,
    "monthly_bill_php": float, "rate_php_per_kwh": float, "monthly_kwh": float, "budget_php": float,
}

def remember_user_info(args, session=None):
    key, value = str(args.get("key", "")).strip(), args.get("value")
    if key not in ALLOWED_PROFILE_KEYS:
        return {"error": f"Cannot store '{key}'. Allowed keys: {sorted(ALLOWED_PROFILE_KEYS)}"}
    try:
        stored = _num(value, key, 0) if ALLOWED_PROFILE_KEYS[key] is float else str(value)[:120]
    except ValueError as e:
        return {"error": str(e)}
    if session is not None:
        session.profile[key] = stored
    return {"stored": {key: stored}}
