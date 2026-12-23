"""Scientific densitometry over immutable source-image pixels.

The functions in this module know nothing about preview buffers, tone controls,
display inversion, zoom, or presentation geometry. Callers must inverse-map
Canvas ROIs into raw-image geometry before entering this module.
"""
from __future__ import annotations

from typing import Any

import numpy as np
from PIL import Image

from core.image_transform import image_array_to_raw_luminance, saturation_ceiling
from utils.logger import get_logger

log = get_logger(__name__)


def load_raw_quantification_image(image_path: str) -> np.ndarray:
    """Load scalar source pixels without an 8-bit conversion."""
    with Image.open(image_path) as image:
        raw = np.array(image)
    pixels = image_array_to_raw_luminance(raw)
    if pixels.ndim != 2:
        raise ValueError(f"Quantification requires a 2D scalar image, got {pixels.shape}")
    return np.ascontiguousarray(pixels)


def _rect_components(geometry: Any) -> tuple[float, float, float, float] | None:
    if hasattr(geometry, "x") and callable(geometry.x):
        return (
            float(geometry.x()),
            float(geometry.y()),
            float(geometry.width()),
            float(geometry.height()),
        )
    if isinstance(geometry, dict) and "points" not in geometry:
        return (
            float(geometry.get("x", 0.0)),
            float(geometry.get("y", 0.0)),
            float(geometry.get("width", geometry.get("w", 1.0))),
            float(geometry.get("height", geometry.get("h", 1.0))),
        )
    return None


def _polygon_points(geometry: Any) -> np.ndarray | None:
    if not isinstance(geometry, dict) or "points" not in geometry:
        return None
    values = geometry.get("points") or []
    points: list[tuple[float, float]] = []
    for point in values:
        if isinstance(point, dict):
            points.append((float(point["x"]), float(point["y"])))
        else:
            points.append((float(point[0]), float(point[1])))
    if len(points) < 3:
        return np.empty((0, 2), dtype=np.float64)
    return np.asarray(points, dtype=np.float64)


def _points_in_polygon(x: np.ndarray, y: np.ndarray, polygon: np.ndarray) -> np.ndarray:
    """Vectorized even/odd test over pixel centres, including polygon edges."""
    inside = np.zeros(x.shape, dtype=bool)
    on_edge = np.zeros(x.shape, dtype=bool)
    x1, y1 = polygon[-1]
    tolerance = 1e-9
    for x2, y2 in polygon:
        dx = x2 - x1
        dy = y2 - y1
        cross = ((x - x1) * dy) - ((y - y1) * dx)
        within = (
            (x >= min(x1, x2) - tolerance)
            & (x <= max(x1, x2) + tolerance)
            & (y >= min(y1, y2) - tolerance)
            & (y <= max(y1, y2) + tolerance)
        )
        on_edge |= (np.abs(cross) <= tolerance) & within
        crossing = (y1 > y) != (y2 > y)
        denominator = dy if abs(dy) > np.finfo(float).eps else np.finfo(float).eps
        x_intersection = ((dx * (y - y1)) / denominator) + x1
        inside ^= crossing & (x < x_intersection)
        x1, y1 = x2, y2
    return inside | on_edge


def roi_pixels(raw_image: np.ndarray, raw_roi_geometry: Any) -> np.ndarray:
    """Return source pixels selected by a raw-space rectangle or polygon."""
    pixels = np.asarray(raw_image)
    if pixels.ndim != 2:
        raise ValueError(f"Quantification requires a 2D raw image, got {pixels.shape}")
    image_height, image_width = pixels.shape

    polygon = _polygon_points(raw_roi_geometry)
    if polygon is not None:
        if len(polygon) < 3:
            return pixels[0:0, 0:0].reshape(-1)
        left = max(0, int(np.floor(np.min(polygon[:, 0]))))
        top = max(0, int(np.floor(np.min(polygon[:, 1]))))
        right = min(image_width, int(np.ceil(np.max(polygon[:, 0]))))
        bottom = min(image_height, int(np.ceil(np.max(polygon[:, 1]))))
        if right <= left or bottom <= top:
            return pixels[0:0, 0:0].reshape(-1)
        yy, xx = np.mgrid[top:bottom, left:right]
        mask = _points_in_polygon(xx + 0.5, yy + 0.5, polygon)
        return pixels[top:bottom, left:right][mask]

    rect = _rect_components(raw_roi_geometry)
    if rect is None:
        raise ValueError("ROI geometry must be a rectangle or a polygon with points.")
    x, y, width, height = rect
    x1 = max(0, int(x))
    y1 = max(0, int(y))
    x2 = min(image_width, int(x) + max(1, int(width)))
    y2 = min(image_height, int(y) + max(1, int(height)))
    if x2 <= x1 or y2 <= y1:
        return pixels[0:0, 0:0].reshape(-1)
    return pixels[y1:y2, x1:x2].reshape(-1)


def _reported_scalar(value: np.generic | float | int) -> int | float:
    scalar = value.item() if isinstance(value, np.generic) else value
    if isinstance(scalar, (int, np.integer)):
        return int(scalar)
    return float(scalar)


def quantify_roi(
    raw_image: np.ndarray, raw_roi_geometry: Any, *, light_on_dark: bool = True,
) -> dict[str, int | float]:
    """Quantify one raw-space ROI using only immutable source values."""
    selected = roi_pixels(raw_image, raw_roi_geometry)
    if selected.size == 0:
        return {
            "Area": 0,
            "Mean": 0.0,
            "Min": 0,
            "Max": 0,
            "IntDen": 0.0,
            "RawIntDen": 0,
            "Saturated": 0,
        }
    values = selected.astype(np.float64, copy=False)
    area = int(selected.size)
    mean = float(np.mean(values))
    if np.issubdtype(selected.dtype, np.unsignedinteger):
        raw_total: int | float = int(np.sum(selected, dtype=np.uint64))
    elif np.issubdtype(selected.dtype, np.signedinteger):
        raw_total = int(np.sum(selected, dtype=np.int64))
    else:
        raw_total = float(np.sum(values, dtype=np.float64))
    total = float(raw_total)
    return {
        "Area": area,
        "Mean": round(mean, 3),
        "Min": _reported_scalar(np.min(selected)),
        "Max": _reported_scalar(np.max(selected)),
        "IntDen": round(total, 3),
        "RawIntDen": raw_total,
        "Saturated": saturated_pixel_count(selected, light_on_dark=light_on_dark),
    }


def saturated_pixel_count(selected: np.ndarray, *, light_on_dark: bool = True) -> int:
    """Pixels clipped at the signal end of the pixel range inside one ROI.

    Bright bands clip at the largest value the file can hold (65,535 in a
    16-bit image, 255 in an 8-bit one); dark bands on a light ground clip at
    0.  A band with clipped pixels is stronger than its numbers say, so its
    volume is an underestimate.  Only unsigned integer images have such a
    limit.
    """
    if selected.size == 0 or selected.dtype.kind != "u":
        return 0
    if light_on_dark:
        return int(np.count_nonzero(selected >= saturation_ceiling(selected)))
    return int(np.count_nonzero(selected == 0))


# ── Local background (auto-detected band boxes) ───────────────────────────────

BACKGROUND_STRIP_MIN_PX = 2
BACKGROUND_STRIP_MAX_PX = 4


def background_strips(
    rect: tuple[float, float, float, float],
    other_rects: list[tuple[float, float, float, float]],
    image_size: tuple[float, float],
) -> list[tuple[float, float, float, float]]:
    """Thin background strips directly above and below a band box.

    Each strip is as wide as the box, touches its top/bottom edge and is a
    quarter of the box height thick (2–4 px).  A side is dropped when its
    strip would leave the image or touch another band box.
    """
    x, y, width, height = rect
    image_w, image_h = image_size
    thickness = float(
        min(BACKGROUND_STRIP_MAX_PX, max(BACKGROUND_STRIP_MIN_PX, round(height / 4.0)))
    )
    strips: list[tuple[float, float, float, float]] = []
    for sy in (y - thickness, y + height):
        if sy < 0 or sy + thickness > image_h or x < 0 or x + width > image_w:
            continue
        blocked = False
        for ox, oy, ow, oh in other_rects:
            if ox < x + width and x < ox + ow and oy < sy + thickness and sy < oy + oh:
                blocked = True
                break
        if not blocked:
            strips.append((x, sy, width, thickness))
    return strips


def local_background_level(
    raw_image: np.ndarray,
    raw_background_rois: list[Any],
    *,
    light_on_dark: bool = True,
) -> float | None:
    """Per-pixel background from the strips next to one band box.

    The median of the strip pixels is used so a few stray pixels do not move
    it.  When the two sides disagree by more than their own noise, one side is
    probably touching other signal, so only the cleaner side (the one further
    from "signal") is used.
    """
    sides = []
    for geometry in raw_background_rois:
        values = roi_pixels(raw_image, geometry).astype(np.float64, copy=False)
        if values.size:
            sides.append(values)
    if not sides:
        return None
    if len(sides) == 1:
        return float(np.median(sides[0]))
    medians = [float(np.median(values)) for values in sides]
    pooled = np.concatenate(sides)
    noise = max(
        1.4826 * float(np.median(np.abs(values - median)))
        for values, median in zip(sides, medians)
    )
    if abs(medians[0] - medians[1]) > 2.0 * noise:
        return min(medians) if light_on_dark else max(medians)
    return float(np.median(pooled))


# How the background of one box was arrived at (the "Background from" column).
BACKGROUND_BOTH = "both strips"
BACKGROUND_ONE = "one strip (the other side is not free)"
BACKGROUND_SLOPE = "slope between the strips"
BACKGROUND_CLEANER = "cleaner strip (the other touches signal)"

# Two strips "differ" when their medians are further apart than this many
# times their own pixel noise.
STRIPS_DIFFER = 2.0
# A slope is accepted only when the strips beyond continue it: each of them
# must differ from the strip at the box, in the direction of the slope, by
# between this share and its inverse of what the slope across the box
# predicts ...
SLOPE_STEP = 0.5
# ... and no strip may be this many times as uneven as the quietest one (a
# strip lying on a band or a smear is uneven; bare membrane is not).  On the
# 24 raw sample blots the strips of 44 boxes differed and none continued on
# both sides: every one was signal beside the box, as the rule above assumes.
SLOPE_EVEN = 2.0
# A box cuts its band when the strip touching it stands above the strip
# beyond it by more than this share of the band's own height ...  Real bands
# have a faint skirt: with a box that holds the band, the strips read 3 to 7%
# of the band's height above the strips beyond (the built-in example blots),
# which costs a few percent of the volume and is not reported.  At 8% and
# more a quarter of the band or more is lost.
CUT_SHARE = 0.08
# ... and by more than this many times the pixel noise.
CUT_NOISE = 1.0


def outer_background_strips(
    rect: tuple[float, float, float, float],
    other_rects: list[tuple[float, float, float, float]],
    image_size: tuple[float, float],
) -> list[tuple[float, float, float, float]]:
    """A second strip beyond each background strip, of the same thickness.

    The strips of ``background_strips`` touch the box; these lie directly
    beyond them.  Comparing the two tells a sloped membrane (the brightness
    goes on changing at the same rate) from signal next to the box (it does
    not), and shows when the box cuts its own band (the brightness falls
    away from the box on both sides).  A strip that would leave the image or
    touch another band box is left out.
    """
    x, y, width, height = rect
    image_w, image_h = image_size
    thickness = float(
        min(BACKGROUND_STRIP_MAX_PX, max(BACKGROUND_STRIP_MIN_PX, round(height / 4.0)))
    )
    strips: list[tuple[float, float, float, float]] = []
    for sy in (y - 2.0 * thickness, y + height + thickness):
        if sy < 0 or sy + thickness > image_h or x < 0 or x + width > image_w:
            continue
        if any(
            ox < x + width and x < ox + ow and oy < sy + thickness and sy < oy + oh
            for ox, oy, ow, oh in other_rects
        ):
            continue
        strips.append((x, sy, width, thickness))
    return strips


def background_profile(
    rect: tuple[float, float, float, float],
    other_rects: list[tuple[float, float, float, float]],
    image_size: tuple[float, float],
) -> list[dict[str, Any]]:
    """The strips of one box with their place: ``{"rect", "offset", "near"}``.

    ``offset`` is the distance of the strip's middle from the middle of the
    box, negative above it; ``near`` is True for the strip touching the box.
    """
    _x, y, _width, height = rect
    middle = y + height / 2.0
    out: list[dict[str, Any]] = []
    for near, strips in (
        (True, background_strips(rect, other_rects, image_size)),
        (False, outer_background_strips(rect, other_rects, image_size)),
    ):
        for strip in strips:
            out.append({
                "rect": strip,
                "offset": strip[1] + strip[3] / 2.0 - middle,
                "near": near,
            })
    return out


def local_background(
    raw_image: np.ndarray,
    profile: list[dict[str, Any]],
    *,
    light_on_dark: bool = True,
) -> dict[str, Any]:
    """Background of one box from its strips: ``{"level", "source", "outer"}``.

    ``profile`` holds one entry per strip: ``{"roi": raw-space geometry,
    "offset": distance from the middle of the box, "near": bool}``.

    - No strip touching the box: no level (reported, not guessed).
    - One: its median.
    - Two that agree (within ``STRIPS_DIFFER`` times their noise): the median
      of both together.
    - Two that differ: nearly always one of them touches other signal (a
      second band, a smear), and the strip further from "signal" is used
      alone.  Only when the strips beyond show that the membrane itself gets
      brighter across the box (see ``_strips_lie_on_a_slope``) is the level
      halfway between the two strips used.

    ``outer`` maps a side (-1 above, +1 below) to how far the strip touching
    the box stands above the strip beyond it, towards "signal" (see
    ``box_cuts_band``).
    """
    sign = 1.0 if light_on_dark else -1.0
    samples = []
    for entry in profile:
        values = roi_pixels(raw_image, entry["roi"]).astype(np.float64, copy=False)
        if values.size:
            samples.append((float(entry["offset"]), bool(entry["near"]), values))
    near = [sample for sample in samples if sample[1]]
    far = [sample for sample in samples if not sample[1]]
    result: dict[str, Any] = {
        "level": None, "source": None, "outer": {}, "noise": 0.0, "quiet_noise": 0.0,
    }
    if not near:
        return result
    medians = {id(sample): float(np.median(sample[2])) for sample in samples}
    noise = max(
        1.4826 * float(np.median(np.abs(sample[2] - medians[id(sample)]))) for sample in near
    )
    result["noise"] = noise
    # The quietest strip: a strip lying on the edge of a band is uneven itself.
    result["quiet_noise"] = min(
        1.4826 * float(np.median(np.abs(sample[2] - medians[id(sample)]))) for sample in samples
    )
    for sample in near:
        side = -1 if sample[0] < 0 else 1
        beyond = [other for other in far if (other[0] < 0) == (sample[0] < 0)]
        if beyond:
            result["outer"][side] = sign * (medians[id(sample)] - medians[id(beyond[0])])
    if len(near) == 1:
        result.update(level=medians[id(near[0])], source=BACKGROUND_ONE)
        return result
    first, second = (medians[id(sample)] for sample in near[:2])
    if abs(first - second) <= STRIPS_DIFFER * noise:
        pooled = np.concatenate([sample[2] for sample in near])
        result.update(level=float(np.median(pooled)), source=BACKGROUND_BOTH)
        return result
    if _strips_lie_on_a_slope(near, far, medians):
        result.update(level=(first + second) / 2.0, source=BACKGROUND_SLOPE)
        return result
    result.update(
        level=min(first, second) if light_on_dark else max(first, second),
        source=BACKGROUND_CLEANER,
    )
    return result


def _strips_lie_on_a_slope(near: list, far: list, medians: dict[int, float]) -> bool:
    """True when the membrane itself gets brighter across the box.

    The two strips at the box differ.  On real blots that is nearly always
    other signal next to the box (a second band, a smear), so a slope is
    accepted on strong evidence only: a strip beyond on each side, each
    continuing the change at the rate seen across the box (between
    ``SLOPE_STEP`` and its inverse of the predicted step, in the same
    direction), and all four strips about equally even.
    """
    if len(near) != 2 or len(far) != 2:
        return False
    above, below = sorted(near, key=lambda sample: sample[0])
    far_above, far_below = sorted(far, key=lambda sample: sample[0])
    if not (far_above[0] < above[0] < 0 < below[0] < far_below[0]):
        return False
    across = medians[id(below)] - medians[id(above)]
    span = below[0] - above[0]
    if across == 0 or span <= 0:
        return False
    for inner, outer in ((above, far_above), (below, far_below)):
        predicted = across * abs(outer[0] - inner[0]) / span
        step = (medians[id(inner)] - medians[id(outer)]) * (1.0 if inner is above else -1.0)
        share = step / predicted
        if not (SLOPE_STEP <= share <= 1.0 / SLOPE_STEP):
            return False
    spreads = [
        1.4826 * float(np.median(np.abs(sample[2] - medians[id(sample)])))
        for sample in (above, below, far_above, far_below)
    ]
    return max(spreads) <= SLOPE_EVEN * max(min(spreads), 1e-9)


def box_cuts_band(background: dict[str, Any], box_mean: float, *, light_on_dark: bool = True) -> bool:
    """True when the band reaches past the top and bottom of its box.

    The strips touching the box then lie on the band's own edges: they stand
    above the strips beyond them on every side that can be compared, by more
    than ``CUT_SHARE`` of the band's height over the background and more than
    the pixel noise.  The background is then too high and the net volume too
    low.  (On a sloped membrane the brightness rises on one side and falls on
    the other, so a slope alone is not taken for this.)
    """
    level = background.get("level")
    rises = list(background.get("outer", {}).values())
    if level is None or not rises:
        return False
    sign = 1.0 if light_on_dark else -1.0
    height = sign * (float(box_mean) - float(level)) + max(rises)
    needed = max(CUT_SHARE * height, CUT_NOISE * float(background.get("quiet_noise") or 0.0))
    return height > 0 and all(rise > needed for rise in rises)


# ── Lane-profile background (default) ────────────────────────────────────────

# How the background of a box is found.
METHOD_PROFILE = "profile"   # a baseline under the band on the lane profile (default)
METHOD_STRIPS = "strips"     # the strips above and below the box (versions up to 1.0)
BACKGROUND_METHODS = (METHOD_PROFILE, METHOD_STRIPS)

# The baseline ends ("anchors") are looked for inside the box and up to half
# its height beyond it, but never less than this many pixels beyond.
PROFILE_REACH_MIN_PX = 3

# How each end of the baseline was found (the "Background from" column).
ANCHOR_VALLEY = "valley"       # the lowest point between the band and what lies beside it
ANCHOR_TANGENT = "foot"        # no valley: where a line from the other end touches the profile
ANCHOR_SHOULDER = "box edge"    # the band leans on a stronger one: cut off at the box edge
# Two tops in one box are named to the user when the lower one stands at least
# this share of the higher one above the baseline (less is a shoulder or grain).
JOINED_BANDS_SHARE = 0.2
PROFILE_SOURCE = "lane profile: {above} above, {below} below"


def profile_reach(height: float) -> int:
    """How many rows beyond a box of this height its baseline may end."""
    return max(PROFILE_REACH_MIN_PX, int(np.floor(float(height) / 2.0 + 0.5)))


# Where no stronger band is near, the baseline of a band may end this many
# widths of the band (at half its height; the median of its band row) from the
# middle of its box, so that a low box does not cut the flanks of its own band.
REACH_BAND_WIDTHS = 3.5


def wide_reach(height: float, width: float) -> int:
    """Rows beyond a box of this height for a band this wide at half its height."""
    return max(
        profile_reach(height),
        int(np.ceil(REACH_BAND_WIDTHS * float(width) - float(height) / 2.0)),
    )


def lane_profile(
    raw_image: np.ndarray,
    rect: tuple[float, float, float, float],
    to_canvas: Any = None,
    *,
    reach: int | None = None,
) -> tuple[np.ndarray, np.ndarray, int]:
    """Row sums and pixel counts of a box and the rows above and below it.

    ``rect`` is the box as drawn (x, y, width, height on the image as shown);
    ``to_canvas`` is the 2x3 matrix taking raw-image coordinates to the image
    as shown (None when the image is shown as it is stored).  Every raw pixel
    whose centre falls between the left and right edge of the box is counted
    once, in the row of the image as shown that its centre falls in: the rows
    of the box together hold exactly the pixels of the box, also when the
    image is shown rotated.

    Returns ``(sums, counts, first_row)`` for the rows from ``first_row`` on;
    rows outside the image have a count of zero.
    """
    pixels = np.asarray(raw_image)
    x, y, width, height = (float(value) for value in rect)
    reach = profile_reach(height) if reach is None else int(reach)
    first = int(np.floor(y)) - reach
    last = int(np.ceil(y + height)) + reach          # exclusive
    rows = last - first
    image_h, image_w = pixels.shape
    if to_canvas is None:
        left, right = max(0, int(round(x))), min(image_w, int(round(x + width)))
        sums = np.zeros(rows, dtype=np.float64)
        counts = np.zeros(rows, dtype=np.float64)
        top, bottom = max(0, first), min(image_h, last)
        if right > left and bottom > top:
            block = pixels[top:bottom, left:right]
            sums[top - first:bottom - first] = block.sum(axis=1, dtype=np.float64)
            counts[top - first:bottom - first] = right - left
        return sums, counts, first
    matrix = np.asarray(to_canvas, dtype=np.float64)[:2]
    full = np.vstack((matrix, (0.0, 0.0, 1.0)))
    inverse = np.linalg.inv(full)
    corners = np.array(
        ((x, first, 1.0), (x + width, first, 1.0), (x + width, last, 1.0), (x, last, 1.0))
    ) @ inverse.T
    left = max(0, int(np.floor(corners[:, 0].min())) - 1)
    right = min(image_w, int(np.ceil(corners[:, 0].max())) + 1)
    top = max(0, int(np.floor(corners[:, 1].min())) - 1)
    bottom = min(image_h, int(np.ceil(corners[:, 1].max())) + 1)
    sums = np.zeros(rows, dtype=np.float64)
    counts = np.zeros(rows, dtype=np.float64)
    if right <= left or bottom <= top:
        return sums, counts, first
    yy, xx = np.mgrid[top:bottom, left:right]
    centre_x = xx + 0.5
    centre_y = yy + 0.5
    shown_x = matrix[0, 0] * centre_x + matrix[0, 1] * centre_y + matrix[0, 2]
    shown_y = matrix[1, 0] * centre_x + matrix[1, 1] * centre_y + matrix[1, 2]
    # Nine digits: the last digits of the matrix differ between machines and
    # must not move a pixel centre across an edge.
    shown_x = np.round(shown_x, 9)
    shown_y = np.round(shown_y, 9)
    row = np.floor(shown_y).astype(np.int64) - first
    inside = (shown_x >= x) & (shown_x < x + width) & (row >= 0) & (row < rows)
    if np.any(inside):
        values = pixels[top:bottom, left:right][inside].astype(np.float64)
        sums = np.bincount(row[inside], weights=values, minlength=rows).astype(np.float64)
        counts = np.bincount(row[inside], minlength=rows).astype(np.float64)
    return sums, counts, first


def _smoothed(profile: np.ndarray) -> np.ndarray:
    padded = np.pad(profile, 1, mode="edge")
    return (padded[:-2] + 2.0 * padded[1:-1] + padded[2:]) / 4.0


# A band "stands near a stronger one" when the lane profile rises above the
# band's own top within this many rows of that top, outside the box ...
NEAR_STRONGER_PX = 15
# ... by more than this many times the noise of a row of the profile.
NEAR_STRONGER_NOISE = 3.0


def stronger_band_nearby(
    raw_image: np.ndarray,
    spec: dict[str, Any],
    *,
    noise: float,
    light_on_dark: bool = True,
) -> bool:
    """True when a stronger band lies close above or below the band of a box.

    ``spec`` is the box as for ``profile_background``; ``noise`` the pixel
    noise of the image.  The band's top is the strongest row of the smoothed
    lane profile inside the box.  A row outside the box, within
    ``NEAR_STRONGER_PX`` rows of that top, that stands higher than the top by
    more than ``NEAR_STRONGER_NOISE`` times the noise of a row mean, is a
    stronger band (or its flank): the band of the box then stands on its
    tail, and is read too low (see the known limits in the README).
    """
    spec = as_group(spec)
    x, y, width, height = (float(value) for value in spec["rect"])
    if width < 1 or height < 1:
        return False
    sums, counts, first = lane_profile(
        raw_image, spec["rect"], spec.get("to_canvas"),
        reach=NEAR_STRONGER_PX + int(np.ceil(height)),
    )
    profile = _smoothed(sums / np.maximum(counts, 1.0)) * (1.0 if light_on_dark else -1.0)
    rows = np.arange(first, first + len(profile))
    filled = counts > 0
    inside = (rows >= y) & (rows < y + height) & filled
    if not inside.any():
        return False
    top = int(rows[inside][np.argmax(profile[inside])])
    peak = float(profile[rows == top][0])
    outside = filled & ~((rows >= y) & (rows < y + height)) & (np.abs(rows - top) <= NEAR_STRONGER_PX)
    if not outside.any():
        return False
    needed = NEAR_STRONGER_NOISE * float(noise) / np.sqrt(max(1.0, width))
    return bool(float(profile[outside].max()) > peak + needed)


def _line_under(smooth: np.ndarray, above: int, below: int, peak: int) -> tuple[int, int]:
    """Ends of the lowest line under ``peak`` that touches the profile from below.

    The rows from ``above`` to ``below`` are wrapped from underneath (their
    lower convex hull); the piece of that wrap that passes under ``peak`` is
    returned.  It is ``(above, below)`` itself when the profile nowhere sags
    under the straight line between the two.
    """
    hull: list[int] = []
    for index in range(above, below + 1):
        while len(hull) >= 2:
            first, second = hull[-2], hull[-1]
            # Drop ``second`` when it lies on or above the line first -> index.
            cross = (second - first) * (smooth[index] - smooth[first]) - (index - first) * (
                smooth[second] - smooth[first]
            )
            if cross <= 0:
                hull.pop()
            else:
                break
        hull.append(index)
    for first, second in zip(hull, hull[1:]):
        if first <= peak <= second:
            return first, second
    return above, below


def profile_background(
    raw_image: np.ndarray,
    spec: dict[str, Any],
    *,
    light_on_dark: bool = True,
) -> dict[str, Any]:
    """Net volume of one band over a baseline drawn under it on the lane profile.

    The lane profile is the mean pixel value of every row across the width of
    the box, for the rows of the box and ``profile_reach`` rows above and
    below it.  From the highest row inside the box the profile is followed
    upwards and downwards (on a profile smoothed over three rows, so that
    single noisy rows do not stop it):

    - to the first valley, the lowest point before the profile rises again;
    - where it keeps falling to the end of the rows looked at (the band sits
      on a slope, such as the tail of a stronger band), the baseline ends
      where a straight line from the other end touches the profile from
      below;
    - where the strongest row of the box is its first or last one (the band
      leans on a stronger band with no dip between them), the band is cut off
      at that box edge and the baseline is level, at the height of its other
      end.

    A dip inside the box does not end the band when another top follows it
    inside the box: both are measured together, and ``joined`` says so when
    the lower top stands ``JOINED_BANDS_SHARE`` of the higher one above the
    baseline.  With ``spec["limited"]`` (the user set the top or bottom of the
    box) the ends are looked for inside the box only: a valley, or else the
    profile at that edge of the box, with a straight line between the two.

    With ``spec["group"]`` (first and last row, as on the image as shown, of
    the box as it was before it was ended between two bands or shortened by
    hand) the two ends are those of that taller box: the baseline stays under
    the whole group of bands, and the rows of the box are summed over it
    (``group_box``).  ``spec["reach"]`` is then the reach of the taller box.

    The baseline is the straight line between the two ends, which may lie
    outside the box when the band does.  The net volume is what stands above
    it, summed over the rows of the box only: the value of a box is of what
    the user framed, as with a box drawn by hand in ImageJ.  A band that
    reaches past its box is therefore read low by the part outside.

    Returns ``{"net", "level", "source", "rows", "area", "joined", "kinds"}``:
    the net volume (positive for a band, whatever the polarity), the mean
    baseline per pixel in image values, how each end was found, the first
    and last row of the baseline on the image as shown, and the pixels
    summed.  ``net`` is None when the box lies outside the image.
    """
    sign = 1.0 if light_on_dark else -1.0
    rect = tuple(float(value) for value in spec["rect"])
    if spec.get("ends") is None and not spec.get("limited"):
        whole = group_box(spec)
        if whole is not None:
            return _over_the_group_baseline(raw_image, spec, whole, light_on_dark)
    reach = spec.get("reach")
    if spec.get("ends") is not None:
        # The rows looked at must hold both ends of the baseline that is given.
        given_above, given_below = (int(row) for row in spec["ends"]["rows"])
        reach = max(
            profile_reach(rect[3]) if reach is None else int(reach),
            int(np.floor(rect[1])) - given_above,
            given_below + 1 - int(np.ceil(rect[1] + rect[3])),
        )
    sums, counts, first = lane_profile(raw_image, rect, spec.get("to_canvas"), reach=reach)
    result: dict[str, Any] = {
        "net": None, "level": None, "source": None, "rows": None, "area": 0, "joined": False,
        "kinds": None, "levels": None, "line": None,
    }
    y, height = rect[1], rect[3]
    box_first = int(np.floor(y)) - first
    box_last = int(np.ceil(y + height)) - 1 - first
    filled = counts > 0
    if not np.all(filled[box_first:box_last + 1]):
        # Part of the box is outside the image.
        usable = np.flatnonzero(filled)
        if usable.size == 0:
            return result
        box_first = max(box_first, int(usable[0]))
        box_last = min(box_last, int(usable[-1]))
        if box_last < box_first:
            return result
    # The rows that can be used: an unbroken run around the box.
    low = box_first
    while low > 0 and filled[low - 1]:
        low -= 1
    high = box_last
    while high < len(counts) - 1 and filled[high + 1]:
        high += 1
    profile = sign * sums[low:high + 1] / counts[low:high + 1]
    weights = counts[low:high + 1]
    smooth = _smoothed(profile)
    count = len(profile)
    edge_above, edge_below = box_first - low, box_last - low
    peak = edge_above + int(np.argmax(smooth[edge_above:edge_below + 1]))

    # A box whose top or bottom the user set by hand limits the baseline: its
    # ends are looked for inside the box only, and where there is no valley
    # inside, the baseline ends on the profile at the box edge.
    limited = bool(spec.get("limited"))
    kinds: dict[int, str] = {}
    ends: dict[int, int] = {}
    passed_tops: list[int] = []
    # ``spec["ends"]``: the baseline of another box is laid under these
    # columns (rows on the image as shown, and how each end was found); the
    # ends are not looked for again.  Used for the sideways range.
    given = spec.get("ends")
    if given is not None:
        row_above, row_below = (int(row) - first - low for row in given["rows"])
        ends[-1] = min(max(row_above, 0), count - 1)
        ends[1] = min(max(row_below, ends[-1]), count - 1)
        kinds[-1], kinds[1] = given["kinds"]
    for step, edge, limit in ((-1, edge_above, 0), (1, edge_below, count - 1)):
        if given is not None:
            break
        if limited and peak == edge:
            kinds[step], ends[step] = ANCHOR_SHOULDER, edge
            continue
        if peak == edge and edge_below > edge_above:
            # The strongest row of the box is its first or last one: what
            # lies there belongs to a stronger band beside the box, whether
            # its top is just outside the box or just inside it.
            kinds[step], ends[step] = ANCHOR_SHOULDER, edge
            continue
        if limited:
            limit = edge
        index = peak
        while True:
            while index != limit and smooth[index + step] < smooth[index]:
                index += step
            if index == limit or (edge - index) * step <= 0:
                break
            # A dip inside the box does not end the band when another top
            # follows it inside the box: the box holds both (a shoulder, or
            # two bands close together), and they are measured together.
            top = index
            while top != edge and smooth[top + step] >= smooth[top]:
                top += step
            if top == edge and (top == limit or smooth[top + step] >= smooth[top]):
                # Still rising where the box ends: the skirt of a band beside it.
                break
            passed_tops.append(top)
            index = top
        if limited and index == limit:
            kinds[step] = ANCHOR_SHOULDER
        else:
            kinds[step] = ANCHOR_VALLEY if index != limit else ANCHOR_TANGENT
        ends[step] = index

    def touching(fixed: int, step: int) -> int:
        """Where the lowest line from ``fixed`` meets the profile beyond the peak."""
        candidates = np.arange(peak + step, count if step > 0 else -1, step)
        if candidates.size == 0:
            return peak
        slopes = (smooth[candidates] - smooth[fixed]) / np.abs(candidates - fixed)
        return int(candidates[int(np.argmin(slopes))])

    above, below = ends[-1], ends[1]
    if given is None:
        if kinds[-1] == ANCHOR_TANGENT and kinds[1] != ANCHOR_SHOULDER:
            above = touching(below, -1)
        if kinds[1] == ANCHOR_TANGENT and kinds[-1] != ANCHOR_SHOULDER:
            below = touching(above, 1)
    if (
        given is None and spec.get("reach") is not None and not limited
        and ANCHOR_SHOULDER not in (kinds[-1], kinds[1]) and below > above
    ):
        # With the longer reach the two ends can lie far apart, and the
        # profile may sag under the straight line between them (a slow fall
        # beside the band, or a dip the box cuts off).  The baseline is then
        # the lowest line under the band that touches the profile on both
        # sides of its top.
        usual = profile_background(
            raw_image, {key: value for key, value in spec.items() if key != "reach"},
            light_on_dark=light_on_dark,
        )
        if usual["rows"] == (first + low + above, first + low + below):
            # The longer reach found the same two ends: nothing changes.
            return usual
        hull_above, hull_below = _line_under(smooth, above, below, peak)
        if hull_above != above:
            above, kinds[-1] = hull_above, ANCHOR_TANGENT
        if hull_below != below:
            below, kinds[1] = hull_below, ANCHOR_TANGENT
    span = np.arange(above, below + 1)
    # The height of the baseline at its two ends: that of the smoothed profile
    # there, or as given with the ends (the same columns measured over a
    # taller box, whose profile may end at that row).
    level_above, level_below = float(smooth[above]), float(smooth[below])
    if given is not None and given.get("levels") is not None:
        level_above, level_below = (float(value) for value in given["levels"])
    if limited:
        baseline = (
            np.interp(span, (above, below), (level_above, level_below))
            if below > above else profile[span]
        )
    elif kinds[-1] == ANCHOR_SHOULDER and kinds[1] == ANCHOR_SHOULDER:
        baseline = np.full(len(span), min(level_above, level_below))
    elif kinds[-1] == ANCHOR_SHOULDER:
        baseline = np.full(len(span), level_below)
    elif kinds[1] == ANCHOR_SHOULDER:
        baseline = np.full(len(span), level_above)
    elif below > above:
        baseline = np.interp(span, (above, below), (level_above, level_below))
    else:
        baseline = profile[span]
    # One band per box: the baseline may end outside the box, but only the
    # rows of the box are summed.  What the user framed is what is measured.
    inside = (span >= edge_above) & (span <= edge_below)
    area = float(weights[span][inside].sum())
    net = float((((profile[span] - baseline) * weights[span])[inside]).sum())
    above_line = smooth[span] - baseline
    main_height = float(above_line.max()) if len(span) else 0.0
    joined = main_height > 0 and any(
        above <= top <= below and above_line[top - above] >= JOINED_BANDS_SHARE * main_height
        for top in passed_tops
    )
    level = float(((baseline * weights[span])[inside]).sum() / area) if area else None
    result.update(
        net=net,
        level=None if level is None else sign * level,
        source=PROFILE_SOURCE.format(above=kinds[-1], below=kinds[1]),
        rows=(first + low + above, first + low + below),
        area=int(round(area)),
        joined=joined,
        kinds=(kinds[-1], kinds[1]),
        levels=(level_above, level_below),
        # The baseline as it was drawn, at its first and last row (the band
        # pointing up): for showing it, see ``lane_curve``.
        line=(float(baseline[0]), float(baseline[-1])) if len(span) else None,
    )
    return result


def lane_curve(
    raw_image: np.ndarray,
    spec: dict[str, Any],
    *,
    light_on_dark: bool = True,
    margin: int | None = None,
) -> dict[str, Any] | None:
    """The lane profile of a box with the baseline that was drawn under it, for showing.

    What ``profile_background`` measured, as the curve a user of ImageJ's gel
    plot knows: the mean of every row across the width of the box, from
    ``margin`` rows above the box and the upper end of the baseline to
    ``margin`` rows below the box and its lower end (half the box height when
    not given, three rows at least), and the straight baseline between its two
    ends.  Nothing is measured here.

    Returns None for a box that could not be measured, or else::

        {"first_row": row of values[0] on the image as shown,
         "values":    the lane profile, the band pointing up (None for rows
                      outside the image),
         "box":       (first, last) row of the box,
         "ends":      (first, last) row of the baseline,
         "line":      the baseline at those two rows}
    """
    found = profile_background(raw_image, spec, light_on_dark=light_on_dark)
    if found["net"] is None or found["rows"] is None or found["line"] is None:
        return None
    rect = tuple(float(value) for value in spec["rect"])
    box_first = int(np.floor(rect[1]))
    box_last = int(np.ceil(rect[1] + rect[3])) - 1
    end_above, end_below = (int(row) for row in found["rows"])
    if margin is None:
        margin = max(3, int(round(rect[3] / 2.0)))
    reach = max(box_first - end_above, end_below - box_last, 0) + int(margin)
    sums, counts, first = lane_profile(raw_image, rect, spec.get("to_canvas"), reach=reach)
    sign = 1.0 if light_on_dark else -1.0
    values = [
        sign * float(total) / float(count) if count > 0 else None
        for total, count in zip(sums, counts)
    ]
    # No further on either side than the margin: one end of a baseline can lie
    # far from the box, and as many rows on the other side would show what
    # lies beside the band (a strong band there dwarfs the curve of this one).
    shown_first = max(int(first), min(box_first, end_above) - int(margin))
    shown_last = min(int(first) + len(values) - 1, max(box_last, end_below) + int(margin))
    values = values[shown_first - int(first):shown_last - int(first) + 1]
    first = shown_first
    return {
        "first_row": int(first),
        "values": values,
        "box": (box_first, box_last),
        "ends": (end_above, end_below),
        "line": tuple(float(value) for value in found["line"]),
    }


def group_box(spec: dict[str, Any]) -> tuple[float, float, float, float] | None:
    """The box on which the baseline of a shortened box is found, or None.

    ``spec["group"]`` holds the top and bottom (rows of the image as shown) of
    the box as it was before Detect Band ended it between two bands, or before
    the user shortened it.  The taller box has the sides of ``spec["rect"]``
    and always holds it.  None when there is no such box, or it is no taller
    than the box itself.
    """
    group = spec.get("group")
    if group is None:
        return None
    x, y, width, height = (float(value) for value in spec["rect"])
    top, bottom = min(float(group[0]), y), max(float(group[1]), y + height)
    if top >= y and bottom <= y + height:
        return None
    return (x, top, width, bottom - top)


def group_after_edit(
    before: tuple[float, float],
    group: tuple[float, float] | None,
    now: tuple[float, float],
    *,
    resized: bool,
) -> tuple[float, float] | None:
    """Top and bottom of the box a baseline is found on, after the user changed the box.

    ``before`` and ``now`` are the top and bottom of the box before and after
    the change, ``group`` what was kept for it so far.  A box whose top or
    bottom the user moved inwards (``resized``) keeps the baseline it had:
    the box as it was is kept.  A box that is moved keeps what it had,
    unchanged, so that moving it back gives the value it had (where the box
    leaves those rows, ``group_box`` takes the rows of both).  Nothing is
    kept once the box holds all of it, or no longer touches it.
    """
    base = group if group is not None else (before if resized else None)
    if base is None:
        return None
    if now[1] <= base[0] or now[0] >= base[1]:
        return None
    if now[0] <= base[0] + 1e-6 and now[1] >= base[1] - 1e-6:
        return None
    return (float(base[0]), float(base[1]))


def as_group(spec: dict[str, Any]) -> dict[str, Any]:
    """``spec`` for the box its baseline is found on (itself, without a group)."""
    whole = group_box(spec)
    if whole is None:
        return spec
    return {**{key: value for key, value in spec.items() if key != "group"}, "rect": whole}


def baseline_reach_of(spec: dict[str, Any]) -> int:
    """Rows beyond the box itself that its baseline may end in."""
    rect = tuple(float(value) for value in spec["rect"])
    whole = group_box(spec) or rect
    reach = spec.get("reach")
    reach = profile_reach(whole[3]) if reach is None else int(reach)
    return reach + int(np.ceil(max(rect[1] - whole[1], whole[1] + whole[3] - rect[1] - rect[3])))


def _over_the_group_baseline(
    raw_image: np.ndarray,
    spec: dict[str, Any],
    whole: tuple[float, float, float, float],
    light_on_dark: bool,
) -> dict[str, Any]:
    """Net volume of a shortened box over the baseline of the box it was cut from."""
    plain = {key: value for key, value in spec.items() if key != "group"}
    found = profile_background(raw_image, {**plain, "rect": whole}, light_on_dark=light_on_dark)
    if found["rows"] is None or found["net"] is None:
        return profile_background(
            raw_image, {key: value for key, value in plain.items() if key != "reach"},
            light_on_dark=light_on_dark,
        )
    own = {key: value for key, value in plain.items() if key != "reach"}
    result = profile_background(
        raw_image,
        {**own, "ends": {
            "rows": tuple(found["rows"]), "kinds": tuple(found["kinds"]),
            "levels": tuple(found["levels"]),
        }},
        light_on_dark=light_on_dark,
    )
    # Two tops inside the box itself are still named (the box may hold two of
    # three bands); a top outside the box is not in it.
    result["joined"] = bool(
        profile_background(raw_image, own, light_on_dark=light_on_dark)["joined"]
    )
    result["group"] = (whole[1], whole[1] + whole[3])
    return result


def band_width(
    raw_image: np.ndarray,
    spec: dict[str, Any],
    *,
    light_on_dark: bool = True,
) -> float | None:
    """Width of the band of a box at half its height, in rows of the image as shown.

    Taken on the smoothed lane profile over the baseline that half the box
    height allows (``profile_reach``), between the two places where the band
    falls to half of its top, to a fraction of a row.  None when the box holds
    nothing above its baseline, or its band leans on a stronger one.
    """
    spec = {key: value for key, value in as_group(spec).items() if key not in ("reach", "ends")}
    found = profile_background(raw_image, spec, light_on_dark=light_on_dark)
    if not found["net"] or found["net"] <= 0 or found["rows"] is None:
        return None
    if ANCHOR_SHOULDER in (found["kinds"] or ()):
        return None
    sums, counts, first = lane_profile(raw_image, tuple(spec["rect"]), spec.get("to_canvas"))
    above, below = found["rows"][0] - first, found["rows"][1] - first
    if below - above < 2 or np.any(counts[above:below + 1] <= 0):
        return None
    sign = 1.0 if light_on_dark else -1.0
    smooth = _smoothed(sign * sums[above:below + 1] / counts[above:below + 1])
    over = smooth - np.interp(np.arange(len(smooth)), (0, len(smooth) - 1), (smooth[0], smooth[-1]))
    top = int(np.argmax(over))
    half = float(over[top]) / 2.0
    if half <= 0:
        return None

    def side(step: int) -> float:
        index = top
        while 0 <= index + step < len(over) and over[index + step] >= half:
            index += step
        beyond = index + step
        if not 0 <= beyond < len(over):
            return abs(index - top) + 0.5
        return abs(index - top) + float((over[index] - half) / (over[index] - over[beyond]))

    return side(-1) + side(1)


def _rows_to_another_box(rect: tuple, others: list[tuple]) -> float:
    """Rows between a box and the nearest other box above or below it."""
    x, y, width, height = rect
    free = float("inf")
    for other_x, other_y, other_w, other_h in others:
        if other_x < x + width and x < other_x + other_w:
            if other_y + other_h <= y:
                free = min(free, y - (other_y + other_h))
            elif other_y >= y + height:
                free = min(free, other_y - (y + height))
            else:
                free = 0.0
    return free


def set_baseline_reach(
    raw_image: np.ndarray,
    band_rois: list[dict],
    *,
    noise: float,
) -> None:
    """Say for every box how far its baseline on the lane profile may reach.

    A low box cuts the flanks of its own band when the baseline may end only
    half a box height beyond it.  So the baseline of a box may end
    ``REACH_BAND_WIDTHS`` widths of the band from the middle of the box, where
    the width is the median width at half height of the bands of its band row
    (``band_width``; one reach for all lanes of a row).  It stays as it was:

    - for a box with a stronger band close by (``stronger_band_nearby``): the
      baseline must not run up the flank of that band;
    - for a box whose top or bottom the user set;
    - never further than to the next box above or below.

    A box with ``spec["group"]`` is taken as the taller box it was cut from
    (``group_box``): its baseline is found there.

    Writes ``spec["reach"]`` into the lane-profile spec of the box and of its
    moved boxes (the robustness range), and ``near_stronger`` and
    ``band_width`` into the box itself.
    """
    specs = [roi.get("profile") or roi.get("compare_profile") for roi in band_rois]
    rects = [tuple(float(v) for v in spec["rect"]) if spec else None for spec in specs]
    widths: dict[Any, list[float]] = {}
    for roi, spec in zip(band_rois, specs):
        if spec is None:
            continue
        light = bool(roi.get("light_on_dark", True))
        roi["near_stronger"] = stronger_band_nearby(raw_image, spec, noise=noise, light_on_dark=light)
        if spec.get("limited") or roi["near_stronger"]:
            continue
        width = band_width(raw_image, spec, light_on_dark=light)
        if width:
            widths.setdefault(roi.get("band"), []).append(width)
    for position, (roi, spec) in enumerate(zip(band_rois, specs)):
        if spec is None:
            continue
        found = widths.get(roi.get("band"))
        roi["band_width"] = round(float(np.median(found)), 2) if found else None
        if not found or spec.get("limited") or roi["near_stronger"]:
            continue
        others = [rect for index, rect in enumerate(rects) if rect is not None and index != position]

        def widen(one: dict) -> None:
            # For a shortened box: the reach of the box it was cut from.
            rect = tuple(float(v) for v in as_group(one)["rect"])
            usual = profile_reach(rect[3])
            free = _rows_to_another_box(rect, others)
            reach = max(usual, int(min(wide_reach(rect[3], roi["band_width"]), free)))
            if reach > usual:
                one["reach"] = reach

        widen(spec)
        for variant in roi.get("robustness") or ():
            if isinstance(variant, dict) and "profile" in variant:
                widen(variant["profile"])


# Robustness range: the box is measured again a little moved and a little
# larger or smaller, as another person might have drawn it.
ROBUST_SHIFT_PX = 2   # moved left/right and up/down by this much
ROBUST_GROW_PX = 1    # every side moved out, or in, by this much


def robustness_boxes(
    rect: tuple[float, float, float, float],
    image_size: tuple[float, float],
) -> list[tuple[float, float, float, float]]:
    """The 26 boxes a little beside ``rect``: 9 places times 3 sizes, less itself.

    A box that would leave the image, or be under 3 px wide or high, is left out.
    """
    x, y, width, height = rect
    image_w, image_h = image_size
    out: list[tuple[float, float, float, float]] = []
    for grow in (0, ROBUST_GROW_PX, -ROBUST_GROW_PX):
        for dy in (0, -ROBUST_SHIFT_PX, ROBUST_SHIFT_PX):
            for dx in (0, -ROBUST_SHIFT_PX, ROBUST_SHIFT_PX):
                if not (grow or dx or dy):
                    continue
                box = (x + dx - grow, y + dy - grow, width + 2 * grow, height + 2 * grow)
                if box[2] < 3 or box[3] < 3:
                    continue
                if box[0] < 0 or box[1] < 0 or box[0] + box[2] > image_w or box[1] + box[3] > image_h:
                    continue
                out.append(box)
    return out


def _background_level(
    raw_image: np.ndarray, geometry: dict[str, Any], light_on_dark: bool,
) -> tuple[float | None, dict[str, Any] | None]:
    """Background per pixel of one box, and how it was found (new boxes only)."""
    if "background_profile" in geometry:
        background = local_background(
            raw_image, geometry["background_profile"], light_on_dark=light_on_dark
        )
        return background["level"], background
    return (
        local_background_level(raw_image, geometry["background_rois"], light_on_dark=light_on_dark),
        None,
    )


def _net_volume_range(
    raw_image: np.ndarray,
    net_volume: float | None,
    variants: list[dict[str, Any]],
    light_on_dark: bool,
) -> tuple[float | None, float | None]:
    """Lowest and highest net volume of a box and the boxes a little beside it.

    A variant with no free background strip is left out, like the box itself
    would be; with no net volume for the box there is no range.
    """
    if net_volume is None:
        return None, None
    sign = 1.0 if light_on_dark else -1.0
    values = [float(net_volume)]
    for variant in variants:
        if "profile" in variant:
            measured = profile_background(raw_image, variant["profile"], light_on_dark=light_on_dark)
            if measured["net"] is not None:
                values.append(round(measured["net"], 3))
            continue
        level, _background = _background_level(raw_image, variant, light_on_dark)
        if level is None:
            continue
        selected = roi_pixels(raw_image, variant)
        if selected.size == 0:
            continue
        total = float(np.sum(selected, dtype=np.float64))
        values.append(round(sign * (total - level * selected.size), 3))
    return min(values), max(values)


def _sideways_range(
    raw_image: np.ndarray,
    spec: dict[str, Any],
    measured: dict[str, Any],
    variants: list[dict[str, Any]],
    light_on_dark: bool,
) -> tuple[float | None, float | None]:
    """Lowest and highest net volume when only the sides of the box are moved.

    The boxes beside the drawn one are measured again over the baseline of
    the drawn box: the same first and last row, each end of the same kind,
    and only the columns of the moved box.  What is left is how far the
    number depends on where the left and right edge of the box sit; the full
    range (``_net_volume_range``) also holds what the top and bottom do.
    """
    if measured.get("net") is None or measured.get("rows") is None:
        return None, None
    _x, y, _width, height = (float(value) for value in spec["rect"])
    ends = {"rows": tuple(measured["rows"]), "kinds": tuple(measured["kinds"])}
    values = [round(float(measured["net"]), 3)]
    done: set[tuple[float, float]] = set()
    for variant in variants:
        other = variant.get("profile")
        if other is None:
            continue
        x, _y, width, _height = (float(value) for value in other["rect"])
        if (x, width) in done:
            continue
        done.add((x, width))
        beside = profile_background(
            raw_image,
            {**other, "rect": (x, y, width, height), "ends": ends, "reach": spec.get("reach")},
            light_on_dark=light_on_dark,
        )
        if beside["net"] is not None:
            values.append(round(beside["net"], 3))
    return min(values), max(values)


def measure_all_lanes(
    image_path: str,
    band_rois: list,
    image_transform: dict[str, Any] | None = None,
) -> list[dict]:
    """Load the source once and quantify raw-space ROIs at native bit depth.

    image_transform remains accepted for old callers and saved workflows, but
    is intentionally ignored because it is presentation-only metadata.
    """
    del image_transform
    raw_image = load_raw_quantification_image(image_path)
    log.info(
        "Raw image loaded for quantification: %dx%d dtype=%s",
        raw_image.shape[1],
        raw_image.shape[0],
        raw_image.dtype,
    )
    return measure_all_lanes_in_array(raw_image, band_rois)


def measure_all_lanes_in_array(arr: np.ndarray, band_rois: list) -> list[dict]:
    """Quantify raw-space ROIs from an already loaded native-depth array."""
    raw_image = np.asarray(arr)
    results: list[dict] = []
    for ordinal, geometry in enumerate(band_rois, start=1):
        if isinstance(geometry, dict):
            lane_index = int(geometry.get("lane", ordinal))
            band_index = geometry.get("band")
            band_label = geometry.get("band_label")
        else:
            lane_index = ordinal
            band_index = None
            band_label = None
        light_on_dark = (
            bool(geometry.get("light_on_dark", True)) if isinstance(geometry, dict) else True
        )
        row = {"lane": lane_index, **quantify_roi(raw_image, geometry, light_on_dark=light_on_dark)}
        if band_index is not None:
            row["band"] = band_label or f"Band {int(band_index)}"
        if isinstance(geometry, dict) and (
            "background_profile" in geometry or "background_rois" in geometry
            or "profile" in geometry
        ):
            level, background = (
                _background_level(raw_image, geometry, light_on_dark)
                if "background_profile" in geometry or "background_rois" in geometry
                else (None, None)
            )
            if background is not None:
                row["Background from"] = background["source"]
                row["Cuts band"] = box_cuts_band(
                    background, float(row["Mean"]), light_on_dark=light_on_dark
                )
            profiled = (
                profile_background(raw_image, geometry["profile"], light_on_dark=light_on_dark)
                if "profile" in geometry else None
            )
            if profiled is not None:
                # The baseline under the band on the lane profile (the default).
                row["Background from"] = profiled["source"]
                row["Baseline rows"] = list(profiled["rows"]) if profiled["rows"] else None
                # Top and bottom of the taller box the baseline was found on
                # (a box ended between two bands, or shortened by hand).
                row["Baseline box"] = (
                    [float(value) for value in profiled["group"]] if profiled.get("group") else None
                )
                row["Joined bands"] = bool(profiled.get("joined"))
                if profiled["net"] is None:
                    row["Background"] = None
                    row["Net Mean"] = None
                    row["Net IntDen"] = None
                else:
                    row["Background"] = round(profiled["level"], 3)
                    row["Net IntDen"] = round(profiled["net"], 3)
                    row["Net Mean"] = round(profiled["net"] / max(1.0, float(row["Area"])), 3)
            elif level is None:
                # No usable background next to this box: report it instead of guessing.
                row["Background"] = None
                row["Net Mean"] = None
                row["Net IntDen"] = None
            else:
                sign = 1.0 if light_on_dark else -1.0
                row["Background"] = round(level, 3)
                row["Net Mean"] = round(sign * (float(row["Mean"]) - level), 3)
                row["Net IntDen"] = round(
                    sign * (float(row["IntDen"]) - level * float(row["Area"])), 3
                )
            # The same box by the other method, for comparison only: nothing
            # else is worked out from it.
            if profiled is not None and ("background_profile" in geometry or "background_rois" in geometry):
                sign = 1.0 if light_on_dark else -1.0
                row["Net other"] = None if level is None else round(
                    sign * (float(row["IntDen"]) - level * float(row["Area"])), 3
                )
            elif profiled is None and "compare_profile" in geometry:
                other = profile_background(
                    raw_image, geometry["compare_profile"], light_on_dark=light_on_dark
                )
                row["Net other"] = None if other["net"] is None else round(other["net"], 3)
            if "robustness" in geometry:
                low, high = _net_volume_range(
                    raw_image, row["Net IntDen"], geometry["robustness"], light_on_dark
                )
                row["Net low"] = low
                row["Net high"] = high
                if profiled is not None:
                    row["Net side low"], row["Net side high"] = _sideways_range(
                        raw_image, geometry["profile"], profiled,
                        geometry["robustness"], light_on_dark,
                    )
        results.append(row)
        log.info("Lane %d: %s", lane_index, row)
    return results
