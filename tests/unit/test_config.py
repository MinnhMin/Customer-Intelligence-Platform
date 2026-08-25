import pytest

from pydantic import ValidationError

from customer_intelligence.config import Settings
from customer_intelligence.pipelines.admission import SourceMode

# Team A ingestion configuration: base URL, route prefix and the optional API key.
pytestmark = pytest.mark.integration_api


TEAM_A_ENV_VARS = (
    "TEAM_A_BASE_URL",
    "TEAM_A_API_PREFIX",
    "TEAM_A_API_KEY",
    "CUSTOMER_INTELLIGENCE_API_KEY",
    "API_PUBLIC_PREFIX",
    "SPRINT1_SOURCE_MODE",
)


@pytest.fixture
def isolated_env(monkeypatch):
    """Hide both the .env file and any real environment variable.

    `_env_file=None` alone only skips the file: a CI runner or a developer shell
    that already exports TEAM_A_BASE_URL would make the default assertions fail
    even when the shipped defaults are right.
    """
    for name in TEAM_A_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_team_a_defaults_point_at_the_host_root(isolated_env):
    settings = Settings(_env_file=None)

    assert settings.team_a_base_url == "http://localhost:8000"
    assert settings.team_a_api_prefix == ""
    # Team A has authentication switched off, so no key means no header is sent.
    assert settings.team_a_api_key is None
    assert settings.api_public_prefix == ""


def test_team_a_api_prefix_is_read_from_the_environment(isolated_env):
    isolated_env.setenv("TEAM_A_API_PREFIX", "/api/v1")

    assert Settings(_env_file=None).team_a_api_prefix == "/api/v1"


def test_team_a_base_url_is_read_from_the_environment(isolated_env):
    isolated_env.setenv("TEAM_A_BASE_URL", "https://edp-main.example")

    assert Settings(_env_file=None).team_a_base_url == "https://edp-main.example"


# The value below is a placeholder, not a credential; nothing here reaches Team A.
FAKE_API_KEY = "test-key-not-a-real-secret"


def test_team_a_api_key_is_read_from_the_environment(isolated_env):
    isolated_env.setenv("TEAM_A_API_KEY", FAKE_API_KEY)

    settings = Settings(_env_file=None)

    assert settings.team_a_api_key is not None
    assert settings.team_a_api_key.get_secret_value() == FAKE_API_KEY


def test_the_api_key_is_masked_wherever_settings_are_printed(isolated_env):
    """A SecretStr keeps the key out of the two places it would leak by accident."""
    isolated_env.setenv("TEAM_A_API_KEY", FAKE_API_KEY)

    settings = Settings(_env_file=None)

    assert FAKE_API_KEY not in repr(settings)
    assert FAKE_API_KEY not in str(settings.model_dump())


def test_customer_intelligence_api_key_is_read_and_masked(isolated_env):
    isolated_env.setenv("CUSTOMER_INTELLIGENCE_API_KEY", FAKE_API_KEY)

    settings = Settings(_env_file=None)

    assert settings.customer_intelligence_api_key is not None
    assert settings.customer_intelligence_api_key.get_secret_value() == FAKE_API_KEY
    assert FAKE_API_KEY not in repr(settings)
    assert FAKE_API_KEY not in str(settings.model_dump())


def test_api_public_prefix_is_read_from_the_environment(isolated_env):
    isolated_env.setenv("API_PUBLIC_PREFIX", "/api")

    assert Settings(_env_file=None).api_public_prefix == "/api"


@pytest.mark.parametrize(
    "invalid_prefix",
    [
        "api",
        "//wrong-host",
        "https://wrong-host",
        "/api?next=/",
        "/api#fragment",
        "/\\evil.example",
    ],
)
def test_api_public_prefix_rejects_unsafe_values(isolated_env, invalid_prefix):
    isolated_env.setenv("API_PUBLIC_PREFIX", invalid_prefix)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_the_source_mode_defaults_to_the_strict_one(isolated_env):
    """Live is the default because it is the only mode the as_of_date guard applies
    to: forgetting to configure this can never loosen the check."""
    assert Settings(_env_file=None).sprint1_source_mode is SourceMode.live


@pytest.mark.parametrize("mode", ["live", "fixture", "backtest"])
def test_the_source_mode_is_read_from_the_environment(isolated_env, mode):
    isolated_env.setenv("SPRINT1_SOURCE_MODE", mode)

    assert Settings(_env_file=None).sprint1_source_mode is SourceMode(mode)


def test_an_unknown_source_mode_is_refused_instead_of_falling_back(isolated_env):
    isolated_env.setenv("SPRINT1_SOURCE_MODE", "prod")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


# --- an env file lists a variable it does not fill in ------------------------------------


@pytest.mark.parametrize("blank", ["", "   ", "\t"])
def test_a_blank_artifact_endpoint_means_aws_s3_not_an_empty_endpoint(blank):
    """`ARTIFACT_ENDPOINT_URL=` in an env file means "use AWS", not "use the endpoint ''".

    This is the native-S3 path, and it is what every env file derived from .env.example
    looks like: the variable is listed so an operator can see it exists, and left empty
    because the deployment uses AWS. Carried through as an empty string it reaches boto3 as
    an endpoint to parse, the client cannot be built, and every data route reports a store
    fault -- a configuration that looks correct producing 500s across the API.
    """
    assert Settings(artifact_endpoint_url=blank, _env_file=None).artifact_endpoint_url is None


@pytest.mark.parametrize("blank", ["", "   "])
def test_a_blank_artifact_bucket_means_local_artifacts(blank):
    """Same shape of mistake on the setting that chooses local versus remote serving."""
    assert Settings(artifact_bucket=blank, _env_file=None).artifact_bucket is None


def test_a_real_endpoint_is_left_exactly_as_configured():
    """Only blank is special: an S3-compatible provider's endpoint passes through untouched."""
    endpoint = "https://storage.example.invalid"

    assert Settings(artifact_endpoint_url=endpoint, _env_file=None).artifact_endpoint_url == endpoint
