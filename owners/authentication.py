from rest_framework.authentication import TokenAuthentication
from rest_framework.exceptions import AuthenticationFailed
from django.utils import timezone

from owners.models import OwnerProfile


class ApprovedOwnerTokenAuthentication(TokenAuthentication):
    def authenticate(self, request):
        result = super().authenticate(request)
        if result is None:
            return None

        user, token = result
        if user.is_superuser:
            return user, token

        try:
            status = user.owner_profile.status
        except OwnerProfile.DoesNotExist as exc:
            raise AuthenticationFailed('This account is not an approved owner.') from exc

        if status != OwnerProfile.Status.APPROVED:
            raise AuthenticationFailed(
                f'Owner account is {status}; only approved owners can access the API.',
            )
        if (
            user.owner_profile.subscription_end_date is None
            or user.owner_profile.subscription_end_date < timezone.localdate()
        ):
            raise AuthenticationFailed('Owner subscription has expired.')
        return user, token
