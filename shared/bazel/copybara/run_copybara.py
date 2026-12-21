#!/usr/bin/env python
"""
Syncs the RobotPy code between allwpilib and mostrobotpy with copybara (see copy.bara.sky).

Both directions work in fresh clones under --work_dir. Copybara commits to a sync branch in a clone
of the destination's main, which is then force pushed to --push_repo (e.g. your fork), if given.
"""

import argparse
import dataclasses
import json
import pathlib
import re
import subprocess
import tempfile
import tomllib
import urllib.request

# Any artifact published by the allwpilib Gradle build works for checking a version exists
MAVEN_METADATA_PATH = "org/wpilib/wpiutil/wpiutil-cpp/maven-metadata.xml"

# Commits made by copybara are committed by the bot (the author is still the original author).
# The noreply email links the commits to the robotpy-bot GitHub account
COMMITTER_NAME = "robotpy-bot"
COMMITTER_EMAIL = "61093798+robotpy-bot@users.noreply.github.com"

# Branches copybara commits to in the destination clone. Must match the push branches in
# copy.bara.sky
ALLWPILIB_TO_MOSTROBOTPY_BRANCH = "copybara_allwpilib_to_mostrobotpy"
MOSTROBOTPY_TO_ALLWPILIB_BRANCH = "copybara_mostrobotpy_to_allwpilib"

# --method choices for allwpilib -> mostrobotpy, and the copy.bara.sky workflow each one runs.
# See the comments on those workflows for the tradeoffs
ALLWPILIB_TO_MOSTROBOTPY_WORKFLOWS = {
    # One commit, 3-way merged so mostrobotpy-only edits survive
    "squash": "allwpilib_to_mostrobotpy",
    # One commit per allwpilib PR, overwriting mostrobotpy's copy of the synced files. Only use
    # right after a mostrobotpy -> allwpilib sync has landed
    "iterative": "allwpilib_to_mostrobotpy_iterative",
}

# The repositories synced between (the origin urls in copy.bara.sky)
MOSTROBOTPY_REPO = "https://github.com/robotpy/mostrobotpy.git"
ALLWPILIB_REPO = "https://github.com/wpilibsuite/allwpilib.git"

REPO_ROOT = (pathlib.Path(__file__).parent / "../../..").resolve()


@dataclasses.dataclass
class CopybaraConfig:
    # Where to push the sync branches, e.g. your forks
    mostrobotpy_fork_repo: str | None = None
    allwpilib_fork_repo: str | None = None


def run_copybara(
    workflow: str,
    source_ref: str | None,
    destination_clone: pathlib.Path,
    last_rev: str | None,
    force: bool,
    verbose: bool,
):
    """
    Runs a copybara workflow, which commits to its push branch in the destination clone.
    source_ref is the origin revision to migrate, as "<url> <ref>" to read it from somewhere other
    than the url in copy.bara.sky. Defaults to the head of the workflow's origin ref
    """
    args = [
        "bazel",
        "run",
        "//:copybara",
        "--",
        "migrate",
        str(REPO_ROOT / "copy.bara.sky"),
        workflow,
    ]
    if source_ref:
        args.append(source_ref)
    args += [
        "--git-destination-url",
        destination_clone.as_uri(),
        "--git-destination-non-fast-forward",
        "--git-committer-name",
        COMMITTER_NAME,
        "--git-committer-email",
        COMMITTER_EMAIL,
    ]

    if last_rev:
        args += ["--last-rev", last_rev]
    if force:
        args.append("--force")
    if verbose:
        args.append("--verbose")

    subprocess.check_call(args, cwd=REPO_ROOT)


def is_development_version(version: str) -> bool:
    # Release versions are exactly a tag, development ones have the -<count>-g<hash> suffix
    return re.search(r"-\d+-g[0-9a-f]+$", version) is not None


def get_artifactory_path(is_development_build: bool) -> str:
    artifactory_path = "https://frcmaven.wpi.edu/artifactory/"
    if is_development_build:
        artifactory_path += "development"
    else:
        artifactory_path += "release"
    return artifactory_path


def verify_published(wpilib_bin_version: str, is_development_build: bool):
    url = f"{get_artifactory_path(is_development_build)}/{MAVEN_METADATA_PATH}"
    with urllib.request.urlopen(url) as f:
        metadata = f.read().decode()
    if f"<version>{wpilib_bin_version}</version>" not in metadata:
        raise RuntimeError(f"wpilib version {wpilib_bin_version} is not in {url}")


def update_mostrobotpy_rdev(
    mostrobotpy_clone: pathlib.Path,
    wpilib_bin_version: str,
    mrclib_version: str,
    is_development_build: bool,
):
    rdev_file = mostrobotpy_clone / "rdev.toml"
    contents = rdev_file.read_text()

    artifactory_path = get_artifactory_path(is_development_build)

    contents = re.sub(
        'wpilib_bin_version = ".*"',
        f'wpilib_bin_version = "{wpilib_bin_version}"',
        contents,
    )
    contents = re.sub(
        'mrclib_bin_version = ".*"',
        f'mrclib_bin_version = "{mrclib_version}"',
        contents,
    )
    contents = re.sub(
        'wpilib_bin_url = ".*"', f'wpilib_bin_url = "{artifactory_path}"', contents
    )
    contents = re.sub(
        'mrclib_bin_url = ".*"', f'mrclib_bin_url = "{artifactory_path}"', contents
    )

    rdev_file.write_text(contents)


def commit_all(repo: pathlib.Path, message: str):
    """Commits every change in repo, if there are any"""
    subprocess.check_call(["git", "add", "-A"], cwd=repo)
    if subprocess.call(["git", "diff", "--cached", "--quiet"], cwd=repo) != 0:
        subprocess.check_call(["git", "commit", "-m", message], cwd=repo)


def push(clone_dir: pathlib.Path, branch: str, push_repo: str | None):
    if push_repo:
        subprocess.check_call(
            ["git", "push", "--force", push_repo, f"{branch}:{branch}"], cwd=clone_dir
        )
    else:
        print(f"Left the result on branch {branch} in {clone_dir}")


def allwpilib_to_mostrobotpy(args: argparse.Namespace, work_dir: pathlib.Path):
    allwpilib_clone = work_dir / "allwpilib"
    subprocess.check_call(["git", "clone", args.allwpilib_repo, allwpilib_clone])
    subprocess.check_call(
        ["git", "checkout", "--detach", args.allwpilib_ref], cwd=allwpilib_clone
    )
    sha = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=allwpilib_clone, text=True
    ).strip()

    # The wpilib version plugin publishes `git describe` (with a 9 character hash) without the
    # leading 'v', e.g. 2027.1-1.0-beta-12-g9e227bd4c, or exactly the tag for a release
    wpilib_bin_version = (
        subprocess.check_output(
            ["git", "describe", "--tags", "--match", "v*", "--abbrev=9", "HEAD"],
            cwd=allwpilib_clone,
            text=True,
        )
        .strip()
        .removeprefix("v")
    )
    is_development_build = is_development_version(wpilib_bin_version)
    verify_published(wpilib_bin_version, is_development_build)

    with (allwpilib_clone / "gradle/libs.versions.toml").open("rb") as f:
        mrclib_version = tomllib.load(f)["versions"]["mrclib"]

    print(
        f"Syncing allwpilib {sha} (wpilib {wpilib_bin_version}, mrclib {mrclib_version})"
    )

    mostrobotpy_clone = work_dir / "mostrobotpy"
    subprocess.check_call(["git", "clone", args.mostrobotpy_repo, mostrobotpy_clone])

    run_copybara(
        ALLWPILIB_TO_MOSTROBOTPY_WORKFLOWS[args.method],
        f"{allwpilib_clone.as_uri()} {sha}",
        mostrobotpy_clone,
        args.last_rev,
        args.force,
        args.verbose,
    )

    subprocess.check_call(
        ["git", "checkout", ALLWPILIB_TO_MOSTROBOTPY_BRANCH], cwd=mostrobotpy_clone
    )
    update_mostrobotpy_rdev(
        mostrobotpy_clone, wpilib_bin_version, mrclib_version, is_development_build
    )
    commit_all(mostrobotpy_clone, "Updated dependencies")

    # Run black
    subprocess.check_call(["black", "."], cwd=mostrobotpy_clone)
    commit_all(mostrobotpy_clone, "Run black")

    push(mostrobotpy_clone, ALLWPILIB_TO_MOSTROBOTPY_BRANCH, args.push_repo)


def mostrobotpy_to_allwpilib(args: argparse.Namespace, work_dir: pathlib.Path):
    allwpilib_clone = work_dir / "allwpilib"
    subprocess.check_call(["git", "clone", args.allwpilib_repo, allwpilib_clone])

    # mostrobotpy's main. Only name the repository if it isn't the one in copy.bara.sky
    source_ref = None
    if args.mostrobotpy_repo != MOSTROBOTPY_REPO:
        source_ref = f"{args.mostrobotpy_repo} main"

    run_copybara(
        "mostrobotpy_to_allwpilib",
        source_ref,
        allwpilib_clone,
        args.last_rev,
        args.force,
        args.verbose,
    )

    push(allwpilib_clone, MOSTROBOTPY_TO_ALLWPILIB_BRANCH, args.push_repo)


def load_user_config() -> CopybaraConfig:
    user_config_file = pathlib.Path(__file__).parent / ".copybara.json"
    if user_config_file.exists():
        print(f"Loading user config from '{user_config_file}'")
        json_config = json.loads(user_config_file.read_text())
    else:
        print(
            f"No user config present at '{user_config_file}', no defaults will be loaded"
        )
        json_config = {}

    known_fields = {field.name for field in dataclasses.fields(CopybaraConfig)}
    for key in json_config.keys() - known_fields:
        print(f"Ignoring unused user config setting '{key}'")

    return CopybaraConfig(
        **{key: value for key, value in json_config.items() if key in known_fields}
    )


def main():
    user_config = load_user_config()

    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(
        dest="migration", required=True, help="Available commands"
    )

    parser.add_argument("--force", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument(
        "--last_rev",
        help="Origin revision that was last migrated. Only needed if copybara cannot find the RevId label in the destination history",
    )
    parser.add_argument(
        "--work_dir",
        help="Directory for the clones. Defaults to a temporary directory that is deleted afterwards",
    )
    parser.add_argument(
        "--mostrobotpy_repo",
        default=MOSTROBOTPY_REPO,
        help="mostrobotpy repository to sync with (its main branch), e.g. a fork for testing",
    )
    parser.add_argument(
        "--allwpilib_repo",
        default=ALLWPILIB_REPO,
        help="allwpilib repository to sync with (its main branch), e.g. a fork for testing",
    )

    # allwpilib -> mostrobotpy
    allwpilib_to_mostrobotpy_parser = subparsers.add_parser(
        "allwpilib_to_mostrobotpy",
        help="Pushes changes from the allwpilib mirror to mostrobotpy",
    )
    allwpilib_to_mostrobotpy_parser.add_argument(
        "--allwpilib_ref",
        required=True,
        help="allwpilib commit or tag to sync. Its wpilib build must already be published",
    )
    allwpilib_to_mostrobotpy_parser.add_argument(
        "--method",
        choices=ALLWPILIB_TO_MOSTROBOTPY_WORKFLOWS.keys(),
        default="squash",
        help="squash: one 3-way merged commit (default). iterative: one commit per allwpilib PR, "
        "overwriting mostrobotpy's copy of the synced files; only use right after a "
        "mostrobotpy -> allwpilib sync has landed",
    )
    allwpilib_to_mostrobotpy_parser.add_argument(
        "--push_repo",
        default=user_config.mostrobotpy_fork_repo,
        help="Repository to force push the sync branch to, e.g. your mostrobotpy fork. "
        "Without one, the result is only left in the clone",
    )

    # mostrobotpy -> allwpilib
    mostrobotpy_to_allwpilib_parser = subparsers.add_parser(
        "mostrobotpy_to_allwpilib",
        help="Pulls changes from the mostrobotpy source of truth to this mirror",
    )
    mostrobotpy_to_allwpilib_parser.add_argument(
        "--push_repo",
        default=user_config.allwpilib_fork_repo,
        help="Repository to force push the sync branch to, e.g. your allwpilib fork. "
        "Without one, the result is only left in the clone",
    )

    args = parser.parse_args()

    if args.migration == "allwpilib_to_mostrobotpy":
        migrate = allwpilib_to_mostrobotpy
    elif args.migration == "mostrobotpy_to_allwpilib":
        migrate = mostrobotpy_to_allwpilib
    else:
        raise RuntimeError(f"Unexpected migration {args.migration}")

    if args.work_dir:
        work_dir = pathlib.Path(args.work_dir).resolve()
        work_dir.mkdir(parents=True, exist_ok=True)
        migrate(args, work_dir)
    else:
        with tempfile.TemporaryDirectory(prefix="copybara_") as tmp:
            migrate(args, pathlib.Path(tmp))


if __name__ == "__main__":
    main()
