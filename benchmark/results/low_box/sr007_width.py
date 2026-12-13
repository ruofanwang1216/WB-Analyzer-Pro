"""Width of a band at half its height, in rows, on the lane profile over the baseline the app draws now.
Prototype of the function for the app (SR-007, reach set by the band's width)."""
import numpy as np
from core import measure
def band_width(raw, spec, light_on_dark=True):
    b = measure.profile_background(raw, spec, light_on_dark=light_on_dark)
    if b["net"] is None or b["net"] <= 0 or b["rows"] is None or measure.ANCHOR_SHOULDER in (b["kinds"] or ()): return None
    sums, counts, first = measure.lane_profile(raw, tuple(spec["rect"]), spec.get("to_canvas"))
    a, z = b["rows"][0] - first, b["rows"][1] - first
    if z - a < 2 or np.any(counts[a:z + 1] <= 0): return None
    p = (1.0 if light_on_dark else -1.0) * sums[a:z + 1] / counts[a:z + 1]; s = measure._smoothed(p)
    up = s - np.interp(np.arange(len(s)), (0, len(s) - 1), (s[0], s[-1])); k = int(np.argmax(up)); half = up[k] / 2.0
    if half <= 0: return None
    def side(step):
        i = k
        while 0 <= i + step < len(up) and up[i + step] >= half: i += step
        j = i + step
        if not 0 <= j < len(up): return abs(i - k) + 0.5
        return abs(i - k) + (up[i] - half) / (up[i] - up[j])
    return side(-1) + side(1)
def row_width(widths):
    w = [v for v in widths if v]
    return float(np.median(w)) if w else None
