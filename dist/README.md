# Patches for the maintainers of gf-complete, jerasure and Ceph

* `gf-complete/`: for <https://github.com/ceph/gf-complete>, revision `a6862d10c9db`
* `jerasure/`: for <https://github.com/ceph/jerasure>, revision `de1739cc8483`; from `0008` on, with
  the patched gf-complete
* [`../ceph/`](../ceph): for <https://github.com/ceph/ceph>, revision `08f4d0f633c9`

In a clone at that revision, `git am --keep-cr <directory>/*.patch` makes a commit of each patch.
Its warning about CR LF is no error: the lines of gf-complete's manual end so. `patch -p1` works,
too. After every patch the library compiles and passes `make check`. All together they give
`gf-complete/` and `jerasure/` of this repository; `scripts/make_patches.sh` checks that.
