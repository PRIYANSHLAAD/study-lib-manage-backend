from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.authtoken.serializers import AuthTokenSerializer
from rest_framework.authtoken.views import ObtainAuthToken
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from common.documents import open_private_document
from common.viewsets import OwnerScopedViewSetMixin
from owners.models import OwnerDocument, OwnerProfile
from owners.serializers import (
    OwnerDocumentSerializer,
    OwnerProfileSerializer,
    OwnerSignupSerializer,
)


class OwnerLoginView(ObtainAuthToken):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request, *args, **kwargs):
        serializer = AuthTokenSerializer(
            data=request.data,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data['user']
        if not user.is_superuser:
            try:
                profile = user.owner_profile
            except OwnerProfile.DoesNotExist:
                return Response(
                    {'detail': 'This account is not an approved owner.'},
                    status=status.HTTP_403_FORBIDDEN,
                )
            if profile.status != OwnerProfile.Status.APPROVED:
                return Response(
                    {
                        'detail': (
                            'Owner account is '
                            f'{profile.status}; only approved owners can log in.'
                        ),
                        'status': profile.status,
                    },
                    status=status.HTTP_403_FORBIDDEN,
                )
            if (
                profile.subscription_end_date is None
                or profile.subscription_end_date < timezone.localdate()
            ):
                return Response(
                    {'detail': 'Owner subscription has expired.'},
                    status=status.HTTP_403_FORBIDDEN,
                )

        return super().post(request, *args, **kwargs)


class OwnerSignupView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        serializer = OwnerSignupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        profile = serializer.save()
        return Response(
            {
                **OwnerProfileSerializer(profile).data,
                'message': (
                    'Your application is pending review. You can log in after '
                    'a superuser approves it.'
                ),
                'documents': OwnerDocumentSerializer(
                    profile.user.owner_documents.all(),
                    many=True,
                ).data,
            },
            status=status.HTTP_201_CREATED,
        )


class OwnerProfileView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        profile = get_object_or_404(OwnerProfile, user=request.user)
        return Response(OwnerProfileSerializer(profile).data)


class OwnerDocumentViewSet(
    OwnerScopedViewSetMixin,
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    queryset = OwnerDocument.objects.all()
    serializer_class = OwnerDocumentSerializer
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    @action(detail=True, methods=['get'])
    def download(self, request, pk=None):
        document = self.get_object()
        try:
            file_obj = open_private_document(document)
        except FileNotFoundError as exc:
            raise Http404 from exc
        response = FileResponse(
            file_obj,
            as_attachment=True,
            filename=document.original_filename,
            content_type='application/octet-stream',
        )
        response['X-Content-Type-Options'] = 'nosniff'
        return response
