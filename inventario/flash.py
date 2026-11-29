"""Aviso de un solo uso que sobrevive a una redirección (patrón Post/Redirect/Get).

Evita que al refrescar la página después de registrar algo se repita el POST
(y, por ejemplo, se registre la venta dos veces).
"""


def guardar(request, mensaje, tipo):
    request.session["flash"] = {"mensaje": mensaje, "tipo": tipo}


def sacar(request):
    return request.session.pop("flash", None) or {}


def volver(request, nombre_url, parametros=""):
    """Redirige a la página de la que venía el formulario (campo oculto "volver").

    Solo acepta direcciones de este mismo sitio; si falta o no es válida, usa `nombre_url`.
    """
    from django.shortcuts import redirect
    from django.urls import reverse
    from django.utils.http import url_has_allowed_host_and_scheme

    destino = request.POST.get("volver", "")
    if destino and url_has_allowed_host_and_scheme(destino, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(destino)
    return redirect(reverse(nombre_url) + parametros)
