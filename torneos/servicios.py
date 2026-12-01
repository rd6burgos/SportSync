from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from actividades.models import Actividad
from inscripciones.models import Inscripcion, Pago

from .models import Equipo, Partido, PartidoEliminatoria, PartidoEquipo


# Se programan partidos cuando la lista de participantes ya está definida.
ESTADOS_PARA_PROGRAMAR = (
    Actividad.Estado.INSCRIPCION_CERRADA,
    Actividad.Estado.EN_CURSO,
)

MARCADOR_MAXIMO = 999


# --- Participantes válidos ---------------------------------------------------

def inscripciones_validas(torneo):
    """
    Inscripciones que dan derecho a jugar: confirmadas y, si el torneo
    tiene costo, con el pago aprobado (la misma regla que habilita el QR).
    """
    return (
        Inscripcion.objects.filter(
            actividad=torneo,
            estado=Inscripcion.Estado.CONFIRMADA,

        )
        .filter(Q(pago__isnull=True) | Q(pago__estado=Pago.Estado.APROBADO))
        .select_related("participante")
    )


def participantes_validos(torneo):
    usuarios = get_user_model().objects.filter(
        pk__in=inscripciones_validas(torneo).values("participante_id")
    )

    return usuarios.order_by("first_name", "last_name", "email")


def es_participante_valido(torneo, usuario):
    return inscripciones_validas(torneo).filter(participante=usuario).exists()


# --- Reglas internas -----------------------------------------------------------

def _bloquear_torneo(torneo_id, organizador):
    """Bloquea el torneo y comprueba que lo maneje su organizador."""
    torneo = Actividad.objects.select_for_update().get(pk=torneo_id)

    if torneo.tipo != Actividad.Tipo.TORNEO:
        raise ValidationError("Esta actividad no es un torneo.")

    if torneo.organizador_id != organizador.pk:
        raise ValidationError("Solo el organizador del torneo puede gestionar sus partidos.")

    return torneo



def _formato(fecha):
    return timezone.localtime(fecha).strftime("%d/%m/%Y %H:%M")


def _exigir_participante_valido(torneo, usuario):
    if not es_participante_valido(torneo, usuario):
        raise ValidationError(
            f"{usuario.nombre_publico()} no tiene una inscripción válida en este "
            "torneo (debe estar confirmada y, si el torneo tiene costo, con el "
            "pago aprobado)."
        )





















# --- Operaciones -----------------------------------------------------------------

def crear_partido(torneo_id, organizador, participante_a, participante_b, fecha_hora, ronda=""):
    """
    Programa un partido. Debe existir el torneo y ambos participantes deben
    tener una inscripción válida. Lanza ValidationError con el motivo.
    """
    with transaction.atomic():
        torneo = _bloquear_torneo(torneo_id, organizador)

        if torneo.estado not in ESTADOS_PARA_PROGRAMAR:
            raise ValidationError(
                "Solo se pueden programar partidos cuando las inscripciones "
                "están cerradas o el torneo está en curso."
            )

        if participante_a.pk == participante_b.pk:
            raise ValidationError("Un participante no puede jugar contra sí mismo.")


        _exigir_participante_valido(torneo, participante_a)
        _exigir_participante_valido(torneo, participante_b)

        if not (torneo.fecha_inicio <= fecha_hora <= torneo.fecha_fin):
            raise ValidationError(
                "El partido debe programarse dentro del horario del torneo "
                f"({_formato(torneo.fecha_inicio)} a {_formato(torneo.fecha_fin)})."
            )

        return Partido.objects.create(
            torneo=torneo,
            participante_a=participante_a,
            participante_b=participante_b,
            fecha_hora=fecha_hora,
            ronda=ronda.strip(),
        )














def registrar_resultado(partido_id, marcador_a, marcador_b, usuario):
    """
    Registra (o corrige) el resultado de un partido mientras el torneo está
    en curso. Guarda quién lo hizo y cuándo. Lanza ValidationError si no
    se puede.
    """
    with transaction.atomic():
        torneo_id = Partido.objects.values_list("torneo_id", flat=True).get(pk=partido_id)
        torneo = _bloquear_torneo(torneo_id, usuario)
        partido = (
            Partido.objects.select_for_update()
            .select_related("participante_a", "participante_b")
            .get(pk=partido_id)

        )

        if torneo.estado != Actividad.Estado.EN_CURSO:
            raise ValidationError(
                "Los resultados solo se registran mientras el torneo está en curso."
            )

        if partido.estado == Partido.Estado.CANCELADO:
            raise ValidationError("Un partido cancelado no admite resultado.")

        for marcador in (marcador_a, marcador_b):
            if isinstance(marcador, bool) or not isinstance(marcador, int):
                raise ValidationError("Los marcadores deben ser números enteros.")

            if not 0 <= marcador <= MARCADOR_MAXIMO:
                raise ValidationError(
                    f"Cada marcador debe estar entre 0 y {MARCADOR_MAXIMO}."
                )

        # Si alguien canceló su inscripción después de programar el partido,
        # su resultado ya no es válido.
        _exigir_participante_valido(torneo, partido.participante_a)
        _exigir_participante_valido(torneo, partido.participante_b)

        partido.marcador_a = marcador_a
        partido.marcador_b = marcador_b
        partido.estado = Partido.Estado.JUGADO
        partido.resultado_registrado_por = usuario
        partido.fecha_resultado = timezone.now()
        partido.save()

        return partido



















def cancelar_partido(partido_id, usuario):
    """Cancela un partido que todavía no se ha jugado."""
    with transaction.atomic():
        torneo_id = Partido.objects.values_list("torneo_id", flat=True).get(pk=partido_id)
        torneo = _bloquear_torneo(torneo_id, usuario)
        partido = Partido.objects.select_for_update().get(pk=partido_id)

        if torneo.estado not in ESTADOS_PARA_PROGRAMAR:
            raise ValidationError(
                "Ya no se pueden cancelar partidos: el torneo no está en curso "
                "ni con inscripciones cerradas."
            )

        if partido.estado != Partido.Estado.PROGRAMADO:
            raise ValidationError(
                "Solo se pueden cancelar partidos que no se han jugado. Para un "
                "partido jugado, corrige el resultado."
            )

        partido.estado = Partido.Estado.CANCELADO
        partido.save(update_fields=["estado"])

        return partido


def guardar_equipo(torneo_id, organizador, nombre, integrantes, equipo_id=None):
    """Crea un equipo o actualiza su nombre e integrantes."""
    nombre = nombre.strip()
    integrante_ids = {integrante.pk for integrante in integrantes}
    if not nombre:
        raise ValidationError("Escribe un nombre para el equipo.")
    if not integrante_ids:
        raise ValidationError("Selecciona al menos un integrante para el equipo.")

    with transaction.atomic():
        torneo = _bloquear_torneo(torneo_id, organizador)
        if torneo.estado not in ESTADOS_PARA_PROGRAMAR:
            raise ValidationError(
                "Solo se pueden gestionar equipos cuando las inscripciones "
                "están cerradas o el torneo está en curso."
            )
        if (
            torneo.formato_torneo == Actividad.FormatoTorneo.ELIMINATORIA_EQUIPOS
            and PartidoEliminatoria.objects.filter(torneo=torneo).exists()
        ):
            raise ValidationError(
                "No se pueden modificar equipos después de generar la llave."
            )

        equipo = None
        if equipo_id is not None:
            equipo = Equipo.objects.select_for_update().filter(
                pk=equipo_id, torneo=torneo
            ).first()
            if equipo is None:
                raise ValidationError("El equipo no pertenece a este torneo.")

        if Equipo.objects.filter(torneo=torneo, nombre__iexact=nombre).exclude(
            pk=getattr(equipo, "pk", None)
        ).exists():
            raise ValidationError("Ya existe un equipo con ese nombre en el torneo.")

        ids_validos = set(
            participantes_validos(torneo).values_list("pk", flat=True)
        )
        if not integrante_ids.issubset(ids_validos):
            raise ValidationError(
                "Todos los integrantes deben tener inscripción válida y, "
                "si aplica, el pago aprobado."
            )

        if equipo is not None and (
            equipo.partidos_como_a.filter(
                estado=PartidoEquipo.Estado.JUGADO
            ).exists()
            or equipo.partidos_como_b.filter(
                estado=PartidoEquipo.Estado.JUGADO
            ).exists()
        ) and set(equipo.integrantes.values_list("pk", flat=True)) != integrante_ids:
            raise ValidationError(
                "No se puede cambiar la plantilla de un equipo que ya tiene "
                "partidos jugados."
            )

        otros_equipos = Equipo.objects.filter(torneo=torneo).exclude(
            pk=getattr(equipo, "pk", None)
        )
        if otros_equipos.filter(integrantes__pk__in=integrante_ids).exists():
            raise ValidationError(
                "Cada participante solo puede pertenecer a un equipo del torneo."
            )

        if equipo is None:
            equipo = Equipo.objects.create(torneo=torneo, nombre=nombre)
        else:
            equipo.nombre = nombre
            equipo.save(update_fields=["nombre"])

        equipo.integrantes.set(integrante_ids)
        return equipo


def _exigir_equipo_valido(torneo, equipo):
    ids_validos = inscripciones_validas(torneo).values("participante_id")
    if not equipo.integrantes.filter(pk__in=ids_validos).exists():
        raise ValidationError(
            f"El equipo {equipo.nombre} debe tener al menos un integrante "
            "con inscripción válida."
        )


def crear_partido_equipo(
    torneo_id, organizador, equipo_a, equipo_b, fecha_hora, ronda=""
):
    """Programa un partido entre dos equipos del torneo."""
    with transaction.atomic():
        torneo = _bloquear_torneo(torneo_id, organizador)
        if torneo.estado not in ESTADOS_PARA_PROGRAMAR:
            raise ValidationError(
                "Solo se pueden programar partidos cuando las inscripciones "
                "están cerradas o el torneo está en curso."
            )
        if equipo_a.pk == equipo_b.pk:
            raise ValidationError("Un equipo no puede jugar contra sí mismo.")

        equipos = {
            equipo.pk: equipo
            for equipo in Equipo.objects.select_for_update().filter(
                torneo=torneo, pk__in=(equipo_a.pk, equipo_b.pk)
            )
        }
        if len(equipos) != 2:
            raise ValidationError("Ambos equipos deben pertenecer a este torneo.")
        equipo_a = equipos[equipo_a.pk]
        equipo_b = equipos[equipo_b.pk]
        _exigir_equipo_valido(torneo, equipo_a)
        _exigir_equipo_valido(torneo, equipo_b)

        if not torneo.fecha_inicio <= fecha_hora <= torneo.fecha_fin:
            raise ValidationError(
                "El partido debe programarse dentro del horario del torneo "
                f"({_formato(torneo.fecha_inicio)} a {_formato(torneo.fecha_fin)})."
            )

        return PartidoEquipo.objects.create(
            torneo=torneo,
            equipo_a=equipo_a,
            equipo_b=equipo_b,
            fecha_hora=fecha_hora,
            ronda=ronda.strip(),
        )


def registrar_resultado_equipo(partido_id, marcador_a, marcador_b, usuario):
    """Registra o corrige el resultado de un partido entre equipos."""
    with transaction.atomic():
        torneo_id = PartidoEquipo.objects.values_list(
            "torneo_id", flat=True
        ).get(pk=partido_id)
        torneo = _bloquear_torneo(torneo_id, usuario)
        partido = (
            PartidoEquipo.objects.select_for_update()
            .select_related("equipo_a", "equipo_b")
            .get(pk=partido_id)
        )

        if torneo.estado != Actividad.Estado.EN_CURSO:
            raise ValidationError(
                "Los resultados solo se registran mientras el torneo está en curso."
            )
        if partido.estado == PartidoEquipo.Estado.CANCELADO:
            raise ValidationError("Un partido cancelado no admite resultado.")

        for marcador in (marcador_a, marcador_b):
            if isinstance(marcador, bool) or not isinstance(marcador, int):
                raise ValidationError("Los marcadores deben ser números enteros.")
            if not 0 <= marcador <= MARCADOR_MAXIMO:
                raise ValidationError(
                    f"Cada marcador debe estar entre 0 y {MARCADOR_MAXIMO}."
                )

        _exigir_equipo_valido(torneo, partido.equipo_a)
        _exigir_equipo_valido(torneo, partido.equipo_b)

        partido.marcador_a = marcador_a
        partido.marcador_b = marcador_b
        partido.estado = PartidoEquipo.Estado.JUGADO
        partido.resultado_registrado_por = usuario
        partido.fecha_resultado = timezone.now()
        partido.save()
        return partido


def cancelar_partido_equipo(partido_id, usuario):
    """Cancela un partido entre equipos que todavía no se ha jugado."""
    with transaction.atomic():
        torneo_id = PartidoEquipo.objects.values_list(
            "torneo_id", flat=True
        ).get(pk=partido_id)
        torneo = _bloquear_torneo(torneo_id, usuario)
        partido = PartidoEquipo.objects.select_for_update().get(pk=partido_id)

        if torneo.estado not in ESTADOS_PARA_PROGRAMAR:
            raise ValidationError(
                "Ya no se pueden cancelar partidos: el torneo no está en curso "
                "ni con inscripciones cerradas."
            )
        if partido.estado != PartidoEquipo.Estado.PROGRAMADO:
            raise ValidationError(
                "Solo se pueden cancelar partidos entre equipos que todavía "
                "no se han jugado."
            )

        partido.estado = PartidoEquipo.Estado.CANCELADO
        partido.save(update_fields=["estado"])
        return partido


def tabla_posiciones_equipos(torneo):
    """Calcula una tabla de liga genérica a partir de los marcadores."""
    equipos = list(Equipo.objects.filter(torneo=torneo).order_by("nombre", "pk"))
    partidos = PartidoEquipo.objects.filter(
        torneo=torneo,
        estado=PartidoEquipo.Estado.JUGADO,
    ).select_related("equipo_a", "equipo_b")
    filas = _calcular_tabla(
        equipos,
        partidos,
        "equipo_a",
        "equipo_b",
        "equipo",
    )
    for fila in filas:
        fila["goles_favor"] = fila["marcador_favor"]
        fila["goles_contra"] = fila["marcador_contra"]
        fila["diferencia_goles"] = fila["diferencia"]
    return filas


def tabla_posiciones_individuales(torneo):
    """Calcula una tabla individual con victorias y marcadores genéricos."""
    participantes = list(participantes_validos(torneo))
    partidos = Partido.objects.filter(
        torneo=torneo,
        estado=Partido.Estado.JUGADO,
    ).select_related("participante_a", "participante_b")
    return _calcular_tabla(
        participantes,
        partidos,
        "participante_a",
        "participante_b",
        "participante",
    )


def _calcular_tabla(competidores, partidos, lado_a, lado_b, llave):
    filas = {
        competidor.pk: {
            llave: competidor,
            "jugados": 0,
            "ganados": 0,
            "empatados": 0,
            "perdidos": 0,
            "marcador_favor": 0,
            "marcador_contra": 0,
            "diferencia": 0,
        }
        for competidor in competidores
    }

    for partido in partidos:
        competidor_a = getattr(partido, f"{lado_a}_id")
        competidor_b = getattr(partido, f"{lado_b}_id")
        fila_a = filas.get(competidor_a)
        fila_b = filas.get(competidor_b)
        if fila_a is None or fila_b is None:
            continue

        fila_a["jugados"] += 1
        fila_b["jugados"] += 1
        fila_a["marcador_favor"] += partido.marcador_a
        fila_a["marcador_contra"] += partido.marcador_b
        fila_b["marcador_favor"] += partido.marcador_b
        fila_b["marcador_contra"] += partido.marcador_a

        if partido.marcador_a > partido.marcador_b:
            fila_a["ganados"] += 1
            fila_b["perdidos"] += 1
        elif partido.marcador_a < partido.marcador_b:
            fila_b["ganados"] += 1
            fila_a["perdidos"] += 1
        else:
            fila_a["empatados"] += 1
            fila_b["empatados"] += 1

    for fila in filas.values():
        fila["diferencia"] = fila["marcador_favor"] - fila["marcador_contra"]

    def nombre(competidor):
        return getattr(competidor, "nombre", None) or competidor.nombre_publico()

    return sorted(
        filas.values(),
        key=lambda fila: (
            -fila["ganados"],
            -fila["diferencia"],
            -fila["marcador_favor"],
            nombre(fila[llave]).casefold(),
            fila[llave].pk,
        ),
    )


def etiqueta_marcador(deporte):
    """Devuelve el nombre habitual del marcador para el deporte indicado."""
    deporte = (deporte or "").strip().casefold()
    if deporte in {"fútbol", "futbol", "fútbol sala", "futsal"}:
        return "Goles"
    if deporte in {"béisbol", "beisbol"}:
        return "Carreras"
    if deporte in {
        "voleibol",
        "tenis",
        "tenis de mesa",
        "ping pong",
        "bádminton",
        "badminton",
    }:
        return "Sets"
    if deporte in {"baloncesto", "rugby"}:
        return "Puntos"
    return "Marcador"


def crear_esquema_eliminatoria(torneo_id, organizador):
    """Genera los espacios de una llave, dejando la asignación al organizador."""
    with transaction.atomic():
        torneo = _bloquear_torneo(torneo_id, organizador)
        modalidad = _modalidad_eliminatoria(torneo)
        if torneo.estado not in ESTADOS_PARA_PROGRAMAR:
            raise ValidationError(
                "Solo se puede generar la llave con las inscripciones cerradas "
                "o con el torneo en curso."
            )
        if PartidoEliminatoria.objects.filter(torneo=torneo).exists():
            raise ValidationError("La llave de este torneo ya fue generada.")

        if modalidad == PartidoEliminatoria.Modalidad.INDIVIDUAL:
            cantidad = participantes_validos(torneo).count()
        else:
            participantes = inscripciones_validas(torneo).values(
                "participante_id"
            )
            cantidad = (
                Equipo.objects.filter(torneo=torneo, integrantes__in=participantes)
                .distinct()
                .count()
            )
        if cantidad < 2:
            raise ValidationError(
                "Se necesitan al menos dos participantes o equipos válidos."
            )

        tamano_llave = 1
        while tamano_llave < cantidad:
            tamano_llave *= 2

        partidos = []
        ronda = 1
        partidos_en_ronda = tamano_llave // 2
        while partidos_en_ronda:
            partidos.extend(
                PartidoEliminatoria(
                    torneo=torneo,
                    modalidad=modalidad,
                    ronda_numero=ronda,
                    posicion=posicion,
                )
                for posicion in range(1, partidos_en_ronda + 1)
            )
            ronda += 1
            partidos_en_ronda //= 2

        return PartidoEliminatoria.objects.bulk_create(partidos)


def _modalidad_eliminatoria(torneo):
    if torneo.formato_torneo == Actividad.FormatoTorneo.ELIMINATORIA_INDIVIDUAL:
        return PartidoEliminatoria.Modalidad.INDIVIDUAL
    if torneo.formato_torneo == Actividad.FormatoTorneo.ELIMINATORIA_EQUIPOS:
        return PartidoEliminatoria.Modalidad.EQUIPOS
    raise ValidationError("Este torneo no tiene formato de eliminatorias.")


def posibles_clasificados(partido):
    ronda_anterior = partido.ronda_numero - 1
    if ronda_anterior < 1:
        return []
    anteriores = PartidoEliminatoria.objects.filter(
        torneo=partido.torneo,
        ronda_numero=ronda_anterior,
    ).select_related(
        "participante_a",
        "participante_b",
        "equipo_a",
        "equipo_b",
    )
    return [ganador for ganador in (anterior.ganador for anterior in anteriores) if ganador]


def guardar_asignacion_eliminatoria(partido_id, organizador, competidor_a, competidor_b):
    """Guarda manualmente los participantes de un espacio de la llave."""
    with transaction.atomic():
        torneo_id = PartidoEliminatoria.objects.values_list(
            "torneo_id", flat=True
        ).get(pk=partido_id)
        torneo = _bloquear_torneo(torneo_id, organizador)
        partido = PartidoEliminatoria.objects.select_for_update().get(pk=partido_id)
        modalidad = _modalidad_eliminatoria(torneo)

        if torneo.estado not in ESTADOS_PARA_PROGRAMAR:
            raise ValidationError(
                "No se pueden cambiar los participantes cuando el torneo ya finalizó."
            )
        if partido.estado == PartidoEliminatoria.Estado.JUGADO:
            raise ValidationError(
                "No se pueden cambiar los participantes de un partido ya jugado."
            )
        if partido.modalidad != modalidad:
            raise ValidationError("La modalidad de la llave no coincide con el torneo.")
        if competidor_a and competidor_b and competidor_a.pk == competidor_b.pk:
            raise ValidationError("Un participante no puede enfrentarse a sí mismo.")

        competidores = [competidor for competidor in (competidor_a, competidor_b) if competidor]
        for competidor in competidores:
            if modalidad == PartidoEliminatoria.Modalidad.INDIVIDUAL:
                if not isinstance(competidor, get_user_model()):
                    raise ValidationError("La llave individual requiere participantes.")
                _exigir_participante_valido(torneo, competidor)
            else:
                if not isinstance(competidor, Equipo):
                    raise ValidationError("La llave por equipos requiere equipos.")
                if competidor.torneo_id != torneo.pk:
                    raise ValidationError("El equipo debe pertenecer a este torneo.")
                _exigir_equipo_valido(torneo, competidor)

        if partido.ronda_numero > 1:
            clasificados = {competidor.pk for competidor in posibles_clasificados(partido)}
            if any(competidor.pk not in clasificados for competidor in competidores):
                raise ValidationError(
                    "Solo puedes colocar en esta ronda a ganadores o participantes "
                    "que avanzaron con descanso desde la ronda anterior."
                )

        campo_a, campo_b = (
            ("participante_a", "participante_b")
            if modalidad == PartidoEliminatoria.Modalidad.INDIVIDUAL
            else ("equipo_a", "equipo_b")
        )
        for competidor in competidores:
            repetido = PartidoEliminatoria.objects.filter(
                torneo=torneo,
                ronda_numero=partido.ronda_numero,
            ).exclude(pk=partido.pk).filter(
                Q(**{campo_a: competidor.pk})
                | Q(**{campo_b: competidor.pk})
            ).exists()
            if repetido:
                raise ValidationError(
                    "Cada participante o equipo solo puede ocupar un espacio por ronda."
                )

        setattr(partido, campo_a, competidor_a)
        setattr(partido, campo_b, competidor_b)
        partido.save(update_fields=[campo_a, campo_b])
        return partido


def registrar_resultado_eliminatoria(partido_id, marcador_a, marcador_b, usuario):
    """Registra un resultado de eliminatoria, que siempre debe tener ganador."""
    with transaction.atomic():
        torneo_id = PartidoEliminatoria.objects.values_list(
            "torneo_id", flat=True
        ).get(pk=partido_id)
        torneo = _bloquear_torneo(torneo_id, usuario)
        partido = (
            PartidoEliminatoria.objects.select_for_update()
            .select_related(
                "participante_a",
                "participante_b",
                "equipo_a",
                "equipo_b",
            )
            .get(pk=partido_id)
        )

        if torneo.estado != Actividad.Estado.EN_CURSO:
            raise ValidationError(
                "Los resultados solo se registran mientras el torneo está en curso."
            )
        if not partido.competidor_a or not partido.competidor_b:
            raise ValidationError(
                "Asigna dos participantes o equipos antes de registrar el resultado."
            )
        modalidad = _modalidad_eliminatoria(torneo)
        if partido.modalidad != modalidad:
            raise ValidationError("La modalidad de la llave no coincide con el torneo.")
        for marcador in (marcador_a, marcador_b):
            if isinstance(marcador, bool) or not isinstance(marcador, int):
                raise ValidationError("Los marcadores deben ser números enteros.")
            if not 0 <= marcador <= MARCADOR_MAXIMO:
                raise ValidationError(
                    f"Cada marcador debe estar entre 0 y {MARCADOR_MAXIMO}."
                )
        if marcador_a == marcador_b:
            raise ValidationError(
                "Una eliminatoria no puede terminar empatada; registra un marcador "
                "que determine al ganador."
            )

        if modalidad == PartidoEliminatoria.Modalidad.INDIVIDUAL:
            _exigir_participante_valido(torneo, partido.participante_a)
            _exigir_participante_valido(torneo, partido.participante_b)
        else:
            _exigir_equipo_valido(torneo, partido.equipo_a)
            _exigir_equipo_valido(torneo, partido.equipo_b)

        ganador_anterior = partido.ganador
        ganador_nuevo = (
            partido.competidor_a
            if marcador_a > marcador_b
            else partido.competidor_b
        )
        if ganador_anterior and ganador_anterior.pk != ganador_nuevo.pk:
            campo_a, campo_b = (
                ("participante_a", "participante_b")
                if modalidad == PartidoEliminatoria.Modalidad.INDIVIDUAL
                else ("equipo_a", "equipo_b")
            )
            asignado = PartidoEliminatoria.objects.filter(
                torneo=torneo,
                ronda_numero=partido.ronda_numero + 1,
            ).filter(
                Q(**{campo_a: ganador_anterior.pk})
                | Q(**{campo_b: ganador_anterior.pk})
            ).exists()
            if asignado:
                raise ValidationError(
                    "Quita al ganador anterior de la siguiente ronda antes de "
                    "corregir este resultado."
                )

        partido.marcador_a = marcador_a
        partido.marcador_b = marcador_b
        partido.estado = PartidoEliminatoria.Estado.JUGADO
        partido.resultado_registrado_por = usuario
        partido.fecha_resultado = timezone.now()
        partido.save()
        return partido


def esquema_eliminatoria(torneo):
    partidos = list(
        torneo.partidos_eliminatoria.select_related(
            "participante_a",
            "participante_b",
            "equipo_a",
            "equipo_b",
            "resultado_registrado_por",
        )
    )
    if not partidos:
        return []

    total_rondas = max(partido.ronda_numero for partido in partidos)
    rondas = {}
    etiquetas = {
        2: "Final",
        4: "Semifinal",
        8: "Cuartos de final",
        16: "Octavos de final",
        32: "Dieciseisavos de final",
        64: "Treintaidosavos de final",
    }
    for partido in partidos:
        tamano = 2 ** (total_rondas - partido.ronda_numero + 1)
        partido.nombre_ronda = etiquetas.get(tamano, f"Ronda de {tamano}")
        rondas.setdefault(
            partido.ronda_numero,
            {"numero": partido.ronda_numero, "nombre": partido.nombre_ronda, "partidos": []},
        )["partidos"].append(partido)
    return list(rondas.values())