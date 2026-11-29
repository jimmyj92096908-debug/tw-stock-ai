"""Estimated KGI cash-equity fee policy, not verified settlement rounding.
Monetary inputs and results use integer units of NT$0.0001.
Ceiling to whole NT dollars is a conservative modelling assumption.
"""
from datetime import date

UNIT = 10000
RATE_DEN = 1000000
DISC_DEN = 10000


def ceil_div(a, b):
    return (a + b - 1) // b


def trade_cost(*, price, shares, side, product="stock", discount_bps=10000,
               trade_date=None, day_trade_verified=False):
    if (type(price) is not int or not 0 < price <= 10**12
            or type(shares) is not int or not 1 <= shares <= 9999999
            or side not in ("buy", "sell")
            or product not in ("stock", "stock_etf", "stock_daytrade")
            or type(discount_bps) is not int or not 1 <= discount_bps <= 10000):
        raise ValueError("Invalid cost inputs")
    if product == "stock_daytrade":
        try:
            parsed = date.fromisoformat(trade_date)
            valid = parsed.isoformat() == trade_date
        except (ValueError, TypeError):
            valid = False
        if (day_trade_verified is not True or shares % 1000 != 0
                or not valid or not "2017-04-28" <= trade_date <= "2027-12-31"):
            raise ValueError("Day trade eligibility or tax period unverified")
    tax_rate = {"stock": 3000, "stock_etf": 1000, "stock_daytrade": 1500}[product]
    fee = tax = 0
    for qty, minimum in ((shares - shares % 1000, 20), (shares % 1000, 1)):
        if not qty:
            continue
        gross = price * qty
        fee += max(minimum, ceil_div(gross * 1425 * discount_bps,
                                    UNIT * RATE_DEN * DISC_DEN)) * UNIT
        if side == "sell":
            tax += ceil_div(gross * tax_rate, UNIT * RATE_DEN) * UNIT
    gross = price * shares
    return dict(gross=gross, fee=fee, tax=tax,
                cash=gross + fee if side == "buy" else gross - fee - tax)


def round_trip(*, buy_price, sell_price, shares, **kwargs):
    buy = trade_cost(price=buy_price, shares=shares, side="buy", **kwargs)
    sell = trade_cost(price=sell_price, shares=shares, side="sell", **kwargs)
    return dict(buy=buy, sell=sell, net_profit=sell["cash"] - buy["cash"],
                total_costs=buy["fee"] + sell["fee"] + sell["tax"])


# Ordinary-stock tick schedule reviewed on 2026-11-30, not a historical
# point-in-time rule or the announced 2027-07-05 schedule.
MAX_PRICE = 10**12


def stock_tick_2026(price):
    if type(price) is not int or not 0 < price <= MAX_PRICE:
        raise ValueError("Invalid stock price")
    return (100 if price < 100000 else 500 if price < 500000 else
            1000 if price < 1000000 else 5000 if price < 5000000 else
            10000 if price < 10000000 else 50000)


def _continuous_sell_numerator(price, shares):
    net = 0
    for qty, minimum in ((shares - shares % 1000, 20), (shares % 1000, 1)):
        if qty:
            gross = price * qty
            net += gross * (RATE_DEN - 3000) - max(
                minimum * UNIT * RATE_DEN, gross * 1425)
    return net


def stock_break_even_2026(buy_price, shares):
    buy = trade_cost(price=buy_price, shares=shares, side="buy")
    need = buy["cash"] * RATE_DEN
    if _continuous_sell_numerator(MAX_PRICE, shares) < need:
        return None
    lo, hi = 1, MAX_PRICE
    while lo < hi:
        mid = (lo + hi) // 2
        if _continuous_sell_numerator(mid, shares) >= need:
            hi = mid
        else:
            lo = mid + 1
    tick = stock_tick_2026(lo)
    p = ceil_div(lo, tick) * tick
    for _ in range(1000):
        if p > MAX_PRICE:
            break
        if trade_cost(price=p, shares=shares, side="sell")["cash"] >= buy["cash"]:
            return p
        p += stock_tick_2026(p)
    return None
