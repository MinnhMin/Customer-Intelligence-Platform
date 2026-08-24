"""Canonical OpenAPI loader for Customer Intelligence API v1 (S3-ANL-03).

`team-c-api-contract/openapi.yaml` is the single source of the v1 schema: this
module parses it and the runtime serves that parse result as JSON at
`/v1/openapi.json`. The transport differs (YAML on disk, JSON on the wire) but no
field is added, dropped or rewritten -- in particular not `servers` or
`info.version`, because the canonical file already carries the relative server URL
that hosted Swagger needs, and an override would produce a second contract that
drifts from the file Team C and Prism read.

Two ways to locate that one file:

1. `CANONICAL_CONTRACT_PATH`, for images that package the application. The
   canonical file lives outside `src/`, so it is not package data and does not
   ship inside a wheel; a packaged deployment must mount or copy it and name the
   location here.
2. Searching upward for `team-c-api-contract/openapi.yaml`, for local work and
   the editable install the Render build uses.

A configured path that does not exist raises rather than falling back to the
search. Silently serving a different document than the one the deployment named
is the failure this module has to make impossible, not tolerate.
"""

import copy
from pathlib import Path

import yaml

# Repo-root-relative location of the canonical contract, used when no explicit
# path is configured.
CANONICAL_RELATIVE_PATH = Path("team-c-api-contract") / "openapi.yaml"

_cache: dict[Path, dict] = {}


class CanonicalContractError(RuntimeError):
    """The canonical OpenAPI document could not be located, read or parsed."""


def canonical_contract_path(configured: Path | None = None) -> Path:
    """Resolve the canonical contract, preferring an explicitly configured path.

    Searching rather than hard-coding a parent depth keeps the fallback working
    if this module ever moves inside the package.
    """
    if configured is not None:
        path = Path(configured)
        if not path.is_file():
            raise CanonicalContractError(
                f"CANONICAL_CONTRACT_PATH points at {path}, which is not a file. "
                "The configured path is authoritative; the repository search is "
                "not used as a fallback."
            )
        return path

    for parent in Path(__file__).resolve().parents:
        candidate = parent / CANONICAL_RELATIVE_PATH
        if candidate.is_file():
            return candidate
    raise CanonicalContractError(
        f"Canonical OpenAPI not found: no ancestor of {__file__} contains "
        f"{CANONICAL_RELATIVE_PATH.as_posix()}, and CANONICAL_CONTRACT_PATH is "
        "unset. A packaged deployment must set it."
    )


def load_canonical_contract(configured: Path | None = None) -> dict:
    """Return the parsed canonical contract, reading each path at most once.

    Lazy on purpose. Loading at import/startup would let a missing or malformed
    canonical file take the whole service down, including the Sprint 2 routes
    that do not depend on it. A path is only cached after a successful parse, so
    a fixed file recovers on the next request without a restart.

    The returned mapping is a copy; callers may not mutate the cached document.
    """
    path = canonical_contract_path(configured)
    if path not in _cache:
        try:
            document = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as exc:
            raise CanonicalContractError(f"Canonical OpenAPI at {path} is unreadable: {exc}") from exc
        if not isinstance(document, dict) or "openapi" not in document or "paths" not in document:
            raise CanonicalContractError(
                f"Canonical OpenAPI at {path} is not an OpenAPI document."
            )
        _cache[path] = document
    return copy.deepcopy(_cache[path])


def reset_cache() -> None:
    """Drop every cached document. For tests that patch the canonical source."""
    _cache.clear()
