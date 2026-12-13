"""Course management API (Phase 6), mounted at /api/v1/manage/. See views_manage.py."""
from django.urls import path

from . import views_manage as v

urlpatterns = [
    path("courses/", v.ManageCourseListView.as_view(), name="manage-courses"),
    path("courses/<int:pk>/", v.ManageCourseDetailView.as_view(), name="manage-course"),
    path("courses/<int:pk>/curriculum/", v.ManageCurriculumView.as_view(), name="manage-curriculum"),
    path("courses/<int:pk>/thumbnail/", v.ManageThumbnailView.as_view(), name="manage-thumbnail"),
    path("courses/<int:pk>/revision-thumbnail/", v.RevisionThumbnailView.as_view(), name="manage-revision-thumbnail"),
    path("courses/<int:pk>/modules/", v.ManageModuleCreateView.as_view(), name="manage-module-create"),
    path("courses/<int:pk>/modules/reorder/", v.ManageModuleReorderView.as_view(), name="manage-module-reorder"),
    path("courses/<int:pk>/pending-materials/", v.PendingMaterialView.as_view(), name="manage-pending-material"),
    path("courses/<int:pk>/<str:action>/", v.ManageCourseActionView.as_view(), name="manage-course-action"),
    path("modules/<int:pk>/", v.ManageModuleDetailView.as_view(), name="manage-module"),
    path("modules/<int:pk>/lessons/", v.ManageLessonCreateView.as_view(), name="manage-lesson-create"),
    path("modules/<int:pk>/lessons/reorder/", v.ManageLessonReorderView.as_view(), name="manage-lesson-reorder"),
    path("lessons/<int:pk>/", v.ManageLessonDetailView.as_view(), name="manage-lesson"),
    path("lessons/<int:pk>/resources/", v.ManageResourceCreateView.as_view(), name="manage-resource-create"),
    path("resources/<int:pk>/", v.ManageResourceDetailView.as_view(), name="manage-resource"),
]
