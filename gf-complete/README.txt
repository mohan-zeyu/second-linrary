This is GF-Complete, Revision 1.03.   January 1, 2015.

Authors: James S. Plank (University of Tennessee)
         Ethan L. Miller (UC Santa Cruz)
         Kevin M. Greenan (Box)
         Benjamin A. Arnold (University of Tennessee)
         John A. Burnum (University of Tennessee)
         Adam W. Disney (University of Tennessee,
         Allen C. McBride (University of Tennessee)

The user's manual is in the file manual/gf-complete.html.

The online home for GF-Complete is:

  - http://jerasure.org/jerasure/gf-complete

To compile, do:

   ./autogen.sh
   ./configure
   make
   make check
   sudo make install

autogen.sh needs autoconf, automake and libtool.  Leave it out if there is a
file "configure" already, as in the archives that "make dist" makes.
"make check" is optional.
