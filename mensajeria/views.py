from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Avg, Count, Max, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST, require_safe

from usuarios.decorators import roles_permitidos
from usuarios.models import Usuario

from .forms import AgregarContactoForm, BuscarUsuariosForm, MensajeForm, ResenaForm
from .models import Contacto, Conversacion, Mensaje, ResenaOrganizador
from .services import (
    crear_solicitud_ayuda,
    enviar_mensaje,
    guardar_contacto,
    obtener_o_crear_chat,
    puede_iniciar_chat,
)


TABS = {"chats", "contactos", "ayuda", "resenas"}


def _usuarios_disponibles(usuario):
    if usuario.rol == Usuario.Rol.ADMINISTRADOR:
        return Usuario.objects.filter(is_active=True)
    if usuario.rol == Usuario.Rol.ORGANIZADOR:
        return Usuario.objects.filter(
            is_active=True,
            rol__in=(
                Usuario.Rol.PARTICIPANTE,
                Usuario.Rol.ORGANIZADOR,
            ),
        )
    return Usuario.objects.filter(
        is_active=True,
        rol=Usuario.Rol.PARTICIPANTE,
    )


def _elementos_conversacion(conversaciones, usuario, contactos):
    elementos = []
    for conversacion in conversaciones:
        if conversacion.tipo == Conversacion.Tipo.AYUDA:
            if usuario.rol == Usuario.Rol.ADMINISTRADOR:
                nombre = conversacion.participante_a.nombre_publico()
            elif conversacion.participante_b_id:
                nombre = (
                    "Ayuda · "
                    + conversacion.participante_b.nombre_publico()
                )
            else:
                nombre = "Solicitud de ayuda"
        else:
            otro = (
                conversacion.participante_b
                if conversacion.participante_a_id == usuario.pk
                else conversacion.participante_a
            )
            contacto = contactos.get(otro.pk)
            nombre = (
                contacto.apodo.strip()
                if contacto and contacto.apodo.strip()
                else otro.nombre_publico()
            )
        elementos.append(
            {
                "conversacion": conversacion,
                "nombre": nombre,
                "no_leidos": conversacion.no_leidos,
            }
        )
    return elementos


@login_required
@require_safe
def bandeja(request):
    usuario = request.user
    pestana = request.GET.get("tab", "chats")
    if pestana not in TABS or (
        pestana == "resenas" and usuario.rol != Usuario.Rol.ADMINISTRADOR
    ):
        pestana = "chats"

    contactos = {
        contacto.usuario_id: contacto
        for contacto in Contacto.objects.filter(propietario=usuario).select_related(
            "usuario"
        )
    }

    conversacion_base = Conversacion.objects.annotate(
        ultimo_mensaje=Max("mensajes__enviado_en"),
        no_leidos=Count(
            "mensajes",
            filter=Q(mensajes__leido_en__isnull=True)
            & ~Q(mensajes__remitente=usuario),
        ),
    )
    chats = (
        conversacion_base.filter(tipo=Conversacion.Tipo.CHAT)
        .filter(Q(participante_a=usuario) | Q(participante_b=usuario))
        .select_related("participante_a", "participante_b")
        .order_by("-ultimo_mensaje", "-creada_en")
    )
    solicitudes = conversacion_base.filter(
        tipo=Conversacion.Tipo.AYUDA,
        estado=Conversacion.Estado.ABIERTA,
    )
    if usuario.rol == Usuario.Rol.ADMINISTRADOR:
        solicitudes = solicitudes.filter(
            Q(participante_b__isnull=True) | Q(participante_b=usuario)
        )
    else:
        solicitudes = solicitudes.filter(participante_a=usuario)
    solicitudes = (
        solicitudes.select_related("participante_a", "participante_b")
        .order_by("-ultimo_mensaje", "-creada_en")
    )

    if pestana == "chats":
        lista_activa = chats
    elif pestana == "ayuda":
        lista_activa = solicitudes
    else:
        lista_activa = Conversacion.objects.none()
    elementos = _elementos_conversacion(lista_activa, usuario, contactos)
    seleccionada = None
    nombre_seleccionado = ""
    mensajes_conversacion = []
    ultimo_mensaje_id = 0
    puede_responder = False
    id_seleccionado = request.GET.get("conversacion")
    if id_seleccionado and pestana in ("chats", "ayuda"):
        seleccionada = get_object_or_404(lista_activa, pk=id_seleccionado)
        nombre_seleccionado = next(
            (
                elemento["nombre"]
                for elemento in elementos
                if elemento["conversacion"].pk == seleccionada.pk
            ),
            "",
        )
        Mensaje.objects.filter(
            conversacion=seleccionada,
            leido_en__isnull=True,
        ).exclude(remitente=usuario).update(leido_en=timezone.now())
        mensajes_conversacion = seleccionada.mensajes.select_related(
            "remitente"
        ).all()
        ultimo_mensaje_id = (
            mensajes_conversacion.values_list("pk", flat=True).last() or 0
        )
        if seleccionada.tipo == Conversacion.Tipo.CHAT:
            puede_responder = usuario.pk in (
                seleccionada.participante_a_id,
                seleccionada.participante_b_id,
            )
        elif usuario.pk == seleccionada.participante_a_id:
            puede_responder = True
        elif usuario.rol == Usuario.Rol.ADMINISTRADOR:
            puede_responder = seleccionada.participante_b_id in (
                None,
                usuario.pk,
            )
        puede_responder = (
            puede_responder
            and seleccionada.estado == Conversacion.Estado.ABIERTA
        )

    consulta = request.GET.get("q", "").strip()
    resultados = []
    if pestana == "contactos" and consulta:
        ids_por_apodo = Contacto.objects.filter(
            propietario=usuario,
            apodo__icontains=consulta,
        ).values_list("usuario_id", flat=True)
        coincidencias = (
            Q(first_name__icontains=consulta)
            | Q(last_name__icontains=consulta)
            | Q(email__icontains=consulta)
            | Q(pk__in=ids_por_apodo)
        )
        resultados = list(
            _usuarios_disponibles(usuario)
            .filter(coincidencias)
            .exclude(pk=usuario.pk)
            .order_by("first_name", "last_name", "pk")[:30]
        )
        for resultado in resultados:
            resultado.contacto_guardado = contactos.get(resultado.pk)
            resultado.puede_chatear = puede_iniciar_chat(usuario, resultado)

    organizadores = []
    if pestana == "resenas" and usuario.rol == Usuario.Rol.ADMINISTRADOR:
        organizadores = list(
            Usuario.objects.filter(
                rol=Usuario.Rol.ORGANIZADOR,
                is_active=True,
            )
            .annotate(
                promedio=Avg("resenas_recibidas__estrellas"),
                cantidad_resenas=Count("resenas_recibidas"),
            )
            .order_by("first_name", "last_name", "pk")
        )
        resenas_propias = dict(
            ResenaOrganizador.objects.filter(
                administrador=usuario,
                organizador__in=organizadores,
            ).values_list("organizador_id", "estrellas")
        )
        for organizador in organizadores:
            organizador.mi_calificacion = resenas_propias.get(organizador.pk)

    return render(
        request,
        "mensajeria/bandeja.html",
        {
            "pestana": pestana,
            "elementos": elementos,
            "seleccionada": seleccionada,
            "nombre_seleccionado": nombre_seleccionado,
            "ultimo_mensaje_id": ultimo_mensaje_id,
            "mensajes_conversacion": mensajes_conversacion,
            "puede_responder": puede_responder,
            "contactos": contactos.values(),
            "resultados": resultados,
            "consulta": consulta,
            "buscar_form": BuscarUsuariosForm(initial={"q": consulta}),
            "mensaje_form": MensajeForm(),
            "contacto_form": AgregarContactoForm(),
            "resena_form": ResenaForm(),
            "organizadores": organizadores,
            "es_administrador": usuario.rol == Usuario.Rol.ADMINISTRADOR,
            "es_solicitante": (
                seleccionada is not None
                and seleccionada.tipo == Conversacion.Tipo.AYUDA
                and seleccionada.participante_a_id == usuario.pk
            ),
        },
    )


@login_required
@require_safe
def obtener_mensajes_nuevos(request, conversacion_id):
    conversaciones_visibles = (
        Q(
            tipo=Conversacion.Tipo.CHAT,
            participante_a=request.user,
        )
        | Q(
            tipo=Conversacion.Tipo.CHAT,
            participante_b=request.user,
        )
        | Q(
            tipo=Conversacion.Tipo.AYUDA,
            participante_a=request.user,
        )
    )
    if request.user.rol == Usuario.Rol.ADMINISTRADOR:
        conversaciones_visibles |= Q(
            tipo=Conversacion.Tipo.AYUDA,
            participante_b__isnull=True,
        ) | Q(
            tipo=Conversacion.Tipo.AYUDA,
            participante_b=request.user,
        )

    conversacion = get_object_or_404(
        Conversacion.objects.filter(conversaciones_visibles).distinct(),
        pk=conversacion_id,
    )
    after_value = request.GET.get("after", "0")
    try:
        after_id = int(after_value)
    except (TypeError, ValueError):
        return JsonResponse(
            {"error": "El identificador del último mensaje no es válido."},
            status=400,
        )
    if after_id < 0:
        return JsonResponse(
            {"error": "El identificador del último mensaje no es válido."},
            status=400,
        )

    nuevos = list(
        conversacion.mensajes.filter(pk__gt=after_id)
        .select_related("remitente")
        .order_by("pk")
    )
    ids_recibidos = [
        mensaje.pk
        for mensaje in nuevos
        if mensaje.remitente_id != request.user.pk
    ]
    if ids_recibidos:
        Mensaje.objects.filter(
            pk__in=ids_recibidos,
            leido_en__isnull=True,
        ).update(leido_en=timezone.now())

    return JsonResponse(
        {
            "messages": [
                {
                    "id": mensaje.pk,
                    "sender": mensaje.remitente.nombre_publico(),
                    "content": mensaje.contenido,
                    "sent_at": timezone.localtime(mensaje.enviado_en).strftime(
                        "%d/%m/%Y %H:%M"
                    ),
                    "is_mine": mensaje.remitente_id == request.user.pk,
                }
                for mensaje in nuevos
            ],
        }
    )


@login_required
@require_POST
def agregar_contacto(request):
    form = AgregarContactoForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Revisa los datos del contacto.")
        return redirect(f"{reverse('mensajeria:bandeja')}?tab=contactos")

    usuario = get_object_or_404(
        Usuario,
        pk=form.cleaned_data["usuario_id"],
        is_active=True,
    )
    try:
        guardar_contacto(
            request.user,
            usuario,
            form.cleaned_data["apodo"],
        )
    except PermissionDenied as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "El contacto se guardó correctamente.")
    return redirect(f"{reverse('mensajeria:bandeja')}?tab=contactos")


@login_required
@require_POST
def abrir_chat(request):
    try:
        usuario_id = int(request.POST.get("usuario_id", ""))
    except (TypeError, ValueError):
        messages.error(request, "Selecciona un usuario válido.")
        return redirect(f"{reverse('mensajeria:bandeja')}?tab=contactos")

    destino = get_object_or_404(Usuario, pk=usuario_id, is_active=True)
    try:
        conversacion, _ = obtener_o_crear_chat(request.user, destino)
    except PermissionDenied as error:
        messages.error(request, str(error))
        return redirect(f"{reverse('mensajeria:bandeja')}?tab=contactos")

    return redirect(
        f"{reverse('mensajeria:bandeja')}?tab=chats&conversacion={conversacion.pk}"
    )


@login_required
@require_POST
def nueva_solicitud_ayuda(request):
    form = MensajeForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Escribe un mensaje para solicitar ayuda.")
        return redirect(f"{reverse('mensajeria:bandeja')}?tab=ayuda")

    try:
        conversacion = crear_solicitud_ayuda(
            request.user,
            form.cleaned_data["contenido"],
        )
    except PermissionDenied as error:
        messages.error(request, str(error))
        return redirect(f"{reverse('mensajeria:bandeja')}?tab=ayuda")

    messages.success(request, "Tu solicitud fue enviada a la bandeja de ayuda.")
    return redirect(
        f"{reverse('mensajeria:bandeja')}?tab=ayuda&conversacion={conversacion.pk}"
    )


@login_required
@require_POST
def enviar(request, conversacion_id):
    form = MensajeForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Escribe un mensaje antes de enviarlo.")
        return redirect(
            f"{reverse('mensajeria:bandeja')}?tab=chats&conversacion={conversacion_id}"
        )

    try:
        conversacion = Conversacion.objects.get(pk=conversacion_id)
        enviar_mensaje(
            conversacion.pk,
            request.user,
            form.cleaned_data["contenido"],
        )
    except Conversacion.DoesNotExist:
        messages.error(request, "La conversación solicitada no existe.")
        return redirect("mensajeria:bandeja")
    except (PermissionDenied, ValidationError) as error:
        messages.error(request, str(error))
        pestana = (
            "ayuda"
            if conversacion.tipo == Conversacion.Tipo.AYUDA
            else "chats"
        )
        return redirect(
            f"{reverse('mensajeria:bandeja')}?tab={pestana}&conversacion={conversacion_id}"
        )

    pestana = (
        "ayuda"
        if conversacion.tipo == Conversacion.Tipo.AYUDA
        else "chats"
    )
    return redirect(
        f"{reverse('mensajeria:bandeja')}?tab={pestana}&conversacion={conversacion.pk}"
    )


@roles_permitidos(Usuario.Rol.ADMINISTRADOR)
@require_POST
def guardar_resena(request):
    try:
        organizador_id = int(request.POST.get("organizador_id", ""))
    except (TypeError, ValueError):
        messages.error(request, "Selecciona un organizador válido.")
        return redirect(f"{reverse('mensajeria:bandeja')}?tab=resenas")

    organizador = get_object_or_404(
        Usuario,
        pk=organizador_id,
        rol=Usuario.Rol.ORGANIZADOR,
    )
    form = ResenaForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Selecciona una calificación entre 1 y 5 estrellas.")
        return redirect(f"{reverse('mensajeria:bandeja')}?tab=resenas")

    resena, _ = ResenaOrganizador.objects.get_or_create(
        organizador=organizador,
        administrador=request.user,
        defaults={"estrellas": form.cleaned_data["estrellas"]},
    )
    resena.estrellas = form.cleaned_data["estrellas"]
    resena.full_clean()
    resena.save()
    messages.success(request, "La calificación del organizador se guardó.")
    return redirect(f"{reverse('mensajeria:bandeja')}?tab=resenas")
