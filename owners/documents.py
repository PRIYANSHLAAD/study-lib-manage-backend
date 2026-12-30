from pathlib import PurePosixPath

from django.utils.text import get_valid_filename
from rest_framework import serializers

from students.documents import ALLOWED_SIGNATURES, MAX_DOCUMENT_SIZE


def validate_owner_document(uploaded_file):
    filename = PurePosixPath(uploaded_file.name.replace('\\', '/')).name
    extension = PurePosixPath(filename).suffix.lower()
    if uploaded_file.size > MAX_DOCUMENT_SIZE:
        raise serializers.ValidationError(
            'Each owner document must be 10 MB or smaller.',
        )

    signature_check = ALLOWED_SIGNATURES.get(extension)
    if signature_check is None:
        raise serializers.ValidationError(
            'Owner documents must be PDF, JPEG, or PNG files.',
        )

    header = uploaded_file.read(1024)
    uploaded_file.seek(0)
    if not signature_check(header):
        raise serializers.ValidationError(
            'The file content does not match its PDF, JPEG, or PNG extension.',
        )

    safe_filename = get_valid_filename(filename)
    return safe_filename or f'document{extension}'
