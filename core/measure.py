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
        level, _background = _background_level(raw_image, variant, light_on_dark)
        if level is None:
            continue
        selected = roi_pixels(raw_image, variant)
        if selected.size == 0:
            continue
        total = float(np.sum(selected, dtype=np.float64))
        values.append(round(sign * (total - level * selected.size), 3))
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
        ):
            level, background = _background_level(raw_image, geometry, light_on_dark)
            if background is not None:
                row["Background from"] = background["source"]
                row["Cuts band"] = box_cuts_band(
                    background, float(row["Mean"]), light_on_dark=light_on_dark
                )
            if level is None:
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
            if "robustness" in geometry:
                low, high = _net_volume_range(
                    raw_image, row["Net IntDen"], geometry["robustness"], light_on_dark
                )
                row["Net low"] = low
                row["Net high"] = high
        results.append(row)
        log.info("Lane %d: %s", lane_index, row)
    return results
