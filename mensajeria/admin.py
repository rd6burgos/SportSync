from django.contrib import admin

from .models import Conversacion, Mensaje, ResenaOrganizador


@admin.register(Conversacion)
class ConversacionAdmin(admin.ModelAdmin):
    list_display = ("participante_a", "participante_b", "creada_en")
    search_fields = (
        "participante_a__first_name",
        "participante_b__first_name",
        "participante_a__email",
        "participante_b__email",
    )
    list_select_related = ("participante_a", "participante_b")


@admin.register(Mensaje)
class MensajeAdmin(admin.ModelAdmin):
    list_display = ("remitente", "conversacion", "enviado_en", "leido_en")
    search_fields = ("contenido", "remitente__email")
    list_filter = ("enviado_en", "leido_en")
    list_select_related = ("remitente", "conversacion")


@admin.register(ResenaOrganizador)
class ResenaOrganizadorAdmin(admin.ModelAdmin):
    list_display = ("organizador", "administrador", "estrellas", "actualizada_en")
    list_filter = ("estrellas", "actualizada_en")
    search_fields = ("organizador__first_name", "organizador__email")
    list_select_related = ("organizador", "administrador")
