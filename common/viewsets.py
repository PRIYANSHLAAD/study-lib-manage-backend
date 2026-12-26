from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated


class OwnerScopedViewSetMixin:
    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user
        if not user.is_authenticated:
            return queryset.none()
        return queryset.filter(owner=user)

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)


class OwnerScopedModelViewSet(OwnerScopedViewSetMixin, viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
