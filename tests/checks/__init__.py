# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""The checks of tests/run.py: which programs run in which situations, and what must come out."""

from .base import Check
from .gf_complete import (
    ExhaustiveMultipliers,
    GfUnit,
    KernelChoice,
    RegionFunctions,
    RegionKernels,
)
from .jerasure import EncoderDecoder, JerasureExamples, JerasureUpstream, MixedVersions, Threads
from .oracles import IsalOracle, LiberasurecodeOracle
from .robustness import Robustness

# In the order in which they run.
CHECKS: dict[str, Check] = {
    check.name: check
    for check in (
        RegionKernels(),
        ExhaustiveMultipliers(),
        RegionFunctions(),
        KernelChoice(),
        GfUnit(),
        JerasureUpstream(),
        JerasureExamples(),
        EncoderDecoder(),
        MixedVersions(),
        IsalOracle(),
        LiberasurecodeOracle(),
        Robustness(),
        Threads(),
    )
}
