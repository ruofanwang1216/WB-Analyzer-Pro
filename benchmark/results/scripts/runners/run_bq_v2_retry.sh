#!/bin/bash
# Retry images whose run ended in an error (the runner skips images already done), after the other runs.
B="/Volumes/Skye SSD/文件整理/02 Research/05 Code/WB-benchmark"
R="$B/repo/benchmark/results/bandquant"
export PLAYWRIGHT_BROWSERS_PATH="$B/tools/ms-playwright"
cd "$B/scripts"; PY="$B/venv/bin/python"
while pgrep -f run_bq_v2_inv_extra.sh >/dev/null; do sleep 20; done
"$PY" -u bq_run.py "$R" real "$B/boxes_real.csv" "$B"/raw_tif/*.tif >> "$R/log_real.txt" 2>&1
"$PY" -u bq_run.py "$R" inv_real "$B/boxes_real.csv" "$B"/raw_tif_inv/*.tif >> "$R/log_inv_real.txt" 2>&1
echo RETRYDONE >> "$R/log_inv_real.txt"
