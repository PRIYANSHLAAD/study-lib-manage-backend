from datetime import timedelta

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import FileResponse, Http404
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html

from common.documents import open_private_document
from owners.models import (
    OwnerDocument,
    OwnerPayment,
    OwnerProfile,
    next_subscription_period_start,
    subscription_period_end,
)


class SuperuserOnlyAdminMixin:
    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        return queryset if request.user.is_superuser else queryset.none()


@admin.register(OwnerProfile)
class OwnerProfileAdmin(SuperuserOnlyAdminMixin, admin.ModelAdmin):
    list_display = (
        'full_name',
        'email',
        'phone',
        'library_name',
        'status',
        'subscription_end_date',
        'requested_lease_months',
        'created_at',
    )
    list_filter = ('status', 'created_at')
    search_fields = (
        'full_name',
        'user__email',
        'phone',
        'library_name',
    )
    readonly_fields = (
        'status',
        'created_at',
        'reviewed_at',
        'reviewed_by',
        'subscription_start_date',
        'subscription_end_date',
        'subscription_months',
    )
    actions = (
        'approve_selected_owners',
        'reject_selected_owners',
        'suspend_selected_owners',
    )

    @admin.display(description='Email', ordering='user__email')
    def email(self, obj):
        return obj.user.email

    @admin.action(description='Approve selected owners (requires a recorded payment)')
    def approve_selected_owners(self, request, queryset):
        if not request.user.is_superuser:
            raise PermissionDenied

        approved_count = 0
        skipped_count = 0
        today = timezone.localdate()
        with transaction.atomic():
            profiles = queryset.select_related('user').select_for_update()
            for profile in profiles:
                if profile.status == OwnerProfile.Status.APPROVED:
                    skipped_count += 1
                    continue

                payments = list(
                    OwnerPayment.objects.select_for_update()
                    .filter(owner=profile.user)
                    .order_by('created_at', 'pk'),
                )
                if not payments:
                    skipped_count += 1
                    continue

                unassigned = [payment for payment in payments if payment.period_start is None]
                has_active_period = (
                    profile.subscription_start_date is not None
                    and profile.subscription_end_date is not None
                    and profile.subscription_end_date >= today
                    and profile.subscription_months > 0
                )
                if not unassigned and not has_active_period:
                    skipped_count += 1
                    continue

                if has_active_period:
                    anchor_date = profile.subscription_start_date
                    covered_months = profile.subscription_months
                    next_start = next_subscription_period_start(
                        profile.subscription_end_date,
                        today,
                    )
                else:
                    anchor_date = today
                    covered_months = 0
                    next_start = today

                for payment in unassigned:
                    covered_months += payment.months
                    end_date = subscription_period_end(anchor_date, covered_months)
                    payment.period_start = next_start
                    payment.period_end = end_date
                    payment.save(update_fields=['period_start', 'period_end', 'amount'])
                    next_start = end_date + timedelta(days=1)

                if unassigned:
                    profile.subscription_start_date = anchor_date
                    profile.subscription_months = covered_months
                    profile.subscription_end_date = end_date

                profile.status = OwnerProfile.Status.APPROVED
                profile.reviewed_at = timezone.now()
                profile.reviewed_by = request.user
                profile.save(update_fields=[
                    'status',
                    'reviewed_at',
                    'reviewed_by',
                    'subscription_start_date',
                    'subscription_end_date',
                    'subscription_months',
                ])
                approved_count += 1

        if approved_count:
            self.message_user(
                request,
                f'Approved {approved_count} owner(s).',
                level=messages.SUCCESS,
            )
        if skipped_count:
            self.message_user(
                request,
                f'{skipped_count} owner(s) were skipped; approval needs a recorded '
                'payment and an available subscription period.',
                level=messages.WARNING,
            )

    @admin.action(description='Reject selected owners')
    def reject_selected_owners(self, request, queryset):
        self._set_owner_status(
            request,
            queryset,
            OwnerProfile.Status.REJECTED,
            'Rejected',
        )

    @admin.action(description='Suspend selected owners')
    def suspend_selected_owners(self, request, queryset):
        self._set_owner_status(
            request,
            queryset,
            OwnerProfile.Status.SUSPENDED,
            'Suspended',
        )

    def _set_owner_status(self, request, queryset, owner_status, label):
        if not request.user.is_superuser:
            raise PermissionDenied
        updated = queryset.exclude(status=owner_status).update(
            status=owner_status,
            reviewed_at=timezone.now(),
            reviewed_by=request.user,
        )
        self.message_user(
            request,
            f'{label} {updated} owner(s).',
            level=messages.SUCCESS,
        )

    def save_model(self, request, obj, form, change):
        if change and 'status' in form.changed_data:
            raise PermissionDenied('Use the separate owner review actions to change status.')
        super().save_model(request, obj, form, change)


@admin.register(OwnerPayment)
class OwnerPaymentAdmin(SuperuserOnlyAdminMixin, admin.ModelAdmin):
    list_display = (
        'owner',
        'receipt_number',
        'months',
        'amount',
        'paid_date',
        'period_start',
        'period_end',
    )
    list_filter = ('paid_date',)
    search_fields = (
        'owner__owner_profile__full_name',
        'owner__email',
        'receipt_number',
    )
    fields = (
        'owner',
        'months',
        'amount',
        'paid_date',
        'period_start',
        'period_end',
        'receipt_number',
        'created_at',
    )
    readonly_fields = (
        'amount',
        'period_start',
        'period_end',
        'created_at',
    )

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'owner':
            kwargs['queryset'] = db_field.remote_field.model.objects.filter(
                owner_profile__isnull=False,
            ).order_by('username')
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_readonly_fields(self, request, obj=None):
        if obj:
            return tuple(field.name for field in self.model._meta.fields)
        return super().get_readonly_fields(request, obj)

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        if change:
            raise PermissionDenied('Recorded subscription payments are read-only.')
        with transaction.atomic():
            profile = OwnerProfile.objects.select_for_update().get(user_id=obj.owner_id)
            today = timezone.localdate()
            if profile.status == OwnerProfile.Status.APPROVED:
                active_period = (
                    profile.subscription_start_date is not None
                    and profile.subscription_end_date is not None
                    and profile.subscription_end_date >= today
                    and profile.subscription_months > 0
                )
                if active_period:
                    anchor_date = profile.subscription_start_date
                    covered_months = profile.subscription_months + obj.months
                else:
                    anchor_date = today
                    covered_months = obj.months

                obj.period_start = next_subscription_period_start(
                    profile.subscription_end_date if active_period else None,
                    today,
                )
                obj.period_end = subscription_period_end(anchor_date, covered_months)
                profile.subscription_start_date = anchor_date
                profile.subscription_months = covered_months
                profile.subscription_end_date = obj.period_end
                profile.save(update_fields=[
                    'subscription_start_date',
                    'subscription_months',
                    'subscription_end_date',
                ])
            obj.save()


@admin.register(OwnerDocument)
class OwnerDocumentAdmin(SuperuserOnlyAdminMixin, admin.ModelAdmin):
    list_display = ('owner', 'original_filename', 'uploaded_at', 'download_link')
    search_fields = (
        'owner__owner_profile__full_name',
        'owner__email',
        'original_filename',
    )
    readonly_fields = (
        'owner',
        'private_file',
        'original_filename',
        'uploaded_at',
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

    @admin.display(description='Private download')
    def download_link(self, obj):
        url = reverse('admin:owners_ownerdocument_download', args=[obj.pk])
        return format_html('<a href="{}">Download</a>', url)

    @admin.display(description='Private file')
    def private_file(self, obj):
        return 'Stored privately. Use the secure download action.'

    def get_urls(self):
        return [
            path(
                '<int:object_id>/download/',
                self.admin_site.admin_view(self.download_document),
                name='owners_ownerdocument_download',
            ),
            *super().get_urls(),
        ]

    def download_document(self, request, object_id):
        if not request.user.is_superuser:
            raise PermissionDenied
        try:
            document = self.get_queryset(request).get(pk=object_id)
        except OwnerDocument.DoesNotExist as exc:
            raise Http404 from exc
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
