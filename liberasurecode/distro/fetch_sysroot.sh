#!/usr/bin/env bash
# C9: build a riscv64 sysroot from UNMODIFIED Ubuntu 25.04 ("plucky") binary packages: the distribution's own
# Python, PyECLib, liberasurecode, jerasure and gf-complete, exactly as `apt install python3-pyeclib` (and,
# with --with-swift, `apt install python3-swift`) would put them on a RISC-V machine.
#
# Nothing is installed into the host: every .deb is downloaded from the Ubuntu ports archive, its SHA-256 is
# compared with the value pinned below (copied from dists/plucky/main/binary-riscv64/Packages), and it is
# unpacked with `dpkg-deb -x` into a directory outside this repository. No maintainer script is run.
#
#   liberasurecode/distro/fetch_sysroot.sh [--with-tests] [--with-swift] [--verify-index]
#
#   --with-tests     also unpack python3-setuptools (+ its Depends): the distutils shim PyECLib's tests import
#   --with-swift     also unpack python3-swift and the Python packages its EC code path imports
#                    (implies --with-tests)
#   --verify-index   additionally prove the pins: gpgv-check dists/plucky/InRelease with the host's Ubuntu
#                    archive keyring, check Packages.xz against it, and check every pin against that index
#
# Environment:  DISTRO_SYSROOT (default /home/user/env/distro/plucky-riscv64)
#               DISTRO_DEBS    (default <sysroot>/../debs-plucky-riscv64, the download cache)
#               DISTRO_MIRROR  (default http://ports.ubuntu.com/ubuntu-ports)
# Idempotent: a package whose .deb is cached with the right hash and already unpacked is skipped.
# Output: the sysroot, <sysroot>/MANIFEST.csv (package,version,arch,sha256,deb,group), exit status 0 on success.
set -euo pipefail
SYSROOT=${DISTRO_SYSROOT:-/home/user/env/distro/plucky-riscv64}
DEBS=${DISTRO_DEBS:-$(dirname "$SYSROOT")/debs-plucky-riscv64}
MIRROR=${DISTRO_MIRROR:-http://ports.ubuntu.com/ubuntu-ports}
SUITE=plucky
WITH_SWIFT=0 WITH_TESTS=0 VERIFY_INDEX=0
for a in "$@"; do
  case $a in
    --with-swift) WITH_SWIFT=1 WITH_TESTS=1 ;;      # python3-paste needs python3-pkg-resources (tests group)
    --with-tests) WITH_TESTS=1 ;;
    --verify-index) VERIFY_INDEX=1 ;;
    *) sed -n 2,22p "$0"; exit 2 ;;
  esac
done

# name|version|path under the mirror|SHA256   (release pocket of plucky, component main)
CORE='
gcc-15-base|15-20250404-0ubuntu1|pool/main/g/gcc-15/gcc-15-base_15-20250404-0ubuntu1_riscv64.deb|16728cddf004cbbcca55507212cdac43721b2a3743225143e8aa1e966c667b5f
libgcc-s1|15-20250404-0ubuntu1|pool/main/g/gcc-15/libgcc-s1_15-20250404-0ubuntu1_riscv64.deb|43078b7cbb04fd391aa7e9296ee7941160bf808be9eec53597ee10997878ec01
libc6|2.41-6ubuntu1|pool/main/g/glibc/libc6_2.41-6ubuntu1_riscv64.deb|cb9e6d59a6cbbccdd037ac28a4dd39d697a662ee1c970873d2017e2ed524220c
zlib1g|1:1.3.dfsg+really1.3.1-1ubuntu1|pool/main/z/zlib/zlib1g_1.3.dfsg+really1.3.1-1ubuntu1_riscv64.deb|9e148de68a790262bb5efac96ba7079086cee080cde15ad8ed9b9c1a83a6b024
libzstd1|1.5.6+dfsg-2|pool/main/libz/libzstd/libzstd1_1.5.6+dfsg-2_riscv64.deb|1a9908e4f1efea5c618312c336c43b6f213ab2de255fd2e116f97fe470a438fe
libexpat1|2.7.1-1|pool/main/e/expat/libexpat1_2.7.1-1_riscv64.deb|7b327b21248a394cd160f7a58e12a9250ac355a386b051445b40ee9458aadcb6
libssl3t64|3.4.1-1ubuntu3|pool/main/o/openssl/libssl3t64_3.4.1-1ubuntu3_riscv64.deb|7a828980f8198e5b41bf089209baa3ada66d761f03e68eba2b7d28b2205ed46c
libffi8|3.4.7-1|pool/main/libf/libffi/libffi8_3.4.7-1_riscv64.deb|903d5b586d53682a3681089c176ea8d6c8b23bbbdcbc42f38ddd30c260babf37
libbz2-1.0|1.0.8-6|pool/main/b/bzip2/libbz2-1.0_1.0.8-6_riscv64.deb|18f9b0ca316437719def97cd0fcdf08345a21896a10d49bf5ab1ea93823449c4
liblzma5|5.6.4-1ubuntu1|pool/main/x/xz-utils/liblzma5_5.6.4-1ubuntu1_riscv64.deb|e6d772a548d203a71c338d6c35e8c1b6c193bbaea54a050bad21ab58e3c13801
libuuid1|2.40.2-14ubuntu1|pool/main/u/util-linux/libuuid1_2.40.2-14ubuntu1_riscv64.deb|7df83d1fb8f0b6c68f303f54f69a500e9b1c78cdde8df92aef6a7507bce50866
libpython3.13-minimal|3.13.3-1|pool/main/p/python3.13/libpython3.13-minimal_3.13.3-1_riscv64.deb|f75f548383509d062c38c4cdb2ba76e40099679c58d4ce8f56510295669a29e4
libpython3.13-stdlib|3.13.3-1|pool/main/p/python3.13/libpython3.13-stdlib_3.13.3-1_riscv64.deb|81f7be9d3bc203ed5a640cfd83408b442507eca7afb337569b496d2032ac7376
python3.13-minimal|3.13.3-1|pool/main/p/python3.13/python3.13-minimal_3.13.3-1_riscv64.deb|4f7bc4c6c608a5d11b8b5591594bcb5b2a5db3fd6fe1a9ef7dd1ebfcbf9bc319
python3.13|3.13.3-1|pool/main/p/python3.13/python3.13_3.13.3-1_riscv64.deb|d6c4987f3b1df4cdea546bd2747bf990b1587489d58a6c2210369c308364e2b5
python3-six|1.17.0-1|pool/main/s/six/python3-six_1.17.0-1_all.deb|8f35067a0a0666b5316ef4d5d1401236c92c45ac93829e98c954ee90a4e5e5b5
libgf-complete1t64|1.0.2+2017.04.10.git.ea75cdf-9.1build1|pool/main/g/gf-complete/libgf-complete1t64_1.0.2+2017.04.10.git.ea75cdf-9.1build1_riscv64.deb|29c8a721b396bc95e35a7af97db8cacc1dfafde6bb7b3e9004ed9ff8ba9d708b
libjerasure2|2.0.0+2017.04.10.git.de1739cc84-2build4|pool/main/j/jerasure/libjerasure2_2.0.0+2017.04.10.git.de1739cc84-2build4_riscv64.deb|4f88849723fb2f708deaef10cc0680fa4938881fcbf488a2c2e1a6e3cfc89560
liberasurecode1|1.6.3-1|pool/main/libe/liberasurecode/liberasurecode1_1.6.3-1_riscv64.deb|b3062d8f0a1799dae01c17c4dbbf26455cda928fa3102f7f0d6cf21ab4cf068a
python3-pyeclib|1.6.1-2build1|pool/main/p/python-pyeclib/python3-pyeclib_1.6.1-2build1_riscv64.deb|b4165707fbb8e2192e0aa4b4a2d0544777fe195e4af18a8043801132d0eeb7f5
'
# --with-tests: PyECLib's own test suite (test/test_pyeclib_api.py) imports distutils.version, which Python
# 3.13 no longer has; on Ubuntu it comes from python3-setuptools (its distutils shim), as in the package build.
TESTS='
python3-setuptools|75.8.0-1|pool/main/s/setuptools/python3-setuptools_75.8.0-1_all.deb|d17243ee8a5ae9a7db44d2b51bd19b651de73c6a3719c7827ca7643d8a86fd00
python3-pkg-resources|75.8.0-1|pool/main/s/setuptools/python3-pkg-resources_75.8.0-1_all.deb|622e329e94b6d80900c0770dbe337e8ea66cf4b40f5f962b9ee174a1bbefa689
python3-jaraco.text|4.0.0-1|pool/main/j/jaraco.text/python3-jaraco.text_4.0.0-1_all.deb|948086d278c565ad8549587b01156ee9f09dadff9623de121dcb5dafe3ddb6cc
python3-jaraco.functools|4.1.0-1|pool/main/p/python-jaraco.functools/python3-jaraco.functools_4.1.0-1_all.deb|febcf8a025e6947eaf357e8afb452d0244c18296f82df1946b92559f104d824b
python3-jaraco.context|6.0.1-1|pool/main/j/jaraco.context/python3-jaraco.context_6.0.1-1_all.deb|315f7335827d6059d879ccb3f1c41bb42f607380644acae6618f6f9ba88dc045
python3-more-itertools|10.6.0-1|pool/main/m/more-itertools/python3-more-itertools_10.6.0-1_all.deb|0528c67191b9703bc80aab118f12df8ca5a9e22df78b6b72f5143e0a8fed8e27
python3-autocommand|2.2.2-3|pool/main/p/python-autocommand/python3-autocommand_2.2.2-3_all.deb|a8dfb00d38d617ac5c20fc42c7382ce85aa563faaac9f6e7ba2a90ad04e06d69
python3-inflect|7.3.1-2|pool/main/p/python-inflect/python3-inflect_7.3.1-2_all.deb|f0c8dbb03547a21c9cf9f4fcdd77a7f9fedc59b9cc382805e992314c1d5d6804
python3-typeguard|4.4.2-1|pool/main/p/python-typeguard/python3-typeguard_4.4.2-1_all.deb|28ff19b5be5e02393cbfe13a6068d0b52f270b511c7a7fb69f15d417415fa1ae
python3-typing-extensions|4.12.2-2|pool/main/p/python-typing-extensions/python3-typing-extensions_4.12.2-2_all.deb|3e2c7f01d654ec6a77327d9dc9f3b4572250fb95985db711e8389d0c6ec54018
python3-zipp|3.21.0-1|pool/main/p/python-zipp/python3-zipp_3.21.0-1_all.deb|f940bd4def06760555cde9c8d27207eb536d1a32211dd8c54223100b0f0242f5
python3-packaging|24.2-1|pool/main/p/python-packaging/python3-packaging_24.2-1_all.deb|dbe200c8fa49f6c4e4c82fc20418e6d26f0689317bdf1edf00854da87ec53d0c
'
# --with-swift: python3-swift and what `import swift.proxy.controllers.obj` / `swift.obj.reconstructor` need.
# python3-swift's remaining Depends (keystonemiddleware, cryptography, lxml, requests, adduser) and
# python3-paste's python3-tempita serve middleware and services that are not started here and are left out.
SWIFT='
python3-swift|2.35.0-0ubuntu1|pool/main/s/swift/python3-swift_2.35.0-0ubuntu1_all.deb|4c0e623c8b5cbd8d19d7013ff39912d392d474e7b499058586269bacc75b6572
python3-eventlet|0.39.0-0ubuntu1|pool/main/p/python-eventlet/python3-eventlet_0.39.0-0ubuntu1_all.deb|cb55e168237b364809e74333085f1c039b351b15c11074b832c2fb708dae53f3
python3-greenlet|3.1.0-1build1|pool/main/p/python-greenlet/python3-greenlet_3.1.0-1build1_riscv64.deb|a367873c7742307210144fd6037a9ef27bbb3712c10b35b9a74d3acb3cdb6a82
libstdc++6|15-20250404-0ubuntu1|pool/main/g/gcc-15/libstdc++6_15-20250404-0ubuntu1_riscv64.deb|fdac784e1f3af22f3a6892991b74934a4a1eaa66bceb43e14d1375084bbb97c0
python3-dnspython|2.7.0-1ubuntu1|pool/main/d/dnspython/python3-dnspython_2.7.0-1ubuntu1_all.deb|f8e39c8fd61b2bc2d6d38489613f0283a97d6ba498ee2f59d04602736213a170
python3-netifaces|0.11.0-2build5|pool/main/n/netifaces/python3-netifaces_0.11.0-2build5_riscv64.deb|b56e60f6d15a00cc3b112ecd576e0bfebabf5d0afa582f2e57cb4af8a308774d
python3-xattr|0.10.1-1build1|pool/main/p/python-xattr/python3-xattr_0.10.1-1build1_riscv64.deb|ff0495c9ce24ad34241f9d1270b78ff6e6e81d741579b596c069271c8fbaa39b
python3-cffi-backend|1.17.1-2build2|pool/main/p/python-cffi/python3-cffi-backend_1.17.1-2build2_riscv64.deb|40babfdc3676e23a79e4e84995b951d6eaef1144cb9d41290b7ea35ede8d73f4
python3-pastedeploy|3.1-1|pool/main/p/pastedeploy/python3-pastedeploy_3.1-1_all.deb|fe8254c7f54cb816b435f73e58af52e9ac91518f241f2c506edae3ae6f9f2f41
python3-paste|3.10.1-1|pool/main/p/paste/python3-paste_3.10.1-1_all.deb|0f1eaa6e264cf484f51e240e79cd689ad3a00c77194def46aa34d9fd124e4344
'

fetch() {   # <url> <dest>
  curl -fsSL --retry 3 -o "$2.part" "$1" && mv "$2.part" "$2"
}
sha() { sha256sum "$1" | cut -d' ' -f1; }

LIST=$CORE
[ $WITH_TESTS = 1 ] && LIST="$LIST$TESTS"
[ $WITH_SWIFT = 1 ] && LIST="$LIST$SWIFT"
mkdir -p "$SYSROOT" "$DEBS" "$SYSROOT/.unpacked" "$SYSROOT/usr/bin" "$SYSROOT/usr/sbin" "$SYSROOT/usr/lib"
# merged-/usr layout (created by base-files on a real system): the ELF interpreter path /lib/ld-linux-... needs it
for d in bin sbin lib; do [ -e "$SYSROOT/$d" ] || ln -s "usr/$d" "$SYSROOT/$d"; done

if [ $VERIFY_INDEX = 1 ]; then
  I=$DEBS/index; mkdir -p "$I"
  fetch "$MIRROR/dists/$SUITE/InRelease" "$I/InRelease"
  gpgv --keyring /usr/share/keyrings/ubuntu-archive-keyring.gpg --output "$I/Release" "$I/InRelease" 2> "$I/gpgv.log" \
    || { cat "$I/gpgv.log" >&2; echo "InRelease signature check FAILED" >&2; exit 1; }
  echo "index: InRelease signature good ($(grep -m1 -oE 'Good signature from .*' "$I/gpgv.log"))"
  fetch "$MIRROR/dists/$SUITE/main/binary-riscv64/Packages.xz" "$I/Packages.xz"
  want=$(awk '/^SHA256:/{s=1;next} /^[^ ]/{s=0} s && $3=="main/binary-riscv64/Packages.xz"{print $1}' "$I/Release")
  [ -n "$want" ] && [ "$(sha "$I/Packages.xz")" = "$want" ] || { echo "Packages.xz does not match InRelease" >&2; exit 1; }
  echo "index: main/binary-riscv64/Packages.xz sha256 $want matches InRelease"
  xz -dc "$I/Packages.xz" > "$I/Packages"
  bad=0 n=0
  while IFS='|' read -r name ver path sum; do
    [ -n "$name" ] || continue
    n=$((n+1))
    got=$(awk -v p="$name" -v RS= -F'\n' '{ pk=""; v=""; f=""; s="";
            for(i=1;i<=NF;i++){ if($i ~ /^Package: /)pk=substr($i,10); else if($i ~ /^Version: /)v=substr($i,10);
              else if($i ~ /^Filename: /)f=substr($i,11); else if($i ~ /^SHA256: /)s=substr($i,9) }
            if(pk==p){ print v "|" f "|" s; exit } }' "$I/Packages")
    [ "$got" = "$ver|$path|$sum" ] || { echo "PIN MISMATCH $name: pinned $ver|$path|$sum, index $got" >&2; bad=1; }
  done <<< "$LIST"
  [ $bad = 0 ] || exit 1
  echo "index: all $n pins equal the signed $SUITE index (version, path, SHA256)"
fi

new=0 total=0
while IFS='|' read -r name ver path sum; do
  [ -n "$name" ] || continue
  total=$((total+1))
  deb=$DEBS/$(basename "$path")
  if [ ! -f "$deb" ] || [ "$(sha "$deb")" != "$sum" ]; then
    fetch "$MIRROR/$path" "$deb"
    [ "$(sha "$deb")" = "$sum" ] || { echo "SHA256 MISMATCH for $deb" >&2; exit 1; }
  fi
  # cross-check the control data of the file we are about to unpack against the pin
  [ "$(dpkg-deb -f "$deb" Package)" = "$name" ] && [ "$(dpkg-deb -f "$deb" Version)" = "$ver" ] \
    || { echo "control data of $deb is not $name $ver" >&2; exit 1; }
  if [ ! -f "$SYSROOT/.unpacked/$name.$sum" ]; then
    dpkg-deb -x "$deb" "$SYSROOT"
    : > "$SYSROOT/.unpacked/$name.$sum"
    new=$((new+1))
  fi
done <<< "$LIST"
# manifest: every pinned package that has been unpacked into this sysroot (by this or an earlier invocation)
MAN=$SYSROOT/MANIFEST.csv.new
echo "package,version,arch,sha256,deb,group" > "$MAN"
manifest_group() {   # <group name> <pin list>
  while IFS='|' read -r name ver path sum; do
    [ -n "$name" ] && [ -f "$SYSROOT/.unpacked/$name.$sum" ] || continue
    echo "$name,$ver,$(dpkg-deb -f "$DEBS/$(basename "$path")" Architecture),$sum,$(basename "$path"),$1" >> "$MAN"
  done <<< "$2"
}
manifest_group core "$CORE"; manifest_group tests "$TESTS"; manifest_group swift "$SWIFT"
for d in bin sbin lib; do
  [ -L "$SYSROOT/$d" ] || { echo "$SYSROOT/$d is no longer a symlink: a package is not merged-/usr" >&2; exit 1; }
done
mv "$MAN" "$SYSROOT/MANIFEST.csv"
[ -x "$SYSROOT/usr/bin/python3.13" ] && [ -e "$SYSROOT/lib/ld-linux-riscv64-lp64d.so.1" ] \
  || { echo "sysroot is incomplete (python3.13 or the ELF interpreter is missing)" >&2; exit 1; }
echo "sysroot $SYSROOT: $total packages verified, $new newly unpacked; manifest $SYSROOT/MANIFEST.csv"
