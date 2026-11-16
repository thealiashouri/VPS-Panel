"""Application installer scaffolding, checksum verification and archive safety."""

from __future__ import annotations

import functools
import hashlib
import http.server
import tarfile
import threading
from pathlib import Path

import pytest

from conftest import create_site
from panel.services.apps import AppError, _extract_package, download_verified


def test_catalog(api, admin):
    catalog = api("GET", "/api/apps").json()
    ids = {item["id"] for item in catalog}
    assert {"static", "wordpress", "laravel", "node", "python"} == ids
    static = next(item for item in catalog if item["id"] == "static")
    assert static["available"] is True


def test_static_install(api, admin):
    site = create_site(api, "static.example")
    response = api("POST", f"/api/websites/{site['id']}/apps/install", json={"app": "static"})
    assert response.status_code == 200, response.text
    index = Path(site["document_root"]) / "index.html"
    assert index.exists()
    assert "static.example" in index.read_text()
    again = api("POST", f"/api/websites/{site['id']}/apps/install", json={"app": "static"})
    assert again.status_code == 400


def test_node_scaffold(api, admin):
    site = create_site(api, "node.example", runtime="node", app_port=4321)
    response = api("POST", f"/api/websites/{site['id']}/apps/install", json={"app": "node"})
    assert response.status_code == 200, response.text
    root = Path(site["document_root"]).parent
    assert (root / "server.js").exists()
    assert (root / "package.json").exists()
    config = api("GET", f"/api/websites/{site['id']}/config").json()
    assert "127.0.0.1:4321" in config["nginx"]


def test_python_scaffold(api, admin):
    site = create_site(api, "python.example", runtime="python", app_port=5055)
    response = api("POST", f"/api/websites/{site['id']}/apps/install", json={"app": "python"})
    assert response.status_code == 200, response.text
    assert (Path(site["document_root"]).parent / "app.py").exists()


def test_laravel_requires_third_party_consent(api, admin):
    site = create_site(api, "laravel.example", runtime="php")
    response = api("POST", f"/api/websites/{site['id']}/apps/install", json={"app": "laravel"})
    assert response.status_code == 400
    assert "third-party" in response.json()["detail"]


@pytest.fixture()
def package_server(tmp_path):
    serve_dir = tmp_path / "serve"
    serve_dir.mkdir()
    payload = b"verified-package-bytes" * 1000
    (serve_dir / "pkg.bin").write_bytes(payload)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(serve_dir))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server, payload
    server.shutdown()


def test_download_checksum_enforced(tmp_path, package_server):
    server, payload = package_server
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}/pkg.bin"
    destination = tmp_path / "download.bin"
    download_verified(url, hashlib.sha256(payload).hexdigest(), destination)
    assert destination.read_bytes() == payload

    bad_destination = tmp_path / "bad.bin"
    with pytest.raises(AppError):
        download_verified(url, "0" * 64, bad_destination)
    assert not bad_destination.exists()


def test_unsafe_tar_members_rejected(tmp_path):
    package = tmp_path / "evil.tar.gz"
    with tarfile.open(package, "w:gz") as tar:
        info = tarfile.TarInfo("../escape.txt")
        info.size = 4
        tar.addfile(info, __import__("io").BytesIO(b"evil"))
    with pytest.raises(AppError):
        _extract_package(package, tmp_path / "out")


def test_symlink_archive_rejected(tmp_path):
    package = tmp_path / "link.tar"
    with tarfile.open(package, "w") as tar:
        info = tarfile.TarInfo("link")
        info.type = tarfile.SYMTYPE
        info.linkname = "/etc/passwd"
        tar.addfile(info)
    with pytest.raises(AppError):
        _extract_package(package, tmp_path / "out")
