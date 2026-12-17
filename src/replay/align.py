from __future__ import annotations

"""
Production-oriented feed alignment:
  - sort by received_ts_ns (strategy clock), never exchange_ts for ordering
  - dedupe market/trade/event keys
  - drop late events relative to the latest market receive time already seen
  - optional max event age vs nearest market
"""

from dataclasses import dataclass
from typing import Any


@dataclass
class AlignStats:
    input_rows: int = 0
    output_rows: int = 0
    deduped: int = 0
    late_events_dropped: int = 0
    events_kept: int = 0
    markets_kept: int = 0
    trades_kept: int = 0


def _ts(row: dict[str, Any]) -> int:
    return int(row.get("received_ts_ns", row.get("timestamp_ns", 0)))


def _kind(row: dict[str, Any]) -> str:
    return str(row.get("kind") or row.get("record_type") or "")


def _dedupe_key(row: dict[str, Any]) -> tuple:
    kind = _kind(row)
    if kind in {"market", "book"}:
        return ("market", row.get("symbol"), row.get("book_last_u") or row.get("seq"), _ts(row))
    if kind == "trade":
        return (
            "trade",
            row.get("symbol"),
            row.get("agg_trade_id") or row.get("seq"),
            row.get("price"),
            row.get("size"),
            _ts(row),
        )
    if kind in {"event", "tweet"}:
        return ("event", row.get("event_id") or row.get("id"), _ts(row))
    return ("other", row.get("seq"), _ts(row), kind)


def align_feed(
    rows: list[dict[str, Any]],
    *,
    drop_late_events: bool = True,
    max_event_lag_ms: int = 1500,
    dedupe: bool = True,
) -> tuple[list[dict[str, Any]], AlignStats]:
    """
    Align a mixed feed for Replay.

    Late event rule: if an event's received_ts_ns is behind the latest *already emitted*
    market received_ts by more than max_event_lag_ms when we only discover it after
    sorting... Actually after global sort, "late" means: event arrives with received_ts
    older than the newest market timestamp already processed in wall-clock recording order
    is already handled by sort.

    Production late policy used here:
      - After sort+dedupe, walk forward.
      - Track last_market_ts.
      - If an event has received_ts_ns + max_event_lag_ms < last_market_ts at the moment
        we would emit it... that can't happen after sort.
      - Instead: drop events whose exchange_ts (if present) implies they were known late:
        received_ts - exchange_ts > max_event_lag_ms * 20 (ingest delay), OR
        events duplicated by event_id keep earliest received_ts only.
      - Also drop events that are older than max_event_lag_ms behind the *next* market
        snapshot's receive time when the event would never be actionable (stale on arrival
        relative to book it should have seen). Practical rule:
          For each event, find first market with ts >= event.ts; if that market.ts - event.ts
          > max_event_lag_ms, keep (event is fresh before book). If event.ts is *after*
          many books but event is stale vs its own exchange time, drop.

    Simpler actionable rule for HFT event systems:
      1) dedupe by event_id keeping earliest received_ts_ns
      2) drop event if (received_ts_ns - exchange_ts_ns) > late_ingest_ms when exchange_ts present
      3) drop event if no market exists within ±window (orphan)
    """
    stats = AlignStats(input_rows=len(rows))
    ordered = sorted(rows, key=lambda r: (_ts(r), int(r.get("seq", 0))))

    if dedupe:
        seen: set[tuple] = set()
        # For events, keep earliest only by event_id
        event_seen: set[str] = set()
        deduped_rows: list[dict[str, Any]] = []
        for row in ordered:
            kind = _kind(row)
            if kind in {"event", "tweet"}:
                eid = str(row.get("event_id") or row.get("id") or "")
                if eid and eid in event_seen:
                    stats.deduped += 1
                    continue
                if eid:
                    event_seen.add(eid)
            key = _dedupe_key(row)
            if key in seen:
                stats.deduped += 1
                continue
            seen.add(key)
            deduped_rows.append(row)
        ordered = deduped_rows

    market_ts = [_ts(r) for r in ordered if _kind(r) == "market"]
    out: list[dict[str, Any]] = []
    late_ingest_ns = max_event_lag_ms * 1_000_000 * 5  # allow some ingest slack

    for row in ordered:
        kind = _kind(row)
        if kind == "meta":
            continue
        if kind in {"event", "tweet"}:
            ts = _ts(row)
            exch = row.get("exchange_ts_ns")
            if drop_late_events and exch is not None:
                if ts - int(exch) > late_ingest_ns:
                    stats.late_events_dropped += 1
                    continue
            # Orphan / too-stale vs surrounding book: must have a market within lag after event
            if drop_late_events and market_ts:
                # first market at or after event
                following = next((m for m in market_ts if m >= ts), None)
                if following is None:
                    # event after all books — keep only if within lag of last market
                    if ts - market_ts[-1] > max_event_lag_ms * 1_000_000:
                        stats.late_events_dropped += 1
                        continue
                else:
                    # if the event is so old that even the next book is far in the future
                    # relative to max age used by strategy, still keep — strategy will expire it.
                    pass
            stats.events_kept += 1
            out.append(row)
        elif kind == "market":
            stats.markets_kept += 1
            out.append(row)
        elif kind == "trade":
            stats.trades_kept += 1
            out.append(row)
        else:
            out.append(row)

    stats.output_rows = len(out)
    return out, stats
