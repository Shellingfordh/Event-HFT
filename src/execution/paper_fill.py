from __future__ import annotations

from src.core.models import Fill, MarketSnapshot, OrderIntent, PositionState


class MidFillSimulator:
    """Simple mid-price paper fill used as a baseline / A-control."""

    def __init__(self, fee_bps: float = 1.0):
        self.fee_bps = fee_bps
        self._n = 0

    def execute(self, intent: OrderIntent, market: MarketSnapshot) -> Fill:
        self._n += 1
        px = market.mid
        if intent.limit_price is not None:
            if intent.side == "BUY":
                px = min(px, intent.limit_price)
            else:
                px = max(px, intent.limit_price)
        fee = abs(px * intent.quantity) * (self.fee_bps / 10_000.0)
        return Fill(
            fill_id=f"MID-{self._n}",
            order_id=f"PAPER-{intent.client_tag}-{self._n}",
            symbol=intent.symbol,
            side=intent.side,
            price=px,
            quantity=intent.quantity,
            fee=fee,
            timestamp_ns=max(intent.timestamp_ns, market.timestamp_ns),
            mode="mid",
            simulated=True,
            seq=intent.seq,
        )


def apply_fill(position: PositionState, fill: Fill) -> PositionState:
    signed = fill.quantity if fill.side == "BUY" else -fill.quantity
    qty = position.quantity
    new_qty = qty + signed
    realized = position.realized_pnl - fill.fee

    if qty == 0 or (qty > 0 and signed > 0) or (qty < 0 and signed < 0):
        # Increasing / opening
        total = abs(qty) + fill.quantity
        avg = (
            (abs(qty) * position.avg_entry + fill.quantity * fill.price) / total
            if total > 0
            else fill.price
        )
    elif abs(signed) <= abs(qty) + 1e-12:
        # Reducing / closing
        closed = min(abs(qty), fill.quantity)
        if qty > 0:
            realized += closed * (fill.price - position.avg_entry)
        else:
            realized += closed * (position.avg_entry - fill.price)
        avg = position.avg_entry if abs(new_qty) > 1e-12 else 0.0
    else:
        # Flip
        closed = abs(qty)
        if qty > 0:
            realized += closed * (fill.price - position.avg_entry)
        else:
            realized += closed * (position.avg_entry - fill.price)
        avg = fill.price

    return PositionState(
        symbol=position.symbol,
        quantity=new_qty,
        avg_entry=avg,
        realized_pnl=realized,
        last_update_ns=fill.timestamp_ns,
    )
