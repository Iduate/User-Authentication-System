import logging
import requests
from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)


class DeepIDVClient:
    """Client helper for deepidv identity verification (KYC) API operations."""

    def __init__(self):
        self.api_key = getattr(settings, 'DEEPIDV_API_KEY', '')
        self.base_url = getattr(settings, 'DEEPIDV_API_URL', 'https://api.deepidv.com').rstrip('/')
        self.workflow_id = getattr(settings, 'DEEPIDV_WORKFLOW_ID', '')

    def is_configured(self):
        """Check if deepidv API key is provided in settings/environment."""
        return bool(self.api_key)

    def create_verification_session(self, user, redirect_url=None):
        """
        Create a deepidv verification session for a user.

        Args:
            user: User model instance
            redirect_url: Optional URL to redirect user after completing verification

        Returns:
            dict containing session_id and verification_url, or None on error
        """
        if not self.is_configured():
            logger.warning("deepidv API key is not configured. Returning fallback KYC session response.")
            # Graceful fallback when API key is not set in dev/test environment
            return {
                "session_id": f"mock_session_{user.id}",
                "verification_url": f"https://verify.deepidv.com/mock_session_{user.id}",
            }

        endpoint = f"{self.base_url}/v1/sessions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        # Parse first and last name from user's full_name if possible
        name_parts = user.full_name.strip().split(" ", 1) if user.full_name else ["", ""]
        first_name = name_parts[0]
        last_name = name_parts[1] if len(name_parts) > 1 else ""

        payload = {
            "email": user.email,
            "first_name": first_name,
            "last_name": last_name,
            "external_id": str(user.id),
        }

        if self.workflow_id:
            payload["workflow_id"] = self.workflow_id

        if redirect_url:
            payload["redirect_url"] = redirect_url

        try:
            response = requests.post(endpoint, json=payload, headers=headers, timeout=10)
            if response.status_code in (200, 201):
                data = response.json()
                session_id = data.get("session_id") or data.get("id")
                verification_url = data.get("verification_url") or data.get("url")
                return {
                    "session_id": session_id,
                    "verification_url": verification_url,
                }
            else:
                logger.error(f"deepidv API error ({response.status_code}): {response.text}")
                return None
        except Exception as e:
            logger.error(f"Failed to create deepidv verification session: {str(e)}")
            return None

    def get_session_status(self, session_id):
        """
        Fetch session status from deepidv API.

        Args:
            session_id: The deepidv session ID

        Returns:
            dict with session details or None on error
        """
        if not self.is_configured():
            return None

        endpoint = f"{self.base_url}/v1/sessions/{session_id}"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
        }

        try:
            response = requests.get(endpoint, headers=headers, timeout=10)
            if response.status_code == 200:
                return response.json()
            else:
                logger.error(f"deepidv GET session error ({response.status_code}): {response.text}")
                return None
        except Exception as e:
            logger.error(f"Failed to fetch deepidv session status: {str(e)}")
            return None
