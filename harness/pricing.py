"""Cost admission and usage accounting, in USD per million tokens."""

from __future__ import annotations

import json
import math
import os
from collections import defaultdict
from dataclasses import dataclass


@dataclass(frozen=True)
class Rates:
    input: float
    cached: float
    output: float
    cache_write: float


class BudgetEnd(RuntimeError):
    """No funded model turn remains."""


# Planning rates. Replace with the competition price snapshot for scored runs.
RATES = {
    "gemini-4-neon": Rates(3, 0.15, 15, 3),
    "claude-opus-5-5": Rates(4, 0.2, 20, 5),
    "gemini-4-hydrogen": Rates(2, 0.1, 10, 2),
    "gemini-3.8-flash": Rates(1, 0.1, 6, 1),
}


class Ledger:
    def __init__(self, model: str):
        table = json.loads(os.getenv("PRICE_TABLE_JSON", "{}"))
        self.rates = (
            Rates(**table[model])
            if model in table
            else RATES.get(model.split("/")[-1], Rates(3, 0.15, 15, 3))
        )
        self.limit = float(os.getenv("TASK_BUDGET_USD", "9.50"))
        if not math.isfinite(self.limit) or self.limit <= 0:
            raise ValueError("TASK_BUDGET_USD must be positive and finite")
        if any(not math.isfinite(x) or x < 0 for x in vars(self.rates).values()):
            raise ValueError("Prices must be finite and nonnegative")
        self.phases: defaultdict[str, float] = defaultdict(float)
        self.last_input = 0
        self.records: list[dict] = []

    @property
    def spent(self) -> float:
        return sum(self.phases.values())

    def admit(self, upper_input: int, requested: int) -> int:
        r = self.rates
        available = (self.limit - self.spent) * 1e6 - upper_input * max(
            r.input, r.cached, r.cache_write
        )
        limit = min(requested, int(available / r.output) if r.output else requested)
        if available < 0 or limit < 128 or self.spent >= 0.92 * self.limit:
            raise BudgetEnd("model budget reserved for finalization")
        return limit

    def charge(self, phase, inputs, outputs, cached, writes=0, estimated=False):
        cached = min(inputs, cached)
        writes = min(inputs - cached, writes)
        r = self.rates
        usd = (
            (inputs - cached - writes) * r.input
            + writes * r.cache_write
            + cached * r.cached
            + outputs * r.output
        ) / 1e6
        self.phases[phase] += usd
        self.last_input = inputs
        self.records.append(
            dict(
                phase=phase,
                input=inputs,
                output=outputs,
                cached=cached,
                cache_write=writes,
                estimated=estimated,
                usd=usd,
            )
        )
