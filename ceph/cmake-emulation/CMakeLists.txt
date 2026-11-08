# Ceph CMake emulation for the vendored jerasure/gf-complete build on riscv64.
#
# Runs Ceph's own build logic, not a re-implementation of it:
#   * cmake/modules/SIMDExt.cmake from ceph main (sets HAVE_RISCV, HAVE_RISCV_RVV, SIMD_COMPILE_FLAGS)
#   * the "if(NOT WITH_SYSTEM_JERASURE) ... endif()" block of src/erasure-code/jerasure/CMakeLists.txt,
#     either as in ceph main (CEPH_PATCHED=OFF) or with ceph/0001-*.patch applied (CEPH_PATCHED=ON),
#     extracted verbatim at configure time and evaluated in a directory whose gf-complete/ and
#     jerasure/ entries point at this repository's sources (= the submodule bump).
# and links test programs against the resulting jerasure_vendored static library.
cmake_minimum_required(VERSION 3.16)
project(ceph_jerasure_emulation C)
option(CEPH_PATCHED "use the patched Ceph jerasure CMakeLists.txt" ON)
option(GF_DEBUG_CPU "build gf-complete with DEBUG_CPU_DETECTION (prints the detected SIMD)" OFF)
get_filename_component(REPO "${CMAKE_CURRENT_SOURCE_DIR}/../.." ABSOLUTE)
set(CEPH_FILES "${REPO}/ceph/upstream-files")

include("${CEPH_FILES}/cmake_modules_SIMDExt.cmake")
message(STATUS "SIMDExt: HAVE_RISCV=${HAVE_RISCV} HAVE_RISCV_RVV=${HAVE_RISCV_RVV} SIMD_COMPILE_FLAGS=${SIMD_COMPILE_FLAGS}")

if(CEPH_PATCHED)
  file(READ "${CEPH_FILES}/src_erasure-code_jerasure_CMakeLists.txt.patched" ceph_cml)
else()
  file(READ "${CEPH_FILES}/src_erasure-code_jerasure_CMakeLists.txt" ceph_cml)
endif()
string(FIND "${ceph_cml}" "if(NOT WITH_SYSTEM_JERASURE)" b)
string(FIND "${ceph_cml}" "# ec_jerasure plugin" e)
math(EXPR len "${e} - ${b}")
string(SUBSTRING "${ceph_cml}" ${b} ${len} vendored_block)

set(jd "${CMAKE_BINARY_DIR}/ceph_src_erasure-code_jerasure")
file(MAKE_DIRECTORY "${jd}")
file(CREATE_LINK "${REPO}/gf-complete" "${jd}/gf-complete" SYMBOLIC)
file(CREATE_LINK "${REPO}/jerasure" "${jd}/jerasure" SYMBOLIC)
file(WRITE "${jd}/CMakeLists.txt" "# extracted verbatim from Ceph's src/erasure-code/jerasure/CMakeLists.txt\n${vendored_block}")

# what src/erasure-code/CMakeLists.txt does before add_subdirectory(jerasure)
include_directories(SYSTEM "${REPO}/jerasure/include" "${REPO}/gf-complete/include")
if(GF_DEBUG_CPU)
  add_compile_definitions(DEBUG_CPU_DETECTION)
endif()
add_subdirectory("${jd}" jerasure)

# The test programs also need create_gf_from_argv() (gf_method.c) and jerasure's timing.c, which Ceph
# does not put into jerasure_vendored; they go into a separate helper library, Ceph's target is untouched.
add_library(test_support STATIC "${REPO}/gf-complete/src/gf_method.c" "${REPO}/jerasure/src/timing.c")
foreach(t reed_sol_test_gf reed_sol_time_gf)
  add_executable(${t} "${REPO}/jerasure/Examples/${t}.c")
  target_link_libraries(${t} test_support jerasure_vendored m)
endforeach()
file(WRITE "${CMAKE_BINARY_DIR}/autoconf/config.h" "/* gf_unit.c includes autoconf's config.h; nothing in it is needed */\n")
add_executable(gf_unit "${REPO}/gf-complete/test/gf_unit.c")
target_include_directories(gf_unit PRIVATE "${CMAKE_BINARY_DIR}/autoconf")
target_link_libraries(gf_unit test_support jerasure_vendored)
add_executable(jerasure_bench "${REPO}/bench/jerasure_bench.c")
target_link_libraries(jerasure_bench jerasure_vendored)
add_executable(gf_region_check "${REPO}/tests/gf_region_check.c")
target_include_directories(gf_region_check PRIVATE "${REPO}/gf-complete/src")
target_link_libraries(gf_region_check test_support jerasure_vendored)
