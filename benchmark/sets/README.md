# The benchmark sets

Every set is made again by `python benchmark/three_ways.py` (see `../README.md`);
no image is kept in the repository.

| Set | What it is | Made by | Truth | Table written |
|---|---|---|---|---|
| made-up blots | 10 blots with known amounts and 4 noisy, moved copies of each (760 bands) | `make_synthetic.py` | `truth.csv` beside the images | `syn.csv` |
| under_open | a weak band 10, 12 or 15 px under a strong one, nothing below it (30 blots, 240 weak bands) | `make_under_strong.py` (names without `_b`) | `truth.csv` | `under_open.csv` (and `under.csv`) |
| under_between | the same with a third band the same distance below the weak one (30 blots, 240 weak bands) | `make_under_strong.py` (names with `_b`) | `truth.csv` | `under_between.csv` (and `under.csv`) |
| added | rows of eight bands of known amount on bare membrane of the 24 sample scans (432 bands on 21 scans) | `three_ways.py --scn` | columns `true`, `step` of the table | `added.csv` |
| set E | the same on 10 real blots chosen on Dec 11 2026 to span the noise of Skye's blots (about 8 times from the quietest to the noisiest), up to 16 rows per blot (1,152 bands) | `three_ways.py --set-e LIST.json --raw FOLDER` | columns `true`, `step` | `set_e.csv` |
| raw scans | the 24 sample scans, no truth | `three_ways.py --scn` | none | `real.csv` |

In the two "under" sets and in the two sets with added bands the boxes lie on the
known places of the bands and are the same for every way of measuring. On the
made-up blots and the raw scans the boxes are those of Detect Band.

## The images measured by hand

`hand_subset.csv`: the 32 images (424 bands with a known amount) on which the
tools that are worked by hand are run (a person in Fiji, Image Lab, IOCBIO Gel,
GelGenie, GelBox; see `../OTHER_TOOLS.md`). Set on Dec 24 2026, before anyone
measured.

`hand_subset_bands.csv`: the 424 bands of these images, one line each: the box
(`x`, `y`, `w`, `h`, pixels from the top-left corner), the true amount (`true`, the
sum of pixel values the band adds) and, where it applies, the distance to the strong
band or the step of the dilution. The boxes of the made-up blots are those of
Detect Band (app code of the pre-run of Dec 24 2026); the others lie on the known
places. `../score_known_bands.py` scores any tool's values against it. It is made
again from the tables of `three_ways.py` whenever those are made again.

## Set E

The 10 blots are unpublished scans of Skye's and their file names tell what was
studied, so neither the images nor their names are in this repository.

- `set_e_ids.csv`: for E1 to E10 the size, the pixel noise of the bare membrane,
  the share of bare membrane and the first 16 characters of the SHA-256 of the raw
  pixels (as `export_raw_tifs.py` writes it). `three_ways.py` stops when a blot's
  pixels are not those of this list.
- The list with the file names (`set_e_list.json`: `[{"id": "E1", "path":
  "<experiment folder>/<file>.scn"}, ...]`) is kept with Skye's data, outside the
  repository. `--raw` is the folder the paths start from (the "Western results"
  folder of the raw data).

The rule by which the 10 were picked (Dec 11 2026): chemiluminescence scans with
more than 70% of the image free of bands, each from a different experiment, spread
evenly over the noise levels of all 250 usable scans; nine are 348 x 260 pixels
and one 696 x 520.
