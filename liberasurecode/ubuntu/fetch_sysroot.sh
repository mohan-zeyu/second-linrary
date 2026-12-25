#!/usr/bin/env bash
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
#
# Unpack the riscv64 packages of Ubuntu 25.04 ("plucky") that Swift's erasure coding needs: Python,
# PyECLib, liberasurecode, jerasure and gf-complete, as `apt install python3-pyeclib` would put them
# on a RISC-V machine.
#
#   liberasurecode/ubuntu/fetch_sysroot.sh [--with-tests] [--with-swift] [--verify-index]
#
#   --with-tests     also python3-setuptools, whose distutils PyECLib's own tests import
#   --with-swift     also python3-swift and what its erasure-coding code imports; implies
#                    --with-tests
#   --verify-index   check the list itself: the signature of Ubuntu's index, and that every package
#                    stands in the index as in packages.csv
#
# The packages stand with version and SHA-256 in packages.csv.  Each is downloaded, compared with
# its SHA-256 and unpacked with dpkg-deb; nothing is installed on this machine, and no maintainer
# script runs.  What is there already is not downloaded again.  The result has a list of its
# packages, MANIFEST.csv.
#
# environment variables:
#   UBUNTU_SYSROOT   where to unpack, build/ubuntu/sysroot
#   UBUNTU_DEBS      where to keep the packages, build/ubuntu/debs
#   UBUNTU_MIRROR    http://ports.ubuntu.com/ubuntu-ports
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/../../scripts/lib.sh"

SYSROOT=${UBUNTU_SYSROOT:-$REPO/build/ubuntu/sysroot}
DEBS=${UBUNTU_DEBS:-$REPO/build/ubuntu/debs}
MIRROR=${UBUNTU_MIRROR:-http://ports.ubuntu.com/ubuntu-ports}
SUITE=plucky
LIST=$REPO/liberasurecode/ubuntu/packages.csv # group,package,version,path,sha256
KEYRING=/usr/share/keyrings/ubuntu-archive-keyring.gpg

# selected: the lines of the list that are wanted
selected() {
  awk -F, -v groups="$groups" 'NR > 1 && index(groups, $1)' "$LIST"
}

fetch() { # <url> <file>
  curl -fsSL --retry 3 -o "$2.part" "$1"
  mv "$2.part" "$2"
}

sha256() {
  sha256sum "$1" | cut -d' ' -f1
}

# The index of the archive is signed; its entries have to be those of the list.
verify_index() {
  local index=$DEBS/index sum group name version path expected found count=0
  mkdir -p "$index"
  fetch "$MIRROR/dists/$SUITE/InRelease" "$index/InRelease"
  gpgv --keyring "$KEYRING" --output "$index/Release" "$index/InRelease" 2> "$index/gpgv.log" ||
    die "the signature of InRelease is not good: $(tail -1 "$index/gpgv.log")"
  fetch "$MIRROR/dists/$SUITE/main/binary-riscv64/Packages.xz" "$index/Packages.xz"
  sum=$(awk '/^SHA256:/ { on = 1; next } /^[^ ]/ { on = 0 }
             on && $3 == "main/binary-riscv64/Packages.xz" { print $1 }' "$index/Release")
  [[ $(sha256 "$index/Packages.xz") == "$sum" ]] || die "Packages.xz is not the one of InRelease"
  xz -dc "$index/Packages.xz" > "$index/Packages"
  while IFS=, read -r group name version path expected; do
    found=$(awk -v RS= -v wanted="Package: $name\n" 'index($0 "\n", wanted) == 1' \
      "$index/Packages" | awk '/^Version:/ { v = $2 } /^Filename:/ { f = $2 }
                               /^SHA256:/ { s = $2 } END { print v "," f "," s }')
    [[ $found == "$version,$path,$expected" ]] ||
      die "$name of group $group is $version,$path,$expected in the list and $found in the index"
    count=$((count + 1))
  done < <(selected)
  echo "the index of $SUITE is signed and has all $count packages as they stand in packages.csv"
}

# unpack <package> <version> <path> <SHA-256>
unpack() {
  local deb mark=$SYSROOT/.unpacked/$1.$4
  deb=$DEBS/$(basename "$3")
  [[ -f $deb && $(sha256 "$deb") == "$4" ]] || fetch "$MIRROR/$3" "$deb"
  [[ $(sha256 "$deb") == "$4" ]] || die "$deb does not have the SHA-256 of the list"
  [[ $(dpkg-deb -f "$deb" Package) == "$1" && $(dpkg-deb -f "$deb" Version) == "$2" ]] ||
    die "$deb is not $1 $2"
  [[ ! -e $mark ]] || return 0
  dpkg-deb -x "$deb" "$SYSROOT"
  touch "$mark"
}

# Every package of the list that has been unpacked, by this call or an earlier one.
write_manifest() {
  local group name version path sum deb architecture
  echo "package,version,arch,sha256,deb,group"
  while IFS=, read -r group name version path sum; do
    [[ -e $SYSROOT/.unpacked/$name.$sum ]] || continue
    deb=$(basename "$path")
    architecture=$(dpkg-deb -f "$DEBS/$deb" Architecture)
    echo "$name,$version,$architecture,$sum,$deb,$group"
  done < <(tail -n +2 "$LIST")
}

groups=core
verify=0
for argument in "$@"; do
  case $argument in
    -h | --help) usage; exit ;;
    --with-tests) groups+=" tests" ;;
    --with-swift) groups+=" tests swift" ;;
    --verify-index) verify=1 ;;
    *) die "unknown argument $argument (see --help)" ;;
  esac
done
need curl curl
need dpkg-deb dpkg
mkdir -p "$DEBS" "$SYSROOT"/.unpacked "$SYSROOT"/usr/{bin,sbin,lib}
if ((verify)); then
  need gpgv gpgv
  verify_index
fi

# /bin, /sbin and /lib are links to the directories in /usr, as on an installed system
for directory in bin sbin lib; do
  [[ -L $SYSROOT/$directory ]] || ln -s "usr/$directory" "$SYSROOT/$directory"
done
while IFS=, read -r _ name version path sum; do
  unpack "$name" "$version" "$path" "$sum"
done < <(selected)
for directory in bin sbin lib; do
  [[ -L $SYSROOT/$directory ]] || die "a package has replaced the link $SYSROOT/$directory"
done
[[ -x $SYSROOT/usr/bin/python3.13 && -e $SYSROOT/lib/ld-linux-riscv64-lp64d.so.1 ]] ||
  die "python3.13 or the dynamic loader is missing in $SYSROOT"
write_manifest > "$SYSROOT/MANIFEST.csv.part"
mv "$SYSROOT/MANIFEST.csv.part" "$SYSROOT/MANIFEST.csv"
echo "$SYSROOT: $(($(wc -l < "$SYSROOT/MANIFEST.csv") - 1)) packages"
