# IOCBIO Gel, GelGenie and GelBox: how to install and run them

Looked up on Dec 24 2026 for SR-005 (the published open tools a reviewer will ask
about). None of the three has been run on the benchmark yet. All three are worked
by hand in a window: a person places lanes, boxes or accepts found bands. They
cannot be driven by `three_ways.py`; what they give is typed or exported into the
table every other tool uses (`image,row,lane,value`) and scored with `score.py`.

All three work on the computer itself; no image is sent to a server.

## At a glance

| | IOCBIO Gel | GelGenie | GelBox |
|---|---|---|---|
| Paper | BMC Biology 2023, doi 10.1186/s12915-023-01734-8 | Nature Communications 2025, doi 10.1038/s41467-025-59189-0 | "GelBox: open-source software to improve rigor and reproducibility when analyzing gels and immunoblots", 2024, PMID 38496514 |
| Version found | 1.1.1 (Oct 16 2025) | QuPath extension for QuPath 0.6.x | build of Mar 27 2024 |
| Licence | GPL-3 | see its repository | see its repository |
| Runs on Skye's Mac (Apple silicon) | yes, by its install script (Python 3.10 to 3.12) | yes (QuPath) | only inside MATLAB; the stand-alone installer is for Windows |
| Made for Western blots | yes | no: trained on DNA/RNA gels, protein gels were not in the training set | gels and immunoblots |
| Who places the lanes or boxes | the person | a neural network finds the bands, the person corrects | the person (boxes of one size) |
| Background | none, Flat, Ball or Ellipsoid (rolling ball) on the whole image, then a zero line per lane that the person moves | none, Global (a patch), Local (ring round each band) or Rolling Ball | spline, straight line or rolling ball under the lane profile of the box |
| The number | area between lane profile and zero line within the limits the person sets | sum of the pixels in the band's mask, less the background | area of a Gaussian fitted to the profile (one or more bands per box) |
| Export | Excel (sheets "Measurement (raw)", "Measurements (normalized)") | CSV ("Export Data") | Excel (sheet "Summary", `band_area_1` ...) |

## IOCBIO Gel

- Pages: https://iocbio.gitlab.io/gel (install: `/install/`, use: `/users/`),
  code https://gitlab.com/iocbio/gel, PyPI `iocbio.gel`.
- macOS or Linux, in the folder that is to hold it (it cannot be moved later):

  ```bash
  curl https://gitlab.com/iocbio/gel/-/raw/main/install.sh | bash     # read the script first
  iocbio-gel/bin/iocbio-gel                                            # start
  ```

  The script makes a Python environment named `iocbio-gel`. Python 3.10 to 3.12;
  another one is chosen with `PYTHON=python3.11 ./install.sh`.
- Windows: the ZIP from https://gitlab.com/iocbio/gel/-/releases, unpack, run `gel.bat`.
- Tried in the cloud (Linux, Dec 24 2026): `pip install iocbio.gel` did not finish.
  With Python 3.13 scikit-image 0.24 has to be built and fails; with 3.12 the
  package `zeroc-ice` (needed for its OMERO image server link) has no ready wheel
  for Linux and its build fails. Its pages say macOS and Windows get ready wheels.
  So it was not started here; the steps below are from its user guide and its code.
- First start: Settings > image source "Local files", database "SQLite".
- One blot: switch to editing mode (button upper right) > Types (add e.g. "Target",
  "Loading") > Projects > Gels "+ New" > add the lanes of the gel > "Add new image"
  (a 16-bit TIFF) > double-click the image > tab Background > tab Lanes ("Add new
  lane", place each) > move the zero-line handles on each lane profile > tab
  Measurements ("Add new measurement", pick the type, click the lanes, set the
  limits round the band) > "Export" (lower left).
- What its code does (1.1.1): the raw pixels are read (no display stretch); the
  background is taken off the whole image first: "none" is what a new image has,
  "flat" subtracts the 1st percentile of the image, "ball"/"ellipsoid" is
  scikit-image's rolling ball (its guide advises a radius of 500 or more); the
  lane profile is the sum across the lane; the zero line starts as a flat line at
  the 0.1th percentile of the lane's profile and stays there until the person
  moves it; the value is the area above it between the two limits.
- For the benchmark: say in the protocol which background was chosen and that the
  zero line was set by eye at the two dips of each band (its counterpart of the
  hand baseline in ImageJ), and record the time per blot.

## GelGenie

- Code and guides: https://github.com/mattaq31/GelGenie (QuPath extension:
  `qupath-gelgenie/README.md`; Python: `python-gelgenie/README.md`). Models:
  https://huggingface.co/datasets/mattaq/GelGenie-Model-Zoo.
- Install: QuPath 0.6.x from https://qupath.github.io (there is a build for Apple
  silicon); download only the `.jar` from the GelGenie releases page; drag it onto
  the QuPath window; then Extensions > "Activate GelGenie". (For
  QuPath 0.5.0/0.5.1 its page names GelGenie 1.0.5.1.)
- First use needs the internet twice: the model (download icon; "Universal Model")
  and the PyTorch engine ("Manage DJL engines" of QuPath's DJL extension >
  "Check/Download"). After that it works offline.
- One blot: drag the 16-bit TIFF into QuPath > tick "Light bands on dark
  background" (a raw chemiluminescence scan) > "Identify Bands" > correct the
  bands with the brush if needed > "Auto-Label" (lanes and band numbers) > tab
  Band Measurement > tick the background method(s) > "Visualize Data Table &
  Chart" > "Export Data" (CSV).
- Many blots: tab Workflow > "Create script" turns the steps into a QuPath script
  (`ModelRunner.runFullImageInferenceAndAddAnnotations`, `BandSorter.LabelBands`,
  `TableController.computeAndExportBandData`); "Run for Project" runs it on every
  image of a QuPath project. This is the one tool of the three that can be run on
  the whole set without a person, once the script exists.
- Python: no package on PyPI (`pip download gelgenie` finds nothing, checked
  Dec 24 2026); it is installed from a clone (`pip install -e .` in
  `python-gelgenie` after PyTorch and its `requirements.txt`). Command `quick_seg`
  segments a folder of images with a downloaded model. Not needed if QuPath is used.
- For the benchmark: two questions, kept apart. Does it find the bands (count
  found, missed, extra against the known bands or against Detect Band)? And the
  volumes of the bands it did find, under each of its background choices. Its
  paper says protein gels were not in the training set, so a weak result on blots
  is a fair finding and is to be worded as "not built for this".

## GelBox

- Pages: https://campbell-muscle-lab.github.io/GelBox, code
  https://github.com/Campbell-Muscle-Lab/GelBox.
- Windows, no MATLAB needed: download `bin/median_filtering_27Mar24` from the
  repository, unzip, run `GelBoxInstaller.exe`; it downloads the MATLAB Runtime
  itself (large) and asks to accept its licence.
- Mac: there is no stand-alone build. Inside MATLAB: double-click
  `app/median_filtering_27Mar24/GelBox.mlappinstall`, Install, then Apps > My
  Apps > GelBox. Its pages do not name the MATLAB release or the toolboxes it
  needs (an image and a curve-fitting or optimisation toolbox are likely; not
  checked). So: a Windows PC, or a Mac with a MATLAB licence.
- One blot: File > Load Image (TIFF, PNG, ...; its pages do not say whether 16 bits
  are kept: check with the first image, a made-up blot whose amounts are known) >
  invert/rotate/crop, "Accept Changes" > "New Box" on the first band (every later
  box has the same size) > "Number of Bands" > background: "CSS" (smoothing
  spline, the default), "LIN" (straight line between the ends of the profile) or
  "RB" (rolling ball) > optional median filter (size 3) > save as `.gbx` > export
  to Excel.
- For the benchmark: boxes of one size only, so the app's own boxes cannot be
  given to it; a person draws them. Record the background choice and the number of
  bands per box.

## Which images, and how the numbers come back

The images are 16-bit TIFFs that `three_ways.py` leaves in its WORK folder:
`syn/` (made-up blots), `under/`, `set_e/`, `added/` and `raw_tif/` (the 24 scans).
A subset is enough for tools worked by hand. It was set on Dec 24 2026 and is
not changed once anyone has measured: the 32 images of `sets/hand_subset.csv`,
that is the 10 made-up blots without their copies, the 12 "under" blots without
their copies (6 under_open, 6 under_between) and the first row of each set E blot
(`E01_p00` ... `E10_p00`): 424 bands with a known amount (152 + 192 + 80).

Whatever a tool exports is brought into one file per tool,
`results/<tool>/<tool>_<set>.csv`, with the columns `image,row,lane,value` (row =
Target or Loading; lanes left to right) and scored with
`python benchmark/score.py truth.csv <tool>.csv`. The export of each tool is kept
beside it unchanged. A converter for each export is written when the first export
exists (their column names are known only from the manuals so far).

The person who measures must not have seen the app's values or the truth for
those images, and writes down the time per blot.
