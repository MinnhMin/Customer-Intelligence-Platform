from pathlib import Path

import yaml


ROOT = Path(__file__).parents[2]


def test_dockerfile_packages_the_api_dashboard_and_canonical_contract():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")

    assert "FROM python:3.11-slim" in dockerfile
    assert 'pip install --no-cache-dir ".[api,dashboard]"' in dockerfile
    assert "COPY src ./src" in dockerfile
    assert "COPY team-c-api-contract/openapi.yaml ./team-c-api-contract/openapi.yaml" in dockerfile
    assert "CANONICAL_CONTRACT_PATH=/app/team-c-api-contract/openapi.yaml" in dockerfile
    assert 'CMD ["uvicorn", "customer_intelligence.api.app:app", "--host", "0.0.0.0", "--port", "8000"]' in dockerfile


def test_dockerignore_excludes_secrets_and_generated_artifacts():
    ignored = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()

    for path in (".env", ".env.*", "data/", ".venv", ".pytest_cache", "tests"):
        assert path in ignored


def test_production_compose_uses_one_image_and_isolates_pipeline_execution():
    compose = yaml.safe_load((ROOT / "docker-compose.production.yml").read_text(encoding="utf-8"))
    services = compose["services"]

    assert set(services) == {"api", "dashboard", "pipeline"}
    assert {service["image"] for service in services.values()} == {"customer-intelligence:local"}
    assert services["api"]["command"] == [
        "uvicorn",
        "customer_intelligence.api.app:app",
        "--host",
        "0.0.0.0",
        "--port",
        "8000",
    ]
    assert services["dashboard"]["command"] == [
        "streamlit",
        "run",
        "src/customer_intelligence/dashboard/app.py",
        "--server.address=0.0.0.0",
        "--server.port=8501",
        "--server.headless=true",
    ]
    assert services["pipeline"]["profiles"] == ["pipeline"]
    assert services["pipeline"]["command"] == [
        "python",
        "-m",
        "customer_intelligence.pipelines.production",
    ]
    assert services["api"]["env_file"] == ["${API_ENV_FILE:-.env.api}"]
    assert services["dashboard"]["env_file"] == ["${DASHBOARD_ENV_FILE:-.env.dashboard}"]
    assert services["pipeline"]["env_file"] == ["${PIPELINE_ENV_FILE:-.env.pipeline}"]
    assert services["api"]["ports"] == ["127.0.0.1:8000:8000"]
    assert services["dashboard"]["ports"] == ["127.0.0.1:8501:8501"]


def test_runtime_environment_files_are_ignored_except_the_template():
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()

    assert ".env.*" in ignored
    assert "!.env.example" in ignored


def test_readme_documents_the_production_compose_entry_points():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")

    assert "docker-compose.production.yml" in readme
    assert "docker compose -f docker-compose.production.yml --profile pipeline run --rm pipeline" in readme
    assert "wait_for_health" in readme
    assert "reverse proxy/TLS" in readme
    assert "Docker packaging và lệnh build/run đang chờ" not in readme
