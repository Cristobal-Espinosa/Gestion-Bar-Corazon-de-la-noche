from django.urls import path

from . import views

urlpatterns = [
    path("carta/", views.catalogo, name="catalogo"),
    # Gestión (modo ?gestion=1 de la carta): solo con sesión y solo por POST
    path("carta/cocteles/crear/", views.coctel_crear, name="coctel_crear"),
    path("carta/cocteles/<int:pk>/editar/", views.coctel_editar, name="coctel_editar"),
    path("carta/cocteles/<int:pk>/eliminar/", views.coctel_eliminar, name="coctel_eliminar"),
    path("carta/cocteles/<int:pk>/ingredientes/agregar/", views.receta_agregar, name="receta_agregar"),
    path("carta/ingredientes/<int:pk>/editar/", views.receta_editar, name="receta_editar"),
    path("carta/ingredientes/<int:pk>/quitar/", views.receta_quitar, name="receta_quitar"),
]
