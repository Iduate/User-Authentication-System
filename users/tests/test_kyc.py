from django.test import TestCase
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework import status
from unittest.mock import patch

User = get_user_model()


class DeepIDVKYCTests(TestCase):
    """Tests for deepidv KYC verification integration."""

    def setUp(self):
        self.client = APIClient()
        self.register_url = '/api/v1/users/register/'
        self.kyc_session_url = '/api/v1/users/kyc/session/'
        self.kyc_webhook_url = '/api/v1/users/kyc/webhook/'

        self.user = User.objects.create_user(
            email='kycuser@example.com',
            password='Password123!',
            full_name='KYC User'
        )

    @patch('users.views.DeepIDVClient.create_verification_session')
    def test_registration_triggers_kyc_session(self, mock_create_session):
        """Test user registration automatically triggers deepidv KYC session creation."""
        mock_create_session.return_value = {
            'session_id': 'test_session_123',
            'verification_url': 'https://verify.deepidv.com/test_session_123'
        }

        payload = {
            'email': 'newkycuser@example.com',
            'password': 'Password123!',
            'password_confirm': 'Password123!',
            'full_name': 'New KYC User'
        }

        response = self.client.post(self.register_url, payload)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIn('kyc_verification_url', response.data)
        self.assertIn('kyc_session_id', response.data)
        self.assertEqual(response.data['kyc_session_id'], 'test_session_123')

        user = User.objects.get(email='newkycuser@example.com')
        self.assertEqual(user.kyc_status, User.KYCStatus.IN_PROGRESS)
        self.assertEqual(user.kyc_session_id, 'test_session_123')

    def test_get_kyc_status_authenticated(self):
        """Test authenticated user can check KYC status."""
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self.kyc_session_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['kyc_status'], User.KYCStatus.NOT_STARTED)

    @patch('users.views.DeepIDVClient.create_verification_session')
    def test_post_kyc_session_manual_init(self, mock_create_session):
        """Test user can manually trigger/re-initiate deepidv KYC session."""
        mock_create_session.return_value = {
            'session_id': 'manual_session_456',
            'verification_url': 'https://verify.deepidv.com/manual_session_456'
        }

        self.client.force_authenticate(user=self.user)
        response = self.client.post(self.kyc_session_url, {'redirect_url': 'https://example.com/callback'})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['kyc_session_id'], 'manual_session_456')

        self.user.refresh_from_db()
        self.assertEqual(self.user.kyc_session_id, 'manual_session_456')
        self.assertEqual(self.user.kyc_status, User.KYCStatus.IN_PROGRESS)

    def test_kyc_webhook_updates_status_verified(self):
        """Test deepidv webhook event updates user status to VERIFIED."""
        self.user.kyc_session_id = 'session_789'
        self.user.kyc_status = User.KYCStatus.IN_PROGRESS
        self.user.save()

        payload = {
            'event': 'session.verified',
            'session_id': 'session_789',
            'external_id': str(self.user.id),
            'status': 'verified'
        }

        response = self.client.post(self.kyc_webhook_url, payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.user.refresh_from_db()
        self.assertEqual(self.user.kyc_status, User.KYCStatus.VERIFIED)

    def test_kyc_webhook_updates_status_rejected(self):
        """Test deepidv webhook event updates user status to REJECTED."""
        self.user.kyc_session_id = 'session_789'
        self.user.kyc_status = User.KYCStatus.IN_PROGRESS
        self.user.save()

        payload = {
            'event': 'session.rejected',
            'session_id': 'session_789',
            'external_id': str(self.user.id),
            'status': 'rejected'
        }

        response = self.client.post(self.kyc_webhook_url, payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.user.refresh_from_db()
        self.assertEqual(self.user.kyc_status, User.KYCStatus.REJECTED)
