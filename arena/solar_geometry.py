"""Deterministic solar *timing* for the synthetic Qinghai training world.

NOAA fractional-year approximation:
https://gml.noaa.gov/grad/solcalc/solareqns.PDF

The representative 36N, 100E site is a training assumption, not asset geography.
Daily peak normalization preserves the existing capacity/resource calibration;
this is not irradiance, panel-plane power, or a calibrated PV production model.
Cloud/weather multipliers are applied separately by each caller.
"""
from calendar import isleap
from datetime import date
from functools import lru_cache
from math import cos, isfinite, pi, radians, sin

METHOD = 'noaa-daily-normalized-solar-height-v1'
LATITUDE_DEG = 36.0
LONGITUDE_DEG = 100.0
UTC_OFFSET_HOURS = 8.0


@lru_cache(maxsize=8192)
def solar_shape(day: date, local_hour: float) -> float:
    """Return the daylight envelope at a Beijing-time interval sample (0..24).

    Equation-of-time and declination are evaluated at local noon for the date.
    Future dates are public astronomy; no future realized weather is consulted.
    """
    if not isinstance(day, date) or not isfinite(local_hour) or not 0 <= local_hour < 24:
        raise ValueError('solar geometry requires a date and local hour in [0,24)')
    gamma = 2 * pi / (366 if isleap(day.year) else 365) * (day.timetuple().tm_yday - 1)
    equation_minutes = 229.18 * (0.000075 + 0.001868*cos(gamma)
        - 0.032077*sin(gamma) - 0.014615*cos(2*gamma) - 0.040849*sin(2*gamma))
    declination = (0.006918 - 0.399912*cos(gamma) + 0.070257*sin(gamma)
        - 0.006758*cos(2*gamma) + 0.000907*sin(2*gamma)
        - 0.002697*cos(3*gamma) + 0.00148*sin(3*gamma))
    latitude = radians(LATITUDE_DEG)
    solar_minutes = local_hour*60 + equation_minutes + 4*LONGITUDE_DEG - 60*UTC_OFFSET_HOURS
    hour_angle = radians(solar_minutes / 4 - 180)
    elevation_projection = sin(latitude)*sin(declination) + cos(latitude)*cos(declination)*cos(hour_angle)
    noon_projection = sin(latitude)*sin(declination) + cos(latitude)*cos(declination)
    if noon_projection <= 0:
        return 0.0
    return min(1.0, max(0.0, elevation_projection/noon_projection))
