from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from students.documents import validate_student_document
from students.models import Student, StudentDocument


class StudentDocumentSerializer(serializers.ModelSerializer):
    student = serializers.PrimaryKeyRelatedField(
        queryset=Student.objects.all(),
    )
    document_type = serializers.ChoiceField(
        choices=StudentDocument.DocumentType.choices,
    )
    file = serializers.FileField(write_only=True)

    class Meta:
        model = StudentDocument
        fields = [
            'id',
            'student',
            'document_type',
            'file',
            'original_filename',
            'uploaded_at',
        ]
        read_only_fields = ['id', 'original_filename', 'uploaded_at']
        validators = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get('request')
        if request and request.user.is_authenticated:
            self.fields['student'].queryset = Student.objects.filter(
                owner=request.user,
            )

    def validate(self, attrs):
        attrs['original_filename'] = validate_student_document(
            attrs['file'],
            attrs['document_type'],
        )
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        uploaded_file = validated_data.pop('file')
        validated_data['file_data'] = uploaded_file.read()
        student = Student.objects.select_for_update().get(
            pk=validated_data['student'].pk,
            owner=self.context['request'].user,
        )
        validated_data['student'] = student
        existing = StudentDocument.objects.select_for_update().filter(
            owner=self.context['request'].user,
            student=student,
            document_type=validated_data['document_type'],
        ).first()

        if existing is None:
            return StudentDocument.objects.create(**validated_data)

        for field, value in validated_data.items():
            setattr(existing, field, value)
        existing.file = ''
        existing.uploaded_at = timezone.now()
        existing.save()
        return existing
