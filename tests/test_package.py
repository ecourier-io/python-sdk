"""Check the package as installed outside its source tree."""

import os
import subprocess
import sys
import tarfile
import zipfile
from http.server import BaseHTTPRequestHandler
from importlib.metadata import version
from pathlib import Path

import pytest

from ._http import local_server

_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def distributions(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Build the source archive and the wheel the way a release does."""
    output = tmp_path_factory.mktemp("dist")
    subprocess.run(
        [sys.executable, "-m", "build", "--no-isolation", "--outdir", output, _ROOT], check=True
    )
    return output


def test_source_archive_holds_the_package_alone(distributions: Path) -> None:
    """The source archive has the source, the README, the licence and the metadata, and no tests."""
    (archive,) = distributions.glob("*.tar.gz")
    with tarfile.open(archive) as source:
        for member in source.getnames():
            parts = Path(member).parts[1:]
            assert not parts or parts[0] in {
                "src",
                "LICENSE",
                "README.md",
                "pyproject.toml",
                "pyproject.toml.orig",  # Source metadata retained by the build backend.
                "PKG-INFO",
            }


def test_wheel_holds_the_package_alone(distributions: Path) -> None:
    """The wheel has the package with its typing marker and the licence, and nothing else."""
    (wheel,) = distributions.glob("*.whl")
    with zipfile.ZipFile(wheel) as package:
        names = package.namelist()
        assert "ecourier/py.typed" in names
        assert all(name.startswith("ecourier/") or ".dist-info/" in name for name in names)
        assert any(name.endswith("/licenses/LICENSE") for name in names)


def test_installed_wheel_sends_local_request(distributions: Path, tmp_path: Path) -> None:
    """The wheel, installed in an empty project, loads and sends a request with its version."""
    (wheel,) = distributions.glob("*.whl")
    env = tmp_path / "consumer"
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    # The locked runtime dependencies come from what the development install has fetched. A
    # resolution from the wheel's own metadata would need the package index, also offline.
    subprocess.run(
        ["uv", "sync", "--locked", "--offline", "--no-dev", "--no-install-project"],
        cwd=_ROOT,
        env={**os.environ, "UV_PROJECT_ENVIRONMENT": str(env), "UV_PYTHON": sys.executable},
        check=True,
    )
    subprocess.run(
        ["uv", "pip", "install", "--offline", "--no-deps", "--python", python, wheel], check=True
    )
    # The wheel was installed without its dependencies, so check that what it declares is there.
    subprocess.run(["uv", "pip", "check", "--python", python], check=True)
    headers: list[str] = []

    def reply(handler: BaseHTTPRequestHandler) -> None:
        headers.append(handler.headers["User-Agent"])
        handler.send_response(204)
        handler.end_headers()

    consumer = """
import sys
from pathlib import Path
import ecourier
from ecourier import EcourierClient
assert Path(ecourier.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
with EcourierClient("package-test-key", base_url=sys.argv[1]) as client:
    assert client.request("GET", "ping").read() == b""
"""
    with local_server(reply) as url:
        subprocess.run([python, "-I", "-c", consumer, url], cwd=tmp_path, check=True)
    assert len(headers) == 1
    assert headers[0].split()[0] == "ecourier-python-sdk/" + version("ecourier")
