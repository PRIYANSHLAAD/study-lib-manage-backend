import os

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Create the configured initial superuser without changing existing users.'

    def handle(self, *args, **options):
        enabled = os.getenv('BOOTSTRAP_SUPERUSER', '').strip().lower()
        if enabled not in {'1', 'true', 'yes'}:
            self.stdout.write('Superuser bootstrap is disabled.')
            return

        username = os.getenv('DJANGO_SUPERUSER_USERNAME', '').strip()
        email = os.getenv('DJANGO_SUPERUSER_EMAIL', '').strip()
        password = os.getenv('DJANGO_SUPERUSER_PASSWORD', '')
        if not username or not email or not password:
            raise CommandError(
                'When enabled, superuser username, email, and password are required.',
            )

        User = get_user_model()
        manager = User._default_manager
        username_field = User.USERNAME_FIELD
        existing = manager.filter(**{username_field: username}).first()
        if existing is not None:
            if not existing.is_superuser:
                raise CommandError(
                    'The configured superuser username already belongs to a non-superuser.',
                )
            self.stdout.write('Configured superuser already exists; no changes made.')
            return

        user = User(**{username_field: username, 'email': email})
        try:
            validate_password(password, user=user)
        except ValidationError:
            raise CommandError(
                'The configured superuser password does not meet password policy.',
            ) from None

        manager.create_superuser(
            **{
                username_field: username,
                'email': email,
                'password': password,
            },
        )
        self.stdout.write('Configured superuser created.')
