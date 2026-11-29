from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import flash
from .forms import InsumoForm
from .models import CategoriaInsumo, Insumo
from .services import (ErrorDeNegocio, ajustar_stock, editar_insumo, eliminar_insumo, estado_reposicion, formato,
                       mensaje_de_errores, parsear_cantidad, parsear_costo)


def inicio(request):
    # Portada del sistema: solo trabajadores. Quien no inició sesión ve la carta.
    if not request.user.is_authenticated:
        return redirect("catalogo")
    return render(request, "inventario/index.html")


@login_required
def stock(request):
    if request.method == "POST":
        try:
            tipo_cambio = request.POST.get("tipo")
            cantidad = parsear_cantidad(request.POST.get("cantidad", ""))
            # El costo solo se pide al reponer (la reposición se registra como compra).
            costo = parsear_costo(request.POST.get("costo_unitario", "")) if tipo_cambio == "reposicion" else None
            insumo, movimiento, compra = ajustar_stock(
                request.user, request.POST.get("licor"), tipo_cambio, cantidad, costo
            )
        except ErrorDeNegocio as error:
            mensaje, tipo = str(error), "danger"
        else:
            unidad = insumo.get_unidad_medida_display()
            if movimiento is None:
                mensaje, tipo = f"El stock de {insumo.nombre} ya coincide con el conteo; no se registró ningún cambio.", "info"
            else:
                mensaje = f"Stock de {insumo.nombre} actualizado: ahora hay {formato(insumo.stock_actual)} {unidad}."
                if compra:
                    mensaje = f"Compra #{compra.pk} registrada (total ${compra.total:,}). ".replace(",", ".") + mensaje
                tipo = "success"
        flash.guardar(request, mensaje, tipo)
        return redirect("stock")          # Post/Redirect/Get

    # Se calcula en cada visita con el stock de ese momento: si el inventario cambia, la tabla también.
    licores = []
    for i in Insumo.objects.all():
        estado, faltan = estado_reposicion(i)
        licores.append(
            {
                "id": i.id,
                "nombre": i.nombre,
                "stock_ml": i.stock_actual,
                "unidad_label": i.get_unidad_medida_display(),
                "bajo_minimo": i.bajo_minimo,   # stock <= mínimo (pinta el stock en rojo)
                "minimo": i.stock_minimo,
                "estado": estado,               # "bajo" | "minimo" | "ok"
                "faltan": faltan,
                "categoria_id": i.categoria_id,   # para el formulario de edición (modo gestión)
                "unidad": i.unidad_medida,
            }
        )

    # Filtro por estado de stock (RF-07): ?estado=bajo_minimo | sin_stock. Cualquier otro valor equivale a "Todos".
    filtro_estado = request.GET.get("estado", "")
    if filtro_estado == "bajo_minimo":
        licores_tabla = [l for l in licores if l["bajo_minimo"]]          # stock <= mínimo
    elif filtro_estado == "sin_stock":
        licores_tabla = [l for l in licores if l["stock_ml"] == 0]        # stock en cero
    else:
        filtro_estado = ""
        licores_tabla = licores

    # "licores" sigue completa porque la usa el formulario "Actualizar stock"; la tabla usa "licores_tabla".
    return render(
        request,
        "inventario/stock.html",
        {
            "licores": licores,
            "licores_tabla": licores_tabla,
            "filtro_estado": filtro_estado,
            **_contexto_gestion(request),
            **flash.sacar(request),
        },
    )


def _contexto_gestion(request):
    """Modo gestión (?gestion=1): permite agregar, editar y eliminar insumos desde esta pantalla."""
    if request.GET.get("gestion") != "1":
        return {"gestion": False}
    return {
        "gestion": True,
        "categorias_insumo": CategoriaInsumo.objects.all(),
        "unidades": Insumo.UNIDADES,
        "volver": request.get_full_path(),
    }


@login_required
@require_POST
def insumo_crear(request):
    form = InsumoForm(request.POST)
    if form.is_valid():
        insumo = form.save()   # stock_actual queda en 0: se carga con una reposición
        flash.guardar(request, f"Insumo «{insumo.nombre}» creado con stock 0. Carga su stock con una reposición.", "success")
    else:
        flash.guardar(request, mensaje_de_errores(form), "danger")
    return flash.volver(request, "stock", "?gestion=1")


@login_required
@require_POST
def insumo_editar(request, pk):
    insumo = get_object_or_404(Insumo, pk=pk)
    form = InsumoForm(request.POST, instance=insumo)
    if form.is_valid():
        try:
            insumo = editar_insumo(insumo, form)
        except ErrorDeNegocio as error:
            flash.guardar(request, str(error), "danger")
        else:
            flash.guardar(request, f"Insumo «{insumo.nombre}» actualizado.", "success")
    else:
        flash.guardar(request, mensaje_de_errores(form), "danger")
    return flash.volver(request, "stock", "?gestion=1")


@login_required
@require_POST
def insumo_eliminar(request, pk):
    insumo = get_object_or_404(Insumo, pk=pk)
    try:
        nombre = eliminar_insumo(insumo)
    except ErrorDeNegocio as error:
        flash.guardar(request, str(error), "danger")
    else:
        flash.guardar(request, f"Insumo «{nombre}» eliminado.", "success")
    return flash.volver(request, "stock", "?gestion=1")
