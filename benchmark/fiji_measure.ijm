// Fiji reference measurement for the WB benchmark.
// Run headless:  ImageJ-macosx --headless -batch fiji_measure.ijm "BOXES_CSV|IMAGE_DIR|OUT_CSV"
// BOXES_CSV columns: image,row,lane,x,y,w,h   (image = file name of a 16-bit TIFF in IMAGE_DIR)
// For every box it writes three Fiji numbers:
//   rawintden  - RawIntDen of the exact box (must equal the app's raw volume if pixels match)
//   gel_area   - Gel Analyzer style: vertical lane profile over the box widened 1x its height
//                above and below, straight baseline between the profile's two end minima,
//                area above the baseline x lane width (Analyze > Gels with a drawn baseline)
//   rb_intden  - RawIntDen of the box after Process > Subtract Background (rolling ball 50,
//                light background off), the usual Fiji densitometry protocol
args = split(getArgument(), "|");
boxes = split(File.openAsString(args[0]), "\n");
imageDir = args[1];
out = "image,row,lane,rawintden,gel_area,rb_intden\n";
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
    run("Duplicate...", "title=rb");
    run("Subtract Background...", "rolling=50");
    rb = getImageID();
    current = name;
  }
  selectImage(orig);
  makeRectangle(x, y, w, h);
  raw = getValue("RawIntDen");
  // lane profile
  y0 = maxOf(0, y - h); y1 = minOf(getHeight(), y + 2 * h);
  makeRectangle(x, y0, w, y1 - y0);
  setKeyDown("alt"); prof = getProfile(); setKeyDown("none");
  n = prof.length; q = maxOf(2, floor(h / 2));
  // baseline anchors: lowest point in the top and bottom margins
  ia = 0; for (k = 0; k < q; k++) if (prof[k] < prof[ia]) ia = k;
  ib = n - 1; for (k = n - 1; k >= n - q; k--) if (prof[k] < prof[ib]) ib = k;
  area = 0;
  for (k = ia; k <= ib; k++) {
    base = prof[ia] + (prof[ib] - prof[ia]) * (k - ia) / maxOf(1, ib - ia);
    if (prof[k] > base) area += (prof[k] - base);
  }
  area = area * w;
  selectImage(rb);
  makeRectangle(x, y, w, h);
  rbv = getValue("RawIntDen");
  out = out + name + "," + f[1] + "," + f[2] + "," + d2s(raw, 0) + "," + d2s(area, 1) + "," + d2s(rbv, 0) + "\n";
}
File.saveString(out, args[2]);
print("done " + (boxes.length - 1) + " boxes");
