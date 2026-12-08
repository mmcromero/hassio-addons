"""Owner-only, one-time bridge from the current private panel login.

Not an HTTP endpoint. The panel adapter must additionally require HTTPS, CSRF
and normal rate limiting. Session authority is rechecked after hashing.
"""
import editorial_identity as ids
import panel_login


def provision_owner(database_path, legacy_cookie, legacy_password, new_login, new_password):
    with ids.transaction(database_path) as conn:
        if not panel_login.valid_session(conn, legacy_cookie, legacy_password):
            raise PermissionError("existing owner session required")
        if conn.execute("SELECT 1 FROM editorial_person WHERE owner=1").fetchone():
            raise PermissionError("editorial owner already provisioned")
    if new_password == legacy_password:
        raise ValueError("the new password must differ from the legacy panel password")
    verifier = ids.prepare_password(new_password)
    with ids.transaction(database_path, write=True) as conn:
        if not panel_login.valid_session(conn, legacy_cookie, legacy_password):
            raise PermissionError("existing owner session required")
        return ids.bootstrap_owner(conn, new_login, verifier)
