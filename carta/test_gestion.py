"""Modo gestión de la carta: agregar, editar y eliminar cócteles e ingredientes (solo con sesión)."""
from html.parser import HTMLParser

from django.test import TestCase
from django.urls import reverse

from inventario.models import CategoriaInsumo, Insumo
from inventario.tests import crear_trabajador
from ventas.models import DetalleVenta, Venta

from .models import CategoriaCoctel, Coctel, RecetaCoctel

GESTION = reverse("catalogo") + "?gestion=1"


class Base(TestCase):
    def setUp(self):
        self.user = crear_trabajador()
        self.cat = CategoriaCoctel.objects.create(nombre="Clásicos")
        cat_insumo = CategoriaInsumo.objects.create(nombre="Licores")
        self.ron = Insumo.objects.create(categoria=cat_insumo, nombre="Ron", stock_actual=500, stock_minimo=100)
        self.gin = Insumo.objects.create(categoria=cat_insumo, nombre="Gin", stock_actual=0, stock_minimo=100)
        self.mojito = Coctel.objects.create(categoria=self.cat, nombre="Mojito", precio=5500)
        self.receta_ron = RecetaCoctel.objects.create(coctel=self.mojito, insumo=self.ron, cantidad=60)

    def entrar(self):
        self.client.force_login(self.user)

    def datos_coctel(self, **cambios):
        datos = {"nombre": "Daiquiri", "categoria": self.cat.pk, "precio": "5000", "descripcion": "Ron y lima",
                 "visible": "on", "insumo": self.ron.pk, "cantidad": "60"}
        datos.update(cambios)
        return {k: v for k, v in datos.items() if v is not None}

    def mensaje(self, respuesta):
        return respuesta.context["mensaje"] if respuesta.context and "mensaje" in respuesta.context else ""


class AccesoAlModoGestion(Base):
    def test_visitante_no_ve_ningun_control_de_gestion(self):
        html = self.client.get(GESTION).content.decode()
        for texto in ("Gestionar carta", "Agregar cóctel", "crear-coctel", "editar-", "Salir del modo gestión", "5500"):
            self.assertNotIn(texto, html)

    def test_visitante_no_puede_usar_ninguna_accion(self):
        antes = (Coctel.objects.count(), RecetaCoctel.objects.count())
        urls = [reverse("coctel_crear"), reverse("coctel_editar", args=[self.mojito.pk]),
                reverse("coctel_eliminar", args=[self.mojito.pk]), reverse("receta_agregar", args=[self.mojito.pk]),
                reverse("receta_editar", args=[self.receta_ron.pk]), reverse("receta_quitar", args=[self.receta_ron.pk])]
        for url in urls:
            r = self.client.post(url, self.datos_coctel())
            self.assertEqual(r.status_code, 302)
            self.assertTrue(r["Location"].startswith(reverse("login")), url)
        self.assertEqual((Coctel.objects.count(), RecetaCoctel.objects.count()), antes)

    def test_las_acciones_solo_aceptan_post(self):
        self.entrar()
        for url in (reverse("coctel_crear"), reverse("coctel_eliminar", args=[self.mojito.pk]),
                    reverse("receta_quitar", args=[self.receta_ron.pk])):
            self.assertEqual(self.client.get(url).status_code, 405)
        self.assertTrue(Coctel.objects.filter(pk=self.mojito.pk).exists())

    def test_con_sesion_aparece_el_boton_y_el_modo_muestra_los_controles(self):
        self.entrar()
        self.assertContains(self.client.get(reverse("catalogo")), "Gestionar carta")
        html = self.client.get(GESTION).content.decode()
        for texto in ("Agregar cóctel", 'id="crear-coctel"', f'id="editar-{self.mojito.pk}"', "Salir del modo gestión",
                      "Agregar ingrediente", reverse("coctel_eliminar", args=[self.mojito.pk])):
            self.assertIn(texto, html)

    def test_la_pagina_queda_bien_cerrada_en_modo_gestion(self):
        self.entrar()

        class Contador(HTMLParser):
            nivel = minimo = 0
            def handle_starttag(self, tag, attrs):
                if tag == "div": self.nivel += 1
            def handle_endtag(self, tag):
                if tag == "div":
                    self.nivel -= 1; self.minimo = min(self.minimo, self.nivel)

        for url in (reverse("catalogo"), GESTION, GESTION + f"&categoria={self.cat.pk}"):
            c = Contador(); c.feed(self.client.get(url).content.decode())
            self.assertEqual((c.nivel, c.minimo), (0, 0), url)

    def test_los_filtros_por_categoria_conservan_el_modo_gestion(self):
        self.entrar()
        html = self.client.get(GESTION).content.decode()
        self.assertIn(f"?categoria={self.cat.pk}&amp;gestion=1", html)


class CrearCoctel(Base):
    def setUp(self):
        super().setUp(); self.entrar()

    def crear(self, **cambios):
        return self.client.post(reverse("coctel_crear"), self.datos_coctel(**cambios), follow=True)

    def test_crea_el_coctel_con_su_primer_ingrediente(self):
        r = self.crear()
        c = Coctel.objects.get(nombre="Daiquiri")
        self.assertEqual((c.precio, c.categoria, c.visible), (5000, self.cat, True))
        self.assertEqual([(x.insumo, x.cantidad) for x in c.recetas.all()], [(self.ron, 60)])
        self.assertContains(r, "Cóctel «Daiquiri» creado")

    def test_el_nuevo_coctel_aparece_en_la_carta_publica_como_disponible(self):
        self.crear()
        self.client.logout()
        items = {i["obj"].nombre: i for i in self.client.get(reverse("catalogo")).context["cocteles"]}
        self.assertTrue(items["Daiquiri"]["disponible"])

    def test_restricciones_se_muestran_con_mensaje_claro_y_no_crean_nada(self):
        casos = [({"precio": "-1"}, "El precio de venta no puede ser negativo."),
                 ({"nombre": "Mojito"}, "Ya existe un cóctel con ese nombre."),
                 ({"cantidad": "0"}, "La cantidad del insumo en la receta debe ser mayor que 0."),
                 ({"cantidad": "-5"}, "debe ser mayor que 0"),
                 ({"cantidad": "abc"}, "número entero"),
                 ({"nombre": ""}, "obligatorio"),
                 ({"insumo": "9999"}, "no existe"),
                 ({"insumo": None}, "Elige un insumo.")]
        for cambios, texto in casos:
            r = self.crear(**cambios)
            self.assertContains(r, texto, msg_prefix=str(cambios))
            self.assertContains(r, "No se pudo guardar")
        self.assertEqual(Coctel.objects.count(), 1)          # solo el Mojito original
        self.assertEqual(RecetaCoctel.objects.count(), 1)

    def test_ningun_coctel_nace_sin_receta(self):
        self.crear(cantidad="0")
        self.assertFalse(Coctel.objects.filter(nombre="Daiquiri").exists())

    def test_precio_cero_es_caso_limite_valido(self):
        self.crear(nombre="Agua", precio="0")
        self.assertTrue(Coctel.objects.filter(nombre="Agua").exists())


class VariosIngredientesAlCrear(Base):
    """Varias filas de ingrediente por envío (botón «Agregar otro ingrediente»)."""

    def setUp(self):
        super().setUp(); self.entrar()
        self.vodka = Insumo.objects.create(categoria=self.ron.categoria, nombre="Vodka", stock_actual=300, stock_minimo=50)

    def crear(self, insumos, cantidades, **cambios):
        datos = self.datos_coctel(**cambios); datos.pop("insumo"); datos.pop("cantidad")
        datos["insumo"], datos["cantidad"] = insumos, cantidades          # listas = varias filas
        return self.client.post(reverse("coctel_crear"), datos, follow=True)

    def test_crea_el_coctel_con_varios_ingredientes(self):
        r = self.crear([self.ron.pk, self.gin.pk, self.vodka.pk], ["60", "30", "15"])
        c = Coctel.objects.get(nombre="Daiquiri")
        self.assertEqual(sorted((x.insumo.nombre, x.cantidad) for x in c.recetas.all()), [("Gin", 30), ("Ron", 60), ("Vodka", 15)])
        self.assertContains(r, "creado con 3 ingredientes")

    def test_un_solo_ingrediente_sigue_funcionando(self):
        r = self.crear([self.ron.pk], ["60"])
        self.assertContains(r, "creado con 1 ingrediente.")

    def test_las_filas_vacias_se_ignoran(self):
        self.crear([self.ron.pk, "", ""], ["60", "", ""])
        self.assertEqual(Coctel.objects.get(nombre="Daiquiri").recetas.count(), 1)

    def test_sin_ninguna_fila_con_datos_no_se_crea_nada(self):
        r = self.crear(["", ""], ["", ""])
        self.assertContains(r, "Agrega al menos un ingrediente.")
        self.assertFalse(Coctel.objects.filter(nombre="Daiquiri").exists())

    def test_una_fila_invalida_cancela_todo_y_dice_cual(self):
        r = self.crear([self.ron.pk, self.gin.pk], ["60", "0"])
        self.assertContains(r, "Ingrediente 2: La cantidad del insumo en la receta debe ser mayor que 0.")
        self.assertFalse(Coctel.objects.filter(nombre="Daiquiri").exists())
        self.assertEqual(RecetaCoctel.objects.count(), 1)               # solo la del Mojito original

    def test_insumo_repetido_en_la_misma_lista_rechazado(self):
        r = self.crear([self.ron.pk, self.gin.pk, self.ron.pk], ["60", "30", "10"])
        self.assertContains(r, "Ingrediente 3: Ron está repetido (ya aparece en el ingrediente 1)")
        self.assertFalse(Coctel.objects.filter(nombre="Daiquiri").exists())

    def test_se_reportan_los_errores_de_varias_filas_y_del_coctel_a_la_vez(self):
        r = self.crear([self.ron.pk, "9999"], ["abc", "5"], precio="-1")
        self.assertContains(r, "El precio de venta no puede ser negativo.")
        self.assertContains(r, "Ingrediente 1: La cantidad debe ser un número entero.")
        self.assertContains(r, "Ingrediente 2: El insumo elegido no existe.")

    def test_limite_de_filas_por_envio(self):
        n = 31
        r = self.crear([self.ron.pk] * n, ["1"] * n)
        self.assertContains(r, "Máximo 30 ingredientes por envío.")
        self.assertFalse(Coctel.objects.filter(nombre="Daiquiri").exists())

    def test_el_nuevo_coctel_calcula_la_disponibilidad_con_todos_sus_ingredientes(self):
        self.crear([self.ron.pk, self.gin.pk], ["60", "30"])            # el gin no tiene stock
        item = [i for i in self.client.get(GESTION).context["cocteles"] if i["obj"].nombre == "Daiquiri"][0]
        self.assertFalse(item["disponible"]); self.assertEqual(item["faltan"], ["Gin"])


class EditarCoctel(Base):
    def setUp(self):
        super().setUp(); self.entrar()

    def editar(self, coctel=None, **cambios):
        datos = self.datos_coctel(nombre="Mojito", **cambios)
        return self.client.post(reverse("coctel_editar", args=[(coctel or self.mojito).pk]), datos, follow=True)

    def test_cambia_precio_y_descripcion(self):
        r = self.editar(precio="6000", descripcion="Nueva")
        self.mojito.refresh_from_db()
        self.assertEqual((self.mojito.precio, self.mojito.descripcion), (6000, "Nueva"))
        self.assertContains(r, "Cóctel «Mojito» actualizado")

    def test_precio_negativo_rechazado_sin_cambios(self):
        r = self.editar(precio="-10")
        self.mojito.refresh_from_db()
        self.assertEqual(self.mojito.precio, 5500)
        self.assertContains(r, "El precio de venta no puede ser negativo.")

    def test_nombre_repetido_rechazado_pero_conservar_el_propio_nombre_es_valido(self):
        otro = Coctel.objects.create(categoria=self.cat, nombre="Otro", precio=1)
        RecetaCoctel.objects.create(coctel=otro, insumo=self.ron, cantidad=1)
        r = self.client.post(reverse("coctel_editar", args=[otro.pk]), self.datos_coctel(nombre="Mojito"), follow=True)
        self.assertContains(r, "Ya existe un cóctel con ese nombre.")
        otro.refresh_from_db(); self.assertEqual(otro.nombre, "Otro")
        self.assertContains(self.editar(), "actualizado")      # el Mojito conserva su propio nombre

    def test_ocultar_lo_saca_de_la_carta_publica_y_se_puede_volver_a_mostrar_desde_la_gestion(self):
        self.editar(visible=None)                                # checkbox sin marcar
        self.mojito.refresh_from_db(); self.assertFalse(self.mojito.visible)
        publico = self.client.get(reverse("catalogo"))
        self.assertEqual([i["obj"].nombre for i in publico.context["cocteles"]], [])
        gestion = self.client.get(GESTION)
        self.assertEqual([i["obj"].nombre for i in gestion.context["cocteles"]], ["Mojito"])
        self.assertContains(gestion, "Oculto")
        self.editar()                                            # vuelve a marcarlo visible
        self.mojito.refresh_from_db(); self.assertTrue(self.mojito.visible)

    def test_los_ocultos_nunca_aparecen_para_el_publico(self):
        self.editar(visible=None)
        self.client.logout()
        self.assertEqual(self.client.get(GESTION).context["cocteles"], [])


class EliminarCoctel(Base):
    def setUp(self):
        super().setUp(); self.entrar()

    def eliminar(self, coctel=None):
        return self.client.post(reverse("coctel_eliminar", args=[(coctel or self.mojito).pk]), follow=True)

    def test_sin_ventas_se_elimina_con_su_receta_y_desaparece_de_la_carta(self):
        r = self.eliminar()
        self.assertFalse(Coctel.objects.filter(pk=self.mojito.pk).exists())
        self.assertEqual(RecetaCoctel.objects.count(), 0)
        self.assertContains(r, "Cóctel «Mojito» eliminado")
        self.assertEqual(r.context["cocteles"], [])
        self.assertTrue(Insumo.objects.filter(pk=self.ron.pk).exists())     # los insumos no se tocan

    def test_con_ventas_se_bloquea_y_se_conserva_todo(self):
        venta = Venta.objects.create(usuario=self.user)
        DetalleVenta.objects.create(venta=venta, coctel=self.mojito, cantidad=2, precio_unitario=5500)
        r = self.eliminar()
        self.assertTrue(Coctel.objects.filter(pk=self.mojito.pk).exists())
        self.assertEqual(RecetaCoctel.objects.count(), 1)
        self.assertContains(r, "No se puede eliminar Mojito")
        self.assertContains(r, "venta")
        self.assertContains(r, "Visible en la carta")           # sugiere ocultarlo

    def test_eliminar_uno_no_afecta_a_los_demas(self):
        otro = Coctel.objects.create(categoria=self.cat, nombre="Otro", precio=1)
        RecetaCoctel.objects.create(coctel=otro, insumo=self.ron, cantidad=1)
        self.eliminar(otro)
        self.assertEqual(list(Coctel.objects.values_list("nombre", flat=True)), ["Mojito"])

    def test_cocteles_inexistentes_dan_404(self):
        self.assertEqual(self.client.post(reverse("coctel_eliminar", args=[99999])).status_code, 404)


class IngredientesDeLaReceta(Base):
    def setUp(self):
        super().setUp(); self.entrar()

    def agregar(self, **cambios):
        datos = {"insumo": self.gin.pk, "cantidad": "30"}; datos.update(cambios)
        return self.client.post(reverse("receta_agregar", args=[self.mojito.pk]), datos, follow=True)

    def test_agregar_ingrediente_y_la_disponibilidad_se_recalcula(self):
        r = self.agregar()                                        # el gin no tiene stock
        self.assertEqual(self.mojito.recetas.count(), 2)
        self.assertContains(r, "Ingrediente agregado")
        item = r.context["cocteles"][0]
        self.assertFalse(item["disponible"]); self.assertEqual(item["faltan"], ["Gin"])

    def test_insumo_repetido_en_la_receta_rechazado(self):
        r = self.agregar(insumo=self.ron.pk)
        self.assertContains(r, "ya está en la receta")
        self.assertEqual(self.mojito.recetas.count(), 1)

    def test_cantidad_invalida_rechazada(self):
        for cantidad in ("0", "-1", "abc", "", "100001"):
            self.agregar(cantidad=cantidad)
        self.assertEqual(self.mojito.recetas.count(), 1)

    def test_agregar_varios_ingredientes_de_una_vez(self):
        vodka = Insumo.objects.create(categoria=self.ron.categoria, nombre="Vodka", stock_actual=300, stock_minimo=50)
        r = self.client.post(reverse("receta_agregar", args=[self.mojito.pk]),
                             {"insumo": [self.gin.pk, vodka.pk], "cantidad": ["30", "15"]}, follow=True)
        self.assertEqual(self.mojito.recetas.count(), 3)
        self.assertContains(r, "2 ingredientes agregados a «Mojito»")

    def test_si_uno_de_varios_ya_esta_en_la_receta_no_se_agrega_ninguno(self):
        r = self.client.post(reverse("receta_agregar", args=[self.mojito.pk]),
                             {"insumo": [self.gin.pk, self.ron.pk], "cantidad": ["30", "15"]}, follow=True)
        self.assertEqual(self.mojito.recetas.count(), 1)
        self.assertContains(r, "Ron ya está en la receta de Mojito")
        self.assertContains(r, "No se agregó ningún ingrediente")

    def test_agregar_sin_filas_con_datos_da_aviso(self):
        r = self.client.post(reverse("receta_agregar", args=[self.mojito.pk]), {"insumo": ["", ""], "cantidad": ["", ""]}, follow=True)
        self.assertContains(r, "Agrega al menos un ingrediente.")

    def test_cambiar_la_cantidad(self):
        r = self.client.post(reverse("receta_editar", args=[self.receta_ron.pk]), {"cantidad": "90"}, follow=True)
        self.receta_ron.refresh_from_db()
        self.assertEqual(self.receta_ron.cantidad, 90)
        self.assertContains(r, "Cantidad de Ron actualizada")

    def test_cambiar_la_cantidad_a_cero_rechazado(self):
        r = self.client.post(reverse("receta_editar", args=[self.receta_ron.pk]), {"cantidad": "0"}, follow=True)
        self.receta_ron.refresh_from_db()
        self.assertEqual(self.receta_ron.cantidad, 60)
        self.assertContains(r, "debe ser mayor que 0")

    def test_quitar_un_ingrediente_si_quedan_otros(self):
        self.agregar(insumo=self.gin.pk)
        r = self.client.post(reverse("receta_quitar", args=[self.receta_ron.pk]), follow=True)
        self.assertEqual([x.insumo for x in self.mojito.recetas.all()], [self.gin])
        self.assertContains(r, "Ron quitado de la receta")

    def test_el_ultimo_ingrediente_no_se_puede_quitar(self):
        r = self.client.post(reverse("receta_quitar", args=[self.receta_ron.pk]), follow=True)
        self.assertEqual(self.mojito.recetas.count(), 1)
        self.assertContains(r, "necesita al menos un ingrediente")

    def test_la_pagina_ofrece_agregar_otra_fila_solo_en_modo_gestion(self):
        gestion = self.client.get(GESTION).content.decode()
        self.assertIn('data-agregar-fila="ingredientes-crear"', gestion)
        self.assertIn(f'data-agregar-fila="ingredientes-nuevos-{self.mojito.pk}"', gestion)
        self.assertIn("fila-ingrediente", gestion)
        publico = self.client.get(reverse("catalogo")).content.decode()
        self.assertNotIn("data-agregar-fila", publico); self.assertNotIn("fila-ingrediente", publico)

    def test_la_ventana_de_detalle_ofrece_agregar_editar_y_quitar_solo_en_modo_gestion(self):
        gestion = self.client.get(GESTION).content.decode()
        self.assertIn(reverse("receta_agregar", args=[self.mojito.pk]), gestion)
        self.assertIn(reverse("receta_quitar", args=[self.receta_ron.pk]), gestion)
        normal = self.client.get(reverse("catalogo")).content.decode()
        self.assertNotIn("receta_quitar", normal); self.assertNotIn("/quitar/", normal)
        self.assertIn("Ron: 60", normal)                          # la ventana pública sigue igual


class RegresoSeguro(Base):
    def test_solo_se_vuelve_a_paginas_del_propio_sitio(self):
        self.entrar()
        filtrada = GESTION + f"&categoria={self.cat.pk}"
        casos = [(filtrada, filtrada), ("https://sitio-malicioso.example/x", GESTION), ("//otro.example", GESTION), ("", GESTION)]
        for n, (destino, esperado) in enumerate(casos):
            coctel = Coctel.objects.create(categoria=self.cat, nombre=f"Prueba {n}", precio=1)
            r = self.client.post(reverse("coctel_eliminar", args=[coctel.pk]), {"volver": destino})
            self.assertEqual(r["Location"], esperado, destino)
