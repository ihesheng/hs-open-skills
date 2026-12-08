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


def append_claims(lines: list[str], claims: list[dict]) -> None:
    lines.extend(["| 主题 | 状态 | 结论 | 来源 | 核查日期 |", "|---|---|---|---|---|"])
    for claim in claims:
        lines.append(
            f"| {cell(claim['topic'])} | {STATUS_LABELS[claim['status']]} | {cell(claim['statement'])} | "
            f"{link(claim['source_title'], claim['source_url'])} | {claim['checked_at']} |"
        )


def append_dimension_claims(lines: list[str], data: dict, dimension: str) -> None:
    lines.append("")
    append_claims(lines, [claim for claim in data["claims"] if claim["dimension_id"] == dimension])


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

    if v2:
        card = data["product_card"]
        if card:
            lines.append(f"- 产品卡：{card['product_name']}（ID：{card.get('card_id') or '未记录'}，保存时间：{card.get('saved_at') or '未记录'}）")
        else:
            lines.append("- 未加载产品卡，仅做主体与风险评估")
        if not subject["entity_disambiguated"]:
            lines.append("- **主体尚未消歧，覆盖受限**")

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

    if v2:
        lines.extend(["", "| 维度 | 主查结果 | 复核结果 | 覆盖状态 |", "|---|---|---|---|"])
        for dimension, name in DIMENSIONS.items():
            primary, secondary = (check["result"] for check in data["coverage_matrix"][dimension])
            normal = primary in SEARCHED and secondary in SEARCHED
            if dimension == "d1_entity":
                normal = normal and subject["entity_disambiguated"]
            if dimension == "d5_contacts":
                normal = normal and not contact_limited
            lines.append(
                f"| {name} | {COVERAGE_RESULTS[primary]} | {COVERAGE_RESULTS[secondary]} | "
                f"{'正常' if normal else '受限'} |"
            )

    if data["inquiry_facts"]:
        lines.extend(["", "## 询盘原文要点", "", "以下来自用户提供的询盘材料，只代表对方的说法，不等于第三方核实。", ""])
        lines.extend(bullet(data["inquiry_facts"]))

    if v2:
        lines.extend(["", f"## 1. {DIMENSIONS['d1_entity']}", "", f"- 主体：{subject['company_name']}"])
        lines.append(f"- 国家或地区：{subject['country'] or '待确认'}")
        lines.append(f"- 官网：{subject['website'] or '待确认'}")
        if subject["registration_id"]:
            lines.append(f"- 注册号：{subject['registration_id']}")
        append_dimension_claims(lines, data, "d1_entity")

    lines.extend(
        [
            "",
            f"## 2. {DIMENSIONS['d2_business']}" if v2 else "## 主体与业务",
            "",
            f"- 实际业务：{business['actual_business']}",
            f"- 客户角色：{business['customer_role']}",
        ]
    )
    if v2:
        append_dimension_claims(lines, data, "d2_business")
        lines.extend(["", f"## 3. {DIMENSIONS['d3_product_fit']}", ""])
    lines.append("- 与我方产品的匹配点：")
    lines.extend(f"    - {value}" for value in business["match_points"] or ["未发现明确匹配点"])
    lines.append("- 不匹配或待确认：")
    lines.extend(f"    - {value}" for value in business["gaps"] or ["未记录"])

    if v2:
        append_dimension_claims(lines, data, "d3_product_fit")
    lines.extend(
        [
            "",
            f"## 4. {DIMENSIONS['d4_procurement']}" if v2 else "## 进口与采购信号",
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
        ]
    )
    if v2:
        append_dimension_claims(lines, data, "d4_procurement")
    lines.extend(["", f"## 5. {DIMENSIONS['d5_contacts']}" if v2 else "## 联系人与决策链", ""])
    if contact_limited:
        lines.extend(["- **触达渠道覆盖受限**", ""])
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

    if v2:
        append_dimension_claims(lines, data, "d5_contacts")
    lines.extend(["", f"## 6. {DIMENSIONS['d6_risk']}" if v2 else "## 风险事项", ""])
    if data["risk_flags"]:
        for risk in data["risk_flags"]:
            source = f"（{link('来源', risk['source_url'])}）" if risk["source_url"] else ""
            lines.append(f"- **{RISK_LABELS[risk['severity']]}**｜{risk['issue']}：{risk['evidence']}{source}")
    else:
        lines.append("- 暂未记录明确风险；这不等于不存在风险。")

    if v2:
        append_dimension_claims(lines, data, "d6_risk")
    else:
        lines.extend(["", "## 事实与证据", ""])
        append_claims(lines, data["claims"])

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
