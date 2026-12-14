#!/bin/bash
set -euo pipefail
phase=$1
shift
mkdir -p "$LOG"
log="$LOG/$phase.log"
# Capture both streams as-is. The console is abbreviated; the artifact is complete.
set +e
"$@" 2>&1 | tee "$log" | awk '
/Undefined symbols|duplicate symbol|^FAILED:|fatal error:|Traceback|CMake Error/ {left=28}
NR<12 || NR%125==0 || left>0 || /error:|BUILD (FAILED|SUCCEEDED)|No space left|Killed|ld: |^Ld .*Blender.app\/Blender |^TOTAL / {
  print substr($0,1,1600); fflush()
}
left>0 {left--}'
rc=("${PIPESTATUS[@]}")
set -e
printf '%s command=%s tee=%s awk=%s\n' "$phase" "${rc[@]}" | tee -a "$LOG/exits.txt"
if [[ $phase == compile ]]; then
  grep -E 'clang\+\+ .* -o .*Blender\.app/Blender($| )' "$log" > "$LOG/link-invocation.txt" || :
fi
for code in "${rc[@]}"; do
  if [[ $code != 0 ]]; then
    tail -n 100 "$log" > "$LOG/failure-tail.txt"
    grep -E -A14 'Undefined symbols|duplicate symbol|fatal error:|error:|^FAILED:|CMake Error|ValueError' "$log" > "$LOG/errors.txt" || :
    {
      echo "### Failed during $phase (exit $code)"
      echo '~~~'
      tail -n 25 "$LOG/failure-tail.txt" | cut -c1-300
      echo '~~~'
    } >> "$GITHUB_STEP_SUMMARY"
    tail -n 35 "$log" | cut -c1-500
    exit "$code"
  fi
done
printf 'Passed %s\n\n' "$phase" >> "$GITHUB_STEP_SUMMARY"
