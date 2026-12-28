"""Long lists are sent one page at a time: ?page=2, or ?page=last."""
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from . import config


class Pages(PageNumberPagination):
    def get_page_size(self, request):
        return config.get("list.page_size")  # set on the admin Settings page

    def get_paginated_response(self, data):
        paginator = self.page.paginator
        return Response({"count": paginator.count, "page": self.page.number,
                         "pages": paginator.num_pages, "results": data})


def paged(request, items, to_data):
    """For views that build their answer by hand: one page of `items`, each turned into data."""
    pages = Pages()
    page = pages.paginate_queryset(items, request)
    return pages.get_paginated_response([to_data(item) for item in page])
