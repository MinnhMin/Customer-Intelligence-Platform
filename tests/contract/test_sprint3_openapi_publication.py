"""S3-ANL-03: the runtime publishes the canonical contract unchanged.

team-c-api-contract/openapi.yaml is the single source of the v1 schema. These
tests lock the two properties that make that claim true at runtime: the JSON served
at /v1/openapi.json parses to exactly the same document as the YAML -- same fields,
same values, no runtime override of servers or info.version -- and the metadata the
hosted Swagger depends on cannot drift.
"""

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from customer_intelligence.api.app import create_app
from customer_intelligence.api.v1 import contract
from customer_intelligence.api.v1.routes import V1_PREFIX
from customer_intelligence.config import Settings

# Runtime publication of the canonical OpenAPI.
pytestmark = pytest.mark.integration_api

CANONICAL_PATH = Path(__file__).resolve().parents[2] / "team-c-api-contract" / "openapi.yaml"


@pytest.fixture
def canonical() -> dict:
    return yaml.safe_load(CANONICAL_PATH.read_text(encoding="utf-8"))


@pytest.fixture
def client() -> TestClient:
    contract.reset_cache()
    yield TestClient(create_app())
    contract.reset_cache()


def test_v1_openapi_json_serves_the_canonical_document_unchanged(client, canonical):
    """The served JSON must equal the parsed YAML, field for field.

    Equality here is what makes "one canonical source" real: any runtime rewrite
    of servers, info.version or a schema would show up as a diff.
    """
    response = client.get(f"{V1_PREFIX}/openapi.json")

    assert response.status_code == 200
    assert response.json() == canonical


def test_v1_docs_loads_swagger_ui_pointed_at_the_v1_document(client):
    response = client.get(f"{V1_PREFIX}/docs")

    assert response.status_code == 200
    assert f"{V1_PREFIX}/openapi.json" in response.text
    # Must not fall back to the Sprint 2 document.
    assert '"/openapi.json"' not in response.text
    # V1 has rich nested models. Swagger opens on examples and keeps the model
    # tree shallow, while the full canonical schema remains explorable.
    assert '"defaultModelRendering": "example"' in response.text
    assert '"defaultModelExpandDepth": 1' in response.text
    assert '"defaultModelsExpandDepth": 1' in response.text


def test_canonical_declares_a_released_string_version(canonical):
    """`1.0.0-mock` cannot be published as hosted Swagger.

    The type assertion is not redundant: an unquoted `1.0` in YAML parses as a
    float and would emit an invalid OpenAPI `info.version`.
    """
    assert canonical["info"]["version"] == "1.0.0"
    assert isinstance(canonical["info"]["version"], str)


def test_canonical_server_is_origin_relative(canonical):
    """A relative `/` keeps Swagger's "Try it out" on whichever origin served the
    document -- hosted demo, local runtime or Prism -- instead of pinning it to
    one environment."""
    assert canonical["servers"] == [
        {"url": "/", "description": canonical["servers"][0]["description"]}
    ]
    assert canonical["servers"][0]["url"] == "/"


def test_canonical_paths_carry_the_v1_prefix_themselves(canonical):
    """Guards the pairing between `servers: /` and the path keys.

    The prefix lives in the paths, so the server must stay `/`. A server of
    `/v1` would resolve every operation to `/v1/v1/customer/...`, which fails
    only when a reader presses "Try it out".
    """
    assert set(canonical["paths"]) == {
        f"{V1_PREFIX}/customer/{{id}}/summary",
        f"{V1_PREFIX}/customer/{{id}}/insight",
        f"{V1_PREFIX}/customer/{{id}}/recommendation",
    }
    for path in canonical["paths"]:
        assert path.startswith(f"{V1_PREFIX}/")


def test_canonical_declares_the_runtime_api_key_security_scheme(canonical):
    assert canonical["security"] == [{"XApiKey": []}]
    assert canonical["components"]["securitySchemes"]["XApiKey"] == {
        "type": "apiKey",
        "in": "header",
        "name": "X-API-Key",
        "description": "Runtime API key for Customer Intelligence data consumers.",
    }


def test_canonical_v1_operations_declare_authentication_failures(canonical):
    for path in canonical["paths"].values():
        responses = path["get"]["responses"]
        assert responses["401"]["$ref"] == "#/components/responses/ApiKeyInvalid"
        assert responses["503"]["$ref"] == "#/components/responses/ApiAuthNotConfigured"


def test_published_document_route_is_not_itself_in_the_contract(client):
    """/v1/openapi.json and /v1/docs are transport, not part of the contract."""
    paths = client.get(f"{V1_PREFIX}/openapi.json").json()["paths"]

    assert len(paths) == 3
    assert f"{V1_PREFIX}/openapi.json" not in paths
    assert f"{V1_PREFIX}/docs" not in paths


def test_document_routes_stay_out_of_the_sprint2_schema(client):
    """The Sprint 2 contract must not grow v1 document routes either."""
    sprint2_paths = client.get("/openapi.json").json()["paths"]

    assert not [path for path in sprint2_paths if path.startswith(f"{V1_PREFIX}/")]
    assert f"{V1_PREFIX}/docs" not in sprint2_paths


def test_missing_canonical_answers_500_outside_the_v1_envelope(client, monkeypatch):
    """A document route has no snapshot, so it must not borrow the data envelope.

    It also must not reach the app-wide handler, which would dress the failure up
    as a v1 data error carrying a meaningless meta block.
    """
    contract.reset_cache()

    def _missing(configured: Path | None = None) -> Path:
        raise contract.CanonicalContractError("canonical not found")

    monkeypatch.setattr(contract, "canonical_contract_path", _missing)

    response = client.get(f"{V1_PREFIX}/openapi.json")

    assert response.status_code == 500
    body = response.json()
    assert body["error"] == "CANONICAL_CONTRACT_UNAVAILABLE"
    assert "data" not in body
    assert "meta" not in body


def test_loader_reads_the_repository_canonical_and_caches_it():
    """The loader must resolve the real file, not a copy inside the package."""
    contract.reset_cache()

    assert contract.canonical_contract_path() == CANONICAL_PATH

    first = contract.load_canonical_contract()
    second = contract.load_canonical_contract()

    assert first == second
    # Callers get a copy: mutating a response must not poison the cache.
    first["info"]["version"] = "mutated"
    assert contract.load_canonical_contract()["info"]["version"] == "1.0.0"

    contract.reset_cache()


def test_configured_path_is_used_instead_of_the_repository_search(tmp_path):
    """A packaged image names the canonical file; that name must win.

    The copy carries a marker so the assertion proves the configured file was
    read, not the repository one that happens to sit nearby.
    """
    contract.reset_cache()
    document = yaml.safe_load(CANONICAL_PATH.read_text(encoding="utf-8"))
    document["info"]["title"] = "Mounted canonical marker"
    mounted = tmp_path / "contracts" / "openapi.yaml"
    mounted.parent.mkdir(parents=True)
    mounted.write_text(yaml.safe_dump(document, allow_unicode=True), encoding="utf-8")

    client = TestClient(create_app(Settings(canonical_contract_path=mounted)))
    served = client.get(f"{V1_PREFIX}/openapi.json").json()

    assert served["info"]["title"] == "Mounted canonical marker"
    assert served["paths"] == document["paths"]
    contract.reset_cache()


def test_configured_path_that_is_missing_fails_instead_of_falling_back(tmp_path):
    """No silent fallback to the search.

    Serving a different document than the one the deployment named would be
    indistinguishable from success -- the exact failure mode the configuration
    exists to remove.
    """
    contract.reset_cache()
    absent = tmp_path / "contracts" / "openapi.yaml"

    client = TestClient(create_app(Settings(canonical_contract_path=absent)))
    response = client.get(f"{V1_PREFIX}/openapi.json")

    assert response.status_code == 500
    assert response.json()["error"] == "CANONICAL_CONTRACT_UNAVAILABLE"
    assert "CANONICAL_CONTRACT_PATH" in response.json()["message"]
    contract.reset_cache()
