"""Production parity of the Dashboard runtime: theme config and Streamlit version.

Two defects this guards, both invisible to every other test because they live in the
packaging rather than in the code:

* the image had no ``/app/.streamlit/config.toml`` -- the repo's theme config was never
  copied, so the deployed Dashboard fell back to Streamlit's built-in theme and rendered
  differently from local while the whole suite stayed green;
* Streamlit was declared as a range, so local, CI and the image each resolved whatever
  build was current when they were installed.

These assertions read the packaging declarations the way Docker and pip read them --
comments stripped, instructions parsed -- so a change that only edits a comment cannot
make them pass, and a change that widens the COPY back to the directory cannot either.
"""

import re
import subprocess
import tomllib
from pathlib import Path

import pytest

# Packaging/deployment wiring, no network and no Docker daemon required.
pytestmark = pytest.mark.integration_api

ROOT = Path(__file__).resolve().parents[2]
DOCKERFILE = ROOT / "Dockerfile"
PYPROJECT = ROOT / "pyproject.toml"
STREAMLIT_CONFIG = ROOT / ".streamlit" / "config.toml"

# The one Streamlit build local, CI and the production image must all resolve to. Written
# out here rather than read from pyproject: this is the assertion, not the subject.
PINNED_STREAMLIT = "streamlit==1.62.0"


def _dockerfile_instructions() -> list[tuple[str, str]]:
    """Parse the Dockerfile into (instruction, arguments), as Docker itself would.

    Comment lines and blank lines are dropped and line continuations are joined, so a
    commented-out or merely mentioned COPY is not visible to any assertion below.
    """
    joined: list[str] = []
    buffer = ""
    for raw_line in DOCKERFILE.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.endswith("\\"):
            buffer += line[:-1].strip() + " "
            continue
        joined.append((buffer + line).strip())
        buffer = ""
    if buffer:
        joined.append(buffer.strip())

    instructions: list[tuple[str, str]] = []
    for line in joined:
        instruction, _, arguments = line.partition(" ")
        instructions.append((instruction.upper(), arguments.strip()))
    return instructions


def _copy_sources() -> list[list[str]]:
    """Every COPY's source arguments (the last argument is the destination)."""
    sources = []
    for instruction, arguments in _dockerfile_instructions():
        if instruction != "COPY":
            continue
        parts = [part for part in arguments.split() if not part.startswith("--")]
        if len(parts) >= 2:
            sources.append(parts[:-1])
    return sources


def _copy_destination_for(source: str) -> str | None:
    for instruction, arguments in _dockerfile_instructions():
        if instruction != "COPY":
            continue
        parts = [part for part in arguments.split() if not part.startswith("--")]
        if len(parts) >= 2 and source in parts[:-1]:
            return parts[-1]
    return None


def _dockerignore_patterns() -> list[str]:
    return [
        line.strip()
        for line in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


# --- theme config reaches the image ---------------------------------------------------


def test_streamlit_theme_config_is_copied_into_the_image():
    """The exact defect: the deployed Dashboard had no theme config at all.

    Asserted through the destination path the container reads, not through the presence
    of the word "streamlit" somewhere in the Dockerfile.
    """
    destination = _copy_destination_for(".streamlit/config.toml")

    assert destination is not None, (
        "Dockerfile has no COPY of .streamlit/config.toml; the Dashboard container will "
        "fall back to Streamlit's default theme and render differently from local."
    )
    # WORKDIR is /app, so './.streamlit/config.toml' and '/app/.streamlit/config.toml' are
    # the same file. Both spellings are accepted; anything else is not that file.
    assert destination in {
        "./.streamlit/config.toml",
        "/app/.streamlit/config.toml",
        ".streamlit/config.toml",
    }, f"config.toml is copied to {destination!r}, not to /app/.streamlit/config.toml"


def test_the_copied_config_file_exists_and_carries_the_theme():
    """A COPY of a path that does not exist fails the build; assert the source is real."""
    assert STREAMLIT_CONFIG.is_file()

    config = tomllib.loads(STREAMLIT_CONFIG.read_text(encoding="utf-8"))
    # Not asserting the value -- which font weight is a design choice. Asserting that the
    # file is a real Streamlit theme config, so copying it actually changes rendering.
    assert "theme" in config and config["theme"], (
        ".streamlit/config.toml carries no [theme] table, so copying it into the image "
        "would not change how the Dashboard renders."
    )


def test_dockerignore_does_not_exclude_the_copied_config():
    """A .dockerignore entry would make the COPY above fail at build time."""
    patterns = _dockerignore_patterns()

    for pattern in patterns:
        normalised = pattern.rstrip("/")
        assert normalised not in {".streamlit", ".streamlit/config.toml"}, (
            f".dockerignore excludes {pattern!r}, which makes "
            "'COPY .streamlit/config.toml' fail the image build."
        )


# --- and nothing else from that directory does ----------------------------------------


def test_the_streamlit_directory_is_never_copied_wholesale():
    """Streamlit reads secrets from .streamlit/secrets.toml, beside the config file.

    Copying the directory would bake that file into the published image the day anyone
    creates one, so the config file has to be named individually. This is the assertion
    that keeps the fix above from being "fixed" by widening the COPY.
    """
    for sources in _copy_sources():
        for source in sources:
            assert source.rstrip("/") != ".streamlit", (
                "Dockerfile copies the whole .streamlit directory. Copy "
                ".streamlit/config.toml by name instead: the directory is also where "
                "Streamlit reads secrets.toml from."
            )
            assert not source.startswith(".streamlit/*"), (
                "A glob over .streamlit would pick up secrets.toml; name config.toml."
            )


def test_no_streamlit_secrets_file_is_tracked_by_git():
    """The repo must not *carry* that file -- but a developer may well have one locally.

    Checked against the index rather than the filesystem. `.streamlit/secrets.toml` is how
    Streamlit is meant to be given credentials for a local run, and `.gitignore` exists so
    that file can sit there untracked. A test that failed on its mere presence would punish
    exactly the setup the ignore rule is designed to allow.
    """
    tracked = subprocess.run(
        ["git", "ls-files", "--error-unmatch", ".streamlit/secrets.toml"],
        cwd=ROOT, capture_output=True, text=True,
    )

    assert tracked.returncode != 0, (
        ".streamlit/secrets.toml is tracked by Git. It must never be committed."
    )


def test_streamlit_secrets_are_excluded_from_build_context_as_a_second_layer():
    """Defence behind the COPY: even a widened COPY must not pick secrets.toml up."""
    patterns = {pattern.rstrip("/") for pattern in _dockerignore_patterns()}

    assert ".streamlit/secrets.toml" in patterns or ".streamlit" in patterns, (
        ".dockerignore does not exclude .streamlit/secrets.toml."
    )


# --- one Streamlit version everywhere -------------------------------------------------


def _requirements(extra: str) -> list[str]:
    pyproject = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    return pyproject["project"]["optional-dependencies"][extra]


def _streamlit_requirement(extra: str) -> str:
    matches = [
        requirement
        for requirement in _requirements(extra)
        if re.match(r"^streamlit\b", requirement.strip(), flags=re.IGNORECASE)
    ]
    assert len(matches) == 1, f"expected exactly one streamlit requirement in [{extra}]"
    return matches[0].strip().replace(" ", "")


@pytest.mark.parametrize("extra", ["dashboard", "dev"])
def test_streamlit_is_pinned_to_one_exact_version(extra):
    """A range lets local, CI and the image render on different Streamlit builds."""
    requirement = _streamlit_requirement(extra)

    assert requirement == PINNED_STREAMLIT, (
        f"[{extra}] declares {requirement!r}; production parity needs "
        f"{PINNED_STREAMLIT!r}. Bump both extras together and re-verify the image."
    )


def test_the_image_extra_and_the_ci_extra_pin_the_same_streamlit():
    """The image installs [api,dashboard]; CI installs [dev]. They must agree.

    Kept separate from the test above so a future bump that touches only one extra fails
    with the reason ("the two disagree") rather than with a stale expected value.
    """
    assert _streamlit_requirement("dashboard") == _streamlit_requirement("dev")


def test_the_image_installs_the_extra_that_carries_the_pin():
    """The pin only reaches the image if the image installs that extra."""
    install_commands = [
        arguments
        for instruction, arguments in _dockerfile_instructions()
        if instruction == "RUN" and "pip install" in arguments
    ]

    assert any("dashboard" in command for command in install_commands), (
        "The image never installs the [dashboard] extra, so the Streamlit pin does not "
        "apply to the Dashboard container."
    )


def test_the_installed_streamlit_matches_the_pin():
    """The interpreter running this suite is the third place that must agree.

    Without this, local and CI can satisfy every assertion above while actually running a
    different Streamlit than the one the image builds.
    """
    import streamlit

    expected = PINNED_STREAMLIT.split("==", 1)[1]
    assert streamlit.__version__ == expected, (
        f"pyproject pins streamlit=={expected} but this environment runs "
        f"{streamlit.__version__}. Reinstall with: pip install -e \".[dev]\""
    )
