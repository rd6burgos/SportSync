from django.urls import path

from . import comprobantes, views

app_name = "inscripciones"

urlpatterns = [
    path("actividad/<int:actividad_id>/escanear/", views.escanear_qr, name="escanear_qr"),
    path("actividad/<int:actividad_id>/validar-qr/", views.validar_qr, name="validar_qr"),
    path("pagos/", views.panel_pagos, name="panel_pagos"),
    path("pagos/<int:pago_id>/estado/", views.cambiar_estado_pago, name="cambiar_estado_pago"),
    path("<int:actividad_id>/inscribirse/", views.inscribirse, name="inscribirse"),
    path(
        "<int:inscripcion_id>/comprobante/pdf/",
        comprobantes.descargar_comprobante_pdf,
        name="descargar_comprobante_pdf",
    ),
    path("<int:inscripcion_id>/comprobante/", views.comprobante_pago, name="comprobante"),
    path("<int:inscripcion_id>/", views.detalle_inscripcion, name="detalle"),
    path("<int:inscripcion_id>/cancelar/", views.cancelar_inscripcion, name="cancelar"),
    path("pagos/<int:pago_id>/paypal/crear/", views.paypal_crear_orden, name="paypal_crear_orden"),
    path("pagos/<int:pago_id>/paypal/capturar/", views.paypal_capturar_orden, name="paypal_capturar_orden"),
]