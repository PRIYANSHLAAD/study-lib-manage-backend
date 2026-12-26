from calendar import monthrange
from datetime import date
from decimal import Decimal

from django.utils import timezone


def monthly_due_date(joining_date, cycle_number):
    if cycle_number < 1:
        raise ValueError('cycle_number must be at least 1')

    month_index = (
        joining_date.year * 12
        + joining_date.month - 1
        + cycle_number
    )
    year, month_zero_based = divmod(month_index, 12)
    month = month_zero_based + 1
    day = min(joining_date.day, monthrange(year, month)[1])
    return date(year, month, day)


def build_billing_summary(student, months=12, as_of=None):
    from payments.models import Payment

    as_of = as_of or timezone.localdate()
    monthly_fee = student.monthly_fee
    payments_by_due_date = {}
    for due_date, amount in Payment.objects.filter(
        owner=student.owner,
        student=student,
    ).values_list('due_date', 'amount'):
        payments_by_due_date[due_date] = (
            payments_by_due_date.get(due_date, Decimal('0.00')) + amount
        )

    month_offset = (
        (as_of.year - student.joining_date.year) * 12
        + as_of.month
        - student.joining_date.month
    )
    latest_cycle = 0
    for cycle_number in range(1, max(1, month_offset + 2)):
        if monthly_due_date(student.joining_date, cycle_number) > as_of:
            break
        latest_cycle = cycle_number

    first_unpaid_cycle = None
    if monthly_fee is not None:
        for cycle_number in range(1, latest_cycle + 1):
            due_date = monthly_due_date(student.joining_date, cycle_number)
            if payments_by_due_date.get(due_date, Decimal('0.00')) < monthly_fee:
                first_unpaid_cycle = cycle_number
                break
    elif latest_cycle:
        first_unpaid_cycle = 1

    start_cycle = first_unpaid_cycle or latest_cycle + 1
    cycles = []
    for cycle_number in range(start_cycle, start_cycle + months):
        due_date = monthly_due_date(student.joining_date, cycle_number)
        paid_amount = payments_by_due_date.get(due_date, Decimal('0.00'))

        if monthly_fee is None:
            balance = None
            state = 'fee_not_set'
        else:
            balance = max(monthly_fee - paid_amount, Decimal('0.00'))
            if balance == 0:
                state = 'paid'
            elif paid_amount > 0 and due_date < as_of:
                state = 'partially_paid_overdue'
            elif paid_amount > 0:
                state = 'partially_paid'
            elif due_date < as_of:
                state = 'overdue'
            elif due_date == as_of:
                state = 'due'
            else:
                state = 'upcoming'

        cycles.append({
            'due_date': due_date.isoformat(),
            'due_amount': str(monthly_fee) if monthly_fee is not None else None,
            'paid_amount': str(paid_amount),
            'balance': str(balance) if balance is not None else None,
            'status': state,
        })

    return {
        'student': student.pk,
        'monthly_fee': str(monthly_fee) if monthly_fee is not None else None,
        'next_due_date': cycles[0]['due_date'],
        'cycles': cycles,
    }
