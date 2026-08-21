import pytest

from customer_intelligence.config import Settings

# Team A ingestion configuration: base URL and route prefix.
pytestmark = pytest.mark.integration_api


TEAM_A_ENV_VARS = ("TEAM_A_BASE_URL", "TEAM_A_API_PREFIX")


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


def test_team_a_api_prefix_is_read_from_the_environment(isolated_env):
    isolated_env.setenv("TEAM_A_API_PREFIX", "/api/v1")

    assert Settings(_env_file=None).team_a_api_prefix == "/api/v1"


def test_team_a_base_url_is_read_from_the_environment(isolated_env):
    isolated_env.setenv("TEAM_A_BASE_URL", "https://edp-main.example")

    assert Settings(_env_file=None).team_a_base_url == "https://edp-main.example"
