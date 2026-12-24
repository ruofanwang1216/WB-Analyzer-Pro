# Benchmark: WB Analyzer Pro vs Fiji, WispLab and BandQuant (Dec 2026)

Scripts for the comparison asked for on Dec 5 2026. Nothing here is part of the app.

| Script | What it does |
|---|---|
| `make_synthetic.py OUT [N]` | 10 synthetic 16-bit blots with known band amounts (`truth.csv`); `N` noisy copies of each, moved 0–3 px, named `_r1.._rN` |
| `export_raw_tifs.py SCN_DIR OUT` | raw pixels of each `.scn` as 16-bit TIFF, read exactly as the app reads them (`pixels.csv` with hashes) |
| `boxes_for_fiji.py batch_bands.csv boxes.csv` | the app's boxes, for Fiji |
| `fiji_measure.ijm` | Fiji numbers per box: RawIntDen, Gel-Analyzer-style area with straight baseline, rolling-ball (50) IntDen |
| `app_to_tool_csv.py` | app `batch_bands.csv` → `image,row,lane,value` |
| `score.py truth.csv tool.csv` | error against the truth (each band vs lane 1; target/loading vs lane 1) |
| `fluctuation.py tool.csv` | CV of target/loading ratios across the copies of each blot |
| `imagej_three_ways.ijm` | ImageJ numbers per box, three ways (Dec 24 2026): Gel Analyzer baseline closed at each peak's own dips, rolling ball 50 then the box (16-bit and 8-bit), box minus an equal box on empty membrane |
| `three_ways.py WORK --ij ij.jar [--scn FOLDER]` | everything for that comparison with one command: makes the blots, runs the app and ImageJ on the same boxes, writes `results/imagej_three_ways/` |

Every other tool's numbers go into the same `image,row,lane,value` table
(row = Target for the upper band row, Loading for the lower; lanes left to right).

## Steps on the Mac

Work in a separate folder, never in the SSD dev folder (it stays on dev/combined-preview).

```bash
B="/Volumes/Skye SSD/文件整理/02 Research/05 Code/WB-benchmark"
git clone https://github.com/ruofanwang1216/WB-Analyzer-Pro "$B/repo"
cd "$B/repo" && git checkout claude/project-thread-me53pf
PY=<python that runs the dev app>            # needs PySide6, numpy, scipy, Pillow
$PY benchmark/export_raw_tifs.py "/Volumes/Skye SSD/文件整理/02 Research/05 Code/WB-analyzer/sample_images/scn" "$B/raw_tif"
$PY benchmark/make_synthetic.py "$B/synthetic" 4
$PY main.py --batch --out "$B/app_scn" ".../sample_images/scn"      # app on .scn
$PY main.py --batch --out "$B/app_tif" "$B/raw_tif"                 # app on the raw TIFFs (must equal .scn)
$PY main.py --batch --out "$B/app_syn" "$B/synthetic"
$PY benchmark/boxes_for_fiji.py "$B/app_tif/batch_bands.csv" "$B/boxes_real.csv"
$PY benchmark/boxes_for_fiji.py "$B/app_syn/batch_bands.csv" "$B/boxes_syn.csv"
Fiji.app/Contents/MacOS/ImageJ-macosx --headless -batch benchmark/fiji_measure.ijm "$B/boxes_real.csv|$B/raw_tif|$B/fiji_real.csv"
Fiji.app/Contents/MacOS/ImageJ-macosx --headless -batch benchmark/fiji_measure.ijm "$B/boxes_syn.csv|$B/synthetic|$B/fiji_syn.csv"
```

Results to keep go in `benchmark/results/` on this branch.

The present comparison with ImageJ is `results/imagej_three_ways/` (Dec 24 2026).
`fiji_measure.ijm` and the "Fiji Gel-Analyzer style" lines of
`results/summary_numbers.md` are the first attempt: that macro ended the baseline at
the lowest points of a fixed window and so took a strong neighbouring band in.

The screenshots taken during the runs (835 PNG files, 123 MB) are not kept on
`main`; they are on branch `claude/project-thread-me53pf` under the same paths.
