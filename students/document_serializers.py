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
            instance = StudentDocument(**validated_data)
            try:
                instance.save()
            except Exception:
                if instance.file.name and instance.file.storage.exists(instance.file.name):
                    instance.file.delete(save=False)
                raise
            return instance

        old_name = existing.file.name
        storage = existing.file.storage
        for field, value in validated_data.items():
            setattr(existing, field, value)
        existing.uploaded_at = timezone.now()
        try:
            existing.save()
        except Exception:
            if (
                existing.file.name
                and existing.file.name != old_name
                and storage.exists(existing.file.name)
            ):
                storage.delete(existing.file.name)
            raise

        if old_name and old_name != existing.file.name:
            transaction.on_commit(lambda: storage.delete(old_name))
        return existing
