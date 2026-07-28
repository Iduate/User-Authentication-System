# Generated for deepidv KYC integration

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='user',
            name='kyc_status',
            field=models.CharField(
                choices=[
                    ('unverified', 'Unverified'),
                    ('pending', 'Pending'),
                    ('verified', 'Verified'),
                    ('rejected', 'Rejected'),
                ],
                default='unverified',
                max_length=20,
                verbose_name='KYC status',
            ),
        ),
        migrations.AddField(
            model_name='user',
            name='kyc_session_id',
            field=models.CharField(
                blank=True,
                max_length=255,
                null=True,
                verbose_name='deepidv KYC session ID',
            ),
        ),
        migrations.AddField(
            model_name='user',
            name='kyc_verification_url',
            field=models.URLField(
                blank=True,
                max_length=512,
                null=True,
                verbose_name='deepidv KYC verification URL',
            ),
        ),
    ]
