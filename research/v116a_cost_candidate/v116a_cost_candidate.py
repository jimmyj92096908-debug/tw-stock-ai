"""Offline Chapter 9 research costs. No orders or broker validation.
Amounts in integer cents; rounding upward to cents is a research convention,
NOT a verified broker rounding rule. No exchange tick or fill inference.
Each call represents one separately charged execution; real aggregation unknown.
"""
from dataclasses import dataclass

SCENARIOS = (5, 10, 25)
MODEL_RELEASE = 'BLOCKED'

@dataclass(frozen=True)
class Cost:
    gross_cents: int
    fee_cents: int
    tax_cents: int
    cash_delta_cents: int


def charge(price_cents, shares, side, lot):
    """Calculate costs on supplied hypothetical execution price, no slippage twice."""
    if (type(price_cents) is not int or not 0 < price_cents <= 10**12
            or type(shares) is not int or not 0 < shares <= 10**12
            or side not in ('BUY', 'SELL') or lot not in ('ROUND', 'ODD')):
        raise ValueError('INPUT')
    if (lot == 'ROUND' and shares % 1000 != 0) or (lot == 'ODD' and shares >= 1000):
        raise ValueError('LOT_SCOPE')
    gross = price_cents * shares
    fee = max(2000 if lot == 'ROUND' else 100, (gross * 1425 + 999999) // 1000000)
    tax = (gross * 3 + 999) // 1000 if side == 'SELL' else 0
    delta = -(gross + fee) if side == 'BUY' else gross - fee - tax
    return Cost(gross, fee, tax, delta)


def scenario_price(reference_cents, side, bps):
    """Adverse cent-rounded price scenario only; not tick-valid or guaranteed fill."""
    if (type(reference_cents) is not int or not 0 < reference_cents <= 10**12
            or type(bps) is not int or bps not in SCENARIOS or side not in ('BUY', 'SELL')):
        raise ValueError('SCENARIO_INPUT')
    n = reference_cents * (10000 + bps if side == 'BUY' else 10000 - bps)
    result = (n + 9999) // 10000 if side == 'BUY' else n // 10000
    if not 0 < result <= 10**12:
        raise ValueError('SCENARIO_PRICE')
    return result
