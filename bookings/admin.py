from django.contrib import admin

from bookings.models import Booking, LibraryTable

admin.site.register(LibraryTable)
admin.site.register(Booking)
