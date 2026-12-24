#!/usr/bin/env bash
# Does everything: installs what is missing, then builds and starts the app (tui/), which asks
# for the settings and makes the video.
#   ./make-video.sh          a new video
#   ./make-video.sh NAME     go on with an earlier one
# Works on macOS and Linux. Nothing is installed without asking.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
export GOTOOLCHAIN=auto # an older Go downloads the version that tui/go.mod asks for

has() { command -v "$1" >/dev/null 2>&1; }

# Prints what is missing or too old.
missing() {
  python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null || echo python
  { has npm && node -e 'process.exit(process.versions.node.split(".")[0] < 20 ? 1 : 0)' 2>/dev/null; } || echo node
  # Go 1.21 is the first that can download a newer one.
  { has go && [[ $(cd / && GOTOOLCHAIN=local go env GOVERSION 2>/dev/null) =~ ^go1\.([0-9]+) ]] && ((BASH_REMATCH[1] >= 21)); } || echo go
  # Without grep -q: it would close the pipe early, which counts as an error here.
  { has ffprobe && ffmpeg -v quiet -h long </dev/null 2>/dev/null | grep -e -fps_mode >/dev/null; } || echo ffmpeg
}

agree() {
  local answer
  read -r -p "$1 (y/n) " answer || return 1
  [[ $answer == [yY]* ]]
}

need=$(missing | xargs)
if [[ -n $need ]]; then
  echo "Missing or too old: $need"
  packages=${need}
  if [[ $(uname) == Darwin ]]; then
    if ! has brew; then
      echo "Please install Homebrew first, from https://brew.sh, then run this again."
      exit 1
    fi
    install="brew install"
  elif has apt-get; then
    packages=${packages/python/python3} packages=${packages/node/nodejs npm}
    packages=${packages/%go/golang-go} packages=${packages/go /golang-go }
    install="sudo apt-get install -y"
  else
    echo "Please install them with your package manager (ffmpeg with libx264), then run this again."
    exit 1
  fi
  agree "Install now with: $install $packages ?" || exit 1
  if [[ $install == *apt-get* ]]; then sudo apt-get update; fi
  $install $packages
  hash -r
  need=$(missing | xargs)
  if [[ -n $need ]]; then
    echo "Your system only offers a version that is too old, or it is not found: $need"
    echo "Needed: Python 3.11 (python.org), Node.js 20 (nodejs.org), Go 1.21 (go.dev/dl), ffmpeg 5.1 (ffmpeg.org) or later."
    exit 1
  fi
fi

# The browser that draws the frames needs some system libraries on Linux.
if [[ $(uname) == Linux && ! -e node_modules/playwright ]]; then
  npm ci
  if has apt-get && agree "Install the system libraries of the browser (needs sudo)?"; then
    npx playwright install-deps chromium-headless-shell
  fi
fi

[[ -e .bin/most-viewed ]] || echo "Building the app, this takes a minute the first time..."
(cd tui && go build -o ../.bin/most-viewed .)
exec .bin/most-viewed "$@"
