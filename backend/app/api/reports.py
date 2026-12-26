"""
RIDERGUARD Reports API (Phase 2 Enhanced PDF Reports)
Generates publication-grade downloadable PDF reports with:
  - Professional cover section & summary KPIs
  - Embedded matplotlib charts (Safety Score gauge, Sub-Score bars, Event distribution)
  - GPS route summary & DBSCAN risk-zone summary
  - Optional Trip Comparison table (?compare_ids=id1,id2)
  - Complete paginated event log (no 30-event truncation)
  - Signal processing methodology, limitations & analytical disclaimer
"""
import io
import json
import logging
from datetime import datetime
from typing import List, Dict, Any, Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm, cm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    PageBreak, HRFlowable, Image as RLImage,
)

from app.core.database import get_db
from app.analytics.risk_zones import (
    cluster_risk_zones,
    compute_route_distance_km,
    compute_trip_duration_seconds,
)
from app.api.analytics_api import collect_gps_tagged_events, build_comparison_data
from app.intelligence.safety_history import compute_safety_history
from app.intelligence.accident_timeline import build_accident_timeline

logger = logging.getLogger(__name__)
router = APIRouter()


def _safe_json(raw: Optional[str], default):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return default


def _score_hex(score: float) -> str:
    if score >= 80:
        return "#10b981"
    if score >= 60:
        return "#06b6d4"
    if score >= 40:
        return "#f59e0b"
    return "#ef4444"


def _make_score_chart(score: float, risk_class: str) -> io.BytesIO:
    """Render a clean horizontal safety score gauge bar as PNG bytes."""
    fig, ax = plt.subplots(figsize=(6.4, 1.35), dpi=160)
    fig.patch.set_facecolor("#ffffff")
    ax.set_facecolor("#f8fafc")

    # Background bands
    ax.barh([0], [40], left=0, height=0.52, color="#fee2e2", edgecolor="none")
    ax.barh([0], [25], left=40, height=0.52, color="#fef3c7", edgecolor="none")
    ax.barh([0], [20], left=65, height=0.52, color="#cffafe", edgecolor="none")
    ax.barh([0], [15], left=85, height=0.52, color="#d1fae5", edgecolor="none")

    bar_color = _score_hex(score)
    ax.barh([0], [max(0.0, min(100.0, score))], left=0, height=0.34, color=bar_color, edgecolor="none")
    ax.axvline(score, color="#0f172a", linewidth=1.8, ymin=0.15, ymax=0.85)

    ax.set_xlim(0, 100)
    ax.set_ylim(-0.6, 0.6)
    ax.set_yticks([])
    ax.set_xticks([0, 20, 40, 65, 85, 100])
    ax.tick_params(axis="x", labelsize=8, colors="#475569")
    for spine in ("top", "right", "left"):
        ax.spines[spine].set_visible(False)
    ax.spines["bottom"].set_color("#cbd5e1")

    label = f"Composite Safety Score: {score:.1f} / 100  ({risk_class.replace('_', ' ').title()})"
    ax.set_title(label, fontsize=10, fontweight="bold", color="#0f172a", pad=8, loc="left")

    buf = io.BytesIO()
    plt.tight_layout(pad=0.6)
    fig.savefig(buf, format="png", facecolor=fig.get_facecolor())
    plt.close(fig)
    buf.seek(0)
    return buf


def _make_subscore_chart(breakdown_rows: List[Dict[str, Any]]) -> Optional[io.BytesIO]:
    """Render category sub-score horizontal bars."""
    avail = [b for b in breakdown_rows if b.get("available")]
    if not avail:
        return None

    labels = [b["category"] for b in avail]
    scores = [float(b["score"]) for b in avail]
    bar_colors = [_score_hex(s) for s in scores]

    fig, ax = plt.subplots(figsize=(6.4, max(2.2, 0.42 * len(labels) + 0.6)), dpi=160)
    fig.patch.set_facecolor("#ffffff")
    ax.set_facecolor("#f8fafc")

    y = np.arange(len(labels))
    bars = ax.barh(y, scores, color=bar_colors, height=0.6)
    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=8, color="#1e293b")
    ax.invert_yaxis()
    ax.set_xlim(0, 108)
    ax.set_xlabel("Sub-Score (0-100)", fontsize=8, color="#475569")
    ax.set_title("Safety Sub-Score Breakdown", fontsize=10, fontweight="bold", color="#0f172a", loc="left", pad=6)
    ax.grid(axis="x", linestyle="--", alpha=0.4, color="#94a3b8")
    ax.set_axisbelow(True)

    for bar, val in zip(bars, scores):
        ax.text(val + 1.5, bar.get_y() + bar.get_height() / 2, f"{val:.0f}", va="center", fontsize=7.5, color="#0f172a", fontweight="bold")

    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    ax.spines["left"].set_color("#cbd5e1")
    ax.spines["bottom"].set_color("#cbd5e1")

    buf = io.BytesIO()
    plt.tight_layout(pad=0.6)
    fig.savefig(buf, format="png", facecolor=fig.get_facecolor())
    plt.close(fig)
    buf.seek(0)
    return buf


def _make_event_dist_chart(event_rows: List[Dict[str, Any]]) -> Optional[io.BytesIO]:
    """Render event distribution bar chart by category."""
    if not event_rows:
        return None

    counts: Dict[str, int] = {}
    for ev in event_rows:
        cat = str(ev.get("category", "unknown")).replace("_", " ").title()
        counts[cat] = counts.get(cat, 0) + 1

    labels = list(counts.keys())
    values = list(counts.values())

    fig, ax = plt.subplots(figsize=(6.4, 2.5), dpi=160)
    fig.patch.set_facecolor("#ffffff")
    ax.set_facecolor("#f8fafc")

    x = np.arange(len(labels))
    bars = ax.bar(x, values, color="#0891b2", width=0.55)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=7.5, color="#1e293b", rotation=18, ha="right")
    ax.set_ylabel("Event Count", fontsize=8, color="#475569")
    ax.set_title("Detected Event Distribution by Category", fontsize=10, fontweight="bold", color="#0f172a", loc="left", pad=6)
    ax.grid(axis="y", linestyle="--", alpha=0.4, color="#94a3b8")
    ax.set_axisbelow(True)

    for bar, val in zip(bars, values):
        ax.text(bar.get_x() + bar.get_width() / 2, val + 0.1, str(val), ha="center", va="bottom", fontsize=7.5, color="#0f172a", fontweight="bold")

    ax.set_ylim(0, max(values) * 1.25 + 0.5)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    ax.spines["left"].set_color("#cbd5e1")
    ax.spines["bottom"].set_color("#cbd5e1")

    buf = io.BytesIO()
    plt.tight_layout(pad=0.6)
    fig.savefig(buf, format="png", facecolor=fig.get_facecolor())
    plt.close(fig)
    buf.seek(0)
    return buf


@router.get("/{analysis_id}/pdf")
async def download_report(
    analysis_id: str,
    compare_ids: Optional[str] = Query(None, description="Optional comma-separated analysis IDs for comparison section"),
    include_intelligence: bool = Query(True, description="Include optional Phase 6 Rider Intelligence appendix"),
):
    """Generate and download a Phase 2 enhanced PDF report for an analysis."""
    db = await get_db()
    try:
        cursor = await db.execute("SELECT * FROM analyses WHERE id = ?", (analysis_id,))
        row = await cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Analysis not found.")

        row = dict(row)

        # Events (ALL events — complete paginated table)
        cursor = await db.execute(
            "SELECT * FROM events WHERE analysis_id = ? ORDER BY row_index",
            (analysis_id,),
        )
        event_rows = [dict(r) for r in await cursor.fetchall()]

        # Score breakdown
        cursor = await db.execute(
            "SELECT * FROM score_breakdown WHERE analysis_id = ?",
            (analysis_id,),
        )
        breakdown_rows = [dict(r) for r in await cursor.fetchall()]

        # Emergency simulations for this trip
        cursor = await db.execute(
            "SELECT * FROM emergency_simulations WHERE analysis_id = ? ORDER BY created_at DESC",
            (analysis_id,),
        )
        em_rows = [dict(r) for r in await cursor.fetchall()]

        # GPS route & risk-zone summary
        gps_points = _safe_json(row.get("gps_points_json"), [])
        time_series = _safe_json(row.get("time_series_json"), [])
        config = _safe_json(row.get("config_snapshot"), {})
        sp_meta = config.get("signal_processing", {})
        limitations = _safe_json(row.get("limitations"), [])
        ml_data = _safe_json(row.get("ml_results_json"), None)

        distance_km = compute_route_distance_km(gps_points)
        duration_s = compute_trip_duration_seconds(time_series, gps_points)
        speeds = [
            float(pt["values"]["speed"])
            for pt in time_series
            if isinstance(pt.get("values"), dict) and pt["values"].get("speed") is not None
        ]

        tagged_events = await collect_gps_tagged_events(db, analysis_id=analysis_id)
        risk_zone_data = cluster_risk_zones(tagged_events, eps_meters=150.0, min_samples=2)

        comparison_data = None
        if compare_ids:
            id_list = [i.strip() for i in compare_ids.split(",") if i.strip()]
            if analysis_id not in id_list:
                id_list.insert(0, analysis_id)
            if len(set(id_list)) >= 2:
                try:
                    comparison_data = await build_comparison_data(db, list(dict.fromkeys(id_list)))
                except HTTPException:
                    comparison_data = None

        # Build PDF document
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            rightMargin=1.7 * cm,
            leftMargin=1.7 * cm,
            topMargin=1.7 * cm,
            bottomMargin=1.7 * cm,
        )

        styles = getSampleStyleSheet()
        cover_title = ParagraphStyle(
            "RGCoverTitle", parent=styles["Title"],
            fontSize=28, leading=32, textColor=colors.white, alignment=0,
        )
        cover_sub = ParagraphStyle(
            "RGCoverSub", parent=styles["Normal"],
            fontSize=12, leading=16, textColor=colors.HexColor("#a5f3fc"), alignment=0,
        )
        heading_style = ParagraphStyle(
            "RGHeading", parent=styles["Heading2"],
            fontSize=13, spaceBefore=6 * mm, spaceAfter=3 * mm,
            textColor=colors.HexColor("#0f172a"),
        )
        body_style = ParagraphStyle(
            "RGBody", parent=styles["Normal"],
            fontSize=9, leading=13, spaceAfter=2 * mm,
            textColor=colors.HexColor("#334155"),
        )
        small_style = ParagraphStyle(
            "RGSmall", parent=styles["Normal"],
            fontSize=7.5, leading=10, spaceAfter=1.5 * mm,
            textColor=colors.HexColor("#64748b"),
            fontName="Helvetica-Oblique",
        )

        elements = []
        is_synthetic = bool(row.get("is_synthetic", 0))
        score = float(row.get("safety_score") or 0)
        risk_class = str(row.get("risk_classification") or "insufficient_data")

        # ── COVER PAGE ────────────────────────────────────────────────
        banner = Table(
            [
                [Paragraph("RIDERGUARD", cover_title)],
                [Paragraph("Smart Two-Wheeler Rider Safety &amp; Behavior Analytics Report", cover_sub)],
            ],
            colWidths=[17.6 * cm],
        )
        banner.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#0f172a")),
            ("LEFTPADDING", (0, 0), (-1, -1), 16),
            ("RIGHTPADDING", (0, 0), (-1, -1), 16),
            ("TOPPADDING", (0, 0), (0, 0), 22),
            ("BOTTOMPADDING", (0, 0), (0, 0), 4),
            ("TOPPADDING", (0, 1), (0, 1), 2),
            ("BOTTOMPADDING", (0, 1), (0, 1), 22),
        ]))
        elements.append(banner)
        elements.append(Spacer(1, 8 * mm))

        if is_synthetic:
            syn_box = Table(
                [[Paragraph(
                    "<b>SYNTHETIC DEMONSTRATION DATA:</b> This report was generated from simulated telemetry. "
                    "Results illustrate analytical capabilities and do not represent real-world riding outcomes.",
                    ParagraphStyle("Syn", parent=body_style, textColor=colors.HexColor("#92400e"), fontSize=8.5),
                )]],
                colWidths=[17.6 * cm],
            )
            syn_box.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fef3c7")),
                ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#f59e0b")),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]))
            elements.append(syn_box)
            elements.append(Spacer(1, 6 * mm))

        # Cover KPI strip
        kpi_data = [[
            Paragraph(f"<font size=8 color='#64748b'>SAFETY SCORE</font><br/><font size=18><b>{score:.1f}</b></font><font size=9> / 100</font>", body_style),
            Paragraph(f"<font size=8 color='#64748b'>RISK TIER</font><br/><font size=11><b>{risk_class.replace('_', ' ').upper()}</b></font>", body_style),
            Paragraph(f"<font size=8 color='#64748b'>DETECTED EVENTS</font><br/><font size=16><b>{len(event_rows)}</b></font>", body_style),
            Paragraph(f"<font size=8 color='#64748b'>ROUTE DISTANCE</font><br/><font size=14><b>{distance_km:.2f} km</b></font>", body_style),
        ]]
        kpi_table = Table(kpi_data, colWidths=[4.4 * cm] * 4)
        kpi_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 10),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ]))
        elements.append(kpi_table)
        elements.append(Spacer(1, 8 * mm))

        # Report Metadata
        elements.append(Paragraph("Report Metadata", heading_style))
        info_data = [
            ["Report ID", analysis_id],
            ["Dataset Filename", row["filename"]],
            ["Analysis Timestamp (UTC)", str(row.get("created_at", ""))[:19].replace("T", " ")],
            ["Samples Processed", f"{int(row.get('row_count') or 0):,}"],
            ["Analysis Method", f"{row.get('analysis_method', 'rule_based')} (Pipeline v{config.get('version', '0.2.0')})"],
            ["Data Source Type", "Synthetic Demonstration" if is_synthetic else "User Uploaded Telemetry"],
            ["Trip Duration", f"{duration_s / 60:.1f} min ({duration_s:.0f} s)" if duration_s > 0 else "Unavailable"],
            ["Crash-Like Events", str(int(row.get("crash_event_count") or 0))],
        ]
        info_table = Table(info_data, colWidths=[5.2 * cm, 12.4 * cm])
        info_table.setStyle(TableStyle([
            ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor("#1e293b")),
            ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#e2e8f0")),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        elements.append(info_table)
        elements.append(Spacer(1, 8 * mm))

        elements.append(Paragraph("Executive Safety Verdict", heading_style))
        elements.append(Paragraph(f"<b>{row.get('verdict', 'N/A')}</b>", body_style))
        if row.get("verdict_explanation"):
            elements.append(Paragraph(row["verdict_explanation"], body_style))

        elements.append(Spacer(1, 16 * mm))
        elements.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#cbd5e1")))
        elements.append(Paragraph(
            "ANALYTICAL ESTIMATE DISCLAIMER: All scores, risk tiers, event detections, and risk zones in this report "
            "are analytical estimates generated by a research prototype. They are NOT guaranteed accident predictions "
            "and must not replace certified safety equipment, professional road safety audits, or emergency services.",
            small_style,
        ))

        # ── PAGE 2: VISUALIZATIONS & BREAKDOWN ────────────────────────
        elements.append(PageBreak())
        elements.append(Paragraph("Safety Score Visualization", heading_style))
        score_img_buf = _make_score_chart(score, risk_class)
        elements.append(RLImage(score_img_buf, width=17.4 * cm, height=3.6 * cm))
        elements.append(Spacer(1, 3 * mm))

        subscore_buf = _make_subscore_chart(breakdown_rows)
        if subscore_buf:
            elements.append(RLImage(subscore_buf, width=17.4 * cm, height=6.4 * cm))
            elements.append(Spacer(1, 3 * mm))

        # Score breakdown table
        if breakdown_rows:
            bd_data = [["Category", "Score", "Weight", "Weighted", "Available"]]
            for br in breakdown_rows:
                bd_data.append([
                    br["category"],
                    f"{br['score']:.1f}",
                    f"{br['weight']:.3f}",
                    f"{br['weighted_score']:.2f}",
                    "Yes" if br["available"] else "No",
                ])
            bd_table = Table(bd_data, colWidths=[6.2 * cm, 2.8 * cm, 2.8 * cm, 2.8 * cm, 3.0 * cm], repeatRows=1)
            bd_table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
            ]))
            elements.append(bd_table)

        # Event distribution chart
        ev_chart_buf = _make_event_dist_chart(event_rows)
        if ev_chart_buf:
            elements.append(Spacer(1, 4 * mm))
            elements.append(RLImage(ev_chart_buf, width=17.4 * cm, height=6.8 * cm))

        # ── GPS ROUTE & RISK-ZONE SUMMARY ─────────────────────────────
        elements.append(Paragraph("GPS Route &amp; Risk-Zone Summary", heading_style))
        if gps_points:
            avg_spd = f"{float(np.mean(speeds)):.1f} km/h" if speeds else "N/A"
            max_spd = f"{float(np.max(speeds)):.1f} km/h" if speeds else "N/A"
            route_data = [
                ["Valid GPS Fixes", f"{len(gps_points):,}", "Total Route Distance", f"{distance_km:.2f} km"],
                ["Trip Duration", f"{duration_s / 60:.1f} min" if duration_s > 0 else "N/A", "GPS-Tagged Events", str(len(tagged_events))],
                ["Average Speed", avg_spd, "Maximum Speed", max_spd],
            ]
            rt = Table(route_data, colWidths=[4.2 * cm, 4.6 * cm, 4.2 * cm, 4.6 * cm])
            rt.setStyle(TableStyle([
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]))
            elements.append(rt)
        else:
            elements.append(Paragraph("No valid GPS coordinates were available in this dataset.", body_style))

        elements.append(Spacer(1, 3 * mm))
        zones = risk_zone_data.get("zones", [])
        if zones:
            elements.append(Paragraph(
                f"DBSCAN identified <b>{len(zones)}</b> risk cluster(s) across {risk_zone_data['total_gps_events']} GPS-tagged event(s):",
                body_style,
            ))
            z_data = [["Zone", "Center (Lat, Lon)", "Radius (m)", "Events", "Risk Level", "Intensity"]]
            for z in zones:
                z_data.append([
                    z["zone_id"],
                    f"{z['center_lat']:.5f}, {z['center_lon']:.5f}",
                    f"{z['radius_meters']:.0f}",
                    str(z["event_count"]),
                    z["risk_level"].upper(),
                    f"{z['risk_intensity']:.1f}",
                ])
            z_table = Table(z_data, colWidths=[2.0 * cm, 5.2 * cm, 2.4 * cm, 2.0 * cm, 3.0 * cm, 3.0 * cm], repeatRows=1)
            z_table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0e7490")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7.8),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f0f9ff")]),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
            ]))
            elements.append(z_table)
        else:
            elements.append(Paragraph(risk_zone_data.get("message", "No risk zones identified."), small_style))

        # ── OPTIONAL TRIP COMPARISON SECTION ──────────────────────────
        if comparison_data and comparison_data.get("trips"):
            elements.append(Paragraph("Trip Comparison Summary", heading_style))
            comp_trips = comparison_data["trips"]
            c_header = ["Trip", "Score", "Risk Tier", "Events", "Dist (km)", "Events/km", "Max Speed"]
            c_rows = [c_header]
            for ct in comp_trips:
                c_rows.append([
                    ct["filename"][:26],
                    f"{ct['safety_score']:.1f}",
                    ct["risk_classification"].replace("_", " ").title(),
                    str(ct["total_events"]),
                    f"{ct['distance_km']:.2f}",
                    f"{ct['events_per_km']:.2f}" if ct["events_per_km"] is not None else "N/A",
                    f"{ct['speed_max_kmh']:.1f} km/h" if ct["speed_max_kmh"] is not None else "N/A",
                ])
            ct_table = Table(c_rows, colWidths=[4.8 * cm, 1.8 * cm, 2.8 * cm, 1.8 * cm, 2.0 * cm, 2.1 * cm, 2.3 * cm], repeatRows=1)
            ct_table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334155")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
            ]))
            elements.append(ct_table)

        # ── COMPLETE PAGINATED EVENT LOG ──────────────────────────────
        elements.append(PageBreak())
        elements.append(Paragraph(f"Complete Detected Events Log ({len(event_rows)} Events)", heading_style))
        if event_rows:
            ev_data = [["#", "Category", "Severity", "Row", "Mag.", "GPS (Lat, Lon)", "Description"]]
            for i, ev in enumerate(event_rows, 1):
                sd = _safe_json(ev.get("supporting_data"), {})
                gps_txt = (
                    f"{sd['gps_lat']:.4f}, {sd['gps_lon']:.4f}"
                    if sd.get("gps_lat") is not None and sd.get("gps_lon") is not None
                    else "—"
                )
                desc = (ev.get("description") or "").replace("\n", " ")
                if len(desc) > 95:
                    desc = desc[:92] + "..."
                ev_data.append([
                    str(i),
                    ev["category"].replace("_", " ").title(),
                    ev["severity"].upper(),
                    str(ev.get("row_index", "")),
                    f"{ev['magnitude']:.2f}" if ev.get("magnitude") is not None else "—",
                    gps_txt,
                    Paragraph(desc, ParagraphStyle("EvDesc", parent=body_style, fontSize=6.8, leading=8.5, spaceAfter=0)),
                ])
            ev_table = Table(
                ev_data,
                colWidths=[0.8 * cm, 2.7 * cm, 1.7 * cm, 1.2 * cm, 1.2 * cm, 2.8 * cm, 7.2 * cm],
                repeatRows=1,
            )
            ev_table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7.0),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#cbd5e1")),
                ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
            ]))
            elements.append(ev_table)
        else:
            elements.append(Paragraph("No safety anomaly events were detected in this trip.", body_style))

        # ── EMERGENCY DISPATCH LOG (if any) ───────────────────────────
        if em_rows:
            elements.append(Paragraph("Simulated Emergency Dispatch Log", heading_style))
            em_data = [["Timestamp (UTC)", "Severity", "GPS Fix", "Contact", "Status"]]
            for er in em_rows:
                gps_fix = f"{er['gps_lat']:.5f}, {er['gps_lon']:.5f}" if er.get("gps_lat") is not None else "Unavailable"
                em_data.append([
                    str(er.get("created_at", ""))[:19].replace("T", " "),
                    str(er.get("severity") or "—").upper(),
                    gps_fix,
                    f"{er.get('contact_name', '')} ({er.get('contact_phone', '')})",
                    str(er.get("status", "simulated")).upper(),
                ])
            em_table = Table(em_data, colWidths=[3.5 * cm, 2.0 * cm, 3.6 * cm, 6.2 * cm, 2.3 * cm], repeatRows=1)
            em_table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#991b1b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7.2),
                ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#fecaca")),
            ]))
            elements.append(em_table)

        # ── PHASE 3: HYBRID AI/ML INTELLIGENCE SUMMARY ────────────────
        if ml_data:
            elements.append(PageBreak())
            elements.append(Paragraph("Hybrid AI/ML Intelligence &amp; Explainability Report", heading_style))
            ms = ml_data.get("model_status", {})
            hy = ml_data.get("hybrid_assessment", {})
            br = ml_data.get("behavior_report", {})

            ml_meta_rows = [
                ["Model Version", str(ms.get("model_version") or "N/A"), "Active Method", str(ms.get("active_method", "rule_based"))],
                ["Training Dataset", str(ms.get("dataset_type", "unavailable")), "Experimental", "Yes (Synthetic)" if ms.get("experimental") else "No"],
                ["Overall Behavior", str(br.get("overall_behavior", "N/A")), "Hybrid Assessment", str(hy.get("assessment_label", "N/A"))],
                ["Normal Riding %", f"{br.get('normal_riding_pct', 0):.1f}%", "Aggressive Riding %", f"{br.get('aggressive_riding_pct', 0):.1f}%"],
                ["Avg ML Confidence", f"{ml_data['avg_ml_confidence'] * 100:.1f}%" if ml_data.get("avg_ml_confidence") is not None else "N/A", "Anomaly Windows", str(ml_data.get("anomaly_count", 0))],
            ]
            mt = Table(ml_meta_rows, colWidths=[3.8 * cm, 5.0 * cm, 3.8 * cm, 5.0 * cm])
            mt.setStyle(TableStyle([
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f0f9ff")),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#bae6fd")),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]))
            elements.append(mt)
            elements.append(Spacer(1, 3 * mm))

            # Hybrid assessment reasons
            if hy.get("reasons"):
                elements.append(Paragraph("<b>Hybrid Accident Assessment Evidence:</b>", body_style))
                for reason in hy["reasons"]:
                    elements.append(Paragraph(f"• {reason}", body_style))

            # Risk contributing factors
            if br.get("contributing_factors"):
                elements.append(Spacer(1, 2 * mm))
                elements.append(Paragraph("<b>Primary Safety-Score Contributing Factors:</b>", body_style))
                cf_rows = [["Category", "Sub-Score", "Weight", "Risk Impact"]]
                for cf in br["contributing_factors"]:
                    cf_rows.append([cf["category"], f"{cf['score']:.1f}", f"{cf['weight']:.3f}", cf["impact"].upper()])
                cf_tbl = Table(cf_rows, colWidths=[6.6 * cm, 3.2 * cm, 3.2 * cm, 4.6 * cm])
                cf_tbl.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0e7490")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.8),
                    ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
                ]))
                elements.append(cf_tbl)

            # Event-driven recommendations
            if br.get("recommendations"):
                elements.append(Spacer(1, 3 * mm))
                elements.append(Paragraph("<b>Recommendations for Safer Riding:</b>", body_style))
                for rec in br["recommendations"]:
                    elements.append(Paragraph(f"• {rec}", body_style))

            # Explainable AI note & confidence disclaimer
            elements.append(Spacer(1, 2 * mm))
            elements.append(Paragraph(
                "Note: ML classification confidence reflects classifier certainty on experimental features and is NOT "
                "the probability of an actual accident. Isolation Forest anomalies are flagged as unusual sensor patterns, "
                "not automatically crashes. Rule-based safety evidence is never overridden by ML predictions.",
                small_style,
            ))

        # ── PHASE 6: RIDER INTELLIGENCE APPENDIX (optional) ───────────
        if include_intelligence:
            elements.append(PageBreak())
            elements.append(Paragraph("Rider Intelligence &amp; Safety Appendix (Phase 6)", heading_style))

            # Rider & Vehicle profile info
            rider_info = None
            vehicle_info = None
            if row.get("rider_id"):
                rc = await db.execute("SELECT display_name, age_range, experience_category FROM rider_profiles WHERE id = ?", (row["rider_id"],))
                rr = await rc.fetchone()
                rider_info = dict(rr) if rr else None
            if row.get("vehicle_id"):
                vc = await db.execute("SELECT name, manufacturer, model, vehicle_type, registration_id FROM vehicle_profiles WHERE id = ?", (row["vehicle_id"],))
                vr = await vc.fetchone()
                vehicle_info = dict(vr) if vr else None

            prof_rows = [
                [
                    "Rider Profile",
                    f"{rider_info['display_name']} ({rider_info.get('experience_category') or 'N/A'})" if rider_info else "Not assigned",
                ],
                [
                    "Vehicle Profile",
                    (
                        f"{vehicle_info['name']} — {vehicle_info.get('manufacturer') or ''} {vehicle_info.get('model') or ''}".strip(" —")
                        if vehicle_info
                        else "Not assigned"
                    ),
                ],
            ]
            pt_tbl = Table(prof_rows, colWidths=[4.2 * cm, 13.4 * cm])
            pt_tbl.setStyle(TableStyle([
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
            ]))
            elements.append(pt_tbl)
            elements.append(Spacer(1, 3 * mm))

            # Safety score history summary
            hc = await db.execute("SELECT id, safety_score, risk_classification, event_count, created_at FROM analyses ORDER BY created_at ASC")
            all_a = [dict(r) for r in await hc.fetchall()]
            sh = compute_safety_history(all_a, period="daily")
            elements.append(Paragraph("<b>Rider Safety Score History Summary:</b>", body_style))
            if sh["total_trips"] > 0:
                elements.append(Paragraph(
                    f"Trips analyzed: {sh['total_trips']} | Avg score: {sh['average_score']} | "
                    f"High/Low: {sh['highest_score']} / {sh['lowest_score']} | Trend: {sh['trend'].title()}"
                    + (f" ({sh['improvement_pct']:+.1f}%)" if sh.get("improvement_pct") is not None else ""),
                    body_style,
                ))
            else:
                elements.append(Paragraph("No historical safety score data available.", small_style))

            # AI & Rule Recommendations
            rc_cur = await db.execute("SELECT title, priority, source_type, status, evidence FROM recommendations ORDER BY CASE priority WHEN 'critical' THEN 4 WHEN 'high' THEN 3 WHEN 'medium' THEN 2 ELSE 1 END DESC LIMIT 6")
            rec_rows = [dict(r) for r in await rc_cur.fetchall()]
            elements.append(Paragraph("<b>AI &amp; Rule-Based Riding Recommendations:</b>", body_style))
            if rec_rows:
                rr_data = [["Priority", "Source", "Status", "Recommendation & Evidence"]]
                for rr in rec_rows:
                    rr_data.append([
                        rr["priority"].upper(),
                        "ML" if rr["source_type"] == "ml_insight" else "Rule",
                        rr["status"].replace("_", " ").title(),
                        Paragraph(f"<b>{rr['title']}</b> — {rr.get('evidence') or ''}", ParagraphStyle("RecP", parent=body_style, fontSize=7, leading=9, spaceAfter=0)),
                    ])
                rr_tbl = Table(rr_data, colWidths=[1.8 * cm, 1.4 * cm, 2.2 * cm, 12.2 * cm], repeatRows=1)
                rr_tbl.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.2),
                    ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#cbd5e1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]))
                elements.append(rr_tbl)
            else:
                elements.append(Paragraph("No recommendations stored yet.", small_style))

            # Accident detection evidence timeline
            acc_obj = _safe_json(row.get("accident_detection_json"), {"detected": any(e["category"] == "possible_crash" for e in event_rows)})
            tl = build_accident_timeline(row, event_rows, acc_obj, ml_data, time_series, gps_points)
            elements.append(Spacer(1, 2.5 * mm))
            elements.append(Paragraph(
                f"<b>Accident Detection Timeline ({tl['evidence_status'].replace('_', ' ').title()}):</b>",
                body_style,
            ))
            for stp in tl["timeline"][:12]:
                tag = "OBSERVED" if stp.get("confirmed_observation") else "SUSPECTED/EST"
                ts_lbl = str(stp.get("timestamp") or "")[:19].replace("T", " ") or "N/A"
                elements.append(Paragraph(f"• [{tag}] <b>{stp['title']}</b> ({ts_lbl}): {stp['details'][:140]}", body_style))
            if tl["unavailable_evidence"]:
                elements.append(Paragraph("Unavailable evidence: " + "; ".join(tl["unavailable_evidence"]), small_style))

            # Geofence events for this trip
            ge_cur = await db.execute(
                """SELECT g.name, ge.event_type, ge.gps_source, ge.distance_meters, ge.timestamp
                   FROM geofence_events ge JOIN geofences g ON g.id = ge.geofence_id
                   WHERE ge.analysis_id = ? ORDER BY ge.created_at DESC LIMIT 15""",
                (analysis_id,),
            )
            ge_rows = [dict(r) for r in await ge_cur.fetchall()]
            elements.append(Spacer(1, 2 * mm))
            elements.append(Paragraph("<b>Geofence Entry/Exit Events:</b>", body_style))
            if ge_rows:
                for ge in ge_rows:
                    elements.append(Paragraph(
                        f"• {ge['name']}: <b>{ge['event_type'].upper()}</b> ({ge['gps_source'].upper()} GPS, {ge['distance_meters']} m) @ {str(ge.get('timestamp') or 'N/A')[:19]}",
                        body_style,
                    ))
            else:
                elements.append(Paragraph("No geofence events recorded for this trip.", small_style))

            # Vehicle health indicators
            vh_cur = await db.execute("SELECT title, severity, status, evidence FROM vehicle_health_indicators ORDER BY updated_at DESC LIMIT 6")
            vh_rows = [dict(r) for r in await vh_cur.fetchall()]
            elements.append(Spacer(1, 2 * mm))
            elements.append(Paragraph("<b>Preliminary Vehicle Health Indicators:</b>", body_style))
            if vh_rows:
                for vh in vh_rows:
                    elements.append(Paragraph(
                        f"• [{vh['severity'].upper()} / {vh['status'].upper()}] <b>{vh['title']}</b>: {vh.get('evidence') or ''}",
                        body_style,
                    ))
            else:
                elements.append(Paragraph("No preliminary maintenance indicators flagged.", small_style))
            elements.append(Paragraph(
                "Disclaimer: Maintenance indicators are preliminary sensor-based estimates, not certified diagnostics.",
                small_style,
            ))

        # ── METHODOLOGY, SIGNAL PROCESSING & LIMITATIONS ──────────────
        elements.append(Paragraph("Methodology &amp; Signal Processing", heading_style))
        elements.append(Paragraph(
            "Safety scoring applies a weighted category deduction formula: "
            "Score = 100 − Σ(category_deduction × weight × 100), dynamically re-normalized across available sensor modalities. "
            "Event detection uses configurable rule-based thresholds with episode clustering. "
            "GPS risk zones are clustered using Haversine-metric DBSCAN (scikit-learn) strictly on real GPS-tagged events.",
            body_style,
        ))
        if sp_meta:
            grav_txt = "Applied (EMA low-pass/high-pass)" if sp_meta.get("gravity_removed") else "Not applied"
            orient_txt = sp_meta.get("orientation_note") or ("Estimated" if sp_meta.get("orientation_estimated") else "Unavailable")
            resamp_txt = (
                f"Applied ({sp_meta.get('target_hz')} Hz target, {sp_meta.get('resampled_sample_count')} diagnostic points)"
                if sp_meta.get("resampling_applied")
                else "Not applied"
            )
            elements.append(Paragraph(
                f"• <b>Gravity Removal:</b> {grav_txt} (raw readings preserved untouched)<br/>"
                f"• <b>Orientation Estimation:</b> {orient_txt}<br/>"
                f"• <b>Uniform Resampling Diagnostics:</b> {resamp_txt}",
                body_style,
            ))

        elements.append(Paragraph("Limitations &amp; Analytical Disclaimer", heading_style))
        lim_list = limitations or [
            "Software research prototype not connected to physical IoT sensors or emergency services.",
            "Rule-based thresholds are initial estimates not calibrated on real-world crash datasets.",
            "Raw accelerometer magnitude includes gravitational acceleration (~1g at rest).",
        ]
        for lim in lim_list:
            elements.append(Paragraph(f"• {lim}", body_style))

        elements.append(Spacer(1, 6 * mm))
        elements.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#cbd5e1")))
        elements.append(Paragraph(
            "DISCLAIMER: All findings in this document are analytical estimates, not guaranteed accident predictions. "
            "Automated detection may produce false positives and false negatives. "
            f"Generated by RIDERGUARD v0.2.0 — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            small_style,
        ))

        doc.build(elements)
        buffer.seek(0)

        filename = f"riderguard_report_{analysis_id[:8]}.pdf"
        return StreamingResponse(
            buffer,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )
    finally:
        await db.close()
