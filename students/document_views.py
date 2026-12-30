from django.http import FileResponse, Http404
from rest_framework import decorators, mixins, viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated

from common.documents import open_private_document
from common.viewsets import OwnerScopedViewSetMixin
from students.document_serializers import StudentDocumentSerializer
from students.models import StudentDocument


class StudentDocumentViewSet(
    OwnerScopedViewSetMixin,
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    queryset = StudentDocument.objects.select_related('student')
    serializer_class = StudentDocumentSerializer
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def get_queryset(self):
        queryset = super().get_queryset()
        student_id = self.request.query_params.get('student')
        if student_id is not None:
            try:
                student_id = int(student_id)
            except ValueError as exc:
                raise ValidationError({
                    'student': 'Provide a valid student ID.',
                }) from exc
            queryset = queryset.filter(student_id=student_id)
        return queryset

    @decorators.action(detail=True, methods=['get'])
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
