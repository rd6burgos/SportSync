from django.test import TestCase
from django.urls import reverse

from .models import Usuario


class PerfilTests(TestCase):

    def setUp(self):
        self.usuario = Usuario.objects.create_user(
            "perfil@example.com",
            "clave-segura-123",
            first_name="Nombre",
            last_name="Anterior",
        )
        self.client.force_login(self.usuario)
        self.url = reverse("usuarios:perfil")

    def test_perfil_muestra_campos_editables_de_nombre_y_apellido(self):
        respuesta = self.client.get(self.url)

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'name="first_name"')
        self.assertContains(respuesta, 'name="last_name"')
        self.assertContains(respuesta, "Guardar cambios")

    def test_perfil_muestra_selector_de_foto_en_espanol_sin_url_actual(self):
        self.usuario.foto_perfil = "perfiles/foto.png"
        self.usuario.save(update_fields=["foto_perfil"])

        respuesta = self.client.get(self.url)

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Seleccionar imagen")
        self.assertContains(respuesta, "Ningún archivo seleccionado")
        self.assertContains(respuesta, "Quitar foto actual")
        self.assertContains(respuesta, 'name="foto_perfil-clear"')
        self.assertNotContains(respuesta, "Currently:")
        self.assertNotContains(respuesta, "Choose File")
        self.assertNotContains(respuesta, "No file chosen")

    def test_perfil_muestra_selector_desplegable_de_colores(self):
        respuesta = self.client.get(self.url)

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Personalización de interfaz")
        self.assertContains(respuesta, '<button type="button" data-theme-choice', count=6)
        self.assertContains(respuesta, 'data-theme="oceano"')
        self.assertContains(respuesta, 'data-theme="bosque"')
        self.assertContains(respuesta, 'data-theme="coral"')
        self.assertContains(respuesta, 'data-theme="violeta"')
        self.assertContains(respuesta, 'data-theme="ambar"')
        self.assertContains(respuesta, 'data-theme="grafito"')
        self.assertContains(respuesta, 'aria-live="polite"')
        self.assertContains(respuesta, "sportsync-interfaz-theme")

    def test_usuario_puede_actualizar_nombre_y_apellido(self):
        respuesta = self.client.post(
            self.url,
            {
                "first_name": "Nuevo nombre",
                "last_name": "Nuevo apellido",
            },
        )

        self.assertRedirects(respuesta, self.url)
        self.usuario.refresh_from_db()
        self.assertEqual(self.usuario.first_name, "Nuevo nombre")
        self.assertEqual(self.usuario.last_name, "Nuevo apellido")

    def test_usuario_puede_quitar_foto_actual(self):
        self.usuario.foto_perfil = "perfiles/foto.png"
        self.usuario.save(update_fields=["foto_perfil"])

        respuesta = self.client.post(
            self.url,
            {
                "first_name": self.usuario.first_name,
                "last_name": self.usuario.last_name,
                "foto_perfil-clear": "on",
            },
        )

        self.assertRedirects(respuesta, self.url)
        self.usuario.refresh_from_db()
        self.assertFalse(self.usuario.foto_perfil)

    def test_usuario_puede_actualizar_solo_el_nombre(self):
        respuesta = self.client.post(
            self.url,
            {
                "first_name": "Nombre actualizado",
                "last_name": self.usuario.last_name,
            },
        )

        self.assertRedirects(respuesta, self.url)
        self.usuario.refresh_from_db()
        self.assertEqual(self.usuario.first_name, "Nombre actualizado")
        self.assertEqual(self.usuario.last_name, "Anterior")


class PanelAdministradorTests(TestCase):

    def setUp(self):
        self.administrador = Usuario.objects.create_user(
            "admin-panel@example.com",
            "clave-segura-123",
            first_name="Admin",
            rol=Usuario.Rol.ADMINISTRADOR,
        )
        self.organizador = Usuario.objects.create_user(
            "organizador-panel@example.com",
            "clave-segura-123",
            first_name="Olivia",
            last_name="Organizadora",
            rol=Usuario.Rol.ORGANIZADOR,
        )
        self.participante = Usuario.objects.create_user(
            "participante-panel@example.com",
            "clave-segura-123",
            first_name="Pablo",
            last_name="Participante",
        )
        self.organizador_inactivo = Usuario.objects.create_user(
            "inactivo-panel@example.com",
            "clave-segura-123",
            first_name="Inactivo",
            rol=Usuario.Rol.ORGANIZADOR,
            is_active=False,
        )
        self.client.force_login(self.administrador)

    def test_panel_lista_todos_los_organizadores_y_todas_las_cuentas(self):
        respuesta = self.client.get(reverse("usuarios:panel_administrador"))

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Organizadores")
        self.assertContains(respuesta, "Usuarios registrados")
        self.assertContains(respuesta, "organizador-panel@example.com")
        self.assertContains(respuesta, "inactivo-panel@example.com")
        self.assertContains(respuesta, "participante-panel@example.com")
        self.assertContains(respuesta, "admin-panel@example.com")
        self.assertContains(respuesta, "Inactivo")
        self.assertEqual(len(respuesta.context["organizadores"]), 2)
        self.assertEqual(len(respuesta.context["usuarios"]), 4)

    def test_usuario_sin_rol_administrador_no_puede_ver_listados(self):
        self.client.force_login(self.participante)

        respuesta = self.client.get(
            reverse("usuarios:panel_administrador"),
            secure=True,
        )

        self.assertEqual(respuesta.status_code, 403)