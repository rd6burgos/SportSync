from django.urls import path

from . import views


app_name = "mensajeria"

urlpatterns = [
    path("", views.bandeja, name="bandeja"),
    path("contactos/agregar/", views.agregar_contacto, name="agregar_contacto"),
    path("chats/abrir/", views.abrir_chat, name="abrir_chat"),
    path(
        "ayuda/nueva/",
        views.nueva_solicitud_ayuda,
        name="nueva_solicitud_ayuda",
    ),
    path(
        "conversacion/<int:conversacion_id>/enviar/",
        views.enviar,
        name="enviar",
    ),
    path(
        "conversacion/<int:conversacion_id>/mensajes-nuevos/",
        views.obtener_mensajes_nuevos,
        name="mensajes_nuevos",
    ),
    path("resenas/guardar/", views.guardar_resena, name="guardar_resena"),
]
