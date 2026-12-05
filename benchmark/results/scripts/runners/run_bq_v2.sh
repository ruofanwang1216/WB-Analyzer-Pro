#!/bin/bash
# BandQuant numbers, v2 (crop drag follows the layout shift). Raw + inverted synthetic, S04 x3, real.
B="/Volumes/Skye SSD/文件整理/02 Research/05 Code/WB-benchmark"
R="$B/repo/benchmark/results/bandquant"
export PLAYWRIGHT_BROWSERS_PATH="$B/tools/ms-playwright"
cd "$B/scripts"; PY="$B/venv/bin/python"
syn=(); inv=(); while IFS= read -r l; do syn+=("$l"); inv+=("$B/synthetic_inv/$(basename "$l")"); done < "$B/syn_list.txt"
"$PY" -u bq_run.py "$R" inv_synthetic "$B/boxes_syn.csv" "${inv[@]}" >> "$R/log_inv_synthetic.txt" 2>&1
"$PY" -u bq_run.py "$R" synthetic "$B/boxes_syn.csv" "${syn[@]}" >> "$R/log_synthetic.txt" 2>&1
for i in 1 2 3; do
  "$PY" -u bq_run.py "$R" repeat_S04_run$i "$B/boxes_syn.csv" "$B/synthetic/S04_two_groups_fold2.tif" >> "$R/log_repeat.txt" 2>&1
done
"$PY" -u bq_run.py "$R" real "$B/boxes_real.csv" "$B"/raw_tif/*.tif >> "$R/log_real.txt" 2>&1
echo ALLDONE >> "$R/log_real.txt"
