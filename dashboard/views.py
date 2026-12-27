from datetime import datetime, timedelta
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from bookings.models import Booking, LibraryTable
from payments.models import Payment
from students.billing import monthly_due_date
from students.models import Student


class DashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        owner = request.user
        today = timezone.localdate()
        now = timezone.localtime().time().replace(tzinfo=None)
        total_tables = LibraryTable.objects.filter(owner=owner).count()
        occupied_table_ids = self._occupied_tables(owner, today, now)
        outstanding_dues, students_with_dues = self._outstanding_dues(owner, today)
        monthly_collection = self._monthly_collection(owner, today)

        return Response({
            'as_of': today.isoformat(),
            'total_students': Student.objects.filter(owner=owner).count(),
            'total_tables': total_tables,
            'free_seats': max(total_tables - len(occupied_table_ids), 0),
            'outstanding_dues': str(outstanding_dues.quantize(Decimal('0.01'))),
            'students_with_dues': students_with_dues,
            'monthly_collection': str(monthly_collection.quantize(Decimal('0.01'))),
            'collection_month': today.strftime('%Y-%m'),
        })

    @staticmethod
    def _occupied_tables(owner, today, now):
        now_datetime = datetime.combine(today, now)
        occupied = set()
        bookings = Booking.objects.filter(
            owner=owner,
            booking_date=today,
        ).only(
            'table_id',
            'full_day',
            'start_time',
            'duration_hours',
        )
        for booking in bookings:
            if booking.full_day:
                occupied.add(booking.table_id)
                continue
            start = datetime.combine(today, booking.start_time)
            end = start + timedelta(
                microseconds=int(booking.duration_hours * Decimal(3_600_000_000)),
            )
            if start <= now_datetime < end:
                occupied.add(booking.table_id)
        return occupied

    @staticmethod
    def _outstanding_dues(owner, today):
        payments = Payment.objects.filter(
            owner=owner,
            due_date__lte=today,
        ).values('student_id', 'due_date').annotate(
            total_paid=Sum('amount'),
        )
        paid_by_cycle = {
            (payment['student_id'], payment['due_date']): payment['total_paid']
            for payment in payments
        }

        total_dues = Decimal('0.00')
        students_with_dues = 0
        students = Student.objects.filter(
            owner=owner,
            monthly_fee__isnull=False,
        ).only('id', 'joining_date', 'monthly_fee')
        for student in students:
            cycle = 1
            student_due = Decimal('0.00')
            while True:
                due_date = monthly_due_date(student.joining_date, cycle)
                if due_date > today:
                    break
                paid = paid_by_cycle.get(
                    (student.pk, due_date),
                    Decimal('0.00'),
                )
                student_due += max(student.monthly_fee - paid, Decimal('0.00'))
                cycle += 1
            if student_due > 0:
                students_with_dues += 1
                total_dues += student_due
        return total_dues, students_with_dues

    @staticmethod
    def _monthly_collection(owner, today):
        month_start = today.replace(day=1)
        result = Payment.objects.filter(
            owner=owner,
            paid_on__gte=month_start,
            paid_on__lte=today,
        ).aggregate(total=Sum('amount'))
        return result['total'] or Decimal('0.00')
