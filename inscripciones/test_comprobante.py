from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from actividades.models import Actividad
from usuarios.models import Usuario

from .models import Inscripcion, Pago


class ComprobantePagoTests(TestCase):
    def setUp(self):
        self.organizador = Usuario.objects.create_user(
            "organizador-comprobante@example.com",
            "clave-segura-123",
            rol=Usuario.Rol.ORGANIZADOR,
        )
        self.participante = Usuario.objects.create_user(
            "participante-comprobante@example.com",
            "clave-segura-123",
            first_name="Ana",
            last_name="Deportista",
        )
        self.otro_participante = Usuario.objects.create_user(
            "otro-comprobante@example.com",
            "clave-segura-123",
        )
        inicio = timezone.now() + timedelta(days=1)
        self.actividad = Actividad.objects.create(
            nombre="Torneo de comprobante",
            descripcion="Actividad de prueba",
            tipo=Actividad.Tipo.TORNEO,
            deporte="Fútbol",
            ubicacion="Cancha principal",
            fecha_inicio=inicio,
            fecha_fin=inicio + timedelta(hours=2),
            cupo_maximo=10,
            costo=Decimal("12.50"),
            organizador=self.organizador,
            estado=Actividad.Estado.PUBLICADA,
        )
        self.inscripcion = Inscripcion.objects.create(
            participante=self.participante,
            actividad=self.actividad,
            estado=Inscripcion.Estado.CONFIRMADA,
        )
        self.pago = Pago.objects.create(
            inscripcion=self.inscripcion,
            monto=Decimal("12.50"),
            estado=Pago.Estado.APROBADO,
            metodo=Pago.Metodo.PAYPAL,
            fecha_pago=timezone.now(),
            paypal_capture_id="CAPTURE-123",
        )

    def test_usuario_ve_boton_comprobante_y_detalle_de_su_pago(self):
        self.client.force_login(self.participante)

        detalle = self.client.get(
            reverse("actividades:detalle_publico", args=[self.actividad.pk])
        )
        comprobante = self.client.get(
            reverse("inscripciones:comprobante", args=[self.inscripcion.pk])
        )

        self.assertContains(detalle, "Comprobante")
        self.assertContains(
            detalle,
            reverse("inscripciones:comprobante", args=[self.inscripcion.pk]),
        )
        self.assertEqual(comprobante.status_code, 200)
        self.assertContains(comprobante, self.actividad.nombre)
        self.assertContains(comprobante, "Ana Deportista")
        self.assertContains(comprobante, "$12,50")
        self.assertContains(comprobante, "PayPal")
        self.assertContains(comprobante, "Aprobado")
        self.assertContains(comprobante, "CAPTURE-123")
        self.assertContains(comprobante, "Descargar PDF")
        self.assertContains(
            comprobante,
            reverse(
                "inscripciones:descargar_comprobante_pdf",
                args=[self.inscripcion.pk],
            ),
        )

    def test_usuario_descarga_pdf_con_detalle_de_su_pago(self):
        self.client.force_login(self.participante)

        respuesta = self.client.get(
            reverse(
                "inscripciones:descargar_comprobante_pdf",
                args=[self.inscripcion.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta["Content-Type"], "application/pdf")
        self.assertIn(b"%PDF-", respuesta.content)
        self.assertIn(b"Ana Deportista", respuesta.content)
        self.assertIn(b"PayPal", respuesta.content)
        self.assertIn(b"Aprobado", respuesta.content)
        self.assertIn(b"CAPTURE-123", respuesta.content)

    def test_otro_usuario_no_puede_descargar_pdf_del_comprobante(self):
        self.client.force_login(self.otro_participante)

        respuesta = self.client.get(
            reverse(
                "inscripciones:descargar_comprobante_pdf",
                args=[self.inscripcion.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 404)

    def test_usuario_no_ve_comprobante_en_actividad_gratuita(self):
        self.pago.delete()
        self.actividad.costo = Decimal("0.00")
        self.actividad.save(update_fields=["costo"])
        self.client.force_login(self.participante)

        detalle = self.client.get(
            reverse("actividades:detalle_publico", args=[self.actividad.pk])
        )

        self.assertNotContains(detalle, "Comprobante")
        respuesta = self.client.get(
            reverse("inscripciones:comprobante", args=[self.inscripcion.pk])
        )
        self.assertEqual(respuesta.status_code, 404)

    def test_usuario_no_puede_ver_comprobante_de_otra_persona(self):
        self.client.force_login(self.otro_participante)

        respuesta = self.client.get(
            reverse("inscripciones:comprobante", args=[self.inscripcion.pk])
        )

        self.assertEqual(respuesta.status_code, 404)
