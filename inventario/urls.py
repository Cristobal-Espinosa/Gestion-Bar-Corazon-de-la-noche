from django.urls import path

from . import views

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("stock/", views.stock, name="stock"),
    path("stock/insumos/crear/", views.insumo_crear, name="insumo_crear"),
    path("stock/insumos/<int:pk>/editar/", views.insumo_editar, name="insumo_editar"),
    path("stock/insumos/<int:pk>/eliminar/", views.insumo_eliminar, name="insumo_eliminar"),
]
