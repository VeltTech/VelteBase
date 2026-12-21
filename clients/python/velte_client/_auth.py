"""Signing people in, through the project's Auth service."""

import time

from ._http import Record, VelteError, record


class AuthResponse:
    """What signing up or in answered: the ``user``, and the ``session``
    when the user is signed in (a new user who must first confirm their
    email has none yet)."""

    def __init__(self, user, session):
        self.user = user
        self.session = session

    def __repr__(self):
        return "AuthResponse(user=%r, session=%s)" % (
            (self.user or {}).get("email"),
            "yes" if self.session else "none",
        )


def given(credentials, more):
    """Accept either one dict or keyword arguments."""
    found = dict(credentials or {})
    found.update(more)
    return found


class Admin:
    """Managing users. Needs the secret key, so only for code that runs on
    a server you control."""

    def __init__(self, http):
        self._http = http

    def list_users(self, page=1, per_page=50):
        told = self._http.json(
            "GET", "/auth/v1/admin/users", query={"page": page, "per_page": per_page}
        )
        return record((told or {}).get("users", []))

    def get_user_by_id(self, user_id):
        return record(self._http.json("GET", "/auth/v1/admin/users/" + user_id))

    def create_user(self, attributes=None, **more):
        """Create a user. ``email_confirm=True`` skips the confirmation
        email."""
        return record(self._http.json("POST", "/auth/v1/admin/users", body=given(attributes, more)))

    def update_user_by_id(self, user_id, attributes=None, **more):
        return record(
            self._http.json("PUT", "/auth/v1/admin/users/" + user_id, body=given(attributes, more))
        )

    def delete_user(self, user_id):
        self._http.json("DELETE", "/auth/v1/admin/users/" + user_id)


class Auth:
    """Sign-up, sign-in and the signed-in user. After signing in, every
    other request this client makes is made as that user."""

    def __init__(self, http):
        self._http = http
        self._session = None
        self.admin = Admin(http)

    def _keep(self, told):
        told = told or {}
        if told.get("access_token"):
            session = record(told)
            if "expires_at" not in session and session.get("expires_in"):
                session["expires_at"] = int(time.time()) + int(session["expires_in"])
            self._session = session
            self._http.token = session["access_token"]
            return AuthResponse(session.get("user"), session)
        # Signed up and waiting to confirm: the answer is the user alone.
        return AuthResponse(record(told.get("user") or told) if told else None, None)

    def sign_up(self, credentials=None, **more):
        """Create an account with ``email`` and ``password``. ``data`` is
        saved with the user as their own details."""
        asked = given(credentials, more)
        options = asked.pop("options", None) or {}
        if "data" not in asked and options.get("data") is not None:
            asked["data"] = options["data"]
        return self._keep(self._http.json("POST", "/auth/v1/signup", body=asked))

    def sign_in_with_password(self, credentials=None, **more):
        """Sign in with ``email`` and ``password``."""
        asked = given(credentials, more)
        return self._keep(
            self._http.json(
                "POST", "/auth/v1/token", query={"grant_type": "password"}, body=asked
            )
        )

    def refresh_session(self):
        """Trade the session for a fresh one before it runs out."""
        if not self._session:
            raise VelteError("Nobody is signed in.")
        self._http.token = None
        return self._keep(
            self._http.json(
                "POST",
                "/auth/v1/token",
                query={"grant_type": "refresh_token"},
                body={"refresh_token": self._session["refresh_token"]},
            )
        )

    def get_session(self):
        """The current session, refreshed when it is about to run out, or
        None when nobody is signed in."""
        if self._session and self._session.get("expires_at", 0) - time.time() < 30:
            self.refresh_session()
        return self._session

    def set_session(self, access_token, refresh_token):
        """Continue a session that was saved elsewhere."""
        self._http.token = access_token
        self._session = Record(access_token=access_token, refresh_token=refresh_token)
        self._session["user"] = self.get_user()
        return AuthResponse(self._session["user"], self._session)

    def get_user(self, jwt=None):
        """The signed-in user as the project sees them now, or None when
        nobody is signed in. Pass ``jwt`` to check someone else's token."""
        if not jwt and not self._http.token:
            return None
        headers = {"Authorization": "Bearer " + jwt} if jwt else None
        return record(self._http.json("GET", "/auth/v1/user", headers=headers))

    def update_user(self, attributes=None, **more):
        """Change the signed-in user's email, password or ``data``."""
        if not self._http.token:
            raise VelteError("Nobody is signed in.")
        user = record(self._http.json("PUT", "/auth/v1/user", body=given(attributes, more)))
        if self._session is not None:
            self._session["user"] = user
        return user

    def reset_password_for_email(self, email):
        """Email this person a link to set a new password."""
        self._http.json("POST", "/auth/v1/recover", body={"email": email})

    def sign_out(self):
        """End the session, here and on the project."""
        try:
            if self._http.token:
                self._http.json("POST", "/auth/v1/logout")
        finally:
            self._session = None
            self._http.token = None
