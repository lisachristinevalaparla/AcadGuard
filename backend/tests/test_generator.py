"""Pytest suite for offline ReportLab PDF & Matplotlib/Pillow image generation."""

from fastapi.testclient import TestClient
import pytest
from fastapi import HTTPException

from app.generator import resolve_safe_artifact_path
from app.main import app


def test_pdf_image_generation_download_and_security():
    with TestClient(app) as client:
        tok_r23 = client.post(
            "/api/auth/login",
            json={"identifier": "23FE1A0542", "password": "student123"},
        ).json()["access_token"]
        tok_r26 = client.post(
            "/api/auth/login",
            json={"identifier": "26FE1A0501", "password": "student123"},
        ).json()["access_token"]

        h23 = {"Authorization": f"Bearer {tok_r23}"}
        h26 = {"Authorization": f"Bearer {tok_r26}"}

        # 1. Generate pre-filled condonation PDF
        pdf_resp = client.post(
            "/api/generate/pdf",
            json={
                "template": "condonation",
                "title": "Medical Attendance Condonation",
                "content": "Requesting condonation under CIRC_2025_04 (60% medical threshold).",
            },
            headers=h23,
        )
        assert pdf_resp.status_code == 201
        pdf_id = pdf_resp.json()["id"]

        dl_pdf = client.get(f"/api/generate/download/{pdf_id}", headers=h23)
        assert dl_pdf.status_code == 200
        assert dl_pdf.content.startswith(b"%PDF-")

        # 2. Cross-user ownership check
        assert client.get(f"/api/generate/download/{pdf_id}", headers=h26).status_code == 403

        # 3. Generate Matplotlib attendance chart
        chart_resp = client.post(
            "/api/generate/image",
            json={
                "chart_type": "attendance_chart",
                "title": "Semester Attendance Overview",
                "data": {"labels": ["DSA", "DBMS", "OS"], "values": [82, 71, 64]},
            },
            headers=h23,
        )
        assert chart_resp.status_code == 201
        dl_chart = client.get(
            f"/api/generate/download/{chart_resp.json()['id']}", headers=h23
        )
        assert dl_chart.status_code == 200
        assert dl_chart.content.startswith(b"\x89PNG")

        # 4. Generate Pillow timeline diagram
        diag_resp = client.post(
            "/api/generate/image",
            json={
                "chart_type": "revaluation_flow",
                "title": "How to Apply for Revaluation",
                "steps": [
                    "Check result portal within 7 days",
                    "Pay prescribed revaluation fee",
                    "Submit receipt to Exam Branch",
                ],
            },
            headers=h23,
        )
        assert diag_resp.status_code == 201
        dl_diag = client.get(
            f"/api/generate/download/{diag_resp.json()['id']}", headers=h23
        )
        assert dl_diag.status_code == 200
        assert dl_diag.content.startswith(b"\x89PNG")


def test_path_traversal_protection():
    with pytest.raises(HTTPException) as exc_info:
        resolve_safe_artifact_path(user_id=1, raw_path="../../etc/passwd")
    assert exc_info.value.status_code == 403
