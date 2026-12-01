from django.urls import path

from . import reportes, views, vistas_publicas


app_name = "actividades"

urlpatterns = [
    path("mis-actividades/", vistas_publicas.mis_actividades, name="mis_actividades"),
    
    path( "mi-panel/", views.panel_actividades_organizador,name="panel_actividades_organizador",),
    path("reportes/", reportes.panel_reportes_organizador, name="reportes_organizador"),
    path(
        "reportes/<int:actividad_id>/pdf/",
        reportes.descargar_reporte_pdf,
        name="descargar_reporte_pdf",
    ),
    path("crear/",views.crear_actividad, name="crear_actividad",),
    path(
 "<int:actividad_id>/editar/", views.editar_actividad, name="editar_actividad",),
    path("<int:actividad_id>/cambiar-estado/", views.cambiar_estado_actividad,name="cambiar_estado_actividad",),
    path(
  "calendario/", vistas_publicas.calendario_publico,name="calendario_publico", ),
    path( "<int:actividad_id>/detalle/",vistas_publicas.detalle_publico,name="detalle_publico",),
        path("", vistas_publicas.catalogo, name="catalogo"),
]