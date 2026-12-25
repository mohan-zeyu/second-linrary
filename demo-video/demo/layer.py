# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""The Fourier transform in one layer of a vision model: PyTorch with the extension against NumPy."""

import numpy
import torch

torch.ops.load_library("./fft_plugin.so")
torch.manual_seed(1)
x = torch.randn(4, 14, 14, 384)  # images, two axes of 14 patches, channels; float32
y = torch.fft.rfft2(x, dim=(1, 2)).numpy()
z = numpy.fft.rfft2(x.double(), axes=(1, 2))
print(f"largest difference from NumPy {abs(y - z).max() / abs(z).max():.1e}")
