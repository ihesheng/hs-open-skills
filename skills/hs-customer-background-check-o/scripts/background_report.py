#!/usr/bin/env python3
"""Validate a customer background check and render the report and contact list."""

from __future__ import annotations

import argparse
import html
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
PUBLIC_EMAIL_DOMAINS = {
    "gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com",
    "yahoo.com", "icloud.com", "aol.com", "qq.com", "163.com", "126.com",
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


DIMENSIONS = {
    "d1_entity": "主体与身份",
    "d2_business": "实际业务与商业角色",
    "d3_product_fit": "产品与目标客户匹配",
    "d4_procurement": "需求与采购实绩",
    "d5_contacts": "决策链与公开触达",
    "d6_risk": "风险与交易约束",
}
COVERAGE_RESULTS = {
    **IMPORT_RESULTS,
    "blocked": CONTACT_RESULTS["blocked"],
    "not_applicable": "不适用",
}
COVERAGE_SLOTS = {"primary": "主查", "secondary": "复核"}
SEARCHED = {"hit", "no_hit"}
CONTACT_LIMITED = {"blocked", "login_required", "unavailable"}


def schema_version(data: dict) -> int:
    version = data.get("schema_version")
    if version is None:
        return 1
    if type(version) is not int or version not in (1, 2):
        raise ValueError("schema_version 必须是整数 1 或 2")
    return version


def validate(data: object) -> dict:
    if not isinstance(data, dict):
        raise ValueError("输入文件顶层必须是 JSON 对象")
    return validate_v1(data) if schema_version(data) == 1 else validate_v2(data)


def validate_v1(data: dict) -> dict:
    return {"schema_version": 1, **validate_common(data)}


def validate_common(data: dict, *, v2: bool = False) -> dict:
    errors: list[str] = []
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
        "short_name": text(subject.get("short_name"), "subject.short_name", errors, optional=True),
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
    contact_results = {**CONTACT_RESULTS, "not_applicable": "不适用"} if v2 else CONTACT_RESULTS
    email_domain = inquiry_email.rpartition("@")[2].lower()
    requires_domain_check = (
        not v2 or bool(website or subject.get("domain"))
        or bool(email_domain and email_domain not in PUBLIC_EMAIL_DOMAINS)
    )
    clean_contact_sources: list[dict] = []
    for index, source in enumerate(contact_sources):
        prefix = f"contact_check.sources[{index}]"
        if not isinstance(source, dict):
            errors.append(f"{prefix} 必须是对象")
            continue
        result = choice(source.get("result"), contact_results, f"{prefix}.result", errors)
        not_applicable = result == "not_applicable"
        clean_contact_sources.append(
            {
                "channel": choice(source.get("channel"), CONTACT_CHANNELS, f"{prefix}.channel", errors),
                "query": text(source.get("query"), f"{prefix}.query", errors, optional=not_applicable),
                "result": result,
                "notes": text(source.get("notes"), f"{prefix}.notes", errors, optional=not not_applicable),
            }
        )
    active_channels = {item["channel"] for item in clean_contact_sources if item["result"] != "not_applicable"}
    missing_channels: list[str] = []
    if "website" not in active_channels:
        missing_channels.append("website（官网与地图）")
    if not (active_channels & {"linkedin_xray", "facebook_or_social"}):
        missing_channels.append("linkedin_xray 或 facebook_or_social（社媒 X-Ray）")
    if v2 and requires_domain_check and any(
        item["channel"] == "domain_email_dork" and item["result"] == "not_applicable"
        for item in clean_contact_sources
    ):
        errors.append("已提供官网或企业域名，domain_email_dork 不能标为 not_applicable")
    if requires_domain_check and "domain_email_dork" not in active_channels:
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


def validate_coverage(value: object, errors: list[str]) -> dict:
    matrix = obj(value, "coverage_matrix", errors)
    if matrix.keys() != DIMENSIONS.keys():
        errors.append("coverage_matrix 必须且仅能包含以下维度：" + ", ".join(DIMENSIONS))
    clean = {}
    for dimension in DIMENSIONS:
        prefix = f"coverage_matrix.{dimension}"
        checks = items(matrix.get(dimension), prefix, errors)
        if len(checks) != 2:
            errors.append(f"{prefix} 必须恰好有两个检查位")
        slots = {}
        for index, check in enumerate(checks):
            path = f"{prefix}[{index}]"
            check = obj(check, path, errors)
            slot = choice(check.get("slot"), COVERAGE_SLOTS, f"{path}.slot", errors)
            result = choice(check.get("result"), COVERAGE_RESULTS, f"{path}.result", errors)
            if slot in slots:
                errors.append(f"{prefix} 的 slot 重复：{slot}")
            slots[slot] = {
                "slot": slot,
                "result": result,
                "channel": text(check.get("channel"), f"{path}.channel", errors),
                "query": text(check.get("query"), f"{path}.query", errors, optional=result == "not_applicable"),
                "coverage": text(check.get("coverage"), f"{path}.coverage", errors, optional=result not in SEARCHED),
                "checked_at": iso_date(check.get("checked_at"), f"{path}.checked_at", errors),
                "notes": text(check.get("notes"), f"{path}.notes", errors, optional=result != "not_applicable"),
            }
        if slots.keys() != COVERAGE_SLOTS.keys():
            errors.append(f"{prefix} 必须各有一个 primary 和 secondary")
        ordered = [slots[slot] for slot in COVERAGE_SLOTS if slot in slots]
        queries = [(check["channel"].lower(), check["query"].lower()) for check in ordered if check["result"] in SEARCHED]
        if len(queries) == 2 and queries[0] == queries[1]:
            errors.append(f"{prefix} 的主查与复核不能重复使用同一渠道和查询")
        clean[dimension] = ordered
    return clean


def validate_v2(data: dict) -> dict:
    clean = validate_common(data, v2=True)
    errors: list[str] = []
    product_card = None
    if "product_card" in data:
        raw_card = obj(data["product_card"], "product_card", errors)
        product_card = {"product_name": text(raw_card.get("product_name"), "product_card.product_name", errors)}
        for field in ("card_id", "saved_at"):
            if field in raw_card:
                value = raw_card[field]
                if not isinstance(value, str):
                    errors.append(f"product_card.{field} 必须是文字")
                else:
                    product_card[field] = value.strip()

    for index, (claim, raw) in enumerate(zip(clean["claims"], data["claims"])):
        claim["dimension_id"] = choice(raw.get("dimension_id"), DIMENSIONS, f"claims[{index}].dimension_id", errors)

    disambiguated = data["subject"].get("entity_disambiguated", True)
    if type(disambiguated) is not bool:
        errors.append("subject.entity_disambiguated 必须是布尔值")
    clean["subject"]["entity_disambiguated"] = disambiguated
    coverage = validate_coverage(data.get("coverage_matrix"), errors)
    required_dimensions = ["d1_entity", "d5_contacts"]
    if product_card is not None:
        required_dimensions.append("d3_product_fit")
    if clean["mode"] == "inquiry":
        required_dimensions.append("d6_risk")
    for dimension in required_dimensions:
        if all(check["result"] == "not_applicable" for check in coverage[dimension]):
            errors.append(f"coverage_matrix.{dimension} 至少需要一个适用的检查位")
    email_domain = clean["subject"]["inquiry_email"].rpartition("@")[2].lower()
    has_corp_domain = bool(clean["subject"]["website"] or data["subject"].get("domain")) or bool(
        email_domain and email_domain not in PUBLIC_EMAIL_DOMAINS
    )
    if has_corp_domain and any(
        check["result"] == "not_applicable"
        and any(k in check["channel"].lower() for k in ("domain", "dork", "域名"))
        for check in coverage["d5_contacts"]
    ):
        errors.append("coverage_matrix.d5_contacts：已提供官网或企业域名，域名反查检查位不能标为 not_applicable")

    social_urls = [
        (urlparse(url).netloc or "").lower()
        for url in (
            *(item["social_url"] for item in clean["contacts"] if item["social_url"]),
            *(item["source_url"] for item in clean["decision_chain"] if item["source_url"]),
        )
    ]
    if any(
        src["channel"] == "linkedin_xray" and src["result"] == "hit"
        for src in clean["contact_check"]["sources"]
    ) and not any("linkedin.com" in host for host in social_urls):
        errors.append(
            "contact_check.sources 将 linkedin_xray 标为 hit，但 contacts.social_url 与 decision_chain.source_url 中未收录任何真实的 linkedin.com 链接；请继续拆词/换工具深挖真实主页，或如实改为 no_hit/blocked"
        )
    social_hosts = ("facebook.com", "fb.com", "xing.com", "x.com", "twitter.com", "instagram.com", "youtube.com", "linkedin.com")
    if any(
        src["channel"] == "facebook_or_social" and src["result"] == "hit"
        for src in clean["contact_check"]["sources"]
    ) and not any(any(h in host for h in social_hosts) for host in social_urls):
        errors.append(
            "contact_check.sources 将 facebook_or_social 标为 hit，但 contacts.social_url 与 decision_chain.source_url 中未收录任何真实的社媒主页链接；请继续深挖真实链接，或如实改为 no_hit/blocked"
        )

    imports = clean["import_check"]
    if imports["china_origin"] != "unknown":
        if not any(source["result"] in SEARCHED for source in imports["sources"]):
            errors.append("没有可查的进口数据源时，import_check.china_origin 必须是 unknown")
        if disambiguated is False:
            errors.append("主体尚未消歧时，import_check.china_origin 必须是 unknown")
    if disambiguated is False and imports["suppliers"]:
        errors.append("主体尚未消歧时，import_check.suppliers 必须为空")

    if clean["summary"]["grade"] == "A":
        if disambiguated is False:
            errors.append("主体尚未消歧，summary.grade 不能为 A")
        if not any(check["result"] == "hit" for check in coverage["d1_entity"]):
            errors.append("d1_entity 无核查命中，summary.grade 不能为 A")
        if product_card is None:
            errors.append("未提供 product_card，summary.grade 不能为 A")

    if errors:
        raise ValueError("输入校验失败：\n- " + "\n- ".join(errors))
    return {**clean, "schema_version": 2, "product_card": product_card, "coverage_matrix": coverage}


def esc(value: object) -> str:
    return html.escape(str(value), quote=True) if value else ""


def esc_or_dash(value: object) -> str:
    text_val = str(value).strip() if value is not None else ""
    return esc(text_val) if text_val else "—"


def html_link(title: str, url: str, *, cls: str = "ext-link") -> str:
    if not url:
        return esc(title) if title else '<span class="muted">无公开来源</span>'
    label = esc(title or "来源")
    href = esc(url)
    return f'<a class="{cls}" href="{href}" target="_blank" rel="noopener noreferrer">{label}</a>'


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


def status_pill(status: str, labels: dict[str, str], prefix: str = "st") -> str:
    return f'<span class="pill {prefix}-{esc(status)}">{esc(labels.get(status, status))}</span>'


def render_bullet_list(values: list[str], empty: str = "未记录", *, cls: str = "clean-list") -> str:
    items_list = values if values else [empty]
    rows = "".join(f"<li>{esc(item)}</li>" for item in items_list)
    return f'<ul class="{cls}">{rows}</ul>'


def render_claims_table(claims: list[dict]) -> str:
    if not claims:
        return '<p class="empty-note">本维度暂无单独记录的证据条目。</p>'
    rows: list[str] = []
    for claim in claims:
        rows.append(
            "<tr>"
            f'<td class="col-topic">{esc_or_dash(claim["topic"])}</td>'
            f'<td class="col-status">{status_pill(claim["status"], STATUS_LABELS, "st")}</td>'
            f'<td class="col-stmt">{esc_or_dash(claim["statement"])}</td>'
            f'<td class="col-src">{html_link(claim["source_title"], claim["source_url"])}</td>'
            f'<td class="col-date num">{esc_or_dash(claim["checked_at"])}</td>'
            "</tr>"
        )
    return (
        '<div class="table-wrap">'
        '<table class="data-table">'
        "<thead><tr>"
        "<th>主题</th><th>状态</th><th>结论</th><th>来源</th><th>核查日期</th>"
        "</tr></thead>"
        f"<tbody>{''.join(rows)}</tbody>"
        "</table></div>"
    )


def render_dimension_claims(data: dict, dimension: str) -> str:
    dim_claims = [claim for claim in data["claims"] if claim["dimension_id"] == dimension]
    return '<div class="sub-block"><div class="sub-title">证据明细</div>' + render_claims_table(dim_claims) + "</div>"


def render_email_chip(email: str, label: str = "") -> str:
    safe_email = esc(email)
    role_hint = f'<span class="chip-role">{esc(label)}</span>' if label else ""
    return (
        '<span class="email-chip">'
        f'<a class="chip-mail" href="mailto:{safe_email}">{safe_email}</a>'
        f"{role_hint}"
        f'<button type="button" class="copy-btn" data-copy="{safe_email}" title="复制邮箱">复制</button>'
        "</span>"
    )


REPORT_CSS = """
:root {
  --bg: #f3f5f9;
  --surface: #ffffff;
  --surface-soft: #f8fafc;
  --border: #e2e8f0;
  --border-strong: #cbd5e1;
  --text: #0f172a;
  --text-secondary: #475569;
  --muted: #64748b;
  --navy-1: #0f172a;
  --navy-2: #1e293b;
  --accent: #1d4ed8;
  --accent-soft: #eff6ff;
  --green: #047857;
  --green-bg: #ecfdf5;
  --green-bd: #a7f3d0;
  --amber: #b45309;
  --amber-bg: #fffbeb;
  --amber-bd: #fde68a;
  --red: #b91c1c;
  --red-bg: #fef2f2;
  --red-bd: #fecaca;
  --blue: #0369a1;
  --blue-bg: #f0f9ff;
  --blue-bd: #bae6fd;
  --radius: 14px;
  --shadow: 0 4px 20px rgba(15, 23, 42, 0.05);
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--text);
  font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans CJK SC", "Segoe UI", sans-serif;
  font-size: 14.5px;
  line-height: 1.68;
  -webkit-font-smoothing: antialiased;
}
.num { font-variant-numeric: tabular-nums; }
.muted { color: var(--muted); }

/* Top sticky toolbar */
.topbar {
  position: sticky;
  top: 0;
  z-index: 30;
  background: rgba(255, 255, 255, 0.92);
  backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--border);
}
.topbar-inner {
  max-width: 1080px;
  margin: 0 auto;
  padding: 10px 24px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}
.nav-links {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}
.nav-links a {
  text-decoration: none;
  color: var(--text-secondary);
  font-size: 12.5px;
  font-weight: 500;
  padding: 5px 10px;
  border-radius: 999px;
  transition: background 0.15s, color 0.15s;
}
.nav-links a:hover {
  background: var(--accent-soft);
  color: var(--accent);
}
.print-btn {
  flex-shrink: 0;
  border: 1px solid #1e293b;
  background: #0f172a;
  color: #ffffff;
  font-size: 12.5px;
  font-weight: 600;
  padding: 7px 14px;
  border-radius: 8px;
  cursor: pointer;
  transition: opacity 0.15s, transform 0.1s;
}
.print-btn:hover { opacity: 0.9; }
.print-btn:active { transform: translateY(1px); }

/* Main container */
.page {
  max-width: 1080px;
  margin: 24px auto 48px;
  padding: 0 24px;
}

/* Executive Hero Header */
.hero {
  background: linear-gradient(135deg, var(--navy-1) 0%, var(--navy-2) 100%);
  color: #f8fafc;
  border-radius: 18px;
  padding: 28px 32px 24px;
  box-shadow: 0 12px 32px rgba(15, 23, 42, 0.16);
  margin-bottom: 20px;
}
.hero-top {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  flex-wrap: wrap;
}
.hero-eyebrow {
  font-size: 12px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: #94a3b8;
  margin-bottom: 6px;
}
.hero h1 {
  margin: 0;
  font-size: 26px;
  font-weight: 700;
  line-height: 1.28;
  color: #ffffff;
}
.grade-box {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  padding: 10px 16px;
  border-radius: 12px;
  font-weight: 700;
  font-size: 15px;
  border: 1px solid rgba(255, 255, 255, 0.18);
}
.grade-A { background: rgba(16, 185, 129, 0.18); color: #6ee7b7; border-color: rgba(110, 231, 183, 0.45); }
.grade-B { background: rgba(245, 158, 11, 0.2); color: #fcd34d; border-color: rgba(252, 211, 77, 0.45); }
.grade-C { background: rgba(239, 68, 68, 0.2); color: #fca5a5; border-color: rgba(252, 165, 165, 0.45); }
.grade-letter {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.15);
  font-size: 16px;
}
.hero-meta {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  gap: 12px 20px;
  margin-top: 20px;
  padding-top: 18px;
  border-top: 1px solid rgba(255, 255, 255, 0.12);
}
.meta-item { min-width: 0; }
.meta-label { font-size: 11.5px; color: #94a3b8; margin-bottom: 2px; }
.meta-value { font-size: 13.5px; color: #f1f5f9; word-break: break-word; }
.meta-value a { color: #93c5fd; text-decoration: none; }
.meta-value a:hover { text-decoration: underline; }
.hero-warn {
  margin-top: 16px;
  padding: 10px 14px;
  border-radius: 10px;
  background: rgba(239, 68, 68, 0.18);
  border: 1px solid rgba(252, 165, 165, 0.45);
  color: #fecaca;
  font-size: 13px;
  font-weight: 600;
}

/* Cards */
.card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 24px 28px;
  margin-bottom: 18px;
  box-shadow: var(--shadow);
  scroll-margin-top: 66px;
}
.card-header {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 16px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--border);
}
.sec-num {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 28px;
  height: 26px;
  padding: 0 7px;
  border-radius: 7px;
  background: var(--accent-soft);
  color: var(--accent);
  font-size: 12px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}
.card h2 {
  margin: 0;
  font-size: 18px;
  font-weight: 700;
  color: var(--text);
}

/* Summary callouts */
.summary-lead {
  padding: 14px 18px;
  border-radius: 10px;
  background: var(--surface-soft);
  border-left: 4px solid var(--accent);
  margin-bottom: 16px;
  font-size: 14.5px;
}
.two-col {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 16px;
}
.callout {
  padding: 14px 16px;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: var(--surface-soft);
}
.callout-green { background: var(--green-bg); border-color: var(--green-bd); }
.callout-amber { background: var(--amber-bg); border-color: var(--amber-bd); }
.callout-red { background: var(--red-bg); border-color: var(--red-bd); }
.callout-blue { background: var(--blue-bg); border-color: var(--blue-bd); }
.callout-title {
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.03em;
  color: var(--text-secondary);
  margin-bottom: 6px;
}
.callout-green .callout-title { color: var(--green); }
.callout-amber .callout-title { color: var(--amber); }
.callout-red .callout-title { color: var(--red); }
.callout-blue .callout-title { color: var(--blue); }

.next-steps {
  margin: 8px 0 0;
  padding-left: 20px;
}
.next-steps li { margin: 6px 0; font-weight: 500; }

.stat-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 14px 0 18px;
  align-items: center;
}
.stat-label { font-size: 12.5px; color: var(--muted); margin-right: 4px; }

/* Pills & Badges */
.pill {
  display: inline-block;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.5;
  white-space: nowrap;
  border: 1px solid transparent;
}
.st-verified, .cov-ok, .risk-low-ok { background: var(--green-bg); color: var(--green); border-color: var(--green-bd); }
.st-self_reported { background: var(--blue-bg); color: var(--blue); border-color: var(--blue-bd); }
.st-inferred, .cov-limited, .risk-medium { background: var(--amber-bg); color: var(--amber); border-color: var(--amber-bd); }
.st-unverified, .risk-low { background: #f1f5f9; color: #475569; border-color: #cbd5e1; }
.st-conflicting, .risk-high { background: var(--red-bg); color: var(--red); border-color: var(--red-bd); }
.risk-critical { background: #7f1d1d; color: #ffffff; border-color: #7f1d1d; }

/* Key-value info rows */
.kv-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 10px 18px;
  margin-bottom: 14px;
}
.kv-box {
  background: var(--surface-soft);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 10px 14px;
}
.kv-k { font-size: 12px; color: var(--muted); margin-bottom: 2px; }
.kv-v { font-size: 14px; font-weight: 500; color: var(--text); word-break: break-word; }

/* Email quick panel */
.email-panel {
  background: linear-gradient(180deg, #eff6ff 0%, #f8fafc 100%);
  border: 1px solid #bfdbfe;
  border-radius: 12px;
  padding: 14px 16px;
  margin-bottom: 16px;
}
.email-panel-title {
  font-size: 13px;
  font-weight: 700;
  color: #1e40af;
  margin-bottom: 10px;
}
.email-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.email-chip {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  padding: 5px 8px 5px 11px;
  font-size: 13px;
}
.chip-mail {
  color: var(--accent);
  font-weight: 600;
  text-decoration: none;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}
.chip-mail:hover { text-decoration: underline; }
.chip-role { font-size: 12px; color: var(--muted); }
.copy-btn {
  border: 1px solid var(--border-strong);
  background: var(--surface-soft);
  color: var(--text-secondary);
  font-size: 11.5px;
  padding: 2px 8px;
  border-radius: 6px;
  cursor: pointer;
}
.copy-btn:hover { background: var(--accent-soft); color: var(--accent); border-color: #93c5fd; }
.copy-btn.copied { background: var(--green-bg); color: var(--green); border-color: var(--green-bd); }

/* Tables */
.table-wrap { overflow-x: auto; margin-top: 8px; }
.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13.5px;
}
.data-table th {
  text-align: left;
  background: #f1f5f9;
  color: #334155;
  font-weight: 600;
  font-size: 12.5px;
  padding: 9px 12px;
  border-bottom: 2px solid var(--border);
  white-space: nowrap;
}
.data-table td {
  padding: 10px 12px;
  border-bottom: 1px solid var(--border);
  vertical-align: top;
}
.data-table tbody tr:hover { background: #f8fafc; }
.col-date, .col-status { white-space: nowrap; }
.col-topic { font-weight: 600; min-width: 110px; }
.col-stmt { min-width: 240px; }
.ext-link { color: var(--accent); text-decoration: none; word-break: break-word; }
.ext-link:hover { text-decoration: underline; }

.sub-block { margin-top: 16px; }
.sub-title {
  font-size: 13px;
  font-weight: 700;
  color: var(--text-secondary);
  margin-bottom: 8px;
}
.clean-list { margin: 4px 0 0; padding-left: 18px; }
.clean-list li { margin: 5px 0; }
.hint-bar {
  margin-top: 12px;
  padding: 10px 14px;
  border-radius: 9px;
  background: var(--surface-soft);
  border: 1px dashed var(--border-strong);
  font-size: 12.5px;
  color: var(--text-secondary);
}
.empty-note { color: var(--muted); font-size: 13.5px; margin: 6px 0; }
.risk-list { display: flex; flex-direction: column; gap: 10px; }
.risk-item {
  display: flex;
  gap: 12px;
  align-items: flex-start;
  padding: 12px 14px;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: var(--surface-soft);
}
.risk-body { flex: 1; min-width: 0; }
.risk-issue { font-weight: 700; margin-bottom: 2px; }
.risk-ev { font-size: 13.5px; color: var(--text-secondary); }

.footer {
  text-align: center;
  color: var(--muted);
  font-size: 12px;
  margin-top: 28px;
  padding-top: 16px;
  border-top: 1px solid var(--border);
}

@media (max-width: 720px) {
  .page { padding: 0 12px; margin-top: 14px; }
  .hero { padding: 20px; }
  .card { padding: 18px 16px; }
  .two-col { grid-template-columns: 1fr; }
  .topbar-inner { padding: 8px 12px; }
}

@media print {
  @page { size: A4; margin: 14mm 12mm; }
  body { background: #ffffff; font-size: 12px; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  .topbar, .copy-btn { display: none !important; }
  .page { max-width: none; margin: 0; padding: 0; }
  .hero { box-shadow: none; break-inside: avoid; }
  .card { box-shadow: none; break-inside: avoid-page; padding: 16px 18px; margin-bottom: 12px; }
  .data-table thead { display: table-header-group; }
  .data-table tr { break-inside: avoid; }
}
"""

REPORT_JS = """
document.addEventListener("click", function (event) {
  var btn = event.target.closest(".copy-btn");
  if (!btn) return;
  var value = btn.getAttribute("data-copy") || "";
  if (!value) return;
  function markCopied() {
    var oldText = btn.textContent;
    btn.textContent = "已复制";
    btn.classList.add("copied");
    setTimeout(function () {
      btn.textContent = oldText;
      btn.classList.remove("copied");
    }, 1500);
  }
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(value).then(markCopied).catch(function () {
      fallbackCopy(value, markCopied);
    });
  } else {
    fallbackCopy(value, markCopied);
  }
});
function fallbackCopy(text, onDone) {
  var input = document.createElement("textarea");
  input.value = text;
  input.style.position = "fixed";
  input.style.opacity = "0";
  document.body.appendChild(input);
  input.select();
  try { document.execCommand("copy"); onDone(); } catch (e) {}
  document.body.removeChild(input);
}
"""


def build_report(data: dict) -> str:
    return build_report_v1(data) if schema_version(data) == 1 else build_report_v2(data)


def build_report_v1(data: dict) -> str:
    return render_report(data, v2=False)


def build_report_v2(data: dict) -> str:
    return render_report(data, v2=True)


def render_report(data: dict, *, v2: bool) -> str:
    subject = data["subject"]
    summary = data["summary"]
    business = data["business"]
    imports = data["import_check"]
    counts = Counter(item["status"] for item in data["claims"])
    contact_check = data["contact_check"]
    contact_limited = v2 and all(
        source["result"] in CONTACT_LIMITED
        for source in contact_check["sources"] if source["result"] != "not_applicable"
    )

    # Top navigation
    nav_items = [("#summary", "行动摘要")]
    if data["inquiry_facts"]:
        nav_items.append(("#inquiry", "询盘要点"))
    if v2:
        nav_items.extend([
            ("#d1", "1. 主体"),
            ("#d2", "2. 业务"),
            ("#d3", "3. 匹配"),
            ("#d4", "4. 采购"),
            ("#d5", "5. 联系人与邮箱"),
            ("#d6", "6. 风险"),
        ])
    else:
        nav_items.extend([
            ("#d2", "业务"),
            ("#d4", "采购"),
            ("#d5", "联系人与邮箱"),
            ("#d6", "风险"),
        ])
    nav_items.append(("#unknowns", "待确认"))
    if data["first_contact"]:
        nav_items.append(("#first-contact", "第一次沟通"))
    nav_html = "".join(f'<a href="{href}">{esc(label)}</a>' for href, label in nav_items)

    # Hero metadata
    meta_items = [
        ("调查日期", f'<span class="num">{esc(data["analysis_date"])}</span>'),
        ("调查类型", esc(MODES[data["mode"]])),
        ("国家或地区", esc(subject["country"] or "待确认")),
        (
            "官网",
            html_link(subject["website"], subject["website"], cls="") if subject["website"] else "待确认",
        ),
    ]
    if subject["aliases"]:
        meta_items.append(("其他名称", esc("、".join(subject["aliases"]))))
    if subject["registration_id"]:
        meta_items.append(("注册号", f'<span class="num">{esc(subject["registration_id"])}</span>'))
    if data["mode"] == "inquiry" or subject["inquiry_email"] or subject["inquiry_contact"]:
        meta_items.append(("询盘人", esc(subject["inquiry_contact"] or "未提供")))
        meta_items.append(("询盘邮箱", esc(subject["inquiry_email"] or "未提供")))
    if v2:
        card = data["product_card"]
        if card:
            card_desc = (
                f"{card['product_name']}（ID：{card.get('card_id') or '未记录'}，"
                f"保存时间：{card.get('saved_at') or '未记录'}）"
            )
        else:
            card_desc = "未加载产品卡，仅做主体与风险评估"
        meta_items.append(("产品卡", esc(card_desc)))
    meta_html = "".join(
        f'<div class="meta-item"><div class="meta-label">{esc(k)}</div><div class="meta-value">{v}</div></div>'
        for k, v in meta_items
    )
    disambig_warn = (
        '<div class="hero-warn">注意：主体尚未消歧，覆盖受限（不得评 A 级，也不得归属提单）</div>'
        if v2 and not subject["entity_disambiguated"]
        else ""
    )

    # Summary card
    next_actions_html = "".join(f"<li>{esc(action)}</li>" for action in summary["next_actions"])
    stat_pills = "".join(
        f'<span class="pill st-{esc(key)}">{esc(label)} {counts[key]}</span>'
        for key, label in STATUS_LABELS.items()
    )
    coverage_html = ""
    if v2:
        cov_rows: list[str] = []
        for dimension, name in DIMENSIONS.items():
            primary, secondary = (check["result"] for check in data["coverage_matrix"][dimension])
            normal = primary in SEARCHED and secondary in SEARCHED
            if dimension == "d1_entity":
                normal = normal and subject["entity_disambiguated"]
            if dimension == "d5_contacts":
                normal = normal and not contact_limited
            cov_badge = '<span class="pill cov-ok">正常</span>' if normal else '<span class="pill cov-limited">受限</span>'
            cov_rows.append(
                f"<tr><td class=\"col-topic\">{esc(name)}</td>"
                f"<td>{esc(COVERAGE_RESULTS[primary])}</td>"
                f"<td>{esc(COVERAGE_RESULTS[secondary])}</td>"
                f"<td>{cov_badge}</td></tr>"
            )
        coverage_html = (
            '<div class="sub-block">'
            '<div class="sub-title">6×2 调查覆盖总览</div>'
            '<div class="table-wrap"><table class="data-table">'
            "<thead><tr><th>维度</th><th>主查结果</th><th>复核结果</th><th>覆盖状态</th></tr></thead>"
            f"<tbody>{''.join(cov_rows)}</tbody></table></div></div>"
        )

    sections: list[str] = [
        f"""
        <section class="card" id="summary">
          <div class="card-header"><span class="sec-num">总览</span><h2>行动摘要</h2></div>
          <div class="summary-lead">
            <strong>分级：{esc(summary["grade"])}，{esc(GRADES[summary["grade"]])}</strong>
            <span class="muted">（开发优先级，不是信用评级）</span>。{esc(summary["grade_reason"])}
          </div>
          <div class="two-col">
            <div class="callout callout-green">
              <div class="callout-title">最有价值的证据</div>
              <div>{esc(summary["key_evidence"])}</div>
            </div>
            <div class="callout callout-amber">
              <div class="callout-title">最大缺口</div>
              <div>{esc(summary["biggest_gap"])}</div>
            </div>
          </div>
          <div class="callout">
            <div class="callout-title">下一步动作</div>
            <ol class="next-steps">{next_actions_html}</ol>
          </div>
          <div class="stat-bar"><span class="stat-label">证据状态统计：</span>{stat_pills}</div>
          {coverage_html}
        </section>
        """
    ]

    if data["inquiry_facts"]:
        sections.append(
            f"""
            <section class="card" id="inquiry">
              <div class="card-header"><span class="sec-num">询盘</span><h2>询盘原文要点</h2></div>
              <div class="callout callout-blue">
                <div class="callout-title">以下来自用户提供的询盘材料，只代表对方的说法，不等于第三方核实</div>
                {render_bullet_list(data["inquiry_facts"])}
              </div>
            </section>
            """
        )

    if v2:
        d1_cards = [
            ("主体名称", esc(subject["company_name"])),
            ("国家或地区", esc(subject["country"] or "待确认")),
            ("官网", html_link(subject["website"], subject["website"]) if subject["website"] else "待确认"),
        ]
        if subject["registration_id"]:
            d1_cards.append(("注册号", f'<span class="num">{esc(subject["registration_id"])}</span>'))
        d1_kv = "".join(
            f'<div class="kv-box"><div class="kv-k">{esc(k)}</div><div class="kv-v">{v}</div></div>'
            for k, v in d1_cards
        )
        sections.append(
            f"""
            <section class="card" id="d1">
              <div class="card-header"><span class="sec-num">01</span><h2>{esc(DIMENSIONS["d1_entity"])}</h2></div>
              <div class="kv-grid">{d1_kv}</div>
              {render_dimension_claims(data, "d1_entity")}
            </section>
            """
        )

    # D2 Business (& D3 Match)
    d2_title = DIMENSIONS["d2_business"] if v2 else "主体与业务"
    d2_badge = "02" if v2 else "业务"
    d2_kv = (
        '<div class="kv-grid">'
        f'<div class="kv-box"><div class="kv-k">实际业务</div><div class="kv-v">{esc(business["actual_business"])}</div></div>'
        f'<div class="kv-box"><div class="kv-k">客户角色</div><div class="kv-v">{esc(business["customer_role"])}</div></div>'
        "</div>"
    )
    match_block = (
        '<div class="two-col">'
        '<div class="callout callout-green">'
        '<div class="callout-title">与我方产品的匹配点</div>'
        f'{render_bullet_list(business["match_points"], "未发现明确匹配点")}'
        "</div>"
        '<div class="callout callout-amber">'
        '<div class="callout-title">不匹配或待确认</div>'
        f'{render_bullet_list(business["gaps"], "未记录")}'
        "</div>"
        "</div>"
    )
    if v2:
        sections.append(
            f"""
            <section class="card" id="d2">
              <div class="card-header"><span class="sec-num">{d2_badge}</span><h2>{esc(d2_title)}</h2></div>
              {d2_kv}
              {render_dimension_claims(data, "d2_business")}
            </section>
            <section class="card" id="d3">
              <div class="card-header"><span class="sec-num">03</span><h2>{esc(DIMENSIONS["d3_product_fit"])}</h2></div>
              {match_block}
              {render_dimension_claims(data, "d3_product_fit")}
            </section>
            """
        )
    else:
        sections.append(
            f"""
            <section class="card" id="d2">
              <div class="card-header"><span class="sec-num">{d2_badge}</span><h2>{esc(d2_title)}</h2></div>
              {d2_kv}
              {match_block}
            </section>
            """
        )

    # D4 Procurement
    d4_title = DIMENSIONS["d4_procurement"] if v2 else "进口与采购信号"
    d4_badge = "04" if v2 else "采购"
    imp_source_rows = "".join(
        "<tr>"
        f"<td>{html_link(src['name'], src['url'])}</td>"
        f"<td>{esc(IMPORT_RESULTS[src['result']])}</td>"
        f"<td>{esc_or_dash(src['coverage'])}</td>"
        "</tr>"
        for src in imports["sources"]
    )
    suppliers_html = ""
    if imports["suppliers"]:
        sup_rows = "".join(
            "<tr>"
            f'<td class="col-topic">{esc(sup["name"])}</td>'
            f'<td>{esc_or_dash(sup["country"])}</td>'
            f'<td>{esc(sup["evidence"])}</td>'
            f'<td class="num col-date">{esc_or_dash(sup["last_seen"])}</td>'
            f'<td>{html_link(sup["source_name"], sup["source_url"])}</td>'
            "</tr>"
            for sup in imports["suppliers"]
        )
        suppliers_html = (
            '<div class="sub-block"><div class="sub-title">已有交易记录的供应商</div>'
            '<div class="table-wrap"><table class="data-table">'
            "<thead><tr><th>供应商</th><th>国家</th><th>证据</th><th>最近日期</th><th>来源</th></tr></thead>"
            f"<tbody>{sup_rows}</tbody></table></div></div>"
        )
    sections.append(
        f"""
        <section class="card" id="d4">
          <div class="card-header"><span class="sec-num">{d4_badge}</span><h2>{esc(d4_title)}</h2></div>
          <div class="kv-grid">
            <div class="kv-box"><div class="kv-k">采购与进口结论</div><div class="kv-v">{esc(imports["finding"])}</div></div>
            <div class="kv-box"><div class="kv-k">中国来源</div><div class="kv-v">{esc(CHINA_ORIGIN[imports["china_origin"]])}</div></div>
          </div>
          <div class="sub-block">
            <div class="sub-title">已查数据源与覆盖范围</div>
            <div class="table-wrap"><table class="data-table">
              <thead><tr><th>数据源</th><th>结果</th><th>覆盖范围</th></tr></thead>
              <tbody>{imp_source_rows}</tbody>
            </table></div>
          </div>
          {suppliers_html}
          <div class="hint-bar">提示：有进口资格不等于实际进口过；查不到记录不等于没有采购；历史供应商不等于这次的竞争对手。</div>
          {render_dimension_claims(data, "d4_procurement") if v2 else ""}
        </section>
        """
    )

    # D5 Contacts & Decision Chain
    d5_title = DIMENSIONS["d5_contacts"] if v2 else "联系人与决策链"
    d5_badge = "05" if v2 else "触达"
    limited_banner = (
        '<div class="callout callout-amber" style="margin-bottom:14px;"><strong>触达渠道覆盖受限</strong>：本次公开社媒或邮箱检索受到限流/访问限制。</div>'
        if contact_limited
        else ""
    )

    # Highlighted public emails quick list
    seen_emails: set[str] = set()
    email_chips: list[str] = []
    for contact in data["contacts"]:
        em = contact["email"].strip()
        if em and em.lower() not in seen_emails:
            seen_emails.add(em.lower())
            who = " / ".join(v for v in (contact["name"], contact["role"]) if v)
            email_chips.append(render_email_chip(em, who))
    if email_chips:
        email_panel_html = (
            '<div class="email-panel">'
            f'<div class="email-panel-title">已整理公开邮箱（共 {len(email_chips)} 个，点击即可复制）</div>'
            f'<div class="email-chips">{"".join(email_chips)}</div>'
            "</div>"
        )
    else:
        email_panel_html = (
            '<div class="hint-bar" style="margin-top:0;margin-bottom:14px;">'
            "本次公开渠道未查到可直接公开核验的企业邮箱（详见下方联系方式明细或邮箱规律备注）。"
            "</div>"
        )

    if data["decision_chain"]:
        dc_rows = "".join(
            "<tr>"
            f'<td class="col-topic">{esc(person["name"] or "未找到姓名")}</td>'
            f'<td>{esc_or_dash(person["title"])}</td>'
            f'<td>{esc(person["purchase_role"])}</td>'
            f'<td class="col-status">{status_pill(person["status"], STATUS_LABELS, "st")}</td>'
            f'<td>{html_link(person["source_title"], person["source_url"])}</td>'
            "</tr>"
            for person in data["decision_chain"]
        )
        chain_html = (
            '<div class="sub-block"><div class="sub-title">决策链</div>'
            '<div class="table-wrap"><table class="data-table">'
            "<thead><tr><th>姓名</th><th>职位</th><th>采购中的角色</th><th>状态</th><th>来源</th></tr></thead>"
            f"<tbody>{dc_rows}</tbody></table></div></div>"
        )
    else:
        chain_html = '<div class="sub-block"><div class="sub-title">决策链</div><p class="empty-note">未找到可核验的决策链信息。</p></div>'

    if data["contacts"]:
        c_rows: list[str] = []
        for contact in data["contacts"]:
            who = " / ".join(v for v in (contact["name"], contact["role"]) if v) or "未标注姓名"
            if contact["email"]:
                safe_em = esc(contact["email"])
                email_cell = (
                    f'<a class="ext-link" href="mailto:{safe_em}">{safe_em}</a> '
                    f'<button type="button" class="copy-btn" data-copy="{safe_em}">复制</button>'
                )
            else:
                email_cell = "—"
            social_cell = (
                html_link(social_label(contact["social_url"]), contact["social_url"])
                if contact["social_url"]
                else "—"
            )
            verify_meta = []
            if contact["verified_how"]:
                verify_meta.append(esc(contact["verified_how"]))
            if contact["checked_at"]:
                verify_meta.append(f'<span class="num">{esc(contact["checked_at"])}</span>')
            verify_cell = (
                status_pill(contact["status"], CONTACT_STATUSES, "st")
                + (f'<div class="muted" style="font-size:12px;margin-top:3px;">{" · ".join(verify_meta)}</div>' if verify_meta else "")
            )
            c_rows.append(
                "<tr>"
                f'<td class="col-topic">{esc(who)}</td>'
                f"<td>{email_cell}</td>"
                f'<td class="num">{esc_or_dash(contact["phone"])}</td>'
                f"<td>{social_cell}</td>"
                f"<td>{verify_cell}</td>"
                f'<td>{html_link("来源", contact["source_url"])}</td>'
                "</tr>"
            )
        contacts_html = (
            '<div class="sub-block"><div class="sub-title">公开联系方式明细</div>'
            '<div class="table-wrap"><table class="data-table">'
            "<thead><tr><th>姓名 / 角色</th><th>公开邮箱</th><th>电话</th><th>社媒主页</th><th>核验状态</th><th>来源</th></tr></thead>"
            f"<tbody>{''.join(c_rows)}</tbody></table></div></div>"
        )
    else:
        contacts_html = '<div class="sub-block"><div class="sub-title">公开联系方式明细</div><p class="empty-note">未发现可核验的公开联系方式。</p></div>'

    pattern_html = (
        f'<div class="hint-bar"><strong>企业邮箱规律备注</strong>（仅供人工验证，未写入正式联系表）：{esc(contact_check["observed_email_pattern"])}</div>'
        if contact_check["observed_email_pattern"]
        else ""
    )
    sections.append(
        f"""
        <section class="card" id="d5">
          <div class="card-header"><span class="sec-num">{d5_badge}</span><h2>{esc(d5_title)}</h2></div>
          {limited_banner}
          {email_panel_html}
          {chain_html}
          {contacts_html}
          {pattern_html}
          {render_dimension_claims(data, "d5_contacts") if v2 else ""}
        </section>
        """
    )

    # D6 Risks
    d6_title = DIMENSIONS["d6_risk"] if v2 else "风险事项"
    d6_badge = "06" if v2 else "风险"
    if data["risk_flags"]:
        risk_items = "".join(
            '<div class="risk-item">'
            f'<span class="pill risk-{esc(risk["severity"])}">{esc(RISK_LABELS[risk["severity"]])}</span>'
            '<div class="risk-body">'
            f'<div class="risk-issue">{esc(risk["issue"])}</div>'
            f'<div class="risk-ev">{esc(risk["evidence"])}'
            + (f'（{html_link("来源", risk["source_url"])}）' if risk["source_url"] else "")
            + "</div></div></div>"
            for risk in data["risk_flags"]
        )
        risks_html = f'<div class="risk-list">{risk_items}</div>'
    else:
        risks_html = '<p class="empty-note">暂未记录明确风险；这不等于不存在风险。</p>'
    sections.append(
        f"""
        <section class="card" id="d6">
          <div class="card-header"><span class="sec-num">{d6_badge}</span><h2>{esc(d6_title)}</h2></div>
          {risks_html}
          {render_dimension_claims(data, "d6_risk") if v2 else ""}
        </section>
        """
    )

    if not v2:
        sections.append(
            f"""
            <section class="card" id="claims">
              <div class="card-header"><span class="sec-num">证据</span><h2>事实与证据</h2></div>
              {render_claims_table(data["claims"])}
            </section>
            """
        )

    # Unknowns
    sections.append(
        f"""
        <section class="card" id="unknowns">
          <div class="card-header"><span class="sec-num">缺口</span><h2>待确认事项</h2></div>
          {render_bullet_list(data["unknowns"])}
        </section>
        """
    )

    # First contact
    if data["first_contact"]:
        first = data["first_contact"]
        sections.append(
            f"""
            <section class="card" id="first-contact">
              <div class="card-header"><span class="sec-num">沟通</span><h2>第一次沟通建议</h2></div>
              <div class="summary-lead"><strong>本次只推进一个目标：</strong>{esc(first["goal"])}</div>
              <div class="two-col">
                <div class="callout callout-green">
                  <div class="callout-title">可以写进邮件的事实（有来源）</div>
                  {render_bullet_list(first["usable_facts"])}
                </div>
                <div class="callout callout-red">
                  <div class="callout-title">不能写进邮件的内容</div>
                  {render_bullet_list(first["avoid"])}
                </div>
              </div>
            </section>
            """
        )

    title_text = f"{subject['company_name']} 客户背景调查报告"
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{esc(title_text)}</title>
  <style>{REPORT_CSS}</style>
</head>
<body>
  <nav class="topbar" aria-label="报告目录">
    <div class="topbar-inner">
      <div class="nav-links">{nav_html}</div>
      <button type="button" class="print-btn" onclick="window.print()">打印 / 另存为 PDF</button>
    </div>
  </nav>
  <main class="page">
    <header class="hero">
      <div class="hero-top">
        <div>
          <div class="hero-eyebrow">Customer Due Diligence Report · 外贸 B2B 客户背景调查</div>
          <h1>{esc(subject["company_name"])}</h1>
        </div>
        <div class="grade-box grade-{esc(summary["grade"])}">
          <span class="grade-letter">{esc(summary["grade"])}</span>
          <span>{esc(GRADES[summary["grade"]])}</span>
        </div>
      </div>
      <div class="hero-meta">{meta_html}</div>
      {disambig_warn}
    </header>
    {"".join(sections)}
    <footer class="footer">
      本报告基于公开信息与用户提供材料整理，仅供外贸开发优先级评估，不构成信用评级或法律合规意见；对外转发前请清理联系人等个人信息。
    </footer>
  </main>
  <script>{REPORT_JS}</script>
</body>
</html>
"""


LEGAL_SUFFIX_RE = re.compile(
    r"(?:,?\s+(?:co\.?\s*,?\s*ltd\.?|pte\.?\s*ltd\.?|pty\.?\s*ltd\.?|ltd\.?|limited|inc\.?|incorporated|"
    r"corp\.?|corporation|l\.?l\.?c\.?|gmbh|ag|s\.a\.|s\.l\.|s\.r\.l\.|b\.v\.|plc|group|holdings?)"
    r"|有限责任公司|股份有限公司|有限公司)+\s*$",
    re.IGNORECASE,
)
UNSAFE_FILENAME_RE = re.compile(r'[\\/:*?"<>|\r\n\t]+')


def derive_short_name(subject: dict, override: str = "") -> str:
    candidate = override.strip() or str(subject.get("short_name") or "").strip()
    if not candidate:
        company = str(subject.get("company_name") or "").strip()
        aliases = [str(a).strip() for a in subject.get("aliases") or [] if str(a).strip()]
        shorter_aliases = [a for a in aliases if len(a) < len(company)]
        if shorter_aliases:
            candidate = min(shorter_aliases, key=len)
        else:
            stripped = LEGAL_SUFFIX_RE.sub("", company).strip(" ,.-")
            candidate = stripped or company
    cleaned = UNSAFE_FILENAME_RE.sub("-", candidate)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .-")
    return cleaned or "客户"


def report_filename(subject: dict, override: str = "") -> str:
    return f"{derive_short_name(subject, override)}-客户背调报告.html"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="UTF-8 JSON investigation file")
    parser.add_argument("--out-dir", required=True, type=Path, help="Output directory")
    parser.add_argument("--short-name", default="", help="Optional customer short name for output filename")
    args = parser.parse_args()
    try:
        raw = json.loads(args.input.read_text(encoding="utf-8"))
        data = validate(raw)
        args.out_dir.mkdir(parents=True, exist_ok=True)
        out_path = args.out_dir / report_filename(data["subject"], args.short_name)
        out_path.write_text(build_report(data), encoding="utf-8")
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"已生成：{out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
