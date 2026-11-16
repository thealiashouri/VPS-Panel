"""File manager operations and traversal/zip-slip protections."""

from __future__ import annotations

import io
import tarfile
import zipfile
from pathlib import Path

import pytest

from conftest import create_site
from panel.services.files import FileError, FileManager, PathTraversalError


def test_file_crud(api, admin):
    site = create_site(api, "files.example")
    base = f"/api/websites/{site['id']}/files"
    assert api("POST", f"{base}/mkdir", json={"path": "assets"}).status_code == 200
    written = api("PUT", f"{base}/content", json={"path": "assets/app.txt", "content": "hello world"})
    assert written.status_code == 200
    read = api("GET", f"{base}/read?path=assets/app.txt").json()
    assert read["content"] == "hello world"
    renamed = api("POST", f"{base}/rename", json={"path": "assets/app.txt", "name": "main.txt"})
    assert renamed.status_code == 200
    copied = api("POST", f"{base}/copy", json={"source": "assets/main.txt", "destination": "assets/copy.txt"})
    assert copied.status_code == 200
    moved = api("POST", f"{base}/move", json={"source": "assets/copy.txt", "destination": "copy.txt"})
    assert moved.status_code == 200
    chmod = api("POST", f"{base}/chmod", json={"path": "copy.txt", "mode": "640"})
    assert chmod.status_code == 200
    found = api("GET", f"{base}/search?q=main").json()
    assert any(entry["path"] == "assets/main.txt" for entry in found)
    usage = api("GET", f"{base}/usage").json()
    assert usage["files"] >= 1
    listing = api("GET", f"{base}?path=").json()
    assert any(entry["name"] == "assets" and entry["is_dir"] for entry in listing["entries"])


def test_upload_download_and_delete(api, admin):
    site = create_site(api, "upload.example")
    base = f"/api/websites/{site['id']}/files"
    upload = admin["client"].post(
        f"{base}/upload",
        files={"file": ("notes.txt", b"uploaded-content")},
        data={"path": ""},
        headers={"X-CSRF-Token": admin["csrf"]},
    )
    assert upload.status_code == 200, upload.text
    download = api("GET", f"{base}/download?path=notes.txt")
    assert download.content == b"uploaded-content"
    deleted = api("POST", f"{base}/delete", json={"path": "notes.txt"})
    assert deleted.status_code == 200


def test_traversal_is_blocked(api, admin):
    site = create_site(api, "jail.example")
    base = f"/api/websites/{site['id']}/files"
    assert api("GET", f"{base}?path=../../").status_code == 403
    assert api("GET", f"{base}/read?path=../../etc/passwd").status_code == 403
    assert api("GET", f"{base}/read?path=/etc/passwd").status_code == 403
    assert api("PUT", f"{base}/content", json={"path": "../escape.txt", "content": "x"}).status_code == 403


def test_archive_create_and_extract(api, admin):
    site = create_site(api, "archive.example")
    base = f"/api/websites/{site['id']}/files"
    api("POST", f"{base}/mkdir", json={"path": "src"})
    api("PUT", f"{base}/content", json={"path": "src/file.txt", "content": "archived"})
    created = api("POST", f"{base}/zip", json={"paths": ["src"], "destination": "src.zip"})
    assert created.status_code == 200, created.text
    api("POST", f"{base}/mkdir", json={"path": "out"})
    extracted = api("POST", f"{base}/extract", json={"archive": "src.zip", "destination": "out"})
    assert extracted.status_code == 200, extracted.text
    assert (Path(site["document_root"]) / "out" / "src" / "file.txt").read_text() == "archived"


def test_manager_rejects_zip_slip(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    archive_path = root / "evil.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("../escaped.txt", "owned")
    manager = FileManager(root)
    with pytest.raises(PathTraversalError):
        manager.extract("evil.zip", "out")
    assert not (tmp_path / "escaped.txt").exists()


def test_manager_rejects_tar_links(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    archive_path = root / "evil.tar"
    with tarfile.open(archive_path, "w") as archive:
        info = tarfile.TarInfo("link")
        info.type = tarfile.SYMTYPE
        info.linkname = "/etc/passwd"
        archive.addfile(info)
    manager = FileManager(root)
    with pytest.raises(FileError):
        manager.extract("evil.tar", "out")


def test_upload_limit(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    manager = FileManager(root, upload_max_mb=1)
    with pytest.raises(FileError):
        manager.save_stream("", "big.bin", io.BytesIO(b"x" * (2 * 1024 * 1024)))
    assert not (root / "big.bin").exists()


def test_symlink_escape_blocked(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("secret")
    link = root / "escape"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable on this host")
    manager = FileManager(root)
    with pytest.raises(PathTraversalError):
        manager.read_text("escape")


def test_editor_limits(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    manager = FileManager(root, edit_max_kb=1)
    with pytest.raises(FileError):
        manager.write_text("large.txt", "x" * 2048)
    (root / "binary.bin").write_bytes(b"\x00\x01\x02")
    with pytest.raises(FileError):
        manager.read_text("binary.bin")
