"""File storages.

private_storage: files that must only be served by permission-checked views (lesson resources
from Phase 4, assignment submissions from Phase 9). Django can never build a public link to them:
PrivateFileSystemStorage.url() always raises (note: a plain FileSystemStorage(base_url=None) would
silently fall back to MEDIA_URL). Its folder, settings.PRIVATE_MEDIA_ROOT, is never URL-mapped.
"""
from django.conf import settings
from django.core.files.storage import FileSystemStorage


class PrivateFileSystemStorage(FileSystemStorage):
    def url(self, name):
        raise ValueError("Private files have no public URL; serve them through a permission-checked view.")


def private_storage():
    """Callable storage (resolved at runtime), so migrations don't hard-code a path."""
    return PrivateFileSystemStorage(location=settings.PRIVATE_MEDIA_ROOT)
