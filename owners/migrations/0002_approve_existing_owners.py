from django.conf import settings
from django.db import migrations


def approve_existing_owners(apps, schema_editor):
    User = apps.get_model(*settings.AUTH_USER_MODEL.split('.'))
    OwnerProfile = apps.get_model('owners', 'OwnerProfile')
    database = schema_editor.connection.alias

    for user in User.objects.using(database).filter(is_superuser=False).iterator():
        full_name = ' '.join(
            part for part in (user.first_name, user.last_name) if part
        ) or user.username
        OwnerProfile.objects.using(database).get_or_create(
            user_id=user.pk,
            defaults={
                'full_name': full_name[:255],
                'phone': '',
                'library_name': '',
                'library_address': '',
                'status': 'approved',
                'requested_lease_months': 12,
            },
        )


class Migration(migrations.Migration):

    dependencies = [
        ('owners', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(
            approve_existing_owners,
            migrations.RunPython.noop,
        ),
    ]
