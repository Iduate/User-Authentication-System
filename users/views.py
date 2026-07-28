from django.contrib.auth import authenticate, get_user_model
from django.utils import timezone
from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework.throttling import UserRateThrottle, AnonRateThrottle
from drf_yasg.utils import swagger_auto_schema
from drf_yasg import openapi

from .throttling import LoginRateThrottle, PasswordResetRateThrottle
from .serializers import (
    UserRegistrationSerializer,
    UserLoginSerializer,
    UserSerializer,
    PasswordResetRequestSerializer,
    PasswordResetConfirmSerializer,
    KYCSessionInitSerializer,
)
from .redis_utils import generate_password_reset_token, validate_password_reset_token
from .kyc_client import DeepIDVClient

User = get_user_model()


class UserRegistrationView(APIView):
    """API view for user registration integrated with deepidv KYC verification."""
    permission_classes = [AllowAny]

    @swagger_auto_schema(
        operation_description="Register a new user and initiate deepidv KYC verification session",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            required=['email', 'full_name', 'password', 'password_confirm'],
            properties={
                'email': openapi.Schema(type=openapi.TYPE_STRING, description='User email address'),
                'full_name': openapi.Schema(type=openapi.TYPE_STRING, description='User full name'),
                'password': openapi.Schema(type=openapi.TYPE_STRING, format=openapi.FORMAT_PASSWORD, description='User password'),
                'password_confirm': openapi.Schema(type=openapi.TYPE_STRING, format=openapi.FORMAT_PASSWORD, description='Password confirmation'),
            }
        ),
        responses={
            201: openapi.Response(
                description="User registered successfully with deepidv KYC verification session created",
                schema=openapi.Schema(
                    type=openapi.TYPE_OBJECT,
                    properties={
                        'user': openapi.Schema(type=openapi.TYPE_OBJECT),
                        'refresh': openapi.Schema(type=openapi.TYPE_STRING),
                        'access': openapi.Schema(type=openapi.TYPE_STRING),
                        'kyc_verification_url': openapi.Schema(type=openapi.TYPE_STRING, description='deepidv KYC verification link'),
                        'kyc_session_id': openapi.Schema(type=openapi.TYPE_STRING, description='deepidv KYC session ID'),
                    }
                )
            ),
            400: "Bad Request"
        }
    )
    def post(self, request):
        """
        Register a new user and trigger deepidv KYC verification flow.

        Returns user information, JWT tokens, and deepidv verification URL/session ID.
        """
        serializer = UserRegistrationSerializer(data=request.data)
        if serializer.is_valid():
            user = serializer.save()

            # Initiate deepidv KYC verification session
            kyc_client = DeepIDVClient()
            kyc_data = kyc_client.create_verification_session(user)
            if kyc_data:
                user.kyc_session_id = kyc_data.get('session_id')
                user.kyc_verification_url = kyc_data.get('verification_url')
                user.kyc_status = User.KYCStatus.IN_PROGRESS
                user.kyc_updated_at = timezone.now()
                user.save(update_fields=['kyc_session_id', 'kyc_verification_url', 'kyc_status', 'kyc_updated_at'])

            # Generate JWT tokens
            refresh = RefreshToken.for_user(user)

            response_data = {
                'user': UserSerializer(user).data,
                'refresh': str(refresh),
                'access': str(refresh.access_token),
                'kyc_verification_url': user.kyc_verification_url,
                'kyc_session_id': user.kyc_session_id,
            }

            return Response(response_data, status=status.HTTP_201_CREATED)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class UserLoginView(APIView):
    """API view for user login."""
    permission_classes = [AllowAny]
    throttle_classes = [LoginRateThrottle]

    @swagger_auto_schema(
        request_body=UserLoginSerializer,
        responses={
            200: openapi.Response('Login successful', schema=openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'user': openapi.Schema(
                        type=openapi.TYPE_OBJECT,
                        properties={
                            'id': openapi.Schema(type=openapi.TYPE_INTEGER),
                            'email': openapi.Schema(type=openapi.TYPE_STRING, format='email'),
                            'full_name': openapi.Schema(type=openapi.TYPE_STRING),
                        }
                    ),
                    'refresh': openapi.Schema(type=openapi.TYPE_STRING),
                    'access': openapi.Schema(type=openapi.TYPE_STRING),
                }
            )),
            401: 'Invalid credentials'
        },
        operation_description="Login with email and password to receive JWT tokens"
    )
    def post(self, request):
        email = request.data.get('email')
        password = request.data.get('password')
        
        user = authenticate(request, email=email, password=password)
        
        if user is not None:
            # Generate tokens
            refresh = RefreshToken.for_user(user)
            
            response_data = {
                'user': UserSerializer(user).data,
                'refresh': str(refresh),
                'access': str(refresh.access_token),
            }
            
            return Response(response_data, status=status.HTTP_200_OK)
        
        return Response({'detail': 'Invalid credentials'}, status=status.HTTP_401_UNAUTHORIZED)


class UserProfileView(APIView):
    """API view for user profile."""
    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        responses={
            200: openapi.Response('User profile', schema=openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'id': openapi.Schema(type=openapi.TYPE_INTEGER),
                    'email': openapi.Schema(type=openapi.TYPE_STRING, format='email'),
                    'full_name': openapi.Schema(type=openapi.TYPE_STRING),
                }
            )),
            401: 'Authentication required'
        },
        operation_description="Get the profile information for the currently authenticated user. Requires authentication with a valid JWT token.",
        security=[{'Bearer': []}],
        manual_parameters=[
            openapi.Parameter(
                'Authorization',
                openapi.IN_HEADER,
                description='JWT token in format: "Bearer eyJ0eXAi..." (include the word "Bearer" followed by a space, then the token)',
                type=openapi.TYPE_STRING,
                required=True
            )
        ]
    )
    def get(self, request):
        # Debug authentication
        auth_header = request.META.get('HTTP_AUTHORIZATION', '')
        
        # Check if user is authenticated regardless of header
        if not request.user.is_authenticated:
            return Response({
                'detail': 'Authentication credentials were not provided.',
                'received_header': auth_header,
                'hint': 'Make sure you are providing the token with format: Bearer <token>'
            }, status=status.HTTP_401_UNAUTHORIZED)
        
        # If we got here, authentication worked
        serializer = UserSerializer(request.user)
        return Response(serializer.data, status=status.HTTP_200_OK)


class AuthDebugView(APIView):
    """Debug view to help with authentication issues."""
    permission_classes = [AllowAny]
    
    @swagger_auto_schema(
        responses={
            200: openapi.Response('Authentication debug info', schema=openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'headers': openapi.Schema(type=openapi.TYPE_OBJECT),
                    'auth_header': openapi.Schema(type=openapi.TYPE_STRING),
                    'user': openapi.Schema(type=openapi.TYPE_STRING),
                }
            ))
        },
        operation_description="Debug endpoint to troubleshoot authentication issues",
        manual_parameters=[
            openapi.Parameter(
                'Authorization',
                openapi.IN_HEADER,
                description='JWT token in format: "Bearer eyJ0eXAi..." (include the word "Bearer" followed by a space, then the token)',
                type=openapi.TYPE_STRING,
                required=False
            )
        ]
    )
    def get(self, request):
        # Get all headers for debugging
        headers = {k: v for k, v in request.META.items() if k.startswith('HTTP_')}
        auth_header = request.META.get('HTTP_AUTHORIZATION', 'Not found')
        
        # Check if user is authenticated
        if request.user.is_authenticated:
            user_info = f"Authenticated as: {request.user.email} (ID: {request.user.id})"
        else:
            user_info = "Not authenticated"
        
        return Response({
            'headers': headers,
            'auth_header': auth_header,
            'user': user_info,
        }, status=status.HTTP_200_OK)
    
    @swagger_auto_schema(
        operation_description="Debug authentication issues. Provide your token and this will show you how to format it correctly.",
        manual_parameters=[
            openapi.Parameter(
                'token',
                openapi.IN_QUERY,
                description='Your raw JWT token',
                type=openapi.TYPE_STRING,
                required=True
            )
        ],
        responses={
            200: 'Authentication debug information'
        }
    )
    def get(self, request):
        token = request.query_params.get('token', '')
        if not token:
            return Response({
                'error': 'Please provide a token as a query parameter',
                'example': '/api/v1/auth-debug/?token=your_jwt_token_here'
            }, status=status.HTTP_400_BAD_REQUEST)
            
        return Response({
            'proper_header_value': f'Bearer {token}',
            'instructions': 'Use the value above in the Authorization header',
            'swagger_instructions': 'In Swagger UI, click the "Authorize" button and enter the value above'
        }, status=status.HTTP_200_OK)


class PasswordResetRequestView(APIView):
    """API view for requesting a password reset."""
    permission_classes = [AllowAny]
    throttle_classes = [PasswordResetRateThrottle]

    @swagger_auto_schema(
        request_body=PasswordResetRequestSerializer,
        responses={
            200: openapi.Response('Password reset token generated', schema=openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'detail': openapi.Schema(type=openapi.TYPE_STRING),
                    'token': openapi.Schema(type=openapi.TYPE_STRING),
                }
            )),
            400: 'Invalid request',
            500: 'Server error'
        },
        operation_description="Request a password reset token by providing your email address"
    )
    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        if serializer.is_valid():
            email = serializer.validated_data['email']
            
            try:
                user = User.objects.get(email=email)
                try:
                    # Generate and store token in Redis or Django cache
                    token = generate_password_reset_token(user.id)
                    
                    # In a real-world application, you would send an email with the reset link
                    # For this project, we'll just return the token in the response
                    return Response({
                        'detail': 'Password reset token generated successfully.',
                        'token': token
                    }, status=status.HTTP_200_OK)
                except Exception as e:
                    # Log the error but don't expose details to the client
                    import logging
                    logger = logging.getLogger(__name__)
                    logger.error(f"Password reset token generation failed: {str(e)}")
                    return Response({
                        'detail': 'Could not generate password reset token. Please try again later.'
                    }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
            except User.DoesNotExist:
                # Don't reveal whether a user exists or not for security
                pass
            
            return Response({
                'detail': 'If the email exists in our system, a password reset link will be sent.'
            }, status=status.HTTP_200_OK)
        
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class PasswordResetConfirmView(APIView):
    """API view for confirming a password reset."""
    permission_classes = [AllowAny]
    throttle_classes = [PasswordResetRateThrottle]

    @swagger_auto_schema(
        request_body=PasswordResetConfirmSerializer,
        responses={
            200: openapi.Response('Password reset successful', schema=openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'detail': openapi.Schema(type=openapi.TYPE_STRING),
                }
            )),
            400: 'Invalid token or passwords do not match',
            500: 'Server error'
        },
        operation_description="Reset your password using the token received from the reset request"
    )
    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        if serializer.is_valid():
            token = serializer.validated_data['token']
            new_password = serializer.validated_data['new_password']
            
            try:
                # Validate token from Redis or Django cache
                user_id = validate_password_reset_token(token)
                
                if user_id:
                    try:
                        user = User.objects.get(id=user_id)
                        user.set_password(new_password)
                        user.save()
                        
                        return Response({
                            'detail': 'Password reset successful. You can now log in with your new password.'
                        }, status=status.HTTP_200_OK)
                    except User.DoesNotExist:
                        pass
                
                return Response({
                    'detail': 'Invalid or expired token. Please request a new password reset.'
                }, status=status.HTTP_400_BAD_REQUEST)
            except Exception as e:
                # Log the error but don't expose details to the client
                import logging
                logger = logging.getLogger(__name__)
                logger.error(f"Password reset confirmation failed: {str(e)}")
                return Response({
                    'detail': 'An error occurred during password reset. Please try again later.'
                }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class KYCSessionView(APIView):
    """API view to manage and check deepidv KYC verification status."""
    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        operation_description="Get current user's deepidv KYC verification status",
        responses={
            200: openapi.Response("KYC status retrieved successfully"),
            401: "Unauthorized"
        }
    )
    def get(self, request):
        """Fetch current user's KYC status and session details."""
        user = request.user
        return Response({
            'kyc_status': user.kyc_status,
            'kyc_session_id': user.kyc_session_id,
            'kyc_verification_url': user.kyc_verification_url,
            'kyc_updated_at': user.kyc_updated_at,
        }, status=status.HTTP_200_OK)

    @swagger_auto_schema(
        operation_description="Initiate or restart a deepidv KYC verification session for current user",
        request_body=KYCSessionInitSerializer,
        responses={
            200: openapi.Response("KYC verification session created"),
            400: "Bad Request",
            401: "Unauthorized"
        }
    )
    def post(self, request):
        """Create or regenerate a deepidv KYC verification session for the user."""
        serializer = KYCSessionInitSerializer(data=request.data)
        if serializer.is_valid():
            redirect_url = serializer.validated_data.get('redirect_url')
            user = request.user

            kyc_client = DeepIDVClient()
            kyc_data = kyc_client.create_verification_session(user, redirect_url=redirect_url)

            if kyc_data:
                user.kyc_session_id = kyc_data.get('session_id')
                user.kyc_verification_url = kyc_data.get('verification_url')
                user.kyc_status = User.KYCStatus.IN_PROGRESS
                user.kyc_updated_at = timezone.now()
                user.save(update_fields=['kyc_session_id', 'kyc_verification_url', 'kyc_status', 'kyc_updated_at'])

                return Response({
                    'detail': 'deepidv KYC verification session created successfully.',
                    'kyc_session_id': user.kyc_session_id,
                    'kyc_verification_url': user.kyc_verification_url,
                    'kyc_status': user.kyc_status,
                }, status=status.HTTP_200_OK)

            return Response({
                'detail': 'Failed to initiate deepidv KYC verification session.'
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class KYCWebhookView(APIView):
    """API view for receiving deepidv KYC webhook event notifications."""
    permission_classes = [AllowAny]

    @swagger_auto_schema(
        operation_description="Webhook callback endpoint for deepidv verification status updates",
        responses={
            200: openapi.Response("Webhook received successfully"),
            400: "Bad Request",
            404: "User or Session Not Found"
        }
    )
    def post(self, request):
        """Process deepidv webhook event payload to update user KYC status."""
        data = request.data or {}
        event = data.get('event')
        session_id = data.get('session_id') or data.get('id') or (data.get('session') or {}).get('id')
        external_id = data.get('external_id') or (data.get('applicant') or {}).get('external_id')
        status_value = data.get('status') or (data.get('session') or {}).get('status')

        # Find user by external_id or session_id
        user = None
        if external_id:
            try:
                user = User.objects.get(id=external_id)
            except (User.DoesNotExist, ValueError):
                pass

        if not user and session_id:
            try:
                user = User.objects.get(kyc_session_id=session_id)
            except User.DoesNotExist:
                pass

        if not user:
            return Response({'detail': 'User matching deepidv event payload was not found.'}, status=status.HTTP_404_NOT_FOUND)

        # Map deepidv session status to User KYCStatus
        normalized_status = str(status_value or '').lower()
        if normalized_status in ('verified', 'approved', 'passed', 'session.verified'):
            user.kyc_status = User.KYCStatus.VERIFIED
        elif normalized_status in ('rejected', 'declined', 'failed', 'session.rejected'):
            user.kyc_status = User.KYCStatus.REJECTED
        elif normalized_status in ('requires_input', 'submitted', 'in_progress', 'session.in_progress'):
            user.kyc_status = User.KYCStatus.IN_PROGRESS

        user.kyc_updated_at = timezone.now()
        user.save(update_fields=['kyc_status', 'kyc_updated_at'])

        return Response({
            'detail': 'deepidv webhook processed successfully',
            'user_id': user.id,
            'kyc_status': user.kyc_status
        }, status=status.HTTP_200_OK)
