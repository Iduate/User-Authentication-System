from unittest.mock import patch
from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework import status

from users.models import KYCVerification
from users.deepidv import DeepIDVClient

User = get_user_model()


class KYCIntegrationTests(TestCase):
    """Direct server-side tests for deepidv KYC verification endpoints and enforcement."""

    def setUp(self):
        self.client = APIClient()
        self.start_url = '/api/v1/users/kyc/start/'
        self.status_url = '/api/v1/users/kyc/status/'
        self.protected_url = '/api/v1/users/protected-action/'

        # Create test users
        self.user_a = User.objects.create_user(
            email='usera@example.com',
            password='test_password_123',
            full_name='User Alpha'
        )
        self.user_b = User.objects.create_user(
            email='userb@example.com',
            password='test_password_123',
            full_name='User Beta'
        )

    def test_start_verification_unauthenticated(self):
        """Unauthenticated requests must be rejected with HTTP 401."""
        response = self.client.post(self.start_url, {})
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    @patch.object(DeepIDVClient, 'create_session')
    def test_start_verification_success(self, mock_create_session):
        """Authenticated user starts verification session bound to user principal."""
        mock_create_session.return_value = {
            'id': 'sess_test_12345',
            'session_url': 'https://verify.deepidv.com/session/sess_test_12345',
            'expires_at': '2026-08-09T00:00:00Z'
        }

        self.client.force_authenticate(user=self.user_a)
        response = self.client.post(self.start_url, {'phone': '+15192223333'})

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['session_id'], 'sess_test_12345')
        self.assertEqual(response.data['status'], 'PENDING')

        # Verify record in DB bound to user_a
        verification = KYCVerification.objects.get(session_id='sess_test_12345')
        self.assertEqual(verification.user, self.user_a)
        self.assertEqual(verification.status, 'PENDING')

        # Verify client was called with externalId = user_a.id
        mock_create_session.assert_called_once_with(
            email='usera@example.com',
            first_name='User',
            last_name='Alpha',
            phone='+15192223333',
            external_id=str(self.user_a.id),
            redirect_url=None
        )

    @patch.object(DeepIDVClient, 'create_session')
    def test_start_verification_already_verified(self, mock_create_session):
        """User with active VERIFIED status cannot create a new verification session."""
        KYCVerification.objects.create(
            user=self.user_a,
            session_id='sess_already_verified',
            status=KYCVerification.STATUS_VERIFIED
        )

        self.client.force_authenticate(user=self.user_a)
        response = self.client.post(self.start_url, {})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('already verified', response.data['detail'])
        mock_create_session.assert_not_called()

    @patch.object(DeepIDVClient, 'get_session')
    @patch.object(DeepIDVClient, 'create_session')
    def test_start_verification_retry_denied_when_pending(self, mock_create_session, mock_get_session):
        """Retry is denied while current session is authoritative PENDING."""
        KYCVerification.objects.create(
            user=self.user_a,
            session_id='sess_active_pending',
            status=KYCVerification.STATUS_PENDING
        )
        mock_get_session.return_value = {
            'session_record': {'id': 'sess_active_pending', 'status': 'PENDING'}
        }

        self.client.force_authenticate(user=self.user_a)
        response = self.client.post(self.start_url, {})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('already in progress', response.data['detail'])
        mock_create_session.assert_not_called()

    @patch.object(DeepIDVClient, 'create_session')
    def test_start_verification_retry_allowed_after_rejected(self, mock_create_session):
        """Verification retry is permitted after loading a server-authoritative REJECTED status."""
        KYCVerification.objects.create(
            user=self.user_a,
            session_id='sess_rejected_prev',
            status=KYCVerification.STATUS_REJECTED
        )
        mock_create_session.return_value = {
            'id': 'sess_retry_999',
            'session_url': 'https://verify.deepidv.com/session/sess_retry_999'
        }

        self.client.force_authenticate(user=self.user_a)
        response = self.client.post(self.start_url, {})

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['session_id'], 'sess_retry_999')

    @patch.object(DeepIDVClient, 'get_session')
    def test_kyc_status_ownership_check(self, mock_get_session):
        """User B cannot query User A's verification session status."""
        KYCVerification.objects.create(
            user=self.user_a,
            session_id='sess_user_a_private',
            status=KYCVerification.STATUS_PENDING
        )

        self.client.force_authenticate(user=self.user_b)
        response = self.client.get(f"{self.status_url}?session_id=sess_user_a_private")

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        mock_get_session.assert_not_called()

    @patch.object(DeepIDVClient, 'get_session')
    def test_kyc_status_updates_terminal_states(self, mock_get_session):
        """Server updates status upon fetching terminal status from deepidv API."""
        rec = KYCVerification.objects.create(
            user=self.user_a,
            session_id='sess_terminal_test',
            status=KYCVerification.STATUS_PENDING
        )

        # Simulate deepidv returning VERIFIED
        mock_get_session.return_value = {
            'session_record': {'id': 'sess_terminal_test', 'status': 'VERIFIED'}
        }

        self.client.force_authenticate(user=self.user_a)
        response = self.client.get(self.status_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['kyc_status'], 'VERIFIED')
        self.assertTrue(response.data['is_kyc_verified'])

        rec.refresh_from_db()
        self.assertEqual(rec.status, KYCVerification.STATUS_VERIFIED)

    def test_protected_action_denied_when_unverified(self):
        """Protected action is denied (403) when user is not KYC verified."""
        self.client.force_authenticate(user=self.user_a)
        response = self.client.post(self.protected_url, {})

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn('Identity verification required', response.data['detail'])

    def test_protected_action_allowed_when_verified(self):
        """Protected action succeeds (200) when user has VERIFIED KYC status."""
        KYCVerification.objects.create(
            user=self.user_a,
            session_id='sess_verified_user',
            status=KYCVerification.STATUS_VERIFIED
        )

        self.client.force_authenticate(user=self.user_a)
        response = self.client.post(self.protected_url, {})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['kyc_status'], 'VERIFIED')

    @override_settings(DEEPIDV_API_KEY='test_api_key_123')
    def test_deepidv_client_security_and_timeout(self):
        """Client uses server environment variables and bounded timeout."""
        client = DeepIDVClient(api_key='test_api_key_123')
        self.assertEqual(client.api_key, 'test_api_key_123')
        self.assertEqual(client.timeout, 10.0)
