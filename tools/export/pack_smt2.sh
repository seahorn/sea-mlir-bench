#!/usr/bin/env bash
# Export the jobs of smt2-jobs.yaml in both variants and pack them as
# OUT/sea-mlir-bench-smt2-<version>.tar.gz (and .sha256). The archive depends
# only on this checkout and the sea-vc binary (needs GNU tar and gzip).
#
#   pack_smt2.sh SEA_VC OUT [PROCESSES (default 2)]
set -euo pipefail
sea_vc=$(realpath "$1") out=$2 par=${3:-2}
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
root=$(cd "$here/../.." && pwd)
version=$("$sea_vc" --version | sed -n '1s/^sea-vc (sea-mlir \([^ ]*\).*/\1/p')
[[ -n $version ]] || { echo "pack_smt2: no version from $sea_vc" >&2; exit 2; }
name=sea-mlir-bench-smt2-$version
mkdir -p "$out"
mkdir "$out/$name" # fails if it exists: never mix two exports

python3 "$here/export_smt2.py" --sea-vc "$sea_vc" -j "$par" --out "$out/$name/simplified"
# Left out of the second variant for size: gather-hw (265 MB) and three of the
# four near-identical scope mutants (8 MB each).
python3 "$here/export_smt2.py" --sea-vc "$sea_vc" -j "$par" --out "$out/$name/less-simplified" \
  --extra-arg=--seam-simplify=0 --only '^(?!nki/gather-hw-|stellar/scope-mut[234])'
cp "$root"/LICENSE* "$root"/COPYING* "$root"/NOTICE* "$out/$name/"
cp "$here/smt2-README.md" "$out/$name/README.md"

cd "$out"
LC_ALL=C tar --sort=name --format=ustar --mtime=@0 --owner=0 --group=0 --numeric-owner \
  --mode=u=rwX,go=rX -cf - "$name" | gzip -9n > "$name.tar.gz"
sha256sum "$name.tar.gz" | tee "$name.tar.gz.sha256"
