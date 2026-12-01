from django.db.models import Avg, Count, Q
import calendar
from datetime import date, datetime, time, timedelta
from urllib.parse import urlencode

from django.shortcuts import get_object_or_404, render
from django.contrib.auth.decorators import login_required
from django.utils import timezone
from django.views.decorators.http import require_safe

from .models import Actividad
from mensajeria.models import ResenaOrganizador


ESTADOS_PUBLICOS = (

    Actividad.Estado.PUBLICADA,
    Actividad.Estado.INSCRIPCION_CERRADA,
    Actividad.Estado.EN_CURSO,

)

MESES = (
    "",
    "Enero",
    "Febrero",
    "Marzo",
    "Abril",
    "Mayo",
    "Junio",
    "Julio",
    "Agosto",
    "Septiembre",
    "Octubre",
    "Noviembre",
    "Diciembre",
)


def actividades_publicas():
    return Actividad.objects.filter(
        estado__in=ESTADOS_PUBLICOS,
    )


def leer_entero(valor, predeterminado, minimo, maximo):
    try:
        numero = int(valor)
    except (TypeError, ValueError):
        return predeterminado

    if minimo <= numero <= maximo:
        return numero

    return predeterminado


















@require_safe
def calendario_publico(request):
    hoy = timezone.localdate()

    anio = leer_entero(
        request.GET.get("anio"),
        hoy.year,
        1901,
        2099,
    )

    mes = leer_entero(
        request.GET.get("mes"),
        hoy.month,
        1,
        12,
    )

    deporte = request.GET.get("deporte", "").strip()[:100]
    ubicacion = request.GET.get("ubicacion", "").strip()[:250]
    tipo = request.GET.get("tipo", "").strip()

    if tipo not in Actividad.Tipo.values:
        tipo = ""

    calendario = calendar.Calendar(firstweekday=0)
    semanas_fechas = calendario.monthdatescalendar(anio, mes)

    primer_dia_visible = semanas_fechas[0][0]
    ultimo_dia_visible = semanas_fechas[-1][-1]

    zona = timezone.get_current_timezone()

    inicio_visible = timezone.make_aware(
        datetime.combine(primer_dia_visible, time.min),
        zona,
    )

    fin_visible = timezone.make_aware(
        datetime.combine(
            ultimo_dia_visible + timedelta(days=1),
            time.min,
        ),
        zona,
    )

    # Incluye las actividades que se superponen con el calendario.
    actividades = actividades_publicas().filter(
        fecha_inicio__lt=fin_visible,
        fecha_fin__gt=inicio_visible,
    )

    if deporte:
        actividades = actividades.filter(
            deporte__icontains=deporte,
        )

    if ubicacion:
        actividades = actividades.filter(
            ubicacion__icontains=ubicacion,
        )

    if tipo:
        actividades = actividades.filter(tipo=tipo)

    actividades = list(
        actividades.order_by("fecha_inicio", "pk")
    )

    actividades_por_dia = {
        dia: []
        for semana in semanas_fechas
        for dia in semana
    }

    for actividad in actividades:
        inicio_local = timezone.localtime(
            actividad.fecha_inicio,
            zona,
        )

        # Si termina a medianoche, no ocupa el día siguiente.
        fin_local = timezone.localtime(
            actividad.fecha_fin - timedelta(microseconds=1),
            zona,
        )

        primer_dia = max(
            inicio_local.date(),
            primer_dia_visible,
        )

        ultimo_dia = min(
            fin_local.date(),
            ultimo_dia_visible,
        )

        dia = primer_dia

        while dia <= ultimo_dia:
            actividades_por_dia[dia].append({
                "actividad": actividad,
                "comienza": dia == inicio_local.date(),
            })

            dia += timedelta(days=1)

    semanas = []

    for semana in semanas_fechas:
        semanas.append([
            {
                "fecha": dia,
                "es_mes_actual": dia.month == mes,
                "es_hoy": dia == hoy,
                "eventos": actividades_por_dia[dia],
            }
            for dia in semana
        ])

    primer_dia_mes = date(anio, mes, 1)
    mes_anterior = primer_dia_mes - timedelta(days=1)

    mes_siguiente = (
        primer_dia_mes
        + timedelta(days=calendar.monthrange(anio, mes)[1])
    )

    filtros = {
        "deporte": deporte,
        "ubicacion": ubicacion,
        "tipo": tipo,
    }

    def consulta_para(fecha):
        return urlencode({
            **filtros,
            "anio": fecha.year,
            "mes": fecha.month,
        })

    consulta_anterior = None
    consulta_siguiente = None

    if mes_anterior.year >= 1901:
        consulta_anterior = consulta_para(mes_anterior)

    if mes_siguiente.year <= 2099:
        consulta_siguiente = consulta_para(mes_siguiente)

    contexto = {
        "semanas": semanas,
        "dias_semana": (
            "Lunes",
            "Martes",
            "Miércoles",
            "Jueves",
            "Viernes",
            "Sábado",
            "Domingo",
        ),
        "mes": mes,
        "anio": anio,
        "nombre_mes": MESES[mes],
        "meses": [
            (numero, MESES[numero])
            for numero in range(1, 13)
        ],
        "tipos": Actividad.Tipo.choices,
        "filtros": filtros,
        "consulta_anterior": consulta_anterior,
        "consulta_siguiente": consulta_siguiente,
        "consulta_hoy": consulta_para(hoy),
        "consulta_limpiar": urlencode({
            "anio": anio,
            "mes": mes,
        }),
        "total_actividades": len(actividades),
    }

    return render(
        request,
        "actividades/calendario_publico.html",
        contexto,
    )




@require_safe
def detalle_publico(request, actividad_id):
    actividades_visibles = actividades_publicas()
    if request.user.is_authenticated:
        actividades_visibles = Actividad.objects.filter(
            Q(estado__in=ESTADOS_PUBLICOS)
            | Q(organizador=request.user)
            | Q(
                inscripciones__participante=request.user,
                inscripciones__estado="confirmada",
            )
        ).distinct()

    actividad = get_object_or_404(
        actividades_visibles,
        pk=actividad_id,
    )

    inicio_local = timezone.localtime(actividad.fecha_inicio)

    consulta_calendario = urlencode({
        "anio": inicio_local.year,
        "mes": inicio_local.month,
    })

    disponibles = actividad.cupos_disponibles()
    resumen_resenas = ResenaOrganizador.objects.filter(
        organizador_id=actividad.organizador_id
    ).aggregate(
        promedio=Avg("estrellas"),
        cantidad=Count("pk"),
    )
    inscripcion = None

    if request.user.is_authenticated:
        inscripcion = (
            request.user.inscripciones
            .filter(actividad=actividad)
            .exclude(estado="cancelada")
            .first()
        )
    pago = inscripcion.pago_actual if inscripcion else None

    # Qué debe ofrecer la página a este visitante.
    # Una inscripción existente tiene prioridad sobre el estado de la actividad:
    # aunque esté en curso o tenga cerradas las inscripciones, el participante
    # debe poder consultar su inscripción y su QR. Esto NO habilita nuevas
    # inscripciones; esa posibilidad sigue limitada al estado PUBLICADA.
    if actividad.estado == Actividad.Estado.CANCELADA:
        accion = "organizador" if actividad.organizador_id == request.user.pk else "cerrada"
    elif not request.user.is_authenticated:
        accion = "anonimo" if actividad.estado == Actividad.Estado.PUBLICADA else "cerrada"
    elif actividad.organizador_id == request.user.pk:
        accion = "organizador"
    elif inscripcion:
        accion = "inscrito"
    elif actividad.estado != Actividad.Estado.PUBLICADA:
        accion = "cerrada"
    elif disponibles == 0:
        accion = "sin_cupo"
    else:
        accion = "disponible"

    return render(
        request,
        "actividades/detalle_publico.html",
        {
            "actividad": actividad,
            "consulta_calendario": consulta_calendario,
            "disponibles": disponibles,
            "inscripcion": inscripcion,
            "pago": pago,
            "accion": accion,
            "promedio_resenas": resumen_resenas["promedio"],
            "cantidad_resenas": resumen_resenas["cantidad"],
        },
    )








@require_safe
def catalogo(request):
    busqueda = request.GET.get("q", "").strip()[:100]
    deporte = request.GET.get("deporte", "").strip()[:100]

    # Solo actividades que todavía aceptan inscripciones.
    base = Actividad.objects.filter(
        estado=Actividad.Estado.PUBLICADA,
        fecha_fin__gt=timezone.now(),
    )

    deportes = sorted(
        {d.strip() for d in base.values_list("deporte", flat=True)},
        key=str.casefold,
    )

    actividades = base.select_related("organizador").annotate(
        ocupados=Count(
            "inscripciones",
            filter=Q(inscripciones__estado="confirmada"),
        ),
    )

    if busqueda:
        actividades = actividades.filter(
            Q(nombre__icontains=busqueda)
            | Q(deporte__icontains=busqueda)
            | Q(ubicacion__icontains=busqueda)
        )

    if deporte:
        actividades = actividades.filter(deporte__iexact=deporte)


    # Agrupa por deporte sin distinguir mayúsculas ("Futbol" = "futbol").
    grupos = {}

    for actividad in actividades.order_by("fecha_inicio", "pk"):
        actividad.disponibles = max(
            actividad.cupo_maximo - actividad.ocupados,
            0,
        )
        clave = actividad.deporte.strip().casefold()
        grupos.setdefault(
            clave,
            {"deporte": actividad.deporte.strip(), "actividades": []},
        )["actividades"].append(actividad)

    grupos_ordenados = [grupos[c] for c in sorted(grupos)]

    return render(
        request,
        "actividades/catalogo.html",
        {
            "grupos": grupos_ordenados,
            "deportes": deportes,
            "busqueda": busqueda,
            "deporte": deporte,
            "total": sum(len(g["actividades"]) for g in grupos_ordenados),
        },
    )




























@login_required
@require_safe
def mis_actividades(request):
    from inscripciones.models import Inscripcion

    vista = request.GET.get("vista", "inscritas")
    if vista not in {"inscritas", "organizadas"}:
        vista = "inscritas"

    # Conserva los enlaces anteriores mientras la página usa las nuevas pestañas.
    seccion_anterior = request.GET.get("seccion")
    if not request.GET.get("vista") and seccion_anterior in {
        "organizadas",
        "historicas",
    }:
        vista = "organizadas"

    inscripciones = Inscripcion.objects.filter(
        participante=request.user, estado=Inscripcion.Estado.CONFIRMADA
    )
    participadas = Actividad.objects.filter(inscripciones__in=inscripciones).distinct()

    if vista == "organizadas":
        actividades = Actividad.objects.filter(organizador=request.user)
        titulo = "Actividades creadas por mí"
        definiciones_grupos = (
            ("En curso", (Actividad.Estado.EN_CURSO,)),
            (
                "Próximas",
                (
                    Actividad.Estado.BORRADOR,
                    Actividad.Estado.PUBLICADA,
                    Actividad.Estado.INSCRIPCION_CERRADA,
                ),
            ),
            ("Canceladas", (Actividad.Estado.CANCELADA,)),
            ("Finalizadas", (Actividad.Estado.FINALIZADA,)),
        )
    else:
        definiciones_grupos = (
            ("En curso", (Actividad.Estado.EN_CURSO,)),
            (
                "Inscrito",
                (
                    Actividad.Estado.PUBLICADA,
                    Actividad.Estado.INSCRIPCION_CERRADA,
                ),
            ),
            ("Canceladas", (Actividad.Estado.CANCELADA,)),
            ("Finalizadas", (Actividad.Estado.FINALIZADA,)),
        )
        titulo = "Actividades en las que estoy inscrito"
        actividades = participadas.select_related("organizador").order_by(
            "-fecha_inicio"
        )

    base_actividades = (
        actividades if vista == "organizadas" else participadas
    )
    grupos = []
    for titulo_grupo, estados in definiciones_grupos:
        grupo_actividades = (
            base_actividades.filter(estado__in=estados)
            .select_related("organizador")
            .order_by("-fecha_inicio")
        )
        grupos.append({
            "titulo": titulo_grupo,
            "actividades": grupo_actividades,
        })

    return render(request, "actividades/mis_actividades.html", {
        "actividades": actividades,
        "grupos": grupos,
        "vista": vista,
        "titulo": titulo,
    })
