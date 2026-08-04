"""Contract-backed local Mock Team A API server -- DEVELOPMENT ONLY.

This is a *contract-backed local mock* of the Team A API, provided so the full
Sprint 1 -> S2-DATA-03 pipeline and the S2-ANL-02 Customer Insight API can be
run, demoed, and captured as integration evidence WITHOUT a real Team A
deployment. It is NOT Team A production infrastructure.

Every response is served verbatim from the committed contract fixtures in
`team-b-api-contract/mock-data/` -- the same fixtures the contract tests assert
against -- so a local run reproduces the exact payloads those tests verified.
The mock has no authentication, no database, no write endpoints, and no business
logic; it does not validate that incoming requests match the contract.

Run:
    python tools/mock_team_a.py                 # binds 127.0.0.1:8000/api/v1
    python tools/mock_team_a.py --port 9000     # or set MOCK_TEAM_A_PORT
"""

import argparse
import json
import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse

# Fixtures are resolved relative to this script, not the terminal's cwd, so the
# mock works from any working directory.
REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FIXTURE_ROOT = REPO_ROOT / "team-b-api-contract" / "mock-data"

API_PREFIX = "/api/v1"
# Path segment under /api/v1 == fixture file stem in mock-data/. These are the
# four list endpoints the Sprint 1 TeamAClient calls.
ENTITIES = ("customers", "hotels", "bookings", "transactions")


class FixtureError(RuntimeError):
    """A fixture needed to answer a request is missing, not valid JSON, or does
    not match the Team A list-envelope contract."""


def _validate_envelope(payload: object, entity: str) -> dict:
    """Enforce the Team A list-envelope shape: {success: true, message: str, data: list}.

    The mock fails fast here so a JSON-valid but off-contract fixture surfaces as
    a clear 500 instead of feeding a wrong-shaped payload to the pipeline as a 200.
    """
    if not isinstance(payload, dict):
        raise FixtureError(f"Fixture for '{entity}' must be a JSON object.")
    missing = [key for key in ("success", "message", "data") if key not in payload]
    if missing:
        raise FixtureError(f"Fixture for '{entity}' is missing key(s): {', '.join(missing)}.")
    if payload["success"] is not True:
        raise FixtureError(f"Fixture for '{entity}' must have success == true.")
    if not isinstance(payload["message"], str):
        raise FixtureError(f"Fixture for '{entity}' message must be a string.")
    if not isinstance(payload["data"], list):
        raise FixtureError(f"Fixture for '{entity}' data must be a list.")
    return payload


def load_fixture(fixture_root: Path, entity: str) -> dict:
    """Read, parse, and contract-validate `<fixture_root>/<entity>.json`.

    Raises FixtureError (never returns an empty or off-contract payload) so a
    broken fixture surfaces as a 500 rather than a silently wrong dataset.
    """
    path = fixture_root / f"{entity}.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise FixtureError(f"Fixture for '{entity}' not found at {path}") from exc
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise FixtureError(f"Fixture for '{entity}' is unreadable: {exc}") from exc
    return _validate_envelope(payload, entity)


def create_app(fixture_root: Path = DEFAULT_FIXTURE_ROOT) -> FastAPI:
    """Build the mock app. `fixture_root` is injectable so tests can point it at
    a scratch directory with missing/corrupt fixtures without touching mock-data/."""
    app = FastAPI(
        title="Mock Team A API (contract-backed, development only)",
        version="mock-team-a-v1",
        description=(
            "Contract-backed local mock of the Team A API for pipeline/demo/integration "
            "evidence. Not Team A production infrastructure. Serves fixtures verbatim from "
            "team-b-api-contract/mock-data/."
        ),
    )

    @app.get("/health", tags=["ops"], summary="Liveness probe")
    def health() -> dict:
        return {"status": "ok"}

    def make_endpoint(entity: str):
        # Read the fixture fresh each request so edits to mock-data/ take effect
        # without a restart; a broken fixture is a clear 500, never an empty list.
        def endpoint() -> JSONResponse:
            try:
                payload = load_fixture(fixture_root, entity)
            except FixtureError as exc:
                return JSONResponse(
                    status_code=500,
                    content={"success": False, "message": str(exc), "data": None},
                )
            return JSONResponse(status_code=200, content=payload)

        endpoint.__name__ = f"get_{entity}"
        return endpoint

    # One route per entity from a shared factory -- no duplicated endpoint logic.
    for entity in ENTITIES:
        app.add_api_route(
            f"{API_PREFIX}/{entity}",
            make_endpoint(entity),
            methods=["GET"],
            tags=["team-a"],
            summary=f"Team A {entity} list (mock)",
        )

    return app


# Module-level ASGI app for `uvicorn tools.mock_team_a:app`.
app = create_app()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Contract-backed local Mock Team A API server (development only)."
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default 127.0.0.1).")
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("MOCK_TEAM_A_PORT", "8000")),
        help="Bind port (default 8000, or $MOCK_TEAM_A_PORT). A CLI value wins over the env var.",
    )
    args = parser.parse_args()

    import uvicorn

    print(f"Mock Team A (contract-backed, dev only): http://{args.host}:{args.port}{API_PREFIX}")
    print(f"  GET http://{args.host}:{args.port}/health")
    for entity in ENTITIES:
        print(f"  GET http://{args.host}:{args.port}{API_PREFIX}/{entity}")
    print("Ctrl+C to stop.\n")
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
