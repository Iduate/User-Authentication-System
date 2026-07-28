from unittest.mock import patch, MagicMock
from django.test import TestCase
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework import status

from users.deepidv import create_deepidv_kyc_session

User = get_user_model()


class DeepIDVKYCTests(TestCase):
    """Test deepidv KYC onboarding integration."""

    def setUp(self):
        self.client = APIClient()
        self.register_url = '/api/v1/users/register/'
        self.kyc_status_url = '/api/v1/users/kyc/status/'
        self.webhook_url = '/api/v1/users/kyc/webhook/'

    @patch('users.views.create_deepidv_kyc_session')
    def test_registration_triggers_kyc_verification(self, mock_create_kyc):
        """Test user registration triggers deepidv KYC session creation."""
        mock_create_kyc.return_value = {
            'session_id': 'test_session_123',
            'verification_url': 'https://verify.deepidv.com/test_session_123',
            'status': 'pending',
            'is_mock': True,
        }

        payload = {
            'email': 'kycuser@example.com',
            'password': 'securepass123',
            'password_confirm': 'securepass123',
            'full_name': 'KYC Test User',
        }
        response = self.client.post(self.register_url, payload)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        user = User.objects.get(email='kycuser@example.com')
        self.assertEqual(user.kyc_status, User.KYCStatus.PENDING)
        self.assertEqual(user.kyc_session_id, 'test_session_123')
        self.assertEqual(user.kyc_verification_url, 'https://verify.deepidv.com/test_session_123')

        mock_create_kyc.assert_called_once_with(
            user_id=user.id,
            email='kycuser@example.com',
            full_name='KYC Test User'
        )
        self.assertIn('kyc', response.data)
        self.assertEqual(response.data['kyc']['session_id'], 'test_session_123')

    def test_kyc_status_authenticated_user(self):
        """Test authenticated user can query deepidv KYC status."""
        user = User.objects.create_user(
            email='statususer@example.com',
            password='password123',
            full_name='Status User',
            kyc_status='pending',
            kyc_session_id='session_abc',
            kyc_verification_url='https://verify.deepidv.com/session_abc'
        )
        self.client.force_authenticate(user=user)

        response = self.client.get(self.kyc_status_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['kyc_status'], 'pending')
        self.assertEqual(response.data['kyc_session_id'], 'session_abc')

    def test_deepidv_webhook_updates_status(self):
        """Test deepidv webhook callback updates user KYC status to verified."""
        user = User.objects.create_user(
            email='webhookuser@example.com',
            password='password123',
            full_name='Webhook User',
            kyc_status='pending',
            kyc_session_id='session_webhook_123'
        )

        webhook_payload = {
            'session_id': 'session_webhook_123',
            'external_id': str(user.id),
            'event': 'session.completed',
            'status': 'verified'
        }

        response = self.client.post(self.webhook_url, webhook_payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        user.refresh_from_db()
        self.assertEqual(user.kyc_status, User.KYCStatus.VERIFIED)

    @patch('urllib.request.urlopen')
    def test_create_deepidv_kyc_session_api_call(self, mock_urlopen):
        """Test direct deepidv session helper function with API key configured."""
        mock_response = MagicMock()
        mock_response.read.return_value = json_response = b'{"session_id": "session_live_99", "verification_url": "https://verify.deepidv.com/session_live_99", "status": "pending"}'
        mock_response.__enter__.return_value = mock_response
        mock_urlopen.return_value = mock_response

        with patch('users.deepidv.get_deepidv_config', return_value={
            'api_key': 'test_api_key_123',
            'workflow_id': 'flow_default',
            'base_url': 'https://api.deepidv.com'
        }):
            res = create_deepidv_kyc_session(user_id=42, email='apiuser@example.com', full_name='API User')

        self.assertEqual(res['session_id'], 'session_live_99')
        self.assertEqual(res['verification_url'], 'https://verify.deepidv.com/session_live_99')
        self.assertFalse(res['is_mock'])
