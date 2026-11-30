from django.db import transaction
from django.db.models import ProtectedError

from inventario.services import ErrorDeNegocio

from .models import RecetaCoctel


def disponibilidad(coctel):
    """Devuelve (disponible, faltan) calculado con el stock actual.

    Un cóctel está disponible si tiene receta y TODOS sus insumos alcanzan
    para una preparación. `faltan` lista los insumos insuficientes.
    """
    recetas = list(coctel.recetas.all())  # usa prefetch si existe
    faltan = [r.insumo.nombre for r in recetas if r.insumo.stock_actual < r.cantidad]
    return (bool(recetas) and not faltan), faltan



@transaction.atomic
def crear_coctel(form_coctel, ingredientes):
    """Crea el cóctel junto con todos sus ingredientes (formularios ya válidos).

    Todo o nada: así ningún cóctel nace sin receta.
    """
    coctel = form_coctel.save()
    for insumo, cantidad in ingredientes.filas:
        RecetaCoctel.objects.create(coctel=coctel, insumo=insumo, cantidad=cantidad)
    return coctel


def eliminar_coctel(coctel):
    """Elimina un cóctel (y su receta) solo si no tiene ventas registradas.

    Si ya se vendió, se conserva el historial: se sugiere ocultarlo de la carta.
    """
    ventas = coctel.detalles_venta.count()
    if ventas:
        raise ErrorDeNegocio(
            f"No se puede eliminar {coctel.nombre}: tiene {ventas} venta(s) registrada(s). "
            "Para sacarlo de la carta, edítalo y desmarca «Visible en la carta»."
        )
    nombre = coctel.nombre
    try:
        coctel.delete()
    except ProtectedError:
        raise ErrorDeNegocio(f"No se puede eliminar {nombre}: otros datos dependen de él.")
    return nombre


@transaction.atomic
def agregar_ingredientes(coctel, ingredientes):
    """Agrega varios ingredientes a la receta (todo o nada). Ninguno puede estar ya en la receta."""
    existentes = set(coctel.recetas.values_list("insumo_id", flat=True))
    repetidos = [insumo.nombre for insumo, _ in ingredientes.filas if insumo.pk in existentes]
    if repetidos:
        verbo = "ya está" if len(repetidos) == 1 else "ya están"
        raise ErrorDeNegocio(
            f"{', '.join(repetidos)} {verbo} en la receta de {coctel.nombre}. "
            "Cambia su cantidad con «Guardar» en su fila. No se agregó ningún ingrediente."
        )
    for insumo, cantidad in ingredientes.filas:
        RecetaCoctel.objects.create(coctel=coctel, insumo=insumo, cantidad=cantidad)
    return len(ingredientes.filas)


def cambiar_cantidad(receta, cantidad):
    receta.cantidad = cantidad
    receta.save(update_fields=["cantidad"])
    return receta


@transaction.atomic
def quitar_ingrediente(receta):
    """Quita un ingrediente, pero nunca el último: todo cóctel necesita al menos uno."""
    ingredientes = list(receta.coctel.recetas.select_for_update())
    if len(ingredientes) <= 1:
        raise ErrorDeNegocio(
            f"{receta.coctel.nombre} necesita al menos un ingrediente. "
            "Agrega otro antes de quitar este, o elimina el cóctel."
        )
    nombre = receta.insumo.nombre
    receta.delete()
    return nombre
