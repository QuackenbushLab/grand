from django.contrib import admin

from .models import Cell, UsageCounter


@admin.register(UsageCounter)
class UsageCounterAdmin(admin.ModelAdmin):
    list_display = ('name', 'count', 'updated_at')
    readonly_fields = ('updated_at',)
