# Benchmark: WB Analyzer Pro vs Fiji, WispLab and BandQuant (Dec 2026)

Scripts for the comparison asked for on Dec 5 2026. Nothing here is part of the app.

| Script | What it does |
|---|---|
| `make_synthetic.py OUT [N]` | 10 synthetic 16-bit blots with known band amounts (`truth.csv`); `N` noisy copies of each, moved 0–3 px, named `_r1.._rN` |
| `export_raw_tifs.py SCN_DIR OUT` | raw pixels of each `.scn` as 16-bit TIFF, read exactly as the app reads them (`pixels.csv` with hashes) |
| `boxes_for_fiji.py batch_bands.csv boxes.csv` | the app's boxes, for Fiji |
| `app_to_tool_csv.py` | app `batch_bands.csv` → `image,row,lane,value` |
| `score.py truth.csv tool.csv` | error against the truth (each band vs lane 1; target/loading vs lane 1) |
| `fluctuation.py tool.csv` | CV of target/loading ratios across the copies of each blot |
| `imagej_three_ways.ijm` | the ImageJ / Fiji macro of the benchmark. Numbers per box, three ways (Dec 24 2026): Gel Analyzer baseline closed at each peak's own dips, rolling ball 50 then the box (16-bit and 8-bit), box minus an equal box on empty membrane |
| `three_ways.py WORK --ij ij.jar [--scn FOLDER] [--set-e LIST.json --raw FOLDER]` | everything for that comparison with one command: makes the blots, runs the app and ImageJ on the same boxes, writes `results/imagej_three_ways/` |
| `score_known_bands.py VALUES.csv [...]` | error tables of any tool on the 424 bands of known amount of the 32 images measured by hand (`sets/hand_subset_bands.csv`); input `image,name,lane,value[,way]` |
| `iocbio_gel_ways.py WORK RESULTS --iocbio PYTHON` | the same bands measured with the measuring code of IOCBIO Gel 1.1.1 (lanes, zero line and limits put by rule, not by a person); writes `results/iocbio_gel/` |
| `imagelab_values.py EXPORTS --frames FRAMES.csv` | the Lane and Band tables exported by Bio-Rad Image Lab as values on the same bands (`way,image,name,lane,value`); pre-run of Dec 25 to 26 2026 in `results/imagelab/` |
| `exposure_adjust.py WORK --ij ij.jar [--scn FOLDER]` | does a changed exposure (display window) change the numbers: the app's Image Transform against ImageJ's Brightness/Contrast with and without Apply and 8-bit conversion (`exposure_adjust.ijm`); writes `results/exposure_adjust/`; figure: `exposure_adjust_figure.py` |
| `sets/README.md` | the sets (made-up blots, under_open, under_between, added bands, set E, raw scans), their truth and their tables |
| `OTHER_TOOLS.md` | how to install and run IOCBIO Gel, GelGenie and GelBox, and how their numbers come into the tables |

Every other tool's numbers go into the same `image,row,lane,value` table
(row = Target for the upper band row, Loading for the lower; lanes left to right).

## Making the benchmark again (after a release tag)

Work in a separate clone, never in the SSD dev folder (it stays on dev/combined-preview).

```bash
git checkout <the tag>                      # the app version the paper names
PY=<python that runs the app>               # needs the app's requirements; Java for ImageJ
curl -LO https://repo1.maven.org/maven2/net/imagej/ij/1.54p/ij-1.54p.jar
QT_QPA_PLATFORM=offscreen $PY benchmark/three_ways.py WORK --ij ij-1.54p.jar \
    --scn "<SSD>/05 Code/WB-analyzer/sample_images/scn" \
    --set-e "<where it is kept>/set_e_list.json" --raw "<SSD>/01 Lab Raw Data/Cells/Western results" \
    --out benchmark/results/imagej_three_ways
```

WORK must be a new, empty folder: a step that finds its files there is skipped.
On a machine without a screen put `xvfb-run -a` in front (ImageJ needs a display).
A Fiji installation serves as well: give its `jars/ij-1.5*.jar` to `--ij`.
About 5 minutes. The run stops if the ImageJ baseline of a weak band reaches the
strong band beside it, or if a set E blot is not the listed one. Write the tag and
the ImageJ version into `results/imagej_three_ways/README.md`. Nothing in WORK goes
into the repository (it holds TIFFs made from the raw scans).

Results to keep go in `benchmark/results/` on this branch.

The present comparison with ImageJ is `results/imagej_three_ways/` (Dec 24 2026).
The first macro (`fiji_measure.ijm`, Dec 5) was removed on Dec 24 2026: it ended
the baseline at the lowest points of a fixed window and so took a strong
neighbouring band in. Tables made with it are not to be used: the "Fiji
Gel-Analyzer style" lines of `results/summary_numbers.md`, `results/fiji/`,
`results/semi_synthetic/fiji_semi.csv` and the ImageJ columns of
`results/under_strong/`. `results/summary_numbers.md` (Dec 11) was also made with
the blank subtraction that the app no longer has.

The screenshots taken during the runs (835 PNG files, 123 MB) are not kept on
`main`; they are on branch `claude/project-thread-me53pf` under the same paths.
