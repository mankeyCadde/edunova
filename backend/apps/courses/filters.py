"""Catalog filters (Phase 4). Parameter names and values match courses.html / catalog.js:

    ?search=  &category=web&category=data (or category=web,data)  &level=Beginner
    &minRating=4.5  &featured=true  &instructor=<id>
    &sort=popular|rating|newest  &page=  &pageSize=

Invalid values are rejected with 400 (never silently ignored).
Every course is free (U137): there is no price filter or price sort.
"""
import django_filters
from django.db.models import F

from .models import Course

SORTS = {
    "popular": ("-students_count", "-published_at", "-id"),
    "rating": (F("rating_avg").desc(nulls_last=True), "-rating_count", "-id"),
    "newest": ("-published_at", "-id"),
}


class CommaMultipleFilter(django_filters.BaseInFilter, django_filters.CharFilter):
    """category=web,data — and repeated parameters category=web&category=data are merged."""

    def filter(self, qs, value):
        return super().filter(qs, [v.strip() for v in value if v.strip()] if value else value)


class CourseFilter(django_filters.FilterSet):
    category = CommaMultipleFilter(field_name="category__slug", lookup_expr="in")
    level = django_filters.MultipleChoiceFilter(choices=Course.Level.choices)
    minRating = django_filters.NumberFilter(field_name="rating_avg", lookup_expr="gte", min_value=0, max_value=5)
    featured = django_filters.BooleanFilter(field_name="is_featured")
    instructor = django_filters.NumberFilter(field_name="instructor_id")
    sort = django_filters.ChoiceFilter(choices=[(k, k) for k in SORTS], method="filter_sort")

    class Meta:
        model = Course
        fields = []

    def __init__(self, data=None, *args, **kwargs):
        # Merge repeated ?category=a&category=b into one comma list for the "in" filter.
        if data is not None and hasattr(data, "getlist") and len(data.getlist("category")) > 1:
            data = data.copy()
            data["category"] = ",".join(data.getlist("category"))
        super().__init__(data, *args, **kwargs)

    def filter_sort(self, qs, name, value):
        return qs.order_by(*SORTS[value])

    @property
    def qs(self):
        qs = super().qs
        if not self.form.cleaned_data.get("sort"):
            qs = qs.order_by(*SORTS["popular"])  # the catalog's default sort option
        return qs
