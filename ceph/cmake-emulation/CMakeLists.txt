# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
#
# Builds jerasure and gf-complete for riscv64 with Ceph's own CMake code, taken from the files in
# ceph/upstream-files:
#   * cmake/modules/SIMDExt.cmake, which finds out what the compiler can do
#   * the block "if(NOT WITH_SYSTEM_JERASURE) ... endif()" of the file CMakeLists.txt in
#     src/erasure-code/jerasure
# The block is evaluated in a directory in which gf-complete/ and jerasure/ are links to sources, in
# the place of Ceph's submodules.  With CEPH_PATCHED=ON these are the libraries of this repository,
# and ceph/0001-*.patch is applied.  With OFF everything is as in Ceph today: no patch, and
# upstream's libraries from upstream/ (scripts/fetch_upstream.sh).  Test programs are linked with
# the resulting library jerasure_vendored.  ceph/check_build.py configures, builds and runs them.
cmake_minimum_required(VERSION 3.16)
project(ceph_jerasure_emulation C)

option(CEPH_PATCHED "the libraries and the patch of this repository; OFF: Ceph as it is" ON)
option(GF_DEBUG_CPU "let gf-complete print which SIMD instructions it has found" OFF)

get_filename_component(REPO "${CMAKE_CURRENT_SOURCE_DIR}/../.." ABSOLUTE)
set(CEPH_FILES "${REPO}/ceph/upstream-files")

include("${CEPH_FILES}/cmake_modules_SIMDExt.cmake")
message(STATUS "HAVE_RISCV=${HAVE_RISCV} HAVE_RISCV_RVV=${HAVE_RISCV_RVV}")
message(STATUS "SIMD_COMPILE_FLAGS=${SIMD_COMPILE_FLAGS}")

set(ceph_file "${CEPH_FILES}/src_erasure-code_jerasure_CMakeLists.txt")
if(CEPH_PATCHED)
  find_program(PATCH patch REQUIRED)
  file(GLOB patch_file "${REPO}/ceph/0001-*.patch")
  set(patched_file "${CMAKE_BINARY_DIR}/ceph_CMakeLists.txt")
  execute_process(
    COMMAND "${PATCH}" --quiet --fuzz=0 --output=${patched_file} ${ceph_file} ${patch_file}
    RESULT_VARIABLE failed)
  if(failed)
    message(FATAL_ERROR "${patch_file} does not apply to Ceph's CMakeLists.txt")
  endif()
  set(ceph_file "${patched_file}")
  set(LIBRARIES "${REPO}")
else()
  set(LIBRARIES "${REPO}/upstream")
endif()

file(READ "${ceph_file}" text)
string(FIND "${text}" "if(NOT WITH_SYSTEM_JERASURE)" first)
string(FIND "${text}" "# ec_jerasure plugin" last)
math(EXPR length "${last} - ${first}")
string(SUBSTRING "${text}" ${first} ${length} vendored_block)

set(directory "${CMAKE_BINARY_DIR}/ceph_src_erasure-code_jerasure")
file(MAKE_DIRECTORY "${directory}")
file(CREATE_LINK "${LIBRARIES}/gf-complete" "${directory}/gf-complete" SYMBOLIC)
file(CREATE_LINK "${LIBRARIES}/jerasure" "${directory}/jerasure" SYMBOLIC)
file(WRITE "${directory}/CMakeLists.txt" "${vendored_block}")

# what src/erasure-code/CMakeLists.txt does before add_subdirectory(jerasure)
include_directories(SYSTEM
  "${LIBRARIES}/jerasure/include" "${LIBRARIES}/gf-complete/include")
if(GF_DEBUG_CPU)
  add_compile_definitions(DEBUG_CPU_DETECTION)
endif()
add_subdirectory("${directory}" jerasure)

# The programs also need create_gf_from_argv() and jerasure's timing.c, which Ceph leaves out.
add_library(test_support STATIC
  "${LIBRARIES}/gf-complete/src/gf_method.c" "${LIBRARIES}/jerasure/src/timing.c")

add_executable(reed_sol_test_gf "${LIBRARIES}/jerasure/Examples/reed_sol_test_gf.c")
target_link_libraries(reed_sol_test_gf test_support jerasure_vendored m)

# gf_unit.c includes the file that configure makes
file(WRITE "${CMAKE_BINARY_DIR}/autoconf/config.h" "/* empty */\n")
add_executable(gf_unit "${LIBRARIES}/gf-complete/test/gf_unit.c")
target_include_directories(gf_unit PRIVATE "${CMAKE_BINARY_DIR}/autoconf")
target_link_libraries(gf_unit test_support jerasure_vendored)

add_executable(jerasure_bench "${REPO}/bench/jerasure_bench.c")
target_link_libraries(jerasure_bench jerasure_vendored)

if(CEPH_PATCHED) # upstream's gf-complete does not have all that it asks for
  add_executable(gf_region_check "${REPO}/tests/gf_region_check.c")
  target_link_libraries(gf_region_check test_support jerasure_vendored)
endif()
