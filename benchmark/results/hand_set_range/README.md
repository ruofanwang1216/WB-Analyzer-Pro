# Range with the top and bottom of the box set by hand (handoff SR-002)

MAP3K2me2 9 s (a band about 13 px under a stronger one), measured on the lane
profile. Each box was given a top and bottom "set by hand" (the baseline then
ends inside the box) at the two valleys, read two ways: the nearest low points
of the smoothed lane profile on either side of the band's top, and the rows
Science gave. `me2_hand_set_range.csv` holds, per lane, the net volume and the
full range (26 moved boxes) and the sideways range, in % of the net volume.

Result: with hand-set edges the full range stays wide in lanes 2 to 8
(low end -39 to -97%, high end +14 to +89% with Science's rows); the sideways
range is within about 11%. Setting the top and bottom by hand does not make
the value steadier on this blot.

`hand_set.py` needs the boxes of the blot as dumped from the app
(`me2/me2_rois.pkl`, not in the repository: the image is not public).
