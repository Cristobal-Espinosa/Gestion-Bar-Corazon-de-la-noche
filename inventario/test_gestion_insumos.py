"""Modo gestión de stock: agregar, editar y eliminar insumos (solo con sesión)."""
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from carta.models import CategoriaCoctel, Coctel, RecetaCoctel
from inventario.tests import crear_trabajador

from .models import CategoriaInsumo, Compra, Insumo, MovimientoInventario

GESTION = reverse("stock") + "?gestion=1"


class Base(TestCase):
    def setUp(self):
        self.user = crear_trabajador()
        self.cat = CategoriaInsumo.objects.create(nombre="Licores")
        self.ron = Insumo.objects.create(categoria=self.cat, nombre="Ron", stock_actual=500, stock_minimo=100)

    def entrar(self):
        self.client.force_login(self.user)

    def datos(self, **cambios):
        d = {"nombre": "Gin", "categoria": self.cat.pk, "unidad_medida": "ml", "stock_minimo": "100"}
        d.update(cambios)
        return d


class Acceso(Base):
    def test_sin_sesion_nada_es_accesible(self):
        for url in (GESTION, reverse("insumo_crear"), reverse("insumo_editar", args=[self.ron.pk]),
                    reverse("insumo_eliminar", args=[self.ron.pk])):
            r = self.client.post(url, self.datos()) if "stock/insumos" in url else self.client.get(url)
            self.assertEqual(r.status_code, 302)
            self.assertTrue(r["Location"].startswith(reverse("login")), url)
        self.assertEqual(Insumo.objects.count(), 1)

    def test_las_acciones_solo_aceptan_post(self):
        self.entrar()
        self.assertEqual(self.client.get(reverse("insumo_eliminar", args=[self.ron.pk])).status_code, 405)
        self.assertTrue(Insumo.objects.filter(pk=self.ron.pk).exists())

    def test_los_controles_solo_aparecen_en_modo_gestion(self):
        self.entrar()
        normal = self.client.get(reverse("stock")).content.decode()
        self.assertIn("Gestionar insumos", normal)
        for texto in ("Agregar insumo", "insumo_eliminar", "/eliminar/", 'id="crear-insumo"'):
            self.assertNotIn(texto, normal)
        gestion = self.client.get(GESTION).content.decode()
        for texto in ("Agregar insumo", reverse("insumo_eliminar", args=[self.ron.pk]), 'id="crear-insumo"',
                      f'id="editar-insumo-{self.ron.pk}"', "Salir del modo gestión"):
            self.assertIn(texto, gestion)

    def test_el_filtro_por_estado_conserva_el_modo_gestion(self):
        self.entrar()
        self.assertContains(self.client.get(GESTION + "&estado=sin_stock"), 'name="gestion" value="1"')


class CrearInsumo(Base):
    def setUp(self):
        super().setUp(); self.entrar()

    def crear(self, **cambios):
        return self.client.post(reverse("insumo_crear"), self.datos(**cambios), follow=True)

    def test_crea_el_insumo_con_stock_cero(self):
        r = self.crear()
        gin = Insumo.objects.get(nombre="Gin")
        self.assertEqual((gin.stock_actual, gin.stock_minimo, gin.unidad_medida, gin.categoria), (0, 100, "ml", self.cat))
        self.assertContains(r, "Insumo «Gin» creado con stock 0")
        self.assertEqual(MovimientoInventario.objects.count(), 0)

    def test_no_se_puede_fijar_el_stock_inicial_por_esta_via(self):
        self.crear(stock_actual="999")
        self.assertEqual(Insumo.objects.get(nombre="Gin").stock_actual, 0)

    def test_restricciones_con_mensaje_claro_y_sin_crear_nada(self):
        casos = [({"nombre": "Ron"}, "Ya existe un insumo con ese nombre."),
                 ({"stock_minimo": "-1"}, "El stock mínimo no puede ser menor a 1."),
                 ({"stock_minimo": "0"}, "El stock mínimo no puede ser menor a 1."),
                 ({"nombre": ""}, "obligatorio"), ({"unidad_medida": "kg"}, "opciones disponibles"),
                 ({"categoria": "9999"}, "no está entre las disponibles"), ({"stock_minimo": "abc"}, "Introduzca un número")]
        for cambios, texto in casos:
            r = self.crear(**cambios)
            self.assertContains(r, "No se pudo guardar", msg_prefix=str(cambios))
            self.assertContains(r, texto, msg_prefix=str(cambios))
        self.assertEqual(Insumo.objects.count(), 1)

    def test_aparece_en_la_tabla_de_stock(self):
        r = self.crear(unidad_medida="cdta", nombre="Azúcar")
        self.assertContains(r, "<td>Azúcar</td>")


class EditarInsumo(Base):
    def setUp(self):
        super().setUp(); self.entrar()

    def editar(self, **cambios):
        return self.client.post(reverse("insumo_editar", args=[self.ron.pk]), self.datos(nombre="Ron", **cambios), follow=True)

    def test_cambia_nombre_y_minimo(self):
        r = self.client.post(reverse("insumo_editar", args=[self.ron.pk]), self.datos(nombre="Ron añejo", stock_minimo="250"), follow=True)
        self.ron.refresh_from_db()
        self.assertEqual((self.ron.nombre, self.ron.stock_minimo), ("Ron añejo", 250))
        self.assertContains(r, "actualizado")

    def test_editar_no_toca_el_stock_actual(self):
        self.editar(stock_actual="1")
        self.ron.refresh_from_db()
        self.assertEqual(self.ron.stock_actual, Decimal("500"))

    def test_aviso_de_reposicion_se_recalcula_con_el_nuevo_minimo(self):
        self.editar(stock_minimo="600")
        r = self.client.get(reverse("stock"))
        self.assertContains(r, "Faltan 100 ml")

    def test_nombre_repetido_o_minimo_negativo_rechazados(self):
        otro = Insumo.objects.create(categoria=self.cat, nombre="Gin", stock_actual=0, stock_minimo=0)
        r = self.client.post(reverse("insumo_editar", args=[otro.pk]), self.datos(nombre="Ron"), follow=True)
        self.assertContains(r, "Ya existe un insumo con ese nombre.")
        r = self.editar(stock_minimo="-5")
        self.assertContains(r, "El stock mínimo no puede ser menor a 1.")
        self.ron.refresh_from_db(); self.assertEqual(self.ron.stock_minimo, 100)

    def test_la_unidad_no_se_cambia_si_ya_tiene_historial_o_recetas(self):
        self.client.post(reverse("stock"), {"licor": self.ron.pk, "tipo": "ajuste", "cantidad": "400"})   # crea movimiento
        r = self.editar(unidad_medida="g")
        self.ron.refresh_from_db()
        self.assertEqual(self.ron.unidad_medida, "ml")
        self.assertContains(r, "No se puede cambiar la unidad de Ron")

    def test_la_unidad_se_puede_cambiar_si_el_insumo_no_se_ha_usado(self):
        nuevo = Insumo.objects.create(categoria=self.cat, nombre="Sal", stock_actual=0, stock_minimo=0)
        self.client.post(reverse("insumo_editar", args=[nuevo.pk]), self.datos(nombre="Sal", unidad_medida="g"))
        nuevo.refresh_from_db()
        self.assertEqual(nuevo.unidad_medida, "g")


class EliminarInsumo(Base):
    def setUp(self):
        super().setUp(); self.entrar()

    def eliminar(self, insumo):
        return self.client.post(reverse("insumo_eliminar", args=[insumo.pk]), follow=True)

    def test_un_insumo_sin_uso_se_elimina(self):
        sal = Insumo.objects.create(categoria=self.cat, nombre="Sal", stock_actual=0, stock_minimo=0)
        r = self.eliminar(sal)
        self.assertFalse(Insumo.objects.filter(pk=sal.pk).exists())
        self.assertContains(r, "Insumo «Sal» eliminado")
        self.assertNotContains(r, "<td>Sal</td>")

    def test_un_insumo_usado_en_una_receta_no_se_elimina_y_dice_en_cual(self):
        mojito = Coctel.objects.create(categoria=CategoriaCoctel.objects.create(nombre="Clásicos"), nombre="Mojito", precio=1)
        RecetaCoctel.objects.create(coctel=mojito, insumo=self.ron, cantidad=60)
        r = self.eliminar(self.ron)
        self.assertTrue(Insumo.objects.filter(pk=self.ron.pk).exists())
        self.assertContains(r, "No se puede eliminar Ron")
        self.assertContains(r, "las recetas de Mojito")

    def test_un_insumo_con_movimientos_no_se_elimina(self):
        self.client.post(reverse("stock"), {"licor": self.ron.pk, "tipo": "ajuste", "cantidad": "400"})
        r = self.eliminar(self.ron)
        self.assertTrue(Insumo.objects.filter(pk=self.ron.pk).exists())
        self.assertContains(r, "movimientos de inventario")
        self.assertEqual(MovimientoInventario.objects.count(), 1)

    def test_un_insumo_con_compras_no_se_elimina(self):
        self.client.post(reverse("stock"), {"licor": self.ron.pk, "tipo": "reposicion", "cantidad": "100", "costo_unitario": "16"})
        r = self.eliminar(self.ron)
        self.assertTrue(Insumo.objects.filter(pk=self.ron.pk).exists())
        self.assertContains(r, "compras registradas")
        self.assertEqual(Compra.objects.count(), 1)

    def test_flujo_completo_crear_eliminar_y_luego_con_historial_ya_no(self):
        self.client.post(reverse("insumo_crear"), self.datos(nombre="Gin"))
        gin = Insumo.objects.get(nombre="Gin")
        self.eliminar(gin)
        self.assertFalse(Insumo.objects.filter(nombre="Gin").exists())          # recién creado: se puede borrar
        self.client.post(reverse("insumo_crear"), self.datos(nombre="Gin"))
        gin = Insumo.objects.get(nombre="Gin")
        self.client.post(reverse("stock"), {"licor": gin.pk, "tipo": "reposicion", "cantidad": "750", "costo_unitario": "16"})
        self.eliminar(gin)
        self.assertTrue(Insumo.objects.filter(nombre="Gin").exists())           # con historial: protegido
