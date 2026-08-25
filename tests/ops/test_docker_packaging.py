import json
import subprocess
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


def test_production_compose_uses_pinned_image_and_isolates_pipeline_execution():
    compose = yaml.safe_load((ROOT / "docker-compose.production.yml").read_text(encoding="utf-8"))
    services = compose["services"]

    assert set(services) == {"api", "dashboard", "caddy", "pipeline"}
    assert {
        services[name]["image"]
        for name in ("api", "dashboard", "pipeline")
    } == {"${IMAGE_REF:-customer-intelligence:local}"}
    assert all("build" not in services[name] for name in ("api", "dashboard", "pipeline"))
    assert services["caddy"]["image"] == "caddy:2"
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
    assert services["caddy"]["ports"] == ["80:80", "443:443"]

    # Each service verifies a downloaded snapshot into its own cache before serving it.
    for name in ("api", "dashboard", "pipeline"):
        assert services[name]["environment"]["ARTIFACT_CACHE_DIR"] == "/data/artifact-cache"

    # Three separate volumes, not one shared workspace. A pipeline run writes into the same
    # /data path the serving containers cache into, so sharing the volume would let it
    # overwrite bytes the API and Dashboard have already checked against the pointer.
    mounts = {name: services[name]["volumes"] for name in ("api", "dashboard", "pipeline")}
    assert mounts == {
        "api": ["api-cache:/data"],
        "dashboard": ["dashboard-cache:/data"],
        "pipeline": ["pipeline-workspace:/data"],
    }
    assert len({mount[0].split(":")[0] for mount in mounts.values()}) == 3
    assert set(compose["volumes"]) >= {"api-cache", "dashboard-cache", "pipeline-workspace"}


def test_caddy_keeps_api_prefixes_and_dashboard_fallback():
    caddyfile = (ROOT / "Caddyfile").read_text(encoding="utf-8")

    assert "handle /openapi.json {\n        reverse_proxy api:8000\n    }" in caddyfile
    assert "handle /docs/oauth2-redirect {\n        reverse_proxy api:8000\n    }" in caddyfile
    assert "handle_path /api {\n        reverse_proxy api:8000\n    }" in caddyfile
    assert "handle /v1 {\n        reverse_proxy api:8000\n    }" in caddyfile
    assert caddyfile.index("handle_path /api {") < caddyfile.index("handle_path /api/*")
    assert caddyfile.index("handle /v1 {") < caddyfile.index("handle /v1/*")
    assert caddyfile.index("handle /v1/*") < caddyfile.index(
        "handle {\n        reverse_proxy dashboard:8501"
    )
    assert "handle_path /api/*" in caddyfile
    assert "handle /v1/*" in caddyfile
    assert "reverse_proxy api:8000" in caddyfile
    assert "handle {\n        reverse_proxy dashboard:8501" in caddyfile
    assert "handle /health" not in caddyfile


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
    assert "CUSTOMER_INTELLIGENCE_API_KEY" in readme
    assert "X-API-Key" in readme
    assert "/health" in readme
    assert "Docker packaging và lệnh build/run đang chờ" not in readme


def test_release_workflow_publishes_ghcr_and_deploys_through_ssm():
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")

    assert "packages: write" in workflow
    assert "id-token: write" in workflow
    assert "docker/login-action@v3" in workflow
    assert "docker/setup-buildx-action@v3" in workflow
    assert "docker/build-push-action@v6" in workflow
    assert "ghcr.io/vuong020304/customer-intelligence:${{ github.sha }}" in workflow
    assert "ghcr.io/vuong020304/customer-intelligence:main" in workflow
    assert "name: Inspect OIDC claims" in workflow
    assert "ACTIONS_ID_TOKEN_REQUEST_TOKEN" in workflow
    assert '"environment"' in workflow
    assert "aws-actions/configure-aws-credentials@v4" in workflow
    assert "aws ssm send-command" in workflow
    assert "AWS-RunShellScript" in workflow
    assert "/opt/customer-intelligence/.env.deployment" in workflow
    assert "aws ssm get-command-invocation" in workflow
    assert "InvocationDoesNotExist" in workflow
    assert "if ! STATUS=" in workflow
    assert "continue" in workflow
    assert "Status" in workflow
    assert "Success" in workflow
    assert "gh api --method PATCH" not in workflow
    assert "RENDER_" not in workflow


def test_github_oidc_trust_policy_uses_the_immutable_production_subject():
    trust_policy = json.loads(
        (ROOT / "docs" / "ops" / "github-oidc-trust-policy.json").read_text(encoding="utf-8")
    )

    assert trust_policy["Statement"][0]["Condition"]["StringEquals"][
        "token.actions.githubusercontent.com:sub"
    ] == "repo:vuong020304@127719329/Customer-Intelligence@1307455054:environment:production"


def test_production_deploy_script_resets_tracked_files_without_cleaning_runtime_state():
    script = (ROOT / "scripts" / "deploy-production.sh").read_text(encoding="utf-8")

    assert "git -C \"$APP_DIR\" fetch origin main" in script
    assert "git -C \"$APP_DIR\" reset --hard origin/main" in script
    assert "docker compose --file \"$COMPOSE_FILE\" pull api dashboard" in script
    assert "docker compose --file \"$COMPOSE_FILE\" up --detach --force-recreate api dashboard caddy" in script
    assert "--retry 12" in script
    assert "--retry-connrefused" in script
    assert "--retry-delay 5" in script
    assert "git clean" not in script


def test_production_deploy_script_is_tracked_as_executable():
    result = subprocess.run(
        ["git", "ls-files", "--stage", "scripts/deploy-production.sh"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )

    assert result.stdout.startswith("100755 ")


def test_duckdns_service_requires_an_exact_ok_response():
    service = (
        ROOT / "deploy" / "systemd" / "customer-intelligence-duckdns.service"
    ).read_text(encoding="utf-8")

    assert "--fail --silent --show-error" in service
    assert "response=$(/usr/bin/curl" in service
    assert '[ "$response" = OK ]' in service
