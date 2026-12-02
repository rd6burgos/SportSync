from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from usuarios.models import Usuario

from .models import Contacto, Conversacion, Mensaje, ResenaOrganizador
from .services import (
    crear_solicitud_ayuda,
    enviar_mensaje,
    obtener_o_crear_chat,
)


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

    def test_participante_no_puede_iniciar_chat_normal_con_un_organizador(self):
        with self.assertRaises(PermissionDenied):
            obtener_o_crear_chat(self.participante, self.organizador)

    def test_organizador_puede_iniciar_chat_normal_con_un_participante(self):
        conversacion, creada = obtener_o_crear_chat(
            self.organizador,
            self.participante,
        )

        self.assertTrue(creada)
        self.assertEqual(conversacion.tipo, Conversacion.Tipo.CHAT)
        self.assertCountEqual(
            (conversacion.participante_a, conversacion.participante_b),
            (self.organizador, self.participante),
        )

    def test_solicitud_de_ayuda_se_asigna_al_primer_admin_que_responde(self):
        otro_admin = Usuario.objects.create_user(
            "otro-admin-chat@example.com",
            "clave-segura-123",
            rol=Usuario.Rol.ADMINISTRADOR,
        )
        conversacion = crear_solicitud_ayuda(
            self.participante,
            "Necesito ayuda con mi inscripción",
        )

        self.assertIsNone(conversacion.participante_b_id)
        enviar_mensaje(conversacion.pk, self.administrador, "Te ayudo.")

        conversacion.refresh_from_db()
        self.assertEqual(conversacion.participante_b_id, self.administrador.pk)
        with self.assertRaises(PermissionDenied):
            enviar_mensaje(conversacion.pk, otro_admin, "También respondo.")
        self.assertEqual(conversacion.mensajes.count(), 2)

    def test_un_usuario_puede_abrir_mas_de_una_solicitud_de_ayuda(self):
        primera = crear_solicitud_ayuda(self.participante, "Primera consulta")
        segunda = crear_solicitud_ayuda(self.participante, "Segunda consulta")

        self.assertNotEqual(primera.pk, segunda.pk)
        self.assertEqual(
            Conversacion.objects.filter(
                tipo=Conversacion.Tipo.AYUDA,
                participante_a=self.participante,
            ).count(),
            2,
        )

    def test_apodo_de_contacto_solo_se_muestra_a_quien_lo_asigno(self):
        Contacto.objects.create(
            propietario=self.participante,
            usuario=self.otro,
            apodo="Mi compañero",
        )
        url = reverse("mensajeria:bandeja")
        self.client.force_login(self.participante)
        respuesta_propietario = self.client.get(url, {"tab": "contactos"})
        self.assertContains(respuesta_propietario, "Mi compañero")

        self.client.force_login(self.otro)
        respuesta_otro_usuario = self.client.get(url, {"tab": "contactos"})
        self.assertNotContains(respuesta_otro_usuario, "Mi compañero")

    def test_bandeja_muestra_pestana_de_resenas_solo_a_administradores(self):
        url = reverse("mensajeria:bandeja")
        self.client.force_login(self.administrador)
        respuesta_admin = self.client.get(url, {"tab": "resenas"})
        self.assertEqual(respuesta_admin.status_code, 200)
        self.assertContains(respuesta_admin, "Calificar organizadores")

        self.client.force_login(self.participante)
        respuesta_participante = self.client.get(url, {"tab": "resenas"})
        self.assertEqual(respuesta_participante.status_code, 200)
        self.assertNotContains(respuesta_participante, "Calificar organizadores")

    def test_usuario_recibe_mensajes_nuevos_sin_recargar_y_se_marcan_leidos(self):
        conversacion = Conversacion.objects.create(
            participante_a=self.participante,
            participante_b=self.otro,
        )
        anterior = Mensaje.objects.create(
            conversacion=conversacion,
            remitente=self.otro,
            contenido="Mensaje anterior",
        )
        entrante = Mensaje.objects.create(
            conversacion=conversacion,
            remitente=self.participante,
            contenido="<script>alert('xss')</script>",
        )
        mensaje_nuevo = Mensaje.objects.create(
            conversacion=conversacion,
            remitente=self.otro,
            contenido="Mensaje recibido",
        )
        self.client.force_login(self.participante)

        respuesta = self.client.get(
            reverse(
                "mensajeria:mensajes_nuevos",
                args=[conversacion.pk],
            ),
            {"after": anterior.pk},
        )

        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()["messages"]
        self.assertEqual([mensaje["id"] for mensaje in datos], [
            entrante.pk,
            mensaje_nuevo.pk,
        ])
        self.assertEqual(datos[0]["content"], "<script>alert('xss')</script>")
        self.assertTrue(datos[0]["is_mine"])
        self.assertFalse(datos[1]["is_mine"])
        mensaje_nuevo.refresh_from_db()
        self.assertIsNotNone(mensaje_nuevo.leido_en)

    def test_usuario_no_puede_consultar_mensajes_de_otra_conversacion(self):
        conversacion = Conversacion.objects.create(
            participante_a=self.participante,
            participante_b=self.otro,
        )
        self.client.force_login(self.administrador)

        respuesta = self.client.get(
            reverse(
                "mensajeria:mensajes_nuevos",
                args=[conversacion.pk],
            ),
            {"after": 0},
        )

        self.assertEqual(respuesta.status_code, 404)

    def test_usuario_no_puede_consultar_ayuda_de_otro_usuario(self):
        conversacion = crear_solicitud_ayuda(
            self.participante,
            "Solicitud privada",
        )
        self.client.force_login(self.otro)

        respuesta = self.client.get(
            reverse(
                "mensajeria:mensajes_nuevos",
                args=[conversacion.pk],
            ),
            {"after": 0},
        )

        self.assertEqual(respuesta.status_code, 404)

    def test_endpoint_rechaza_un_identificador_de_mensaje_invalido(self):
        conversacion, _ = obtener_o_crear_chat(
            self.participante,
            self.otro,
        )
        self.client.force_login(self.participante)

        respuesta = self.client.get(
            reverse(
                "mensajeria:mensajes_nuevos",
                args=[conversacion.pk],
            ),
            {"after": "incorrecto"},
        )

        self.assertEqual(respuesta.status_code, 400)

    def test_solicitud_de_ayuda_se_atiende_desde_la_bandeja_compartida(self):
        self.client.force_login(self.participante)
        respuesta_solicitud = self.client.post(
            reverse("mensajeria:nueva_solicitud_ayuda"),
            {"contenido": "No puedo ver mi inscripción."},
        )
        self.assertEqual(respuesta_solicitud.status_code, 302)
        conversacion = Conversacion.objects.get(
            tipo=Conversacion.Tipo.AYUDA,
            participante_a=self.participante,
        )

        self.client.force_login(self.administrador)
        respuesta_bandeja = self.client.get(
            reverse("mensajeria:bandeja"),
            {"tab": "ayuda", "conversacion": conversacion.pk},
        )
        self.assertEqual(respuesta_bandeja.status_code, 200)
        self.assertContains(respuesta_bandeja, "Al responder")

        respuesta_admin = self.client.post(
            reverse("mensajeria:enviar", args=[conversacion.pk]),
            {"contenido": "Voy a revisarlo."},
        )
        self.assertEqual(respuesta_admin.status_code, 302)
        conversacion.refresh_from_db()
        self.assertEqual(conversacion.participante_b_id, self.administrador.pk)
        self.assertEqual(conversacion.mensajes.count(), 2)

    def test_solo_administradores_pueden_guardar_resenas_desde_mensajeria(self):
        url = reverse("mensajeria:guardar_resena")
        self.client.force_login(self.participante)
        respuesta_no_admin = self.client.post(
            url,
            {"organizador_id": self.organizador.pk, "estrellas": 5},
        )
        self.assertEqual(respuesta_no_admin.status_code, 403)

        self.client.force_login(self.administrador)
        respuesta_admin = self.client.post(
            url,
            {"organizador_id": self.organizador.pk, "estrellas": 4},
        )
        self.assertEqual(respuesta_admin.status_code, 302)
        self.assertEqual(
            ResenaOrganizador.objects.get(
                organizador=self.organizador,
                administrador=self.administrador,
            ).estrellas,
            4,
        )
