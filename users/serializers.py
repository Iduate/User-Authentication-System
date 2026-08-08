from django.contrib.auth import get_user_model
from rest_framework import serializers

User = get_user_model()


class UserRegistrationSerializer(serializers.ModelSerializer):
    """Serializer for user registration."""
    email = serializers.EmailField(help_text="User's email address (will be used as username)")
    full_name = serializers.CharField(help_text="User's full name")
    password = serializers.CharField(write_only=True, style={'input_type': 'password'}, help_text="User's password")
    password_confirm = serializers.CharField(write_only=True, style={'input_type': 'password'}, help_text="Confirmation of user's password")
    
    class Meta:
        model = User
        fields = ['email', 'full_name', 'password', 'password_confirm']
    
    def validate(self, data):
        if data.get('password') != data.get('password_confirm'):
            raise serializers.ValidationError({'password_confirm': 'Passwords do not match'})
        return data
    
    def create(self, validated_data):
        # Remove password_confirm from validated_data
        validated_data.pop('password_confirm')
        user = User.objects.create_user(**validated_data)
        return user


class UserLoginSerializer(serializers.Serializer):
    """Serializer for user login."""
    email = serializers.EmailField()
    password = serializers.CharField(style={'input_type': 'password'})


class UserSerializer(serializers.ModelSerializer):
    """Serializer for User model with KYC onboarding state."""
    kyc_status = serializers.CharField(read_only=True)
    is_kyc_verified = serializers.BooleanField(read_only=True)

    class Meta:
        model = User
        fields = ['id', 'email', 'full_name', 'kyc_status', 'is_kyc_verified']
        read_only_fields = ['id', 'kyc_status', 'is_kyc_verified']


class PasswordResetRequestSerializer(serializers.Serializer):
    """Serializer for password reset request."""
    email = serializers.EmailField()


class PasswordResetConfirmSerializer(serializers.Serializer):
    """Serializer for password reset confirmation."""
    token = serializers.CharField()
    new_password = serializers.CharField(write_only=True, style={'input_type': 'password'})
    new_password_confirm = serializers.CharField(write_only=True, style={'input_type': 'password'})

    def validate(self, data):
        if data.get('new_password') != data.get('new_password_confirm'):
            raise serializers.ValidationError({'new_password_confirm': 'Passwords do not match'})
        return data


class KYCStartSerializer(serializers.Serializer):
    """Serializer for triggering deepidv KYC verification flow."""
    phone = serializers.CharField(
        required=False,
        default='+15192223333',
        help_text='Phone number in E.164 format (e.g. +15192223333)'
    )
    redirect_url = serializers.URLField(
        required=False,
        allow_null=True,
        allow_blank=True,
        help_text='HTTPS URL to redirect the applicant after verification'
    )


class KYCVerificationSerializer(serializers.ModelSerializer):
    """Serializer for deepidv KYC verification records."""
    class Meta:
        from .models import KYCVerification
        model = KYCVerification
        fields = ['id', 'session_id', 'status', 'created_at', 'updated_at']
        read_only_fields = ['id', 'session_id', 'status', 'created_at', 'updated_at']


class UserKYCStatusSerializer(serializers.Serializer):
    """Serializer for user KYC onboarding status."""
    is_kyc_verified = serializers.BooleanField()
    kyc_status = serializers.CharField()
    latest_verification = KYCVerificationSerializer(allow_null=True)
    can_start_verification = serializers.BooleanField()
    next_action = serializers.CharField()

