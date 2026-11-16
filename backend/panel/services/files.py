"""Jailed file manager for website document roots.

Every path request is resolved on the server and must stay inside the configured
root; the browser-side value is never trusted.  Symlinks are rejected when their
target escapes the jail, archives are checked entry by entry (zip-slip), and
upload sizes are enforced while streaming.
"""

from __future__ import annotations

import os
import shutil
import stat
import tarfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO

CHUNK = 1024 * 256


class FileError(ValueError):
    pass


class PathTraversalError(FileError):
    pass


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).replace(microsecond=0).isoformat()


class FileManager:
    def __init__(self, root: Path, *, edit_max_kb: int = 1024, upload_max_mb: int = 512) -> None:
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise FileError("Document root does not exist")
        self.edit_max = edit_max_kb * 1024
        self.upload_max = upload_max_mb * 1024 * 1024

    def resolve(self, relative: str = "", *, allow_missing: bool = False) -> Path:
        raw = (relative or "").replace("\\", "/").strip()
        if "\x00" in raw:
            raise PathTraversalError("Invalid path")
        if raw.startswith("/") or (len(raw) > 1 and raw[1] == ":"):
            raise PathTraversalError("Absolute paths are not allowed")
        parts = [p for p in raw.split("/") if p not in ("", ".")]
        if any(p == ".." for p in parts):
            raise PathTraversalError("Path traversal is not allowed")
        candidate = self.root.joinpath(*parts) if parts else self.root
        resolved = candidate.resolve()
        if not resolved.is_relative_to(self.root):
            raise PathTraversalError("Path escapes the website directory")
        if not allow_missing and not resolved.exists():
            raise FileError("File or directory not found")
        return resolved

    def relative(self, path: Path) -> str:
        rel = path.resolve().relative_to(self.root)
        return "" if str(rel) == "." else rel.as_posix()

    def info(self, path: Path) -> dict:
        st = path.lstat()
        is_link = stat.S_ISLNK(st.st_mode)
        return {
            "name": path.name if path != self.root else "",
            "path": self.relative(path),
            "is_dir": path.is_dir(),
            "is_link": is_link,
            "size": 0 if path.is_dir() else st.st_size,
            "modified": _iso(st.st_mtime),
            "permissions": oct(stat.S_IMODE(st.st_mode))[2:].zfill(4),
        }

    def list(self, relative: str = "", *, limit: int = 2000) -> dict:
        directory = self.resolve(relative)
        if not directory.is_dir():
            raise FileError("Not a directory")
        entries = []
        for index, entry in enumerate(sorted(directory.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))):
            if index >= limit:
                break
            try:
                entries.append(self.info(entry))
            except OSError:
                continue
        return {
            "path": self.relative(directory),
            "parent": None if directory == self.root else self.relative(directory.parent),
            "entries": entries,
            "usage": self.directory_usage(directory),
        }

    def read_text(self, relative: str) -> dict:
        path = self.resolve(relative)
        if not path.is_file():
            raise FileError("Not a regular file")
        if path.stat().st_size > self.edit_max:
            raise FileError(f"File is larger than the {self.edit_max // 1024} KB editor limit")
        data = path.read_bytes()
        if b"\x00" in data[:8192]:
            raise FileError("Binary files cannot be edited in the browser")
        return {
            "path": self.relative(path),
            "content": data.decode("utf-8", errors="replace"),
            "size": len(data),
        }

    def write_text(self, relative: str, content: str) -> dict:
        if len(content.encode("utf-8")) > self.edit_max:
            raise FileError("Content exceeds the editor size limit")
        path = self.resolve(relative, allow_missing=True)
        if path == self.root:
            raise FileError("Cannot write to the root path")
        if path.exists() and path.is_dir():
            raise FileError("Target is a directory")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".vpspanel-tmp")
        tmp.write_text(content, encoding="utf-8")
        os.replace(tmp, path)
        return self.info(path)

    def mkdir(self, relative: str) -> dict:
        path = self.resolve(relative, allow_missing=True)
        if path == self.root:
            raise FileError("Directory already exists")
        path.mkdir(parents=False, exist_ok=False)
        return self.info(path)

    def rename(self, relative: str, new_name: str) -> dict:
        source = self.resolve(relative)
        if source == self.root:
            raise FileError("Cannot rename the website root")
        name = (new_name or "").strip()
        if not name or "/" in name or "\\" in name or name in {".", ".."}:
            raise FileError("Invalid file name")
        target = source.with_name(name)
        if not target.resolve().is_relative_to(self.root):
            raise PathTraversalError("Invalid target")
        if target.exists():
            raise FileError("A file with that name already exists")
        source.rename(target)
        return self.info(target)

    def delete(self, relative: str, *, recursive: bool = False) -> None:
        path = self.resolve(relative)
        if path == self.root:
            raise FileError("Refusing to delete the website root")
        if path.is_dir():
            if not recursive:
                if any(path.iterdir()):
                    raise FileError("Directory is not empty; confirm recursive delete")
                path.rmdir()
            else:
                shutil.rmtree(path)
        else:
            path.unlink()

    def copy(self, source_rel: str, dest_rel: str) -> dict:
        source = self.resolve(source_rel)
        destination = self.resolve(dest_rel, allow_missing=True)
        if not destination.is_relative_to(self.root) or destination == self.root:
            raise PathTraversalError("Invalid destination")
        if source == self.root or source.is_relative_to(destination):
            raise FileError("Cannot copy a directory into itself")
        if destination.exists():
            raise FileError("Destination already exists")
        if source.is_dir():
            shutil.copytree(source, destination)
        else:
            shutil.copy2(source, destination)
        return self.info(destination)

    def move(self, source_rel: str, dest_rel: str) -> dict:
        source = self.resolve(source_rel)
        destination = self.resolve(dest_rel, allow_missing=True)
        if source == self.root:
            raise FileError("Cannot move the website root")
        if destination == self.root or destination.exists():
            raise FileError("Destination already exists")
        if source.is_dir() and destination.is_relative_to(source):
            raise FileError("Cannot move a directory into itself")
        shutil.move(str(source), str(destination))
        return self.info(destination)

    def save_stream(self, directory_rel: str, filename: str, stream: BinaryIO, *, overwrite: bool = False) -> dict:
        directory = self.resolve(directory_rel)
        if not directory.is_dir():
            raise FileError("Upload target is not a directory")
        clean = os.path.basename((filename or "").replace("\\", "/"))
        if not clean or clean in {".", ".."} or "\x00" in clean:
            raise FileError("Invalid file name")
        target = self.resolve((Path(directory_rel) / clean).as_posix(), allow_missing=True)
        if target.exists() and not overwrite:
            raise FileError("File already exists")
        written = 0
        with target.open("wb") as handle:
            while True:
                chunk = stream.read(CHUNK)
                if not chunk:
                    break
                written += len(chunk)
                if written > self.upload_max:
                    handle.close()
                    target.unlink(missing_ok=True)
                    raise FileError(f"Upload exceeds the {self.upload_max // (1024 * 1024)} MB limit")
                handle.write(chunk)
        return self.info(target)

    def create_zip(self, paths: list[str], destination: str) -> dict:
        dest = self.resolve(destination, allow_missing=True)
        if not dest.is_relative_to(self.root):
            raise PathTraversalError("Invalid archive destination")
        if dest.exists():
            raise FileError("Archive already exists")
        sources = [self.resolve(p) for p in paths]
        if not sources:
            raise FileError("Select at least one file")
        with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for source in sources:
                if source == self.root:
                    raise FileError("Cannot archive the website root itself")
                if source.is_dir():
                    base = source.parent
                    for current_root, dirs, files in os.walk(source):
                        for name in files:
                            full = Path(current_root) / name
                            archive.write(full, full.relative_to(base).as_posix())
                        for name in dirs:
                            full = Path(current_root) / name
                            archive.write(full, full.relative_to(base).as_posix() + "/")
                else:
                    archive.write(source, source.relative_to(self.root).as_posix())
        return self.info(dest)

    def extract(self, archive_rel: str, destination_rel: str = "") -> dict:
        archive_path = self.resolve(archive_rel)
        destination = self.resolve(destination_rel, allow_missing=True)
        destination.mkdir(parents=True, exist_ok=True)
        if zipfile.is_zipfile(archive_path):
            with zipfile.ZipFile(archive_path) as archive:
                for member in archive.infolist():
                    self._safe_member(destination, member.filename)
                archive.extractall(destination)
        elif tarfile.is_tarfile(archive_path):
            with tarfile.open(archive_path) as archive:
                for member in archive.getmembers():
                    self._safe_member(destination, member.name)
                    if member.issym() or member.islnk():
                        raise FileError("Archives containing links cannot be extracted")
                    if not (member.isfile() or member.isdir()):
                        raise FileError("Unsupported archive member type")
                archive.extractall(destination, filter="data")
        else:
            raise FileError("Unsupported archive format; use ZIP, TAR, TAR.GZ or TGZ")
        return self.info(destination)

    def _safe_member(self, destination: Path, name: str) -> None:
        normalized = name.replace("\\", "/")
        if normalized.startswith("/") or any(part == ".." for part in normalized.split("/")):
            raise PathTraversalError(f"Archive member escapes the target directory: {name}")
        target = (destination / normalized).resolve()
        if not target.is_relative_to(self.root):
            raise PathTraversalError(f"Archive member escapes the website directory: {name}")

    def chmod(self, relative: str, mode: str, *, recursive: bool = False) -> dict:
        path = self.resolve(relative)
        cleaned = (mode or "").strip()
        if not cleaned.isdigit() or len(cleaned) > 4:
            raise FileError("Permissions must be an octal mode such as 644 or 755")
        value = int(cleaned, 8)
        if value > 0o777 or value & 0o7000:
            raise FileError("Only permission bits 000-777 are allowed (no setuid/setgid/sticky)")
        targets = [path]
        if recursive and path.is_dir():
            targets = [path, *path.rglob("*")]
        for target in targets:
            os.chmod(target, value)
        return self.info(path)

    def directory_usage(self, directory: Path | None = None) -> dict:
        target = directory or self.root
        total = 0
        files = 0
        for current_root, _dirs, names in os.walk(target):
            for name in names:
                try:
                    total += (Path(current_root) / name).lstat().st_size
                    files += 1
                except OSError:
                    continue
        disk = shutil.disk_usage(target)
        return {
            "bytes": total,
            "files": files,
            "disk_total": disk.total,
            "disk_free": disk.free,
        }

    def search(self, query: str, *, limit: int = 200) -> list[dict]:
        needle = (query or "").strip().lower()
        if len(needle) < 2:
            raise FileError("Enter at least two characters to search")
        results: list[dict] = []
        for current_root, dirs, names in os.walk(self.root):
            dirs[:] = [d for d in dirs if d not in {".git", "node_modules", "vendor"}]
            for name in names + dirs:
                if needle in name.lower():
                    try:
                        results.append(self.info(Path(current_root) / name))
                    except OSError:
                        continue
                    if len(results) >= limit:
                        return results
        return results
