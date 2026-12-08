"""Inverted copies (65535 - pixel) of 16-bit TIFFs, same file names.
    python make_inverted.py OUT_DIR file1.tif ..."""
import sys
from pathlib import Path
import numpy as np
from PIL import Image
out = Path(sys.argv[1]); out.mkdir(exist_ok=True)
for f in sys.argv[2:]:
    a = np.array(Image.open(f))
    assert a.dtype == np.uint16, (f, a.dtype)
    inv = (65535 - a.astype(np.int32)).astype(np.uint16)
    Image.fromarray(inv).save(out / Path(f).name)
    b = np.array(Image.open(out / Path(f).name))
    assert b.dtype == np.uint16 and (b.astype(np.int32) + a == 65535).all()
    print(Path(f).name, a.min(), a.max(), "->", b.min(), b.max())
