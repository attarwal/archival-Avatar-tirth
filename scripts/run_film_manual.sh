#!/usr/bin/env bash
# Run FILM interpolation from repo root. No Beam, no 5-minute gRPC timeout.
#
# 1) Activate FILM venv and install deps if needed
cd "$(dirname "$0")/.." || exit 1
source .film-venv/bin/activate
pip install -q natsort 2>/dev/null || true

# 2) Run FILM in-process (no Apache Beam) so it can run as long as needed
PYTHONPATH=film python scripts/run_film_no_beam.py

# 3) Copy interpolated_frames to talking_interp / thinking_interp (so the app finds them)
for avatar in kant tocqueville; do
  for sub in talking thinking; do
    src="avatar/frames/$avatar/$sub/interpolated_frames"
    dst="avatar/frames/$avatar/${sub}_interp"
    if [ -d "$src" ]; then
      mkdir -p "$dst"
      cp -f "$src"/*.png "$dst/"
      echo "Copied $src -> $dst"
    fi
  done
done
echo "Done."
