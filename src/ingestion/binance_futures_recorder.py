from __future__ import annotations

"""
Record Binance USDT-M futures partial depth + aggTrades into Event-HFT JSONL.

Uses REST snapshot + WS depth@100ms with gap-triggered resync.
No trading keys required. Live order placement is intentionally unsupported here.
"""

import asyncio
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import httpx

from src.ingestion.binance_futures_book import BookState

try:
    import websockets
except ImportError:  # pragma: no cover
    websockets = None  # type: ignore


# Defaults; override with BINANCE_REST_BASE / BINANCE_WS_BASE for geo/VPN setups.
FAPI_REST = os.getenv("BINANCE_REST_BASE", "https://fapi.binance.com")
FAPI_WS = os.getenv("BINANCE_WS_BASE", "wss://fstream.binance.com/stream")
SPOT_REST = os.getenv("BINANCE_SPOT_REST_BASE", "https://api.binance.com")
SPOT_WS = os.getenv("BINANCE_SPOT_WS_BASE", "wss://stream.binance.com:9443/stream")


@dataclass
class RecorderStats:
    markets: int = 0
    trades: int = 0
    gaps: int = 0
    resyncs: int = 0
    ws_reconnects: int = 0
    started_ns: int = 0
    ended_ns: int = 0
    market_type: str = "futures"


@dataclass
class FuturesRecorder:
    symbol: str = "BTCUSDT"
    out_path: Path = Path("data/binance_futures/feed.jsonl")
    depth_levels: int = 10
    depth_speed: str = "100ms"  # futures: 100ms|250ms|500ms; spot uses depth@100ms style
    emit_every_n_diffs: int = 1
    market_type: str = "futures"  # futures | spot
    stats: RecorderStats = field(default_factory=RecorderStats)
    _seq: int = 0
    _book: BookState | None = None
    _stop: bool = False
    _diff_since_emit: int = 0
    _on_row: Callable[[dict[str, Any]], None] | None = None

    def __post_init__(self) -> None:
        self.symbol = self.symbol.upper()
        self.market_type = self.market_type.lower()
        self.out_path = Path(self.out_path)
        self.out_path.parent.mkdir(parents=True, exist_ok=True)
        self._book = BookState(symbol=self.symbol)

    @property
    def _rest_base(self) -> str:
        return SPOT_REST if self.market_type == "spot" else FAPI_REST

    @property
    def _ws_base(self) -> str:
        return SPOT_WS if self.market_type == "spot" else FAPI_WS

    @property
    def _depth_path(self) -> str:
        return "/api/v3/depth" if self.market_type == "spot" else "/fapi/v1/depth"

    def _write(self, row: dict[str, Any]) -> None:
        with self.out_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, separators=(",", ":"), sort_keys=True) + "\n")
        if self._on_row:
            self._on_row(row)

    def _next_seq(self) -> int:
        self._seq += 1
        return self._seq

    async def fetch_snapshot(self, client: httpx.AsyncClient) -> dict[str, Any]:
        r = await client.get(
            f"{self._rest_base}{self._depth_path}",
            params={"symbol": self.symbol, "limit": 1000},
            timeout=20.0,
        )
        if r.status_code == 451:
            raise RuntimeError(
                "Binance returned HTTP 451 (geo/legal block). "
                "Use VPN, set BINANCE_REST_BASE/BINANCE_WS_BASE, or --market spot. "
                f"url={r.request.url}"
            )
        r.raise_for_status()
        return r.json()

    async def resync(self, client: httpx.AsyncClient) -> None:
        assert self._book is not None
        snap = await self.fetch_snapshot(client)
        self._book.apply_snapshot(snap)
        self.stats.resyncs += 1
        now = time.time_ns()
        # Emit snapshot top-of-book immediately for continuity marker
        row = self._book.to_market_row(
            received_ts_ns=now,
            exchange_ts_ns=now,
            seq=self._next_seq(),
            levels=self.depth_levels,
        )
        if row:
            row["book_event"] = "snapshot"
            self._write(row)
            self.stats.markets += 1

    def _handle_depth(self, payload: dict[str, Any], received_ns: int) -> str | None:
        """Returns 'resync' if gap detected."""
        assert self._book is not None
        applied, reason = self._book.try_apply_diff(payload)
        if reason == "id_gap":
            self.stats.gaps += 1
            return "resync"
        if not applied:
            return None
        self._diff_since_emit += 1
        if self._diff_since_emit < self.emit_every_n_diffs:
            return None
        self._diff_since_emit = 0
        exch = payload.get("E")
        exch_ns = int(exch) * 1_000_000 if exch is not None else None
        row = self._book.to_market_row(
            received_ts_ns=received_ns,
            exchange_ts_ns=exch_ns,
            seq=self._next_seq(),
            levels=self.depth_levels,
        )
        if row:
            row["book_event"] = "diff"
            self._write(row)
            self.stats.markets += 1
        return None

    def _handle_trade(self, payload: dict[str, Any], received_ns: int) -> None:
        # aggTrade fields: p, q, T, m (buyer is maker)
        px = float(payload["p"])
        qty = float(payload["q"])
        buyer_maker = bool(payload.get("m", False))
        side = "SELL" if buyer_maker else "BUY"
        exch = payload.get("T", payload.get("E"))
        exch_ns = int(exch) * 1_000_000 if exch is not None else None
        row = {
            "record_type": "trade",
            "kind": "trade",
            "symbol": self.symbol,
            "received_ts_ns": received_ns,
            "timestamp_ns": received_ns,
            "exchange_ts_ns": exch_ns,
            "seq": self._next_seq(),
            "price": px,
            "size": qty,
            "side": side,
            "source": "binance_futures",
            "agg_trade_id": payload.get("a"),
        }
        self._write(row)
        self.stats.trades += 1

    async def run(self, duration_sec: float) -> RecorderStats:
        if websockets is None:
            raise RuntimeError("websockets package required: pip install websockets")

        self.stats = RecorderStats(started_ns=time.time_ns(), market_type=self.market_type)
        self._stop = False
        deadline = time.time() + duration_sec
        sym = self.symbol.lower()
        if self.market_type == "spot":
            # Spot combined stream: partial book depth + trade
            stream = f"{sym}@depth@100ms/{sym}@trade"
        else:
            stream = f"{sym}@depth@{self.depth_speed}/{sym}@aggTrade"
        url = f"{self._ws_base}?streams={stream}"

        async with httpx.AsyncClient() as client:
            await self.resync(client)
            while time.time() < deadline and not self._stop:
                try:
                    async with websockets.connect(url, ping_interval=15, ping_timeout=20, max_queue=2048) as ws:
                        while time.time() < deadline and not self._stop:
                            timeout = max(0.1, deadline - time.time())
                            try:
                                raw = await asyncio.wait_for(ws.recv(), timeout=timeout)
                            except asyncio.TimeoutError:
                                break
                            received_ns = time.time_ns()
                            msg = json.loads(raw)
                            data = msg.get("data", msg)
                            event = data.get("e")
                            if event == "depthUpdate":
                                action = self._handle_depth(data, received_ns)
                                if action == "resync":
                                    await self.resync(client)
                            elif event in {"aggTrade", "trade"}:
                                # Normalize spot trade payload to aggTrade-like
                                if event == "trade" and "p" not in data and "price" in data:
                                    data = {
                                        **data,
                                        "p": data["price"],
                                        "q": data.get("qty", data.get("q")),
                                        "m": data.get("m", data.get("isBuyerMaker", False)),
                                        "T": data.get("T", data.get("time")),
                                    }
                                self._handle_trade(data, received_ns)
                except Exception:
                    self.stats.ws_reconnects += 1
                    await asyncio.sleep(1.0)
                    if time.time() >= deadline:
                        break
                    try:
                        await self.resync(client)
                    except Exception:
                        await asyncio.sleep(1.0)

        self.stats.ended_ns = time.time_ns()
        meta = {
            "record_type": "meta",
            "kind": "meta",
            "symbol": self.symbol,
            "received_ts_ns": self.stats.ended_ns,
            "timestamp_ns": self.stats.ended_ns,
            "seq": self._next_seq(),
            "stats": self.stats.__dict__,
            "source": "binance_recorder",
            "market_type": self.market_type,
        }
        self._write(meta)
        return self.stats


def record_blocking(symbol: str, out: str | Path, duration_sec: float, **kwargs: Any) -> RecorderStats:
    rec = FuturesRecorder(symbol=symbol, out_path=Path(out), **kwargs)
    return asyncio.run(rec.run(duration_sec))
