#!/usr/bin/env bash
# Run the tests in a QGIS of conda-forge, without a display.
#
# Usage: scripts/test-in-qgis.sh <version> [pytest arguments]   (e.g. 3.44, 4.4)
# Needs micromamba on PATH. The QGIS (about 3 GB) is installed once, under
# MAMBA_ROOT_PREFIX, by default .qgis/ of the checkout, which git ignores.
# QGIS_ENV names an environment there that exists already, instead.
set -euo pipefail

version="${1:?usage: scripts/test-in-qgis.sh <version> [pytest arguments]}"
shift

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export MAMBA_ROOT_PREFIX="${MAMBA_ROOT_PREFIX:-$root/.qgis}"
env="${QGIS_ENV:-goniec-qgis-$version}"
prefix="$MAMBA_ROOT_PREFIX/envs/$env"

if [[ ! -d "$prefix" ]]; then
  micromamba create --yes --quiet --name "$env" \
    --override-channels --channel conda-forge \
    "qgis=$version" python=3.12 pytest jsonschema
fi

# QGIS keeps its settings, its cache and its passwords in the user's directories:
# the tests get their own, which go with them.
home="$(mktemp -d)"
trap 'rm -rf "$home"' EXIT
cd "$root"
env HOME="$home" XDG_CONFIG_HOME="$home/config" XDG_DATA_HOME="$home/data" \
  XDG_CACHE_HOME="$home/cache" QT_QPA_PLATFORM=offscreen \
  PYTHONPATH="$prefix/share/qgis/python:$root" PYTHONDONTWRITEBYTECODE=1 \
  micromamba run --name "$env" \
  python -m pytest -p no:cacheprovider "$@"
