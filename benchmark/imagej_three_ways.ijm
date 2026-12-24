// Three ways people measure a Western blot band in ImageJ, for the benchmark.
//
// Run without a window (ImageJ 1.54p):
//   java -Djava.awt.headless=true -jar ij.jar -batch imagej_three_ways.ijm "BOXES_CSV|IMAGE_DIR|OUT_CSV"
// BOXES_CSV columns: image,row,lane,x,y,w,h   (image = file name of a 16-bit TIFF in
// IMAGE_DIR with bright bands on a dark membrane; x, y, w, h whole pixels).
//
// For every box it writes:
//   rawintden   RawIntDen of the box (no background taken off).
//   gel_dips    Analyze > Gels as it is done by hand: the profile of the lane (the columns
//               of the box, the whole lane from top to bottom), a straight line drawn under
//               the peak from the dip above it to the dip below it, and the area between
//               curve and line, times the width of the lane.  Each peak is closed at its
//               own two dips: a strong band next to it stays outside.
//   dip_above, dip_below   the two rows the line was drawn between.
//   rb50        Process > Subtract Background (rolling ball 50) on the 16-bit image, then
//               RawIntDen of the box.
//   rb50_8bit   The recipe most web guides give: Image > Type > 8-bit first, then the same.
//               (Its numbers are on the 0-255 scale; compare ratios, not amounts.)
//   box_minus_bg  RawIntDen of the box minus the mean of an equal box on empty membrane
//               of the same lane times the pixels of the box.  The empty box is the
//               darkest of four places: 1.5 and 2.5 box heights above and below.
//   bg_offset   where that box was, in box heights from the band (negative = above).
//
// What "dip" means here (a person judges it by eye): going away from the top of the
// peak on the lightly smoothed curve (1-2-1), the first row after which the curve does
// not go lower, by more than the noise of the curve, for the next half box height (at
// least 4 rows).  On a peak that runs out into flat membrane this is where it meets it.

args = split(getArgument(), "|");
boxes = split(File.openAsString(args[0]), "\n");
imageDir = args[1];
out = "image,row,lane,rawintden,gel_dips,dip_above,dip_below,rb50,rb50_8bit,box_minus_bg,bg_offset\n";
current = "";
setBatchMode(true);
for (i = 1; i < boxes.length; i++) {
  f = split(boxes[i], ",");
  if (f.length < 7) continue;
  name = f[0]; x = parseInt(f[3]); y = parseInt(f[4]); w = parseInt(f[5]); h = parseInt(f[6]);
  if (name != current) {
    while (nImages > 0) { selectImage(nImages); close(); }
    open(imageDir + File.separator + name);
    orig = getImageID();
    run("Duplicate...", "title=rb16");
    run("Subtract Background...", "rolling=50");
    rb16 = getImageID();
    selectImage(orig);
    run("Duplicate...", "title=rb8");
    resetMinAndMax();
    run("8-bit");
    run("Subtract Background...", "rolling=50");
    rb8 = getImageID();
    current = name;
  }
  selectImage(orig);
  H = getHeight();
  makeRectangle(x, y, w, h);
  raw = getValue("RawIntDen");

  // ── Analyze > Gels by hand: the lane profile, each peak closed at its own dips ──
  makeRectangle(x, 0, w, H);
  setKeyDown("alt"); p = getProfile(); setKeyDown("none");
  n = p.length;
  s = newArray(n);
  for (k = 0; k < n; k++) {
    a = p[maxOf(0, k - 1)]; b = p[minOf(n - 1, k + 1)];
    s[k] = (a + 2 * p[k] + b) / 4;
  }
  // noise of the curve: median step between neighbouring rows
  d = newArray(n - 1);
  for (k = 0; k < n - 1; k++) d[k] = abs(p[k + 1] - p[k]);
  Array.sort(d);
  noise = d[floor((n - 1) / 2)] / 0.6745 / sqrt(2);
  ahead = maxOf(4, round(h / 2));
  // The top of the band: the highest place inside the box where the curve turns
  // (a band on the flank of a stronger one is highest at the edge of its box,
  // which is not its top); the highest row of the box where it turns nowhere.
  top = -1;
  for (k = maxOf(1, y); k < minOf(n - 1, y + h); k++) {
    if (s[k] >= s[k - 1] && s[k] >= s[k + 1]) {
      // (the macro language reads both sides of "||", so two steps)
      if (top < 0) top = k;
      else if (s[k] > s[top]) top = k;
    }
  }
  if (top < 0) {
    top = y;
    for (k = y; k < minOf(n, y + h); k++) if (s[k] > s[top]) top = k;
  }
  dipAbove = dip(s, top, -1, n, noise, ahead);
  dipBelow = dip(s, top, 1, n, noise, ahead);
  area = 0;
  for (k = dipAbove; k <= dipBelow; k++) {
    base = s[dipAbove] + (s[dipBelow] - s[dipAbove]) * (k - dipAbove) / maxOf(1, dipBelow - dipAbove);
    if (p[k] > base) area += p[k] - base;
  }
  area = area * w;

  // ── Box minus an equal box on empty membrane of the lane ──
  offsets = newArray(-2.5, -1.5, 1.5, 2.5);
  bgMean = NaN; bgOffset = 0;
  for (k = 0; k < offsets.length; k++) {
    by = y + round(offsets[k] * h);
    if (by < 0 || by + h > H) continue;
    makeRectangle(x, by, w, h);
    m = getValue("Mean");
    if (isNaN(bgMean) || m < bgMean) { bgMean = m; bgOffset = offsets[k]; }
  }
  boxNet = NaN;
  if (!isNaN(bgMean)) boxNet = raw - bgMean * w * h;

  // ── Subtract Background (rolling ball 50), then the box ──
  selectImage(rb16);
  makeRectangle(x, y, w, h);
  rb = getValue("RawIntDen");
  selectImage(rb8);
  makeRectangle(x, y, w, h);
  rbEight = getValue("RawIntDen");

  out = out + name + "," + f[1] + "," + f[2] + "," + d2s(raw, 0) + "," + d2s(area, 1) + "," + dipAbove + "," + dipBelow
      + "," + d2s(rb, 0) + "," + d2s(rbEight, 0) + "," + d2s(boxNet, 1) + "," + bgOffset + "\n";
}
File.saveString(out, args[2]);
print("done " + (boxes.length - 1) + " boxes");

// The dip on one side of the top of a peak (step -1: above, 1: below).
function dip(s, top, step, n, noise, ahead) {
  k = top;
  while (true) {
    lower = false;
    for (j = 1; j <= ahead; j++) {
      q = k + j * step;
      if (q < 0 || q >= n) break;
      if (s[q] < s[k] - noise) { lower = true; break; }
    }
    if (!lower) break;
    k = k + step;
    if (k <= 0 || k >= n - 1) break;
  }
  return k;
}
