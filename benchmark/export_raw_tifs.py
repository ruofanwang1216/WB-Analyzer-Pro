"""Write the raw pixels of every .scn in a folder as 16-bit TIFFs (no stretch, no clipping).

    python export_raw_tifs.py SCN_FOLDER OUT_FOLDER     (run from the repository root)

Uses the same reader as WB Analyzer Pro's import, so the TIFF holds exactly the
pixels the app measures.  Writes pixels.csv with size, min, max and a pixel hash.
"""
import csv
import hashlib
import io
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path.cwd() / "vendor" / "wb_tiff_exporter"))
sys.path.insert(0, str(Path.cwd()))
from scn_parser import inspect_scn_file  # noqa: E402
from core.image_transform import image_array_to_raw_luminance  # noqa: E402

src, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
lines = []
for scn in sorted(src.glob("*.scn")):
    cand = inspect_scn_file(scn).candidates[0]
    with Image.open(io.BytesIO(cand.data)) as im:
        raw = image_array_to_raw_luminance(np.array(im))
    raw = np.ascontiguousarray(raw.astype(np.uint16))
    Image.fromarray(raw).save(out / (scn.stem + ".tif"))
    back = np.array(Image.open(out / (scn.stem + ".tif")))
    assert np.array_equal(back, raw), scn.name
    lines.append({"image": scn.stem + ".tif", "width": raw.shape[1], "height": raw.shape[0],
                  "min": int(raw.min()), "max": int(raw.max()),
                  "pixels_at_65535": int((raw == 65535).sum()),
                  "sha256_16": hashlib.sha256(raw.tobytes()).hexdigest()[:16]})
    print(lines[-1])
with (out / "pixels.csv").open("w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(lines[0]))
    w.writeheader()
    w.writerows(lines)
