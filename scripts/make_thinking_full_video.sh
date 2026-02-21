#!/usr/bin/env bash
# Build a one-minute "thinking" full video for each avatar, same process as speaking full.
#
# Prerequisites: ffmpeg in PATH.
#
# Inputs (per persona):
#   avatar/videos/<persona>/thinking/t1.mp4, t2.mp4, t3.mp4, ... (short clips, ~10s each)
# Output:
#   avatar/videos/<persona>/thinking/<persona>_thinking_full.mp4  (concat + loop to 60s)
#
# The app (avatar_window.py) looks for videos with "full" in the name in
# avatar/videos/<persona>/thinking/ and uses them for the thinking animation loop.

set -e
REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
AVATAR_VIDEOS="$REPO_ROOT/avatar/videos"
TARGET_DURATION=60

for persona in kant tocqueville; do
  dir="$AVATAR_VIDEOS/$persona/thinking"
  out="$dir/${persona}_thinking_full.mp4"
  if [ ! -d "$dir" ]; then
    echo "Skip $persona: no directory $dir"
    continue
  fi

  # Collect t1, t2, t3, t4, ... in order
  clips=()
  for f in "$dir"/t*.mp4; do
    [ -f "$f" ] && clips+=("$f")
  done
  if [ ${#clips[@]} -eq 0 ]; then
    echo "Skip $persona: no t*.mp4 clips in $dir"
    continue
  fi

  echo "Building $persona thinking full from ${#clips[@]} clip(s)..."

  tmp_concat="$dir/_concat_list.txt"
  tmp_combined="$dir/_thinking_combined.mp4"
  for f in "${clips[@]}"; do
    echo "file '$(realpath "$f" 2>/dev/null || echo "$f")'" >> "$tmp_concat"
  done

  # 1) Concat all clips
  ffmpeg -y -f concat -safe 0 -i "$tmp_concat" -c copy "$tmp_combined" 2>/dev/null
  rm -f "$tmp_concat"

  # 2) Get duration and loop to TARGET_DURATION (60s)
  dur=$(ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "$tmp_combined" 2>/dev/null)
  if [ -z "$dur" ]; then
    echo "Could not get duration of $tmp_combined"
    rm -f "$tmp_combined"
    continue
  fi
  # How many times to loop so total >= TARGET_DURATION
  loops=$(python3 -c "import math; d=float('$dur'); print(max(0, int(math.ceil($TARGET_DURATION/d)) - 1))")
  if [ "$loops" -lt 0 ]; then
    loops=0
  fi

  if [ "$loops" -eq 0 ]; then
    # Already long enough: trim to 60s
    ffmpeg -y -i "$tmp_combined" -t $TARGET_DURATION -c copy "$out" 2>/dev/null
  else
    # Loop then trim to 60s
    ffmpeg -y -stream_loop "$loops" -i "$tmp_combined" -t $TARGET_DURATION -c copy "$out" 2>/dev/null
  fi
  rm -f "$tmp_combined"
  echo "Wrote $out"
done
echo "Done."
