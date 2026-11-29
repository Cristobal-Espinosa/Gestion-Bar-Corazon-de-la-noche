from django import forms

from .models import Insumo


class InsumoForm(forms.ModelForm):
    """Alta y edición de insumos. El stock actual NO está aquí: un insumo nuevo parte en 0
    y su stock cambia solo con reposiciones, ajustes o ventas (que dejan movimiento)."""

    class Meta:
        model = Insumo
        fields = ["categoria", "nombre", "unidad_medida", "stock_minimo"]
