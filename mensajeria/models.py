from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q


class Conversacion(models.Model):
    class Tipo(models.TextChoices):
        CHAT = "chat", "Chat"
        AYUDA = "ayuda", "Solicitud de ayuda"

    class Estado(models.TextChoices):
        ABIERTA = "abierta", "Abierta"
        CERRADA = "cerrada", "Cerrada"

    participante_a = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="conversaciones_como_a",
    )
    participante_b = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="conversaciones_como_b",
        null=True,
        blank=True,
    )
    tipo = models.CharField(max_length=10, choices=Tipo.choices, default=Tipo.CHAT)
    estado = models.CharField(
        max_length=10,
        choices=Estado.choices,
        default=Estado.ABIERTA,
    )
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creada_en", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["participante_a", "participante_b"],
                name="mensajeria_par_unico",
                condition=Q(tipo="chat"),
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        tipo="chat",
                        participante_b__isnull=False,
                        participante_a__lt=F("participante_b"),
                    )
                    | (
                        Q(tipo="ayuda")
                        & (
                            Q(participante_b__isnull=True)
                            | ~Q(participante_a=F("participante_b"))
                        )
                    )
                ),
                name="mensajeria_par_distinto",
            ),
        ]

    def clean(self):
        super().clean()
        if (
            self.participante_a_id
            and self.participante_b_id
            and self.participante_a_id == self.participante_b_id
        ):
            raise ValidationError(
                "Una conversación debe tener dos usuarios diferentes."
            )
        if self.tipo == self.Tipo.CHAT:
            if not self.participante_b_id:
                raise ValidationError(
                    {"participante_b": "Un chat normal requiere dos participantes."}
                )
            self._ordenar_participantes()
        elif self.tipo == self.Tipo.AYUDA:
            from usuarios.models import Usuario

            if self.participante_a_id and self.participante_a.rol == Usuario.Rol.ADMINISTRADOR:
                raise ValidationError(
                    {"participante_a": "La solicitud debe iniciarla un usuario no administrador."}
                )
            if (
                self.participante_b_id
                and self.participante_b.rol != Usuario.Rol.ADMINISTRADOR
            ):
                raise ValidationError(
                    {"participante_b": "La solicitud debe asignarse a un administrador."}
                )

    def _ordenar_participantes(self):
        if (
            self.participante_a_id
            and self.participante_b_id
            and self.participante_a_id > self.participante_b_id
        ):
            self.participante_a_id, self.participante_b_id = (
                self.participante_b_id,
                self.participante_a_id,
            )

    def save(self, *args, **kwargs):
        ids = (self.participante_a_id, self.participante_b_id)
        if self.tipo == self.Tipo.CHAT:
            self._ordenar_participantes()
        if ids != (self.participante_a_id, self.participante_b_id):
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = set(kwargs["update_fields"]) | {
                    "participante_a",
                    "participante_b",
                }
        super().save(*args, **kwargs)

    def __str__(self):
        if self.tipo == self.Tipo.AYUDA and self.participante_b_id is None:
            return f"Ayuda · {self.participante_a.nombre_publico()}"
        return (
            f"{self.participante_a.nombre_publico()} · "
            f"{self.participante_b.nombre_publico() if self.participante_b_id else 'Sin asignar'}"
        )


class Contacto(models.Model):
    propietario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="contactos",
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="agregado_como_contacto",
    )
    apodo = models.CharField(max_length=60, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["apodo", "usuario__first_name", "usuario__last_name", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["propietario", "usuario"],
                name="contacto_usuario_unico",
            ),
            models.CheckConstraint(
                condition=~Q(propietario=F("usuario")),
                name="contacto_no_propio",
            ),
        ]

    def clean(self):
        super().clean()
        if self.propietario_id and self.propietario_id == self.usuario_id:
            raise ValidationError("No puedes agregarte a tus propios contactos.")

    @property
    def nombre_visible(self):
        return self.apodo.strip() or self.usuario.nombre_publico()

    def __str__(self):
        return f"{self.nombre_visible} · contacto de {self.propietario.nombre_publico()}"


class Mensaje(models.Model):
    conversacion = models.ForeignKey(
        Conversacion,
        on_delete=models.CASCADE,
        related_name="mensajes",
    )
    remitente = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="mensajes_enviados",
    )
    contenido = models.TextField(max_length=4000)
    enviado_en = models.DateTimeField(auto_now_add=True)
    leido_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["enviado_en", "pk"]

    def clean(self):
        super().clean()
        if not self.contenido or not self.contenido.strip():
            raise ValidationError({"contenido": "El mensaje no puede estar vacío."})
        if self.conversacion_id and self.remitente_id:
            conversacion = self.conversacion
            if self.remitente_id not in (
                conversacion.participante_a_id,
                conversacion.participante_b_id,
            ):
                raise ValidationError(
                    {"remitente": "El remitente debe participar en la conversación."}
                )

    def __str__(self):
        return f"Mensaje de {self.remitente.nombre_publico()}"


class ResenaOrganizador(models.Model):
    class Estrellas(models.IntegerChoices):
        UNA = 1, "1 estrella"
        DOS = 2, "2 estrellas"
        TRES = 3, "3 estrellas"
        CUATRO = 4, "4 estrellas"
        CINCO = 5, "5 estrellas"

    organizador = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="resenas_recibidas",
        limit_choices_to={"rol": "organizador"},
    )
    administrador = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="resenas_realizadas",
        limit_choices_to={"rol": "administrador"},
    )
    estrellas = models.PositiveSmallIntegerField(
        choices=Estrellas.choices,
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    creada_en = models.DateTimeField(auto_now_add=True)
    actualizada_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-actualizada_en", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["organizador", "administrador"],
                name="resena_admin_org_unica",
            ),
            models.CheckConstraint(
                condition=Q(estrellas__gte=1) & Q(estrellas__lte=5),
                name="resena_estrellas_rango",
            ),
        ]

    def clean(self):
        super().clean()
        from usuarios.models import Usuario

        errores = {}
        if self.organizador_id and self.organizador.rol != Usuario.Rol.ORGANIZADOR:
            errores["organizador"] = "La reseña debe corresponder a un organizador."
        if (
            self.administrador_id
            and self.administrador.rol != Usuario.Rol.ADMINISTRADOR
        ):
            errores["administrador"] = "Solo un administrador puede crear reseñas."
        if errores:
            raise ValidationError(errores)

    def __str__(self):
        return (
            f"{self.organizador.nombre_publico()} · "
            f"{self.estrellas} estrellas"
        )
