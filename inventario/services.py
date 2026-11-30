"""Reglas de negocio del stock (sin HTML ni request): se pueden probar por separado."""
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.db import transaction
from django.db.models import ProtectedError

from .models import Compra, DetalleCompra, Insumo, MovimientoInventario, TipoMovimiento

TIPO_VENTA = "Venta"
TIPO_REPOSICION = "Reposición"
TIPO_AJUSTE = "Ajuste por conteo físico"

MAX_STOCK = Decimal("99999999.99")   # límite de la columna (10 dígitos, 2 decimales)
MAX_TOTAL = 2_147_483_647            # límite de Compra.total (entero de la base de datos)


class ErrorDeNegocio(Exception):
    """Error que se le muestra tal cual a quien usa la página."""


def formato(valor):
    """Decimal sin ceros sobrantes: 500.00 -> '500', 2.50 -> '2.5'."""
    valor = Decimal(valor)
    texto = format(valor.normalize(), "f")
    return texto


def estado_reposicion(insumo):
    """Compara el stock actual con el mínimo. Devuelve (estado, faltan):

    * "bajo"   -> stock por debajo del mínimo; `faltan` = lo que falta para llegar al mínimo.
    * "minimo" -> stock exactamente en el mínimo (sin faltante).
    * "ok"     -> stock sobre el mínimo (sin alerta).
    """
    if insumo.stock_actual < insumo.stock_minimo:
        return "bajo", insumo.stock_minimo - insumo.stock_actual
    if insumo.stock_actual == insumo.stock_minimo:
        return "minimo", Decimal("0")
    return "ok", Decimal("0")


def tipo_movimiento(nombre):
    """Obtiene (o crea la primera vez) el tipo de movimiento por su nombre."""
    return TipoMovimiento.objects.get_or_create(nombre=nombre)[0]


def parsear_decimal(texto, nombre="cantidad"):
    """Convierte lo que escribió la persona en Decimal (máx. 2 decimales)."""
    if not str(texto).strip():
        raise ErrorDeNegocio(f"Ingresa {nombre}.")
    try:
        valor = Decimal(str(texto).strip())
    except (InvalidOperation, ValueError):
        raise ErrorDeNegocio(f"Ingresa {nombre} como número.")
    if not valor.is_finite():
        raise ErrorDeNegocio(f"Ingresa {nombre} como número.")
    if abs(valor) > MAX_STOCK:
        raise ErrorDeNegocio(f"El valor de {nombre} es demasiado grande.")
    if valor != valor.quantize(Decimal("0.01")):
        raise ErrorDeNegocio("Usa como máximo 2 decimales.")
    return valor


def parsear_cantidad(texto):
    return parsear_decimal(texto, "una cantidad")


def parsear_costo(texto):
    return parsear_decimal(texto, "el costo por unidad")


@transaction.atomic
def ajustar_stock(usuario, insumo_id, tipo, cantidad, costo_unitario=None):
    """Reposición (suma, se registra como COMPRA) o ajuste por conteo físico (fija el stock).

    Guarda siempre un MovimientoInventario con la diferencia (positiva o negativa).
    La reposición además crea Compra + DetalleCompra; el total lo calcula el sistema
    (cantidad × costo unitario). Devuelve (insumo, movimiento, compra); movimiento es None
    si el conteo coincide con el stock y compra es None salvo en reposiciones.
    """
    try:
        insumo = Insumo.objects.select_for_update().get(pk=insumo_id)
    except (Insumo.DoesNotExist, ValueError, TypeError):
        raise ErrorDeNegocio("El insumo seleccionado no existe.")

    actual = insumo.stock_actual
    if tipo == "reposicion":
        if cantidad <= 0:
            raise ErrorDeNegocio("La reposición debe ser mayor que 0.")
        if costo_unitario is None:
            raise ErrorDeNegocio("Ingresa el costo por unidad.")
        if costo_unitario < 0:
            raise ErrorDeNegocio("El costo por unidad no puede ser negativo.")
        total = int((cantidad * costo_unitario).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if total > MAX_TOTAL:
            raise ErrorDeNegocio("El total de la compra es demasiado grande.")
        nuevo = actual + cantidad
        nombre_tipo, motivo = TIPO_REPOSICION, "Reposición de stock"
    elif tipo == "ajuste":
        if cantidad < 0:
            raise ErrorDeNegocio("El stock contado no puede ser negativo.")
        nuevo = cantidad
        nombre_tipo = TIPO_AJUSTE
        motivo = f"Ajuste por conteo físico (de {formato(actual)} a {formato(nuevo)})"
    else:
        raise ErrorDeNegocio("Tipo de cambio no válido.")

    if nuevo > MAX_STOCK:
        raise ErrorDeNegocio("El stock resultante supera el máximo permitido.")

    diferencia = nuevo - actual
    if diferencia == 0:
        return insumo, None, None   # nada que registrar (un movimiento de 0 no está permitido)

    compra = None
    if tipo == "reposicion":
        # La compra se crea primero: su detalle depende de ella.
        compra = Compra.objects.create(usuario=usuario, total=total)
        DetalleCompra.objects.create(compra=compra, insumo=insumo, cantidad=cantidad, costo_unitario=costo_unitario)
        motivo = f"Reposición de stock (Compra #{compra.pk})"

    insumo.stock_actual = nuevo
    insumo.save(update_fields=["stock_actual"])
    movimiento = MovimientoInventario.objects.create(
        insumo=insumo, usuario=usuario, tipo_movimiento=tipo_movimiento(nombre_tipo),
        cantidad=diferencia, motivo=motivo,
    )
    return insumo, movimiento, compra


def mensaje_de_errores(*formularios):
    """Junta los errores de uno o más formularios en un solo texto para mostrar en pantalla."""
    partes = []
    for form in formularios:
        if hasattr(form, "mensajes"):                 # formularios propios (p. ej. varias filas de ingredientes)
            partes.extend(form.mensajes())
            continue
        for campo, errores in form.errors.items():
            etiqueta = "" if campo == "__all__" else f"{form.fields[campo].label or campo}: "
            partes.append(etiqueta + " ".join(str(e) for e in errores))
    return "No se pudo guardar. " + " | ".join(partes)


def _usos_del_insumo(insumo):
    """Motivos por los que un insumo ya tiene historial o se usa en la carta."""
    motivos = []
    cocteles = sorted(insumo.recetas.values_list("coctel__nombre", flat=True))
    if cocteles:
        motivos.append("lo usan las recetas de " + ", ".join(cocteles))
    if insumo.movimientos.exists():
        motivos.append("tiene movimientos de inventario registrados")
    if insumo.detalles_compra.exists():
        motivos.append("tiene compras registradas")
    return motivos


@transaction.atomic
def editar_insumo(insumo, form):
    """Guarda los cambios de un insumo (formulario ya válido).

    El stock actual no se toca aquí (solo con reposición o ajuste, que dejan movimiento).
    La unidad de medida solo se puede cambiar si el insumo aún no tiene recetas ni historial.
    """
    if "unidad_medida" in form.changed_data and _usos_del_insumo(insumo):
        raise ErrorDeNegocio(
            f"No se puede cambiar la unidad de {insumo.nombre}: "
            + "; ".join(_usos_del_insumo(insumo)) + ". Cambiarla dejaría datos incoherentes."
        )
    return form.save()


@transaction.atomic
def eliminar_insumo(insumo):
    """Elimina un insumo solo si ninguna receta lo usa y no tiene movimientos ni compras."""
    motivos = _usos_del_insumo(insumo)
    if motivos:
        raise ErrorDeNegocio(f"No se puede eliminar {insumo.nombre}: " + "; ".join(motivos) + ".")
    nombre = insumo.nombre
    try:
        insumo.delete()
    except ProtectedError:
        raise ErrorDeNegocio(f"No se puede eliminar {nombre}: otros datos dependen de él.")
    return nombre
