# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
#
# clang for riscv64 Linux with the baseline of the distributions, rv64gc. It is clang 18, unless the
# command line names another one with -DCMAKE_C_COMPILER.
set(CMAKE_SYSTEM_NAME Linux)
set(CMAKE_SYSTEM_PROCESSOR riscv64)
if(NOT CMAKE_C_COMPILER)
  set(CMAKE_C_COMPILER clang-18)
endif()
set(CMAKE_C_COMPILER_TARGET riscv64-linux-gnu)
set(CMAKE_C_FLAGS_INIT "--gcc-toolchain=/usr -march=rv64gc")
set(CMAKE_EXE_LINKER_FLAGS_INIT "-fuse-ld=lld-18 -static")
set(CMAKE_FIND_ROOT_PATH /usr/riscv64-linux-gnu)
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
