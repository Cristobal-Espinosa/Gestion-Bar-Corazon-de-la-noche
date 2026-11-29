from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST

from inventario import flash
from inventario.models import Insumo
from inventario.services import ErrorDeNegocio, mensaje_de_errores

from .forms import CantidadForm, CoctelForm, IngredientesForm
from .models import CategoriaCoctel, Coctel, RecetaCoctel
from .services import (agregar_ingredientes, cambiar_cantidad, crear_coctel, disponibilidad, eliminar_coctel,
                       quitar_ingrediente)


def _categoria_seleccionada(request):
    """Categoría pedida con ?categoria=<id>. Si falta o no es válida, equivale a "Todas"."""
    valor = request.GET.get("categoria", "")
    if valor.isascii() and valor.isdigit() and len(valor) <= 9:
        return CategoriaCoctel.objects.filter(pk=int(valor)).first()
    return None


def catalogo(request):
    categoria_sel = _categoria_seleccionada(request)
    # Modo gestión (?gestion=1): solo con sesión iniciada. Muestra también los cócteles ocultos
    # para poder editarlos, volver a mostrarlos o eliminarlos.
    gestion = request.user.is_authenticated and request.GET.get("gestion") == "1"
    cocteles = (
        (Coctel.objects.all() if gestion else Coctel.objects.filter(visible=True))
        .select_related("categoria")
        .prefetch_related("recetas__insumo")
        .order_by("categoria__nombre", "nombre")   # orden base: categoría y luego nombre
    )
    if categoria_sel:
        cocteles = cocteles.filter(categoria=categoria_sel)
    items = []
    for c in cocteles:
        disponible, faltan = disponibilidad(c)
        items.append({"obj": c, "disponible": disponible, "faltan": faltan, "oculto": not c.visible})
    # Disponibles primero y no disponibles después. sort() es estable: dentro de cada
    # grupo se conserva el orden base (categoría y nombre). Se calcula en cada visita,
    # así que si baja el stock de un insumo el cóctel cambia de grupo solo.
    items.sort(key=lambda item: not item["disponible"])
    contexto = {
        "cocteles": items,
        "categorias": CategoriaCoctel.objects.all(),   # todas, tengan o no cócteles visibles
        "categoria_sel": categoria_sel,                # None = "Todas"
        "gestion": gestion,
    }
    if request.user.is_authenticated:
        contexto.update(flash.sacar(request))          # aviso tras agregar, editar o eliminar
    if gestion:
        contexto["insumos"] = Insumo.objects.all()     # para los selectores de ingredientes
        contexto["volver"] = request.get_full_path()   # para regresar a esta misma vista
    return render(request, "inventario/menu.html", contexto)


# --- Gestión de cócteles e ingredientes (solo con sesión; todas por POST) ---

def _volver(request):
    return flash.volver(request, "catalogo", "?gestion=1")


@login_required
@require_POST
def coctel_crear(request):
    form = CoctelForm(request.POST, request.FILES)
    ingredientes = IngredientesForm(request.POST)
    valido_coctel, valido_ingredientes = form.is_valid(), ingredientes.is_valid()   # se validan ambos
    if valido_coctel and valido_ingredientes:
        coctel = crear_coctel(form, ingredientes)
        n = len(ingredientes.filas)
        flash.guardar(request, f"Cóctel «{coctel.nombre}» creado con {n} ingrediente{'s' if n != 1 else ''}.", "success")
    else:
        flash.guardar(request, mensaje_de_errores(form, ingredientes), "danger")
    return _volver(request)


@login_required
@require_POST
def coctel_editar(request, pk):
    coctel = get_object_or_404(Coctel, pk=pk)
    form = CoctelForm(request.POST, request.FILES, instance=coctel)
    if form.is_valid():
        coctel = form.save()
        flash.guardar(request, f"Cóctel «{coctel.nombre}» actualizado.", "success")
    else:
        flash.guardar(request, mensaje_de_errores(form), "danger")
    return _volver(request)


@login_required
@require_POST
def coctel_eliminar(request, pk):
    coctel = get_object_or_404(Coctel, pk=pk)
    try:
        nombre = eliminar_coctel(coctel)
    except ErrorDeNegocio as error:
        flash.guardar(request, str(error), "danger")
    else:
        flash.guardar(request, f"Cóctel «{nombre}» eliminado.", "success")
    return _volver(request)


@login_required
@require_POST
def receta_agregar(request, pk):
    coctel = get_object_or_404(Coctel, pk=pk)
    ingredientes = IngredientesForm(request.POST)
    if ingredientes.is_valid():
        try:
            n = agregar_ingredientes(coctel, ingredientes)
        except ErrorDeNegocio as error:
            flash.guardar(request, str(error), "danger")
        else:
            texto = "Ingrediente agregado" if n == 1 else f"{n} ingredientes agregados"
            flash.guardar(request, f"{texto} a «{coctel.nombre}».", "success")
    else:
        flash.guardar(request, mensaje_de_errores(ingredientes), "danger")
    return _volver(request)


@login_required
@require_POST
def receta_editar(request, pk):
    receta = get_object_or_404(RecetaCoctel.objects.select_related("coctel", "insumo"), pk=pk)
    form = CantidadForm(request.POST)
    if form.is_valid():
        cambiar_cantidad(receta, form.cleaned_data["cantidad"])
        flash.guardar(request, f"Cantidad de {receta.insumo.nombre} actualizada en «{receta.coctel.nombre}».", "success")
    else:
        flash.guardar(request, mensaje_de_errores(form), "danger")
    return _volver(request)


@login_required
@require_POST
def receta_quitar(request, pk):
    receta = get_object_or_404(RecetaCoctel.objects.select_related("coctel", "insumo"), pk=pk)
    coctel = receta.coctel
    try:
        nombre = quitar_ingrediente(receta)
    except ErrorDeNegocio as error:
        flash.guardar(request, str(error), "danger")
    else:
        flash.guardar(request, f"{nombre} quitado de la receta de «{coctel.nombre}».", "success")
    return _volver(request)
