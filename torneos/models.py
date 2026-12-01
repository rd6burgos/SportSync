from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class Equipo(models.Model):
    """Equipo con integrantes fijos durante un torneo."""

    torneo = models.ForeignKey(
        "actividades.Actividad",
        on_delete=models.PROTECT,
        related_name="equipos",
        limit_choices_to={"tipo": "torneo"},
    )
    nombre = models.CharField(max_length=80)
    integrantes = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        related_name="equipos_en_torneos",
    )

    class Meta:
        ordering = ["nombre", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["torneo", "nombre"],
                name="equipo_nombre_unico_torneo",
            ),
        ]

    def __str__(self):
        return f"{self.nombre} · {self.torneo.nombre}"


class Partido(models.Model):
    """Partido entre dos participantes de un torneo individual (CR-07)."""

    class Estado(models.TextChoices):
        PROGRAMADO = "programado", "Programado"
        JUGADO = "jugado", "Jugado"
        CANCELADO = "cancelado", "Cancelado"

    torneo = models.ForeignKey(
        "actividades.Actividad",
        on_delete=models.PROTECT,
        related_name="partidos",
        limit_choices_to={"tipo": "torneo"},
    )

    participante_a = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="partidos_como_a",
    )

    participante_b = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="partidos_como_b",
    )

    ronda = models.CharField(max_length=50, blank=True)
    fecha_hora = models.DateTimeField("fecha y hora")

    estado = models.CharField(
        max_length=15,
        choices=Estado.choices,
        default=Estado.PROGRAMADO,
    )

    # Resultado: ambos marcadores o ninguno.
    marcador_a = models.PositiveSmallIntegerField(null=True, blank=True)
    marcador_b = models.PositiveSmallIntegerField(null=True, blank=True)

    # Trazabilidad del resultado: quién lo registró (o corrigió) y cuándo.
    resultado_registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="resultados_registrados",
    )
    fecha_resultado = models.DateTimeField(null=True, blank=True)

    fecha_creacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["fecha_hora", "pk"]
        verbose_name = "partido"
        verbose_name_plural = "partidos"
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(participante_a=models.F("participante_b")),
                name="partido_participantes_distintos",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(marcador_a__isnull=True, marcador_b__isnull=True)
                    | models.Q(marcador_a__isnull=False, marcador_b__isnull=False)
                ),
                name="partido_marcadores_completos",
            ),
            models.CheckConstraint(
                condition=(
                    ~models.Q(estado="jugado")
                    | models.Q(marcador_a__isnull=False)
                ),
                name="partido_jugado_tiene_marcador",
            ),
        ]

    def __str__(self):
        return f"{self.participante_a} vs {self.participante_b} · {self.torneo}"

    @property
    def ganador(self):
        """El ganador, o None si no se ha jugado o fue empate."""
        if self.estado != self.Estado.JUGADO or self.marcador_a == self.marcador_b:
            return None

        return self.participante_a if self.marcador_a > self.marcador_b else self.participante_b


class PartidoEquipo(models.Model):
    """Partido entre dos equipos de un torneo."""

    class Estado(models.TextChoices):
        PROGRAMADO = "programado", "Programado"
        JUGADO = "jugado", "Jugado"
        CANCELADO = "cancelado", "Cancelado"

    torneo = models.ForeignKey(
        "actividades.Actividad",
        on_delete=models.PROTECT,
        related_name="partidos_equipos",
        limit_choices_to={"tipo": "torneo"},
    )
    equipo_a = models.ForeignKey(
        Equipo,
        on_delete=models.PROTECT,
        related_name="partidos_como_a",
    )
    equipo_b = models.ForeignKey(
        Equipo,
        on_delete=models.PROTECT,
        related_name="partidos_como_b",
    )
    ronda = models.CharField(max_length=50, blank=True)
    fecha_hora = models.DateTimeField("fecha y hora")
    estado = models.CharField(
        max_length=15,
        choices=Estado.choices,
        default=Estado.PROGRAMADO,
    )
    marcador_a = models.PositiveSmallIntegerField(null=True, blank=True)
    marcador_b = models.PositiveSmallIntegerField(null=True, blank=True)
    resultado_registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="resultados_equipos_registrados",
    )
    fecha_resultado = models.DateTimeField(null=True, blank=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["fecha_hora", "pk"]
        verbose_name = "partido entre equipos"
        verbose_name_plural = "partidos entre equipos"
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(equipo_a=models.F("equipo_b")),
                name="partido_equipos_distintos",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(marcador_a__isnull=True, marcador_b__isnull=True)
                    | models.Q(marcador_a__isnull=False, marcador_b__isnull=False)
                ),
                name="part_eq_marcadores_completos",
            ),
            models.CheckConstraint(
                condition=(
                    ~models.Q(estado="jugado")
                    | models.Q(marcador_a__isnull=False)
                ),
                name="part_eq_jugado_marcador",
            ),
        ]

    def __str__(self):
        return f"{self.equipo_a} vs {self.equipo_b} · {self.torneo}"

    @property
    def ganador(self):
        if self.estado != self.Estado.JUGADO or self.marcador_a == self.marcador_b:
            return None

        return self.equipo_a if self.marcador_a > self.marcador_b else self.equipo_b


class PartidoEliminatoria(models.Model):
    """Un espacio editable dentro del esquema de eliminatorias del torneo."""

    class Modalidad(models.TextChoices):
        INDIVIDUAL = "individual", "Individual"
        EQUIPOS = "equipos", "Equipos"

    class Estado(models.TextChoices):
        PROGRAMADO = "programado", "Programado"
        JUGADO = "jugado", "Jugado"

    torneo = models.ForeignKey(
        "actividades.Actividad",
        on_delete=models.PROTECT,
        related_name="partidos_eliminatoria",
        limit_choices_to={"tipo": "torneo"},
    )
    modalidad = models.CharField(max_length=12, choices=Modalidad.choices)
    ronda_numero = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1)]
    )
    posicion = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1)]
    )
    participante_a = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="eliminatorias_como_a",
    )
    participante_b = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="eliminatorias_como_b",
    )
    equipo_a = models.ForeignKey(
        Equipo,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="eliminatorias_como_a",
    )
    equipo_b = models.ForeignKey(
        Equipo,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="eliminatorias_como_b",
    )
    marcador_a = models.PositiveSmallIntegerField(null=True, blank=True)
    marcador_b = models.PositiveSmallIntegerField(null=True, blank=True)
    estado = models.CharField(
        max_length=15,
        choices=Estado.choices,
        default=Estado.PROGRAMADO,
    )
    resultado_registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="resultados_eliminatoria_registrados",
    )
    fecha_resultado = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["ronda_numero", "posicion", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["torneo", "ronda_numero", "posicion"],
                name="eliminatoria_posicion_unica",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        modalidad="individual",
                        equipo_a__isnull=True,
                        equipo_b__isnull=True,
                    )
                    | models.Q(
                        modalidad="equipos",
                        participante_a__isnull=True,
                        participante_b__isnull=True,
                    )
                ),
                name="eliminatoria_modalidad_consistente",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(participante_a__isnull=True)
                    | models.Q(participante_b__isnull=True)
                    | ~models.Q(participante_a=models.F("participante_b"))
                ),
                name="eliminatoria_participantes_distintos",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(equipo_a__isnull=True)
                    | models.Q(equipo_b__isnull=True)
                    | ~models.Q(equipo_a=models.F("equipo_b"))
                ),
                name="eliminatoria_equipos_distintos",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(marcador_a__isnull=True, marcador_b__isnull=True)
                    | models.Q(marcador_a__isnull=False, marcador_b__isnull=False)
                ),
                name="eliminatoria_marcadores_completos",
            ),
            models.CheckConstraint(
                condition=(
                    ~models.Q(estado="jugado")
                    | (
                        models.Q(marcador_a__isnull=False)
                        & (
                            models.Q(marcador_a__gt=models.F("marcador_b"))
                            | models.Q(marcador_a__lt=models.F("marcador_b"))
                        )
                        & (
                            models.Q(
                                modalidad="individual",
                                participante_a__isnull=False,
                                participante_b__isnull=False,
                            )
                            | models.Q(
                                modalidad="equipos",
                                equipo_a__isnull=False,
                                equipo_b__isnull=False,
                            )
                        )
                    )
                ),
                name="eliminatoria_jugada_tiene_ganador",
            ),
        ]

    @property
    def competidor_a(self):
        return self.participante_a if self.modalidad == self.Modalidad.INDIVIDUAL else self.equipo_a

    @property
    def competidor_b(self):
        return self.participante_b if self.modalidad == self.Modalidad.INDIVIDUAL else self.equipo_b

    @property
    def competidor_a_nombre(self):
        competidor = self.competidor_a
        if competidor is None:
            return ""
        return (
            competidor.nombre_publico()
            if self.modalidad == self.Modalidad.INDIVIDUAL
            else competidor.nombre
        )

    @property
    def competidor_b_nombre(self):
        competidor = self.competidor_b
        if competidor is None:
            return ""
        return (
            competidor.nombre_publico()
            if self.modalidad == self.Modalidad.INDIVIDUAL
            else competidor.nombre
        )

    @property
    def ganador(self):
        if self.marcador_a is None or self.marcador_b is None:
            return self.competidor_a if self.competidor_a and not self.competidor_b else None
        if self.marcador_a == self.marcador_b:
            return None
        return self.competidor_a if self.marcador_a > self.marcador_b else self.competidor_b

    @property
    def ganador_nombre(self):
        ganador = self.ganador
        if ganador is None:
            return ""
        return (
            ganador.nombre_publico()
            if self.modalidad == self.Modalidad.INDIVIDUAL
            else ganador.nombre
        )