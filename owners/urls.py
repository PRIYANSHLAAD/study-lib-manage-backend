from django.urls import path
from rest_framework.routers import DefaultRouter

from owners.views import (
    OwnerDocumentViewSet,
    OwnerLoginView,
    OwnerProfileView,
    OwnerSignupView,
)

router = DefaultRouter()
router.register('owner/documents', OwnerDocumentViewSet, basename='owner-document')

urlpatterns = [
    path('auth/signup/', OwnerSignupView.as_view(), name='owner-signup'),
    path('auth/login/', OwnerLoginView.as_view(), name='api-token-login'),
    path('owner/profile/', OwnerProfileView.as_view(), name='owner-profile'),
    *router.urls,
]
