"""Frozen reference from 2a3d86b; exact arithmetic oracle, not production code."""
from math import fsum
from datetime import date

def planned_meter_points(self, seat_id: str, day: date, period: int) -> tuple:
    """Own issued 15-minute shape with the existing rounded hourly total.

    Scale the single-sign supply/client curve to its existing rounded total
    before adding storage. This preserves zero intervals and cannot turn a
    subprecision positive load into imaginary generation. Mixed-sign VPP
    meters are never divided by their potentially near-zero net hourly sum.
    Contract quantities/cash continue to split equally in settlement.
    """
    row = self.participants[seat_id]
    points = ([-p for p in self.physical.planned_hydro_points(seat_id,day,period,self.generation_plans)]
              if row.kind == 'generator' and row.archetype == 'hydro' else
              list(self.physical.forecast_meter_points(row,day,period)))
    total = self._forecast(seat_id,day,period)
    if row.kind == 'generator':
        total = -total
    raw = fsum(points)
    points = [p*(total/raw) for p in points] if raw else [total/4]*4
    if row.kind == 'vpp':
        points = [p+b for p,b in zip(points,self.physical.planned_battery_points(seat_id,day,period))]
    # Reconcile floating-point summation only; energy rounding above occurs
    # before storage, so finite battery power/energy is never redistributed.
    index = max(range(4),key=lambda i:abs(points[i]))
    points[index] += self.planned_meter_hourly(seat_id,day,period)-fsum(points)
    return tuple(points)
