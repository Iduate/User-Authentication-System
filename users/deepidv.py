import os
import json
import logging
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

logger = logging.getLogger(__name__)

DEFAULT_API_URL = "https://api.deepidv.com"
DEFAULT_TIMEOUT = 10.0  # Bounded timeout in seconds


class DeepIDVError(Exception):
    """Exception raised for errors in the deepidv API client."""

    def __init__(self, message, status_code=None, hints=None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.hints = hints or []


class DeepIDVClient:
    """Server-side client for deepidv identity verification API."""

    def __init__(self, api_key=None, api_url=None, timeout=DEFAULT_TIMEOUT):
        self.api_key = api_key or os.environ.get("DEEPIDV_API_KEY")
        self.api_url = (api_url or os.environ.get("DEEPIDV_API_URL") or DEFAULT_API_URL).rstrip("/")
        self.timeout = timeout

        if not self.api_key:
            logger.warning("DEEPIDV_API_KEY environment variable is not configured.")

    def _request(self, method, path, body=None, max_retries=2):
        if not self.api_key:
            raise DeepIDVError("deepidv API key is missing from server environment", status_code=401)

        url = f"{self.api_url}{path}"
        headers = {
            "x-api-key": self.api_key,
            "content-type": "application/json",
            "accept": "application/json",
        }

        data = json.dumps(body).encode("utf-8") if body else None

        for attempt in range(max_retries + 1):
            req = Request(url, data=data, headers=headers, method=method)
            try:
                with urlopen(req, timeout=self.timeout) as response:
                    res_body = response.read().decode("utf-8")
                    return json.loads(res_body) if res_body else {}
            except HTTPError as e:
                status_code = e.code
                error_content = e.read().decode("utf-8") if e.fp else ""
                try:
                    parsed = json.loads(error_content)
                except Exception:
                    parsed = {}

                err_msg = parsed.get("error") or parsed.get("message") or f"deepidv HTTP {status_code}"
                hints = parsed.get("hints", [])

                # Retry transient server errors (5xx)
                if status_code >= 500 and attempt < max_retries:
                    time.sleep(0.5 * (2 ** attempt))
                    continue

                raise DeepIDVError(err_msg, status_code=status_code, hints=hints)
            except URLError as e:
                # Retry transient network issues / timeouts
                if attempt < max_retries:
                    time.sleep(0.5 * (2 ** attempt))
                    continue
                raise DeepIDVError(f"deepidv network connection error: {e.reason}", status_code=504)
            except Exception as e:
                raise DeepIDVError(f"deepidv unexpected request failure: {str(e)}", status_code=500)

    def create_session(
        self,
        email,
        first_name,
        last_name,
        phone,
        external_id,
        workflow_id=None,
        redirect_url=None,
        expires_in_hours=24,
    ):
        """
        Create a deepidv verification session.
        Server-side call only. The key and API endpoint remain on the server.
        """
        workflow_id = workflow_id or os.environ.get("DEEPIDV_WORKFLOW_ID")

        payload = {
            "email": email,
            "firstName": first_name or "User",
            "lastName": last_name or str(external_id),
            "phone": phone,
            "externalId": str(external_id),
            "expiresInHours": expires_in_hours,
            "sendEmailInvite": False,
            "sendPhoneInvite": False,
        }

        if workflow_id:
            payload["workflowId"] = workflow_id
        if redirect_url:
            payload["redirectUrl"] = redirect_url

        return self._request("POST", "/v1/sessions", body=payload)

    def get_session(self, session_id):
        """
        Fetch a verification session status by ID.
        """
        return self._request("GET", f"/v1/sessions/{session_id}")
