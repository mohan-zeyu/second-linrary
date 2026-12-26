# Top-level GF-Complete AM file
# Distributes headers

SUBDIRS = src tools test examples
ACLOCAL_AMFLAGS = -I m4

include_HEADERS = include/gf_complete.h include/gf_method.h include/gf_rand.h include/gf_general.h
noinst_HEADERS = include/gf_cpu.h include/gf_int.h include/gf_rvv.h include/gf_w4.h include/gf_w8.h \
                 include/gf_w16.h include/gf_w32.h include/gf_w64.h

EXTRA_DIST = autogen.sh License.txt README.txt manual/gf-complete.html manual/style.css \
             manual/image1.png manual/image2.png manual/image3.png manual/image4.png \
             manual/image5.png manual/image6.png manual/image7.png

# display the output of failed TESTS after a failed make check
export VERBOSE = true
