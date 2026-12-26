from decimal import Decimal

from django.db import transaction
from rest_framework import serializers

from payments.models import Payment
from students.billing import monthly_due_date
from students.models import Student


class PaymentSerializer(serializers.ModelSerializer):
    student = serializers.PrimaryKeyRelatedField(
        queryset=Student.objects.all(),
    )

    class Meta:
        model = Payment
        fields = ['id', 'student', 'amount', 'paid_on', 'due_date']
        read_only_fields = ['id']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get('request')
        if request and request.user.is_authenticated:
            self.fields['student'].queryset = Student.objects.filter(
                owner=request.user,
            )

    def validate(self, attrs):
        student = attrs['student']
        due_date = attrs['due_date']
        try:
            student = Student.objects.select_for_update().get(
                pk=student.pk,
                owner=self.context['request'].user,
            )
        except Student.DoesNotExist as exc:
            raise serializers.ValidationError({
                'student': 'This student is unavailable.',
            }) from exc

        if student.monthly_fee is None:
            raise serializers.ValidationError({
                'student': 'Set the student monthly_fee before recording payments.',
            })

        cycle_number = (
            (due_date.year - student.joining_date.year) * 12
            + due_date.month
            - student.joining_date.month
        )
        if (
            cycle_number < 1
            or monthly_due_date(student.joining_date, cycle_number) != due_date
        ):
            raise serializers.ValidationError({
                'due_date': 'Choose a monthly due date calculated from the joining date.',
            })

        existing_payments = Payment.objects.select_for_update().filter(
            owner=student.owner,
            student=student,
            due_date=due_date,
        )
        already_paid = sum(
            existing_payments.values_list('amount', flat=True),
            Decimal('0.00'),
        )
        if already_paid + attrs['amount'] > student.monthly_fee:
            raise serializers.ValidationError({
                'amount': 'Payment exceeds the remaining balance for this due date.',
            })

        attrs['student'] = student
        return attrs
