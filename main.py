"""Still-water laps: a low-risk pump.fun replay bot (agent-fun/replay/v2).

The minimum bar is a round trip of at least 0.01 SOL on 20 coins with drawdown under 50%. On the dev
window nothing tried (graduation chasing, buy bursts, dips, fresh-launch snipes, run-ups) beats the
1.25%-each-way curve fee once its three luckiest coins are taken out, so this bot does not bet on
coins at all. It meets the bar as cheaply as it can, then holds cash:

  * 20 laps, each a 0.01001 SOL buy followed by a sell of every token as soon as the buy lands;
  * each lap on a still curve: a mature coin (at least MIN_AGE slots old, past its launch-bundle
    dumps) holding 15 to 60 SOL of real reserve (the 1%-of-reserve size cap is far above the lap,
    completion far away), with no recorded trade for STILL_SLOTS slots and fewer than
    BUSY_TRADES trades in the last BUSY_WINDOW slots. A bonding curve's price is a pure function of
    its reserves, so if no one else trades between our buy and our sell, the two cancel exactly and
    the lap costs only its fees: 2 x 1.25% of 0.01 SOL plus two 105,000-lamport transaction fees,
    about 0.000457 SOL. On the dev window about 88% of laps picked this way saw no outside trade;
    a stricter busy limit (3 trades) was tried and only pushed more laps into the relaxed filter;
  * a sell that is refused or fails is sent again; a curve that completes is closed by the replay;
  * if the 20 laps are not done RELAX_AFTER slots into the window, the filter widens (3 to 60 SOL,
    10 still slots, no busy limit) so the minimum bar is still met.

Deterministic: no clock, no randomness, only insertion-ordered dicts fed by the batches.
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
REAL_LO = 15 * SOL
REAL_HI = 60 * SOL
STILL_SLOTS = 40
BUSY_WINDOW = 300
BUSY_TRADES = 6
MIN_AGE = 1000
RELAX_AFTER = 30_000
RELAXED_REAL_LO = 3 * SOL
RELAXED_REAL_HI = 60 * SOL
RELAXED_STILL_SLOTS = 10
PARALLEL = 4                       # under the 5 open positions cap
BUY_SLIPPAGE_BPS = 300
SELL_SLIPPAGE_BPS = 3000
MAX_SELLS = 50

done = set()         # mints whose lap closed after a buy of at least ROUND_TRIP_MIN
used = set()         # mints already lapped (never twice)
active = {}          # mint -> {"stage": "buy"|"hold"|"sell", "bought": int, "sells": int}
seen = {}            # candidate mints: traded with at least RELAXED_REAL_LO of real reserve
tape = {}            # mint -> slots of its recent recorded trades (for the busy check)
start = []           # slot of the first batch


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
        if int(e["real_quote_reserves"]) >= RELAXED_REAL_LO:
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


def is_still(state, mint, curve, relaxed):
    if curve.created_slot is None or state.slot - curve.created_slot < MIN_AGE:
        return False
    lo, hi = (RELAXED_REAL_LO, RELAXED_REAL_HI) if relaxed else (REAL_LO, REAL_HI)
    if not lo <= curve.real_quote_reserves <= hi:
        return False
    if state.max_buy_lamports(mint) < 2 * LAP:
        return False
    if state.slot - curve.reserves_slot < (RELAXED_STILL_SLOTS if relaxed else STILL_SLOTS):
        return False
    if not relaxed:
        slots = tape.get(mint, [])
        recent = len(slots) - bisect.bisect_left(slots, state.slot - BUSY_WINDOW)
        if recent >= BUSY_TRADES:
            return False
    return True


def buy_orders(state, room):
    orders = []
    relaxed = state.slot - start[0] >= RELAX_AFTER
    tx = state.tx_fee_lamports()
    free = state.free_cash_lamports()
    for mint in list(seen):
        if room <= 0 or free < LAP + 2 * tx:
            break
        curve = state.curves[mint]
        if mint in used or curve.complete or curve.real_quote_reserves < RELAXED_REAL_LO:
            del seen[mint]
            continue
        if not is_still(state, mint, curve, relaxed):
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
        orders += buy_orders(state, room)
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
