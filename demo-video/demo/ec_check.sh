#!/usr/bin/env bash
# gf-complete region multiply (DEFAULT path, the one jerasure/Ceph/Swift use) checked against the bit-serial
# oracle in six situations; prints mismatches and the hash of everything the library produced.
# usage: ec_check.sh <w>      core command: rv <vlen> build/<variant>/bin/gf_region_check <w> quick
. "$(dirname "$0")/env.sh"
w=$1; d=$(mktemp -d)
one() { local tag=$1; shift; "$@" > $d/$tag.out 2> $d/$tag.err; }
one a rv 128  build/rv-rvv-gcc/bin/gf_region_check $w quick &
one b rv 256  build/rv-rvv-gcc/bin/gf_region_check $w quick &
one c rv 512  build/rv-rvv-gcc/bin/gf_region_check $w quick &
one d rv 1024 build/rv-rvv-gcc/bin/gf_region_check $w quick &
wait
GF_COMPLETE_DISABLE_RVV=1 one e rv 256 build/rv-rvv-gcc/bin/gf_region_check $w quick &
one f norv build/rv-rvv-gcc/bin/gf_region_check $w quick &
one g norv build/rv-scalar-gcc/bin/gf_region_check $w quick &
wait
printf "%-34s %-4s %15s %11s  %s\n" "configuration" "rvv" "bytes compared" "mismatches" "output hash"
row() { local l; l=$(grep ",DEFAULT," $d/$1.out)
        printf "%-34s %-4s %15s %11s  %s\n" "$2" "$(grep -o 'rvv=[-0-9]*' $d/$1.err | cut -d= -f2)" \
          "$(echo "$l" | cut -d, -f6 | commas)" "$(echo "$l" | cut -d, -f7)" "$(echo "$l" | cut -d, -f8)"; }
row a "RVV binary, VLEN 128"; row b "RVV binary, VLEN 256"; row c "RVV binary, VLEN 512"; row d "RVV binary, VLEN 1024"
row e "RVV binary, DISABLE_RVV=1"; row f "RVV binary, CPU without V"; row g "scalar build, CPU without V"
rm -rf $d
