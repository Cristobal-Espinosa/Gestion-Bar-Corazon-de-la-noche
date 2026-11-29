from django import forms

from inventario.models import Insumo

from .models import Coctel


def _campo_cantidad():
    return forms.IntegerField(
        label="Cantidad", min_value=1, max_value=100000,
        error_messages={
            "required": "Ingresa la cantidad.",
            "invalid": "La cantidad debe ser un número entero.",
            "min_value": "La cantidad del insumo en la receta debe ser mayor que 0.",
            "max_value": "La cantidad máxima por ingrediente es 100000.",
        },
    )


class CoctelForm(forms.ModelForm):
    """Alta y edición de cócteles. Reutiliza las validaciones del modelo
    (precio no negativo, nombre único...)."""

    class Meta:
        model = Coctel
        fields = ["categoria", "nombre", "descripcion", "precio", "visible", "imagen"]


class IngredienteForm(forms.Form):
    insumo = forms.ModelChoiceField(
        queryset=Insumo.objects.all(), label="Insumo",
        error_messages={"required": "Elige un insumo.", "invalid_choice": "El insumo elegido no existe."},
    )
    cantidad = _campo_cantidad()


class CantidadForm(forms.Form):
    cantidad = _campo_cantidad()
