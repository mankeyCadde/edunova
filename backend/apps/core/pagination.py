from rest_framework.pagination import PageNumberPagination


class StandardPagination(PageNumberPagination):
    """Lists return {count, next, previous, results}. ?page=2&pageSize=6"""

    page_size = 20
    page_size_query_param = "pageSize"
    max_page_size = 100
