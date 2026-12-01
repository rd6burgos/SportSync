from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from inscripciones.models import Asistencia, Inscripcion, Pago
from torneos.models import (
    Equipo,
    Partido,
    PartidoEliminatoria,
    PartidoEquipo,
)
from usuarios.models import Usuario

from .models import Actividad


class ReportesOrganizadorTests(TestCase):
    def setUp(self):
        self.organizador = Usuario.objects.create_user(
            "organizador-reportes@example.com",
            "clave-segura-123",
            rol=Usuario.Rol.ORGANIZADOR,
        )
        self.otro_organizador = Usuario.objects.create_user(
            "otro-organizador-reportes@example.com",
            "clave-segura-123",
            rol=Usuario.Rol.ORGANIZADOR,
        )
        self.participante = Usuario.objects.create_user(
            "participante-reportes@example.com",
            "clave-segura-123",
            first_name="Ana",
            last_name="Deportista",
        )
        self.rival = Usuario.objects.create_user(
            "rival-reportes@example.com",
            "clave-segura-123",
            first_name="Luis",
            last_name="Rival",
        )
        inicio = timezone.now() + timedelta(days=1)
        self.torneo = Actividad.objects.create(
            nombre="Torneo de prueba",
            descripcion="Torneo para probar reportes",
            tipo=Actividad.Tipo.TORNEO,
            deporte="Fútbol",
            ubicacion="Cancha principal",
            fecha_inicio=inicio,
            fecha_fin=inicio + timedelta(hours=3),
            cupo_maximo=20,
            costo=Decimal("15.00"),
            organizador=self.organizador,
            estado=Actividad.Estado.EN_CURSO,
        )
        self.otro_torneo = Actividad.objects.create(
            nombre="Torneo privado",
            descripcion="No pertenece al organizador actual",
            tipo=Actividad.Tipo.TORNEO,
            deporte="Fútbol",
            ubicacion="Otra cancha",
            fecha_inicio=inicio,
            fecha_fin=inicio + timedelta(hours=3),
            cupo_maximo=10,
            organizador=self.otro_organizador,
        )
        self.client.force_login(self.organizador)

    def test_panel_de_reportes_muestra_solo_actividades_del_organizador(self):
        respuesta = self.client.get(
            reverse("actividades:reportes_organizador")
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, self.torneo.nombre)
        self.assertContains(
            respuesta,
            timezone.localtime(self.torneo.fecha_inicio).strftime("%d/%m/%Y"),
        )
        self.assertNotContains(respuesta, self.otro_torneo.nombre)
        self.assertContains(
            respuesta,
            reverse(
                "actividades:descargar_reporte_pdf",
                args=[self.torneo.pk],
            ),
        )

    def test_panel_del_organizador_enlaza_a_reportes(self):
        respuesta = self.client.get(
            reverse("actividades:panel_actividades_organizador")
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Reportes")
        self.assertContains(
            respuesta,
            reverse("actividades:reportes_organizador"),
        )

    def test_pdf_incluye_inscripciones_asistencia_y_resultados(self):
        inscripcion = Inscripcion.objects.create(
            participante=self.participante,
            actividad=self.torneo,
            estado=Inscripcion.Estado.CONFIRMADA,
        )
        Pago.objects.create(
            inscripcion=inscripcion,
            monto=Decimal("15.00"),
            estado=Pago.Estado.APROBADO,
            metodo=Pago.Metodo.PAYPAL,
        )
        Asistencia.objects.create(
            inscripcion=inscripcion,
            registrado_por=self.organizador,
        )
        Partido.objects.create(
            torneo=self.torneo,
            participante_a=self.participante,
            participante_b=self.rival,
            fecha_hora=timezone.now(),
            estado=Partido.Estado.JUGADO,
            marcador_a=2,
            marcador_b=1,
        )
        equipo_a = Equipo.objects.create(torneo=self.torneo, nombre="Azules")
        equipo_b = Equipo.objects.create(torneo=self.torneo, nombre="Rojos")
        PartidoEquipo.objects.create(
            torneo=self.torneo,
            equipo_a=equipo_a,
            equipo_b=equipo_b,
            fecha_hora=timezone.now(),
            estado=PartidoEquipo.Estado.JUGADO,
            marcador_a=3,
            marcador_b=0,
        )
        PartidoEliminatoria.objects.create(
            torneo=self.torneo,
            modalidad=PartidoEliminatoria.Modalidad.INDIVIDUAL,
            ronda_numero=1,
            posicion=1,
            participante_a=self.participante,
            participante_b=self.rival,
            estado=PartidoEliminatoria.Estado.JUGADO,
            marcador_a=2,
            marcador_b=1,
        )

        respuesta = self.client.get(
            reverse(
                "actividades:descargar_reporte_pdf",
                args=[self.torneo.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta["Content-Type"], "application/pdf")
        self.assertIn("%PDF-", respuesta.content.decode("latin-1"))
        self.assertIn(b"Ana Deportista", respuesta.content)
        self.assertIn(b"PayPal", respuesta.content)
        self.assertIn(b"Aprobado", respuesta.content)
        self.assertIn(b"Validado", respuesta.content)
        self.assertIn(b"Azules vs Rojos", respuesta.content)
        self.assertIn(b"2 - 1", respuesta.content)
        self.assertIn(b"Eliminatoria", respuesta.content)
        self.assertIn(b"individual", respuesta.content)
        self.assertIn(b"3 - 0", respuesta.content)

    def test_organizador_no_puede_descargar_reporte_de_otra_cuenta(self):
        respuesta = self.client.get(
            reverse(
                "actividades:descargar_reporte_pdf",
                args=[self.otro_torneo.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 404)

    def test_participante_no_puede_abrir_reportes_de_organizador(self):
        self.client.force_login(self.participante)

        respuesta = self.client.get(
            reverse("actividades:reportes_organizador")
        )

        self.assertEqual(respuesta.status_code, 403)
