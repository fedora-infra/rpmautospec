"""End-to-end consistency of %autorelease -z across all ways the release is computed.

The history walk (PkgHistoryProcessor), the %autorelease macro from rpm_macros.d fed with the
numbers build tooling injects, and the template baked into processed spec files must all agree.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

from rpmautospec.pkg_history import PkgHistoryProcessor
from rpmautospec.subcommands.process_distgit import do_process_distgit
from rpmautospec.subcommands.release import do_calculate_release_number_and_z_base

from ..common import SPEC_FILE_TEMPLATE, create_commit

MACROS_FILE = Path(__file__).parent.parent.parent / "rpm_macros.d" / "macros.rpmautospec"

pytestmark = pytest.mark.skipif(
    not (shutil.which("rpm") and shutil.which("rpmspec")), reason="rpm and rpmspec are required"
)

# (macro arguments, commit message)
HISTORY = (
    # first commit is the root commit made by the fixture
    ("", "Did something!"),
    ("-z", "Start using -z"),
    ("-z", "Hotfix\n\n[bump release: 100]"),
    ("-z", "Did something!"),
    ("-z", "Did something else!"),
    ("", "Drop -z"),
)


def _expand_injected(macro_text: str, release_number: int, z_base: int) -> str:
    """Expand the macro file's %autorelease with the numbers build tooling would inject."""
    return (
        subprocess.check_output(
            (
                "rpm",
                "--macros",
                str(MACROS_FILE),
                "--define",
                f"_rpmautospec_release_number {release_number}",
                "--define",
                f"_rpmautospec_release_number_z_base {z_base}",
                "--eval",
                macro_text,
            )
        )
        .decode("UTF-8")
        .strip()
    )


def _expand_baked(specfile: Path, target: Path) -> str:
    """Process the spec file and let rpm parse its baked %autorelease template."""
    do_process_distgit(specfile, target)
    return (
        subprocess.check_output(
            (
                "rpmspec",
                "-q",
                "--srpm",
                "--undefine",
                "dist",
                "--qf",
                "%{release}",
                str(target),
            ),
            stderr=subprocess.PIPE,
        )
        .decode("UTF-8")
        .strip()
    )


@pytest.mark.repo_config(uses_rpmautospec=True, converted=False, add_commit=False)
@pytest.mark.parametrize("extra_flags", ("", "-b 5", "-e foo", "-p"), ids=lambda f: f or "plain")
def test_autorelease_z_walk_macros_and_baked_template_agree(
    extra_flags, repo, repopath, specfile, tmp_path
):
    # The root commit (plain %autorelease) is created by the `repo` fixture.
    for step, (flags, message) in enumerate(HISTORY, start=1):
        macro_text = f"%{{autorelease {flags} {extra_flags}}}"
        specfile.write_text(
            SPEC_FILE_TEMPLATE.format(
                version="Version: 1.0",
                release=f"Release: {macro_text}",
                prep="%prep",
                changelog="%changelog\n",
            )
        )
        create_commit(repo, message=message)

        processor = PkgHistoryProcessor(repopath)
        walk_release = processor.run(visitors=(processor.release_number_visitor,))[
            "release-complete"
        ]

        release_number, z_base = do_calculate_release_number_and_z_base(repopath)
        injected = _expand_injected(macro_text, release_number, z_base)
        baked = _expand_baked(specfile, tmp_path / f"baked-{step}.spec")

        assert "-" not in injected, f"step {step}: negative number in {injected!r}"
        assert "-" not in baked, f"step {step}: negative number in {baked!r}"
        assert injected == walk_release, f"step {step}: injected macros disagree with the walk"
        assert baked == walk_release, f"step {step}: baked template disagrees with the walk"
