"""
RIDERGUARD Reports API
Generate downloadable PDF reports for completed analyses.
"""
import io
import json
from datetime import datetime
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm, cm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    PageBreak, HRFlowable,
)
from app.core.database import get_db

router = APIRouter()


@router.get("/{analysis_id}/pdf")
async def download_report(analysis_id: str):
    """Generate and download a PDF report for an analysis."""
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT * FROM analyses WHERE id = ?", (analysis_id,)
        )
        row = await cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Analysis not found.")

        row = dict(row)

        # Get events
        cursor = await db.execute(
            "SELECT * FROM events WHERE analysis_id = ? ORDER BY row_index",
            (analysis_id,)
        )
        event_rows = [dict(r) for r in await cursor.fetchall()]

        # Get score breakdown
        cursor = await db.execute(
            "SELECT * FROM score_breakdown WHERE analysis_id = ?",
            (analysis_id,)
        )
        breakdown_rows = [dict(r) for r in await cursor.fetchall()]

        # Generate PDF
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer, pagesize=A4,
            rightMargin=2*cm, leftMargin=2*cm,
            topMargin=2*cm, bottomMargin=2*cm,
        )

        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            'RGTitle', parent=styles['Title'],
            fontSize=22, spaceAfter=6*mm,
            textColor=colors.HexColor("#1a1a1a"),
        )
        heading_style = ParagraphStyle(
            'RGHeading', parent=styles['Heading2'],
            fontSize=14, spaceBefore=8*mm, spaceAfter=4*mm,
            textColor=colors.HexColor("#2d5016"),
        )
        body_style = ParagraphStyle(
            'RGBody', parent=styles['Normal'],
            fontSize=10, spaceAfter=3*mm,
            textColor=colors.HexColor("#333333"),
        )
        disclaimer_style = ParagraphStyle(
            'RGDisclaimer', parent=styles['Normal'],
            fontSize=8, spaceAfter=2*mm,
            textColor=colors.HexColor("#888888"),
            fontName='Helvetica-Oblique',
        )

        elements = []

        # Header
        elements.append(Paragraph("RIDERGUARD", title_style))
        elements.append(Paragraph("Rider Safety Analysis Report", styles['Heading3']))
        elements.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#2d5016")))
        elements.append(Spacer(1, 5*mm))

        # Report info
        is_synthetic = bool(row.get("is_synthetic", 0))
        if is_synthetic:
            elements.append(Paragraph(
                "⚠ This report is based on SYNTHETIC DEMONSTRATION DATA. "
                "Results do not represent real-world riding behavior.",
                disclaimer_style
            ))
            elements.append(Spacer(1, 3*mm))

        info_data = [
            ["Report ID", analysis_id[:12] + "..."],
            ["Filename", row["filename"]],
            ["Analysis Date", row["created_at"][:19]],
            ["Data Rows", str(row.get("row_count", "N/A"))],
            ["Analysis Method", row.get("analysis_method", "rule_based")],
            ["Data Type", "Synthetic Demo" if is_synthetic else "User Uploaded"],
        ]
        info_table = Table(info_data, colWidths=[4*cm, 12*cm])
        info_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('TEXTCOLOR', (0, 0), (-1, -1), colors.HexColor("#333333")),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
        ]))
        elements.append(info_table)
        elements.append(Spacer(1, 5*mm))

        # Safety Score
        elements.append(Paragraph("Safety Score", heading_style))
        score = row.get("safety_score", 0)
        risk_class = row.get("risk_classification", "N/A")
        elements.append(Paragraph(
            f"Score: <b>{score:.1f} / 100</b> — {risk_class.replace('_', ' ').title()}",
            body_style
        ))
        elements.append(Paragraph(f"Verdict: {row.get('verdict', 'N/A')}", body_style))

        # Score breakdown
        if breakdown_rows:
            elements.append(Paragraph("Score Breakdown", heading_style))
            bd_data = [["Category", "Score", "Weight", "Weighted", "Available"]]
            for br in breakdown_rows:
                bd_data.append([
                    br["category"],
                    f"{br['score']:.1f}",
                    f"{br['weight']:.3f}",
                    f"{br['weighted_score']:.2f}",
                    "Yes" if br["available"] else "No",
                ])
            bd_table = Table(bd_data, colWidths=[5*cm, 2.5*cm, 2.5*cm, 2.5*cm, 2.5*cm])
            bd_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#f0f4e8")),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 8),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#cccccc")),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
                ('TOPPADDING', (0, 0), (-1, -1), 3),
            ]))
            elements.append(bd_table)

        # Detected Events
        elements.append(Paragraph("Detected Events", heading_style))
        elements.append(Paragraph(
            f"Total events: {row.get('event_count', 0)} | "
            f"Crash-like events: {row.get('crash_event_count', 0)}",
            body_style
        ))

        if event_rows:
            ev_data = [["#", "Category", "Severity", "Row", "Magnitude"]]
            for i, ev in enumerate(event_rows[:30], 1):  # Cap at 30 for PDF
                ev_data.append([
                    str(i),
                    ev["category"].replace("_", " ").title(),
                    ev["severity"].title(),
                    str(ev.get("row_index", "")),
                    f"{ev.get('magnitude', 'N/A'):.2f}" if ev.get("magnitude") else "N/A",
                ])
            ev_table = Table(ev_data, colWidths=[1*cm, 5*cm, 3*cm, 2*cm, 3*cm])
            ev_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#f0f4e8")),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 8),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#cccccc")),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
                ('TOPPADDING', (0, 0), (-1, -1), 2),
            ]))
            elements.append(ev_table)

            if len(event_rows) > 30:
                elements.append(Paragraph(
                    f"... {len(event_rows) - 30} additional events not shown.",
                    disclaimer_style
                ))

        # Methodology
        elements.append(Paragraph("Methodology", heading_style))
        elements.append(Paragraph(
            "This analysis uses a rule-based detection method (v0.1) with configurable "
            "thresholds. The safety score is calculated using a weighted category deduction "
            "formula: Score = 100 - Σ(category_deduction × weight × 100). "
            "Acceleration magnitude is computed as √(ax² + ay² + az²) and includes "
            "gravitational acceleration (~1g at rest from MEMS sensors).",
            body_style
        ))

        # Config
        config = json.loads(row.get("config_snapshot") or "{}")
        if config:
            elements.append(Paragraph("Configuration Used", heading_style))
            det_config = config.get("detection_config", {})
            for key, val in det_config.items():
                elements.append(Paragraph(f"• {key}: {val}", body_style))

        # Limitations
        elements.append(Paragraph("Limitations", heading_style))
        elements.append(Paragraph(
            "• This is a software prototype not connected to physical sensors or emergency services.",
            body_style
        ))
        elements.append(Paragraph(
            "• Rule-based thresholds are initial estimates, not calibrated with real-world accident data.",
            body_style
        ))
        elements.append(Paragraph(
            "• Raw accelerometer magnitude includes gravitational acceleration.",
            body_style
        ))
        if is_synthetic:
            elements.append(Paragraph(
                "• Analysis was performed on synthetic data. Results have no real-world validity.",
                body_style
            ))

        # Disclaimer
        elements.append(Spacer(1, 10*mm))
        elements.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#cccccc")))
        elements.append(Paragraph(
            "DISCLAIMER: This report is generated by a research prototype. Automated detection "
            "can produce false positives and false negatives. This system must not replace "
            "emergency services, validated safety equipment, or professional safety assessment. "
            "No actual emergency service has been contacted as a result of this analysis.",
            disclaimer_style
        ))
        elements.append(Paragraph(
            f"Generated by RIDERGUARD v0.1.0 — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            disclaimer_style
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
