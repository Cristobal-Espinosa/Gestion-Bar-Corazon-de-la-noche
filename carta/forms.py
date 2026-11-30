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


class IngredientesForm:
    """Varias filas de ingrediente (insumo + cantidad) enviadas con los mismos nombres de campo,
    como en el admin de Django: un botón agrega otra fila y todas viajan en un solo envío.

    * Las filas totalmente vacías se ignoran.
    * Cada fila se valida con `IngredienteForm` (mismos mensajes de siempre).
    * Un insumo no puede repetirse en la lista.
    * Es todo o nada: si una fila falla, no se guarda ninguna.
    """

    MAX_FILAS = 30

    def __init__(self, data):
        self.filas = []          # [(insumo, cantidad)] ya validadas
        self._errores = []
        insumos, cantidades = data.getlist("insumo"), data.getlist("cantidad")
        total = max(len(insumos), len(cantidades))
        if total > self.MAX_FILAS:
            self._errores.append(f"Máximo {self.MAX_FILAS} ingredientes por envío.")
            return
        insumos += [""] * (total - len(insumos))
        cantidades += [""] * (total - len(cantidades))

        vistos = {}
        for posicion, (insumo_id, cantidad) in enumerate(zip(insumos, cantidades), start=1):
            if not insumo_id.strip() and not cantidad.strip():
                continue                                     # fila vacía: se ignora
            fila = IngredienteForm({"insumo": insumo_id, "cantidad": cantidad})
            if not fila.is_valid():
                for errores in fila.errors.values():
                    self._errores.append(f"Ingrediente {posicion}: " + " ".join(str(e) for e in errores))
                continue
            insumo = fila.cleaned_data["insumo"]
            if insumo.pk in vistos:
                self._errores.append(
                    f"Ingrediente {posicion}: {insumo.nombre} está repetido (ya aparece en el ingrediente {vistos[insumo.pk]})."
                )
                continue
            vistos[insumo.pk] = posicion
            self.filas.append((insumo, fila.cleaned_data["cantidad"]))
        if not self.filas and not self._errores:
            self._errores.append("Agrega al menos un ingrediente.")

    def is_valid(self):
        return not self._errores

    def mensajes(self):
        return list(self._errores)
