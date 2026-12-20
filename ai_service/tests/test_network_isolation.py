"""Integration (ADR-017): ai_service has no network route to the database; it reaches only the MCP.

Runs probes *inside* the running ai_service container with `docker compose exec`. Skipped when
Docker or the container is not available. Fails if the database becomes reachable again, for
example while docker-compose.dbport.yml publishes 5432 (close it with `docker compose up -d db`).
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

PROJECT = Path(__file__).resolve().parents[2]

PROBE = r"""
import json, socket, sys
def tcp(host, port):
    try:
        socket.create_connection((host, port), timeout=3).close()
        return "connected"
    except socket.gaierror:
        return "no_name"
    except OSError as exc:
        return type(exc).__name__
print(json.dumps({f"{h}:{p}": tcp(h, int(p)) for h, p in (a.rsplit(":", 1) for a in sys.argv[1:])}))
"""


def docker(*args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], cwd=PROJECT, capture_output=True, text=True, timeout=timeout)


@pytest.fixture(scope="module")
def probe():
    if not shutil.which("docker"):
        pytest.skip("docker is not installed")
    running = docker("compose", "ps", "--status", "running", "--services")
    if running.returncode != 0 or "ai_service" not in running.stdout.split():
        pytest.skip("ai_service container is not running: run `docker compose up -d`")

    def run(*targets: str) -> dict:
        result = docker("compose", "exec", "-T", "ai_service", "python", "-c", PROBE, *targets)
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout.strip().splitlines()[-1])

    return run


def db_ip() -> str:
    result = docker("inspect", "-f", '{{(index .NetworkSettings.Networks "hbntory_backend_net").IPAddress}}', "hbntory-db-1")
    if result.returncode != 0 or not result.stdout.strip():
        pytest.skip("db container or backend_net not found")
    return result.stdout.strip()


def test_ai_service_cannot_resolve_the_database_name(probe):
    assert probe("db:5432") == {"db:5432": "no_name"}


def test_ai_service_cannot_connect_to_the_database_ip(probe):
    # Name resolution aside, the packets themselves must not get through (network isolation).
    target = f"{db_ip()}:5432"
    outcome = probe(target)[target]
    assert outcome != "connected", (
        "ai_service reached the database. Is 5432 published (docker-compose.dbport.yml)? "
        "Close it with `docker compose up -d db`.")


def test_ai_service_cannot_reach_the_backoffice(probe):
    assert probe("backoffice:8000") == {"backoffice:8000": "no_name"}


def test_ai_service_reaches_the_mcp_server(probe):
    assert probe("product-mcp-server:8002") == {"product-mcp-server:8002": "connected"}


def test_mcp_server_is_the_only_bridge():
    if not shutil.which("docker"):
        pytest.skip("docker is not installed")
    networks = {}
    for name in ("ai_net", "backend_net"):
        result = docker("network", "inspect", f"hbntory_{name}", "-f", "{{range .Containers}}{{.Name}} {{end}}")
        if result.returncode != 0:
            pytest.skip(f"network hbntory_{name} not found")
        networks[name] = {n.split("-")[1] for n in result.stdout.split()}
    assert networks["ai_net"] == {"ai_service", "product_mcp_server"}
    assert networks["ai_net"] & networks["backend_net"] == {"product_mcp_server"}
