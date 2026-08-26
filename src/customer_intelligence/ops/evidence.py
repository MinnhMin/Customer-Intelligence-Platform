"""Shared pieces of the opt-in operational smoke tools.

Two tools write receipts about a deployment: the isolated readiness smoke and the hosted
serving smoke. They check different things, but they answer to the same rules -- a receipt is
written only when everything passed, it never replaces an earlier one, and nothing a tool
prints or stores may carry a credential or an infrastructure identifier. Those rules live
here so there is one implementation of them rather than one per tool.
"""

from pathlib import Path

API_KEY_VARIABLE = "CUSTOMER_INTELLIGENCE_API_KEY"


class OpsToolError(RuntimeError):
    """Base for the errors these tools raise on purpose."""


class ConfigurationRefused(OpsToolError):
    """The run was not set up safely enough to start. Nothing was executed."""


class SmokeFailed(OpsToolError):
    """The deployment answered, but not the way the contract requires."""


def read_env_value(env_file: Path, name: str) -> str | None:
    """Read one named variable out of a runtime env file, and nothing else out of it.

    One variable at a time, by name: the file holds a credential, so nothing here parses it
    into a dictionary that could then be logged, dumped or passed around whole.
    """
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        if key.strip() == name:
            stripped = value.strip().strip('"').strip("'")
            return stripped or None
    return None


def read_api_key(env_file: Path) -> str:
    """Take the inbound API key out of a runtime env file.

    The value is returned to the caller and never logged, never written to a receipt, and
    never placed in an argument vector -- an argument vector is readable by every process on
    the host.
    """
    key = read_env_value(env_file, API_KEY_VARIABLE)
    if key is None:
        raise ConfigurationRefused(
            f"{API_KEY_VARIABLE} is not set in the runtime environment file."
        )
    return key


def write_receipt_exclusively(body: str, receipt_dir: Path, filename: str) -> Path:
    """Write a receipt, or refuse if one is already there.

    Evidence is append-only in spirit: a later passing run must not quietly replace the
    record of an earlier one. The two ran against different images at different times, and
    the older one may be the one somebody has already cited. Exclusive creation turns the
    collision into an error the operator resolves by naming a new directory.
    """
    receipt_dir.mkdir(parents=True, exist_ok=True)
    path = receipt_dir / filename
    try:
        with open(path, "x", encoding="utf-8") as handle:
            handle.write(body)
    except FileExistsError:
        raise ConfigurationRefused(
            "A receipt already exists at the requested location. Point the receipt directory "
            "at a new directory rather than replacing evidence from an earlier run."
        ) from None
    return path
