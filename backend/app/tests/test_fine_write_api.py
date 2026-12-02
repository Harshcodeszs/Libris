"""Offline safety boundaries for manual fine issuance and settlement."""

import pytest

from app.api.deps import current_principal
from app.main import app
from app.tests.test_borrow_write_api import ORIGIN, client, principal


OPERATIONS = [
    ("/fines", {"student_id": 192021, "reason": "Damaged", "amount": "5.00"}),
    ("/fines/1/pay", None),
    ("/fines/1/waive", None),
]


@pytest.mark.parametrize(("path", "payload"), OPERATIONS)
def test_fine_write_requires_login(client, path, payload):
    assert client.post(path, json=payload, headers=ORIGIN).status_code == 401


@pytest.mark.parametrize(("path", "payload"), OPERATIONS)
def test_student_cannot_issue_or_settle_fines(client, path, payload):
    app.dependency_overrides[current_principal] = lambda: principal("Student")
    assert client.post(path, json=payload, headers=ORIGIN).status_code == 403


@pytest.mark.parametrize(("path", "payload"), OPERATIONS)
def test_incomplete_staff_session_cannot_write(client, path, payload):
    app.dependency_overrides[current_principal] = lambda: principal(
        "Librarian", scope="mfa_pending"
    )
    assert client.post(path, json=payload, headers=ORIGIN).status_code == 403


@pytest.mark.parametrize(("path", "payload"), OPERATIONS)
def test_fine_write_needs_origin_and_csrf(client, path, payload):
    app.dependency_overrides[current_principal] = lambda: principal("Librarian")
    assert client.post(path, json=payload).status_code == 403
    assert client.post(path, json=payload, headers=ORIGIN).status_code == 403
    client.cookies.set("lblms_csrf", "expected")
    assert client.post(path, json=payload, headers={
        **ORIGIN, "x-csrf-token": "wrong",
    }).status_code == 403


@pytest.mark.parametrize(("path", "payload"), [
    ("/fines", {"student_id": 192021, "reason": "Overdue", "amount": "5.00"}),
    ("/fines", {"student_id": 192021, "reason": "Lost", "amount": "0"}),
    ("/fines", {"student_id": 192021, "reason": "Damaged", "amount": "-1"}),
    ("/fines", {"student_id": 192021, "reason": "Lost", "amount": "1.005"}),
    ("/fines", {"student_id": 192021, "reason": "Lost", "amount": "100000000.00"}),
    ("/fines", {"student_id": 192021, "reason": "Lost", "amount": "NaN"}),
    ("/fines", {"student_id": 192021, "reason": "Lost", "amount": 1.01}),
    ("/fines", {"student_id": 192021, "reason": "Lost", "amount": True}),
    ("/fines", {"student_id": 192021, "reason": "Lost", "amount": "1",
                "issued_date": "2026-12-02"}),
    ("/fines", {"student_id": 192021, "reason": "Damaged", "amount": "1",
                "settled_by": 1209021}),
    ("/fines", {"student_id": 0, "reason": "Lost", "amount": "1"}),
    ("/fines", {"student_id": 192021, "borrow_id": 0,
                "reason": "Lost", "amount": "1"}),
    ("/fines/1/pay", {"paid_date": "2026-12-02"}),
    ("/fines/1/waive", {"settled_by": 1209021}),
])
def test_invalid_manual_fine_payload_is_rejected(client, path, payload):
    app.dependency_overrides[current_principal] = lambda: principal("Librarian")
    client.cookies.set("lblms_csrf", "expected")
    assert client.post(path, json=payload, headers={
        **ORIGIN, "x-csrf-token": "expected",
    }).status_code == 422
