"""Operational pacing, separate from deterministic economic commands.

Only the server owning a room may consume this clock, under that room's lock.
Deadlines are monotonic and never replayed or caught up after a restart.
"""
from time import monotonic
import math


class TrainingClock:
    PHASES = {"waiting", "preparation", "trading", "delivery", "review"}

    def __init__(self, mode="manual", trading_seconds=300, delivery_seconds_per_step=5, preparation_seconds=0, auto_continue=False):
        if not isinstance(mode, str) or mode not in {"manual", "timed"}:
            raise ValueError("clock mode must be manual or timed")
        for name, value, low, high in (
            ("trading_seconds", trading_seconds, 60, 86400),
            ("delivery_seconds_per_step", delivery_seconds_per_step, 2, 3600),
        ):
            if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
                raise ValueError(f"{name} must be between {low} and {high} seconds")
        if type(preparation_seconds) not in (int, float) or not math.isfinite(preparation_seconds) or not 0 <= preparation_seconds <= 3600:
            raise ValueError("preparation_seconds must be between 0 and 3600")
        if type(auto_continue) is not bool:
            raise ValueError("auto_continue must be boolean")
        self.preparation_seconds = float(preparation_seconds)
        self.auto_continue = auto_continue
        self.mode = mode
        self.trading_seconds = float(trading_seconds)
        self.delivery_seconds_per_step = float(delivery_seconds_per_step)
        self.phase, self.trade_step, self.running = "waiting", 0, False
        self.remaining_seconds = None
        self.error = None
        self._anchor = None

    @classmethod
    def from_options(cls, options=None):
        if options is None:
            return cls()
        if not isinstance(options, dict) or set(options) - {"mode", "trading_seconds", "delivery_seconds_per_step", "preparation_seconds", "auto_continue"}:
            raise ValueError("invalid clock options")
        return cls(**options)

    @property
    def step_seconds(self):
        if self.phase == "preparation":
            return self.preparation_seconds
        if self.phase == "trading":
            return self.trading_seconds / 20
        if self.phase == "delivery":
            return self.delivery_seconds_per_step
        return None

    @property
    def simulated_trading_time(self):
        minutes = 9 * 60 if self.phase == "preparation" else 10 * 60 + self.trade_step * 15
        return f"{minutes // 60:02d}:{minutes % 60:02d}"

    def begin(self, phase="trading"):
        if self.phase != "waiting":
            raise ValueError("clock already started")
        self.sync(phase, 0)
        if self.mode == "timed":
            self.resume()

    def sync(self, phase, trade_step):
        if not isinstance(phase, str) or phase not in self.PHASES or type(trade_step) is not int or not 0 <= trade_step <= 20:
            raise ValueError("invalid clock cursor")
        if ((phase in {"waiting", "preparation"} and trade_step != 0) or
                (phase == "trading" and trade_step >= 20) or
                (phase in {"delivery", "review"} and trade_step != 20)):
            raise ValueError("clock phase and trading cursor differ")
        changed = self.phase != phase
        self.phase, self.trade_step = phase, trade_step
        if changed:
            # Give every participant a fresh information window at boundaries.
            self.running = bool(self.running and self.auto_continue and phase in {"preparation", "trading", "delivery"})
            self._anchor = None
            self.remaining_seconds = self.step_seconds

    def _remaining(self, now=None):
        if not self.running or self._anchor is None:
            return self.remaining_seconds
        return max(0., self.remaining_seconds - max(0., (monotonic() if now is None else now) - self._anchor))

    def reset_interval(self, now=None):
        self.remaining_seconds = self.step_seconds
        self._anchor = (monotonic() if now is None else now) if self.running else None

    def published(self):
        """Start the next information window after calculation and saving."""
        if self.running:
            self._anchor = monotonic()

    def due(self, now=None):
        now = monotonic() if now is None else now
        if not self.running or self.phase not in {"preparation", "trading", "delivery"} or self._remaining(now) > 0:
            return False
        # Consume at most one step. A slow calculation never causes a burst.
        self.reset_interval(now)
        return True

    def pause(self, now=None):
        self.remaining_seconds = self._remaining(now)
        self.running, self._anchor = False, None

    def resume(self, now=None):
        if self.mode != "timed":
            raise ValueError("manual clock uses single steps")
        if self.phase not in {"preparation", "trading", "delivery"}:
            raise ValueError("clock is not in an active phase")
        if self.running:
            raise ValueError("clock is already running")
        if self.error:
            raise ValueError("clock stopped after a processing error; inspect the saved room")
        if self.remaining_seconds is None or self.remaining_seconds <= 0:
            self.remaining_seconds = self.step_seconds
        self.running, self._anchor = True, monotonic() if now is None else now

    def snapshot(self):
        remaining = self._remaining()
        return {"mode": self.mode, "trading_seconds": self.trading_seconds,
                "delivery_seconds_per_step": self.delivery_seconds_per_step,
                "preparation_seconds": self.preparation_seconds, "auto_continue": self.auto_continue,
                "speed_multiplier": 18000 / self.trading_seconds,
                "phase": self.phase, "running": self.running, "trade_step": self.trade_step,
                "remaining_seconds": remaining, "step_seconds": self.step_seconds,
                "phase_remaining_seconds": (remaining + (19 - self.trade_step) * self.step_seconds
                                             if self.phase == "trading" and remaining is not None else None),
                "simulated_trading_time": self.simulated_trading_time, "error": self.error}

    def export(self):
        return self.snapshot()

    @classmethod
    def restore(cls, raw):
        if not isinstance(raw, dict):
            raise ValueError("invalid saved clock")
        clock = cls.from_options({k: raw[k] for k in ("mode", "trading_seconds", "delivery_seconds_per_step", "preparation_seconds", "auto_continue") if k in raw})
        if type(raw.get("running")) is not bool or raw.get("error") is not None and not isinstance(raw["error"], str):
            raise ValueError("invalid saved clock state")
        clock.sync(raw["phase"], raw["trade_step"])
        remaining = raw.get("remaining_seconds")
        if clock.step_seconds is None:
            if remaining is not None:
                raise ValueError("inactive clock has a deadline")
        elif type(remaining) not in (int, float) or not math.isfinite(remaining) or not 0 <= remaining <= clock.step_seconds:
            raise ValueError("invalid saved clock remainder")
        clock.remaining_seconds = remaining
        clock.error = raw.get("error")
        # Never restore a real-time anchor, even if the archive says running.
        return clock
