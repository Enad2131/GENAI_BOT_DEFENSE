"""Describe the local Python functions as tools that Gemini can call through LangChain."""
from __future__ import annotations

import json
from contextvars import ContextVar
from typing import Any, Literal, Optional

from langchain_core.tools import tool
from pydantic import BaseModel

import local_tools

# The chat session of the current request, so tools can read and write its memory.
CURRENT_SESSION: ContextVar[Any] = ContextVar("current_session", default=None)


def _run(function, **arguments: Any) -> str:
    """Run one local function and return compact JSON. Unset arguments are left out."""
    arguments = {k: v for k, v in arguments.items() if v is not None}
    return json.dumps(function(arguments, CURRENT_SESSION.get()), ensure_ascii=False)


class Appliance(BaseModel):
    name: str
    hours_per_day: float
    watts: Optional[float] = None
    quantity: Optional[float] = None
    days_per_month: Optional[float] = None


@tool
def search_knowledge_base(query: str) -> str:
    """Search the Liwanag knowledge base (bills, saving tips, solar, net metering, PH laws and programs, safety). Use for concept, how-to, and policy questions."""
    return _run(local_tools.search_knowledge_base, query=query)


@tool
def estimate_electricity_bill(appliances: list[Appliance], rate_php_per_kwh: Optional[float] = None) -> str:
    """Estimate monthly kWh and peso cost from appliance usage. Omit watts if unknown to use a typical value."""
    items = [a.model_dump(exclude_none=True) if isinstance(a, BaseModel) else a for a in appliances]
    return _run(local_tools.estimate_electricity_bill, appliances=items, rate_php_per_kwh=rate_php_per_kwh)


@tool
def solar_payback(monthly_bill_php: Optional[float] = None, monthly_kwh: Optional[float] = None,
                  city: Optional[str] = None, system_size_kw: Optional[float] = None,
                  system_cost_php: Optional[float] = None, rate_php_per_kwh: Optional[float] = None,
                  self_consumption_pct: Optional[float] = None) -> str:
    """Estimate rooftop solar size, yearly savings, and simple payback from the monthly bill (PHP) or kWh."""
    return _run(local_tools.solar_payback, monthly_bill_php=monthly_bill_php, monthly_kwh=monthly_kwh,
                city=city, system_size_kw=system_size_kw, system_cost_php=system_cost_php,
                rate_php_per_kwh=rate_php_per_kwh, self_consumption_pct=self_consumption_pct)


@tool
def appliance_upgrade_savings(hours_per_day: float, appliance: Optional[str] = None,
                              old_watts: Optional[float] = None, new_watts: Optional[float] = None,
                              upgrade_cost_php: Optional[float] = None,
                              rate_php_per_kwh: Optional[float] = None) -> str:
    """Compare an old appliance with an efficient one: yearly kWh and peso savings and payback."""
    return _run(local_tools.appliance_upgrade_savings, hours_per_day=hours_per_day, appliance=appliance,
                old_watts=old_watts, new_watts=new_watts, upgrade_cost_php=upgrade_cost_php,
                rate_php_per_kwh=rate_php_per_kwh)


@tool
def find_energy_programs(query: str) -> str:
    """Find Philippine energy programs, laws, discounts, or electrification help on a topic."""
    return _run(local_tools.find_energy_programs, query=query)


@tool
def get_solar_potential(city: Optional[str] = None) -> str:
    """Look up approximate peak sun hours for a Philippine city."""
    return _run(local_tools.get_solar_potential, city=city)


@tool
def remember_user_info(key: Literal["city", "household_type", "goal", "owns_roof", "appliances_note",
                                    "monthly_bill_php", "rate_php_per_kwh", "monthly_kwh", "budget_php"],
                       value: str) -> str:
    """Save a lasting fact about the user for later turns (conversation memory)."""
    return _run(local_tools.remember_user_info, key=key, value=value)


TOOLS = [search_knowledge_base, estimate_electricity_bill, solar_payback, appliance_upgrade_savings,
         find_energy_programs, get_solar_potential, remember_user_info]
TOOL_BY_NAME = {item.name: item for item in TOOLS}
