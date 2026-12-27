# Reference for the tests

`jerasure/` is upstream's library as this repository took it over: the files of
[ceph/jerasure](https://github.com/ceph/jerasure) at commit
`de1739cc8483696506829b52e7fda4f6bb195e6a` that are compiled into it, unchanged. `COPYING` is its
licence.

`jerasure_check` calls every function of both versions with the same arguments. For that, the build
compiles these files with the gf-complete of this repository, but without its vector kernels, and
puts `ref_` in front of all their symbols.
