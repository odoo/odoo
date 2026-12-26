# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Panama postal codes and boundary geometry.

A Panamanian postal code (Sistema de Códigos Postales, Correos de Panamá/COTEL)
is not assigned per administrative division: it encodes a cell of a
geographic grid anchored at 10°N 83.5°W, down to about 3 m. Decoding it gives
coordinates, and the corregimiento, poblado and barrio follow from the
boundary polygons (GeoJSON) that contain them.

A code is made of an optional 2-character estafeta prefix and 2, 4, 6 or 8
characters for the grid levels (macro, micro, nano, pico), each pair being a
base-30 number, e.g. AMAXG-FL434.
"""
import json
from typing import NamedTuple

ALPHABET = '23456789ABCDEFGHJKLMNPQRSTVWXZ'  # base 30, without 0, 1, I, O, U and Y
ALPHABET_INDEX = {char: index for index, char in enumerate(ALPHABET)}

ORIGIN_LAT = 10.0
ORIGIN_LNG = -83.5

# (cell size in degrees, number of columns) of each grid level
GRID_LEVELS = (
    ('macro', 0.1425, 40),
    ('micro', 0.1425 / 24, 24),
    ('nano', 0.1425 / 24 / 25, 25),
    ('pico', 0.1425 / 24 / 25 / 8, 8),
)

# Bounding box within which the official site accepts a decoded point.
PANAMA_LAT_RANGE = (6.0, 11.0)
PANAMA_LNG_RANGE = (-86.0, -74.0)


class DecodedPostalCode(NamedTuple):
    lat: float
    lng: float
    precision_meters: float
    level: str


def _normalize(code):
    """Return the grid part of a postal code, without separators and estafeta
    prefix, or None if the code is malformed."""
    if not isinstance(code, str):
        return None
    clean = code.replace('-', '').replace(' ', '').upper()
    if not clean or len(clean) > 10 or len(clean) % 2 or any(char not in ALPHABET_INDEX for char in clean):
        return None
    return clean[2:] if len(clean) == 10 else clean


def decode_postal_code(code):
    """Decode a Panamanian postal code to the center of its grid cell.

    Accepts the code with or without estafeta prefix and separators, e.g.
    "AMAXG-FL434", "AMAXGFL434" or "AXGFL434". Returns None if malformed.
    """
    body = _normalize(code)
    if not body:
        return None
    lat, lng = ORIGIN_LAT, ORIGIN_LNG
    for index, (level, step, columns) in enumerate(GRID_LEVELS):
        pair = body[2 * index:2 * index + 2]
        if not pair:
            break
        row, column = divmod(ALPHABET_INDEX[pair[0]] * 30 + ALPHABET_INDEX[pair[1]], columns)
        lat -= row * step
        lng += column * step
        cell_step, cell_level = step, level
    return DecodedPostalCode(
        lat=lat - cell_step / 2,
        lng=lng + cell_step / 2,
        precision_meters=round(cell_step * 111_000, 2),
        level=cell_level,
    )


def is_in_panama(lat, lng):
    return PANAMA_LAT_RANGE[0] <= lat <= PANAMA_LAT_RANGE[1] and PANAMA_LNG_RANGE[0] <= lng <= PANAMA_LNG_RANGE[1]


def _polygons(geometry):
    """Yield the polygons (lists of [lng, lat] rings) of a GeoJSON geometry."""
    if geometry.get('type') == 'Polygon':
        yield geometry['coordinates']
    elif geometry.get('type') == 'MultiPolygon':
        yield from geometry['coordinates']


def get_bounding_box(boundary):
    """Return (lat_min, lat_max, lng_min, lng_max) of a GeoJSON boundary string."""
    points = [point for polygon in _polygons(json.loads(boundary)) for point in polygon[0]]
    if not points:
        return None
    lngs, lats = zip(*points)
    return min(lats), max(lats), min(lngs), max(lngs)


def _ring_contains(ring, lat, lng):
    """Ray casting test of a point against a closed ring of [lng, lat] points."""
    inside = False
    previous_lng, previous_lat = ring[-1]
    for point_lng, point_lat in ring:
        if (point_lat > lat) != (previous_lat > lat) and \
                lng < (previous_lng - point_lng) * (lat - point_lat) / (previous_lat - point_lat) + point_lng:
            inside = not inside
        previous_lng, previous_lat = point_lng, point_lat
    return inside


def boundary_contains(boundary, lat, lng):
    """Whether a GeoJSON boundary string contains the point, holes excluded."""
    return any(
        _ring_contains(polygon[0], lat, lng) and not any(_ring_contains(hole, lat, lng) for hole in polygon[1:])
        for polygon in _polygons(json.loads(boundary))
        if polygon
    )
