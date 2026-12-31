"""Recovery evidence reports (JSON and PDF)."""
from __future__ import annotations

import io

from fastapi import HTTPException
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Application, EvidenceRecord, ReadinessAssessment, RecoveryExecution, ValidationRun

SIM_BANNER = ("SIMULATION MODE - results come from the local DR digital twin and simulated AWS/Azure providers. "
              "They are not measurements of a real cloud recovery.")


def _evidence_for(db: Session, ref_type: str, ref_id: int) -> EvidenceRecord | None:
    return db.scalar(select(EvidenceRecord).where(EvidenceRecord.ref_type == ref_type, EvidenceRecord.ref_id == ref_id)
                     .order_by(EvidenceRecord.id.desc()).limit(1))


def validation_report(db: Session, run_id: int) -> dict:
    run = db.get(ValidationRun, run_id)
    if not run:
        raise HTTPException(404, f"validation run {run_id} not found")
    app = db.get(Application, run.application_id)
    ra = db.scalar(select(ReadinessAssessment).where(ReadinessAssessment.run_id == run.id))
    ev = _evidence_for(db, "validation_run", run.id)
    res = [{"check_id": r.check_id, "category": r.check_type, "name": r.name, "component": r.component, "result": r.result,
            "mandatory": r.mandatory, "scope": r.scope, "message": r.message, "recommendation": r.recommendation,
            "executed_in_this_run": r.executed, "evidence": r.evidence} for r in run.results]
    return {
        "report_type": "recovery_validation",
        "simulated": run.simulated,
        "notice": SIM_BANNER,
        "validation_id": run.id,
        "application": {"id": app.id, "name": app.name, "owner": app.owner},
        "kind": run.kind, "trigger": run.trigger,
        "timestamp": run.end_time.isoformat() + "Z" if run.end_time else None,
        "duration_ms": run.duration_ms,
        "checks_executed": run.checks_executed, "checks_total": run.checks_total,
        "recovery_points": (ev.payload.get("recovery_points") if ev else []),
        "readiness": {"score": ra.score, "status": ra.status, "approved": ra.approved, "blockers": ra.blockers, **ra.details} if ra else None,
        "failed_checks": [r for r in res if r["result"] == "fail"],
        "warnings": [r for r in res if r["result"] == "warn"],
        "passed_checks": [r for r in res if r["result"] == "pass"],
        "strategy_evaluation": run.optimization,
        "selected_strategy": run.optimization.get("selected_strategy"),
        "final_decision": run.final_decision,
        "evidence": {"evidence_id": ev.id, "record_hash": ev.record_hash, "prev_hash": ev.prev_hash} if ev else None,
    }


def execution_report(db: Session, exec_id: int) -> dict:
    ex = db.get(RecoveryExecution, exec_id)
    if not ex:
        raise HTTPException(404, f"execution {exec_id} not found")
    app = db.get(Application, ex.application_id)
    ev = _evidence_for(db, "recovery_execution", ex.id)
    return {
        "report_type": f"recovery_{ex.kind}", "simulated": ex.simulated, "notice": SIM_BANNER,
        "execution_id": ex.id, "application": {"id": app.id, "name": app.name},
        "kind": ex.kind, "status": ex.status, "strategy": ex.strategy_type, "approved_by": ex.approved_by, "reason": ex.reason,
        "predicted_rto_min": ex.predicted_rto_min, "actual_rto_min": ex.actual_rto_min,
        "predicted_rpo_min": ex.predicted_rpo_min, "actual_rpo_min": ex.actual_rpo_min,
        "timing_source": ex.timing_source, "steps": ex.steps, "details": ex.details,
        "started_at": ex.started_at.isoformat() + "Z", "finished_at": ex.finished_at.isoformat() + "Z" if ex.finished_at else None,
        "evidence": {"evidence_id": ev.id, "record_hash": ev.record_hash} if ev else None,
    }


# ---------------------------------------------------------------------------- PDF

_ss = getSampleStyleSheet()
_small = ParagraphStyle("small", parent=_ss["BodyText"], fontSize=8, leading=10)
_banner = ParagraphStyle("banner", parent=_ss["BodyText"], fontSize=8, leading=10, textColor=colors.HexColor("#7a4b00"),
                         backColor=colors.HexColor("#fff3cd"), borderPadding=4)
_COLORS = {"pass": "#1e7e34", "warn": "#b26a00", "fail": "#c82333"}


def _p(text, style=_small):
    from xml.sax.saxutils import escape
    return Paragraph(escape(str(text if text is not None else "-")), style)


def _table(rows, widths, header=True):
    t = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e9ecef") if header else colors.white),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    return t


def _doc(title: str, story_fn) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=14 * mm, bottomMargin=14 * mm,
                            title=title, author="DR-Intelligence")
    story = [Paragraph(title, _ss["Title"]), _p(SIM_BANNER, _banner), Spacer(1, 6)]
    story_fn(story)
    doc.build(story)
    return buf.getvalue()


def validation_pdf(rep: dict) -> bytes:
    def body(s):
        rd = rep["readiness"] or {}
        s.append(_table([[_p("Validation ID"), _p(rep["validation_id"]), _p("Application"), _p(rep["application"]["name"])],
                         [_p("Timestamp"), _p(rep["timestamp"]), _p("Run kind"), _p(f"{rep['kind']} ({rep['checks_executed']}/{rep['checks_total']} checks executed)")],
                         [_p("Readiness"), _p(f"{rd.get('score')} / 100 - {rd.get('status')}"), _p("Final decision"), _p(rep["final_decision"])],
                         [_p("Selected strategy"), _p(rep["selected_strategy"] or "none"), _p("Trigger"), _p(rep["trigger"])]],
                        [32 * mm, 58 * mm, 32 * mm, 60 * mm], header=False))
        s.append(Spacer(1, 6))
        s.append(Paragraph("Recovery points", _ss["Heading3"]))
        rp = [[_p("Component"), _p("Backup"), _p("Recovery point")]] + [[_p(x["component"]), _p(x["backup_id"]), _p(x["recovery_point"])]
                                                                       for x in rep["recovery_points"]]
        s.append(_table(rp, [50 * mm, 30 * mm, 102 * mm]) if len(rp) > 1 else _p("No backups recorded."))
        s.append(Paragraph("Readiness explanation", _ss["Heading3"]))
        for line in rd.get("explanation", []):
            s.append(_p("- " + line))
        if rd.get("blockers"):
            s.append(Paragraph("Recovery blockers", _ss["Heading3"]))
            s.append(_table([[_p("Check"), _p("Message")]] + [[_p(b["check_id"]), _p(b["message"])] for b in rd["blockers"]],
                            [55 * mm, 127 * mm]))
        s.append(Paragraph("Failed checks and warnings", _ss["Heading3"]))
        rows = [[_p("Result"), _p("Check"), _p("Message"), _p("Recommendation")]]
        for r in rep["failed_checks"] + rep["warnings"]:
            rows.append([Paragraph(f"<font color='{_COLORS[r['result']]}'><b>{r['result'].upper()}</b></font>"
                                   + (" (mandatory)" if r["mandatory"] and r["result"] == "fail" else ""), _small),
                         _p(r["check_id"]), _p(r["message"]), _p(r["recommendation"])])
        s.append(_table(rows, [22 * mm, 42 * mm, 66 * mm, 52 * mm]) if len(rows) > 1 else _p("None - all checks passed."))
        s.append(Paragraph("Strategy comparison", _ss["Heading3"]))
        opt = rep["strategy_evaluation"]
        rows = [[_p("Strategy"), _p("RTO (min)"), _p("RPO (min)"), _p(f"Cost ({opt['policy']['currency']})"), _p("Risk"), _p("Result")]]
        for st in opt["strategies"]:
            rows.append([_p(st["name"]), _p(st["predicted_rto_min"]), _p("unbounded" if st["rpo_unbounded"] else st["predicted_rpo_min"]),
                         _p(st["cost"]["total"]), _p(st["risk"]),
                         _p("SELECTED" if st["type"] == opt["selected_strategy"] else ("feasible" if st["feasible"] else "rejected: " + " | ".join(st["rejection_reasons"])))])
        s.append(_table(rows, [34 * mm, 18 * mm, 18 * mm, 20 * mm, 12 * mm, 80 * mm]))
        s.append(_p(f"Policy: RTO <= {opt['policy']['max_rto_min']} min, RPO <= {opt['policy']['max_rpo_min']} min, "
                    f"budget {opt['policy']['budget']} {opt['policy']['currency']}, risk <= {opt['policy']['max_risk']}. Method: {opt['method']}."))
        for line in opt["explanation"]:
            s.append(_p("- " + line))
        if rd.get("recommendations"):
            s.append(Paragraph("Recommended actions", _ss["Heading3"]))
            for i, r in enumerate(rd["recommendations"], 1):
                s.append(_p(f"{i}. {r}"))
        if rep["evidence"]:
            s.append(Spacer(1, 6))
            s.append(_p(f"Evidence record #{rep['evidence']['evidence_id']} - SHA-256 {rep['evidence']['record_hash']}"))
    return _doc(f"Recovery Validation Report - {rep['application']['name']}", body)


def execution_pdf(rep: dict) -> bytes:
    def body(s):
        s.append(_table([[_p("Execution ID"), _p(rep["execution_id"]), _p("Application"), _p(rep["application"]["name"])],
                         [_p("Type"), _p(rep["kind"]), _p("Status"), _p(rep["status"])],
                         [_p("Strategy"), _p(rep["strategy"]), _p("Approved by"), _p(rep["approved_by"])],
                         [_p("Predicted RTO"), _p(f"{rep['predicted_rto_min']} min"), _p("Actual RTO"), _p(f"{rep['actual_rto_min']} min ({rep['timing_source']})")],
                         [_p("Predicted RPO"), _p(f"{rep['predicted_rpo_min']} min"), _p("Actual RPO"), _p(f"{rep['actual_rpo_min']} min")]],
                        [32 * mm, 58 * mm, 32 * mm, 60 * mm], header=False))
        s.append(Paragraph("Steps", _ss["Heading3"]))
        rows = [[_p("#"), _p("Step"), _p("Status"), _p("Pred. min"), _p("Actual min"), _p("Detail")]]
        for st in rep["steps"]:
            rows.append([_p(st["step"]), _p(st["name"]), _p(st["status"]), _p(st.get("predicted_min")), _p(st.get("actual_min")), _p(st.get("detail"))])
        s.append(_table(rows, [8 * mm, 52 * mm, 18 * mm, 18 * mm, 18 * mm, 68 * mm]))
        if (rep.get("details") or {}).get("outcome_reason"):
            s.append(_p("Outcome: " + rep["details"]["outcome_reason"]))
        if rep["evidence"]:
            s.append(_p(f"Evidence record #{rep['evidence']['evidence_id']} - SHA-256 {rep['evidence']['record_hash']}"))
    return _doc(f"Recovery {rep['kind'].capitalize()} Report - {rep['application']['name']}", body)
