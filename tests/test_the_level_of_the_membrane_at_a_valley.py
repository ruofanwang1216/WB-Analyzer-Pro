"""An end of a baseline at a valley beside bare membrane takes the level of that membrane.

A valley is the first row beside the band where the smoothed lane profile
stops falling.  On bare membrane that row is a low of the noise: it lies
under the membrane, a line between two such lows lies under the membrane too,
and every band reads high by the same number of counts, which is a fifth of a
band whose top is as high as the pixel noise.  As measured
(``measure.as_measured``) the level of such an end is the mean of the smoothed
profile over the rows of membrane from the valley outwards, and the line goes
through the middle of those rows on either side.  An end that this would move
further from its valley than ``MEMBRANE_NEAR`` times the grain of the profile
keeps the level of the valley: the rows beside it are not level membrane.

Where boxes are placed nothing changes, and neither does a valley between two
bands close together, a box whose top or bottom was set by hand, or a band row
read between the lows of the lane curve.
"""
from __future__ import annotations

import numpy as np

from core import blank, measure
from core.measure import (
    ANCHOR_VALLEY, MEMBRANE_GRAINS, MEMBRANE_LEAST_ROWS, MEMBRANE_NEAR, MEMBRANE_ROWS,
    as_measured, lane_curve, profile_background,
)

HIGH, WIDE = 120, 260
BOX_WIDTH, BOX_HEIGHT, PITCH = 22, 12, 28
NOISE = 60.0
GROUND = 2000.0


def band_shape() -> np.ndarray:
    """One band of the size of a box, summing to 1 (as the bands the benchmark adds)."""
    down = np.exp(-0.5 * ((np.arange(BOX_HEIGHT) - (BOX_HEIGHT - 1) / 2) / (BOX_HEIGHT / 6)) ** 2)
    across = 1 / (1 + np.exp((np.abs(np.arange(BOX_WIDTH) - (BOX_WIDTH - 1) / 2) - 0.38 * BOX_WIDTH)))
    shape = np.outer(down, across)
    return shape / shape.sum()


def blot(times_noise: float, seed: int, *, slope: float = 0.0, lanes: int = 8):
    """A row of equal bands whose top stands ``times_noise`` times the pixel noise above
    a noisy membrane (``slope`` counts brighter per row).  Returns image, boxes, amount."""
    rng = np.random.default_rng(seed)
    image = GROUND + slope * np.arange(HIGH)[:, None] + rng.normal(0.0, NOISE, (HIGH, WIDE))
    shape = band_shape()
    amount = times_noise * NOISE / shape.max()
    boxes = []
    top = (HIGH - BOX_HEIGHT) // 2
    for lane in range(lanes):
        left = 12 + lane * PITCH
        image[top:top + BOX_HEIGHT, left:left + BOX_WIDTH] += amount * shape
        boxes.append((float(left), float(top), float(BOX_WIDTH), float(BOX_HEIGHT)))
    return np.clip(np.rint(image), 0, 65535).astype(np.uint16), boxes, amount


def readings(times_noise: float, *, measured: bool, seeds=range(12), slope: float = 0.0):
    """Reading / true amount of every band of ``len(seeds)`` blots."""
    out = []
    for seed in seeds:
        image, boxes, amount = blot(times_noise, seed, slope=slope)
        for box in boxes:
            spec = {"rect": box, "noise": NOISE}
            if measured:
                with as_measured():
                    out.append(profile_background(image, spec)["net"] / amount)
            else:
                out.append(profile_background(image, spec)["net"] / amount)
    return np.array(out)


def test_a_faint_band_no_longer_reads_high():
    """A band whose top is twice the pixel noise: high between the lows of the noise,
    right at the level of the membrane."""
    valley = readings(2.0, measured=False)
    membrane = readings(2.0, measured=True)
    assert np.median(valley) > 1.06
    assert abs(np.median(membrane) - 1.0) < 0.04
    # ... and no less exactly: the single band is not further off than before.
    assert np.median(np.abs(membrane - 1.0)) <= np.median(np.abs(valley - 1.0))


def test_a_clear_band_reads_what_it_read():
    valley = readings(64.0, measured=False, seeds=range(4))
    membrane = readings(64.0, measured=True, seeds=range(4))
    assert abs(np.median(membrane) - 1.0) < 0.01
    assert np.max(np.abs(membrane / valley - 1.0)) < 0.02


def test_a_sloping_membrane_is_followed():
    """The line goes through the middle of the rows of membrane on either side."""
    membrane = readings(4.0, measured=True, slope=6.0)
    assert abs(np.median(membrane) - 1.0) < 0.04


def test_an_empty_box_reads_nearer_zero():
    rng = np.random.default_rng(5)
    image = np.clip(np.rint(GROUND + rng.normal(0.0, NOISE, (HIGH, WIDE))), 0, 65535).astype(np.uint16)
    plain, measured = [], []
    for top in range(20, 90, 10):
        for left in range(10, 230, 24):
            spec = {"rect": (float(left), float(top), float(BOX_WIDTH), float(BOX_HEIGHT)), "noise": NOISE}
            plain.append(profile_background(image, spec)["net"])
            with as_measured():
                measured.append(profile_background(image, spec)["net"])
    assert np.median(plain) > 0
    assert abs(np.median(measured)) < 0.7 * np.median(plain)


def test_where_boxes_are_placed_nothing_changes():
    """Outside ``as_measured`` (box fitting) the ends keep the level of the valley."""
    image, boxes, _amount = blot(4.0, 1)
    spec = {"rect": boxes[2], "noise": NOISE}
    found = profile_background(image, spec)
    assert found["membrane"] is False
    left, _top, width, _height = (int(value) for value in boxes[2])
    smooth = measure._smoothed(image[:, left:left + width].astype(float).mean(axis=1))
    assert found["kinds"] == (ANCHOR_VALLEY, ANCHOR_VALLEY)
    assert found["levels"] == (smooth[found["rows"][0]], smooth[found["rows"][1]])


def test_the_ends_stay_on_the_rows_of_the_valleys():
    image, boxes, _amount = blot(4.0, 1)
    spec = {"rect": boxes[2], "noise": NOISE}
    before = profile_background(image, spec)
    with as_measured():
        found = profile_background(image, spec)
        curve = lane_curve(image, spec)
    assert found["membrane"] is True
    assert found["rows"] == before["rows"] and found["kinds"] == before["kinds"]
    assert found["source"] == before["source"]
    # The card draws the line that was measured.
    assert curve["ends"] == found["rows"] and curve["line"] == found["line"]


def test_the_level_is_the_mean_of_the_rows_of_membrane():
    """Flat rows beyond the valley: the mean of the smoothed profile over them."""
    smooth = np.array([10.0, 12.0, 9.0, 11.0, 8.0, 30.0, 80.0, 30.0])
    middle, level = measure._membrane_end(smooth, 4, -1, grain=2.0)
    assert (middle, level) == (2.0, 10.0)
    # No further than ``MEMBRANE_ROWS`` rows.
    flat = np.full(40, 5.0)
    middle, _level = measure._membrane_end(flat, 30, -1, grain=1.0)
    assert middle == 30 - (MEMBRANE_ROWS - 1) / 2


def test_a_rise_or_a_fall_beyond_the_valley_is_not_membrane():
    grain = 1.0
    rise = MEMBRANE_GRAINS * grain + 0.5
    # Another band begins one row beyond the valley: a real valley between two bands.
    assert measure._membrane_end(np.array([50.0, 20.0, 5.0 + rise, 5.0, 40.0]), 3, -1, grain) is None
    # A small top and then a fall (a ladder of bands): the rows beyond it are not membrane.
    falls = np.array([5.0 - 2 * rise, 5.0 - rise, 5.5, 5.0, 40.0])
    assert measure._membrane_end(falls, 3, -1, grain) is None
    assert MEMBRANE_LEAST_ROWS == 3


def flank_blot(times_noise: float, seed: int, *, high: float = 1.0, lanes: int = 8):
    """As ``blot``, with the membrane above the bands ``high`` times the pixel noise
    brighter from nine rows above their middle on (a smear or the edge of a patch):
    the valley above each band lies at the foot of that flank."""
    rng = np.random.default_rng(seed)
    middle = (HIGH - 1) / 2
    rows = np.arange(HIGH)[:, None]
    ground = GROUND + high * NOISE / (1 + np.exp((rows - (middle - 9)) / 1.5))
    image = ground + rng.normal(0.0, NOISE, (HIGH, WIDE))
    shape = band_shape()
    amount = times_noise * NOISE / shape.max()
    boxes = []
    top = (HIGH - BOX_HEIGHT) // 2
    for lane in range(lanes):
        left = 12 + lane * PITCH
        image[top:top + BOX_HEIGHT, left:left + BOX_WIDTH] += amount * shape
        boxes.append((float(left), float(top), float(BOX_WIDTH), float(BOX_HEIGHT)))
    return np.clip(np.rint(image), 0, 65535).astype(np.uint16), boxes, amount


def test_an_end_is_never_moved_far_from_its_valley(monkeypatch):
    """However the membrane lies beside a band, the level of an end stays within
    ``MEMBRANE_NEAR`` times the grain of the profile of the valley itself."""
    grains = []
    found_end = measure._membrane_end

    def seen(smooth, end, side, grain):
        grains.append(grain)
        return found_end(smooth, end, side, grain)

    monkeypatch.setattr(measure, "_membrane_end", seen)
    moved = 0
    for make, more in ((blot, {}), (blot, {"slope": 4.0}), (flank_blot, {}), (flank_blot, {"high": 3.0})):
        for seed in range(6):
            image, boxes, _amount = make(2.0, seed, **more)
            for box in boxes:
                spec = {"rect": box, "noise": NOISE}
                valleys = profile_background(image, spec)
                grains.clear()
                with as_measured():
                    found = profile_background(image, spec)
                assert found["rows"] == valleys["rows"]
                if not found["membrane"]:
                    assert found["levels"] == valleys["levels"]
                    continue
                moved += 1
                for level, valley in zip(found["levels"], valleys["levels"]):
                    assert abs(level - valley) <= MEMBRANE_NEAR * grains[0] + 1e-9
    assert moved > 100


def test_a_flank_beside_the_band_is_not_taken_for_membrane(monkeypatch):
    """Brighter membrane begins a few rows above the bands.  The rows beyond the
    upper valley lie on its flank; their mean is not the level under the band,
    and a faint band read from it reads low.  The bound keeps such ends on
    their valleys, and the reading nearer the truth."""
    def median_reading() -> float:
        out = []
        for seed in range(12):
            image, boxes, amount = flank_blot(2.0, seed)
            for box in boxes:
                with as_measured():
                    out.append(profile_background(image, {"rect": box, "noise": NOISE})["net"] / amount)
        return float(np.median(out))

    bounded = median_reading()
    monkeypatch.setattr(measure, "MEMBRANE_NEAR", 1e9)
    unbounded = median_reading()
    assert unbounded < bounded < 1.0
    assert 1.0 - bounded < 0.75 * (1.0 - unbounded)


def test_a_valley_between_two_close_bands_keeps_its_level():
    """Two rows of clear bands 14 rows apart: the valley between them is not membrane."""
    rng = np.random.default_rng(2)
    image = GROUND + rng.normal(0.0, NOISE, (HIGH, WIDE))
    shape = band_shape()
    amount = 64.0 * NOISE / shape.max()
    for top in (40, 54):
        image[top:top + BOX_HEIGHT, 30:30 + BOX_WIDTH] += amount * shape
    image = np.clip(np.rint(image), 0, 65535).astype(np.uint16)
    spec = {"rect": (30.0, 40.0, float(BOX_WIDTH), float(BOX_HEIGHT)), "noise": NOISE}
    before = profile_background(image, spec)
    with as_measured():
        found = profile_background(image, spec)
    # The lower end, between the two bands, is as it was.
    assert found["rows"] == before["rows"]
    assert found["levels"][1] == before["levels"][1] or abs(found["net"] / before["net"] - 1.0) < 0.01


def test_a_box_set_by_hand_and_a_row_between_the_lows_are_left_alone():
    image, boxes, _amount = blot(4.0, 1)
    for more in ({"limited": True}, {"between_the_lows": True}):
        spec = {"rect": boxes[2], "noise": NOISE, **more}
        with as_measured():
            found = profile_background(image, spec)
        assert found["membrane"] is False


def test_blank_boxes_are_read_as_the_bands_of_their_row():
    """The blank of a row is measured as measured, and between the lows where the row is."""
    rng = np.random.default_rng(9)
    image = np.clip(np.rint(GROUND + rng.normal(0.0, NOISE, (300, 400))), 0, 65535).astype(np.uint16)
    row = [(float(40 + 30 * lane), 140.0, 22.0, 12.0) for lane in range(8)]
    taken = np.zeros(image.shape, dtype=bool)
    taken[136:156, 36:284] = True
    usual = blank.blank_of_row(image, taken, row, [row])
    lows = blank.blank_of_row(image, taken, row, [row], between_the_lows=True)
    kind = blank.KIND_OPEN
    assert usual[kind]["count"] >= blank.MIN_BLANK_BOXES
    # As the value of a box at one of the places is read in the table ...
    place = usual["places"][0]
    with as_measured():
        direct = profile_background(image, {"rect": place, "to_canvas": None, "limited": False})
    assert direct["membrane"] is True
    # ... so an empty box reads nearer zero than between the lows of the noise,
    plain = [profile_background(image, {"rect": spot})["net"] for spot in usual["places"]]
    assert usual[kind]["median"] < 0.75 * float(np.median(plain))
    # and a row read between the lows has a higher blank limit.
    assert lows[kind]["limit"] > 1.2 * usual[kind]["limit"]
