"""The Team C Postman collection stays tied to the canonical v1 contract.

The collection is a way to call the API, not a second source of schema, so every request in
it must resolve to an operation, method and status that openapi.yaml actually declares -- and
it must stay free of credentials. Both properties are easy to break by hand-editing the JSON
or by exporting a working copy out of Postman, which is why they are checked here rather than
once at review time.
"""

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import yaml

# Contract/OpenAPI document check over a handoff artifact.
pytestmark = pytest.mark.integration_api


ROOT = Path(__file__).parents[2]
CONTRACT = ROOT / "team-c-api-contract" / "openapi.yaml"
COLLECTION = ROOT / "team-c-api-contract" / "Customer_Intelligence_API_v1.postman_collection.json"
ENVIRONMENT = (
    ROOT / "team-c-api-contract" / "Customer_Intelligence_API_v1.postman_environment.example.json"
)

COLLECTION_SCHEMA = "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"
EXPECTED_FOLDERS = ["Happy path", "Public errors", "Data readiness", "Mock-only scenarios"]

# The origin the repo documents for the Prism mock (team-c-api-contract/docker-compose.yml).
# The versioned example points there and nowhere else; a hosted or internal runtime origin
# belongs in an environment each consumer creates for themselves.
PRISM_BASE_URL = "http://localhost:4010"
# Checked against the parsed hostname, so scheme, port, path or credentials in the URL cannot
# smuggle a remote host past it.
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}

# Header names that must never ship in a versioned handoff artifact. `Prefer` is allowed: it
# steers Prism's example selection and carries no credential.
FORBIDDEN_HEADERS = {"authorization", "cookie", "api-key", "x-auth-token"}
# Substrings that would signal a credential or a Team A key leaked into the JSON. Matched
# case-insensitively against the raw file text.
FORBIDDEN_SUBSTRINGS = (
    "team_a_api_key",
    "bearer ",
    "authorization",
    "password",
    "secret",
    "access_token",
)


def load_contract() -> dict:
    return yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))


def load_collection() -> dict:
    return json.loads(COLLECTION.read_text(encoding="utf-8"))


def load_environment() -> dict:
    return json.loads(ENVIRONMENT.read_text(encoding="utf-8"))


def iter_requests(collection: dict):
    """Yield (folder_name, item) for every request, however deeply it is foldered."""

    def walk(items, folder):
        for item in items:
            if "item" in item:
                yield from walk(item["item"], item["name"])
            else:
                yield folder, item

    yield from walk(collection["item"], "")


def asserted_status(item: dict) -> int:
    """The single status the request's test script pins, e.g. pm.response.to.have.status(404)."""
    script = "\n".join(item["event"][0]["script"]["exec"])
    statuses = re.findall(r"pm\.response\.to\.have\.status\((\d+)\)", script)
    assert len(statuses) == 1, f"{item['name']}: expected one status assertion, got {statuses}"
    return int(statuses[0])


def contract_path_for(segments: list[str], contract: dict) -> str | None:
    """Map concrete URL segments back to the OpenAPI path template ({id} matches anything)."""
    for template in contract["paths"]:
        parts = [part for part in template.split("/") if part]
        if len(parts) != len(segments):
            continue
        if all(
            part.startswith("{") or part == segment
            for part, segment in zip(parts, segments)
        ):
            return template
    return None


def test_collection_and_environment_are_valid_postman_v21_documents():
    collection = load_collection()
    environment = load_environment()

    assert collection["info"]["schema"] == COLLECTION_SCHEMA
    assert [folder["name"] for folder in collection["item"]] == EXPECTED_FOLDERS
    assert environment["_postman_variable_scope"] == "environment"
    assert all(value["enabled"] for value in environment["values"])


def test_every_request_resolves_to_a_declared_operation_method_and_status():
    contract = load_contract()
    collection = load_collection()

    requests = list(iter_requests(collection))
    assert requests, "collection has no requests"

    for _folder, item in requests:
        request = item["request"]
        method = request["method"].lower()
        segments = request["url"]["path"]

        template = contract_path_for(segments, contract)
        assert template is not None, f"{item['name']}: no contract path matches {segments}"

        operation = contract["paths"][template].get(method)
        assert operation is not None, f"{item['name']}: {method.upper()} not declared on {template}"

        status = str(asserted_status(item))
        assert status in operation["responses"], (
            f"{item['name']}: status {status} is not declared for {method.upper()} {template}"
        )

        # Every required path parameter of the operation exists in the template being called.
        for parameter in operation.get("parameters", []):
            if "$ref" in parameter:
                parameter = contract["components"]["parameters"][parameter["$ref"].split("/")[-1]]
            if parameter.get("in") == "path" and parameter.get("required"):
                assert "{" + parameter["name"] + "}" in template


def test_v1_lives_in_the_request_path_and_not_in_base_url():
    """openapi.yaml serves from `/`, so a baseUrl carrying /v1 would produce /v1/v1/...."""
    collection = load_collection()
    environment = load_environment()

    for _folder, item in iter_requests(collection):
        url = item["request"]["url"]
        assert url["host"] == ["{{baseUrl}}"], item["name"]
        assert url["path"][0] == "v1", item["name"]
        assert url["raw"] == "{{baseUrl}}/" + "/".join(url["path"]), item["name"]

    base_urls = [value["value"] for value in environment["values"] if value["key"] == "baseUrl"]
    collection_base = [v["value"] for v in collection["variable"] if v["key"] == "baseUrl"]
    for value in base_urls + collection_base:
        assert not value.rstrip("/").endswith("/v1"), f"baseUrl must be an origin: {value}"


def test_every_template_variable_has_a_collection_default_and_an_environment_value():
    collection = load_collection()
    environment = load_environment()

    declared = {variable["key"] for variable in collection["variable"]}
    supplied = {value["key"] for value in environment["values"]}

    used = set()
    for _folder, item in iter_requests(collection):
        for segment in item["request"]["url"]["path"]:
            match = re.fullmatch(r"\{\{(\w+)\}\}", segment)
            if match:
                used.add(match.group(1))
        used.update(re.findall(r"\{\{(\w+)\}\}", item["request"]["url"]["raw"]))
        for header in item["request"]["header"]:
            used.update(re.findall(r"\{\{(\w+)\}\}", header["value"]))

    assert used <= declared, f"variables without a collection default: {sorted(used - declared)}"
    assert used <= supplied, f"variables missing from the environment example: {sorted(used - supplied)}"

    # A declared-but-blank variable resolves to an empty path segment, which fails as a
    # confusing 404 instead of an unresolved-variable error, so require real values.
    collection_values = {variable["key"]: variable["value"] for variable in collection["variable"]}
    environment_values = {value["key"]: value["value"] for value in environment["values"]}
    for name in sorted(used):
        if name == "customerIntelligenceApiKey":
            assert collection_values[name] == ""
            assert environment_values[name] == ""
            continue
        for source, values in (("collection", collection_values), ("environment", environment_values)):
            value = values[name]
            assert isinstance(value, str) and value.strip(), f"{source} value for {name} is empty"


def test_handoff_files_carry_only_a_templated_api_key_header():
    collection = load_collection()
    environment = load_environment()

    assert "auth" not in collection
    for folder in collection["item"]:
        assert "auth" not in folder, folder["name"]
    for _folder, item in iter_requests(collection):
        assert "auth" not in item and "auth" not in item["request"], item["name"]
        headers = item["request"]["header"]
        assert {
            header["key"]: header["value"]
            for header in headers
            if header["key"].lower() == "x-api-key"
        } == {"X-API-Key": "{{customerIntelligenceApiKey}}"}
        for header in headers:
            assert header["key"].lower() not in FORBIDDEN_HEADERS, item["name"]

    # Environment ships non-sensitive variables only.
    for value in environment["values"]:
        assert value.get("type") != "secret", value["key"]

    for path in (COLLECTION, ENVIRONMENT):
        text = path.read_text(encoding="utf-8").lower()
        for needle in FORBIDDEN_SUBSTRINGS:
            # The collection description explains that no Authorization header ships; that
            # sentence is the only place the word may appear, and only in the description.
            occurrences = text.count(needle)
            allowed = collection["info"]["description"].lower().count(needle) if path is COLLECTION else 0
            assert occurrences <= allowed, f"{path.name} mentions {needle!r} outside the description"


def test_versioned_variables_point_only_at_the_documented_local_mock():
    """No remote origin in a committed file, whatever its scheme or hostname."""
    collection = load_collection()
    environment = load_environment()

    environment_values = {value["key"]: value["value"] for value in environment["values"]}
    collection_values = {variable["key"]: variable["value"] for variable in collection["variable"]}

    assert environment_values["baseUrl"] == PRISM_BASE_URL
    assert collection_values["baseUrl"] == PRISM_BASE_URL

    for source, values in (("collection", collection_values), ("environment", environment_values)):
        for key, value in values.items():
            if "://" not in value:
                continue
            host = urlsplit(value).hostname
            assert host in LOCAL_HOSTS, f"{source} variable {key} points at {host}, not a local mock"


def test_no_request_asserts_snapshot_specific_business_data():
    """Assertions must survive any snapshot: no pinned id, score, segment or run id."""
    collection = load_collection()

    for _folder, item in iter_requests(collection):
        script = "\n".join(item["event"][0]["script"]["exec"])
        assert "customer_id).to.equal" not in script, item["name"]
        assert "customer_score).to.equal" not in script, item["name"]
        assert "run_id" not in script, item["name"]
        assert "{{customerId}}" not in script, item["name"]
