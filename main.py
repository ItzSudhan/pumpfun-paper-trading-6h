"""Still-water laps: a low-risk pump.fun replay bot (agent-fun/replay/v2).

The minimum bar is a round trip of at least 0.01 SOL on 20 coins with drawdown under 50%. On the dev
window nothing tried (graduation chasing, buy bursts, dips, fresh-launch snipes, run-ups) beats the
1.25%-each-way curve fee once its three luckiest coins are taken out, so this bot does not bet on
coins at all. It meets the bar as cheaply as it can, then holds cash:

  * 20 laps, each a 0.01001 SOL buy followed by a sell of every token as soon as the buy lands;
  * each lap on a still curve when one is there: a mature coin (at least 1000 slots old, past its
    launch-bundle dumps) holding 15 to 60 SOL of real reserve (the 1%-of-reserve size cap is far
    above the lap, completion far away), with no recorded trade for 40 slots and fewer than 6
    trades in the last BUSY_WINDOW slots. A bonding curve's price is a pure function of its
    reserves, so if no one else trades between our buy and our sell, the two cancel exactly and
    the lap costs only its fees: 2 x 1.25% of 0.01 SOL plus two 105,000-lamport transaction fees,
    about 0.000457 SOL. On the dev window about 88% of laps picked this way saw no outside trade;
  * the laps must end well inside the 6-hour window. With a single fallback step, the 20th lap
    on the dev window (a thin 1-in-16 sample of coins) came 6 hours in, too late. So eligibility
    loosens in TIERS by time into the window (block_time, backed by a slot count): younger and
    smaller curves after 20 and 40 minutes, any liquid curve after 90. The laps now end about 1.6
    hours in on dev. Looser picks cost little: the mean price move over a lap is under 0.5% even
    on busy curves, a few millionths of a SOL on a 0.01 SOL lap;
  * a sell that is refused or fails is sent again; a curve that completes is closed by the replay.

Deterministic: no wall clock, no randomness, only insertion-ordered dicts fed by the batches.
Run by the grader as ``python3 -P -s /bot/main.py``; the SDK shim is vendored in vendor/.
"""

import bisect
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL
ROUND_TRIP_MIN = 10_000_000        # the minimum bar's buy size
LAP = 10_010_000                   # 0.1% over it, against rounding in the fill
COINS = 20                         # the minimum bar's coin count
BUSY_WINDOW = 300
# Eligibility tiers, loosening with time into the window so the 20 laps always end early:
# (from seconds, min age in slots, real reserve low, high, still slots, max trades in BUSY_WINDOW).
TIERS = (
    (0, 1000, 15 * SOL, 60 * SOL, 40, 6),
    (20 * 60, 300, 3 * SOL, 60 * SOL, 10, None),
    (40 * 60, 100, 3 * SOL // 2, 80 * SOL, 3, None),
    (90 * 60, 0, 6 * SOL // 5, 80 * SOL, 0, None),
)
FLOOR = 6 * SOL // 5               # 1.2 SOL: its 1% size cap still clears a lap
SLOTS_PER_SECOND = 4               # slots back up the block-time clock (dev runs ~4.7 a second)
PARALLEL = 4                       # under the 5 open positions cap
BUY_SLIPPAGE_BPS = 300
SELL_SLIPPAGE_BPS = 3000
MAX_SELLS = 50

done = set()         # mints whose lap closed after a buy of at least ROUND_TRIP_MIN
used = set()         # mints already lapped (never twice)
active = {}          # mint -> {"stage": "buy"|"hold"|"sell", "bought": int, "sells": int}
seen = {}            # candidate mints: traded with at least FLOOR of real reserve
tape = {}            # mint -> slots of its recent recorded trades (for the busy check)
start = []           # slot of the first batch
clock = {"t0": None, "now": None}   # first and latest block_time seen


def note_events(batch):
    for e in batch["events"]:
        if e["event"] != "TradeEvent":
            continue
        mint = e["mint"]
        if mint in used:
            continue
        slots = tape.setdefault(mint, [])
        slots.append(e["slot"])
        if len(slots) > 64:
            del slots[:32]
        if int(e["real_quote_reserves"]) >= FLOOR:
            seen[mint] = None


def note_fills(state, batch):
    for f in batch["fills"]:
        lap = active.get(f["mint"])
        if lap is None:
            continue
        if f["side"] == "buy":
            if f["status"] == "filled":
                lap["stage"] = "hold"
                lap["bought"] += int(f["quote_lamports"])
            else:
                del active[f["mint"]]
        elif f["status"] == "filled" and f["mint"] not in state.positions:
            if lap["bought"] >= ROUND_TRIP_MIN:
                done.add(f["mint"])
            del active[f["mint"]]
        else:
            lap["stage"] = "hold"


def sell_orders(state):
    orders = []
    for mint, lap in list(active.items()):
        if lap["stage"] != "hold":
            continue
        pos = state.positions.get(mint)
        if pos is None:
            # closed by the replay (the curve completed): that is a round trip too
            curve = state.curves.get(mint)
            if curve is not None and curve.complete and lap["bought"] >= ROUND_TRIP_MIN:
                done.add(mint)
            del active[mint]
            continue
        if lap["sells"] >= MAX_SELLS:
            continue
        orders.append({"side": "sell", "mint": mint, "token_amount": pos.token_amount,
                       "max_slippage_bps": SELL_SLIPPAGE_BPS})
        lap["stage"] = "sell"
        lap["sells"] += 1
    return orders


def seconds_in(state, batch):
    """Seconds into the window: by the events' block_time, or by slots if those run further."""
    for e in batch["events"]:
        t = e.get("block_time")
        if isinstance(t, int):
            clock["t0"] = t if clock["t0"] is None else clock["t0"]
            clock["now"] = t if clock["now"] is None else max(clock["now"], t)
    by_time = 0 if clock["t0"] is None else clock["now"] - clock["t0"]
    return max(by_time, (state.slot - start[0]) // SLOTS_PER_SECOND)


def is_still(state, mint, curve, tier):
    _, min_age, lo, hi, still, busy = tier
    if curve.created_slot is None or state.slot - curve.created_slot < min_age:
        return False
    if not lo <= curve.real_quote_reserves <= hi:
        return False
    if state.max_buy_lamports(mint) < LAP:
        return False
    if state.slot - curve.reserves_slot < still:
        return False
    if busy is not None:
        slots = tape.get(mint, [])
        recent = len(slots) - bisect.bisect_left(slots, state.slot - BUSY_WINDOW)
        if recent >= busy:
            return False
    return True


def buy_orders(state, room, seconds):
    orders = []
    tier = [t for t in TIERS if seconds >= t[0]][-1]
    tx = state.tx_fee_lamports()
    free = state.free_cash_lamports()
    for mint in list(seen):
        if room <= 0 or free < LAP + 2 * tx:
            break
        curve = state.curves[mint]
        if mint in used or curve.complete or curve.real_quote_reserves < FLOOR:
            del seen[mint]
            continue
        if not is_still(state, mint, curve, tier):
            continue
        orders.append({"side": "buy", "mint": mint, "quote_lamports": LAP, "max_slippage_bps": BUY_SLIPPAGE_BPS})
        used.add(mint)
        tape.pop(mint, None)
        active[mint] = {"stage": "buy", "bought": 0, "sells": 0}
        free -= LAP + 2 * tx
        room -= 1
    return orders


def on_batch(state, batch):
    if not start:
        start.append(state.slot)
    seconds = seconds_in(state, batch)
    note_fills(state, batch)
    if len(done) >= COINS and not active:
        return []
    note_events(batch)
    orders = sell_orders(state)
    caps = state.hello["caps"]
    room = min(PARALLEL - len(active), COINS - len(done) - len(active),
               caps["max_open_positions"] - state.committed_position_count(),
               caps["max_orders_per_batch"] - len(orders))
    if room > 0:
        orders += buy_orders(state, room, seconds)
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
