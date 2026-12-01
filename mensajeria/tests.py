from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from usuarios.models import Usuario

from .models import Conversacion, Mensaje, ResenaOrganizador


class ModelosMensajeriaTests(TestCase):

    def setUp(self):
        self.organizador = Usuario.objects.create_user(
            "organizador-chat@example.com",
            "clave-segura-123",
            rol=Usuario.Rol.ORGANIZADOR,
        )
        self.participante = Usuario.objects.create_user(
            "participante-chat@example.com",
            "clave-segura-123",
        )
        self.otro = Usuario.objects.create_user(
            "otro-chat@example.com",
            "clave-segura-123",
        )
        self.administrador = Usuario.objects.create_user(
            "administrador-chat@example.com",
            "clave-segura-123",
            rol=Usuario.Rol.ADMINISTRADOR,
        )

    def test_conversacion_guarda_el_par_en_orden_canonico(self):
        conversacion = Conversacion(
            participante_a=self.organizador,
            participante_b=self.participante,
        )
        conversacion.full_clean()
        conversacion.save()

        self.assertLess(
            conversacion.participante_a_id,
            conversacion.participante_b_id,
        )

    def test_mensaje_exige_que_el_remitente_participe_en_la_conversacion(self):
        conversacion = Conversacion.objects.create(
            participante_a=self.organizador,
            participante_b=self.participante,
        )
        mensaje = Mensaje(
            conversacion=conversacion,
            remitente=self.otro,
            contenido="Hola",
        )

        with self.assertRaisesMessage(
            ValidationError,
            "El remitente debe participar",
        ):
            mensaje.full_clean()

    def test_mensaje_guarda_fecha_de_lectura_opcional(self):
        conversacion = Conversacion.objects.create(
            participante_a=self.organizador,
            participante_b=self.participante,
        )
        mensaje = Mensaje.objects.create(
            conversacion=conversacion,
            remitente=self.organizador,
            contenido="Hola",
        )

        self.assertIsNone(mensaje.leido_en)

    def test_administrador_puede_asignar_una_calificacion_de_uno_a_cinco(self):
        resena = ResenaOrganizador(
            organizador=self.organizador,
            administrador=self.administrador,
            estrellas=5,
        )

        resena.full_clean()
        resena.save()
        self.assertEqual(self.organizador.resenas_recibidas.get(), resena)

    def test_un_administrador_solo_puede_dejar_una_resena_por_organizador(self):
        ResenaOrganizador.objects.create(
            organizador=self.organizador,
            administrador=self.administrador,
            estrellas=4,
        )

        with self.assertRaises(IntegrityError), transaction.atomic():
            ResenaOrganizador.objects.create(
                organizador=self.organizador,
                administrador=self.administrador,
                estrellas=5,
            )

    def test_rechaza_reseñas_de_usuarios_que_no_sean_administradores(self):
        resena = ResenaOrganizador(
            organizador=self.organizador,
            administrador=self.participante,
            estrellas=4,
        )

        with self.assertRaisesMessage(
            ValidationError,
            "Solo un administrador puede crear reseñas.",
        ):
            resena.full_clean()

    def test_rechaza_valoraciones_fuera_del_rango_de_estrellas(self):
        resena = ResenaOrganizador(
            organizador=self.organizador,
            administrador=self.administrador,
            estrellas=6,
        )

        with self.assertRaises(ValidationError):
            resena.full_clean()
