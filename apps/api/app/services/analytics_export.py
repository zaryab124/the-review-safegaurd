"""Real CSV and native PDF 1.4 report exporters for AI ReviewGuard Analytics (Phase 7)."""
from __future__ import annotations

import csv
import io
from typing import Any


def render_analytics_csv(report: dict[str, Any]) -> bytes:
    """Serialize complete Phase 7 business/agency analytics report into UTF-8 CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf)

    dash = report["dashboard"]
    adv = report["advanced"]
    agency = report.get("agency", {})
    wl = report.get("white_label_branding") or {}
    wl_enabled = bool(wl.get("enabled"))

    header_title = (
        wl.get("header_title") or f"{wl.get('brand_name', 'Agency')} — Reputation Analytics Report"
        if wl_enabled
        else "AI ReviewGuard — Review Analytics & Business Intelligence Report"
    )
    writer.writerow([header_title])
    if wl_enabled:
        writer.writerow(["Prepared By", wl.get("brand_name", "Agency")])
        if wl.get("footer_text"):
            writer.writerow(["Notice", wl["footer_text"]])
    writer.writerow(["Scope", report.get("scope_label", "Workspace")])
    writer.writerow(["Generated At", report.get("generated_at", "")])
    writer.writerow([])

    writer.writerow(["Section", "Metric", "Value"])
    writer.writerow(["Executive KPIs", "Total Reviews", dash["total_review_count"]])
    writer.writerow(["Executive KPIs", "Average Rating", dash["average_rating"]])
    writer.writerow(
        ["Executive KPIs", "Review Growth (%)", dash["review_growth"]["growth_pct"]]
    )
    writer.writerow(["Executive KPIs", "Response Rate (%)", dash["response_rate_pct"]])
    writer.writerow(
        [
            "Executive KPIs",
            "Average Response Time (hours)",
            dash["average_response_time_hours"]
            if dash["average_response_time_hours"] is not None
            else "N/A",
        ]
    )
    writer.writerow(
        [
            "Executive KPIs",
            "Potential Policy Violations",
            dash["potential_policy_violations_total"],
        ]
    )
    writer.writerow(
        [
            "Executive KPIs",
            "Unresolved Customer Complaints",
            dash["unresolved_customer_complaints_count"],
        ]
    )
    writer.writerow([])

    if agency.get("client_comparison"):
        writer.writerow(
            [
                "Client Comparison",
                "Client Name",
                "Locations",
                "Reviews",
                "Avg Rating",
                "Growth %",
                "Response Rate %",
                "Violations",
                "Unresolved Complaints",
                "Top Complaint",
            ]
        )
        for cli in agency["client_comparison"]:
            writer.writerow(
                [
                    "Client",
                    cli["name"],
                    cli.get("location_count", 0),
                    cli["review_count"],
                    cli["average_rating"],
                    cli.get("review_growth_pct", 0.0),
                    cli["response_rate_pct"],
                    cli["policy_violation_count"],
                    cli["unresolved_complaints"],
                    cli.get("top_complaint") or "None",
                ]
            )
        writer.writerow([])

    writer.writerow(
        [
            "Location Comparison",
            "Location Name",
            "Reviews",
            "Avg Rating",
            "Positive %",
            "Response Rate %",
            "Avg Response Hours",
            "Violations",
            "Unresolved Complaints",
            "Top Complaint",
        ]
    )
    for loc in adv.get("location_comparison", []):
        writer.writerow(
            [
                "Location",
                loc["name"],
                loc["review_count"],
                loc["average_rating"],
                loc["positive_pct"],
                loc["response_rate_pct"],
                loc["average_response_time_hours"]
                if loc["average_response_time_hours"] is not None
                else "N/A",
                loc["policy_violation_count"],
                loc["unresolved_complaints"],
                loc.get("top_complaint") or "None",
            ]
        )
    writer.writerow([])

    writer.writerow(
        ["Top Complaints", "Theme", "Dimension", "Mentions", "Share of Negative %", "Locations"]
    )
    for comp in adv.get("frequently_mentioned_complaints", []):
        writer.writerow(
            [
                "Complaint",
                comp["label"],
                comp["dimension"],
                comp["mention_count"],
                comp["share_of_negative_pct"],
                "; ".join(comp["affected_locations"]),
            ]
        )
    writer.writerow([])

    writer.writerow(
        ["Grounded AI Insights", "Category", "Severity", "Supporting Reviews", "Summary"]
    )
    for ins in report.get("ai_insights", []):
        writer.writerow(
            [
                "Insight",
                ins["category"],
                ins["severity"],
                ins["supporting_review_count"],
                ins["summary"],
            ]
        )

    return buf.getvalue().encode("utf-8")


def _pdf_escape(text: str) -> str:
    ascii_safe = text.encode("latin-1", errors="replace").decode("latin-1")
    return ascii_safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap_text(text: str, width: int = 86) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    cur = words[0]
    for w in words[1:]:
        if len(cur) + 1 + len(w) <= width:
            cur = f"{cur} {w}"
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def render_analytics_pdf(report: dict[str, Any]) -> bytes:
    """Build a valid, multi-page native PDF 1.4 executive analytics report."""
    dash = report["dashboard"]
    adv = report["advanced"]
    agency = report.get("agency", {})
    wl = report.get("white_label_branding") or {}
    wl_enabled = bool(wl.get("enabled"))

    if wl_enabled:
        brand_name = wl.get("brand_name") or "Agency"
        pdf_title = wl.get("header_title") or f"{brand_name} - Executive Reputation Report"
        footer_text = wl.get("footer_text") or f"Prepared by {brand_name}."
        if not wl.get("hide_reviewguard_attribution", False):
            pdf_subtitle = f"{footer_text}  |  Powered by AI ReviewGuard"
        else:
            pdf_subtitle = footer_text
    else:
        pdf_title = "AI ReviewGuard - Review Analytics & Business Intelligence"
        pdf_subtitle = "Owned by IMPACT Enterprise - Grounded strictly in verified tenant review data."

    # Collect formatted lines as (font_key, font_size, text)
    lines: list[tuple[str, int, str]] = [
        ("F2", 16, pdf_title),
        ("F1", 10, f"Scope: {report.get('scope_label', 'Workspace')}  |  Generated: {report.get('generated_at', '')[:19]}Z"),
        ("F1", 9, pdf_subtitle),
        ("F1", 10, ""),
        ("F2", 12, "1. Executive KPI Summary"),
        ("F1", 10, f"  Total Reviews: {dash['total_review_count']}   |   Average Rating: {dash['average_rating']}/5.0   |   Growth: {dash['review_growth']['growth_pct']}%"),
        ("F1", 10, f"  Response Rate: {dash['response_rate_pct']}%   |   Avg Response Time: {dash['average_response_time_hours'] if dash['average_response_time_hours'] is not None else 'N/A'} hrs"),
        ("F1", 10, f"  Potential Policy Violations: {dash['potential_policy_violations_total']}   |   Unresolved Complaints: {dash['unresolved_customer_complaints_count']}"),
        ("F1", 10, ""),
        ("F2", 12, "2. Grounded AI Insights"),
    ]

    insights = report.get("ai_insights", [])
    if not insights:
        lines.append(("F1", 10, "  No statistically significant insights detected in the selected date window."))
    else:
        for ins in insights:
            for idx, wrapped in enumerate(
                _wrap_text(
                    f"[{ins['severity'].upper()}] {ins['summary']} (Backed by {ins['supporting_review_count']} review(s))",
                    width=88,
                )
            ):
                prefix = "  - " if idx == 0 else "    "
                lines.append(("F1", 9, f"{prefix}{wrapped}"))

    lines.append(("F1", 10, ""))
    lines.append(("F2", 12, "3. Frequently Mentioned Complaints & Product/Service Feedback"))
    for comp in adv.get("frequently_mentioned_complaints", [])[:8]:
        lines.append(
            (
                "F1",
                9,
                f"  - {comp['label']} ({comp['dimension']}): {comp['mention_count']} mentions ({comp['share_of_negative_pct']}% of negative)",
            )
        )
    if not adv.get("frequently_mentioned_complaints"):
        lines.append(("F1", 9, "  No recurring complaints extracted in this window."))

    if agency.get("client_comparison"):
        lines.append(("F1", 10, ""))
        lines.append(("F2", 12, "4. Agency Client Comparison"))
        for cli in agency["client_comparison"][:12]:
            lines.append(
                (
                    "F1",
                    9,
                    (
                        f"  - {cli['name']}: {cli['review_count']} reviews | {cli['average_rating']}* | "
                        f"Resp {cli['response_rate_pct']}% | Violations {cli['policy_violation_count']} | "
                        f"Unresolved {cli['unresolved_complaints']}"
                    ),
                )
            )

    lines.append(("F1", 10, ""))
    lines.append(("F2", 12, "5. Location Comparison"))
    for loc in adv.get("location_comparison", [])[:15]:
        lines.append(
            (
                "F1",
                9,
                (
                    f"  - {loc['name']}: {loc['review_count']} reviews | {loc['average_rating']}* | "
                    f"Pos {loc['positive_pct']}% | Resp {loc['response_rate_pct']}% | "
                    f"Unresolved {loc['unresolved_complaints']}"
                ),
            )
        )

    if adv.get("volume_anomalies"):
        lines.append(("F1", 10, ""))
        lines.append(("F2", 12, "6. Review Volume Anomalies"))
        for anom in adv["volume_anomalies"][:6]:
            lines.append(
                (
                    "F1",
                    9,
                    (
                        f"  - {anom['date']}: {anom['review_count']} reviews "
                        f"({anom['multiplier']}x baseline {anom['baseline_daily_avg']}/day, "
                        f"{anom['negative_share_pct']}% negative)"
                    ),
                )
            )

    # Paginate into US Letter pages (612 x 792 pt)
    max_lines_per_page = 46
    pages: list[list[tuple[str, int, str]]] = [
        lines[i : i + max_lines_per_page] for i in range(0, len(lines), max_lines_per_page)
    ] or [[("F1", 10, "Empty report")]]

    # Build PDF objects cleanly
    # Obj 1: Catalog, Obj 2: Pages, Obj 3: Helvetica, Obj 4: Helvetica-Bold
    objects: list[bytes] = []
    page_obj_ids: list[int] = []

    next_id = 5
    page_entries: list[tuple[int, int, bytes]] = []
    for page_lines in pages:
        content_cmds = ["BT", "48 748 Td"]
        for font_key, font_size, line_text in page_lines:
            content_cmds.append(f"/{font_key} {font_size} Tf")
            content_cmds.append(f"({_pdf_escape(line_text)}) Tj")
            content_cmds.append("0 -15 Td")
        content_cmds.append("ET")
        stream_bytes = "\n".join(content_cmds).encode("latin-1", errors="replace")

        content_id = next_id
        page_id = next_id + 1
        next_id += 2
        page_obj_ids.append(page_id)
        page_entries.append((content_id, page_id, stream_bytes))

    kids_ref = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    objects.append(
        f"2 0 obj\n<< /Type /Pages /Kids [{kids_ref}] /Count {len(page_obj_ids)} >>\nendobj\n".encode("ascii")
    )
    objects.append(
        b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n"
    )
    objects.append(
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>\nendobj\n"
    )

    for content_id, page_id, stream_bytes in page_entries:
        objects.append(
            f"{content_id} 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream\nendobj\n"
        )
        objects.append(
            (
                f"{page_id} 0 obj\n"
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
                f"/Contents {content_id} 0 R >>\nendobj\n"
            ).encode("ascii")
        )

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))

    out.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(out)
