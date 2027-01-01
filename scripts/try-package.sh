#!/usr/bin/env bash
# Skill or Skip
# Copyright (c) 2026 Kirk Clarke
# https://github.com/kclarkedesign/skill-or-skip | https://www.youtube.com/@kirkclarkebuilds
# SPDX-License-Identifier: MIT
# Installs the wheel in dist/ into a throwaway environment and does a practice run from another folder,
# the way someone who got it from PyPI would. No model is called.
set -euo pipefail
wheel=$(cd dist && echo "$PWD"/*.whl)
command -v cygpath >/dev/null && wheel=$(cygpath -m "$wheel")
cd "$(mktemp -d)"
try() { uvx --from "$wheel" skill-or-skip "$@"; }
try --version
try example
mkdir my-skill
printf -- '---\nname: my-skill\ndescription: Use for every piece of writing.\n---\nWrite short sentences.\n' > my-skill/SKILL.md
try scan my-skill
try run --skill my-skill --tests my-skill.tests.json --models dry-run:a dry-run:b --out first
try grade first --judge dry-run:judge
try report first
grep -q "by Kirk Clarke" first/report.html
echo "The package works."
