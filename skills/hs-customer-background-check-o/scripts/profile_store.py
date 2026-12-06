#!/usr/bin/env python3
"""Validate and store the user's product card on this computer only."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path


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


def card_path() -> Path:
    return data_root() / SKILL_ID / FILE_NAME


def check_values(value: object, path: str, errors: list[str]) -> None:
    """Allow only text and lists of text, and refuse credentials or email addresses."""
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = f"{path}.{key}"
            if SENSITIVE_KEY.search(str(key)):
                errors.append(f"{child_path}：产品卡不能保存账号、密码或密钥")
            check_values(child, child_path, errors)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            if isinstance(child, (dict, list)):
                errors.append(f"{path}[{index}] 只能是文字")
            else:
                check_values(child, f"{path}[{index}]", errors)
    elif isinstance(value, str):
        if EMAIL.search(value):
            errors.append(f"{path}：产品卡不能保存邮箱；客户和联系人信息只写在单次调查里")
    elif value is not None and not isinstance(value, (int, float, bool)):
        errors.append(f"{path} 的类型无法保存")


def load_input(path: Path) -> dict:
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("产品卡过大；只保存产品事实和筛选标准，不保存客户资料或附件")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("产品卡顶层必须是 JSON 对象")
    data.pop("_meta", None)
    missing = sorted(set(SECTIONS) - set(data))
    unknown = sorted(set(data) - set(SECTIONS))
    if missing:
        raise ValueError("缺少顶层字段：" + ", ".join(missing))
    if unknown:
        raise ValueError("存在未定义的顶层字段：" + ", ".join(unknown))
    errors: list[str] = []
    for section, expected in SECTIONS.items():
        if not isinstance(data[section], expected):
            errors.append(f"{section} 必须是{'对象' if expected is dict else '数组'}")
    if not errors:
        name = data["product"].get("name")
        if not isinstance(name, str) or not name.strip():
            errors.append("product.name 不能为空：至少写清楚这是什么产品")
        for section in SECTIONS:
            check_values(data[section], section, errors)
    if errors:
        raise ValueError("\n- " + "\n- ".join(errors))
    return data


def cmd_show() -> int:
    path = card_path()
    if not path.exists():
        print(json.dumps({"status": "missing", "path": str(path)}, ensure_ascii=False, indent=2))
        return 0
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"产品卡无法读取：{exc}", file=sys.stderr)
        return 2
    print(json.dumps({"status": "ready", "path": str(path), "product_card": data}, ensure_ascii=False, indent=2))
    return 0


def cmd_validate(input_path: Path) -> int:
    try:
        load_input(input_path)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"产品卡校验失败：{exc}", file=sys.stderr)
        return 2
    print("产品卡校验通过")
    return 0


def cmd_save(input_path: Path, confirmed: bool) -> int:
    if not confirmed:
        print("拒绝写入：请先向用户展示产品卡内容和保存路径，获得确认后再加 --confirm", file=sys.stderr)
        return 2
    try:
        data = load_input(input_path)
        target = card_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            **data,
            "_meta": {
                "skill": SKILL_ID,
                "card_version": 1,
                "saved_at": datetime.now(timezone.utc).isoformat(),
            },
        }
        temporary = target.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if os.name != "nt":
            temporary.chmod(0o600)
        os.replace(temporary, target)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"产品卡保存失败：{exc}", file=sys.stderr)
        return 2
    print(f"已保存：{target}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("path", help="显示产品卡保存路径")
    subparsers.add_parser("show", help="显示已保存的产品卡；不存在时返回保存路径")
    validate_parser = subparsers.add_parser("validate", help="校验产品卡但不写入")
    validate_parser.add_argument("--input", required=True, type=Path)
    save_parser = subparsers.add_parser("save", help="校验并保存产品卡")
    save_parser.add_argument("--input", required=True, type=Path)
    save_parser.add_argument("--confirm", action="store_true", help="确认用户已同意本次写入")
    args = parser.parse_args()
    if args.command == "path":
        print(card_path())
        return 0
    if args.command == "show":
        return cmd_show()
    if args.command == "validate":
        return cmd_validate(args.input)
    return cmd_save(args.input, args.confirm)


if __name__ == "__main__":
    raise SystemExit(main())
