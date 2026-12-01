from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from usuarios.models import Usuario

from .models import Contacto, Conversacion, Mensaje


def puede_iniciar_chat(usuario, destino):
    if not usuario.is_active or not destino.is_active or usuario.pk == destino.pk:
        return False

    if usuario.rol == Usuario.Rol.ADMINISTRADOR:
        return True

    if destino.rol == Usuario.Rol.ADMINISTRADOR:
        return False

    if usuario.rol == Usuario.Rol.ORGANIZADOR:
        return destino.rol in (
            Usuario.Rol.PARTICIPANTE,
            Usuario.Rol.ORGANIZADOR,
        )

    return (
        usuario.rol == Usuario.Rol.PARTICIPANTE
        and destino.rol == Usuario.Rol.PARTICIPANTE
    )


def obtener_o_crear_chat(iniciador, destino):
    if not puede_iniciar_chat(iniciador, destino):
        raise PermissionDenied(
            "No tienes permiso para iniciar un chat normal con este usuario."
        )

    participante_a, participante_b = sorted(
        (iniciador, destino),
        key=lambda usuario: usuario.pk,
    )
    return Conversacion.objects.get_or_create(
        participante_a=participante_a,
        participante_b=participante_b,
        tipo=Conversacion.Tipo.CHAT,
    )


def guardar_contacto(propietario, usuario, apodo=""):
    if not puede_iniciar_chat(propietario, usuario):
        raise PermissionDenied(
            "Este usuario no está disponible como contacto para tu rol."
        )

    contacto, _ = Contacto.objects.update_or_create(
        propietario=propietario,
        usuario=usuario,
        defaults={"apodo": apodo.strip()},
    )
    return contacto


@transaction.atomic
def crear_solicitud_ayuda(solicitante, contenido):
    if not solicitante.is_active or solicitante.rol == Usuario.Rol.ADMINISTRADOR:
        raise PermissionDenied(
            "Solo los usuarios y organizadores pueden solicitar ayuda."
        )

    conversacion = Conversacion.objects.create(
        participante_a=solicitante,
        tipo=Conversacion.Tipo.AYUDA,
    )
    mensaje = Mensaje(
        conversacion=conversacion,
        remitente=solicitante,
        contenido=contenido,
    )
    mensaje.full_clean()
    mensaje.save()
    return conversacion


@transaction.atomic
def enviar_mensaje(conversacion_id, remitente, contenido):
    conversacion = Conversacion.objects.select_for_update().get(pk=conversacion_id)

    if conversacion.estado == Conversacion.Estado.CERRADA:
        raise ValidationError("Esta conversación está cerrada.")

    if conversacion.tipo == Conversacion.Tipo.CHAT:
        if remitente.pk not in (
            conversacion.participante_a_id,
            conversacion.participante_b_id,
        ):
            raise PermissionDenied("No perteneces a esta conversación.")
    elif conversacion.tipo == Conversacion.Tipo.AYUDA:
        if remitente.pk == conversacion.participante_a_id:
            pass
        elif remitente.rol == Usuario.Rol.ADMINISTRADOR:
            if conversacion.participante_b_id == remitente.pk:
                pass
            elif conversacion.participante_b_id is not None:
                raise PermissionDenied(
                    "Otro administrador ya está atendiendo esta solicitud."
                )
            else:
                asignada = Conversacion.objects.filter(
                    pk=conversacion.pk,
                    tipo=Conversacion.Tipo.AYUDA,
                    participante_b__isnull=True,
                ).update(participante_b=remitente)
                if not asignada:
                    conversacion.refresh_from_db(
                        fields=["participante_b"]
                    )
                    if conversacion.participante_b_id != remitente.pk:
                        raise PermissionDenied(
                            "Otro administrador ya está atendiendo esta solicitud."
                        )
                else:
                    conversacion.participante_b = remitente
        else:
            raise PermissionDenied("No tienes permiso para responder esta solicitud.")
    else:
        raise ValidationError("El tipo de conversación no es válido.")

    mensaje = Mensaje(
        conversacion=conversacion,
        remitente=remitente,
        contenido=contenido,
    )
    mensaje.full_clean()
    mensaje.save()
    return mensaje
