#!/bin/bash
# BandQuant v2 extras: inverted S04 x3 and inverted real samples (65535 - pixel), after run_bq_v2.sh.
B="/Volumes/Skye SSD/文件整理/02 Research/05 Code/WB-benchmark"
R="$B/repo/benchmark/results/bandquant"
export PLAYWRIGHT_BROWSERS_PATH="$B/tools/ms-playwright"
cd "$B/scripts"; PY="$B/venv/bin/python"
while pgrep -f run_bq_v2.sh >/dev/null; do sleep 20; done
for i in 1 2 3; do
  "$PY" -u bq_run.py "$R" inv_repeat_S04_run$i "$B/boxes_syn.csv" "$B/synthetic_inv/S04_two_groups_fold2.tif" >> "$R/log_inv_repeat.txt" 2>&1
done
"$PY" -u bq_run.py "$R" inv_real "$B/boxes_real.csv" "$B"/raw_tif_inv/*.tif >> "$R/log_inv_real.txt" 2>&1
echo ALLDONE >> "$R/log_inv_real.txt"
