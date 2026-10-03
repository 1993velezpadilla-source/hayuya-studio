from __future__ import annotations

import html
import json
from dataclasses import asdict
from pathlib import Path

from PIL import Image, ImageDraw

from threedh.models import Candidate


def candidate_diagnostics(candidate: Candidate) -> dict:
    issues: list[dict[str, str | float | int]] = []
    m = candidate.metrics
    md = candidate.metadata

    if md.get("selection_blocked_reason"):
        issues.append(
            {
                "code": "selection_blocked",
                "detail": str(md["selection_blocked_reason"]),
            }
        )
    if m.extent_ratio < 0.015:
        issues.append({"code": "near_flat", "value": round(m.extent_ratio, 6)})
    if m.degenerate_ratio > 0.02:
        issues.append(
            {"code": "degenerate_faces", "value": round(m.degenerate_ratio, 6)}
        )
    if m.faces < 1000:
        issues.append({"code": "low_face_count", "value": m.faces})

    visual = md.get("visual_score")
    if visual is not None and float(visual) < 45.0:
        issues.append({"code": "low_visual_score", "value": float(visual)})

    geom = md.get("render_geometry_score")
    if geom is not None and float(geom) < 55.0:
        issues.append({"code": "low_depth_normal_score", "value": float(geom)})

    multi = md.get("multiview_consistency_score")
    if int(md.get("visual_source_count", 1) or 1) > 1:
        if multi is None:
            issues.append({"code": "missing_multiview_score"})
        elif float(multi) < 45.0:
            issues.append({"code": "low_multiview_consistency", "value": float(multi)})

    oracle = md.get("gaussian_oracle_score")
    if oracle is not None and float(oracle) < 30.0:
        issues.append({"code": "low_gaussian_oracle_agreement", "value": float(oracle)})

    consensus = md.get("cross_engine_consensus_score")
    if consensus is not None and float(consensus) < 22.0:
        issues.append(
            {"code": "cross_engine_geometry_disagreement", "value": float(consensus)}
        )

    matches = md.get("visual_matches") or []
    worst_match = None
    if matches:
        worst_index, worst = min(
            enumerate(matches),
            key=lambda item: float(item[1].get("combined", 0.0)),
        )
        worst_match = {
            "source_index": worst_index,
            "combined": round(float(worst.get("combined", 0.0)) * 100.0, 3),
            "silhouette": round(float(worst.get("silhouette", 0.0)) * 100.0, 3),
            "color": round(float(worst.get("color", 0.0)) * 100.0, 3),
            "render_view": int(worst.get("view", 0)),
            "angle_degrees": float(worst.get("angle_degrees", 0.0)),
            "azimuth_degrees": float(
                worst.get("azimuth_degrees", worst.get("angle_degrees", 0.0))
            ),
            "elevation_degrees": float(worst.get("elevation_degrees", 0.0)),
        }
        if worst_match["combined"] < 38.0:
            issues.append(
                {
                    "code": "weakest_source_match",
                    "source_index": worst_index,
                    "value": worst_match["combined"],
                }
            )

    return {
        "backend": candidate.backend,
        "seed": candidate.seed,
        "stage": candidate.stage,
        "score": round(float(candidate.score), 3),
        "mesh_path": str(candidate.mesh_path),
        "mesh_metrics": asdict(m),
        "visual_score": visual,
        "render_geometry_score": geom,
        "multiview_consistency_score": multi,
        "gaussian_oracle_score": oracle,
        "cross_engine_consensus_score": consensus,
        "cross_engine_consensus_families": md.get(
            "cross_engine_consensus_families", {}
        ),
        "worst_source_match": worst_match,
        "issues": issues,
        "warnings": list(candidate.warnings),
    }


def create_contact_sheet(
    render_dir: Path,
    output_path: Path,
    *,
    columns: int = 6,
    thumb_size: int = 256,
) -> Path | None:
    render_dir = Path(render_dir)
    paths = sorted(render_dir.glob("view-*.png"))
    if not paths:
        return None

    view_metadata = []
    views_json = render_dir / "views.json"
    if views_json.is_file():
        try:
            payload = json.loads(views_json.read_text(encoding="utf-8"))
            view_metadata = list(payload.get("views") or [])
        except Exception:
            view_metadata = []

    rows = (len(paths) + columns - 1) // columns
    label_h = 28
    sheet = Image.new(
        "RGB",
        (columns * thumb_size, rows * (thumb_size + label_h)),
        (24, 24, 24),
    )
    draw = ImageDraw.Draw(sheet)

    for idx, path in enumerate(paths):
        image = Image.open(path).convert("RGB")
        image.thumbnail((thumb_size, thumb_size), Image.Resampling.LANCZOS)
        cell_x = (idx % columns) * thumb_size
        cell_y = (idx // columns) * (thumb_size + label_h)
        x = cell_x + (thumb_size - image.width) // 2
        y = cell_y + (thumb_size - image.height) // 2
        sheet.paste(image, (x, y))
        if idx < len(view_metadata):
            view = view_metadata[idx]
            label = (
                f"v{idx:02d} az {float(view.get('azimuth_deg', 0.0)):.0f}° "
                f"el {float(view.get('elevation_deg', 0.0)):.0f}°"
            )
        else:
            angle = 360.0 * idx / max(len(paths), 1)
            label = f"v{idx:02d} / {angle:.0f}°"
        draw.text(
            (cell_x + 6, cell_y + thumb_size + 5),
            label,
            fill=(240, 240, 240),
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output_path, quality=92)
    return output_path


def write_diagnostic_report(
    output_dir: Path,
    selected: Candidate,
    candidates: list[Candidate],
    failures: list[dict],
    *,
    source_quality: list[dict] | None = None,
) -> tuple[Path, Path, Path | None]:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    ranked = sorted(
        [candidate_diagnostics(candidate) for candidate in candidates],
        key=lambda item: float(item["score"]),
        reverse=True,
    )
    selected_diag = candidate_diagnostics(selected)
    payload = {
        "engine": "3DH",
        "version": "0.6.0",
        "source_quality": source_quality or [],
        "selected": selected_diag,
        "candidates": ranked,
        "backend_failures": failures,
    }

    json_path = output_dir / "3dh-diagnostics.json"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    contact_sheet = None
    render_dir = selected.metadata.get("render_dir")
    if render_dir:
        try:
            contact_sheet = create_contact_sheet(
                Path(render_dir),
                output_dir / "3dh-selected-turntable.jpg",
            )
        except Exception:
            contact_sheet = None

    def issue_text(item: dict) -> str:
        issues = item.get("issues") or []
        if not issues:
            return "PASS"
        return "; ".join(
            str(issue.get("code", "issue"))
            + (
                f"={issue['value']}"
                if "value" in issue
                else f": {issue['detail']}"
                if "detail" in issue
                else ""
            )
            for issue in issues
        )

    rows = []
    for index, item in enumerate(ranked, start=1):
        rows.append(
            "<tr>"
            f"<td>{index}</td>"
            f"<td>{html.escape(str(item['backend']))}</td>"
            f"<td>{item['seed']}</td>"
            f"<td>{html.escape(str(item['stage']))}</td>"
            f"<td>{float(item['score']):.2f}</td>"
            f"<td>{html.escape(issue_text(item))}</td>"
            "</tr>"
        )

    selected_issues = issue_text(selected_diag)
    source_rows = []
    for index, item in enumerate(source_quality or []):
        warnings = "; ".join(item.get("warnings") or []) or "PASS"
        source_rows.append(
            "<tr>"
            f"<td>{index}</td>"
            f"<td>{html.escape(str(item.get('width')))}×{html.escape(str(item.get('height')))}</td>"
            f"<td>{float(item.get('score', 0.0)):.1f}</td>"
            f"<td>{html.escape(warnings)}</td>"
            "</tr>"
        )
    source_table = (
        "<div class='card'><h2>Source image QA</h2>"
        "<table><thead><tr><th>#</th><th>Resolution</th><th>QA</th><th>Warnings</th></tr></thead>"
        f"<tbody>{''.join(source_rows)}</tbody></table></div>"
        if source_rows
        else ""
    )
    sheet_html = (
        '<p><img src="3dh-selected-turntable.jpg" '
        'style="max-width:100%;height:auto;border-radius:8px" '
        'alt="Selected 3DH turntable contact sheet"></p>'
        if contact_sheet is not None
        else ""
    )
    html_path = output_dir / "3dh-report.html"
    html_path.write_text(
        f"""<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>3DH Diagnostic Report</title>
<style>
body{{font-family:system-ui,sans-serif;margin:20px;background:#111;color:#eee}}
.card{{background:#1d1d1d;padding:16px;border-radius:12px;margin-bottom:16px}}
table{{width:100%;border-collapse:collapse;font-size:14px}}
th,td{{text-align:left;padding:8px;border-bottom:1px solid #333;vertical-align:top}}
.good{{color:#8ee59b}} .bad{{color:#ff9d9d}} code{{word-break:break-all}}
</style>
</head>
<body>
<h1>3DH v0.6 Diagnostic Report</h1>
<div class="card">
<h2>Selected master candidate</h2>
<p><b>{html.escape(selected.backend)}</b> seed {selected.seed} — score {selected.score:.2f}</p>
<p class="{'good' if not selected_diag['issues'] else 'bad'}">{html.escape(selected_issues)}</p>
<p><code>{html.escape(str(selected.mesh_path))}</code></p>
{sheet_html}
</div>
{source_table}
<div class="card">
<h2>Candidate ranking</h2>
<table>
<thead><tr><th>#</th><th>Backend</th><th>Seed</th><th>Stage</th><th>Score</th><th>Diagnostics</th></tr></thead>
<tbody>{''.join(rows)}</tbody>
</table>
</div>
<div class="card">
<h2>Backend failures</h2>
<pre>{html.escape(json.dumps(failures, indent=2))}</pre>
</div>
</body>
</html>
""",
        encoding="utf-8",
    )
    return json_path, html_path, contact_sheet
