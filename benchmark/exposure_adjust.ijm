// What a changed exposure (Brightness/Contrast) does to band numbers in ImageJ.
//
//   java -jar ij.jar -batch exposure_adjust.ijm "BOXES_CSV|IMAGE_DIR|SETTINGS_CSV|OUT_CSV"
// (ImageJ 1.54p; under xvfb-run on a machine without a screen)
//
// BOXES_CSV     image,row,lane,x,y,w,h   (16-bit TIFFs in IMAGE_DIR, bands bright)
// SETTINGS_CSV  image,setting,low,high,gamma   one display window per line
//
// Every setting is carried out by each route a person can take, on a freshly
// opened image, and the same boxes are then measured the three ways of
// imagej_three_ways.ijm (the measuring lines below are copied from it):
//
//   none    the image as opened (setting "none" only)
//   window  Image > Adjust > Brightness/Contrast: Set the window, no Apply
//   apply   the same window, then the Apply button (run("Apply LUT"))
//   8bit    the same window, then Image > Type > 8-bit
//   gamma   Process > Math > Gamma (lines with gamma other than 1; ImageJ has
//           no display-only gamma)
//
// OUT_CSV: image,setting,route,row,lane,rawintden,gel_dips,rb50,box_minus_bg,at_ceiling
// (at_ceiling: pixels of the box at the highest value of the image type after the route).

args = split(getArgument(), "|");
boxes = split(File.openAsString(args[0]), "\n");
imageDir = args[1];
settings = split(File.openAsString(args[2]), "\n");
outPath = args[3];
File.saveString("image,setting,route,row,lane,rawintden,gel_dips,rb50,box_minus_bg,at_ceiling\n", outPath);
setBatchMode(true);

for (si = 1; si < settings.length; si++) {
  g = split(settings[si], ",");
  if (g.length < 5) continue;
  name = g[0]; setting = g[1]; low = parseFloat(g[2]); high = parseFloat(g[3]); gamma = parseFloat(g[4]);
  if (setting == "none") routes = newArray("none");
  else if (gamma != 1) routes = newArray("gamma");
  else routes = newArray("window", "apply", "8bit");
  for (ri = 0; ri < routes.length; ri++) {
    route = routes[ri];
    while (nImages > 0) { selectImage(nImages); close(); }
    open(imageDir + File.separator + name);
    run("Select None");
    if (route == "window") setMinAndMax(low, high);
    if (route == "apply") { setMinAndMax(low, high); run("Apply LUT"); }
    if (route == "8bit") { setMinAndMax(low, high); run("8-bit"); }
    if (route == "gamma") run("Gamma...", "value=" + gamma);
    orig = getImageID();
    ceiling = pow(2, bitDepth()) - 1;
    run("Duplicate...", "title=rb");
    run("Subtract Background...", "rolling=50");
    rb = getImageID();
    out = "";
    for (i = 1; i < boxes.length; i++) {
      f = split(boxes[i], ",");
      if (f.length < 7) continue;
      if (f[0] != name) continue;
      x = parseInt(f[3]); y = parseInt(f[4]); w = parseInt(f[5]); h = parseInt(f[6]);
      selectImage(orig);
      H = getHeight();
      makeRectangle(x, y, w, h);
      raw = getValue("RawIntDen");
      getHistogram(values, counts, pow(2, bitDepth()));
      atCeiling = counts[ceiling];

      // ── Analyze > Gels by hand: the lane profile, each peak closed at its own dips ──
      makeRectangle(x, 0, w, H);
      setKeyDown("alt"); p = getProfile(); setKeyDown("none");
      n = p.length;
      s = newArray(n);
      for (k = 0; k < n; k++) {
        a = p[maxOf(0, k - 1)]; b = p[minOf(n - 1, k + 1)];
        s[k] = (a + 2 * p[k] + b) / 4;
      }
      d = newArray(n - 1);
      for (k = 0; k < n - 1; k++) d[k] = abs(p[k + 1] - p[k]);
      Array.sort(d);
      noise = d[floor((n - 1) / 2)] / 0.6745 / sqrt(2);
      ahead = maxOf(4, round(h / 2));
      top = -1;
      for (k = maxOf(1, y); k < minOf(n - 1, y + h); k++) {
        if (s[k] >= s[k - 1] && s[k] >= s[k + 1]) {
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
      bgMean = NaN;
      for (k = 0; k < offsets.length; k++) {
        by = y + round(offsets[k] * h);
        if (by < 0 || by + h > H) continue;
        makeRectangle(x, by, w, h);
        m = getValue("Mean");
        if (isNaN(bgMean) || m < bgMean) bgMean = m;
      }
      boxNet = NaN;
      if (!isNaN(bgMean)) boxNet = raw - bgMean * w * h;

      // ── Subtract Background (rolling ball 50), then the box ──
      selectImage(rb);
      makeRectangle(x, y, w, h);
      rolled = getValue("RawIntDen");

      out = out + name + "," + setting + "," + route + "," + f[1] + "," + f[2] + "," + d2s(raw, 0) + "," + d2s(area, 1)
          + "," + d2s(rolled, 0) + "," + d2s(boxNet, 1) + "," + atCeiling + "\n";
    }
    if (lengthOf(out) > 0) File.append(substring(out, 0, lengthOf(out) - 1), outPath);
  }
}
print("done");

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
