"""Still-water laps: a low-risk pump.fun replay bot (agent-fun/replay/v2), draft.

The minimum bar is a round trip of at least 0.01 SOL on 20 coins with drawdown under 50%. Nothing on
the dev window beats the 1.25%-each-way curve fee reliably, so this bot meets the bar as cheaply as it
can and then holds cash: one small lap (buy, then sell everything as soon as the buy lands) on each
of 20 calm curves.

Run by the grader as ``python3 -P -s /bot/main.py``; the SDK shim is vendored in vendor/.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL
LAP = 10_010_000
COINS = 20
REAL_LO = 15 * SOL
REAL_HI = 60 * SOL
STILL_SLOTS = 40
MIN_AGE = 1000
PARALLEL = 4

done = set()
used = set()
active = {}          # mint -> [stage, lamports bought]
seen = {}            # mints with enough real reserve to consider


def on_batch(state, batch):
    for f in batch["fills"]:
        a = active.get(f["mint"])
        if a is None:
            continue
        if f["side"] == "buy":
            if f["status"] == "filled":
                a[0] = "hold"
                a[1] += int(f["quote_lamports"])
            else:
                del active[f["mint"]]
        elif f["status"] == "filled" and f["mint"] not in state.positions:
            if a[1] >= 10_000_000:
                done.add(f["mint"])
            del active[f["mint"]]
        else:
            a[0] = "hold"

    for e in batch["events"]:
        if e["event"] == "TradeEvent" and int(e["real_quote_reserves"]) >= REAL_LO and e["mint"] not in used:
            seen[e["mint"]] = None

    orders = []
    for mint, a in list(active.items()):
        if a[0] != "hold":
            continue
        pos = state.positions.get(mint)
        if pos is None:
            del active[mint]
            continue
        orders.append({"side": "sell", "mint": mint, "token_amount": pos.token_amount, "max_slippage_bps": 3000})
        a[0] = "sell"

    room = min(PARALLEL - len(active), COINS - len(done) - len(active))
    for mint in list(seen):
        if room <= 0:
            break
        c = state.curves[mint]
        if mint in used or c.complete:
            del seen[mint]
            continue
        if c.created_slot is None or state.slot - c.created_slot < MIN_AGE:
            continue
        if not REAL_LO <= c.real_quote_reserves <= REAL_HI or state.slot - c.reserves_slot < STILL_SLOTS:
            continue
        orders.append({"side": "buy", "mint": mint, "quote_lamports": LAP, "max_slippage_bps": 300})
        used.add(mint)
        active[mint] = ["buy", 0]
        room -= 1
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
