#!/usr/bin/env python3

# Copyright (c) FIRST and other WPILib contributors.
# Open Source Software; you can modify and/or share it under the terms of
# the WPILib BSD license file in the root directory of this project.

"""Generate CameraServer.json from CameraServer.json.in."""

import argparse
import tomllib
from pathlib import Path

script_dir = Path(__file__).resolve().parent
repo_root = script_dir.parent

opencv_version_placeholder = "@OPENCV_VERSION@"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--versions_file",
        help="Optional path to the Gradle version catalog",
        default=repo_root / "gradle" / "libs.versions.toml",
        type=Path,
    )
    parser.add_argument(
        "--template_file",
        help="Optional path to the vendordep template",
        default=script_dir / "CameraServer.json.in",
        type=Path,
    )
    parser.add_argument(
        "--output_file",
        help="Optional path to write the generated vendordep to",
        default=script_dir / "CameraServer.json",
        type=Path,
    )
    args = parser.parse_args()

    with args.versions_file.open("rb") as f:
        opencv_version = tomllib.load(f)["versions"]["opencv"]

    contents = args.template_file.read_text(encoding="utf-8").replace(
        opencv_version_placeholder, opencv_version
    )
    with args.output_file.open("w", encoding="utf-8", newline="\n") as f:
        f.write(contents)


if __name__ == "__main__":
    main()
