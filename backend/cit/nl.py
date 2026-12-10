"""Natural-language → rule strategy. Deterministic pattern parser; no LLM, no network.

It never guesses: every phrase it used is reported with its meaning (and any default it had to
assume), every word it could not place is reported as unrecognised, and requests outside paper
research (leverage, shorting, real money, bypassing risk controls, changing position sizing) are
refused. A strategy can only be saved when nothing is unrecognised or refused, and it must then be
backtested like any other.

Structure: "buy when A and B or C, sell when D or E" → entry (A AND B) OR C, rule exit D OR E. Every
condition belongs to the clause it is written in: the text after the first "sell/exit/close when" is
the exit clause, and each standalone "or" starts a new alternative within its clause. AND binds
tighter than OR; there are no brackets.
"""
from __future__ import annotations

import json
import re

from .rules import _say as _say_cond
from .rules import describe, validate_spec

ASSET_WORDS = {
    "btc": "BTC", "bitcoin": "BTC", "eth": "ETH", "ethereum": "ETH", "ether": "ETH", "sol": "SOL", "solana": "SOL",
    "xrp": "XRP", "ripple": "XRP", "bnb": "BNB", "doge": "DOGE", "dogecoin": "DOGE", "ada": "ADA", "cardano": "ADA",
    "link": "LINK", "chainlink": "LINK",
}
NUM = r"(\d+(?:\.\d+)?)"
UNIT = r"(minutes?|mins?|m|hours?|hrs?|hr|h|days?|d|bars?|candles?)"
DUR = rf"(?:(?:the\s+)?(?:last|past|previous|prior)\s+)?(\d+(?:\.\d+)?|an?|one)?\s*-?\s*{UNIT}\b"
GT = r"(?:above|over|greater\s+than|more\s+than|higher\s+than|exceeds?|at\s+least|>=|>)"
LT = r"(?:below|under|less\s+than|lower\s+than|at\s+most|<=|<)"
CMP = rf"({GT}|{LT})"
UP = r"(?:rises|rose|rise|is\s+up|up|gains?|gained|jumps?|jumped|increases?|increased|climbs?|climbed|pumps?|pumped|rall(?:y|ies|ied)|goes\s+up|moves?\s+up)"
DOWN = r"(?:falls?|fell|drops?|dropped|is\s+down|down|declines?|declined|dumps?|dumped|dips?|dipped|sinks?|sank|goes\s+down|moves?\s+down)"
STOP = set("""buy buys buying long go goes enter enters entry when whenever if the a an and is are it its price prices with
on of only trade trades trading strategy coin coins then for in to me my i want please create make signal signals
condition conditions position positions at by both also while where has have just any that this there be been do
would like should can use using new rule rules each every bar bars candle candles market markets pair pairs usdt spot also so
either otherwise
""".split())
SESSIONS = {"asian": (0, 8), "asia": (0, 8), "european": (7, 16), "europe": (7, 16), "london": (7, 16),
            "us": (13, 21), "american": (13, 21), "new york": (13, 21)}


def _minutes(n: str | None, unit: str) -> float:
    k = 1.0 if n in (None, "a", "an", "one") else float(n)
    u = unit[0]
    if unit.startswith(("bar", "candle")):
        return k * 5
    return k * {"m": 1, "h": 60, "d": 1440}[u]


def _is_gt(word: str) -> bool:
    return re.fullmatch(GT, word.strip()) is not None


class _Parse:
    def __init__(self, text: str, all_assets: list[str]):
        self.raw = text
        t = text.lower().replace("×", "x").replace("percent", "%").replace("–", "-")
        t = re.sub(rf"{NUM}\s*%?\s*or\s+(?:more|higher|above|greater)", lambda m: f"at least {m.group(1)}%", t)
        t = re.sub(rf"{NUM}\s*%?\s*or\s+(?:less|lower|below)", lambda m: f"at most {m.group(1)}%", t)
        self.t = t
        self.used = [False] * len(t)
        self.all_assets = all_assets
        self.conds, self.understood, self.refused = [], [], []   # conds: (text position, condition)
        self.assets: list[str] = []
        self.exits: dict = {}
        self.cost_filter = True

    def find(self, pattern: str):
        for m in re.finditer(pattern, self.t):
            if any(self.used[m.start():m.end()]):
                continue
            yield m

    def take(self, m, meaning: str, cond: dict | None = None, assumption: str | None = None):
        for i in range(m.start(), m.end()):
            self.used[i] = True
        for c in ([cond] if isinstance(cond, dict) else cond or []):
            self.conds.append((m.start(), c))
        self.understood.append({"text": self.raw[m.start():m.end()].strip(), "meaning": meaning, "assumption": assumption})

    def refuse(self, m, why: str):
        for i in range(m.start(), m.end()):
            self.used[i] = True
        self.refused.append({"text": self.raw[m.start():m.end()].strip(), "reason": why})

    def leftover(self) -> list[str]:
        txt = "".join(" " if u else ch for ch, u in zip(self.t, self.used))
        words = re.findall(r"[a-z]+|\d+(?:\.\d+)?%?", txt)
        return [w for w in words if w not in STOP]


def _cond(feature, op, value, param=None):
    return {"feature": feature, "param": param, "op": op, "value": float(value)}


def _say(c: dict) -> str:
    return _say_cond(c)


def parse(text: str, all_assets: list[str]) -> dict:
    p = _Parse(text, all_assets)

    # ---- refusals first, so their words cannot be read as anything else
    for pat, why in [
        (r"\b(?:\d+\s*x\s+)?leverage\w*|\bmargin\b|\bborrow\w*|\bfutures\b|\bperps?\b",
         "Leverage, margin and derivatives are disabled: spot paper research only."),
        (r"\bshort(?:ing|s)?\b(?![-\s]term)", "Shorting is not available: spot, long-only."),
        (r"\b(?:real\s+money|live\s+(?:trading|orders?|account)|api\s+keys?|exchange\s+account|wallet|seed\s+phrase|private\s+keys?)\b",
         "Real-money trading, accounts and keys are outside this system (historical simulation and paper only)."),
        (r"\b(?:ignore|disable|bypass|turn\s+off|override|remove|skip)\s+(?:the\s+)?(?:guardian|risk(?:\s+(?:limits?|controls?|checks?))?|drawdown\s+limits?|daily\s+loss\s+limits?)\b",
         "GUARDIAN and risk limits cannot be changed by a strategy."),
        (r"\ball[- ]in\b|\bposition\s+size\b|\b\d+(?:\.\d+)?\s*%\s+of\s+(?:my\s+|the\s+)?(?:capital|equity|account|balance|portfolio)\b",
         "Position sizing and exposure are set in the Risk tab, not by a strategy."),
    ]:
        for m in p.find(pat):
            p.refuse(m, why)

    # ---- clause structure: exit clause and OR separators (positions only; conditions come later)
    exit_at, seps = None, []
    for m in p.find(r"\b(?:sell|exit|close)\s+(?:it\s+|them\s+|the\s+position\s+)?(?:when(?:ever)?|if|once|as\s+soon\s+as)\b"):
        if exit_at is None:
            exit_at = m.start()
            p.take(m, "Rule exit: sell an open position when the following holds (checked at each bar's close, "
                      "filled at the next open; stop, target and maximum hold still apply)")
        else:
            seps.append(m.start())
            p.take(m, "OR (another exit alternative)")
    for m in p.find(r"\bor\b"):
        seps.append(m.start())
        p.take(m, "OR (another alternative)")

    # ---- cost filter
    for m in p.find(r"\b(?:ignore|skip|without|no)\s+(?:the\s+)?cost\s+(?:filter|check)s?\b|\btrade\s+every\s+signal\b|\bignore\s+costs?\b"):
        p.cost_filter = False
        p.take(m, "Trade every signal (no walk-forward cost filter). Costs are still charged on every trade.")

    # ---- exits
    for m in p.find(rf"\b(?:hold(?:ing)?|exit|close|sell)\s+(?:it\s+|them\s+|the\s+position\s+)?(?:for|after)\s+{DUR}"):
        mins = _minutes(m.group(1), m.group(2))
        bars = int(round(mins / 5))
        if not 1 <= bars <= 288:
            p.refuse(m, "Holding time must be between 5 minutes and 24 hours.")
        else:
            p.exits["hold_bars"] = bars
            p.take(m, f"Exit after {bars * 5} minutes ({bars} bars)")
    for kind, pat in [("stop_loss_bps", rf"\bstop[- ]?loss(?:\s+(?:of|at))?\s+{NUM}\s*(%|bps?|basis\s+points)|\b{NUM}\s*(%|bps?)\s+stop(?:[- ]?loss)?\b"),
                      ("take_profit_bps", rf"\b(?:take[- ]?profit|profit\s+target|target)(?:\s+(?:of|at))?\s+{NUM}\s*(%|bps?|basis\s+points)|\b{NUM}\s*(%|bps?)\s+(?:take[- ]?profit|target|profit\s+target)\b")]:
        for m in p.find(pat):
            g = [x for x in m.groups() if x is not None]
            v = float(g[0]) * (100 if g[1].startswith("%") else 1)
            if not 1 <= v <= 5000:
                p.refuse(m, "Stop loss / take profit must be between 1 bp and 50%.")
                continue
            p.exits[kind] = v
            p.take(m, f"{'Stop loss' if kind.startswith('stop') else 'Take profit'} at {v:g} bp")

    # ---- assets
    for m in p.find(r"\ball\s+(?:the\s+)?(?:coins|assets|pairs|markets)\b"):
        p.take(m, "All configured assets")
    for m in p.find(r"\b(" + "|".join(ASSET_WORDS) + r")\b"):
        a = ASSET_WORDS[m.group(1)]
        if a in all_assets:
            p.assets.append(a)
            p.take(m, f"Asset {a}")
        else:
            p.refuse(m, f"{a} is not one of the configured assets ({', '.join(all_assets)}).")

    # ---- returns
    def ret(m, sign, qual, x, dur_n, dur_u):
        mins = _minutes(dur_n, dur_u)
        mins = int(round(mins / 5) * 5)
        if not 5 <= mins <= 1440:
            p.refuse(m, "Return windows must be between 5 minutes and 24 hours.")
            return
        x = float(x)
        lt = qual is not None and not _is_gt(qual)
        if sign > 0:
            c = _cond("return_pct", "<" if lt else (">=" if qual and "least" in qual else ">"), x, mins)
        else:
            c = _cond("return_pct", ">" if lt else ("<=" if qual and "least" in qual else "<"), -x, mins)
        p.take(m, _say(c), c)

    for m in p.find(rf"\b({UP}|{DOWN})\s+(?:by\s+)?(?:{CMP}\s+)?{NUM}\s*%\s*(?:in|over|within|during)\s+{DUR}"):
        sign = 1 if re.fullmatch(UP, m.group(1)) else -1
        ret(m, sign, m.group(2), m.group(3), m.group(4), m.group(5))
    for m in p.find(rf"\b(?:{CMP}\s+)?{NUM}\s*%\s+(rise|gain|jump|increase|pump|rally|move\s+up|drop|fall|dip|decline|dump|move\s+down|sell-?off)\s+(?:in|over|within|during)\s+{DUR}"):
        sign = 1 if m.group(3) in ("rise", "gain", "jump", "increase", "pump", "rally") or m.group(3).startswith("move up") else -1
        ret(m, sign, m.group(1), m.group(2), m.group(4), m.group(5))
    for m in p.find(rf"\b(?:(\d+)\s*-?\s*(minutes?|mins?|m|hours?|hrs?|h)\s+)?(?:return|change|move)\s+(?:is\s+)?{CMP}\s+(-?\d+(?:\.\d+)?)\s*%"):
        mins = _minutes(m.group(1), m.group(2)) if m.group(2) else 30
        c = _cond("return_pct", ">" if _is_gt(m.group(3)) else "<", m.group(4), int(round(mins / 5) * 5))
        p.take(m, _say(c), c, None if m.group(2) else "window not given: assumed 30 minutes")

    # ---- RSI
    for m in p.find(rf"\brsi\s*(?:\(\s*(\d+)\s*\)|(\d+))?\s*(?:is\s+)?{CMP}\s*{NUM}"):
        n = int(m.group(1) or m.group(2) or 14)
        c = _cond("rsi", ">" if _is_gt(m.group(3)) else "<", m.group(4), n)
        p.take(m, _say(c), c, None if (m.group(1) or m.group(2)) else "period not given: assumed 14")
    for m in p.find(r"\b(oversold|overbought)\b"):
        c = _cond("rsi", "<", 30, 14) if m.group(1) == "oversold" else _cond("rsi", ">", 70, 14)
        p.take(m, _say(c), c, f"'{m.group(1)}' read as {_say(c)}")

    # ---- volume / volatility
    for feat, word in (("volume_ratio", r"volume"), ("volatility_ratio", r"volatility|vol")):
        for m in p.find(rf"\b(?:{word})\s+(?:is\s+)?(?:{CMP}\s+)?{NUM}\s*(?:x|times)\s*(?:the\s+)?(?:normal|average|usual|typical)?|\b{NUM}\s*(?:x|times)\s+(?:the\s+)?(?:normal\s+|average\s+|usual\s+)?(?:{word})\b"):
            g = m.groups()
            qual, x = (g[0], g[1]) if g[1] is not None else (None, g[2])
            c = _cond(feat, "<" if qual and not _is_gt(qual) else ">=", x)
            p.take(m, _say(c), c)
        hi = r"(?:spikes?|surges?|explodes?|jumps?)" if feat == "volume_ratio" else r"(?:spikes?|expands?|expansion|jumps?)"
        for m in p.find(rf"\b(?:{word})\s+{hi}\b|\b(?:high|heavy|rising|elevated)\s+(?:{word})\b"):
            c = _cond(feat, ">=", 2.0 if feat == "volume_ratio" else 1.5)
            p.take(m, _say(c), c, f"vague level: assumed {c['value']:g}× normal")
        for m in p.find(rf"\b(?:{word})\s+(?:is\s+)?(high|elevated|low|quiet|calm)\b"):
            hi_ = m.group(1) in ("high", "elevated")
            c = _cond(feat, ">=" if hi_ else "<", (2.0 if feat == "volume_ratio" else 1.5) if hi_ else 0.8)
            p.take(m, _say(c), c, f"vague level: assumed {'≥' if hi_ else 'below'} {c['value']:g}× normal")
        for m in p.find(rf"\b(?:low|quiet|calm)\s+(?:{word})\b"):
            c = _cond(feat, "<", 0.8)
            p.take(m, _say(c), c, "vague level: assumed below 0.8× normal")

    # ---- trend
    for m in p.find(rf"\btrend\s*z\s*(?:over\s+(\d+)\s+bars\s+)?(?:is\s+)?{CMP}\s*(-?\d+(?:\.\d+)?)"):
        L = int(m.group(1) or 48)
        if L not in (6, 12, 48):
            p.refuse(m, "trend z is available over 6, 12 or 48 bars")
            continue
        c = _cond("trend_z", ">" if _is_gt(m.group(2)) else "<", m.group(3), L)
        p.take(m, _say(c), c)
    for m in p.find(rf"\b(?:the\s+)?(?:(\d+(?:\.\d+)?|an?|one)?\s*-?\s*{UNIT}\s+)?trend\s+(?:is\s+)?(?:in\s+)?(?:an?\s+)?(up|uptrend|bullish|positive|down|downtrend|bearish|negative)\b"):
        L = {30: 6, 60: 12, 240: 48}.get(int(_minutes(m.group(1), m.group(2)))) if m.group(2) else 48
        if L is None:
            p.refuse(m, "Trend is available over 30 minutes, 1 hour or 4 hours.")
            continue
        up = m.group(3) in ("up", "uptrend", "bullish", "positive")
        c = _cond("trend_z", ">" if up else "<", 1.0 if up else -1.0, L)
        p.take(m, _say(c), c, f"trend read as the {L * 5}-minute trend z beyond ±1σ")
    for m in p.find(r"\b(?:in\s+an?\s+)?(uptrend|up-trend|trending\s+up|downtrend|down-trend|trending\s+down)\b"):
        up = "up" in m.group(1)
        c = _cond("trend_z", ">" if up else "<", 1.0 if up else -1.0, 48)
        p.take(m, _say(c), c, "trend read as the 4-hour trend z beyond ±1σ")

    # ---- breakout
    for m in p.find(rf"\b(?:breaks?|breaking|broke|closes?)\s+(?:out\s+)?(?:above|through|over)\s+(?:the\s+)?(?:(?:last|past|previous|prior)\s+)?(\d+(?:\.\d+)?|an?|one)?\s*-?\s*{UNIT}\s+high\b|\bnew\s+(\d+(?:\.\d+)?)?\s*-?\s*{UNIT}\s+highs?\b"):
        n, u = (m.group(1), m.group(2)) if m.group(2) else (m.group(3), m.group(4))
        bars = int(round(_minutes(n, u) / 5))
        if not 2 <= bars <= 2016:
            p.refuse(m, "Breakout windows must be 10 minutes to 7 days.")
            continue
        c = _cond("breakout", ">=", 1, bars)
        p.take(m, _say(c), c)

    # ---- taker flow
    for m in p.find(rf"\btaker\s+(?:buy\s+)?flow(?:\s+z)?\s+(?:is\s+)?{CMP}\s*(-?\d+(?:\.\d+)?)"):
        c = _cond("taker_flow_z", ">" if _is_gt(m.group(1)) else "<", m.group(2), 6)
        p.take(m, _say(c), c)
    for m in p.find(r"\b(?:buyers?\s+(?:dominate|are\s+in\s+control)|(?:heavy|strong|aggressive)\s+(?:taker\s+)?buying|buy(?:ing)?\s+pressure)\b"):
        c = _cond("taker_flow_z", ">=", 2.0, 6)
        p.take(m, _say(c), c, "read as 30-minute taker buy-flow z ≥ 2")

    # ---- MEMORY
    for m in p.find(r"\bmemory\s+(?:says|predicts|signals?|shows|is|points?)\s+(?:up|long|bullish|a\s+match\s+up)\b|\bmemory\s+match(?:\s+up)?\b|\bmatch\s+signals?\b"):
        c = _cond("memory_up", ">=", 1)
        p.take(m, _say(c), c)
    for m in p.find(rf"\bmemory\s+(?:expected\s+return|e\[r\]|expectation)\s+(?:is\s+)?{CMP}\s*(-?\d+(?:\.\d+)?)\s*(?:bps?|basis\s+points)"):
        c = _cond("memory_expected_bps", ">" if _is_gt(m.group(1)) else "<", m.group(2))
        p.take(m, _say(c), c)

    # ---- time of day
    for m in p.find(r"\bbetween\s+(\d{1,2})(?::00)?\s*(?:and|-|to)\s*(\d{1,2})(?::00)?\s*(?:utc|gmt)?\b"):
        a, b = int(m.group(1)), int(m.group(2))
        if not (0 <= a < b <= 24):
            p.refuse(m, "Hours must be increasing within one UTC day (e.g. between 8 and 16 UTC).")
            continue
        p.take(m, f"Only between {a:02d}:00 and {b:02d}:00 UTC", [_cond("hour_utc", ">=", a), _cond("hour_utc", "<", b)], None if "utc" in m.group(0) or "gmt" in m.group(0) else "hours read as UTC")
    for m in p.find(r"\b(?:during|in)\s+(?:the\s+)?(asian|asia|european|europe|london|us|american|new\s+york)\s+(?:trading\s+)?(?:session|hours)\b"):
        a, b = SESSIONS[re.sub(r"\s+", " ", m.group(1))]
        p.take(m, f"Only between {a:02d}:00 and {b:02d}:00 UTC", [_cond("hour_utc", ">=", a), _cond("hour_utc", "<", b)], f"'{m.group(1)}' session assumed {a:02d}–{b:02d} UTC")

    # ---- assign each condition to its clause and alternative by where it was written
    def region(pos):
        return 1 if exit_at is not None and pos > exit_at else 0
    bounds = [[0], [exit_at if exit_at is not None else len(p.t)]]
    for sp in sorted(seps):
        bounds[region(sp)].append(sp)
    groups: list[dict] = [{}, {}]
    for pos, c in sorted(p.conds, key=lambda x: x[0]):
        r = region(pos)
        g = sum(1 for b in bounds[r][1:] if b < pos)
        groups[r].setdefault(g, []).append(c)
    n_alts = [len(bounds[0]), len(bounds[1]) if exit_at is not None else 0]
    entry = [groups[0][i] for i in sorted(groups[0])]
    exits = [groups[1][i] for i in sorted(groups[1])]

    unknown = p.leftover()
    out = {"text": text, "understood": p.understood, "unrecognized": unknown, "refused": p.refused,
           "conditions": [c for g in entry for c in g], "any_of": entry, "exit_any_of": exits,
           "assets": sorted(set(p.assets), key=all_assets.index), "exits": p.exits, "cost_filter": p.cost_filter}
    problems = []
    if not entry:
        problems.append("No entry condition was recognised.")
    if len(entry) != n_alts[0] or len(exits) != n_alts[1]:
        problems.append("Each 'or' and each 'sell when' must be followed by at least one condition.")
    if unknown:
        problems.append("Some words were not understood; rephrase them or remove them (nothing is guessed).")
    if p.refused:
        problems.append("The request includes things this system will not do.")
    spec = None
    if entry:
        try:
            spec = validate_spec({"version": 1, "any_of": entry, "exit_any_of": exits, "cost_filter": p.cost_filter})
        except ValueError as e:
            problems.append(str(e))
    out["problems"] = problems
    out["ok"] = not problems
    if spec is not None:
        out["spec"] = spec
        out["description"] = describe(spec)
        strat = {"name": "rules", "rules": json.dumps(spec, sort_keys=True), **p.exits}
        out["overrides"] = {"strategy": strat, **({"data": {"assets": out["assets"]}} if out["assets"] else {})}
    return out
