#!/usr/bin/env python3

"""Generate the pybind11 type casters for the C++ units headers.

Each units header gets a units_<name>_type_caster.h, which maps its units to the
names in wpimath.units. New units also need to be added to wpimath/units.py and
to the export_type_casters headers in pyproject.toml.
"""

import argparse
import os
import re
from pathlib import Path

# UNIT_ADD(category, singular, plural, ...), which can be split over multiple lines
UNIT_ADD_RE = re.compile(
    r"^UNIT_ADD(_WITH_METRIC_PREFIXES)?\(\s*\w+,\s*(\w+),\s*(\w+),", re.MULTILINE
)

# The macro adds more prefixes than this, but wpimath.units only has these
METRIC_PREFIXES = ("nano", "micro", "milli", "kilo")
EXTRA_METRIC_PREFIXES = {"meter": ("centi",)}

# Defines the macros instead of using them
EXCLUDED_HEADERS = {"base.hpp"}

# (header, singular) of units whose names are ambiguous in wpi::units
EXCLUDED_UNITS = {
    ("torque.hpp", "foot_pound"),  # Also an energy unit
}


def find_units(contents: str) -> list[tuple[str, str]]:
    """Returns the (singular, plural) names of the units added by a header."""
    names = []
    for m in UNIT_ADD_RE.finditer(contents):
        metric_prefixes, single, plural = m.groups()
        names.append((single, plural))
        if metric_prefixes:
            prefixes = METRIC_PREFIXES + EXTRA_METRIC_PREFIXES.get(single, ())
            names += [(f"{p}{single}", f"{p}{plural}") for p in prefixes]
    return names


def generate_type_caster(header_name: str, names: list[tuple[str, str]]) -> str:
    out = f"""#pragma once

#include "wpi/units/{header_name}"

namespace pybind11 {{
namespace detail {{
"""

    for single, plural in names:
        for cpp_type in (f"{single}_t", plural):
            out += f"""template <> struct handle_type_name<wpi::units::{cpp_type}> {{
  static constexpr auto name = _("wpimath.units.{plural}");
}};

"""

    out += """} // namespace detail
} // namespace pybind11

#include "_units_base_type_caster.h"
"""
    return out


def main():
    repo_root = Path(
        os.environ.get("BUILD_WORKSPACE_DIRECTORY", Path(__file__).resolve().parents[5])
    )

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--units_directory",
        help="Optional directory containing the C++ units headers",
        default=repo_root / "wpimath/src/main/native/include/wpi/units",
        type=Path,
    )
    parser.add_argument(
        "--output_directory",
        help="Optional output directory for the type casters",
        default=repo_root / "wpimath/src/main/python/wpimath/_impl/src/type_casters",
        type=Path,
    )
    args = parser.parse_args()

    headers = sorted(args.units_directory.glob("*.hpp"))
    if not headers:
        parser.error(f"no units headers found in {args.units_directory}")

    args.output_directory.mkdir(parents=True, exist_ok=True)
    for header in headers:
        if header.name in EXCLUDED_HEADERS:
            continue

        names = [
            (single, plural)
            for single, plural in find_units(header.read_text(encoding="utf-8"))
            if (header.name, single) not in EXCLUDED_UNITS
        ]
        if not names:
            continue

        output_file = args.output_directory / f"units_{header.stem}_type_caster.h"
        with output_file.open("w", encoding="utf-8", newline="\n") as f:
            f.write(generate_type_caster(header.name, names))


if __name__ == "__main__":
    main()
