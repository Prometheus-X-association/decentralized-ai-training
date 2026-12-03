"""Shared confitguration for all tests in this directory and below, 
so used for mlflow server authenticaton testing."""
import json
import os
from pathlib import Path
import pytest
import subprocess
import time
import mlflow
import requests

GITHUB_USER = os.environ.get("GITHUB_USER", "bencefarkas27")
AGGREGATOR_DOCKERFILE_DIR = os.environ.get("AGGREGATOR_DOCKERFILE_DIR", "04_deploy/aggregator")
AGGREGATOR_IMAGE = os.environ.get("AGGREGATOR_IMAGE", f"ghcr.io/{GITHUB_USER}/aggregator:test")
CONTAINER_NAME = "aggregator-test"
MLFLOW_PORT = 5100
AGGREGATOR_HEALTH_PORT = 9100

MLFLOW_TRACKING_URI = f"http://localhost:{MLFLOW_PORT}"
HEALTH_URI = f"http://localhost:{AGGREGATOR_HEALTH_PORT}/health"
MLFLOW_EXPERIMENT_NAME = "edge-fl-experiment"

DATA_PATH = Path(os.environ.get("DATA_PATH", "02_data")).resolve()

NUM_CLIENTS = os.environ.get("NUM_CLIENTS", 3)

MLFLOW_ADMIN_PASSWORD = os.getenv("MLFLOW_AUTH_ADMIN_PASSWORD", "admin_password")
MLFLOW_AGGREGATOR_PASSWORD = os.getenv("MLFLOW_AGGREGATOR_PASSWORD", "aggregator_password")
MLFLOW_MODEL_USER_PASSWORD = os.getenv("MLFLOW_MODEL_USER_PASSWORD", "model_user_password")
mlflow_tracking_uri_internal = os.getenv("mlflow_tracking_uri_internal", "http://localhost:5000")
mlflow_tracking_uri_external = os.getenv("mlflow_tracking_uri_external", "http://localhost:5100")
mlflow_tracking_uri_organizational = os.getenv("mlflow_tracking_uri_organizational", "http://aggregator-top:5000")

# Polling the health endpoint instead of guessing a fixed sleep duration, to make sure the mlflow server is started up
def _wait_for_health(url: str, timeout: int = 30, interval: float = 0.5) -> None:
    """Poll a health endpoint instead of guessing a fixed sleep duration."""
    deadline = time.time() + timeout
    last_error = None
    while time.time() < deadline:
        try:
            resp = requests.get(url, timeout=2)
            if resp.status_code == 200:
                return
        except requests.exceptions.RequestException as exc:
            last_error = exc
        time.sleep(interval)
    raise RuntimeError(
        f"Service at {url} did not become healthy within {timeout}s: {last_error}"
    )

def _wait_for_auth_ready(tracking_uri: str, username: str, password: str,
                          timeout: int = 30, interval: float = 0.5) -> None:
    """Poll until a non-admin user can actually authenticate against MLflow.
    /health passing only means the process is up; it says nothing about
    whether the auth DB has finished provisioning custom users yet."""
    deadline = time.time() + timeout
    last_error = None
    while time.time() < deadline:
        try:
            resp = requests.get(f"{tracking_uri}/#/experiments", auth=(username, password), timeout=2)
            if resp.status_code == 200:
                return
            last_error = f"status {resp.status_code}"
        except requests.exceptions.RequestException as exc:
            last_error = exc
        time.sleep(interval)
    raise RuntimeError(f"User '{username}' not authenticated within {timeout}s: {last_error}")



# Starting the main container for the tests, which is the aggregator container that runs mlflow server with authentication enabled
@pytest.fixture(scope="session")
def aggregator_container(mlflow_auth_config): 
    """Build the aggregator image, run it, wait for it to be healthy,
    yield control to the tests, then always clean up."""
    docker_args = [ "docker", "run", "--name", CONTAINER_NAME, "-d",
                "-e", "MLFLOW_AUTH_ADMIN_PASSWORD",
                "-e", "MLFLOW_AGGREGATOR_PASSWORD",
                "-e", "MLFLOW_MODEL_USER_PASSWORD",
                "-e", f"mlflow_tracking_uri_internal={mlflow_tracking_uri_internal}",
                "-e", f"mlflow_tracking_uri_external={mlflow_tracking_uri_external}",
                "-e", f"mlflow_tracking_uri_organizational={mlflow_tracking_uri_organizational}",
                "-p", f"{MLFLOW_PORT}:5000",
                "-p", f"{AGGREGATOR_HEALTH_PORT}:8000",
                "-v", f"{DATA_PATH}/agg_test:/data",
                AGGREGATOR_IMAGE]
    docker_env = os.environ.copy()
    docker_env.update({
        "MLFLOW_AUTH_ADMIN_PASSWORD": MLFLOW_ADMIN_PASSWORD,
        "MLFLOW_AGGREGATOR_PASSWORD": MLFLOW_AGGREGATOR_PASSWORD,
        "MLFLOW_MODEL_USER_PASSWORD": MLFLOW_MODEL_USER_PASSWORD,
        "mlflow_tracking_uri_internal": mlflow_tracking_uri_internal,
    })
    subprocess.run(docker_args, env=docker_env, check=True)
    try:
        _wait_for_health(HEALTH_URI, timeout=60)
        mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
        _wait_for_auth_ready(MLFLOW_TRACKING_URI, "aggregator", mlflow_auth_config["aggregator_password"])
        _wait_for_auth_ready(MLFLOW_TRACKING_URI, "model_user", mlflow_auth_config["model_user_password"])

        yield
    finally:
        subprocess.run(["docker", "stop", CONTAINER_NAME], check=True)


@pytest.fixture(scope="session")
def mlflow_auth_config():
    """Load role passwords.
 
    In CI these come from GitHub Actions secrets exposed as env vars
    (MLFLOW_ADMIN_PASSWORD / MLFLOW_AGGREGATOR_PASSWORD / MLFLOW_MODEL_USER_PASSWORD) so no
    credentials file needs to exist in the repo. Locally, use an env file and load it.
    """
    env_keys = {
        "admin_password": MLFLOW_ADMIN_PASSWORD,
        "aggregator_password": MLFLOW_AGGREGATOR_PASSWORD,
        "model_user_password": MLFLOW_MODEL_USER_PASSWORD,
    }
    return env_keys
    
 
 
@pytest.fixture(autouse=True)
def clear_mlflow_credentials():
    """Ensure every test starts unauthenticated and leaves no
    credentials behind for the next test."""
    os.environ.pop("MLFLOW_TRACKING_USERNAME", None)
    os.environ.pop("MLFLOW_TRACKING_PASSWORD", None)
    yield
    os.environ.pop("MLFLOW_TRACKING_USERNAME", None)
    os.environ.pop("MLFLOW_TRACKING_PASSWORD", None)
 
 
@pytest.fixture
def as_user(mlflow_auth_config):
    """Factory fixture: as_user('aggregator') sets tracking credentials
    for that role for the duration of a test."""
    def _set(role: str):
        os.environ["MLFLOW_TRACKING_USERNAME"] = role
        os.environ["MLFLOW_TRACKING_PASSWORD"] = mlflow_auth_config[f"{role}_password"]
    return _set

@pytest.fixture
def experiment_name():
    """Fixture to get the experiment name."""
    return MLFLOW_EXPERIMENT_NAME

@pytest.fixture
def tracking_uri():
    """Fixture to get the tracking URI."""
    return MLFLOW_TRACKING_URI

@pytest.fixture
def health_port():
    """Fixture to get the health port."""
    return AGGREGATOR_HEALTH_PORT

@pytest.fixture
def mlflow_client_number():
    """Fixture to get the number of MLflow clients."""
    return NUM_CLIENTS

@pytest.fixture
def data_path():
    """Fixture to get the data path."""
    return DATA_PATH
