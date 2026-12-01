from io import BytesIO
from xml.sax.saxutils import escape

from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.utils.text import slugify
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from inscripciones.models import Asistencia, Inscripcion
from torneos.models import Partido, PartidoEliminatoria, PartidoEquipo
from usuarios.decorators import roles_permitidos
from usuarios.models import Usuario

from .models import Actividad


@roles_permitidos(Usuario.Rol.ORGANIZADOR)
def panel_reportes_organizador(request):
    actividades = Actividad.objects.filter(
        organizador=request.user,
    )
    return render(
        request,
        "actividades/reportes_organizador.html",
        {"actividades": actividades},
    )


def _nombre_participante(usuario):
    return usuario.get_full_name().strip() or "Nombre no indicado"


def _parrafo(texto, estilo):
    return Paragraph(escape(str(texto)), estilo)


def _tabla(datos, anchos):
    tabla = Table(
        datos,
        colWidths=anchos,
        repeatRows=1,
        hAlign="LEFT",
    )
    tabla.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334155")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return tabla


def _fecha_local(fecha):
    return timezone.localtime(fecha).strftime("%d/%m/%Y %H:%M")


@roles_permitidos(Usuario.Rol.ORGANIZADOR)
def descargar_reporte_pdf(request, actividad_id):
    actividad = get_object_or_404(
        Actividad,
        pk=actividad_id,
        organizador=request.user,
    )
    inscripciones = list(
        Inscripcion.objects.filter(actividad=actividad)
        .select_related("participante", "pago")
        .order_by("fecha_inscripcion", "pk")
    )
    asistencias = dict(
        Asistencia.objects.filter(
            inscripcion__actividad=actividad,
        ).values_list("inscripcion_id", "fecha_registro")
    )

    buffer = BytesIO()
    documento = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        rightMargin=15 * mm,
        leftMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
        title=f"Reporte de {actividad.nombre}",
        pageCompression=0,
    )
    estilos = getSampleStyleSheet()
    estilo_titulo = ParagraphStyle(
        "TituloReporte",
        parent=estilos["Title"],
        alignment=TA_CENTER,
        textColor=colors.HexColor("#0f172a"),
        spaceAfter=8,
    )
    estilo_seccion = ParagraphStyle(
        "SeccionReporte",
        parent=estilos["Heading2"],
        textColor=colors.HexColor("#0f172a"),
        spaceBefore=12,
        spaceAfter=6,
    )
    estilo_celda = ParagraphStyle(
        "CeldaReporte",
        parent=estilos["BodyText"],
        fontSize=7.5,
        leading=9,
        spaceAfter=0,
    )
    estilo_encabezado = ParagraphStyle(
        "EncabezadoReporte",
        parent=estilo_celda,
        textColor=colors.white,
        fontName="Helvetica-Bold",
    )
    historia = [
        _parrafo("Reporte de actividad", estilo_titulo),
        _parrafo(f"Actividad: {actividad.nombre}", estilos["BodyText"]),
        _parrafo(
            f"Tipo: {actividad.get_tipo_display()} "
            f" | Estado: {actividad.get_estado_display()}",
            estilos["BodyText"],
        ),
        _parrafo(
            f"Inicio: {_fecha_local(actividad.fecha_inicio)} "
            f" | Finalización: {_fecha_local(actividad.fecha_fin)}",
            estilos["BodyText"],
        ),
        _parrafo(
            f"Inscripciones: {len(inscripciones)} "
            f" | Confirmadas: {sum(i.estado == Inscripcion.Estado.CONFIRMADA for i in inscripciones)} "
            f" | Asistencias validadas: {len(asistencias)}",
            estilos["BodyText"],
        ),
        Spacer(1, 8),
        _parrafo("Participantes e inscripciones", estilo_seccion),
    ]

    if inscripciones:
        filas = [[
            _parrafo(texto, estilo_encabezado)
            for texto in ("#", "Nombre", "Inscripción", "Pago / método", "Validación QR", "Fecha de inscripción")
        ]]
        for numero, inscripcion in enumerate(inscripciones, start=1):
            pago = inscripcion.pago_actual
            if pago is None:
                informacion_pago = (
                    "Sin costo" if actividad.costo == 0 else "Sin pago registrado"
                )
            else:
                metodo = pago.get_metodo_display() if pago.metodo else "No indicado"
                informacion_pago = (
                    f"{metodo} - {pago.get_estado_display()} - ${pago.monto:.2f}"
                )

            fecha_asistencia = asistencias.get(inscripcion.pk)
            validacion_qr = (
                f"Validado ({_fecha_local(fecha_asistencia)})"
                if fecha_asistencia
                else "Pendiente"
            )
            celdas = (
                numero,
                _nombre_participante(inscripcion.participante),
                inscripcion.get_estado_display(),
                informacion_pago,
                validacion_qr,
                _fecha_local(inscripcion.fecha_inscripcion),
            )
            filas.append([_parrafo(valor, estilo_celda) for valor in celdas])

        historia.append(_tabla(
            filas,
            [10 * mm, 48 * mm, 27 * mm, 49 * mm, 48 * mm, 48 * mm],
        ))
    else:
        historia.append(_parrafo("No hay usuarios registrados en esta actividad.", estilos["BodyText"]))

    if actividad.tipo == Actividad.Tipo.TORNEO:
        historia.extend([
            _parrafo("Resultados de partidos", estilo_seccion),
        ])
        partidos_individuales = list(
            Partido.objects.filter(torneo=actividad)
            .select_related("participante_a", "participante_b")
        )
        partidos_equipos = list(
            PartidoEquipo.objects.filter(torneo=actividad)
            .select_related("equipo_a", "equipo_b")
        )
        partidos_eliminatoria = list(
            PartidoEliminatoria.objects.filter(torneo=actividad)
            .select_related(
                "participante_a",
                "participante_b",
                "equipo_a",
                "equipo_b",
            )
        )
        filas_partidos = [[
            _parrafo(texto, estilo_encabezado)
            for texto in ("Modalidad", "Ronda", "Participantes / equipos", "Marcador", "Estado", "Fecha")
        ]]
        for partido in partidos_individuales:
            marcador = (
                f"{partido.marcador_a} - {partido.marcador_b}"
                if partido.marcador_a is not None
                else "Pendiente"
            )
            datos = (
                "Individual",
                partido.ronda or "-",
                f"{_nombre_participante(partido.participante_a)} vs "
                f"{_nombre_participante(partido.participante_b)}",
                marcador,
                partido.get_estado_display(),
                _fecha_local(partido.fecha_hora),
            )
            filas_partidos.append([_parrafo(valor, estilo_celda) for valor in datos])

        for partido in partidos_equipos:
            marcador = (
                f"{partido.marcador_a} - {partido.marcador_b}"
                if partido.marcador_a is not None
                else "Pendiente"
            )
            datos = (
                "Equipos",
                partido.ronda or "-",
                f"{partido.equipo_a.nombre} vs {partido.equipo_b.nombre}",
                marcador,
                partido.get_estado_display(),
                _fecha_local(partido.fecha_hora),
            )
            filas_partidos.append([_parrafo(valor, estilo_celda) for valor in datos])

        for partido in partidos_eliminatoria:
            marcador = (
                f"{partido.marcador_a} - {partido.marcador_b}"
                if partido.marcador_a is not None
                else "Pendiente"
            )
            participante_a = partido.competidor_a_nombre or "Libre"
            participante_b = partido.competidor_b_nombre or "Libre"
            estado = (
                "Descanso"
                if partido.ganador and partido.estado != PartidoEliminatoria.Estado.JUGADO
                else partido.get_estado_display()
            )
            datos = (
                f"Eliminatoria {partido.get_modalidad_display().lower()}",
                f"Ronda {partido.ronda_numero}",
                f"{participante_a} vs {participante_b}",
                marcador,
                estado,
                "-",
            )
            filas_partidos.append([_parrafo(valor, estilo_celda) for valor in datos])

        if len(filas_partidos) > 1:
            historia.append(_tabla(
                filas_partidos,
                [25 * mm, 30 * mm, 85 * mm, 25 * mm, 35 * mm, 40 * mm],
            ))
        else:
            historia.append(_parrafo("Este torneo todavía no tiene partidos programados.", estilos["BodyText"]))

    historia.append(Spacer(1, 10))
    historia.append(_parrafo(
        f"Reporte generado el {_fecha_local(timezone.now())}.",
        estilos["Italic"],
    ))
    documento.build(historia)

    respuesta = HttpResponse(buffer.getvalue(), content_type="application/pdf")
    nombre = slugify(actividad.nombre) or "actividad"
    respuesta["Content-Disposition"] = (
        f'attachment; filename="reporte-{nombre}-{actividad.pk}.pdf"'
    )
    return respuesta
