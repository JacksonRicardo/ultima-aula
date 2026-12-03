from django.contrib import admin
from .models import Draw, Participant, RosterPerson


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Participant)
class ParticipantAdmin(ReadOnlyAdmin):
    list_display = ['slot', 'name', 'masked_cpf', 'telefone', 'created_at']
    search_fields = ['name']

    @admin.display(description='Telefone')
    def telefone(self, obj):
        return obj.formatted_phone or '—'


@admin.register(Draw)
class DrawAdmin(ReadOnlyAdmin):
    list_display = ['number', 'winner', 'created_at', 'performed_by']


@admin.register(RosterPerson)
class RosterPersonAdmin(ReadOnlyAdmin):
    list_display = ['name', 'imported_at']
    search_fields = ['name']
