"""Write-ahead file transaction for install/update/uninstall; no shell operations."""
import base64
import hashlib
import json
import os
from pathlib import Path

from .display_setup import atomic_write


def digest(data):
    return hashlib.sha256(data).hexdigest()


def snapshot(path):
    path = Path(path)
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError(f"Refusing non-regular managed file: {path}")
    if not path.exists():
        return None
    info = path.stat()
    return {"data": base64.b64encode(path.read_bytes()).decode("ascii"),
            "mode": info.st_mode & 0o777, "uid": info.st_uid, "gid": info.st_gid}


def matches(path, saved):
    return not path.exists() if saved is None else path.is_file() and path.read_bytes() == base64.b64decode(saved["data"])


def restore(path, saved):
    if saved is None:
        if path.exists():
            path.unlink()
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(path, base64.b64decode(saved["data"]), mode=saved["mode"])
        if hasattr(os, "chown"):
            os.chown(path, saved["uid"], saved["gid"])


class FileTransaction:
    def __init__(self, state_path, state, save, allowed):
        self.state_path, self.state, self.save, self.allowed = Path(state_path), state, save, allowed

    def validate_path(self, path):
        path = Path(path)
        if not path.is_absolute() or not self.allowed(path):
            raise ValueError(f"Path is outside managed installation locations: {path}")
        snapshot(path)
        return path

    def put(self, path, data, mode=0o644, editable=False):
        path = self.validate_path(path)
        key = str(path)
        records = self.state.setdefault("files", {})
        record = records.get(key)
        current = snapshot(path)
        if record:
            current_hash = digest(path.read_bytes()) if current else None
            if current_hash != record["after_sha256"]:
                if record.get("editable") and current is not None:
                    return False  # Keep local board/runtime settings across upgrades.
                raise ValueError(f"Managed file changed outside installer: {path}")
        elif current is not None:
            raise ValueError(f"Unowned file will not be overwritten: {path}")
        if current and path.read_bytes() == data and current["mode"] == mode:
            return False
        self.state["pending"]["changes"].append({"path": key, "before": current,
                                                   "after_sha256": digest(data)})
        self.save(self.state)  # Journal before mutation.
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(path, data, mode)
        records[key] = {"before": record["before"] if record else current,
                        "after_sha256": digest(data), "editable": editable}
        self.save(self.state)
        return True

    def remove(self, path):
        """Retire an owned file while retaining its rollback/uninstall history."""
        path = self.validate_path(path)
        key = str(path)
        record = self.state.setdefault("files", {}).get(key)
        current = snapshot(path)
        if record is None:
            if current is None:
                return False
            raise ValueError(f"Unowned file will not be removed: {path}")
        current_hash = digest(path.read_bytes()) if current else None
        if current_hash != record["after_sha256"]:
            raise ValueError(f"Managed file changed outside installer: {path}")
        if current is None:
            return False
        if record["before"] is not None:
            raise ValueError(f"Retired file has an earlier owner; preserve and review {path}")
        self.state["pending"]["changes"].append({"path": key, "before": current,
                                                  "after_sha256": None})
        self.save(self.state)
        path.unlink()
        record["after_sha256"] = None
        self.save(self.state)
        return True

    def recover_files(self):
        for change in reversed(self.state["pending"]["changes"]):
            path = self.validate_path(change["path"])
            expected = change["after_sha256"]
            current_hash = digest(path.read_bytes()) if path.exists() else None
            if current_hash == expected:
                restore(path, change["before"])
            elif not matches(path, change["before"]):
                raise ValueError(f"Interrupted transaction found external edits; preserve and review {path}")

    def removal_plan(self, purge_editable=False):
        planned, preserved = [], []
        for key, record in self.state.get("files", {}).items():
            path = self.validate_path(key)
            current_hash = digest(path.read_bytes()) if path.exists() else None
            if current_hash != record["after_sha256"]:
                if record.get("editable") and not purge_editable:
                    preserved.append(str(path))
                    continue
                if record.get("editable") and purge_editable:
                    planned.append((path, record["before"]))
                    continue
                if matches(path, record["before"]):
                    continue  # Already restored after an interrupted uninstall.
                raise ValueError(f"Managed file changed; automatic removal stopped: {path}")
            planned.append((path, record["before"]))
        return planned, preserved
