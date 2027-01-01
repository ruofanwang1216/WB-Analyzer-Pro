"""Is there a band in this box?

A box placed by the detector, or moved by the user, can sit on empty
membrane.  Its numbers are then noise, and a chart drawn from them misleads.
This module answers one question per box: does a band stand out of the local
background inside it?

The measure is the band's contrast: the strongest third of the box's lines
(a band is a few lines high, the box is roomier), minus the level of the thin
strips directly above and below the box, in units of the image's pixel noise.
On a quiet image an empty box reads about 0–1.5 (uneven background next to
strong bands) and a faint band 2 and more, so 2 is enough on its own.

On a noisy image (a long exposure of a weak signal) that is too strict: a band
is as wide as its lane, so it is plain to the eye, and far beyond chance, at a
contrast of 1 to 2.  Such a box is also taken for a band when its signal is
well beyond what noise does to a box of its size and it is not small beside
the strongest band of the same image; uneven background is a few percent of
the strong bands, a faint band on a faint blot is not.

Close beside a stronger band the strips above and below a box do not lie on
background: one lies on the flank of the stronger band, the other often on
the next band.  A faint band between them then has no contrast, although its
lane curve shows a peak of its own and the baseline under that peak is what
is measured.  Such a box is judged on its lane curve instead
(``seen_on_the_lane_curve``): a band is seen when the curve has a valley on
each side of the band and the top stands ``OWN_PEAK`` times the noise of a row
of the box above the baseline between the two valleys.

Qt-free; the boxes are (x, y, width, height) in the pixels given.
"""
from __future__ import annotations

from typing import Sequence

import numpy as np

from core.measure import ON_THE_CURVE, background_strips, lane_curve, profile_background

Box = tuple[float, float, float, float]

# A band is seen when its contrast reaches this many noise levels.
SEEN_CONTRAST = 2.0
# Below that it is still seen when the signal is this many times the noise of
# what is compared (the mean of the strongest lines against the strips) ...
FAINT_SIGNIFICANCE = 8.0
# ... and at least this share of the strongest box of the same image.
FAINT_SHARE = 0.25
# Fewer boxes with a band than this share of all boxes: the detection found noise.
MIN_SEEN_SHARE = 0.5
# Beside a stronger band: the top of the lane curve stands this many times the
# noise of a row of the box above the baseline between its two valleys.
OWN_PEAK = 5.0


def to_gray(pixels: np.ndarray) -> np.ndarray:
    image = np.asarray(pixels)
    if image.ndim == 3:
        rgb = image[:, :, :3].astype(np.float32)
        return 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
    return image


def pixel_noise(pixels: np.ndarray) -> float:
    """Standard deviation of the pixel noise, whatever the image shows.

    Taken from the differences of neighbouring pixels, which bands and
    background gradients hardly touch; the median makes it robust.  An image
    that was enlarged has equal neighbours, so pixels two apart are compared
    as well and the larger estimate is used.
    """
    image = to_gray(pixels).astype(np.float32, copy=False)
    estimates = [0.0]
    for step in (1, 2):
        if image.shape[1] <= step:
            continue
        difference = image[:, step:] - image[:, :-step]
        centre = float(np.median(difference))
        spread = float(np.median(np.abs(difference - centre)))
        estimates.append(1.4826 * spread / np.sqrt(2.0))
    return float(max(estimates))


def box_contrast(
    pixels: np.ndarray,
    box: Box,
    other_boxes: Sequence[Box],
    *,
    light_on_dark: bool = True,
    noise: float | None = None,
) -> float | None:
    """Contrast of the band in one box, in noise levels.  None when it cannot be told.

    It cannot be told without background next to the box (it touches the
    image border or other boxes on both sides) or in an image without noise.
    """
    reading = _box_reading(pixels, box, other_boxes, light_on_dark=light_on_dark, noise=noise)
    return None if reading is None else reading[0]


def _box_reading(
    pixels: np.ndarray,
    box: Box,
    other_boxes: Sequence[Box],
    *,
    light_on_dark: bool,
    noise: float | None,
) -> tuple[float, float] | None:
    """(contrast, significance) of one box; None when they cannot be told.

    The contrast is in pixel-noise levels.  The significance is the same
    signal in units of its own noise: the strongest lines are a mean over
    many pixels, and so is the level of the strips, so a band as wide as a
    lane is certain long before each of its pixels stands out.
    """
    image = to_gray(pixels)
    height, width = image.shape
    x, y, box_w, box_h = (int(round(float(value))) for value in box)
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(width, x + box_w), min(height, y + box_h)
    if x1 - x0 < 1 or y1 - y0 < 1:
        return None
    strips = background_strips(
        tuple(float(v) for v in box), [tuple(float(v) for v in other) for other in other_boxes],
        (float(width), float(height)),
    )
    around = [
        image[int(sy):int(sy + sh), int(sx):int(sx + sw)].astype(np.float32).ravel()
        for sx, sy, sw, sh in strips
    ]
    around = [values for values in around if values.size]
    if not around:
        return None
    if noise is None:
        noise = pixel_noise(image)
    if noise <= 0:
        return None
    strip_pixels = np.concatenate(around)
    level = float(np.median(strip_pixels))
    lines = image[y0:y1, x0:x1].astype(np.float32).mean(axis=1) - level
    if not light_on_dark:
        lines = -lines
    strongest = np.sort(lines)[-max(1, lines.size // 3):]
    signal = float(strongest.mean())
    # Noise of a mean of n pixels: noise ÷ √n; of a median, 1.25 times that.
    averaged = strongest.size * (x1 - x0)
    own_noise = noise * float(np.sqrt(1.0 / averaged + 1.57 / strip_pixels.size))
    return signal / noise, signal / own_noise


def boxes_seen(
    pixels: np.ndarray,
    boxes: Sequence[Box],
    *,
    light_on_dark: bool = True,
    noise: float | None = None,
) -> list[bool]:
    """For each box, whether a band is seen in it.

    Give all the boxes of the image: a faint band is judged beside the
    strongest one (see the top of this module).  A box whose contrast cannot
    be told counts as seen: nothing is known against it.  ``noise`` is the
    image's pixel noise when the caller has worked it out before (it takes a
    moment on a large image).
    """
    image = to_gray(pixels)
    if noise is None:
        noise = pixel_noise(image)
    readings = []
    for position, box in enumerate(boxes):
        others = [other for index, other in enumerate(boxes) if index != position]
        readings.append(
            _box_reading(image, box, others, light_on_dark=light_on_dark, noise=noise)
        )
    strongest = max((reading[0] for reading in readings if reading is not None), default=0.0)
    out: list[bool] = []
    for reading in readings:
        if reading is None:
            out.append(True)
            continue
        contrast, significance = reading
        out.append(
            contrast >= SEEN_CONTRAST
            or (significance >= FAINT_SIGNIFICANCE and contrast >= FAINT_SHARE * strongest)
        )
    return out


def peak_of_its_own(
    raw_image: np.ndarray,
    spec: dict,
    *,
    noise: float,
    light_on_dark: bool = True,
) -> bool:
    """Whether the lane curve of a box has a peak of its own.

    ``spec`` is the box as for ``measure.profile_background``; ``noise`` the
    pixel noise of the image.  A peak of its own: the baseline of the box
    runs from a valley above the band to a valley below it (not from the edge
    of the box, and not from the foot of a slope), and between the two the
    curve rises ``OWN_PEAK`` times the noise of a row of the box above the
    baseline.
    """
    if noise <= 0:
        return False
    found = profile_background(raw_image, spec, light_on_dark=light_on_dark)
    kinds = tuple(found["kinds"] or ())
    if found["net"] is None or len(kinds) != 2 or any(kind not in ON_THE_CURVE for kind in kinds):
        return False
    curve = lane_curve(raw_image, spec, light_on_dark=light_on_dark, margin=0)
    if curve is None:
        return False
    values = np.array(
        [np.nan if value is None else float(value) for value in curve["values"]], dtype=float
    )
    rows = int(curve["first_row"]) + np.arange(len(values))
    end_above, end_below = (int(row) for row in curve["ends"])
    if end_below <= end_above:
        return False
    between = (rows >= end_above) & (rows <= end_below) & np.isfinite(values)
    if not between.any():
        return False
    baseline = np.interp(rows[between], (end_above, end_below), curve["line"])
    top = float((values[between] - baseline).max())
    width = max(1.0, float(spec["rect"][2]))
    return top >= OWN_PEAK * float(noise) / float(np.sqrt(width))


def seen_on_the_lane_curve(
    raw_image: np.ndarray,
    band_rois: Sequence[dict],
    seen: Sequence[bool],
    *,
    noise: float,
    never: Sequence[bool] | None = None,
) -> list[bool]:
    """``seen`` with the boxes beside a stronger band judged on their lane curve.

    ``band_rois`` are the boxes as they are measured on the lane profile
    (``roi["profile"]``, and ``roi["near_stronger"]`` as
    ``measure.set_baseline_reach`` left it); ``seen`` what ``boxes_seen``
    said of them.  A box in which no band was seen, with a stronger band
    close above or below, is seen after all when its lane curve has a peak of
    its own (``peak_of_its_own``).  ``never`` names boxes that stay as they
    are (a box that measures no more than an empty one holds no band).  No
    box that was seen becomes unseen.
    """
    out = [bool(value) for value in seen]
    for position, roi in enumerate(band_rois):
        if position >= len(out) or out[position]:
            continue
        if never is not None and position < len(never) and never[position]:
            continue
        spec = roi.get("profile")
        if spec is None or not roi.get("near_stronger"):
            continue
        out[position] = peak_of_its_own(
            raw_image, spec, noise=noise, light_on_dark=bool(roi.get("light_on_dark", True)),
        )
    return out
