"""AI Assistant & Smart Query Engine for Owner Insurance Command Center."""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from app.core.config import settings


def _build_smart_answer(question: str, snapshot: dict[str, Any]) -> tuple[str, list[str]]:
    """Deterministic query engine over live organisation insurance metrics."""
    q = question.strip().lower()
    highlights: list[str] = []

    overdue_total = int(snapshot.get("overdue_followups", 0))
    overdue_by_staff: dict[str, int] = snapshot.get("overdue_by_staff", {})
    unassigned_expiring = int(snapshot.get("unassigned_expiring_count", 0))
    expiring_3d_unassigned = int(snapshot.get("expiring_3d_unassigned", 0))
    expiring_30d = int(snapshot.get("expiring_soon_30d", 0))
    expired = int(snapshot.get("expired_policies", 0))
    premium_risk = float(snapshot.get("total_premium_at_risk", 0.0))
    commission = float(snapshot.get("total_commission_earned", 0.0))
    daily = snapshot.get("daily_summary", {})
    staff_rows: list[dict[str, Any]] = snapshot.get("staff_scorecard", [])
    lost_reasons: dict[str, dict[str, Any]] = snapshot.get("lost_reasons", {})

    for row in staff_rows:
        sname = str(row.get("staff", "")).strip()
        if sname and sname.lower() in q:
            ans = (
                f"{sname}: {row.get('assigned', 0)} renewals/enquiries assigned, "
                f"{row.get('calls_today', 0)} calls & "
                f"{row.get('whatsapp_today', 0)} WhatsApp today "
                f"({row.get('total_calls_wa', 0)} total), "
                f"{row.get('overdue', 0)} overdue follow-ups, "
                f"{row.get('converted', 0)} converted."
            )
            highlights = [
                f"Assigned: {row.get('assigned', 0)}",
                f"Overdue: {row.get('overdue', 0)}",
                f"Converted: {row.get('converted', 0)}",
            ]
            return ans, highlights

    if any(k in q for k in ("overdue", "miss", "late", "delay", "pending", "alert", "leak")):
        if overdue_total == 0 and expiring_3d_unassigned == 0:
            return (
                "Great news — there are currently 0 overdue follow-ups and "
                "0 unassigned policies expiring in the next 3 days.",
                ["Overdue: 0", "Unassigned (3d): 0"],
            )
        staff_bits = ", ".join(f"{k}: {v}" for k, v in overdue_by_staff.items()) or "None"
        ans = (
            f"There are {overdue_total} overdue follow-ups ({staff_bits}). "
            f"Also, {expiring_3d_unassigned} policies expiring within 3 days are unassigned "
            f"(total {unassigned_expiring} unassigned expiring/expired policies)."
        )
        highlights = [
            f"Overdue follow-ups: {overdue_total}",
            f"Expiring in 3d unassigned: {expiring_3d_unassigned}",
            f"Total unassigned: {unassigned_expiring}",
        ]
        return ans, highlights

    if any(k in q for k in ("commission", "margin", "earn", "income", "payout", "profit")):
        ans = (
            f"Total Owner Commission recorded is ₹{commission:,.0f} across policies. "
            f"Currently ₹{premium_risk:,.0f} in renewal premium is at risk across "
            f"{expiring_30d} policies expiring in 30 days."
        )
        highlights = [
            f"Commission earned: ₹{commission:,.0f}",
            f"Premium at risk: ₹{premium_risk:,.0f}",
        ]
        return ans, highlights

    if any(k in q for k in ("lost", "reason", "drop", "cancel", "outside")):
        if not lost_reasons:
            return "No enquiries have been marked Lost with a reason yet.", ["Lost count: 0"]
        parts = [
            f"{reason}: {info['count']} (₹{info['premium']:,.0f})"
            for reason, info in sorted(lost_reasons.items(), key=lambda x: -x[1]["count"])
        ]
        ans = "Lost enquiry breakdown: " + "; ".join(parts) + "."
        highlights = [f"{r}: {i['count']}" for r, i in list(lost_reasons.items())[:3]]
        return ans, highlights

    if any(k in q for k in ("today", "innu", "innathe", "daily", "summary", "activity")):
        ans = (
            f"Today's summary: {daily.get('calls_today', 0)} calls, "
            f"{daily.get('whatsapp_today', 0)} WhatsApp reminders, "
            f"{daily.get('quotes_today', 0)} quotes shared, "
            f"{daily.get('converted_today', 0)} converted, "
            f"and {overdue_total} overdue follow-ups needing attention."
        )
        highlights = [
            f"Calls today: {daily.get('calls_today', 0)}",
            f"Quotes today: {daily.get('quotes_today', 0)}",
            f"Converted today: {daily.get('converted_today', 0)}",
        ]
        return ans, highlights

    if any(k in q for k in ("unassigned", "assign", "split")):
        ans = (
            f"You have {unassigned_expiring} unassigned expiring/expired policies "
            f"({expiring_3d_unassigned} expiring within 3 days). "
            "Use Auto-Split Unassigned in Renewals to distribute them to staff."
        )
        highlights = [
            f"Unassigned total: {unassigned_expiring}",
            f"Urgent (<= 3 days): {expiring_3d_unassigned}",
        ]
        return ans, highlights

    if any(k in q for k in ("staff", "team", "employee", "performance", "who")):
        if not staff_rows:
            return "No staff activity recorded yet.", []
        top = sorted(
            staff_rows,
            key=lambda r: (-int(r.get("converted", 0)), -int(r.get("total_calls_wa", 0))),
        )
        lines = [
            f"{r['staff']}: {r['assigned']} assigned, {r['total_calls_wa']} calls/WA, "
            f"{r['overdue']} overdue, {r['converted']} converted"
            for r in top[:5]
        ]
        ans = "Staff performance summary — " + " | ".join(lines) + "."
        highlights = [f"{r['staff']}: {r['converted']} conv" for r in top[:3]]
        return ans, highlights

    ans = (
        f"Insurance Status: {expiring_30d} policies expiring in 30 days "
        f"({expired} expired, ₹{premium_risk:,.0f} premium at risk), "
        f"{unassigned_expiring} unassigned, {overdue_total} overdue follow-ups, "
        f"and ₹{commission:,.0f} total owner commission earned. "
        f"Today: {daily.get('calls_today', 0)} calls & "
        f"{daily.get('whatsapp_today', 0)} WhatsApp reminders logged."
    )
    highlights = [
        f"Expiring (30d): {expiring_30d}",
        f"Overdue: {overdue_total}",
        f"Commission: ₹{commission:,.0f}",
    ]
    return ans, highlights


async def answer_insurance_query(
    question: str, snapshot: dict[str, Any]
) -> tuple[str, str, list[str]]:
    """Return (answer, engine, highlights) via Gemini or Smart Query Engine."""
    fallback_answer, highlights = _build_smart_answer(question, snapshot)
    api_key = settings.GEMINI_API_KEY.strip()
    if not api_key:
        return fallback_answer, "smart_engine", highlights

    system_instruction = (
        "You are PUCdesk Insurance Command AI for a Kerala vehicle PUC & Motor Insurance "
        "business owner. Answer concisely (2-4 sentences) using ONLY the provided JSON metrics. "
        "If the user writes in Malayalam or Manglish, reply naturally in Manglish/English; "
        "otherwise reply in English. Highlight overdue follow-ups, unassigned urgent renewals, "
        "commission (₹), or lost reasons accurately. Never invent numbers."
    )
    metrics_json = json.dumps(snapshot, ensure_ascii=False)
    prompt = f"Live Insurance Metrics:\n{metrics_json}\n\nOwner Question: {question}"

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.GEMINI_MODEL}:generateContent?key={api_key}"
    )
    body = {
        "system_instruction": {"parts": [{"text": system_instruction}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 300},
    }

    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            res = await client.post(url, json=body)
            if res.status_code == 200:
                data = res.json()
                candidates = data.get("candidates") or []
                if candidates:
                    parts = candidates[0].get("content", {}).get("parts", [])
                    text = "".join(str(p.get("text", "")) for p in parts).strip()
                    text = re.sub(r"\n{3,}", "\n\n", text)
                    if text:
                        return text, "gemini", highlights
    except Exception:
        pass

    return fallback_answer, "smart_engine", highlights
