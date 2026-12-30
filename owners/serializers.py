from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.models import UserManager
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils.text import slugify
from rest_framework import serializers

from owners.documents import validate_owner_document
from owners.models import OwnerDocument, OwnerProfile


class OwnerDocumentSerializer(serializers.ModelSerializer):
    file = serializers.FileField(write_only=True)

    class Meta:
        model = OwnerDocument
        fields = ['id', 'file', 'original_filename', 'uploaded_at']
        read_only_fields = ['id', 'original_filename', 'uploaded_at']

    def validate_file(self, value):
        self._original_filename = validate_owner_document(value)
        return value

    def create(self, validated_data):
        validated_data['original_filename'] = self._original_filename
        validated_data['owner'] = self.context['request'].user
        return super().create(validated_data)


class MultipleUploadField(serializers.ListField):
    def get_value(self, dictionary):
        if hasattr(dictionary, 'getlist'):
            uploaded_files = dictionary.getlist(self.field_name)
            if uploaded_files:
                return uploaded_files
        return super().get_value(dictionary)


class OwnerProfileSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source='user.email', read_only=True)
    username = serializers.CharField(source='user.username', read_only=True)

    class Meta:
        model = OwnerProfile
        fields = [
            'id',
            'username',
            'full_name',
            'phone',
            'email',
            'library_name',
            'library_address',
            'status',
            'requested_lease_months',
            'created_at',
        ]
        read_only_fields = fields


class OwnerSignupSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=255)
    phone = serializers.CharField(max_length=20)
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        style={'input_type': 'password'},
    )
    library_name = serializers.CharField(max_length=255)
    library_address = serializers.CharField()
    requested_lease_months = serializers.IntegerField(min_value=1, max_value=120)
    documents = MultipleUploadField(
        child=serializers.FileField(),
        write_only=True,
        allow_empty=False,
        min_length=1,
        max_length=5,
    )

    def validate_email(self, value):
        user_model = get_user_model()
        normalized_email = UserManager.normalize_email(value.strip())
        if user_model.objects.filter(email__iexact=normalized_email).exists():
            raise serializers.ValidationError('An account with this email already exists.')
        return normalized_email

    def validate_documents(self, files):
        errors = {}
        filenames = []
        for index, uploaded_file in enumerate(files):
            try:
                filenames.append(validate_owner_document(uploaded_file))
            except serializers.ValidationError as exc:
                errors[index] = exc.detail
                filenames.append('')
        if errors:
            raise serializers.ValidationError(errors)
        self._document_filenames = filenames
        return files

    def validate(self, attrs):
        User = get_user_model()
        user = User(
            username='new-owner',
            email=attrs['email'],
            first_name=attrs['full_name'].strip().split(' ', 1)[0],
        )
        try:
            validate_password(attrs['password'], user=user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({'password': exc.messages}) from exc
        attrs['full_name'] = attrs['full_name'].strip()
        attrs['phone'] = attrs['phone'].strip()
        attrs['library_name'] = attrs['library_name'].strip()
        attrs['library_address'] = attrs['library_address'].strip()
        if not attrs['full_name'] or not attrs['phone'] or not attrs['library_name']:
            raise serializers.ValidationError(
                'Name, phone, and library name must not be blank.',
            )
        return attrs

    @staticmethod
    def _available_username(email):
        User = get_user_model()
        base = slugify(email.split('@', 1)[0])[:140] or 'owner'
        candidate = base
        suffix = 1
        while User.objects.filter(username__iexact=candidate).exists():
            suffix += 1
            candidate = f'{base[:140 - len(str(suffix))]}-{suffix}'
        return candidate

    @transaction.atomic
    def create(self, validated_data):
        documents = validated_data.pop('documents')
        filenames = self._document_filenames
        password = validated_data.pop('password')
        email = validated_data.pop('email')
        User = get_user_model()
        user = User.objects.create_user(
            username=self._available_username(email),
            email=email,
            password=password,
            first_name=validated_data['full_name'].split(' ', 1)[0],
            last_name=(
                validated_data['full_name'].split(' ', 1)[1]
                if ' ' in validated_data['full_name']
                else ''
            ),
        )
        profile = OwnerProfile.objects.create(user=user, **validated_data)
        saved_files = []
        try:
            for uploaded_file, original_filename in zip(documents, filenames):
                document = OwnerDocument(
                    owner=user,
                    file=uploaded_file,
                    original_filename=original_filename,
                )
                document.save()
                saved_files.append((document.file.storage, document.file.name))
        except Exception:
            for storage, name in saved_files:
                if storage.exists(name):
                    storage.delete(name)
            raise
        return profile
