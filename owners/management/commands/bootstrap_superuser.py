import os

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q


class Command(BaseCommand):
    help = 'Create or repair the configured superuser without logging credentials.'

    def handle(self, *args, **options):
        username = os.getenv('DJANGO_SUPERUSER_USERNAME', '').strip()
        email = os.getenv('DJANGO_SUPERUSER_EMAIL', '').strip()
        password = os.getenv('DJANGO_SUPERUSER_PASSWORD', '')
        if not username or not email or not password:
            self.stdout.write('Superuser bootstrap skipped; configuration is incomplete.')
            return

        User = get_user_model()
        manager = User._default_manager
        username_field = User.USERNAME_FIELD
        matches = list(
            manager.filter(
                Q(**{username_field: username}) | Q(email__iexact=email),
            ).order_by('pk')[:2],
        )
        if len(matches) > 1:
            raise CommandError(
                'The configured username and email match different users; no changes made.',
            )

        existing = matches[0] if matches else None
        user = existing or User(**{username_field: username, 'email': email})
        try:
            validate_password(password, user=user)
        except ValidationError:
            raise CommandError(
                'The configured superuser password does not meet password policy.',
            ) from None

        if existing is not None:
            existing.set_password(password)
            existing.is_staff = True
            existing.is_superuser = True
            existing.is_active = True
            existing.save(update_fields=[
                'password',
                'is_staff',
                'is_superuser',
                'is_active',
            ])
            self.stdout.write(
                'Updated the matching user: password reset and admin access enabled.',
            )
            return

        manager.create_superuser(
            **{
                username_field: username,
                'email': email,
                'password': password,
            },
        )
        self.stdout.write('Created the configured superuser with admin access enabled.')
