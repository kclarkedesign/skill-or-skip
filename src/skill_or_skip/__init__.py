# Skill or Skip
# Copyright (c) 2026 Kirk Clarke
# https://github.com/kclarkedesign/skill-or-skip | https://www.youtube.com/@kirkclarkebuilds
# SPDX-License-Identifier: MIT
"""Test AI skills before you install them."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("skill-or-skip")  # set from the git tag at build time (see pyproject.toml)
except PackageNotFoundError:  # running from a copy of the repo that was never installed
    __version__ = "0.0.0"
