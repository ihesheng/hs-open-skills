#!/usr/bin/env python3
"""Bounded SWIFT MT700/MT701/MT710 candidate locator & Decimal arithmetic helper.

Design guardrails (strictly preserves audit floor):
- NEVER replaces raw LC/document text; every extracted field keeps exact
  `page_no`, `line_start`, `line_end`, and full multi-line/repeated occurrences.
- NEVER hardcodes unconditional UCP600/ISBP821 verdicts; all date, tolerance,
  insurance, and invoice calculations are labeled as deterministic arithmetic
  aids requiring rule-applicability confirmation by the auditor.
- High-risk keyword hits are strictly "context-read hints" pointing to exact
  line numbers, not automated discrepancy rulings.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any


PAGE_HEADER_RE = re.compile(r"^===\s*Page\s+(\d+)\b.*===$")
# Matches both raw SWIFT `:47A:...` and bank-printed `:47A/Additional Conditions : ...`
SWIFT_FIELD_RE = re.compile(
    r"^:(\d{2}[A-Z]?)(?:/[^:]{1,60})?\s*:\s*(.*)$"
)
# Common SWIFT 32B currency+amount: USD124000,00 or USD 124,000.00
AMOUNT_32B_RE = re.compile(r"\b([A-Z]{3})\s*([0-9][0-9.,]*)\b")
TOLERANCE_39A_RE = re.compile(r"\b(\d{1,2})\s*/\s*(\d{1,2})\b")
SWIFT_DATE_6_RE = re.compile(r"(?<!\d)(\d{6})(?!\d)")
ISO_DATE_RE = re.compile(r"\b(20\d{2})[-/](\d{2})[-/](\d{2})\b")

# Context-read hints (pattern, category, reminder)
CONTEXT_HINTS: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (
        re.compile(r"\b(OVER[- ]?DRAWING|NOT\s+TO\s+EXCEED|IN\s+EXCESS\s+OF)\b", re.IGNORECASE),
        "tolerance_override_hint",
        "疑似附加条款限制超支，须与39A及企业自身公差政策交叉核对上下文",
    ),
    (
        re.compile(r"\bUPAS\b|INTERNAL\s+ARRANGEMENT", re.IGNORECASE),
        "upas_financing_hint",
        "涉及UPAS假远期/内部融资机制，须核对贴现息归属(71D)、无追索权及银行可接证性",
    ),
    (
        re.compile(
            r"APPLICANT'?S\s+(?:APPROVAL|INSPECTION|PRE-SHIPMENT|RELEASE|CERTIFICATE)",
            re.IGNORECASE,
        ),
        "soft_clause_applicant_control_hint",
        "疑似申请人控制型软条款，须通读上下文确认是否形成单方控货/控款",
    ),
    (
        re.compile(r"BLANK\s+BACKED\s+AND\s+BILL\s+OF\s+LADING", re.IGNORECASE),
        "bl_typo_hint",
        "疑似漏写 CHARTER PARTY 导致字面排斥海运提单，须核对46A提单要求",
    ),
    (
        re.compile(r"\bTHROUGH\b.*BILL\s+OF\s+LADING|THROUGH,\s*SHORT\s+FORM", re.IGNORECASE),
        "through_bl_hint",
        "禁止联运提单(Through B/L)，须核实内陆驳船/转运安排是否触发不符点",
    ),
    (
        re.compile(r"COVER\s+NOTE[^\n]*\.\.\.|DATED\.?\s*\.\.\.", re.IGNORECASE),
        "placeholder_hint",
        "疑似草稿留有省略号占位符，正式开证前须补全具体编号与日期",
    ),
    (
        re.compile(r"ALL\s+SHIPPING\s+DOCUMENTS|ALL\s+DOCUMENTS\s+MUST\s+(?:SHOW|MENTION)", re.IGNORECASE),
        "all_docs_marking_hint",
        "要求全套单据列载特定编号/声明，须核实提单与产地证格式能否完整打印",
    ),
    (
        re.compile(r"MINIMUM\s+2\s*\(?\s*TWO\s*\)?\s*PERCENT|INDELIBLE\s+INK", re.IGNORECASE),
        "packaging_marking_hint",
        "含特殊外包装不可擦除油墨/面积打标要求，须提前与工厂确认执行可行性",
    ),
    (
        re.compile(r"NOT\s+(?:BE\s+)?OVER\s+\d+\s+YEARS\s+OLD|VESSEL\s+AGE", re.IGNORECASE),
        "vessel_age_hint",
        "含船龄/船级限制条款，须订舱前核实承运船舶与支线船龄",
    ),
    (
        re.compile(r"ACTUAL\s+OR\s+APPARENT\s+BREACH|SANCTIONS", re.IGNORECASE),
        "sanctions_clause_hint",
        "含制裁免责条款，须核查宽泛措辞(如OR APPARENT)并按联网核验规则核实各方状态",
    ),
    (
        re.compile(r"\bFREIGHT\s+COLLECT\b", re.IGNORECASE),
        "freight_collect_hint",
        "运费到付(FOB买方指定货代常见)，须核对提单抬头为凭指示及防无单放货控制",
    ),
)


def parse_decimal_amount(raw: str) -> Decimal | None:
    """Parse both SWIFT comma-decimal ('124000,00') and standard ('124,000.00') numbers."""
    s = (raw or "").strip().replace(" ", "")
    if not s:
        return None
    if "," in s and "." in s:
        # Assume the last separator is the decimal separator
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        # SWIFT style: single comma with 1-2 trailing digits -> decimal comma
        parts = s.split(",")
        if len(parts) == 2 and len(parts[1]) in (1, 2):
            s = parts[0] + "." + parts[1]
        else:
            s = s.replace(",", "")
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def parse_swift_date(raw: str) -> date | None:
    """Parse ISO YYYY-MM-DD or SWIFT YYMMDD date token."""
    m_iso = ISO_DATE_RE.search(raw or "")
    if m_iso:
        try:
            return date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
        except ValueError:
            return None
    m6 = SWIFT_DATE_6_RE.search(raw or "")
    if m6:
        token = m6.group(1)
        yy, mm, dd = int(token[:2]), int(token[2:4]), int(token[4:6])
        year = 2000 + yy
        try:
            return date(year, mm, dd)
        except ValueError:
            return None
    return None


def quantize_money(value: Decimal) -> str:
    return str(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def locate_swift_fields(text: str) -> list[dict[str, Any]]:
    """Locate SWIFT fields with exact page_no and line ranges, preserving continuations."""
    lines = text.splitlines()
    occurrences: list[dict[str, Any]] = []
    current_page = 1
    active: dict[str, Any] | None = None

    for idx, line in enumerate(lines, 1):
        pm = PAGE_HEADER_RE.match(line.strip())
        if pm:
            current_page = int(pm.group(1))
            continue

        stripped = line.strip()
        # End-of-SWIFT-block marker or browser print footer line terminates active field
        if stripped in ("-}", "}") or stripped.startswith("https://") or stripped.startswith("http://"):
            if active is not None:
                occurrences.append(active)
                active = None
            continue

        fm = SWIFT_FIELD_RE.match(stripped)
        if fm:
            if active is not None:
                occurrences.append(active)
            field_code = fm.group(1)
            first_val = fm.group(2).strip()
            active = {
                "field": field_code,
                "page_no": current_page,
                "line_start": idx,
                "line_end": idx,
                "lines": [first_val] if first_val else [],
            }
        elif active is not None:
            if stripped:
                active["lines"].append(stripped)
            active["line_end"] = idx

    if active is not None:
        occurrences.append(active)

    for occ in occurrences:
        occ["text"] = "\n".join(occ.pop("lines")).strip()
    return occurrences


def scan_context_hints(text: str) -> list[dict[str, Any]]:
    """Scan lines for high-risk clauses and return line-anchored context-read hints."""
    lines = text.splitlines()
    hints: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    current_page = 1

    for idx, line in enumerate(lines, 1):
        pm = PAGE_HEADER_RE.match(line.strip())
        if pm:
            current_page = int(pm.group(1))
            continue
        for pat, category, reminder in CONTEXT_HINTS:
            if pat.search(line):
                key = (category, idx)
                if key not in seen:
                    seen.add(key)
                    hints.append(
                        {
                            "category": category,
                            "page_no": current_page,
                            "line_no": idx,
                            "excerpt": line.strip()[:160],
                            "reminder": reminder,
                        }
                    )
    return hints


def compute_arithmetic_aids(fields: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute bounded Decimal amount/tolerance/insurance and date scenario aids."""
    by_code: dict[str, list[dict[str, Any]]] = {}
    for f in fields:
        by_code.setdefault(f["field"], []).append(f)

    aids: dict[str, Any] = {
        "disclaimer": "确定性辅助核算结果，仅作审单参考；须结合信用证原文与UCP600/ISBP821确认公式适用前提",
    }

    # 32B amount + 39A tolerance + 110% scenario insurance
    if "32B" in by_code:
        raw_32b = by_code["32B"][0]["text"]
        m_amt = AMOUNT_32B_RE.search(raw_32b)
        if m_amt:
            ccy = m_amt.group(1)
            amt = parse_decimal_amount(m_amt.group(2))
            if amt is not None:
                amt_info: dict[str, Any] = {
                    "currency": ccy,
                    "base_amount": quantize_money(amt),
                    "insurance_110pct_scenario": quantize_money(amt * Decimal("1.10")),
                    "insurance_note": "情景测算(按32B基数110%)；交单时须按信用证规定比例及商业发票金额或UCP600 28(f)(ii)核对",
                }
                if "39A" in by_code:
                    m_tol = TOLERANCE_39A_RE.search(by_code["39A"][0]["text"])
                    if m_tol:
                        plus_pct = Decimal(m_tol.group(1))
                        minus_pct = Decimal(m_tol.group(2))
                        max_amt = amt * (Decimal("1") + plus_pct / Decimal("100"))
                        min_amt = amt * (Decimal("1") - minus_pct / Decimal("100"))
                        amt_info["tolerance_39A"] = f"+{plus_pct}% / -{minus_pct}%"
                        amt_info["min_amount_39A"] = quantize_money(min_amt)
                        amt_info["max_amount_39A"] = quantize_money(max_amt)
                        amt_info["tolerance_rule_note"] = "须结合本机企业配置中的公差政策核对，并检查47A是否以NOT TO EXCEED等措辞架空39A"
                aids["amount_and_tolerance"] = amt_info

    # Dates: 31C (issue), 44C (latest shipment), 31D (expiry), 48 (presentation)
    d_issue = parse_swift_date(by_code["31C"][0]["text"]) if "31C" in by_code else None
    d_ship = parse_swift_date(by_code["44C"][0]["text"]) if "44C" in by_code else None
    d_exp = parse_swift_date(by_code["31D"][0]["text"]) if "31D" in by_code else None

    date_info: dict[str, Any] = {}
    if d_issue:
        date_info["issue_date_31C"] = d_issue.isoformat()
    if d_ship:
        date_info["latest_shipment_44C"] = d_ship.isoformat()
    if d_exp:
        date_info["expiry_date_31D"] = d_exp.isoformat()
    if d_issue and d_ship:
        date_info["issue_to_latest_shipment_calendar_days"] = (d_ship - d_issue).days
    if d_ship and d_exp:
        date_info["latest_shipment_to_expiry_calendar_days"] = (d_exp - d_ship).days
    if "48" in by_code:
        date_info["presentation_period_48_raw"] = by_code["48"][0]["text"]
    if date_info:
        date_info["date_rule_note"] = (
            "情景测算：备货与交期缓冲须按本机企业配置或实际生产周期核对；"
            "UCP600 29(a)允许到期日/交单截止日遇银行非营业日顺延，但29(c)不顺延最迟装运日"
        )
        aids["dates"] = date_info

    return aids


def check_invoice_arithmetic(
    line_items: list[dict[str, Any]],
    declared_subtotal: str | None = None,
    extra_charges: list[dict[str, Any]] | None = None,
    declared_total: str | None = None,
    insurance_amount: str | None = None,
    insurance_ratio_pct: str = "110",
) -> dict[str, Any]:
    """Exact Decimal check for invoice line items, extra charges, total, and insurance coverage."""
    computed_subtotal = Decimal("0")
    line_checks: list[dict[str, Any]] = []

    for idx, item in enumerate(line_items, 1):
        qty = parse_decimal_amount(str(item.get("qty", "")))
        unit_price = parse_decimal_amount(str(item.get("unit_price", "")))
        declared_line = parse_decimal_amount(str(item.get("amount", "")))
        if qty is None or unit_price is None:
            line_checks.append({"line": idx, "status": "skipped", "note": "缺少数量或单价"})
            continue
        expected_line = (qty * unit_price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        computed_subtotal += expected_line
        diff = (declared_line - expected_line) if declared_line is not None else Decimal("0")
        line_checks.append(
            {
                "line": idx,
                "expected_amount": quantize_money(expected_line),
                "declared_amount": quantize_money(declared_line) if declared_line is not None else None,
                "diff": quantize_money(diff),
                "matches": abs(diff) <= Decimal("0.01"),
            }
        )

    extras_sum = Decimal("0")
    for ch in extra_charges or []:
        val = parse_decimal_amount(str(ch.get("amount", "")))
        if val is not None:
            extras_sum += val

    computed_total = computed_subtotal + extras_sum
    decl_sub = parse_decimal_amount(declared_subtotal) if declared_subtotal else None
    decl_tot = parse_decimal_amount(declared_total) if declared_total else None

    result: dict[str, Any] = {
        "line_checks": line_checks,
        "computed_subtotal": quantize_money(computed_subtotal),
        "declared_subtotal": quantize_money(decl_sub) if decl_sub is not None else None,
        "subtotal_matches": (abs(decl_sub - computed_subtotal) <= Decimal("0.01")) if decl_sub is not None else None,
        "extra_charges_total": quantize_money(extras_sum),
        "has_extra_charges": extras_sum != Decimal("0"),
        "computed_total": quantize_money(computed_total),
        "declared_total": quantize_money(decl_tot) if decl_tot is not None else None,
        "total_matches": (abs(decl_tot - computed_total) <= Decimal("0.01")) if decl_tot is not None else None,
        "rule_boundary_note": (
            "本计算为内部十进制定点复核；须结合信用证45A贸易术语、ISBP821 A22及C9/C10"
            "判断额外加价或尾差是否构成银行拒付级不符点"
        ),
    }

    if insurance_amount is not None:
        base_for_ins = decl_tot if decl_tot is not None else computed_total
        ratio = parse_decimal_amount(insurance_ratio_pct) or Decimal("110")
        min_ins = (base_for_ins * ratio / Decimal("100")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        actual_ins = parse_decimal_amount(insurance_amount)
        if actual_ins is not None:
            gap = min_ins - actual_ins
            result["insurance_check"] = {
                "base_invoice_amount": quantize_money(base_for_ins),
                "ratio_pct": str(ratio),
                "minimum_required": quantize_money(min_ins),
                "actual_insured": quantize_money(actual_ins),
                "shortfall": quantize_money(gap) if gap > Decimal("0") else "0.00",
                "sufficient": actual_ins >= min_ins,
            }

    return result


def precheck_text(text: str, source_name: str = "") -> dict[str, Any]:
    """Run SWIFT candidate locating, context-read hint scanning, and Decimal aids on text."""
    fields = locate_swift_fields(text)
    hints = scan_context_hints(text)
    is_swift_lc = len(fields) >= 3
    aids = compute_arithmetic_aids(fields) if is_swift_lc else {}

    return {
        "source_name": source_name,
        "is_swift_lc": is_swift_lc,
        "field_count": len(fields),
        "fields": fields,
        "context_hints": hints,
        "arithmetic_aids": aids,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="SWIFT 字段带行号候选定位与十进制定点辅助核算（辅助不替代原文）"
    )
    parser.add_argument("input_txt", help="提取后的文本文件路径")
    parser.add_argument("-o", "--output", help="输出 JSON 文件路径（省略则打印到 stdout）")
    args = parser.parse_args()

    src = Path(args.input_txt).expanduser().resolve()
    if not src.is_file():
        print(f"错误: 文本文件不存在: {src}", file=sys.stderr)
        return 1

    text = src.read_text(encoding="utf-8")
    res = precheck_text(text, source_name=src.name)
    encoded = json.dumps(res, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).expanduser().resolve().write_text(encoded, encoding="utf-8")
    else:
        print(encoded)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
