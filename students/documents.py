from pathlib import PurePosixPath

from django.utils.text import get_valid_filename
from rest_framework import serializers


MAX_DOCUMENT_SIZE = 10 * 1024 * 1024
ALLOWED_SIGNATURES = {
    '.pdf': lambda content: content.startswith(b'%PDF-'),
    '.jpg': lambda content: content.startswith(b'\xff\xd8\xff'),
    '.jpeg': lambda content: content.startswith(b'\xff\xd8\xff'),
    '.png': lambda content: content.startswith(b'\x89PNG\r\n\x1a\n'),
}


def validate_student_document(uploaded_file, document_type):
    filename = PurePosixPath(uploaded_file.name.replace('\\', '/')).name
    extension = PurePosixPath(filename).suffix.lower()
    if uploaded_file.size > MAX_DOCUMENT_SIZE:
        raise serializers.ValidationError(
            'Each document must be 10 MB or smaller.',
        )

    allowed_extensions = {
        '.jpg',
        '.jpeg',
        '.png',
    }
    if document_type == 'government_id':
        allowed_extensions.add('.pdf')

    if extension not in allowed_extensions:
        if document_type == 'passport_photo':
            raise serializers.ValidationError(
                'Passport-size photos must be JPEG or PNG files.',
            )
        raise serializers.ValidationError(
            'Government IDs must be PDF, JPEG, or PNG files.',
        )

    signature_check = ALLOWED_SIGNATURES.get(extension)
    if signature_check is None:
        raise serializers.ValidationError(
            'Only PDF, JPEG, and PNG documents are allowed.',
        )

    header = uploaded_file.read(1024)
    uploaded_file.seek(0)
    if not signature_check(header):
        raise serializers.ValidationError(
            'The file content does not match its PDF, JPEG, or PNG extension.',
        )

    safe_filename = get_valid_filename(filename)
    return safe_filename or f'document{extension}'
