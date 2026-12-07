#!/usr/bin/env python3
"""Validate a customer background check and render the report and contact list."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.parse import urlparse


MODES = {
    "inquiry": "已收到询盘",
    "prospect": "主动开发目标公司",
    "recheck": "老客户复查",
}
STATUS_LABELS = {
    "verified": "已核实",
    "self_reported": "公开自述",
    "inferred": "合理推断",
    "unverified": "待确认",
    "conflicting": "存在矛盾",
}
# verified needs a public link; self_reported and conflicting need a link or a named source
# (for example the inquiry email the user provided); inferred and unverified need neither.
SOURCED_STATUSES = {"verified", "self_reported", "conflicting"}
GRADES = {
    "A": "优先人工开发",
    "B": "先补证据再决定",
    "C": "暂不投入",
}
IMPORT_RESULTS = {
    "hit": "有记录",
    "no_hit": "未查到",
    "login_required": "需登录或付费",
    "unavailable": "无法访问",
    "not_covered": "不覆盖该国家或时段",
}
CHINA_ORIGIN = {
    "found": "发现中国出口商的交易记录",
    "not_found": "可查范围内未发现中国来源",
    "unknown": "无法判断",
}
CONTACT_CHANNELS = {
    "website": "官网与地图",
    "linkedin_xray": "领英 X-Ray",
    "facebook_or_social": "Facebook/社媒",
    "domain_email_dork": "公开邮箱/PDF 反查",
    "directory_or_filing": "展会/协会/工商名录",
    "other": "其他公开渠道",
}
CONTACT_RESULTS = {
    "hit": "有线索",
    "no_hit": "未查到",
    "blocked": "被限流或拦截",
    "login_required": "需登录或付费",
    "unavailable": "无法访问",
}
CONTACT_STATUSES = {
    "verified": "已核实",
    "self_reported": "公开自述",
    "unverified": "待确认",
}
RISK_LEVELS = {"low": 1, "medium": 2, "high": 3, "critical": 4}
RISK_LABELS = {"low": "低", "medium": "中", "high": "高", "critical": "严重"}
# Wording that turns "nothing found" into "never imported". Rejected when no source returned a hit.
ABSENCE_CLAIMS = ("无进口", "没有进口", "零进口", "从未进口", "从不进口", "不进口")
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def web_url(value: object, *, allow_empty: bool = False) -> bool:
    if allow_empty and (value is None or value == ""):
        return True
    if not isinstance(value, str):
        return False
    parsed = urlparse(value.strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def text(value: object, path: str, errors: list[str], *, optional: bool = False) -> str:
    if optional and (value is None or value == ""):
        return ""
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{path} 不能为空")
        return ""
    return value.strip()


def text_list(value: object, path: str, errors: list[str], *, optional: bool = True) -> list[str]:
    if value is None and optional:
        return []
    if not isinstance(value, list):
        errors.append(f"{path} 必须是数组")
        return []
    result: list[str] = []
    for index, item in enumerate(value):
        cleaned = text(item, f"{path}[{index}]", errors)
        if cleaned:
            result.append(cleaned)
    return result


def iso_date(value: object, path: str, errors: list[str]) -> str:
    cleaned = text(value, path, errors)
    if not cleaned:
        return ""
    if not DATE_PATTERN.match(cleaned):
        errors.append(f"{path} 必须是 YYYY-MM-DD 格式")
        return cleaned
    try:
        date.fromisoformat(cleaned)
    except ValueError:
        errors.append(f"{path} 不是有效日期")
    return cleaned


def choice(value: object, options: dict, path: str, errors: list[str]) -> str:
    cleaned = str(value or "").strip()
    if cleaned not in options:
        errors.append(f"{path} 必须是 {', '.join(options)} 之一")
    return cleaned


def obj(value: object, path: str, errors: list[str], *, optional: bool = False) -> dict:
    if optional and value is None:
        return {}
    if not isinstance(value, dict):
        errors.append(f"{path} 必须是对象")
        return {}
    return value


def items(value: object, path: str, errors: list[str]) -> list:
    if value is None:
        return []
    if not isinstance(value, list):
        errors.append(f"{path} 必须是数组")
        return []
    return value


def sourced(status: str, source_title: str, source_url: str, prefix: str, errors: list[str]) -> None:
    if not web_url(source_url, allow_empty=True):
        errors.append(f"{prefix}.source_url 必须为空或有效网页链接")
    elif status == "verified" and not source_url:
        errors.append(f"{prefix}.source_url：已核实（verified）必须附可打开的公开链接；没有链接请改为 self_reported 或 unverified")
    elif status in SOURCED_STATUSES and not source_url and not source_title:
        errors.append(f"{prefix}：{STATUS_LABELS[status]}需要写明来源（source_title 或 source_url）")


def validate(data: object) -> dict:
    errors: list[str] = []
    if not isinstance(data, dict):
        raise ValueError("输入文件顶层必须是 JSON 对象")

    mode = choice(data.get("mode"), MODES, "mode", errors)
    analysis_date = iso_date(data.get("analysis_date"), "analysis_date", errors)

    subject = obj(data.get("subject"), "subject", errors)
    website = str(subject.get("website", "") or "").strip()
    if not web_url(website, allow_empty=True):
        errors.append("subject.website 必须为空或 http/https 链接")
    inquiry_email = text(subject.get("inquiry_email"), "subject.inquiry_email", errors, optional=True)
    if inquiry_email and not EMAIL_PATTERN.match(inquiry_email):
        errors.append("subject.inquiry_email 不是有效邮箱")
    clean_subject = {
        "company_name": text(subject.get("company_name"), "subject.company_name", errors),
        "aliases": text_list(subject.get("aliases"), "subject.aliases", errors),
        "country": text(subject.get("country"), "subject.country", errors, optional=True),
        "website": website,
        "registration_id": text(subject.get("registration_id"), "subject.registration_id", errors, optional=True),
        "inquiry_contact": text(subject.get("inquiry_contact"), "subject.inquiry_contact", errors, optional=True),
        "inquiry_email": inquiry_email,
    }

    inquiry_facts = text_list(data.get("inquiry_facts"), "inquiry_facts", errors)
    if mode == "inquiry" and not inquiry_facts:
        errors.append("inquiry_facts：已收到询盘时，至少记录一条询盘原文中的事实")

    summary = obj(data.get("summary"), "summary", errors)
    next_actions = text_list(summary.get("next_actions"), "summary.next_actions", errors, optional=False)
    if not 1 <= len(next_actions) <= 3:
        errors.append("summary.next_actions 需要 1–3 个下一步动作")
    clean_summary = {
        "grade": choice(summary.get("grade"), GRADES, "summary.grade", errors),
        "grade_reason": text(summary.get("grade_reason"), "summary.grade_reason", errors),
        "key_evidence": text(summary.get("key_evidence"), "summary.key_evidence", errors),
        "biggest_gap": text(summary.get("biggest_gap"), "summary.biggest_gap", errors),
        "next_actions": next_actions,
    }

    business = obj(data.get("business"), "business", errors)
    clean_business = {
        "actual_business": text(business.get("actual_business"), "business.actual_business", errors),
        "customer_role": text(business.get("customer_role"), "business.customer_role", errors),
        "match_points": text_list(business.get("match_points"), "business.match_points", errors),
        "gaps": text_list(business.get("gaps"), "business.gaps", errors),
    }

    import_check = obj(data.get("import_check"), "import_check", errors)
    sources = items(import_check.get("sources"), "import_check.sources", errors)
    if not sources:
        errors.append("import_check.sources 至少记录一个查过的数据源；查不到也要写明查过哪里")
    clean_sources: list[dict] = []
    for index, source in enumerate(sources):
        prefix = f"import_check.sources[{index}]"
        if not isinstance(source, dict):
            errors.append(f"{prefix} 必须是对象")
            continue
        result = choice(source.get("result"), IMPORT_RESULTS, f"{prefix}.result", errors)
        url = str(source.get("url", "") or "").strip()
        if not web_url(url, allow_empty=True):
            errors.append(f"{prefix}.url 必须为空或有效网页链接")
        clean_sources.append(
            {
                "name": text(source.get("name"), f"{prefix}.name", errors),
                "url": url,
                "result": result,
                "coverage": text(
                    source.get("coverage"), f"{prefix}.coverage", errors, optional=result not in {"hit", "no_hit"}
                ),
            }
        )
    has_hit = any(item["result"] == "hit" for item in clean_sources)
    finding = text(import_check.get("finding"), "import_check.finding", errors)
    if finding and not has_hit and any(phrase in finding for phrase in ABSENCE_CLAIMS):
        errors.append("import_check.finding：没有任何数据源查到记录时，只能写“未查到能核验的进口记录”，不能写成没有进口")
    china_origin = choice(import_check.get("china_origin"), CHINA_ORIGIN, "import_check.china_origin", errors)
    if china_origin == "found" and not has_hit:
        errors.append("import_check.china_origin 为 found 时，至少要有一个数据源的 result 为 hit")
    suppliers = items(import_check.get("suppliers"), "import_check.suppliers", errors)
    if suppliers and not has_hit:
        errors.append("import_check.suppliers：没有任何数据源查到记录时，不能列出供应商")
    hit_sources = {item["name"] for item in clean_sources if item["result"] == "hit" and item["name"]}
    clean_suppliers: list[dict] = []
    for index, supplier in enumerate(suppliers):
        prefix = f"import_check.suppliers[{index}]"
        if not isinstance(supplier, dict):
            errors.append(f"{prefix} 必须是对象")
            continue
        source_name = text(supplier.get("source_name"), f"{prefix}.source_name", errors)
        if source_name and hit_sources and source_name not in hit_sources:
            errors.append(f"{prefix}.source_name 必须是 import_check.sources 中结果为 hit 的数据源名称")
        source_url = str(supplier.get("source_url", "") or "").strip()
        if not web_url(source_url, allow_empty=True):
            errors.append(f"{prefix}.source_url 必须为空或有效网页链接")
        last_seen = str(supplier.get("last_seen", "") or "").strip()
        if last_seen:
            last_seen = iso_date(last_seen, f"{prefix}.last_seen", errors)
        clean_suppliers.append(
            {
                "name": text(supplier.get("name"), f"{prefix}.name", errors),
                "country": text(supplier.get("country"), f"{prefix}.country", errors, optional=True),
                "evidence": text(supplier.get("evidence"), f"{prefix}.evidence", errors),
                "last_seen": last_seen,
                "source_name": source_name,
                "source_url": source_url,
            }
        )
    clean_import = {
        "sources": clean_sources,
        "finding": finding,
        "china_origin": china_origin,
        "suppliers": clean_suppliers,
    }

    contact_check = obj(data.get("contact_check"), "contact_check", errors)
    contact_sources = items(contact_check.get("sources"), "contact_check.sources", errors)
    if not contact_sources:
        errors.append("contact_check.sources 至少记录查过的联系人检索渠道；查不到也要留痕")
    clean_contact_sources: list[dict] = []
    for index, source in enumerate(contact_sources):
        prefix = f"contact_check.sources[{index}]"
        if not isinstance(source, dict):
            errors.append(f"{prefix} 必须是对象")
            continue
        clean_contact_sources.append(
            {
                "channel": choice(source.get("channel"), CONTACT_CHANNELS, f"{prefix}.channel", errors),
                "query": text(source.get("query"), f"{prefix}.query", errors),
                "result": choice(source.get("result"), CONTACT_RESULTS, f"{prefix}.result", errors),
                "notes": text(source.get("notes"), f"{prefix}.notes", errors, optional=True),
            }
        )
    channels_used = {item["channel"] for item in clean_contact_sources}
    missing_channels: list[str] = []
    if "website" not in channels_used:
        missing_channels.append("website（官网与地图）")
    if not (channels_used & {"linkedin_xray", "facebook_or_social"}):
        missing_channels.append("linkedin_xray 或 facebook_or_social（社媒 X-Ray）")
    if "domain_email_dork" not in channels_used:
        missing_channels.append("domain_email_dork（公开邮箱/PDF 反查）")
    if missing_channels:
        errors.append("contact_check.sources 缺少必查渠道：" + "、".join(missing_channels))
    clean_contact_check = {
        "sources": clean_contact_sources,
        "observed_email_pattern": text(
            contact_check.get("observed_email_pattern"),
            "contact_check.observed_email_pattern",
            errors,
            optional=True,
        ),
        "manual_queries": text_list(contact_check.get("manual_queries"), "contact_check.manual_queries", errors),
    }

    clean_chain: list[dict] = []
    for index, person in enumerate(items(data.get("decision_chain"), "decision_chain", errors)):
        prefix = f"decision_chain[{index}]"
        if not isinstance(person, dict):
            errors.append(f"{prefix} 必须是对象")
            continue
        status = choice(person.get("status"), STATUS_LABELS, f"{prefix}.status", errors)
        source_title = text(person.get("source_title"), f"{prefix}.source_title", errors, optional=True)
        source_url = str(person.get("source_url", "") or "").strip()
        sourced(status, source_title, source_url, prefix, errors)
        clean_chain.append(
            {
                "name": text(person.get("name"), f"{prefix}.name", errors, optional=True),
                "title": text(person.get("title"), f"{prefix}.title", errors, optional=True),
                "purchase_role": text(person.get("purchase_role"), f"{prefix}.purchase_role", errors),
                "status": status,
                "source_title": source_title,
                "source_url": source_url,
            }
        )

    claims = items(data.get("claims"), "claims", errors)
    if not claims:
        errors.append("claims 至少包含一条调查结论")
    clean_claims: list[dict] = []
    for index, claim in enumerate(claims):
        prefix = f"claims[{index}]"
        if not isinstance(claim, dict):
            errors.append(f"{prefix} 必须是对象")
            continue
        status = choice(claim.get("status"), STATUS_LABELS, f"{prefix}.status", errors)
        source_title = text(
            claim.get("source_title"), f"{prefix}.source_title", errors, optional=status not in SOURCED_STATUSES
        )
        source_url = str(claim.get("source_url", "") or "").strip()
        sourced(status, source_title, source_url, prefix, errors)
        clean_claims.append(
            {
                "topic": text(claim.get("topic"), f"{prefix}.topic", errors),
                "statement": text(claim.get("statement"), f"{prefix}.statement", errors),
                "status": status,
                "source_title": source_title,
                "source_url": source_url,
                "checked_at": iso_date(claim.get("checked_at"), f"{prefix}.checked_at", errors),
            }
        )

    clean_contacts: list[dict] = []
    for index, contact in enumerate(items(data.get("contacts"), "contacts", errors)):
        prefix = f"contacts[{index}]"
        if not isinstance(contact, dict):
            errors.append(f"{prefix} 必须是对象")
            continue
        source_url = str(contact.get("source_url", "") or "").strip()
        if not web_url(source_url):
            errors.append(f"{prefix}.source_url 必须是有效网页链接；没有出处的联系方式不能写进报告")
        email = text(contact.get("email"), f"{prefix}.email", errors, optional=True)
        if email and not EMAIL_PATTERN.match(email):
            errors.append(f"{prefix}.email 不是有效邮箱")
        phone = text(contact.get("phone"), f"{prefix}.phone", errors, optional=True)
        social_url = str(contact.get("social_url", "") or "").strip()
        if not web_url(social_url, allow_empty=True):
            errors.append(f"{prefix}.social_url 必须为空或有效网页链接")
        raw_status = contact.get("status")
        status = choice(
            raw_status if raw_status not in (None, "") else "self_reported",
            CONTACT_STATUSES,
            f"{prefix}.status",
            errors,
        )
        verified_how = text(
            contact.get("verified_how"),
            f"{prefix}.verified_how",
            errors,
            optional=status != "verified",
        )
        raw_checked_at = str(contact.get("checked_at", "") or "").strip()
        checked_at = iso_date(raw_checked_at, f"{prefix}.checked_at", errors) if raw_checked_at else ""
        if not email and not phone and not social_url:
            errors.append(f"{prefix} 至少包含 email、phone 或 social_url 之一")
        clean_contacts.append(
            {
                "name": text(contact.get("name"), f"{prefix}.name", errors, optional=True),
                "role": text(contact.get("role"), f"{prefix}.role", errors, optional=True),
                "email": email,
                "phone": phone,
                "social_url": social_url,
                "status": status,
                "verified_how": verified_how,
                "checked_at": checked_at,
                "source_url": source_url,
            }
        )

    clean_risks: list[dict] = []
    for index, risk in enumerate(items(data.get("risk_flags"), "risk_flags", errors)):
        prefix = f"risk_flags[{index}]"
        if not isinstance(risk, dict):
            errors.append(f"{prefix} 必须是对象")
            continue
        severity = choice(risk.get("severity"), RISK_LEVELS, f"{prefix}.severity", errors)
        source_url = str(risk.get("source_url", "") or "").strip()
        if not web_url(source_url, allow_empty=True):
            errors.append(f"{prefix}.source_url 必须为空或有效网页链接")
        clean_risks.append(
            {
                "severity": severity,
                "issue": text(risk.get("issue"), f"{prefix}.issue", errors),
                "evidence": text(risk.get("evidence"), f"{prefix}.evidence", errors),
                "source_url": source_url,
            }
        )

    unknowns = text_list(data.get("unknowns"), "unknowns", errors)

    first_contact = obj(data.get("first_contact"), "first_contact", errors, optional=True)
    clean_first_contact: dict = {}
    if first_contact:
        clean_first_contact = {
            "goal": text(first_contact.get("goal"), "first_contact.goal", errors),
            "usable_facts": text_list(first_contact.get("usable_facts"), "first_contact.usable_facts", errors),
            "avoid": text_list(first_contact.get("avoid"), "first_contact.avoid", errors),
        }

    if errors:
        raise ValueError("输入校验失败：\n- " + "\n- ".join(errors))

    return {
        "mode": mode,
        "analysis_date": analysis_date,
        "subject": clean_subject,
        "inquiry_facts": inquiry_facts,
        "summary": clean_summary,
        "business": clean_business,
        "import_check": clean_import,
        "contact_check": clean_contact_check,
        "decision_chain": clean_chain,
        "claims": clean_claims,
        "contacts": clean_contacts,
        "risk_flags": sorted(clean_risks, key=lambda item: -RISK_LEVELS[item["severity"]]),
        "unknowns": unknowns,
        "first_contact": clean_first_contact,
    }


def cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ") if value else "—"


def safe_url(url: str) -> str:
    """Keep links intact inside Markdown tables and link syntax."""
    return url.replace(" ", "%20").replace("|", "%7C").replace("(", "%28").replace(")", "%29")


def link(title: str, url: str) -> str:
    if not url:
        return cell(title) if title else "无公开来源"
    return f"[{cell(title or '来源')}]({safe_url(url)})"


def social_label(url: str) -> str:
    host = (urlparse(url).netloc or "").lower()
    if "linkedin.com" in host:
        return "领英主页"
    if "facebook.com" in host or "fb.com" in host:
        return "Facebook 主页"
    if "xing.com" in host:
        return "Xing 主页"
    if "x.com" in host or "twitter.com" in host:
        return "X 主页"
    return "社媒主页"


def bullet(values: list[str], empty: str = "未记录") -> list[str]:
    return [f"- {value}" for value in values] if values else [f"- {empty}"]


def build_report(data: dict) -> str:
    subject = data["subject"]
    summary = data["summary"]
    business = data["business"]
    imports = data["import_check"]
    counts = Counter(item["status"] for item in data["claims"])
    lines = [
        f"# {subject['company_name']} 客户背景调查报告",
        "",
        f"- 调查日期：{data['analysis_date']}",
        f"- 调查类型：{MODES[data['mode']]}",
        f"- 国家或地区：{subject['country'] or '待确认'}",
        f"- 官网：{subject['website'] or '待确认'}",
    ]
    if subject["aliases"]:
        lines.append(f"- 其他名称：{'、'.join(subject['aliases'])}")
    if subject["registration_id"]:
        lines.append(f"- 注册号：{subject['registration_id']}")
    if data["mode"] == "inquiry" or subject["inquiry_email"] or subject["inquiry_contact"]:
        lines.append(f"- 询盘人：{subject['inquiry_contact'] or '未提供'}")
        lines.append(f"- 询盘邮箱：{subject['inquiry_email'] or '未提供'}")

    lines.extend(
        [
            "",
            "## 行动摘要",
            "",
            f"- **分级：{summary['grade']}，{GRADES[summary['grade']]}**（开发优先级，不是信用评级）。{summary['grade_reason']}",
            f"- 最有价值的证据：{summary['key_evidence']}",
            f"- 最大缺口：{summary['biggest_gap']}",
            "- 下一步：",
        ]
    )
    lines.extend(f"    {index}. {action}" for index, action in enumerate(summary["next_actions"], start=1))
    lines.append(
        "- 证据状态："
        + "；".join(f"{label} {counts[key]}" for key, label in STATUS_LABELS.items())
    )

    if data["inquiry_facts"]:
        lines.extend(["", "## 询盘原文要点", "", "以下来自用户提供的询盘材料，只代表对方的说法，不等于第三方核实。", ""])
        lines.extend(bullet(data["inquiry_facts"]))

    lines.extend(
        [
            "",
            "## 主体与业务",
            "",
            f"- 实际业务：{business['actual_business']}",
            f"- 客户角色：{business['customer_role']}",
            "- 与我方产品的匹配点：",
        ]
    )
    lines.extend(f"    - {value}" for value in business["match_points"] or ["未发现明确匹配点"])
    lines.append("- 不匹配或待确认：")
    lines.extend(f"    - {value}" for value in business["gaps"] or ["未记录"])

    lines.extend(
        [
            "",
            "## 进口与采购信号",
            "",
            f"结论：{imports['finding']}",
            "",
            f"中国来源：{CHINA_ORIGIN[imports['china_origin']]}",
            "",
            "| 数据源 | 结果 | 覆盖范围 |",
            "|---|---|---|",
        ]
    )
    for source in imports["sources"]:
        lines.append(
            f"| {link(source['name'], source['url'])} | {IMPORT_RESULTS[source['result']]} | {cell(source['coverage'])} |"
        )
    if imports["suppliers"]:
        lines.extend(["", "| 已有交易记录的供应商 | 国家 | 证据 | 最近日期 | 来源 |", "|---|---|---|---|---|"])
        for supplier in imports["suppliers"]:
            lines.append(
                f"| {cell(supplier['name'])} | {cell(supplier['country'])} | {cell(supplier['evidence'])} | "
                f"{cell(supplier['last_seen'])} | {link(supplier['source_name'], supplier['source_url'])} |"
            )
    lines.extend(
        [
            "",
            "提示：有进口资格不等于实际进口过；查不到记录不等于没有采购；历史供应商不等于这次的竞争对手。",
            "",
            "## 联系人与决策链",
            "",
        ]
    )
    if data["decision_chain"]:
        lines.extend(["| 姓名 | 职位 | 采购中的角色 | 状态 | 来源 |", "|---|---|---|---|---|"])
        for person in data["decision_chain"]:
            source = link(person["source_title"], person["source_url"])
            lines.append(
                f"| {cell(person['name'] or '未找到姓名')} | {cell(person['title'])} | {cell(person['purchase_role'])} | "
                f"{STATUS_LABELS[person['status']]} | {source} |"
            )
    else:
        lines.append("- 未找到可核验的决策链信息。")
    lines.extend(["", "公开联系方式：", ""])
    if data["contacts"]:
        for contact in data["contacts"]:
            label = " / ".join(value for value in (contact["name"], contact["role"]) if value) or "未标注姓名"
            parts = [value for value in (contact["email"], contact["phone"]) if value]
            if contact["social_url"]:
                parts.append(link(social_label(contact["social_url"]), contact["social_url"]))
            details = "；".join(parts)
            status_label = CONTACT_STATUSES[contact["status"]]
            meta_parts = [link("来源", contact["source_url"])]
            if contact["verified_how"]:
                meta_parts.append(f"核验：{contact['verified_how']}")
            if contact["checked_at"]:
                meta_parts.append(f"核查日期：{contact['checked_at']}")
            lines.append(f"- {label}（{status_label}）：{details}（{'；'.join(meta_parts)}）")
    else:
        lines.append("- 未发现可核验的公开联系方式。")

    contact_check = data["contact_check"]
    if contact_check["observed_email_pattern"]:
        lines.extend(
            [
                "",
                f"- 企业邮箱规律备注（仅供人工验证，未写入正式联系表）：{contact_check['observed_email_pattern']}",
            ]
        )
    if contact_check["manual_queries"]:
        lines.extend(["", "可直接复制到 Google 的 X-Ray 搜索词：", "", "```text"])
        lines.extend(contact_check["manual_queries"])
        lines.append("```")

    lines.extend(["", "## 风险事项", ""])
    if data["risk_flags"]:
        for risk in data["risk_flags"]:
            source = f"（{link('来源', risk['source_url'])}）" if risk["source_url"] else ""
            lines.append(f"- **{RISK_LABELS[risk['severity']]}**｜{risk['issue']}：{risk['evidence']}{source}")
    else:
        lines.append("- 暂未记录明确风险；这不等于不存在风险。")

    lines.extend(["", "## 事实与证据", "", "| 主题 | 状态 | 结论 | 来源 | 核查日期 |", "|---|---|---|---|---|"])
    for claim in data["claims"]:
        lines.append(
            f"| {cell(claim['topic'])} | {STATUS_LABELS[claim['status']]} | {cell(claim['statement'])} | "
            f"{link(claim['source_title'], claim['source_url'])} | {claim['checked_at']} |"
        )

    lines.extend(["", "## 待确认事项", ""])
    lines.extend(bullet(data["unknowns"]))

    if data["first_contact"]:
        first = data["first_contact"]
        lines.extend(["", "## 第一次沟通", "", f"- 本次只推进：{first['goal']}", "- 可以写进邮件的事实："])
        lines.extend(f"    - {value}" for value in first["usable_facts"] or ["未记录"])
        lines.append("- 不能写进邮件的内容：")
        lines.extend(f"    - {value}" for value in first["avoid"] or ["未记录"])

    lines.append("")
    return "\n".join(lines)


def write_contacts(path: Path, contacts: list[dict]) -> None:
    fields = ["name", "role", "email", "phone", "social_url", "status", "verified_how", "checked_at", "source_url"]
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(contacts)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="UTF-8 JSON investigation file")
    parser.add_argument("--out-dir", required=True, type=Path, help="Output directory")
    args = parser.parse_args()
    try:
        raw = json.loads(args.input.read_text(encoding="utf-8"))
        data = validate(raw)
        args.out_dir.mkdir(parents=True, exist_ok=True)
        (args.out_dir / "customer-background.md").write_text(build_report(data), encoding="utf-8")
        write_contacts(args.out_dir / "public-contacts.csv", data["contacts"])
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"已生成：{args.out_dir / 'customer-background.md'}")
    print(f"已生成：{args.out_dir / 'public-contacts.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
