from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST, require_safe

from actividades.models import Actividad
from usuarios.decorators import roles_permitidos
from usuarios.models import Usuario

from .forms import (
    EquipoForm,
    PartidoEliminatoriaForm,
    PartidoEquipoForm,
    PartidoForm,
)
from .models import Equipo, Partido, PartidoEliminatoria, PartidoEquipo
from .servicios import (
    ESTADOS_PARA_PROGRAMAR,
    cancelar_partido,
    cancelar_partido_equipo,
    crear_esquema_eliminatoria,
    crear_partido,
    crear_partido_equipo,
    esquema_eliminatoria,
    etiqueta_marcador,
    guardar_asignacion_eliminatoria,
    guardar_equipo,
    participantes_validos,
    registrar_resultado,
    registrar_resultado_eliminatoria,
    registrar_resultado_equipo,
    tabla_posiciones_individuales,
    tabla_posiciones_equipos,
)


def _torneo_del_organizador(request, actividad_id):
    return get_object_or_404(
        Actividad,
        pk=actividad_id,
        organizador=request.user,
        tipo=Actividad.Tipo.TORNEO,
    )


def _pagina_de_gestion(
    request,
    torneo,
    form,
    equipo_form=None,
    editar_equipo_id=None,
    partido_equipo_form=None,
):
    validos = participantes_validos(torneo)
    ids_validos = set(validos.values_list("pk", flat=True))
    formato = torneo.formato_torneo
    es_liga_individual = formato in (
        Actividad.FormatoTorneo.LEGADO,
        Actividad.FormatoTorneo.LIGA_INDIVIDUAL,
    )
    es_liga_equipos = formato in (
        Actividad.FormatoTorneo.LEGADO,
        Actividad.FormatoTorneo.LIGA_EQUIPOS,
    )
    es_equipos = es_liga_equipos or (
        formato == Actividad.FormatoTorneo.ELIMINATORIA_EQUIPOS
    )
    es_eliminatoria = formato in (
        Actividad.FormatoTorneo.ELIMINATORIA_INDIVIDUAL,
        Actividad.FormatoTorneo.ELIMINATORIA_EQUIPOS,
    )
    puede_editar_equipos = es_equipos and torneo.estado in ESTADOS_PARA_PROGRAMAR
    if formato == Actividad.FormatoTorneo.ELIMINATORIA_EQUIPOS:
        puede_editar_equipos = (
            puede_editar_equipos
            and not torneo.partidos_eliminatoria.exists()
        )

    partidos = (
        list(
            torneo.partidos.select_related(
                "participante_a", "participante_b", "resultado_registrado_por"
            )
        )
        if es_liga_individual
        else []
    )

    for partido in partidos:
        # Un participante pudo cancelar su inscripción después de programarlo.
        partido.valido = (
            partido.participante_a_id in ids_validos
            and partido.participante_b_id in ids_validos
        )

    equipos = []
    if es_equipos:
        for equipo in torneo.equipos.prefetch_related("integrantes"):
            formulario = EquipoForm(torneo=torneo, equipo=equipo)
            if equipo.pk == editar_equipo_id and equipo_form is not None:
                formulario = equipo_form
            equipos.append({"equipo": equipo, "form": formulario})

    partidos_equipos = (
        torneo.partidos_equipos.select_related(
            "equipo_a", "equipo_b", "resultado_registrado_por"
        )
        if es_liga_equipos
        else []
    )
    rondas_eliminatoria = esquema_eliminatoria(torneo) if es_eliminatoria else []
    for ronda in rondas_eliminatoria:
        for partido_eliminatoria in ronda["partidos"]:
            partido_eliminatoria.form = PartidoEliminatoriaForm(
                torneo=torneo,
                partido=partido_eliminatoria,
            )

    return render(
        request,
        "torneos/gestionar_partidos.html",
        {
            "torneo": torneo,
            "form": form,
            "partidos": partidos,
            "total_validos": len(ids_validos),
            "puede_programar": torneo.estado in ESTADOS_PARA_PROGRAMAR,
            "puede_registrar": torneo.estado == Actividad.Estado.EN_CURSO,
            "puede_editar_equipos": puede_editar_equipos,
            "equipos": equipos,
            "editar_equipo_id": editar_equipo_id,
            "equipo_form": equipo_form or EquipoForm(torneo=torneo),
            "partido_equipo_form": partido_equipo_form or PartidoEquipoForm(torneo=torneo),
            "partidos_equipos": partidos_equipos,
            "formato_torneo": formato,
            "es_liga_individual": es_liga_individual,
            "es_liga_equipos": es_liga_equipos,
            "es_equipos": es_equipos,
            "es_eliminatoria": es_eliminatoria,
            "rondas_eliminatoria": rondas_eliminatoria,
        },
    )


@roles_permitidos(Usuario.Rol.ORGANIZADOR)
@require_safe
def gestionar_partidos(request, actividad_id):
    torneo = _torneo_del_organizador(request, actividad_id)

    return _pagina_de_gestion(request, torneo, PartidoForm(torneo=torneo))


@roles_permitidos(Usuario.Rol.ORGANIZADOR)
@require_POST
def crear_partido_vista(request, actividad_id):
    torneo = _torneo_del_organizador(request, actividad_id)
    form = PartidoForm(request.POST, torneo=torneo)

    if form.is_valid():
        try:
            crear_partido(
                torneo.pk,
                request.user,
                form.cleaned_data["participante_a"],
                form.cleaned_data["participante_b"],
                form.cleaned_data["fecha_hora"],
                form.cleaned_data["ronda"],
            )
        except ValidationError as error:
            for mensaje in error.messages:
                form.add_error(None, mensaje)
        else:
            messages.success(request, "Partido programado.")
            return redirect("torneos:gestionar_partidos", actividad_id=torneo.pk)

    return _pagina_de_gestion(request, torneo, form)


@roles_permitidos(Usuario.Rol.ORGANIZADOR)
@require_POST
def registrar_resultado_vista(request, partido_id):
    partido = get_object_or_404(
        Partido, pk=partido_id, torneo__organizador=request.user
    )

    try:
        marcador_a = int(request.POST.get("marcador_a", ""))
        marcador_b = int(request.POST.get("marcador_b", ""))
    except ValueError:
        messages.error(request, "Escribe un marcador numérico para cada participante.")
    else:
        try:
            registrar_resultado(partido.pk, marcador_a, marcador_b, request.user)
        except ValidationError as error:
            for mensaje in error.messages:
                messages.error(request, mensaje)
        else:
            messages.success(request, "Resultado guardado.")

    return redirect("torneos:gestionar_partidos", actividad_id=partido.torneo_id)


@roles_permitidos(Usuario.Rol.ORGANIZADOR)
@require_POST
def cancelar_partido_vista(request, partido_id):
    partido = get_object_or_404(
        Partido, pk=partido_id, torneo__organizador=request.user
    )

    try:
        cancelar_partido(partido.pk, request.user)
    except ValidationError as error:
        for mensaje in error.messages:
            messages.error(request, mensaje)
    else:
        messages.success(request, "Partido cancelado.")

    return redirect("torneos:gestionar_partidos", actividad_id=partido.torneo_id)


@roles_permitidos(Usuario.Rol.ORGANIZADOR)
@require_POST
def guardar_equipo_vista(request, actividad_id):
    torneo = _torneo_del_organizador(request, actividad_id)
    equipo_id = request.POST.get("equipo_id", "").strip()
    equipo = None
    if equipo_id:
        equipo = get_object_or_404(
            Equipo,
            pk=equipo_id,
            torneo=torneo,
        )

    form = EquipoForm(
        request.POST,
        torneo=torneo,
        equipo=equipo,
    )
    if form.is_valid():
        try:
            guardar_equipo(
                torneo.pk,
                request.user,
                form.cleaned_data["nombre"],
                form.cleaned_data["integrantes"],
                equipo_id=equipo.pk if equipo else None,
            )
        except ValidationError as error:
            for mensaje in error.messages:
                form.add_error(None, mensaje)
        else:
            messages.success(
                request,
                "Equipo actualizado." if equipo else "Equipo creado.",
            )
            return redirect("torneos:gestionar_partidos", actividad_id=torneo.pk)

    return _pagina_de_gestion(
        request,
        torneo,
        PartidoForm(torneo=torneo),
        equipo_form=form,
        editar_equipo_id=equipo.pk if equipo else None,
    )


@roles_permitidos(Usuario.Rol.ORGANIZADOR)
@require_POST
def crear_partido_equipo_vista(request, actividad_id):
    torneo = _torneo_del_organizador(request, actividad_id)
    form = PartidoEquipoForm(request.POST, torneo=torneo)

    if form.is_valid():
        try:
            crear_partido_equipo(
                torneo.pk,
                request.user,
                form.cleaned_data["equipo_a"],
                form.cleaned_data["equipo_b"],
                form.cleaned_data["fecha_hora"],
                form.cleaned_data["ronda"],
            )
        except ValidationError as error:
            for mensaje in error.messages:
                form.add_error(None, mensaje)
        else:
            messages.success(request, "Partido entre equipos programado.")
            return redirect("torneos:gestionar_partidos", actividad_id=torneo.pk)

    return _pagina_de_gestion(
        request,
        torneo,
        PartidoForm(torneo=torneo),
        partido_equipo_form=form,
    )


@roles_permitidos(Usuario.Rol.ORGANIZADOR)
@require_POST
def registrar_resultado_equipo_vista(request, partido_id):
    partido = get_object_or_404(
        PartidoEquipo,
        pk=partido_id,
        torneo__organizador=request.user,
    )

    try:
        marcador_a = int(request.POST.get("marcador_a", ""))
        marcador_b = int(request.POST.get("marcador_b", ""))
    except ValueError:
        messages.error(request, "Escribe un marcador numérico para cada equipo.")
    else:
        try:
            registrar_resultado_equipo(
                partido.pk, marcador_a, marcador_b, request.user
            )
        except ValidationError as error:
            for mensaje in error.messages:
                messages.error(request, mensaje)
        else:
            messages.success(request, "Resultado de equipos guardado.")

    return redirect(
        "torneos:gestionar_partidos",
        actividad_id=partido.torneo_id,
    )


@roles_permitidos(Usuario.Rol.ORGANIZADOR)
@require_POST
def cancelar_partido_equipo_vista(request, partido_id):
    partido = get_object_or_404(
        PartidoEquipo,
        pk=partido_id,
        torneo__organizador=request.user,
    )

    try:
        cancelar_partido_equipo(partido.pk, request.user)
    except ValidationError as error:
        for mensaje in error.messages:
            messages.error(request, mensaje)
    else:
        messages.success(request, "Partido entre equipos cancelado.")

    return redirect(
        "torneos:gestionar_partidos",
        actividad_id=partido.torneo_id,
    )


@roles_permitidos(Usuario.Rol.ORGANIZADOR)
@require_POST
def generar_esquema_eliminatoria_vista(request, actividad_id):
    torneo = _torneo_del_organizador(request, actividad_id)
    try:
        crear_esquema_eliminatoria(torneo.pk, request.user)
    except ValidationError as error:
        for mensaje in error.messages:
            messages.error(request, mensaje)
    else:
        messages.success(
            request,
            "Esquema creado. Asigna manualmente los participantes a cada ronda.",
        )
    return redirect("torneos:gestionar_partidos", actividad_id=torneo.pk)


@roles_permitidos(Usuario.Rol.ORGANIZADOR)
@require_POST
def guardar_asignacion_eliminatoria_vista(request, partido_id):
    partido = get_object_or_404(
        PartidoEliminatoria,
        pk=partido_id,
        torneo__organizador=request.user,
    )
    form = PartidoEliminatoriaForm(
        request.POST,
        torneo=partido.torneo,
        partido=partido,
    )
    if not form.is_valid():
        for mensaje in form.errors.get("__all__", []):
            messages.error(request, mensaje)
        for campo in form:
            for mensaje in campo.errors:
                messages.error(request, mensaje)
    else:
        competidor_a = (
            form.cleaned_data.get("participante_a")
            or form.cleaned_data.get("equipo_a")
        )
        competidor_b = (
            form.cleaned_data.get("participante_b")
            or form.cleaned_data.get("equipo_b")
        )
        try:
            guardar_asignacion_eliminatoria(
                partido.pk,
                request.user,
                competidor_a,
                competidor_b,
            )
        except ValidationError as error:
            for mensaje in error.messages:
                messages.error(request, mensaje)
        else:
            messages.success(request, "Participantes de la llave guardados.")
    return redirect(
        "torneos:gestionar_partidos",
        actividad_id=partido.torneo_id,
    )


@roles_permitidos(Usuario.Rol.ORGANIZADOR)
@require_POST
def registrar_resultado_eliminatoria_vista(request, partido_id):
    partido = get_object_or_404(
        PartidoEliminatoria,
        pk=partido_id,
        torneo__organizador=request.user,
    )
    try:
        marcador_a = int(request.POST.get("marcador_a", ""))
        marcador_b = int(request.POST.get("marcador_b", ""))
    except ValueError:
        messages.error(request, "Escribe un marcador numérico para cada lado.")
    else:
        try:
            registrar_resultado_eliminatoria(
                partido.pk,
                marcador_a,
                marcador_b,
                request.user,
            )
        except ValidationError as error:
            for mensaje in error.messages:
                messages.error(request, mensaje)
        else:
            messages.success(request, "Resultado de eliminatoria guardado.")
    return redirect(
        "torneos:gestionar_partidos",
        actividad_id=partido.torneo_id,
    )


@require_safe
def partidos_publicos(request, actividad_id):
    """Partidos y resultados de un torneo, visibles para todos."""
    torneo = get_object_or_404(Actividad, pk=actividad_id, tipo=Actividad.Tipo.TORNEO)

    if torneo.estado == Actividad.Estado.BORRADOR:
        # Un borrador todavía no es público.
        return redirect("actividades:catalogo")

    partidos = torneo.partidos.select_related("participante_a", "participante_b")
    partidos_equipos = torneo.partidos_equipos.select_related(
        "equipo_a", "equipo_b"
    ).prefetch_related("equipo_a__integrantes", "equipo_b__integrantes")
    formato = torneo.formato_torneo

    return render(
        request,
        "torneos/partidos_publicos.html",
        {
            "torneo": torneo,
            "partidos": partidos,
            "partidos_equipos": partidos_equipos,
            "tabla_equipos": tabla_posiciones_equipos(torneo),
            "tabla_individual": tabla_posiciones_individuales(torneo),
            "rondas_eliminatoria": esquema_eliminatoria(torneo),
            "etiqueta_marcador": etiqueta_marcador(torneo.deporte),
            "es_liga_individual": formato in (
                Actividad.FormatoTorneo.LEGADO,
                Actividad.FormatoTorneo.LIGA_INDIVIDUAL,
            ),
            "es_liga_equipos": formato in (
                Actividad.FormatoTorneo.LEGADO,
                Actividad.FormatoTorneo.LIGA_EQUIPOS,
            ),
            "es_eliminatoria": formato in (
                Actividad.FormatoTorneo.ELIMINATORIA_INDIVIDUAL,
                Actividad.FormatoTorneo.ELIMINATORIA_EQUIPOS,
            ),
        },
    )