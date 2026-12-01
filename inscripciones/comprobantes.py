from io import BytesIO
from xml.sax.saxutils import escape

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_safe
from django.contrib.auth.decorators import login_required
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from .models import Pago


@login_required
@require_safe
def descargar_comprobante_pdf(request, inscripcion_id):
    pago = get_object_or_404(
        Pago.objects.select_related(
            "inscripcion__actividad",
            "inscripcion__participante",
        ),
        inscripcion_id=inscripcion_id,
        inscripcion__participante=request.user,
    )
    actividad = pago.inscripcion.actividad
    nombre_participante = (
        pago.inscripcion.participante.get_full_name().strip()
        or "Nombre no indicado"
    )

    buffer = BytesIO()
    documento = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=22 * mm,
        leftMargin=22 * mm,
        topMargin=22 * mm,
        bottomMargin=22 * mm,
        title=f"Comprobante de pago - {actividad.nombre}",
        pageCompression=0,
    )
    estilos = getSampleStyleSheet()
    estilo_titulo = ParagraphStyle(
        "TituloComprobante",
        parent=estilos["Title"],
        textColor=colors.HexColor("#78350f"),
        spaceAfter=18,
    )
    estilo_dato = ParagraphStyle(
        "DatoComprobante",
        parent=estilos["BodyText"],
        leading=18,
        spaceAfter=8,
    )

    def linea(etiqueta, valor):
        return Paragraph(
            f"<b>{escape(etiqueta)}:</b> {escape(str(valor))}",
            estilo_dato,
        )

    metodo = pago.get_metodo_display() if pago.metodo else "Pendiente de definir"
    fecha_pago = (
        timezone.localtime(pago.fecha_pago).strftime("%d/%m/%Y %H:%M")
        if pago.fecha_pago
        else "Aún no registrado"
    )
    contenido = [
        Paragraph("Comprobante de pago", estilo_titulo),
        linea("Actividad", actividad.nombre),
        linea("Participante", nombre_participante),
        linea("Fecha de la actividad", timezone.localtime(
            actividad.fecha_inicio
        ).strftime("%d/%m/%Y %H:%M")),
        linea("Monto", f"${pago.monto:.2f}"),
        linea("Método de pago", metodo),
        linea("Estado", pago.get_estado_display()),
        linea("Fecha de registro", timezone.localtime(
            pago.fecha_creacion
        ).strftime("%d/%m/%Y %H:%M")),
        linea("Fecha de pago", fecha_pago),
    ]
    if pago.paypal_capture_id:
        contenido.extend([
            Spacer(1, 4 * mm),
            linea("Referencia de transacción", pago.paypal_capture_id),
        ])

    documento.build(contenido)

    respuesta = HttpResponse(buffer.getvalue(), content_type="application/pdf")
    nombre = slugify(actividad.nombre) or "actividad"
    respuesta["Content-Disposition"] = (
        f'attachment; filename="comprobante-{nombre}-{pago.pk}.pdf"'
    )
    return respuesta
