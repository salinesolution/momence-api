"""Momence API client.

Provides authentication, session listing, booking, and cancellation
for any Momence-powered studio.
"""

import base64
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from requests import PreparedRequest, Session

# Mobile app credentials (public — embedded in the Momence iOS/Android app)
_CLIENT_ID = "ribbon-mobile"
_CLIENT_SECRET = "JXzoTXZFMua4DOaN"
_AUTH_URL = "https://api.momence.com/auth/token"
_MOBILE_API_BASE = "https://api.momence.com/mobile/v3"
_READONLY_API_BASE = "https://readonly-api.momence.com/host-plugins/host"
_DEFAULT_TOKEN_PATH = Path.home() / ".config" / "momence" / "token.json"

_MOBILE_HEADERS = {
    "x-origin": "mobileApp",
    "x-app": "mobileApp-4.13.0-v46",
    "user-agent": "MomencePROD/1 CFNetwork/3860.400.51 Darwin/25.3.0",
    "accept": "application/json, text/plain, */*",
}


def _basic_auth_header() -> str:
    creds = base64.b64encode(f"{_CLIENT_ID}:{_CLIENT_SECRET}".encode()).decode()
    return f"Basic {creds}"


def _raw_get(url: str, headers: Optional[Dict[str, str]] = None) -> Any:
    """GET request that preserves literal brackets in URLs (e.g. sessionTypes[])."""
    req = PreparedRequest()
    req.prepare_method("GET")
    req.prepare_url(url, None)
    req.url = url  # override to keep brackets unencoded
    req.prepare_headers(headers or {})
    session = Session()
    resp = session.send(req)
    resp.raise_for_status()
    return resp.json()


class MomenceClient:
    """Client for the Momence mobile API.

    Args:
        email: Momence account email.
        password: Momence account password.
        token_path: Path to cache the access token. Defaults to
            ``~/.config/momence/token.json``.

    Example::

        from momence import MomenceClient

        client = MomenceClient("user@example.com", "password123")
        sessions = client.list_sessions(host_id=5610, start="2026-04-01", end="2026-04-07")
        client.book(session_id=131944193, host_id=5610)
    """

    def __init__(
        self,
        email: str,
        password: str,
        token_path: Optional[Path] = None,
    ):
        self.email = email
        self.password = password
        self._token_path = token_path or _DEFAULT_TOKEN_PATH
        self._token: Optional[str] = None
        self._user_info: Optional[Dict[str, Any]] = None
        self._session = Session()

    # --- Authentication ---

    def _load_cached_token(self) -> Optional[str]:
        if self._token_path.exists():
            try:
                data = json.loads(self._token_path.read_text())
                return data.get("accessToken")
            except (json.JSONDecodeError, KeyError):
                pass
        return None

    def _save_token(self, data: Dict[str, Any]) -> None:
        self._token_path.parent.mkdir(parents=True, exist_ok=True)
        self._token_path.write_text(json.dumps(data, indent=2))

    def _authenticate(self) -> str:
        resp = self._session.post(
            _AUTH_URL,
            headers={
                "authorization": _basic_auth_header(),
                "content-type": "application/x-www-form-urlencoded",
                **_MOBILE_HEADERS,
                "x-idempotence-key": str(uuid.uuid4()),
            },
            data={
                "grant_type": "password",
                "username": self.email,
                "password": self.password,
            },
        )
        resp.raise_for_status()
        data = resp.json()
        self._save_token(data)
        return data["accessToken"]

    def _get_token(self) -> str:
        if self._token:
            return self._token

        token = self._load_cached_token()
        if token:
            # Validate with a lightweight request
            test_resp = self._session.get(
                f"{_MOBILE_API_BASE}/user",
                headers={"authorization": f"Bearer {token}", **_MOBILE_HEADERS},
            )
            if test_resp.status_code == 200:
                self._token = token
                self._user_info = test_resp.json()
                return token

        self._token = self._authenticate()
        return self._token

    def _authed_headers(self, idempotent: bool = False) -> Dict[str, str]:
        token = self._get_token()
        headers = {"authorization": f"Bearer {token}", **_MOBILE_HEADERS}
        if idempotent:
            headers["x-idempotence-key"] = str(uuid.uuid4())
        return headers

    def _invalidate_token(self) -> None:
        """Clear cached token so next request re-authenticates."""
        self._token = None
        if self._token_path.exists():
            self._token_path.unlink()

    # --- User Info ---

    def get_user(self) -> Dict[str, Any]:
        """Get current user info (memberId, name, email, etc.)."""
        if self._user_info:
            return self._user_info
        resp = self._session.get(
            f"{_MOBILE_API_BASE}/user",
            headers=self._authed_headers(),
        )
        resp.raise_for_status()
        self._user_info = resp.json()
        return self._user_info

    @property
    def member_id(self) -> int:
        """The authenticated user's member ID."""
        return self.get_user()["memberId"]

    @property
    def first_name(self) -> str:
        return self.get_user()["firstName"]

    @property
    def last_name(self) -> str:
        return self.get_user()["lastName"]

    # --- Session Listing (readonly, no auth) ---

    def list_sessions(
        self,
        host_id: int,
        start: Optional[str] = None,
        end: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """List available sessions for a host (no auth required).

        Args:
            host_id: The Momence host ID for the studio.
            start: Start date as ``YYYY-MM-DD``. Defaults to today.
            end: End date as ``YYYY-MM-DD``. Defaults to 7 days from start.

        Returns:
            List of session dicts with keys like ``session_id``, ``title``,
            ``teacher``, ``starts_at``, ``capacity``, etc.
        """
        from datetime import date, timedelta

        start = start or date.today().isoformat()
        end = end or (date.today() + timedelta(days=7)).isoformat()
        from_date = f"{start}T00:00:00.000Z"

        url = (
            f"{_READONLY_API_BASE}/{host_id}/host-schedule/sessions"
            f"?sessionTypes[]=fitness"
            f"&fromDate={from_date}"
            f"&pageSize=100"
            f"&page=0"
        )

        data = _raw_get(url)
        sessions = data.get("payload", data) if isinstance(data, dict) else data

        end_dt = datetime.fromisoformat(f"{end}T23:59:59")
        result = []
        for s in sessions:
            starts_at = s.get("startsAt", "")
            if not starts_at:
                continue
            session_start = datetime.fromisoformat(starts_at.replace("Z", "+00:00"))
            if session_start.replace(tzinfo=None) > end_dt:
                continue

            result.append({
                "session_id": s.get("id"),
                "title": s.get("sessionName"),
                "teacher": s.get("teacher"),
                "starts_at": s.get("startsAt"),
                "ends_at": s.get("endsAt"),
                "duration_minutes": s.get("durationMinutes"),
                "location": s.get("location"),
                "in_person": s.get("inPerson", False),
                "capacity": s.get("capacity"),
                "tickets_sold": s.get("ticketsSold"),
                "is_cancelled": s.get("isCancelled", False),
                "price": s.get("fixedTicketPrice"),
                "booking_url": s.get("link"),
                "allow_waitlist": s.get("allowWaitlist", False),
            })

        result.sort(key=lambda x: x.get("starts_at", ""))
        return result

    def list_dates(self, host_id: int) -> Any:
        """List dates that have available sessions for a host (no auth required)."""
        url = (
            f"{_READONLY_API_BASE}/{host_id}/host-schedule/dates"
            f"?sessionTypes[]=fitness"
            f"&timeZone=America/Los_Angeles"
        )
        return _raw_get(url)

    # --- Membership Discovery ---

    def get_compatible_memberships(
        self, session_id: int
    ) -> List[Dict[str, Any]]:
        """Get memberships compatible with a session.

        Automatically discovers which of the user's purchased memberships
        can be used to book a given session.

        Args:
            session_id: The session ID to check compatibility for.

        Returns:
            List of compatible membership dicts with ``id``, ``name``, ``type``.
        """
        url = (
            f"{_MOBILE_API_BASE}/members/{self.member_id}"
            f"/bought-memberships/session-compatible"
            f"?sessionId={session_id}"
            f"&tickets=1"
            f"&buyForMemberId={self.member_id}"
            f"&isGuestOnlyBooking=false"
        )
        return _raw_get(url, self._authed_headers())

    # --- Booking ---

    def book(
        self,
        session_id: int,
        host_id: int,
        membership_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Book a session using a membership.

        Args:
            session_id: The session ID to book.
            host_id: The host (studio) ID.
            membership_id: The bought membership ID to use. If not provided,
                automatically discovers a compatible membership.

        Returns:
            API response dict with booking confirmation.

        Raises:
            ValueError: If no compatible membership is found.
            requests.HTTPError: If the booking request fails.
        """
        if membership_id is None:
            memberships = self.get_compatible_memberships(session_id)
            compatible = [
                m for m in memberships
                if not m.get("incompatibility")
            ]
            if not compatible:
                raise ValueError(
                    f"No compatible membership found for session {session_id}. "
                    f"Available memberships: {[m.get('name') for m in memberships]}"
                )
            membership_id = compatible[0]["id"]

        body = {
            "customerFields": {},
            "tickets": [
                {
                    "email": self.email,
                    "firstName": self.first_name,
                    "lastName": self.last_name,
                    "isAdditionalTicket": False,
                }
            ],
            "totalPriceInCurrency": 20,
            "loadDate": datetime.now(tz=timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%S.000Z"
            ),
            "waiverTypes": ["waiver"],
            "isWaiverAccepted": True,
            "appliedPriceRuleIds": [],
            "createRecurringBooking": False,
            "isGuestOnlyBooking": False,
            "boughtMembershipIds": [membership_id],
        }

        resp = self._session.post(
            f"{_MOBILE_API_BASE}/members/{self.member_id}"
            f"/sessions/{session_id}/membership-pay",
            headers={
                **self._authed_headers(idempotent=True),
                "content-type": "application/json",
            },
            json=body,
        )
        resp.raise_for_status()
        return resp.json()

    def cancel(self, booking_id: int) -> Dict[str, Any]:
        """Cancel a session booking.

        Args:
            booking_id: The session booking ID to cancel (from ``my_bookings``
                or the booking response).

        Returns:
            Dict with ``success`` and ``cancelled_booking_id``.
        """
        resp = self._session.delete(
            f"{_MOBILE_API_BASE}/members/{self.member_id}"
            f"/session-bookings/{booking_id}"
            f"?deleteForMemberId={self.member_id}",
            headers=self._authed_headers(idempotent=True),
        )
        resp.raise_for_status()
        return {"success": True, "cancelled_booking_id": booking_id}

    def my_bookings(self, host_id: Optional[int] = None) -> Dict[str, Any]:
        """List upcoming bookings.

        Args:
            host_id: Optional host ID to filter bookings to a specific studio.
                If not provided, returns bookings across all studios.

        Returns:
            API response dict with ``payload.events`` list.
        """
        url = (
            f"{_MOBILE_API_BASE}/members/{self.member_id}/events"
            f"?type=upcoming"
            f"&pageSize=20"
            f"&sort=ASC"
            f"&includeAppointmentWaitlist=true"
            f"&includeAppointmentRequests=true"
        )
        if host_id:
            url += f"&hostIds[]={host_id}"

        return _raw_get(url, self._authed_headers())
