from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.utils.translation import gettext_lazy as _


class UserManager(BaseUserManager):
    """Custom user manager for our User model with email as the unique identifier."""
    
    def create_user(self, email, password=None, **extra_fields):
        """Create and save a regular User with the given email and password."""
        if not email:
            raise ValueError(_('The Email field must be set'))
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save()
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        """Create and save a SuperUser with the given email and password."""
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('is_active', True)
        
        if extra_fields.get('is_staff') is not True:
            raise ValueError(_('Superuser must have is_staff=True.'))
        if extra_fields.get('is_superuser') is not True:
            raise ValueError(_('Superuser must have is_superuser=True.'))
        
        return self.create_user(email, password, **extra_fields)


class User(AbstractUser):
    """Custom User model with email as the unique identifier."""

    username = None  # Remove username field
    email = models.EmailField(_('email address'), unique=True)
    full_name = models.CharField(_('full name'), max_length=255)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['full_name']

    objects = UserManager()

    def __str__(self):
        return self.email

    @property
    def latest_kyc_verification(self):
        """Get the user's latest KYC verification record."""
        return self.kyc_verifications.order_by('-created_at').first()

    @property
    def kyc_status(self):
        """Get the user's authoritative KYC status."""
        latest = self.latest_kyc_verification
        return latest.status if latest else 'UNVERIFIED'

    @property
    def is_kyc_verified(self):
        """Check if user has authoritative VERIFIED KYC status."""
        return self.kyc_status == 'VERIFIED'


class KYCVerification(models.Model):
    """Model to track server-side deepidv KYC verification sessions for a user."""

    STATUS_PENDING = 'PENDING'
    STATUS_VERIFIED = 'VERIFIED'
    STATUS_REJECTED = 'REJECTED'
    STATUS_EXPIRED = 'EXPIRED'

    STATUS_CHOICES = [
        (STATUS_PENDING, _('Pending')),
        (STATUS_VERIFIED, _('Verified')),
        (STATUS_REJECTED, _('Rejected')),
        (STATUS_EXPIRED, _('Expired')),
    ]

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='kyc_verifications',
        verbose_name=_('user')
    )
    session_id = models.CharField(_('deepidv session ID'), max_length=255, unique=True, db_index=True)
    status = models.CharField(_('verification status'), max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    created_at = models.DateTimeField(_('created at'), auto_now_add=True)
    updated_at = models.DateTimeField(_('updated at'), auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = _('KYC verification')
        verbose_name_plural = _('KYC verifications')

    def __str__(self):
        return f"KYC for {self.user.email} - {self.status} ({self.session_id})"

