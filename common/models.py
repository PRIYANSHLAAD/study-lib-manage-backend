from django.conf import settings
from django.db import models


class OwnerScopedModel(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        editable=False,
        related_name='%(app_label)s_%(class)s_records',
    )

    class Meta:
        abstract = True
