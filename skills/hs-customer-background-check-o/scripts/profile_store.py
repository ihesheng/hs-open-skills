#!/usr/bin/env python3
"""Validate and store the user's product card on this computer only."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import stat
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


SKILL_ID = "hs-customer-background-check-o"
FILE_NAME = "product-card.json"
SECTIONS = {
    "product": dict,
    "not_provided": list,
    "ideal_customers": dict,
    "risk_policy": dict,
}
SENSITIVE_KEY = re.compile(r"(?:password|passwd|secret|token|api[_-]?key|private[_-]?key|credential)", re.I)
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
MAX_BYTES = 64 * 1024


def data_root() -> Path:
    override = os.environ.get("OPEN_TRADE_SKILLS_DATA_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA", "").strip()
        return Path(base) / "OpenTradeSkills" if base else Path.home() / "AppData" / "Local" / "OpenTradeSkills"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "OpenTradeSkills"
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    return (Path(xdg).expanduser() if xdg else Path.home() / ".config") / "open-trade-skills"


FIELDS = {
    "product": {
        "name": str, "specs": list, "process": list, "customization": list,
        "moq": str, "lead_time": str, "certifications": list,
    },
    "ideal_customers": {"markets": list, "customer_types": list, "exclude": list},
    "risk_policy": {
        "acceptable_payment_terms": list, "unacceptable_payment_terms": list,
        "must_verify": list, "restricted_countries": list,
    },
}
RESERVED = {"con", "prn", "aux", "nul", *(f"{p}{n}" for p in ("com", "lpt") for n in range(1, 10))}


def check_id(value: str, *, legacy: bool = True) -> str:
    if (
        not isinstance(value, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,47}", value)
        or value in RESERVED or (value == "legacy" and not legacy)
    ):
        raise ValueError(f"无效的产品卡 ID：{value!r}")
    return value


def storage_dir() -> Path:
    return data_root() / SKILL_ID


def card_path(card_id: str = "legacy") -> Path:
    if check_id(card_id) == "legacy":
        return storage_dir() / FILE_NAME
    return storage_dir() / "cards" / f"{card_id}.json"


def check_directory(path: Path) -> None:
    for directory in (*reversed(path.parents), path):
        if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
            raise ValueError(f"目录不能是符号链接或非目录：{directory}")


@contextmanager
def open_directory(path: Path, *, create: bool = False, parent_fd: int | None = None):
    if os.name == "nt":
        check_directory(path)
        if create:
            path.mkdir(parents=True, exist_ok=True)
            check_directory(path)
        elif not path.is_dir():
            raise FileNotFoundError(str(path))
        yield None
        return

    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    if parent_fd is None:
        absolute = path.absolute()
        root = data_root().absolute()
        try:
            rel = absolute.relative_to(root)
            base = root.parent.resolve()
            parts = (root.name, *rel.parts)
        except ValueError:
            if absolute.is_symlink():
                raise ValueError(f"目录不能是符号链接或非目录：{absolute}")
            base = absolute.resolve()
            parts = ()
        fd = os.open(base, flags)
    else:
        parts = (path.name,)
        fd = os.dup(parent_fd)
    try:
        for part in parts:
            try:
                child = os.open(part, flags, dir_fd=fd)
            except FileNotFoundError:
                if not create:
                    raise
                try:
                    os.mkdir(part, mode=0o700, dir_fd=fd)
                except FileExistsError:
                    pass
                child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def local_path(path: Path, fd: int | None) -> str | Path:
    return path if fd is None else path.name


def regular_file_exists(path: Path, fd: int | None) -> bool:
    if fd is None:
        check_directory(path.parent)
    try:
        info = os.stat(local_path(path, fd), dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"文件不能是符号链接或非普通文件：{path}")
    return True


def file_exists(path: Path) -> bool:
    try:
        with open_directory(path.parent) as fd:
            return regular_file_exists(path, fd)
    except FileNotFoundError:
        return False


def open_regular(path: Path, fd: int | None, flags: int) -> int:
    regular_file_exists(path, fd)
    if fd is not None:
        flags |= os.O_NOFOLLOW | os.O_NONBLOCK
    handle = os.open(local_path(path, fd), flags | getattr(os, "O_BINARY", 0), 0o600, dir_fd=fd)
    if not stat.S_ISREG(os.fstat(handle).st_mode):
        os.close(handle)
        raise ValueError(f"文件不能是符号链接或非普通文件：{path}")
    return handle


def read_json(path: Path, *, parent_fd: int | None = None) -> dict:
    if parent_fd is None and os.name != "nt":
        with open_directory(path.parent) as fd:
            return read_json(path, parent_fd=fd)
    with os.fdopen(open_regular(path, parent_fd, os.O_RDONLY), "rb") as handle:
        payload = handle.read(MAX_BYTES + 1)
    if len(payload) > MAX_BYTES:
        raise ValueError("JSON 文件超过 64 KB")
    data = json.loads(payload.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("顶层必须是 JSON 对象")
    return data


def check_sensitive(value: object, path: str, errors: list[str]) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = f"{path}.{key}" if path else key
            if SENSITIVE_KEY.search(key):
                errors.append(f"{child_path}：产品卡不能保存账号、密码或密钥")
            check_sensitive(child, child_path, errors)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            check_sensitive(child, f"{path}[{index}]", errors)
    elif isinstance(value, str) and EMAIL.search(value):
        errors.append(f"{path}：产品卡不能保存邮箱")


def check_field(value: object, expected: type, path: str, errors: list[str]) -> bool:
    if not isinstance(value, expected):
        label = {str: "文字", dict: "对象", list: "数组"}[expected]
        errors.append(f"{path} 必须是{label}")
        return False
    if expected is list:
        for index, item in enumerate(value):
            if not isinstance(item, str):
                errors.append(f"{path}[{index}] 只能是文字")
    return True


def validate_card(data: dict, *, legacy: bool = False) -> list[str]:
    errors: list[str] = []
    check_sensitive(data, "", errors)
    for field in sorted(data.keys() - SECTIONS.keys() - {"_meta"}):
        errors.append(f"{field} 是未定义的顶层字段，请修正产品卡")
    for section, expected in SECTIONS.items():
        if section not in data:
            errors.append(f"缺少顶层字段：{section}")
            continue
        value = data[section]
        if not check_field(value, expected, section, errors) or expected is not dict:
            continue
        fields = FIELDS[section]
        for field, child in value.items():
            path = f"{section}.{field}"
            if field in fields:
                check_field(child, fields[field], path, errors)
            else:
                errors.append(f"{path} 是未定义字段，请修正产品卡")
    product = data.get("product")
    if isinstance(product, dict):
        name = product.get("name")
        if not isinstance(name, str) or not name.strip():
            errors.append("product.name 不能为空：至少写清楚这是什么产品")
    if errors and not legacy:
        raise ValueError("\n- " + "\n- ".join(errors))
    return errors


@contextmanager
def store_lock():
    directory = storage_dir()
    with open_directory(directory, create=True) as fd:
        lock = open_regular(directory / ".lock", fd, os.O_RDWR | os.O_CREAT)
        try:
            if os.name == "nt":
                import msvcrt

                # Windows permits locking a byte beyond EOF.
                msvcrt.locking(lock, msvcrt.LK_LOCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX)
            yield fd
        finally:
            os.close(lock)


def atomic_write(path: Path, data: dict, fd: int | None, *, overwrite: bool = True) -> None:
    payload = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if len(payload) > MAX_BYTES:
        raise ValueError("保存后的 JSON 文件超过 64 KB")
    regular_file_exists(path, fd)
    target = local_path(path, fd)
    temporary = local_path(path.with_name(f".tmp-{uuid4().hex}"), fd)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    temporary_fd = os.open(temporary, flags, 0o600, dir_fd=fd)
    try:
        with os.fdopen(temporary_fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        if overwrite:
            if fd is None:
                os.replace(temporary, target)
            else:
                os.replace(temporary, target, src_dir_fd=fd, dst_dir_fd=fd)
        else:
            try:
                if fd is None:
                    os.link(temporary, target)
                else:
                    os.link(temporary, target, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
            except FileExistsError:
                raise ValueError(f"产品卡已存在，请明确传入 --overwrite：{path}") from None
    finally:
        try:
            os.unlink(temporary, dir_fd=fd)
        except FileNotFoundError:
            pass


def active_id(*, parent_fd: int | None = None) -> str | None:
    path = storage_dir() / "active.json"
    try:
        pointer = read_json(path, parent_fd=parent_fd)
    except FileNotFoundError:
        return None
    if set(pointer) != {"active_id"}:
        raise ValueError("active.json 必须仅包含 active_id")
    return check_id(pointer["active_id"])


def named_ids() -> list[str]:
    directory = storage_dir() / "cards"
    try:
        with open_directory(directory) as fd:
            return [
                check_id(Path(name).stem, legacy=False)
                for name in sorted(os.listdir(directory if fd is None else fd))
                if name.endswith(".json") and regular_file_exists(directory / name, fd)
            ]
    except FileNotFoundError:
        return []


def read_card(card_id: str, *, parent_fd: int | None = None) -> tuple[Path, dict, list[str]]:
    path = card_path(card_id)
    data = read_json(path, parent_fd=parent_fd)
    return path, data, validate_card(data, legacy=card_id == "legacy")


def card_entries(ids: list[str], active: str | None) -> list[dict]:
    entries = []
    for card_id in ids:
        path, data, _ = read_card(card_id)
        meta = data.get("_meta")
        saved_at = meta.get("saved_at") if isinstance(meta, dict) else None
        product = data.get("product")
        entries.append({
            "id": card_id, "product_name": product.get("name") if isinstance(product, dict) else None,
            "saved_at": saved_at if isinstance(saved_at, str) else None,
            "is_active": card_id == active, "is_legacy": card_id == "legacy", "path": str(path),
        })
    return entries


def emit(data: dict) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def show(card_id: str | None) -> None:
    if card_id is None:
        card_id = active_id()
        if card_id is None:
            if file_exists(card_path()):
                card_id = "legacy"
            else:
                ids = named_ids()
                if not ids:
                    emit({"status": "missing", "path": str(card_path())})
                    return
                if len(ids) > 1:
                    emit({
                        "status": "select_required", "cards": card_entries(ids, None),
                        "message": "请指定 --id 或用 use 设置默认产品卡",
                    })
                    return
                card_id = ids[0]
    path, data, warnings = read_card(card_id)
    result = {"status": "ready", "card_id": card_id, "path": str(path), "product_card": data}
    if warnings:
        result["warnings"] = warnings
    emit(result)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    for command in ("path", "show", "list", "validate", "save", "use", "delete"):
        sub = subparsers.add_parser(command)
        if command in {"path", "show", "save", "use", "delete"}:
            sub.add_argument("--id", required=command in {"use", "delete"})
        if command in {"validate", "save"}:
            sub.add_argument("--input", required=True, type=Path)
        if command in {"save", "use", "delete"}:
            sub.add_argument("--confirm", action="store_true")
        if command == "save":
            sub.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    try:
        command = args.command
        if command in {"save", "use", "delete"} and not args.confirm:
            raise ValueError("拒绝写入：请先获得用户确认，再加 --confirm")
        if command == "path":
            path = card_path(args.id if args.id is not None else active_id() or "legacy")
            file_exists(path)
            print(path)
        elif command == "show":
            show(args.id)
        elif command == "list":
            active = active_id()
            ids = named_ids()
            if file_exists(card_path()):
                ids.insert(0, "legacy")
            emit({"storage_dir": str(storage_dir()), "active_id": active, "cards": card_entries(ids, active)})
        elif command in {"validate", "save"}:
            data = read_json(args.input)
            validate_card(data)
            if command == "validate":
                print("产品卡校验通过")
            else:
                card_id = "legacy" if args.id is None else check_id(args.id, legacy=False)
                target = card_path(card_id)
                data["_meta"] = {
                    "skill": SKILL_ID, "card_version": 1,
                    "saved_at": datetime.now(timezone.utc).isoformat(),
                }
                with store_lock() as root_fd:
                    if card_id == "legacy":
                        atomic_write(target, data, root_fd)
                    else:
                        with open_directory(target.parent, create=True, parent_fd=root_fd) as fd:
                            atomic_write(target, data, fd, overwrite=args.overwrite)
                print(f"已保存：{target}")
        elif command == "use":
            target = card_path(args.id)
            with store_lock() as root_fd:
                if args.id == "legacy":
                    read_card(args.id, parent_fd=root_fd)
                else:
                    with open_directory(target.parent, parent_fd=root_fd) as fd:
                        read_card(args.id, parent_fd=fd)
                atomic_write(storage_dir() / "active.json", {"active_id": args.id}, root_fd)
        else:
            target = card_path(check_id(args.id, legacy=False))
            with store_lock() as root_fd:
                with open_directory(target.parent, parent_fd=root_fd) as fd:
                    if not regular_file_exists(target, fd):
                        raise ValueError(f"产品卡不存在：{target}")
                    os.unlink(local_path(target, fd), dir_fd=fd)
                    if active_id(parent_fd=root_fd) == args.id:
                        os.unlink(local_path(storage_dir() / "active.json", root_fd), dir_fd=root_fd)
    except (OSError, ValueError, RecursionError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
