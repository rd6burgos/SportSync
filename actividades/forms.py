from django import forms

from .models import Actividad


DEPORTES = (
    ("Fútbol", "Fútbol"),
    ("Fútbol sala", "Fútbol sala"),
    ("Baloncesto", "Baloncesto"),
    ("Voleibol", "Voleibol"),
    ("Tenis", "Tenis"),
    ("Tenis de mesa", "Tenis de mesa"),
    ("Bádminton", "Bádminton"),
    ("Rugby", "Rugby"),
    ("Béisbol", "Béisbol"),
)
OTRO_DEPORTE = "__otro__"


class ActividadForm(forms.ModelForm):
    deporte = forms.ChoiceField(
        label="Deporte",
        choices=(("", "Selecciona un deporte"), *DEPORTES, (OTRO_DEPORTE, "Otro")),
    )
    deporte_otro = forms.CharField(
        label="Especifica el deporte",
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "Escribe el nombre del deporte"}),
    )

    class Meta:
        model = Actividad
        fields = (
            "nombre",
            "descripcion",
            "tipo",
            "formato_torneo",
            "deporte",
            "deporte_otro",
            "ubicacion",
            "fecha_inicio",
            "fecha_fin",
            "cupo_maximo",
            "costo",
        )

        widgets = {
            "descripcion": forms.Textarea(attrs={"rows": 4}),
            "fecha_inicio": forms.DateTimeInput(
                format="%Y-%m-%dT%H:%M",
                attrs={"type": "datetime-local"},
            ),
            "fecha_fin": forms.DateTimeInput(
                format="%Y-%m-%dT%H:%M",
                attrs={"type": "datetime-local"},
            ),
            "cupo_maximo": forms.NumberInput(attrs={"min": 1}),
            "costo": forms.NumberInput(
                attrs={"min": 0, "step": "0.01"},
            ),
        }

        help_texts = {
            "costo": "Escribe 0 si la actividad es gratuita.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        formato_choices = list(Actividad.FormatoTorneo.choices)
        if not self.instance.pk:
            formato_choices = [
                choice
                for choice in formato_choices
                if choice[0] != Actividad.FormatoTorneo.LEGADO
            ]
            self.initial["formato_torneo"] = (
                Actividad.FormatoTorneo.LIGA_INDIVIDUAL
            )
        self.fields["formato_torneo"].choices = formato_choices

        deporte_choices = list(self.fields["deporte"].choices)
        deporte_actual = self.instance.deporte
        if deporte_actual and deporte_actual not in dict(deporte_choices):
            deporte_choices.insert(1, (deporte_actual, deporte_actual))
        self.fields["deporte"].choices = deporte_choices

        for nombre in ("fecha_inicio", "fecha_fin"):
            self.fields[nombre].input_formats = [
                "%Y-%m-%dT%H:%M",
            ]

        self.fields["formato_torneo"].label = "Formato del torneo"
        self.fields["formato_torneo"].help_text = (
            "Elige una sola modalidad. Los formatos antiguos conservan "
            "sus secciones actuales."
        )

        for field in self.fields.values():
            field.widget.attrs.update({
                "class": (
                    "w-full rounded-lg border border-slate-300 "
                    "bg-white px-4 py-3 text-slate-900 "
                    "focus:outline-none focus:ring-2 focus:ring-blue-600"
                ),
            })

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("deporte") == OTRO_DEPORTE:
            deporte_otro = cleaned_data.get("deporte_otro", "").strip()
            if not deporte_otro:
                self.add_error("deporte", "Especifica el nombre del deporte.")
            else:
                cleaned_data["deporte"] = deporte_otro
        return cleaned_data