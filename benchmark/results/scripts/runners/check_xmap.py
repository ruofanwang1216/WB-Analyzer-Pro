"""Fit the editor display's x mapping (screen x = a + k * image x) from a screenshot of the
BandQuant 'Extract Band Data' editor before any box is drawn, by correlating column profiles."""
import sys
import numpy as np
from PIL import Image
shot, img, y0, y1 = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
o = np.array(Image.open(img)).astype(float)
W = o.shape[1]
g = np.asarray(Image.open(shot).convert("L")).astype(float)
cv = g[73:573, 438:1238]                      # editor canvas (800 x 500 at 438,73)
strip = cv[:, 80:720]
rows = np.where(np.abs(strip.mean(axis=1) - 255) > 1.5)[0]
d = strip[rows.min():rows.max() + 1].mean(axis=0)  # display column profile, 640 px
po = o[y0:y1].mean(axis=0)
best = None
for x0 in np.arange(-10, 40, 0.5):
    for wc in np.arange(W - 60, W + 20, 0.5):
        xs = x0 + (np.arange(640) + 0.5) * wc / 640
        if xs.min() < 0 or xs.max() > W - 1:
            continue
        p = np.interp(xs, np.arange(W), po)
        c = abs(np.corrcoef(p, d)[0, 1])
        if best is None or c > best[0]:
            best = (c, x0, wc)
c, x0, wc = best
print(f"best corr {c:.3f}: displayed strip = image x {x0:.1f} .. {x0 + wc:.1f} (assumed 0 .. {W}); "
      f"rows {rows.min()}..{rows.max()} of canvas")
