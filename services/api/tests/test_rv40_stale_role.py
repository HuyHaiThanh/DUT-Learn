from sqlalchemy import func, select
from test_admin_crud import user_id
from test_auth import CSRF, login
from test_auth import auth_db as auth_db

from app.auth.models import AuditEvent, User


def audit_count(db, uid):
    return db.scalar(
        select(func.count()).select_from(AuditEvent).where(AuditEvent.target_id == uid)
    )


def test_role_change_from_a_stale_form_is_refused(db_client, auth_db):
    login(db_client, "admin")
    uid = user_id(auth_db)
    path = f"/api/admin/users/{uid}"
    before = audit_count(auth_db, uid)
    # The form was opened while sv1 was an admin; another admin has since demoted them.
    response = db_client.patch(
        path,
        headers=CSRF,
        json={"full_name": "Tên mới", "system_role": "user", "expected_system_role": "admin"},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "stale_role"
    auth_db.expire_all()
    user = auth_db.get(User, uid)
    assert user.system_role == "user" and user.full_name != "Tên mới"
    assert audit_count(auth_db, uid) == before

    response = db_client.patch(
        path, headers=CSRF, json={"system_role": "admin", "expected_system_role": "user"}
    )
    assert response.status_code == 200 and response.json()["system_role"] == "admin"
    assert "expected_system_role" not in response.json()
    assert audit_count(auth_db, uid) == before + 1


def test_expected_role_does_not_bypass_admin_check(db_client, auth_db):
    login(db_client, "gv1")
    response = db_client.patch(
        f"/api/admin/users/{user_id(auth_db)}",
        headers=CSRF,
        json={"system_role": "admin", "expected_system_role": "user"},
    )
    assert response.status_code == 403
    auth_db.expire_all()
    assert auth_db.get(User, user_id(auth_db)).system_role == "user"
