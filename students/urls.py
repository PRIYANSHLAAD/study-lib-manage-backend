from rest_framework.routers import DefaultRouter

from students.document_views import StudentDocumentViewSet
from students.views import StudentViewSet

router = DefaultRouter()
router.register('students', StudentViewSet, basename='student')
router.register('student-documents', StudentDocumentViewSet, basename='student-document')

urlpatterns = router.urls
