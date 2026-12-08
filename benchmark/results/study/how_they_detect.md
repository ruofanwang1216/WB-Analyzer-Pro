# How WispLab and BandQuant find bands, compared with WB Analyzer Pro's Detect Band

Read-only study, 2026-12-06. Only synthetic images were sent to either site (S04 and S03, and a one-row crop of S04).
Screenshots and captions: `wisplab/captions.md`, `bandquant/captions.md`. Runners: `../scripts/study_*.py`.

Sources read:

- **WispLab**: the JS the site serves (`index-CdGosnZU.js`, lazy chunks `QuickApp-DF4WjRGx.js`, `results-DmGn36ZW.js`,
  `SingleStripApp-j7MBWo3A.js`, `pixels-HiAIv5cJ.js`, `RealWorkbench-TMXNooSO.js`) and the public source the page links
  to (github.com/Gaoyuan-0423/blot-workbench, MIT, commit `4ecdd69`, 2026-12-01). The served bundle matches the source:
  the same constants appear minified, e.g. `function Se(e,t){let n=Math.max(1,Math.ceil(e.height*.15)) …` is
  `localBackground`, `…Math.max(...r)>Math.min(...r)*1.6&&h.push("泳道间距不均…")` is the spacing notice,
  `n>=254/255*i&&s++` is the saturation count. File/line references below are to the source.
- **BandQuant**: the client JS (`umi.89ba812d.js` with the en-US strings, `p__GuestMode__index.2ae73c9b.async.js`,
  `448.a20cd56c.async.js` with the API wrappers) and the network calls of a Guest run.
- **WB Analyzer Pro**: `core/blot_auto_detect.py`, `core/lane_auto_detect.py`, `core/band_clarity.py`,
  `core/measure.py` in this clone.

---

## 1. WispLab Blot Workbench

WispLab has three separate detectors: Quick mode / Single-strip (same core), and the "real image" project workspace
(`#real`), which has a different one. Everything runs in the browser; no image is uploaded.

### 1a. Quick quantification (`?mode=quick`) — `src/quick/analysis.ts`

All of it is 1-D projections plus one threshold rule, `segments()` (line 58):

```ts
const profile = smooth(values, radius);            // box-car mean
const baseline = quantile(profile, 0.2);
const noise = quantile(|diff(profile)|, 0.5);
const threshold = baseline + Math.max(2, (peak - baseline) * 0.1, noise * 4);
```
Runs above the threshold are spans; spans closer than `radius` are merged; spans narrower than `minWidth` dropped.
Profiles are scaled to 0–255 first (`*= 255 / max`), so the "2" floor is in 8-bit units for 16-bit images too.

1. **Signal and polarity.** `signal(v) = polarity === "dark" ? max - v : v` (line 38). Polarity is **user-chosen**
   (Image type select, default "Light background · Dark bands"); Quick mode does not guess. `max` is 255 or 65535.
2. **Rows** — `detectRows` (line 99): mean signal of every image row → `segments(radius = min(3, ⌊H/160⌋), minWidth 2)`.
   1 to 16 spans → rows cut halfway between spans, each row spans the full image width. 0 or >16 → one row, warning
   "Protein rows could not be reliably separated". More than one row → the notice "Rows were detected from horizontal
   signals. Check that each row contains one protein".
3. **Bands in a row** — `detectBands` (line 175), on the row sub-image (`analyze()`, `QuickApp.tsx:86`):
   - Row projection again; must give **exactly one** span (else "multiple rows" failure) that does not touch the top or
     bottom edge (else failure "band or border touches the edge").
   - Column projection = mean signal over that span's rows → `segments(radius = min(3, ⌊W/500⌋),
     minWidth = max(2, ⌊W/250⌋))`. **Each span is one lane; the lane count is the number of spans** (1–32). A span
     touching the left/right edge → failure.
   - **Box**: one common width for all lanes = widest span + 2 px, centred on each span; height = the row span ± 15 %
     (`padY = ceil(0.15·h)`). Any box out of the image or overlapping a neighbour → failure "spacing or widths differ
     too much; specify the lane count".
   - Spacing check: centre-to-centre gaps; if `max gap > 1.6 × min gap` → notice "Uneven lane spacing; a weak band or
     empty lane may be missed".
4. **Background box** — `localBackground` (line 157): same width as the band box, **one** box only, above the band if
   there is room for a full-height box (or above has more room), otherwise below; separated by a gap of
   `ceil(0.15·h)`; its height = the band box height (less if no room). Too small (<2 rows or <10 % of the band area)
   → no background → no net value.
5. **Measurement** — `measureBands` (line 310):
   `net = Σ signal(band box) − mean(signal in background box) × band area` (mean, not median). Refuses (value "—",
   with a warning) when: boxes overlap; background missing, overlapping a band, <10 % of the band area; **background
   SD > 20/255 of full scale** ("background varies a lot, may contain bands, text or borders"); net ≤ 0. Saturation:
   pixels at ≥ 254/255 of full scale; > 1 % of the box → warning (value still given).
6. **"Resample with this count"** — `resample(manual=true)` (`QuickApp.tsx:592`) calls `detectBands(…, count)`:
   the row is still found the same way, but the lanes are **equal-width slices of the whole image width**
   (`laneWidth = ⌊W/n⌋`, centred at `(i+0.5)·W/n`) with the notice "Lanes were assigned at equal widths across the
   whole image". It does not look for the bands at all. The ↺ button re-runs automatic detection.
7. **Sampling notices** = the union of row notices, band notices, per-lane measurement warnings (prefixed "Lane k:"),
   reference-image notices, and "reference and target lane counts differ" (no normalized value then).
8. **16-bit**: TIFF decoded to the original 8/16-bit integers (RGB → (R+G+B)/3); PNG/JPEG as browser 8-bit
   (0.299R+0.587G+0.114B). The preview is a separate 8-bit image; measurement always uses the original array.
9. **Reference**: another row of the same image or a separate image; lanes paired left-to-right;
   `target net / reference net`, then ÷ control lane. No replicates, no statistics in this mode. CSV per row, flagged
   `UNREVIEWED_PIXEL_ESTIMATE`.

On our images: S04 → 2 rows × 6, values exactly the truth ratios (1, 1.1, 0.9, 2, 2.2, 1.8)
(`wisplab/06_quick_S04_chart_table.png`). S03 row 1 → **7 lanes, the 8th (5 % of lane 1) missed**, and no notice says so
(`wisplab/03_quick_S03_boxes_crop.png`, `04_quick_S03_notices_open.png`): its column peak is under the
`baseline + 10 % of (peak − baseline)` threshold. Its faint lanes also read high: lane 7 1.37 M vs truth 1.10 M (+24 %),
lane 6 1.99 M vs 1.65 M (+21 %) (benchmark table `tables/wisplab_syn.csv`); WB Analyzer Pro: 1.03 M (−7 %), 1.55 M (−6 %).

### 1b. Single-strip analysis (`?mode=single`) — `src/single/model.ts`, `preparation.ts`

Not a profile/peak method: `recognizeSingle` calls the **same `detectBands`**, with two differences:

- **Polarity is guessed** (`inferPolarity`, line 7): median of the image's border pixels; ≥ half of full scale →
  dark bands, else light bands. User can override (auto / dark / light).
- **No row splitting**: a two-row image is refused ("Multiple band rows detected. Crop to one strip before importing",
  `wisplab/08_single_S04_tworows.png`). The user fixes geometry instead: **Straighten strip** (overall tilt: two clicks
  on the band line; curved strip: 3–8 clicks, piecewise-linear column shift), **Select one row** (drag a crop),
  display brightness/contrast (display only). Measurement maps every **source pixel centre** through
  rotate → column shift → crop and counts it once if it falls in the box, so no interpolated pixels are measured
  (`measurePreparedBands`). Up to 6 exposures can be kept side by side; results belong to the selected one.

### 1c. Real-image project workspace (`#real`) — `src/real/pixels.ts` `proposeRegions` (line 709)

A different, stronger detector, used for multi-image projects:

1. Baseline = 80th percentile of all pixels (dark bands) / 20th (light), from a 256-bin histogram;
   `contrast = max(0, baseline − v)`.
2. Column profile (mean contrast per column), box-car smoothed (radius W/150), normalized to its peak;
   **Otsu threshold** on a 64-bin histogram, clamped to 0.08–0.6; close gaps narrower than W/60; runs ≥ W/80 wide.
3. **The lane count is given by the user** (lane description "NC, siRNA, marker"). The **leftmost N runs** are taken;
   extra runs on the right → `EXTRA_LANES_IGNORED` (a marker is never shifted in). Valley between two lanes
   > 35 % of the peak → `LOW_LANE_SEPARATION`. Too few runs → raise the threshold from 22 % to 82 % of the peak until
   N appear, else "overlapping or weak bands need manual ROIs".
4. **Per-lane row profile** (so smiling runs are handled): the band is the run around the lane's own peak above 35 % of
   it; a second run ≥ 80 % as strong → refuse ("multiple comparable band rows are ambiguous").
5. Lane edges walked outwards at 22 % of the global peak, clamped at the midpoint to the neighbour → per-lane widths.
6. **Background**: a strip 2 px away, height `clamp(band height, 2, 12)`, above and below; the one with the
   **lower mean contrast** is used. `net = area × mean(bg) − Σ band` (dark bands).
7. Optional rolling ball, a port of ImageJ's `BackgroundSubtracter` (radius 10–200, shrink factor and arc trim as
   ImageJ; parity-tested against ImageJ). Optional vision-LLM candidates (BYOK; returns normalized `{lane,x,y,w,h}`
   boxes, strictly validated, merged, always flagged for review; only a downscaled preview is sent).
8. Statistics: shared-NC or explicit N/T pairs; n = complete independent units, never images; plot = mean ± SD with
   points; **opt-in** two-sided **paired t-test** on target/reference ratios (not on the normalized folds), with df,
   unadjusted P, mean difference and 95 % CI (`statistics.ts:pairedTTest`). Every result stays "DRAFT" until reviewed.
   (`wisplab/13_real_regions_review.png`, `14_real_stats.png`.)

---

## 2. BandQuant (tiaodaibao.com)

### 2a. AI Auto Box — what is sent and returned

`POST /api/v2/strip-detections`, multipart (`448.a20cd56c.async.js`, module 33874):

```js
k = (v,n,c) => { var i = new FormData; i.append("image", v, n); i.append("options", JSON.stringify(c)); return i }
E = (v,n) => ({expectedCount: v, roi: n, polarity: "auto", backgroundCorrection: "off", sensitivity: "normal"})
```
`image` = the uncropped source ("guest-strip-source"), `roi` = the crop as a polygon in original pixels.

Response for S04 target row (`bandquant/network_ai_auto_box_S04inv.json`):

```json
{"algorithmVersion": "legacy-projection-2.4.0", "expectedCount": 6, "detectedCount": 3,
 "detections": [{"id": "detection-1", "source": "detected", "confidence": 1,
                 "roiBox": {"x": 28, "y": 0, "width": 198, "height": 14}, "originalPolygon": [...]}, ...],
 "warnings": [{"code": "COUNT_MISMATCH", "message": "Expected 6 bands but detected 3."}], "processingMs": 3568}
```

- **Not a neural network**: the server names its algorithm `legacy-projection-2.4.0` — a projection method like
  WispLab's. "AI" is the label only. `confidence` per box (1, 0.86, 0.73); `source` is "detected" (the logged-in page
  also knows "interpolated": "Detected {detected} bands and generated {count} bands after interpolation").
- Boxes are axis-aligned `roiBox` in crop pixels **all of one width** (198 here) plus the polygon in original pixels.
- The expected count is a hint only: on S04 it returned 3 boxes, each spanning **two** lanes and sitting on the
  top 14 px of the 68 px crop, above the bands (`bandquant/05_ai_auto_box_S04inv.png`). Raw and inverted S04 gave the
  identical answer (polarity "auto"). The client shows only "real detections"; Extract is refused unless
  `boxes == Sample Count` (`errBoxCount`).

### 2b. Manual boxes and their replication (`p__GuestMode__index`)

- Draw the first box (≥ 5 px) on the leftmost band; the tool immediately creates **Sample Count copies** to its right:
  `left + f·(width + gap)` with `gap` from the **"Adjust Spacing" slider (1–100 px)**; the slider moves all copies
  evenly (`bandquant/06_manual_boxes_adjust_spacing.png`).
- Editing keeps boxes **uniform** (`reconcileUniformRectModification`): resizing one resizes all (min 5 px; width
  capped at 0.9 × the smallest centre spacing, then binary-searched until none overlap → "size-limited"); a move that
  leaves the image or overlaps another box is undone ("move-rejected"). "Select All & Move" shifts the row.

### 2c. Measurement

On Extract: `POST /api/invert-colors` (an ImageJ call on the 8-bit canvas), then `POST /api/measure-rectangles`
`{imageData: <PNG data URL>, rectangles: [{x,y,width,height}, …]}` → `{IntDen, Area, Mean, Min, Max}` per box
(`bandquant/network_manual_boxes_S04inv.json`). The cropped strip first goes to `POST /api/subtract-background`,
which answers **403 "no token provided" for guests**, so Guest IntDen is a plain box sum with the membrane in it
(S04: box Min 5–6 on 8-bit, ratios 1.00/1.08/0.92/1.80/1.96/1.63 vs truth 1/1.1/0.9/2/2.2/1.8). All measuring is on an
8-bit canvas, so 16-bit depth is lost. (Same finding as `../bandquant/background_check.md`.)

### 2d. Logged-in pages, from the client code (not tried)

Strings and endpoints in `umi.89ba812d.js` / `448.*.js`:
- Process dialog: **rolling-ball background** ("Background Subtraction (Smaller Radius = Stronger Denoising)"),
  Invert Colors, **AI Auto Detect** with interpolation, `straighten-image`, `convert-to-grayscale`,
  `auto-detect-strips`. A **polarity confirmation dialog** when "the background direction is unclear"; dark-on-light
  strips are inverted so brighter = stronger, and results carry an "Inverted" badge.
- Experiment database: folders, experiments, rename/move, recent, monthly statistics page.
- Samples table: sample group + condition; same group + condition = biological replicates; control mapping per group.
- **Reference assignment** per target protein (changes recalculate without reprocessing bands); tabs
  Signal / Normalized (ref gene) / Normalized (ref gene & ctrl).
- **Total-protein alignment**: suggested loading volume = baseline reference signal × volume / sample's reference
  signal.
- **Grouped statistics**: mean ± SD, replicates, two-sided **Welch t-test** (≥ 2 replicates per group); chart settings
  (y range, ticks, colours, optional log2 display that does not change data).
- **"Compare quantification methods"**: rectangle ROI vs **lane-profile** peak area with baseline, smoothed signal,
  draggable integration range, % difference — "for comparison only".

---

## 3. WB Analyzer Pro's Detect Band — differences

| | WispLab Quick / Single | WispLab #real | BandQuant | WB Analyzer Pro |
|---|---|---|---|---|
| Polarity | user (Quick); border median (Single) | user | server "auto"; logged-in asks when unclear | residual after a plane fit, 99.5th vs 0.5th percentile (`lane_auto_detect.infer_light_on_dark`) |
| Background before finding | none (raw projection) | 80th-percentile level | none | robust **plane fit** on the darker half, iterated; signal = residual − median − 2·MAD-noise, scaled (`_signal_and_grain`) |
| Rows | projection spans, 1–16, cut at midpoints | user crops | user crops one strip | peaks of the brighter-half-of-columns profile (`find_band_rows`), strong rows ≥ 30 % of the strongest, ≤ 4, not touching the border (`blot_auto_detect._strong_rows`) |
| Lane count | = number of column spans | given by user | given by user (hint to server) | **estimated**: peaks with prominence ≥ 30 % of their height, near peaks merged, max over rows; equal groups in one row split into separate rows (`_row_groups`); first/last lane empty in every row → retry with one fewer (`_edge_lane_empty`) |
| Lane placement | span centres | leftmost N Otsu runs | server boxes or equal-spaced copies | **matched filter + dynamic programme**: exactly N centres, near-equal spacing, empty lanes allowed (`_fit_lane_centres`, `_dp_place`); per-row sideways shift for re-laid strips |
| Box size | one width = widest span + 2; height row ± 15 % | per-lane width and height | one width (server); user-set | one width per row: widest band foot-to-foot (12 % of peak) or half-max width + margin, capped by the room between bands; per-lane vertical offset (smile) |
| Background | one box above (or below), same size, **mean** | lower of two 2-px-away strips, mean | none for guests | thin strips **touching** the box above and below (2–4 px), **median**; both agree → pooled; differ → cleaner side, or the slope midpoint when outer strips prove a slope (`local_background`) |
| Bad background | refuse if SD > 20/255 FS | warning flags | — | "box cuts its band" check (`box_cuts_band`), source of background reported per box |
| Is there a band? | net > 0 | lane peak ≥ 10 % of global | — | contrast ≥ 2 noise levels, or significance ≥ 8 and ≥ 25 % of the strongest (`band_clarity.boxes_seen`); rows with no band dropped; < 50 % seen → decline "noise"; one box on a guess → decline "single_spot" |
| Saturation | ≥ 254/255 FS, > 1 % of box | pixel at endpoint | — | pixels at the dtype maximum (65 535 / 255) or 0 for dark bands (`saturated_pixel_count`) |
| Robustness | — | — | — | net re-measured for 26 nearby boxes (±2 px moves × ±1 px sizes) → min–max range (`robustness_boxes`, `_net_volume_range`) |
| Bit depth | 8/16-bit original | 8/16-bit original | 8-bit canvas | native dtype |
| Fixed count | equal slices of the image width | — | equal copies + spacing slider | the same DP fit with N forced, still band-seeking |

What this means in practice:

- **Faint lanes.** WispLab's 10 %-of-range threshold drops a 5 % band and says nothing (S03 lane 8); our cube-root
  lifted profile + DP keeps all 8. Its "resample with this count" then gives equal slices of the whole width, which only
  fits when the blot fills the image. Our fixed-count path still looks for the bands.
- **Background.** WispLab's one box above, mean, one band-height away, overestimates faint lanes on S03 (+21–24 %);
  BandQuant Guest subtracts nothing. Ours uses touching strips, median, both sides, with a cut-band check.
- **Refusal vs answer.** WispLab refuses (value "—") on anything doubtful (edge contact, overlap, noisy background).
  We give values plus flags. Both are defensible; theirs is clearer to the user about *why*.
- **BandQuant "AI"** is a projection detector (`legacy-projection-2.4.0`); on S04 it found 3 of 6 lanes, two lanes per
  box, above the bands. Not a model to learn detection from.

---

## 4. Ideas worth borrowing

Interface

1. **Image and results side by side, live** (WispLab Quick: `wisplab/02_quick_S04_result.png`). Every box edit
   recalculates the chart and table at once; no "Measure" step.
2. **Plain-language notice drawer with a count** ("1 sampling notices", expandable, one line per issue, prefixed
   "Lane k:") (`wisplab/04_quick_S03_notices_open.png`). We could show our flags (cut band, background from one side,
   saturation, robustness range wide) the same way. Add a notice they lack: "a weak band may be unboxed at the right".
3. **Precise box editing**: lane + band/background selectors and X/Y/W/H fields, arrow keys = 1 px
   (`wisplab/05_quick_S04_adjust_panel.png`); in the project and #real editors Shift+arrow = 10 px
   (`t.shiftKey?10:1` in `index-*.js` and `RealWorkbench-*.js`).
4. **Background boxes drawn** (dashed, other colour) and a "Show sampling regions" toggle
   (`wisplab/03_quick_S04_boxes_crop.png`). Drawing our thin strips would make the background choice visible.
5. **Straighten tool by clicking points** on the band line (2 for tilt, 3–8 for a curve) and "Select one row"
   (`wisplab/09_single_S04_row1crop_tools_open.png`).
6. **Review state per image** ("Review needed · r3", "I reviewed this image", review note), DRAFT stamp on charts until
   reviewed, all warnings printed under the chart (`wisplab/13_real_regions_review.png`, `14_real_stats.png`).
7. **Export checks list** before exporting a figure, composed figure (annotated original + chart + method footer),
   source-data HTML, ZIP with originals (`wisplab/15_real_figure_export.png`).
8. **"Show Strips" on the chart** (the band crops under the bars) and an HD chart download (`bandquant/07_result_intden_chart.png`).
9. **Polarity confirmation only when unclear**, with an "Inverted" badge on results (BandQuant logged-in strings).
10. **Lane description in one line** ("NC, siRNA, marker" → labels, marker excluded from n) (WispLab #real).

Method

1. **Leftmost N + report extras** (`EXTRA_LANES_IGNORED`): when the user gives N and more lanes are seen, say so
   instead of choosing silently; a ladder on the right is then never counted.
2. **Refuse ambiguous lanes**: two comparable band rows in one lane (≥ 80 % as strong) → ask for a manual box.
3. **Lane-profile comparison** (BandQuant): show the lane profile with baseline and the integration range next to the
   box value, as a check, not a replacement.
4. **Rolling ball identical to ImageJ** as an option, with a parity test against Fiji (WispLab `rolling-ball.ts`).
5. **Paired-test design rules** (WispLab): n = complete independent units; extra exposures are not replicates; test on
   target/reference ratios, not on folds normalized to each pair's own control; tests off by default.
6. **Source-pixel-centre mapping after straightening** so rotated/warped previews never feed interpolated pixels into
   numbers.
