from django import forms


class BuscarUsuariosForm(forms.Form):
    q = forms.CharField(
        label="Buscar usuarios",
        max_length=100,
        required=False,
        widget=forms.TextInput(
            attrs={
                "placeholder": "Nombre o apodo de un contacto",
                "class": "w-full rounded-lg border border-slate-300 px-3 py-2",
            }
        ),
    )


class MensajeForm(forms.Form):
    contenido = forms.CharField(
        label="Mensaje",
        max_length=4000,
        widget=forms.Textarea(
            attrs={
                "rows": 3,
                "placeholder": "Escribe un mensaje...",
                "class": "w-full rounded-lg border border-slate-300 px-3 py-2",
            }
        ),
    )


class AgregarContactoForm(forms.Form):
    usuario_id = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    apodo = forms.CharField(max_length=60, required=False)


class ResenaForm(forms.Form):
    estrellas = forms.TypedChoiceField(
        label="Calificación",
        choices=[
            (1, "1 estrella"),
            (2, "2 estrellas"),
            (3, "3 estrellas"),
            (4, "4 estrellas"),
            (5, "5 estrellas"),
        ],
        coerce=int,
        widget=forms.Select(
            attrs={
                "class": "rounded-lg border border-slate-300 px-3 py-2",
            }
        ),
    )
