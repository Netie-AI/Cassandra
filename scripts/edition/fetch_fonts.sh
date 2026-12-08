#!/usr/bin/env bash
# Fetch the OFL fonts the edition pictures use (gothic masthead, Old Standard body).
set -euo pipefail
cd "$(dirname "$0")" && mkdir -p fonts && cd fonts
for f in ofl/unifrakturmaguntia/UnifrakturMaguntia-Book.ttf ofl/oldstandardtt/OldStandard-Bold.ttf ofl/oldstandardtt/OldStandard-Regular.ttf ofl/oldstandardtt/OldStandard-Italic.ttf; do
  curl -sSfLO "https://raw.githubusercontent.com/google/fonts/main/$f"
done
echo "fonts ok"
