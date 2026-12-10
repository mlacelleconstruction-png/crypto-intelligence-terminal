"""STRATEGY LAB rule language: user-defined long-only entry rules, evaluated causally.

A rule strategy is a JSON spec (stored as text in `[strategy] rules`):

    {"version": 1,
     "any_of": [[cond, cond], [cond]],        # entry: OR of AND-groups   ("conditions": [...] = one group)
     "exit_any_of": [[cond]],                 # optional rule exit: OR of AND-groups
     "cost_filter": true, "min_history": 100}
    cond = {"feature": "return_pct", "param": 30, "op": ">", "value": 1.0}

Every feature at bar t uses data up to bar t's close only. Entries fill at t+1 open. A rule exit that
holds at the close of bar u (u at or after the entry bar) closes the position at u+1 open, before that
bar's stop/target/time checks; the stop, target and maximum hold time still apply. With `cost_filter`
(default) a signal is traded only if the walk-forward mean raw return of all EARLIER signals of the same
rule — measured to their own exit (rule exit or maximum hold) and counted only once that exit was
known — exceeds the configured cost hurdle. Rules never touch risk limits, sizing, costs or GUARDIAN;
long-only spot.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd

from .data.store import Panel

OPS = {">": np.greater, ">=": np.greater_equal, "<": np.less, "<=": np.less_equal}
MAX_CONDITIONS = 12                  # entry + exit, all groups
MAX_GROUPS = 4


@dataclass(frozen=True)
class Feature:
    label: str                      # for describe(); "{p}" is replaced by the param
    unit: str
    params: tuple | None            # allowed params (None = no param)
    default: int | None
    needs: str = ""                 # "memory" | "taker" | ""
    lookback: Callable | None = None  # bars of history the feature needs

FEATURES: dict[str, Feature] = {
    "return_pct": Feature("{p}-minute return", "%", tuple(range(5, 1441, 5)), 30, lookback=lambda p: p // 5),
    "rsi": Feature("RSI({p})", "", tuple(range(2, 101)), 14, lookback=lambda p: 10 * p),
    "trend_z": Feature("trend z over {p} bars", "σ", (6, 12, 48), 48, lookback=lambda p: 288 + p),
    "volume_ratio": Feature("volume vs normal", "×", None, None, lookback=lambda p: 294),
    "volatility_ratio": Feature("volatility vs normal", "×", None, None, lookback=lambda p: 300),
    "breakout": Feature("close above the prior {p}-bar high", "", tuple(range(2, 2017)), 48, lookback=lambda p: p),
    "taker_flow_z": Feature("taker buy-flow z ({p} bars)", "σ", (1, 6, 12), 6, needs="taker", lookback=lambda p: 300),
    "hour_utc": Feature("hour of day (UTC)", "h", None, None, lookback=lambda p: 0),
    "memory_up": Feature("MEMORY MATCH pointing up", "", None, None, needs="memory", lookback=lambda p: 0),
    "memory_expected_bps": Feature("MEMORY calibrated E[30m]", "bp", None, None, needs="memory", lookback=lambda p: 0),
}


class RuleError(ValueError):
    pass


def _cond(c: dict) -> dict:
    if not isinstance(c, dict):
        raise RuleError("each condition must be an object")
    f = FEATURES.get(c.get("feature"))
    if f is None:
        raise RuleError(f"unknown feature {c.get('feature')!r}")
    p = c.get("param", f.default)
    if f.params is None:
        p = None
    elif p not in f.params:
        raise RuleError(f"{c['feature']}: parameter {p!r} not allowed")
    if c.get("op") not in OPS:
        raise RuleError(f"operator must be one of {list(OPS)}")
    try:
        v = float(c.get("value"))
    except (TypeError, ValueError):
        raise RuleError(f"{c['feature']}: value must be a number") from None
    if not math.isfinite(v):
        raise RuleError(f"{c['feature']}: value must be finite")
    return {"feature": c["feature"], "param": p, "op": c["op"], "value": v}


def _groups(raw, what: str, required: bool) -> list[list[dict]]:
    if raw is None or raw == []:
        if required:
            raise RuleError(f"a rule needs at least one {what} condition")
        return []
    if not isinstance(raw, list) or not all(isinstance(g, list) and g for g in raw):
        raise RuleError(f"{what}: expected a list of non-empty condition groups")
    if len(raw) > MAX_GROUPS:
        raise RuleError(f"{what}: at most {MAX_GROUPS} OR-alternatives")
    return [[_cond(c) for c in g] for g in raw]


def validate_spec(spec: dict) -> dict:
    """Normalise and validate a spec. Raises RuleError with a readable message."""
    if not isinstance(spec, dict) or spec.get("version", 1) != 1:
        raise RuleError("rule spec must be an object with version 1")
    if "conditions" in spec and "any_of" in spec:
        raise RuleError("give either conditions or any_of, not both")
    entry = _groups([spec["conditions"]] if "conditions" in spec else spec.get("any_of"), "entry", True)
    exits = _groups(spec.get("exit_any_of"), "exit", False)
    n = sum(map(len, entry)) + sum(map(len, exits))
    if n > MAX_CONDITIONS:
        raise RuleError(f"at most {MAX_CONDITIONS} conditions in total")
    mh = int(spec.get("min_history", 100))
    if not 20 <= mh <= 100_000:
        raise RuleError("min_history must be 20..100000")
    return {"version": 1, "any_of": entry, "exit_any_of": exits, "cost_filter": bool(spec.get("cost_filter", True)),
            "min_history": mh}


def parse_spec(text: str) -> dict:
    try:
        return validate_spec(json.loads(text))
    except json.JSONDecodeError as e:
        raise RuleError(f"rules is not valid JSON: {e}") from None


def all_conditions(spec: dict) -> list[dict]:
    return [c for g in spec["any_of"] + spec["exit_any_of"] for c in g]


def needs(spec: dict) -> set[str]:
    return {FEATURES[c["feature"]].needs for c in all_conditions(spec)} - {""}


def lookback(spec: dict) -> int:
    return max(FEATURES[c["feature"]].lookback(c["param"] or 0) for c in all_conditions(spec))


def _say(c: dict) -> str:
    f = FEATURES[c["feature"]]
    lab = f.label.replace("{p}", str(c["param"]))
    if c["feature"] in ("breakout", "memory_up"):
        return lab if (c["op"] in (">", ">=") and c["value"] >= 0.5) else f"NOT {lab}"
    return f"{lab} {c['op']} {c['value']:g}{f.unit}"


def _say_groups(groups: list[list[dict]]) -> str:
    parts = [" AND ".join(_say(c) for c in g) for g in groups]
    return parts[0] if len(parts) == 1 else " OR ".join(f"({p})" for p in parts)


def describe(spec: dict) -> str:
    s = "BUY when " + _say_groups(spec["any_of"])
    if spec["exit_any_of"]:
        s += "; SELL when " + _say_groups(spec["exit_any_of"])
    return s + ("; only if earlier signals of this rule beat costs" if spec["cost_filter"] else "; no cost filter")


# ----------------------------------------------------------------------------- features (causal)
def _rsi(close: pd.DataFrame, n: int) -> np.ndarray:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    with np.errstate(divide="ignore", invalid="ignore"):
        rsi = 100 - 100 / (1 + up / dn)
    return rsi.where(dn > 0, 100.0).where(up.notna()).to_numpy()


def _memory_arrays(panel: Panel, mem: pd.DataFrame | None) -> tuple[np.ndarray, np.ndarray]:
    up = np.full(panel.close.shape, np.nan)
    er = np.full(panel.close.shape, np.nan)
    if mem is None or not len(mem):
        return up, er
    t, a = mem["t"].to_numpy(int), mem["asset"].to_numpy(int)
    up[t, a] = ((mem["cls"] == "MATCH") & (mem["direction"] == 1)).to_numpy(float)
    col = "exp_ret_cal" if "exp_ret_cal" in mem else "exp_ret"
    er[t, a] = mem[col].to_numpy(float) * 1e4
    return up, er


def feature_array(panel: Panel, feature: str, param, mem: pd.DataFrame | None = None, _cache: dict | None = None):
    from .engines.momentum import momentum_features
    cache = _cache if _cache is not None else {}
    c = pd.DataFrame(panel.close)
    if feature == "return_pct":
        n = param // 5
        return ((c / c.shift(n) - 1) * 100).to_numpy()
    if feature == "rsi":
        return _rsi(c, param)
    if feature in ("trend_z", "volume_ratio", "volatility_ratio"):
        if "mf" not in cache:
            cache["mf"] = momentum_features(panel)
        mf = cache["mf"]
        return mf.signal("trend", param) if feature == "trend_z" else (mf.vx if feature == "volume_ratio" else mf.rx)
    if feature == "breakout":
        mx = pd.DataFrame(panel.high).rolling(param, min_periods=param).max().shift(1)
        out = np.array((c > mx).to_numpy(), dtype=float)          # writable copy (pandas 3 CoW)
        out[(mx.isna() | c.isna()).to_numpy()] = np.nan
        return out
    if feature == "taker_flow_z":
        from .engines.orderflow import flow_z
        try:
            return flow_z(panel, param)
        except ValueError as e:
            raise RuleError("taker flow needs Binance candles with taker volume") from e
    if feature == "hour_utc":
        h = pd.to_datetime(panel.ts, unit="ms").hour.to_numpy(float)
        return np.repeat(h[:, None], len(panel.assets), axis=1)
    if feature in ("memory_up", "memory_expected_bps"):
        if "mem" not in cache:
            cache["mem"] = _memory_arrays(panel, mem)
        return cache["mem"][0 if feature == "memory_up" else 1]
    raise RuleError(f"unknown feature {feature}")


def _groups_mask(panel: Panel, groups: list[list[dict]], mem, cache: dict) -> np.ndarray:
    out = np.zeros(panel.close.shape, bool)
    for g in groups:
        m = np.isfinite(panel.close)
        for cnd in g:
            x = feature_array(panel, cnd["feature"], cnd["param"], mem, cache)
            with np.errstate(invalid="ignore"):
                m &= np.isfinite(x) & OPS[cnd["op"]](x, cnd["value"])
        out |= m
    return out


def rule_mask(panel: Panel, spec: dict, mem: pd.DataFrame | None = None) -> np.ndarray:
    """(T, A) bool entry signals: any group whose conditions all hold. Unknown (NaN) inputs never signal."""
    return _groups_mask(panel, spec["any_of"], mem, {})


def exit_mask(panel: Panel, spec: dict, mem: pd.DataFrame | None = None) -> np.ndarray | None:
    """(T, A) bool: rule exit holds at the close of the bar, or None when the rule has no exit."""
    return _groups_mask(panel, spec["exit_any_of"], mem, {}) if spec["exit_any_of"] else None


def outcomes(panel: Panel, tt: np.ndarray, aa: np.ndarray, H: int, xmask: np.ndarray | None):
    """Per signal (bar t, asset a): log return close[t] -> close[e] and e, the bar at whose close the
    outcome is known. e = first u in [t+1, t+H-1] with the exit rule true (the position, entered at
    t+1 open, is then closed at u+1 open ~ close u), else t+H (time exit). NaN if beyond the data."""
    T = len(panel.ts)
    lc = np.log(panel.close)
    e = tt + H
    if xmask is not None and len(tt):
        for i, (t, a) in enumerate(zip(tt, aa)):
            hit = np.nonzero(xmask[t + 1:min(t + H, T), a])[0]
            if len(hit):
                e[i] = t + 1 + hit[0]
    y = np.full(len(tt), np.nan)
    ok = e < T
    y[ok] = lc[e[ok], aa[ok]] - lc[tt[ok], aa[ok]]
    return y, e


def walk_forward_mean(t: np.ndarray, y: np.ndarray, known_at: np.ndarray, min_samples: int) -> np.ndarray:
    """For each row i: mean of y_j over rows whose outcome was known by t_i (known_at_j <= t_i)."""
    known = np.isfinite(y)
    order = np.argsort(known_at, kind="stable")
    e_sorted, y_sorted = known_at[order], np.where(known, y, 0.0)[order]
    cs = np.concatenate([[0.0], np.cumsum(y_sorted)])
    cn = np.concatenate([[0], np.cumsum(known[order])])
    k = np.searchsorted(e_sorted, t, side="right")
    n = cn[k]
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(n >= min_samples, cs[k] / np.maximum(n, 1), np.nan)


def rules_strategy(panel: Panel, bars: np.ndarray, cfg, mem: pd.DataFrame | None = None):
    """Candidates at `bars`. exp_ret = walk-forward mean raw return of all EARLIER signals of this rule,
    each measured to its own exit (rule exit or hold_bars), counted once known. With cost_filter, trade
    only if it beats the hurdle."""
    spec = parse_spec(cfg.strategy.rules)
    H = cfg.strategy.hold_bars
    upto = int(np.max(bars)) + 1 if len(bars) else 0
    mask = rule_mask(panel, spec, mem)
    tt, aa = np.nonzero(mask[:upto])
    cols = ["t", "ts", "asset", "direction", "exp_ret", "score", "cls"]
    if not len(tt):
        return pd.DataFrame(columns=cols), pd.DataFrame(columns=cols + ["reasons"])
    y, known_at = outcomes(panel, tt, aa, H, exit_mask(panel, spec, mem))
    est = walk_forward_mean(tt, y, known_at, spec["min_history"])
    df = pd.DataFrame({"t": tt, "ts": panel.ts[tt], "asset": aa, "direction": 1, "exp_ret": est,
                       "score": est, "cls": "RULE"})
    df = df[np.isin(df["t"], bars)].reset_index(drop=True)
    if not spec["cost_filter"]:
        df["score"] = df["exp_ret"].fillna(0.0)
        df["exp_ret"] = df["exp_ret"].fillna(0.0)
        return df, pd.DataFrame(columns=cols + ["reasons"])
    hurdle = (cfg.strategy.cost_multiple * cfg.execution.round_trip_cost_bps + cfg.strategy.min_edge_bps) / 1e4
    warm = df["exp_ret"].isna()
    good = (df["exp_ret"] > hurdle) & ~warm
    rej = pd.concat([df[warm].assign(reasons="estimate_warmup", exp_ret=0.0, score=0.0),
                     df[~good & ~warm].assign(reasons="edge_below_costs")])
    return df[good].reset_index(drop=True), rej.reset_index(drop=True)
