# Does a changed exposure change the band numbers? The app against ImageJ

Formal run on **WB Analyzer Pro v1.1.0** (tag `v1.1.0`, commit `8f0a127`), ImageJ 1.54p,
2027-01-01. Every table below is byte for byte the table of the pre-run of Dec 30 2026
(commit `bba0d6b`), so the numbers of that pre-run stand. Made with `benchmark/exposure_adjust.py` (one command, about 15 minutes);
the figure with `benchmark/exposure_adjust_figure.py`.

## What was done

- **Blots:** the 10 made-up blots of `make_synthetic.py` (152 boxes, known amounts) and
  the 24 raw `.scn` samples (21 with boxes, 234 boxes; three hold no band row).
- **Display settings, per blot** (`settings.csv`): the window the scan was saved with in
  Image Lab (raw scans only; this is also the view the app opens it with); Auto Scale
  (0.1 % darkest / brightest); a window twice as wide; High lowered to 50 / 25 / 10 % of
  the way from the membrane (median pixel) to the brightest bands (99.9th percentile);
  Low raised to the membrane and to 5 % above it; Gamma 0.5 and 2.
- **The app**, through its window as in `--batch`: Detect Band at the view the blot opens
  with, then each setting put on with Image Transform and the same boxes measured again
  ("after"); and the blot opened anew, the setting put on first, Detect Band clicked then
  ("before").
- **ImageJ**, on the app's boxes, measured the three ways of `imagej_three_ways.ijm`:
  Brightness/Contrast window only; window then **Apply**; window then **Image > Type >
  8-bit**; Process > Math > Gamma.
- **Number compared:** each band divided by the strongest band of its band row (strongest
  in the app as opened: one reference band per row for every tool); boxes in which the
  app saw a band, rows with two or more: 163 ratios on the raw scans, 129 on the made-up
  blots. "Change" = ratio after / ratio before - 1.

## What each ImageJ route does to a 16-bit pixel (`imagej_routes_on_a_ramp.txt`)

Checked on a ramp 1,000 to 40,000 with the window 5,000 to 20,000, ImageJ 1.54p:

| Route | Pixels |
|---|---|
| B&C window, no Apply | unchanged |
| Saved as TIFF or PNG with the window set | unchanged |
| Enhance Contrast, Normalize off | unchanged |
| B&C window, then Apply | rewritten: window stretched to 0..65535, clipped outside |
| Window, then Image > Type > 8-bit (or RGB Color, or saved as JPEG) | rewritten: window to 0..255, clipped outside |
| Enhance Contrast, Normalize on | rewritten |
| Process > Math > Gamma | rewritten (ImageJ has no display-only gamma) |

So Apply does rewrite a 16-bit image in 1.54p (the user guide documents it for 8-bit and RGB).

## Findings

**The app.** No number moved: 234 + 152 boxes, 10 settings, both orders (4,914 + 2,888
lines): same boxes to the pixel, band intensity identical (largest difference 0).

**ImageJ, window only.** No number moved either: the display window by itself is safe in
ImageJ too.

**ImageJ, window then Apply or 8-bit** (Analyze > Gels, baseline from dip to dip; the
other two ways give the same picture, `summary.csv`). Raw scans, 163 ratios:

| Setting | median change % | 90th percentile % | moved by more than 10 % |
|---|---|---|---|
| window saved in Image Lab | 0.0 | 4.3 | 5.5 % (9 ratios, on 3 of 21 scans; largest +73 %) |
| Auto Scale | 0.0 | 4.0 | 1.2 % |
| window twice as wide (nothing clipped) | 0.0 | 0.0 | 0 % |
| High at 50 % | 7.4 | 40 | 43 % |
| High at 25 % | 17 | 91 | 66 % |
| High at 10 % | 42 | over 1,000 | 82 % |
| Low at the membrane | 2.4 | 12 | 15 % |
| Low 5 % above the membrane | 8.8 | 33 | 47 % |
| Gamma 0.5 / 2 (Process > Math) | 9.3 / 18 | 39 / 54 | 47 / 69 % |

8-bit gives the same numbers as Apply within a point; it adds a little of its own even
with nothing clipped (median 0.3 %, 2.5 % of ratios over 10 % at the wide window).

Made-up blots (truth known), median error of target / loading against lane 1: the app
0.39 % at every setting; ImageJ 0.50 % as opened, 0.50 % with the wide window, 0.73 % after
Auto Scale + Apply, 32 / 87 / 131 % with High at 50 / 25 / 10 %, 2.6 / 22 % with Low at
/ 5 % above the membrane (`made_up/truth_error.csv`).

## How to read it

- A linear window that clips nothing leaves the ratios alone in ImageJ, Apply or not.
  The numbers move when the window cuts into the bands (High below the strong bands:
  they are flattened, ratios are pulled towards 1) or into the membrane (Low above it:
  faint bands lose more than strong ones).
- With the windows these scans were really saved with, most ratios do not move; on 3 of
  21 scans some move by more than 10 % (strong bands above High).
- The settings "High at 50 / 25 / 10 %" and "Low 5 % above" are stress settings chosen
  here, not observed habits: they show the direction and size, not how often it happens.
- The claim this supports: in the app the display cannot reach the numbers by any route;
  in ImageJ it can by two ordinary routes (Apply, 8-bit conversion), and the result then
  depends on the window. It does not support "ImageJ numbers are wrong".
- Bio-Rad Image Lab was not run here (its guide says Image Transform does not change the data).
- Not tested: the app's "Export All TIFFs", which writes display-adjusted copies of
  `.scn` conversions for other programs; a copy measured again (in any tool) carries the
  window in its pixels.

Raw-scan tables hold box places and numbers, no pixels.
