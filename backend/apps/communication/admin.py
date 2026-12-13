"""Back-office views (read-only). Private messages are deliberately not shown in the Django admin."""
from django.contrib import admin

from .models import Announcement, DiscussionReply, DiscussionThread, Notification


class ReadOnly(admin.ModelAdmin):
    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Announcement)
class AnnouncementAdmin(ReadOnly):
    list_display = ("title", "author_name", "course", "priority", "publish_at", "delivered_at", "recipients_count")
    list_filter = ("priority",)
    search_fields = ("title", "author_name")


@admin.register(Notification)
class NotificationAdmin(ReadOnly):
    list_display = ("recipient", "type", "target_title", "is_read", "created_at")
    list_filter = ("type", "is_read")
    search_fields = ("recipient__email", "key")


class ReplyInline(admin.TabularInline):
    model = DiscussionReply
    extra = 0
    can_delete = False
    readonly_fields = ("author", "body", "is_instructor", "created_at")


@admin.register(DiscussionThread)
class ThreadAdmin(ReadOnly):
    list_display = ("lesson", "author", "replies_count", "likes_count", "answered_at", "created_at")
    search_fields = ("body", "lesson__title")
    inlines = (ReplyInline,)
