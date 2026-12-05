#!/bin/bash
B="/Volumes/Skye SSD/文件整理/02 Research/05 Code/WB-benchmark"
R="$B/repo/benchmark/results/bandquant"
export PLAYWRIGHT_BROWSERS_PATH="$B/tools/ms-playwright"
cd "$B/scripts"
PY="$B/venv/bin/python"
syn=(); while IFS= read -r l; do syn+=("$l"); done < "$B/syn_list.txt"
"$PY" -u bq_run.py "$R" synthetic "$B/boxes_syn.csv" "${syn[@]}" >> "$B/log_bq_syn.txt" 2>&1
for i in 1 2 3; do
  "$PY" -u bq_run.py "$R" repeat_S04_run$i "$B/boxes_syn.csv" "$B/synthetic/S04_two_groups_fold2.tif" >> "$B/log_bq_repeat.txt" 2>&1
done
"$PY" -u bq_run.py "$R" real "$B/boxes_real.csv" "$B"/raw_tif/*.tif >> "$B/log_bq_real.txt" 2>&1
echo ALLDONE >> "$B/log_bq_real.txt"
