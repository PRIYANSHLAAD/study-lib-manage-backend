from rest_framework.routers import DefaultRouter

from bookings.views import BookingViewSet, LibraryTableViewSet

router = DefaultRouter()
router.register('tables', LibraryTableViewSet, basename='table')
router.register('bookings', BookingViewSet, basename='booking')

urlpatterns = router.urls
