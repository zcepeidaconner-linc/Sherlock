"""Who may be a member: app.allowed_email_domains and app.membership (spec section 2).

The same two tables app.is_member() reads, so the API and the database apply
one set of rules. app_server may read both.
"""

from __future__ import annotations


def read(conn) -> tuple[frozenset[str], bool]:
    """(the allowed email domains, whether MFA is required)."""
    domains = frozenset(row[0] for row in conn.execute(
        "select domain from app.allowed_email_domains").fetchall())
    row = conn.execute("select mfa_required from app.membership").fetchone()
    return domains, bool(row[0]) if row else True
