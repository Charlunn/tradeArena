"""Auditable synthetic opening contracts and gross reference-price aggregates.

All prices accepted by this module are yuan/kWh. Synthetic records are an
explicit training input and must never be described as observed market data.
"""
from __future__ import annotations

from datetime import date, datetime
from hashlib import sha256
import math
from collections import defaultdict


REFERENCE_ALGORITHM_VERSION = "gross-one-way-v1"
REFERENCE_VERSION = REFERENCE_ALGORITHM_VERSION
_COVERAGE_STEPS = (0.0, 0.4, 0.6, 0.8, 1.0)
_BUYERS = {"industrial", "retailer", "vpp"}


class FrozenDict(dict):
    """JSON-serializable mapping that rejects mutation and shares on deepcopy."""

    def _immutable(self, *args, **kwargs):
        raise TypeError("synthetic opening data is immutable")

    __setitem__ = __delitem__ = __ior__ = clear = pop = popitem = setdefault = update = _immutable

    def __deepcopy__(self, memo):
        return self


class _Actor:
    __slots__ = ("id", "kind", "archetype", "_locked")

    def __init__(self, actor_id, kind, archetype):
        object.__setattr__(self, "id", actor_id)
        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "archetype", archetype)
        object.__setattr__(self, "_locked", True)

    def __setattr__(self, name, value):
        if getattr(self, "_locked", False):
            raise TypeError("actor metadata is immutable")
        object.__setattr__(self, name, value)


def _freeze(value):
    if isinstance(value, dict):
        return FrozenDict({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    return value


def _id_hash(seed, value):
    return int.from_bytes(sha256(f"{seed}|{value}".encode()).digest()[:8], "big")


def _field(obj, name, default=None):
    return obj.get(name, default) if isinstance(obj, dict) else getattr(obj, name, default)


def _day(value):
    if isinstance(value, datetime):
        return value.date()
    return value if isinstance(value, date) else date.fromisoformat(str(value))


class SyntheticContractBook:
    """Build a fixed synthetic monthly book and incremental reference samples.

    ``forecast_callback(actor_id, day, hour)`` supplies unsigned MWh at opening.
    ``terms`` returns signed MWh and signed cash: buyers pay positive cash and
    sellers receive negative cash, matching the arena settlement convention.
    """

    def __init__(self, roster, seed, month_start, month_end, forecast_callback,
                 coverage_cap, centre_price, min_price, max_price,
                 counterparty="opening_contract_external"):
        self.roster = tuple(_Actor(p.id, p.kind, p.archetype) for p in roster)
        self.seed = seed
        self.month_start, self.month_end = _day(month_start), _day(month_end)
        self.forecast_callback = forecast_callback
        self.coverage_cap = float(coverage_cap)
        self.centre_price = float(centre_price)
        self.min_price, self.max_price = float(min_price), float(max_price)
        self.counterparty = counterparty
        if self.month_end < self.month_start:
            raise ValueError("month_end precedes month_start")
        if not (0 <= self.coverage_cap <= 1):
            raise ValueError("coverage_cap must be between zero and one")
        if not (0 <= self.min_price <= self.centre_price <= self.max_price):
            raise ValueError("prices must be ordered and nonnegative")
        self._all_actors = FrozenDict({p.id: p for p in self.roster})
        self._actors = FrozenDict({p.id: p for p in self.roster if p.kind != "retail_customer"})
        self._records = []
        self._terms = defaultdict(lambda: [0.0] * 24)
        self._cash = defaultdict(lambda: [0.0] * 24)
        self._trade_prefix_count = 0
        self._seen_trade_ids = set()
        self._aggregate = defaultdict(lambda: [0.0, 0.0, 0])
        self._invalid_samples = defaultdict(int)
        self._build()
        self._add_opening_samples()
        self._records = tuple(_freeze(row) for row in self._records)
        self._terms = FrozenDict({k: tuple(v) for k, v in self._terms.items()})
        self._cash = FrozenDict({k: tuple(v) for k, v in self._cash.items()})
        self._opening_aggregate = FrozenDict({k: tuple(v) for k, v in self._aggregate.items()})
        self._opening_invalid_samples = FrozenDict(dict(self._invalid_samples))
        self._manifest = _freeze(self._opening_manifest())
        self._aggregate = defaultdict(lambda: [0.0, 0.0, 0],
                                       {k: list(v) for k, v in self._opening_aggregate.items()})
        self._invalid_samples = defaultdict(int, self._opening_invalid_samples)
        del self.forecast_callback

    @property
    def records(self):
        """Explicitly synthetic records, in stable actor/day order."""
        return self._records

    def checkpoint_metadata(self):
        """Fixed data-only opening-book schema; derived trade indexes are omitted."""
        return {"schema": 1, "seed": self.seed,
                "month_start": self.month_start.isoformat(),
                "month_end": self.month_end.isoformat(),
                "coverage_cap": self.coverage_cap, "centre_price": self.centre_price,
                "min_price": self.min_price, "max_price": self.max_price,
                "counterparty": self.counterparty}

    @classmethod
    def from_opening_records(cls, roster, metadata, records):
        """Restore explicit opening inputs without consulting a current forecast.

        This is a data codec, not proof that records came from an authentic
        command log. Its caller must bind a service-owned derived checkpoint to
        the authoritative archive. No module/class name or executable payload
        is accepted. Record order and full float precision are retained.
        """
        required = {"schema", "seed", "month_start", "month_end", "coverage_cap",
                    "centre_price", "min_price", "max_price", "counterparty"}
        if (not isinstance(metadata, dict) or set(metadata) != required or
                type(metadata["schema"]) is not int or metadata["schema"] != 1):
            raise ValueError("invalid opening checkpoint metadata")
        if type(metadata["seed"]) is not int or not 0 <= metadata["seed"] <= 2**32 - 1:
            raise ValueError("invalid opening checkpoint seed")
        for key in ("coverage_cap", "centre_price", "min_price", "max_price"):
            if type(metadata[key]) not in (int, float) or not math.isfinite(metadata[key]):
                raise ValueError("invalid opening checkpoint number")
        if not (0 <= metadata["coverage_cap"] <= 1 and
                0 <= metadata["min_price"] <= metadata["centre_price"] <= metadata["max_price"]):
            raise ValueError("invalid opening checkpoint bounds")
        start, end = date.fromisoformat(metadata["month_start"]), date.fromisoformat(metadata["month_end"])
        if not 0 <= (end - start).days <= 397:
            raise ValueError("invalid opening checkpoint horizon")
        counterparty = metadata["counterparty"]
        if not isinstance(counterparty, str) or not 1 <= len(counterparty) <= 128:
            raise ValueError("invalid opening counterparty")
        book = cls.__new__(cls)
        book.roster = tuple(_Actor(p.id, p.kind, p.archetype) for p in roster)
        book._all_actors = FrozenDict({p.id: p for p in book.roster})
        if len(book._all_actors) != len(book.roster) or counterparty in book._all_actors:
            raise ValueError("invalid opening actor identities")
        book._actors = FrozenDict({p.id: p for p in book.roster if p.kind != "retail_customer"})
        book.seed, book.month_start, book.month_end = metadata["seed"], start, end
        book.coverage_cap, book.centre_price = float(metadata["coverage_cap"]), float(metadata["centre_price"])
        book.min_price, book.max_price = float(metadata["min_price"]), float(metadata["max_price"])
        book.counterparty = counterparty
        book._terms, book._cash = defaultdict(lambda: [0.0]*24), defaultdict(lambda: [0.0]*24)
        saved, seen = [], set()
        expected = {(p.id, day) for p in book.roster if p.kind == "generator" or p.kind in _BUYERS
                    for day in range(start.toordinal(), end.toordinal()+1)}
        for record in records:
            if not isinstance(record, dict):
                raise ValueError("invalid opening record")
            actor = book._actors.get(record.get("actor_id"))
            day = date.fromisoformat(record["delivery_day"])
            key = (record.get("actor_id"), day.toordinal())
            if actor is None or key not in expected or key in seen:
                raise ValueError("duplicate or unexpected opening record")
            buyer = actor.kind in _BUYERS
            if (record.get("id") != f"opening:{actor.id}:{day.isoformat()}" or
                    record.get("calendar_month") != day.strftime("%Y-%m") or
                    record.get("buyer_id") != (actor.id if buyer else counterparty) or
                    record.get("seller_id") != (counterparty if buyer else actor.id) or
                    record.get("state") != "confirmed_synthetic" or record.get("synthetic_input") is not True):
                raise ValueError("invalid opening record identity")
            quantities, prices = record["quantity_mwh"], record["price_yuan_per_kwh"]
            if not isinstance(quantities, (list, tuple)) or not isinstance(prices, (list, tuple)) or len(quantities) != 24 or len(prices) != 24:
                raise ValueError("opening record requires 24 periods")
            for hour, (quantity, price) in enumerate(zip(quantities, prices)):
                if (type(quantity) not in (int, float) or not math.isfinite(quantity) or quantity < 0 or
                        type(price) not in (int, float) or not math.isfinite(price) or
                        not book.min_price <= price <= book.max_price):
                    raise ValueError("invalid opening record quantity or price")
                signed = quantity if buyer else -quantity
                cash = signed * price * 1000
                if not math.isfinite(cash):
                    raise ValueError("opening record cash overflow")
                book._terms[(actor.id, day)][hour] += signed
                book._cash[(actor.id, day)][hour] += cash
                book._terms[(counterparty, day)][hour] -= signed
                book._cash[(counterparty, day)][hour] -= cash
            seen.add(key)
            saved.append(_freeze(record))
        if seen != expected:
            raise ValueError("incomplete opening checkpoint")
        if any(not math.isfinite(value) for table in (book._terms, book._cash)
               for values in table.values() for value in values):
            raise ValueError("opening checkpoint aggregate overflow")
        book._records = tuple(saved)
        book._terms = FrozenDict({key: tuple(value) for key, value in book._terms.items()})
        book._cash = FrozenDict({key: tuple(value) for key, value in book._cash.items()})
        book._trade_prefix_count, book._seen_trade_ids = 0, set()
        book._aggregate, book._invalid_samples = defaultdict(lambda: [0.0, 0.0, 0]), defaultdict(int)
        book._add_opening_samples()
        book._opening_aggregate = FrozenDict({key: tuple(value) for key, value in book._aggregate.items()})
        book._opening_invalid_samples = FrozenDict(dict(book._invalid_samples))
        book._manifest = _freeze(book._opening_manifest())
        return book

    @property
    def manifest(self):
        """Finite opening counterparty bounds for inclusion in a teacher export."""
        return dict(self._manifest)

    def __deepcopy__(self, memo):
        """Share immutable opening data and isolate derived reference caches."""
        clone = type(self).__new__(type(self))
        memo[id(self)] = clone
        clone.__dict__ = self.__dict__.copy()
        clone._aggregate = defaultdict(lambda: [0.0, 0.0, 0],
                                       {key: list(value) for key, value in self._aggregate.items()})
        clone._invalid_samples = defaultdict(int, self._invalid_samples)
        clone._seen_trade_ids = set(self._seen_trade_ids)
        return clone

    def _build(self):
        # These terms depend on actor/hour/seed, never delivery date.
        fixed_terms={}
        for actor_id,actor in self._actors.items():
            if actor.kind!='generator' and actor.kind not in _BUYERS:continue
            frac=_COVERAGE_STEPS[_id_hash(self.seed,actor_id+':coverage') % len(_COVERAGE_STEPS)]*self.coverage_cap
            prices=[]
            for hour in range(24):
                digest=_id_hash(self.seed,f'{actor_id}:{hour}:price')
                offset=((digest % 20001)/10000.0-1.0)*0.04
                prices.append(min(self.max_price,max(self.min_price,self.centre_price+offset)))
            fixed_terms[actor_id]=(frac,tuple(prices))
        day = self.month_start
        while day <= self.month_end:
            for actor_id, actor in self._actors.items():
                if actor.kind == "generator":
                    frac = fixed_terms[actor_id][0]
                    role = "seller"
                elif actor.kind in _BUYERS:
                    frac = fixed_terms[actor_id][0]
                    role = "buyer"
                else:
                    continue
                quantities, prices = [], []
                for hour in range(24):
                    forecast = float(self.forecast_callback(actor_id, day, hour))
                    if not math.isfinite(forecast) or forecast < 0:
                        raise ValueError("opening forecast must be finite, unsigned MWh")
                    quantity = forecast * frac
                    price = fixed_terms[actor_id][1][hour]
                    quantities.append(quantity)
                    prices.append(price)
                    signed = quantity if role == "buyer" else -quantity
                    cash = signed * price * 1000
                    self._terms[(actor_id, day)][hour] += signed
                    self._cash[(actor_id, day)][hour] += cash
                    self._terms[(self.counterparty, day)][hour] -= signed
                    self._cash[(self.counterparty, day)][hour] -= cash
                rec_id = f"opening:{actor_id}:{day.isoformat()}"
                self._records.append({
                    "id": rec_id, "actor_id": actor_id,
                    "calendar_month": day.strftime("%Y-%m"),
                    "buyer_id": actor_id if role == "buyer" else self.counterparty,
                    "seller_id": self.counterparty if role == "buyer" else actor_id,
                    "delivery_day": day.isoformat(), "quantity_mwh": quantities,
                    "price_yuan_per_kwh": prices,
                    "state": "confirmed_synthetic", "registered_as_of": "opening",
                    "source": "opening_unsigned_forecast_synthetic",
                    "origin": "historical_synthetic_registered_portfolio",
                    "trade_method": "uncalibrated_synthetic_input",
                    "coverage_fraction": frac, "coverage_cap": self.coverage_cap,
                    "synthetic_input": True,
                })
            day = date.fromordinal(day.toordinal() + 1)

    def terms(self, actor_id, day, hour):
        d = _day(day)
        return (self._terms.get((actor_id, d), (0.0,) * 24)[hour],
                self._cash.get((actor_id, d), (0.0,) * 24)[hour])

    def day_quantities(self, day):
        d = _day(day)
        return {actor: values for (actor, rowday), values in self._terms.items()
                if rowday == d}

    def _group(self, subject, day, hour):
        actor = self._actors.get(subject) if isinstance(subject, str) else subject
        if actor is None or actor.kind == "retail_customer":
            return None, None
        d = _day(day)
        if actor.kind == "generator":
            return ("generator", actor.archetype, d, hour), "generator"
        if actor.kind in _BUYERS:
            return ("user", d.year, d.month, hour), "user"
        return None, None

    def _trade_contribution(self, trade, group, kind, day, hour):
        tid = _field(trade, "id", None)
        td = _day(_field(trade, "delivery_day", _field(trade, "day", day)))
        period = _field(trade, "period", _field(trade, "hour", None))
        if td != day or period != hour:
            # User samples share month/hour; generator samples are delivery-day scoped.
            if not (kind == "user" and td.year == day.year and td.month == day.month and period == hour):
                return None
        buyer, seller = _field(trade, "buyer_id"), _field(trade, "seller_id")
        if buyer not in self._actors or seller not in self._actors:
            return None
        if buyer == self.counterparty or seller == self.counterparty:
            return None
        actor_id = group[1] if kind == "generator" else None
        if kind == "user":
            # Reference applies to retail-facing buyer archetypes as one user pool.
            if buyer not in self._actors or self._actors[buyer].kind not in _BUYERS:
                return None
        else:
            if seller not in self._actors or self._actors[seller].kind != "generator" or self._actors[seller].archetype != actor_id:
                return None
        quantity = float(_field(trade, "quantity_mwh", 0) or 0)
        price = float(_field(trade, "price_yuan_per_kwh", _field(trade, "price", float("nan"))))
        return (str(tid) if tid is not None else f"{buyer}|{seller}|{td}|{period}|{quantity}|{price}", quantity, price)

    def _reset_aggregates(self):
        self._aggregate = defaultdict(lambda: [0.0, 0.0, 0],
                                      {k: list(v) for k, v in self._opening_aggregate.items()})
        self._invalid_samples = defaultdict(int, self._opening_invalid_samples)
        self._trade_prefix_count = 0
        self._seen_trade_ids = set()

    def _add_trade(self, trade):
        tid = _field(trade, "id", None)
        key_id = ("id", tid) if tid is not None else ("object", id(trade))
        if key_id in self._seen_trade_ids:
            return
        self._seen_trade_ids.add(key_id)
        for group, kind in self._known_groups_for_trade(trade):
            contrib = self._trade_contribution(trade, group, kind, group[2] if kind == "generator" else date(group[1], group[2], 1), group[-1])
            if contrib is None:
                continue
            _, qty, price = contrib
            key = group
            if not math.isfinite(qty) or qty <= 0 or not math.isfinite(price) or price < -1e-12 or price > self.max_price + 1e-12:
                self._invalid_samples[key] += 1
            else:
                self._aggregate[key][0] += qty * price * 1000.0
                self._aggregate[key][1] += qty
                self._aggregate[key][2] += 1

    def _known_groups_for_trade(self, trade):
        result = []
        b, s = _field(trade, "buyer_id"), _field(trade, "seller_id")
        if b not in self._actors or s not in self._actors:
            return []
        if b == self.counterparty or s == self.counterparty:
            return []
        d = _day(_field(trade, "delivery_day", _field(trade, "day")))
        h = _field(trade, "period", _field(trade, "hour"))
        if b in self._actors and self._actors[b].kind in _BUYERS:
            if s not in self._all_actors or self._all_actors[s].kind != "retail_customer":
                result.append((("user", d.year, d.month, h), "user"))
        if s in self._actors and self._actors[s].kind == "generator":
            if b not in self._all_actors or self._all_actors[b].kind != "retail_customer":
                result.append((("generator", self._actors[s].archetype, d, h), "generator"))
        return result

    def reference(self, subject, day, hour, trades, final=False, omit_trade=None):
        d = _day(day)
        group, kind = self._group(subject, d, hour)
        # Trade lists are normally append-only. If a historical prefix is requested,
        # rebuild the derived cache from that prefix so later full prefixes recover.
        prefix_count = len(trades)
        if prefix_count < self._trade_prefix_count:
            self._reset_aggregates()
        if prefix_count > self._trade_prefix_count:
            for index in range(self._trade_prefix_count, prefix_count):
                self._add_trade(trades[index])
            self._trade_prefix_count = prefix_count
        agg = list(self._aggregate.get(group, (0.0, 0.0, 0))) if group else [0.0, 0.0, 0]
        invalid = self._invalid_samples.get(group, 0) if group else 0
        if group and omit_trade is not None:
            c = self._trade_contribution(omit_trade, group, kind, d, hour)
            omit_id = _field(omit_trade, "id", None)
            omit_key = ("id", omit_id) if omit_id is not None else ("object", id(omit_trade))
            if c is not None and omit_key in self._seen_trade_ids:
                _, qty, price = c
                if math.isfinite(qty) and qty > 0 and math.isfinite(price) and -1e-12 <= price <= self.max_price + 1e-12:
                    agg[0] -= qty * price * 1000.0
                    agg[1] -= qty
                    agg[2] -= 1
        price = agg[0] / (agg[1] * 1000.0) if agg[1] > 0 else None
        return {"price_yuan_per_kwh": price, "numerator_yuan": agg[0],
                "quantity_mwh": agg[1], "sample_count": agg[2],
                "scope": "calendar_month_hour" if kind == "user" else "delivery_day_archetype_hour" if kind == "generator" else "none",
                "as_of_trade_count": prefix_count,
                "algorithm_version": REFERENCE_ALGORITHM_VERSION,
                "version": f"{REFERENCE_ALGORITHM_VERSION}:{prefix_count}:"
                           f"{'final' if final else 'provisional'}",
                "status": "available" if price is not None else "no_samples",
                "invalid_sample_count": invalid, "final": bool(final)}

    def _add_sample(self, key, quantity, price):
        # Zero-volume audit rows are not price samples and are not malformed.
        if quantity == 0:
            return
        if (not math.isfinite(quantity) or quantity <= 0 or not math.isfinite(price)
                or price < -1e-12 or price > self.max_price + 1e-12):
            self._invalid_samples[key] += 1
        else:
            self._aggregate[key][0] += quantity * price * 1000.0
            self._aggregate[key][1] += quantity
            self._aggregate[key][2] += 1

    def _add_opening_samples(self):
        """Index confirmed opening portfolio records into gross reference pools."""
        for record in self._records:
            actor = self._actors[record["actor_id"]]
            day = date.fromisoformat(record["delivery_day"])
            for hour, (quantity, price) in enumerate(zip(record["quantity_mwh"],
                                                          record["price_yuan_per_kwh"])):
                if actor.kind == "generator" and record["seller_id"] == actor.id:
                    key = ("generator", actor.archetype, day, hour)
                elif actor.kind in _BUYERS and record["buyer_id"] == actor.id:
                    key = ("user", day.year, day.month, hour)
                else:
                    continue
                self._add_sample(key, quantity, price)

    def _opening_manifest(self):
        gross_mwh = sum(sum(row["quantity_mwh"]) for row in self._records)
        notionals = [q * p * 1000.0 for row in self._records
                     for q, p in zip(row["quantity_mwh"], row["price_yuan_per_kwh"])]
        gross_notional_yuan = sum(notionals)
        buyer_payment_bound = sum(sum(q * p * 1000.0 for q, p in
                                      zip(row["quantity_mwh"], row["price_yuan_per_kwh"]))
                                  for row in self._records if row["buyer_id"] != self.counterparty)
        seller_receipt_bound = sum(sum(q * p * 1000.0 for q, p in
                                       zip(row["quantity_mwh"], row["price_yuan_per_kwh"]))
                                   for row in self._records if row["seller_id"] != self.counterparty)
        monthly = {}
        for record in self._records:
            month = record["calendar_month"]
            item = monthly.setdefault(month, {"calendar_month": month, "opening_record_count": 0,
                "fixed_gross_mwh_bound": 0., "fixed_notional_yuan_bound": 0.,
                "fixed_payment_yuan_bound": 0., "fixed_receipt_yuan_bound": 0.,
                "counterparty": self.counterparty, "finite_opening_portfolio": True})
            quantity = math.fsum(record["quantity_mwh"])
            notional = math.fsum(q * p * 1000 for q, p in zip(record["quantity_mwh"], record["price_yuan_per_kwh"]))
            item["opening_record_count"] += 1
            item["fixed_gross_mwh_bound"] += quantity
            item["fixed_notional_yuan_bound"] += notional
            item["fixed_payment_yuan_bound"] += notional if record["buyer_id"] != self.counterparty else 0.
            item["fixed_receipt_yuan_bound"] += notional if record["seller_id"] != self.counterparty else 0.
        result = {
            "counterparty": self.counterparty,
            "origin": "historical_synthetic_registered_portfolio",
            "trade_method": "uncalibrated_synthetic_input",
            "fixed_gross_mwh_bound": gross_mwh,
            "fixed_payment_yuan_bound": buyer_payment_bound,
            "fixed_receipt_yuan_bound": seller_receipt_bound,
            "fixed_notional_yuan_bound": gross_notional_yuan,
            "opening_record_count": len(self._records),
            "finite_opening_portfolio": True,
            "months": tuple(monthly.values()),
            "registration_policy": "fixed_at_room_opening_for_each_configured_calendar_month",
        }

        if self._records and self._records[0].get("origin") == "paired_preseason_allocations":
            for month in monthly.values():
                month["opening_record_count"]=sum(any(r["quantity_mwh"]) for r in self._records if r["calendar_month"]==month["calendar_month"])
                month["matched_quantity_mwh"]=month["fixed_gross_mwh_bound"]/2
                month["counterparty_role"]="zero_net_clearing_intermediary"
            result.update(origin="paired_preseason_allocations", trade_method="uniform_marginal",
                matched_quantity_mwh=gross_mwh/2, two_sided_allocation_mwh=gross_mwh,
                clearing_account="zero_net_settlement_intermediary_not_external_supplier",
                registration_policy="paired_month_hour_allocations_split_over_announced_dates",
                reference_sample_unit="actor_day_hour_allocation",
                opening_record_count=sum(any(q>0 for q in r["quantity_mwh"]) for r in self._records))
        return result
