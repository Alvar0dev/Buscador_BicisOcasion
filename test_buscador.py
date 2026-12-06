"""
test_buscador.py
Pruebas RED/GREEN con datos simulados.
Valida scoring, filtros estrictos, clasificador híbrido (IA + motor autónomo),
dedup de SQLite y formateo de mensaje Telegram.
No depende de la web real ni de credenciales de Telegram.
"""

import os
import tempfile
from models import Bicicleta
from evaluator import (
    evaluar,
    calcular_nota_oportunidad,
    pasa_filtros_estrictos,
    _puntuacion_calidad_precio,
    prioridad_modalidad,
    pasa_prefiltro_black_friday,
    evaluar_oportunidad_black_friday,
)
from gemini_classifier import (
    completar_con_catalogo,
    evaluar_documentacion_motor,
    valorar_autonomo,
    auditar_perito_mecanico,
)
from scrapers.enriquecedor_web import (
    _extraer_range_extender,
    _extraer_salud_bateria,
    _extraer_bateria,
    _extraer_motor,
    _extraer_ano,
    _extraer_recorrido,
    _extraer_km,
    _extraer_peso,
    _normalizar_km_existente,
    _extraer_pares_ficha_estructurada,
    _aplicar_detalle,
    _recolectar_urls_imagenes_ficha,
    _parsear_respuesta_km_vision,
    _extraer_km_de_imagenes,
)
from main import exportar_radar_mercado_md
from scraper_base import BaseScraper, crear_proxy_rotator, random_rotation
import config as cfg
from db import BaseDatos
from notifier import (
    formatear_mensaje,
    formatear_heartbeat,
    enviar_heartbeat,
    enviar,
    es_mega_chollo,
    formatear_mensaje_black_friday,
    enviar_black_friday,
)
from scrapers.upway import UpwayScraper
from unittest.mock import patch, MagicMock


def bici_prueba(**kwargs) -> Bicicleta:
    datos = dict(
        sitio="Bike Ocasión",
        bici_id="test-001",
        titulo="e-MTB XC Carbono Shimano EP8",
        precio=2500.0,
        url="https://bike-ocasion.com/bici/test-001",
        talla="M",
        modalidad="XC",
        peso_kg=17.5,
        bateria_wh=540,
        cuadro_material="Carbono",
        motor="Shimano EP8",
        km=1500,
        ano=2023,
        componentes="XT, suspension Kashima",
        garantia_anos=1,
    )
    datos.update(kwargs)
    return Bicicleta(**datos)


def test_pasa_filtros_valida():
    """S1-S6: bicicleta correcta pasa todos los filtros."""
    b = bici_prueba()
    apto, motivo = pasa_filtros_estrictos(b)
    assert apto is True, f"Deberia pasar: {motivo}"


def test_descarta_talla_no_m():
    """S1: solo talla M."""
    b = bici_prueba(talla="L")
    apto, _ = pasa_filtros_estrictos(b)
    assert apto is False


def test_descarta_bateria_500_wh():
    """S4: bateria estrictamente > 500 Wh."""
    b = bici_prueba(bateria_wh=500)
    apto, _ = pasa_filtros_estrictos(b)
    assert apto is False

    b = bici_prueba(bateria_wh=540)
    apto, _ = pasa_filtros_estrictos(b)
    assert apto is True


def test_descarta_peso_mas_21_kg():
    """S3: descarta modelos >= 21 kg (objetivo < 21 kg)."""
    b = bici_prueba(peso_kg=21.0)
    apto, _ = pasa_filtros_estrictos(b)
    assert apto is False

    b2 = bici_prueba(peso_kg=22.0)
    apto2, _ = pasa_filtros_estrictos(b2)
    assert apto2 is False


def test_descarta_precio_fuera_rango():
    """S5/S6: precio entre 2000 y 3300."""
    b = bici_prueba(precio=1500.0)
    apto, _ = pasa_filtros_estrictos(b)
    assert apto is False

    b = bici_prueba(precio=3400.0)
    apto, _ = pasa_filtros_estrictos(b)
    assert apto is False


def test_nota_alta_bici_excelente():
    """S7: bici excelente nota >= 8.0."""
    b = bici_prueba(precio=2400.0, km=1000, ano=2023)
    apto, nota, desglose = evaluar(b)
    assert apto is True
    assert nota >= 8.0, f"Nota demasiado baja: {nota} | {desglose}"


def test_nota_baja_kilometraje_alto():
    """S7: km > 4000 penaliza fuerte."""
    b = bici_prueba(km=5000, precio=2400.0)
    apto, nota, desglose = evaluar(b)
    print(f"Km altos -> nota: {nota} | {desglose}")


def test_filtro_nota_minimo_8():
    """S8: solo >= 8.0 se guarda/notifica."""
    b = bici_prueba(precio=2400.0, km=1000)
    apto, nota, _ = evaluar(b)
    assert apto is True
    assert nota >= 8.0


def test_clasificador_hibrido_catalogo_y_5_ejes():
    """Verifica completado de especificaciones y valoración en los 5 ejes."""
    b = Bicicleta(
        sitio="Bike Ocasión",
        bici_id="bh-001",
        titulo="BH iLynx Race Carbon 8.4 LT",
        precio=2890.0,
        url="https://bike-ocasion.com/bici/bh-001",
        talla="M",
        km=650,
    )
    b = completar_con_catalogo(b)
    assert b.peso_kg is not None and b.peso_kg < 21.0
    assert b.bateria_wh == 540
    assert b.cuadro_material == "Carbono"
    assert b.suspension_trasera == "si"

    nota, desglose = valorar_autonomo(b)
    assert nota >= 8.0
    assert "Auditoría Pericial:" in desglose
    assert "Motor y Batería:" in desglose
    assert "Garantía y Vendedor:" in desglose

    pts_bosch, txt_bosch = evaluar_documentacion_motor("Bosch Performance Line SX")
    assert pts_bosch < 1.9
    assert "Bosch DiagnosticTool" in txt_bosch
    assert "app de usuario" in txt_bosch


def test_dedup_sqlite():
    """S12: no duplicados salvo bajada de precio."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        db = BaseDatos(path)
        b = bici_prueba()

        # Primera vez: debe enviarse
        assert db.debe_reenviarse(b, 8.5) is True
        db.registrar(b, 8.5)

        # Segunda vez mismo precio: no reenviar
        assert db.debe_reenviarse(b, 8.5) is False

        # Bajada de precio: reenviar
        b2 = bici_prueba(precio=2200.0, bici_id="test-001")
        assert db.debe_reenviarse(b2, 8.5) is True
    finally:
        # En Windows, SQLite puede mantener el archivo bloqueado brevemente.
        try:
            os.unlink(path)
        except PermissionError:
            pass


def test_formateo_mensaje_telegram():
    """S9: mensaje incluye todos los campos requeridos y alerta de bajada de precio."""
    b = bici_prueba()
    mensaje = formatear_mensaje(b, 8.5, "Kilometraje: Km bajos | Calidad-precio: cuadro carbono")
    assert "e-MTB XC Carbono Shimano EP8" in mensaje
    assert "2500" in mensaje
    assert "8.5/10" in mensaje
    assert "540 Wh" in mensaje
    assert "Carbono" in mensaje
    assert "Enlace directo de compra" in mensaje

    # Caso bajada de precio detectada
    b_rebajada = bici_prueba(precio=2200.0)
    msg_rebajada = formatear_mensaje(b_rebajada, 9.0, "Rebaja notable", precio_anterior=2500.0)
    assert "BAJADA DE PRECIO" in msg_rebajada
    assert "2200" in msg_rebajada
    assert "2500" in msg_rebajada
    assert "-300" in msg_rebajada


def test_extraccion_titulo_sin_dto_y_suspension_rigidez():
    """Verifica que Bike Ocasión ignore badges '% DTO' en el título y que 'rigidez' no marque hardtail."""
    from bs4 import BeautifulSoup
    import config as cfg
    from scrapers.bike_ocasion import BikeOcasionScraper
    from scrapers.enriquecedor_web import _detectar_suspension_trasera

    html = """
    <article class="ajax_block_product">
      <a class="product_img_link" href="/bicicletas-electricas-de-montana-doble-suspension/463333-bh.html" title="BH iLynx Trail Carbon 8.7 XT">- 46% DTO</a>
      <h3 class="s_title_block"><a href="/bicicletas-electricas-de-montana-doble-suspension/463333-bh.html">BH iLynx Trail Carbon 8.7 XT</a></h3>
      <span class="price">2.981 €</span>
      <div>Talla: M / 540Wh / 1.193 Km / Shimano</div>
    </article>
    """
    scraper = BikeOcasionScraper(cfg.SITIOS[0])
    bicis = scraper._extraer_de_sopa(BeautifulSoup(html, "html.parser"))
    assert len(bicis) == 1
    assert bicis[0].titulo == "BH iLynx Trail Carbon 8.7 XT"
    assert bicis[0].suspension_trasera == "si"

    # 'rigidez' no debe interpretarse como 'rigid' (sin suspensión trasera)
    assert _detectar_suspension_trasera("Cuadro de carbono con gran rigidez torsional y doble suspensión") is True


def test_perito_mecanico_senior_reglas_y_lineas_rojas():
    """Verifica la rúbrica matemática de 5 ejes sin bonos positivos y las 5 Líneas Rojas del Perito Escéptico."""
    from gemini_classifier import auditar_perito_mecanico

    # Caso 1: Línea Roja > 6.000 km (-4.5, máx 4.5) + BH 2EXMAG > 2000 km (-1.0) + sin SoH > 1500 km (-0.5) = -1.5
    b_roja_km = bici_prueba(
        titulo="BH iLynx Race Carbon 8.4 LT",
        km=8407,
        peso_kg=16.8,
        motor="BH 2EXMAG",
        precio=2768.0,
    )
    res_km = auditar_perito_mecanico(b_roja_km)
    assert res_km["nota_final"] <= 4.5, f"Línea roja >6000 km violada: {res_km}"
    assert res_km["delta_km"] == -4.5
    assert res_km["delta_motor"] == -1.5

    # Caso 2: Línea Roja > 21.0 kg (nota máxima 4.0)
    b_roja_peso = bici_prueba(titulo="Trek Rail 9.7 2023", km=500, peso_kg=22.4, motor="Bosch CX", precio=2500.0)
    res_peso = auditar_perito_mecanico(b_roja_peso)
    assert res_peso["nota_final"] <= 4.0, f"Línea roja >21 kg violada: {res_peso}"
    assert res_peso["delta_peso"] == -6.0

    # Caso 3: BH Race 1.193 km (-1.0 km) + 18.2 kg (0.0) - 0.5 (BH 2EXMAG <= 2000 km, <=1500 no extra SoH) => 8.5/10
    b_bh_bajos_km = bici_prueba(
        titulo="BH iLynx Race Carbon 8.4 LT",
        km=1193,
        peso_kg=18.2,
        motor="BH 2EXMAG",
        precio=2981.0,
    )
    res_bh = auditar_perito_mecanico(b_bh_bajos_km)
    assert res_bh["delta_motor"] == -0.5
    assert res_bh["nota_final"] == 8.5, f"Esperado 8.5, obtenido: {res_bh}"

    # Caso 4: Precio 3.150 € (-0.5) + 2.500 km (-2.5) + 19.5 kg (-0.5) + Shimano sin SoH >1500 km (-0.5) => 6.0/10
    b_cara_rodada = bici_prueba(
        titulo="Orbea Rise M10 2023",
        km=2500,
        peso_kg=19.5,
        motor="Shimano EP8",
        precio=3150.0,
    )
    res_cara = auditar_perito_mecanico(b_cara_rodada)
    assert res_cara["delta_km"] == -2.5
    assert res_cara["delta_peso"] == -0.5
    assert res_cara["delta_motor"] == -0.5
    assert res_cara["delta_precio"] == -0.5
    assert res_cara["nota_final"] == 6.0

    # Caso 5: BH iLynx+ (Shimano EP801 abierto) vs BH iLynx Race sin '+' (BH 2EXMAG cerrado)
    pts_doc_plus, txt_doc_plus = evaluar_documentacion_motor("Shimano EP801", "BH iLynx+ Trail Carbon 8.7")
    assert pts_doc_plus == 1.9 and "abierto" in txt_doc_plus
    pts_doc_race, txt_doc_race = evaluar_documentacion_motor("Shimano", "BH iLynx Race Carbon 8.4")
    assert pts_doc_race == 1.0 and "BH no genera informe PDF" in txt_doc_race


def test_optimizacion_tarjetas_upway_y_buhobike():
    """Verifica la extracción directa en tarjeta para Upway y Buhobike y los regex con bordes de palabra."""
    from bs4 import BeautifulSoup
    import config as cfg
    from scrapers.upway import UpwayScraper
    from scrapers.buhobike import BuhobikeScraper
    from scrapers.enriquecedor_web import (
        _extraer_modalidad,
        _extraer_componentes,
        _extraer_cuadro,
        _extraer_peso,
    )

    # 1. Upway: tarjeta con espacio estrecho \u202f, rango de estatura y '< 5 km'
    html_upway = """
    <div>
      <a class="w-full" href="/products/focus-thron-69-rk7qz2">
        Mejor precio Recién llegada Focus THRON² 6.9 2023 1m60-1m70 1786\u202fkm 2.499 € 6.000 € nuevo
      </a>
      <a class="w-full" href="/products/bulls-sonic-evo-am-sx-1-rk8ab1">
        Bulls Sonic Evo AM SX 1 2024 1m68-1m81 < 5\u202fkm 2.599 € 5.999 € nuevo
      </a>
    </div>
    """
    upway_scraper = UpwayScraper(cfg.SITIOS[2])
    bicis_upway = upway_scraper._extraer_de_sopa(BeautifulSoup(html_upway, "html.parser"))
    assert len(bicis_upway) == 2
    assert bicis_upway[0].titulo == "Focus THRON² 6.9"
    assert bicis_upway[0].talla == "S"
    assert bicis_upway[0].km == 1786
    assert bicis_upway[0].ano == 2023
    assert bicis_upway[0].suspension_trasera == "si"
    assert bicis_upway[1].titulo == "Bulls Sonic Evo AM SX 1"
    assert bicis_upway[1].talla == "M"
    assert bicis_upway[1].km == 5
    assert bicis_upway[1].ano == 2024

    # 2. Buhobike: tarjeta de segunda mano con alt completo, SKU KM5000 y #/16856-talla-m
    html_buhobike = """
    <article class="product-miniature js-product-miniature" data-id-product="25259">
      <a class="thumbnail product-thumbnail" href="https://www.buhobike.com/segunda-mano-electricas/25259-bh-ilynx.html#/16856-talla-m">
        <img alt="BH ILYNX RACE CARBON LT 7.6 T-M 2022 BICICLETA SEGUNDA MANO" class="thumbnail-img" />
      </a>
      <span class="discount-percentage">-3.700,00 €</span>
      <p class="h3 product-title">
        <a href="https://www.buhobike.com/segunda-mano-electricas/25259-bh-ilynx.html#/16856-talla-m">BH ILYNX RACE CARBON LT 7.6 T-M 2022...</a>
      </p>
      <meta content="BSM32910KM5000A" itemprop="sku"/>
      <div class="product-price-and-shipping">
        <span class="price current-price-discount">2.599,00 €</span>
        <span class="regular-price">6.299,00 €</span>
      </div>
    </article>
    """
    buho_scraper = BuhobikeScraper(cfg.SITIOS[1])
    bicis_buho = buho_scraper._extraer_de_sopa(
        BeautifulSoup(html_buhobike, "html.parser"),
        url_listado="https://www.buhobike.com/9448-segunda-mano-montana-electricas",
    )
    assert len(bicis_buho) == 1
    assert bicis_buho[0].titulo == "BH ILYNX RACE CARBON LT 7.6 T-M 2022 BICICLETA SEGUNDA MANO"
    assert bicis_buho[0].precio == 2599.0
    assert bicis_buho[0].talla == "M"
    assert bicis_buho[0].ano == 2022
    assert bicis_buho[0].km == 5000
    assert bicis_buho[0].suspension_trasera == "si"

    # 3. Falsos positivos por subcadenas en español ('excelente' != XC, 'extra' != XT, 'salud' != Aluminio)
    assert _extraer_modalidad("Estado excelente y exclusivo para montaña") is None
    assert _extraer_componentes("Garantía extra en el exterior del cuadro") is None
    assert _extraer_cuadro("Salud de la batería evaluada en Cataluña") is None
    assert _extraer_peso("Peso estimado del producto + embalaje: 22,000 Kg. Peso máximo ciclista 120 kg. PESO 18,28Kg") == 18.28
    from scrapers.enriquecedor_web import _extraer_km
    assert _extraer_km("engrasado de la cadena con cera al agua, mínimo para que puedas hacerle unos 700 km sin otra necesidad de engrasar la cadena") is None
    assert _extraer_km("la primera vez cambies la cadena (entre 700 y 1500 km después de la compra), no tengas que cambiar el cassette") is None
    assert _extraer_km("autonomía de hasta 120 km con batería externa") is None
    assert _extraer_km("Kilometraje: 1.250 km") == 1250
    assert _extraer_km("Bicicleta en buen estado. 4237 km rodados.") == 4237

    # 4. Prioridad de modalidad (XC > Light e-MTB > Trail) y corrección de motor BH
    from evaluator import prioridad_modalidad
    b_xc = bici_prueba(titulo="BH iLynx Race Carbon Pro LT 7.8", modalidad="XC / Downcountry", motor="Shimano")
    b_xc = completar_con_catalogo(b_xc)
    assert b_xc.motor == "BH 2EXMAG", f"Motor BH iLynx Race mal corregido: {b_xc.motor}"

    b_plus = bici_prueba(titulo="BH iLynx+ Trail Carbon 8.7 XT", modalidad="Trail", motor="Shimano")
    b_plus = completar_con_catalogo(b_plus)
    assert b_plus.motor == "Shimano EP801"

    b_light = bici_prueba(titulo="Orbea Rise H30", modalidad="Light e-MTB / Trail")
    assert prioridad_modalidad(b_xc) > prioridad_modalidad(b_light) > prioridad_modalidad(b_plus)

    # 5. Ordenación en main.clave_orden_estrictas:
    #    - Bicis sanas (nota >= 6.0 y km <= 4.000) siempre superan a una XC muy desgastada (5.000 km, 3.5/10).
    #    - A igualdad de salud mecánica, XC supera a Light e-MTB y Trail.
    from main import clave_orden_estrictas
    item_xc_sana = (
        bici_prueba(titulo="BH iLynx Race Carbon Pro LT 7.8", km=1200, peso_kg=16.8, modalidad="XC / Downcountry"),
        7.0,
        "Sana XC",
    )
    item_light_sana = (
        bici_prueba(titulo="Orbea Rise H30", km=1242, peso_kg=20.3, modalidad="Light e-MTB / Trail"),
        7.5,
        "Sana Light",
    )
    item_trail_sana = (
        bici_prueba(titulo="BH iLynx+ Trail Carbon 8.7 XT", km=1193, peso_kg=20.4, modalidad="Trail (160mm)"),
        6.5,
        "Sana Trail",
    )
    item_xc_gastada = (
        bici_prueba(titulo="BH ILYNX RACE CARBON LT 7.6", km=5000, peso_kg=18.28, modalidad="XC / Downcountry"),
        3.5,
        "Gastada 5000 km",
    )
    item_xc_linea_roja = (
        bici_prueba(titulo="BH iLynx Race Carbon 8.4 LT", km=8407, peso_kg=16.8, modalidad="XC / Downcountry"),
        2.5,
        "Línea Roja >6000 km",
    )
    lista_items = [item_xc_linea_roja, item_xc_gastada, item_trail_sana, item_light_sana, item_xc_sana]
    with patch.object(cfg, "BH_EN_SEGUNDO_PLANO", False):
        lista_items.sort(key=clave_orden_estrictas, reverse=True)
    assert [x[0].titulo for x in lista_items] == [
        "BH iLynx Race Carbon Pro LT 7.8",
        "Orbea Rise H30",
        "BH iLynx+ Trail Carbon 8.7 XT",
        "BH ILYNX RACE CARBON LT 7.6",
        "BH iLynx Race Carbon 8.4 LT",
    ]

    # 6. Mammoth Bikes: extracción de tarjeta con tallas en stock, limpieza de título y filtro anti-rígidas
    from scrapers.mammoth import MammothScraper
    html_mammoth = """
    <div>
      <div class="card-content">
        <a href="/bicicleta-scott-bike-lumen-910/p-592251">
          <div class="card-product-name"><strong>scott bike</strong> bicicleta scott bike lumen 910</div>
          <div class="card-product-price"><span class="price is__full">2.999,00 €</span></div>
          <div class="card--product-sizes form-sizes-group">
            <ul><li><label>M</label></li><li><label>L</label></li></ul>
          </div>
        </a>
      </div>
      <div class="card-content">
        <a href="/ebike-trek-marlin-8/p-592715">
          <div class="card-product-name"><strong>trek</strong> ebike trek marlin+ 8</div>
          <div class="card-product-price"><span class="price is__discount">2.244,68 €</span></div>
          <div class="card--product-sizes form-sizes-group">
            <ul><li><label>S</label></li><li><label>L</label></li></ul>
          </div>
        </a>
      </div>
    </div>
    """
    mammoth_scraper = MammothScraper(cfg.SITIOS[3])
    bicis_mammoth = mammoth_scraper._extraer_de_sopa(
        BeautifulSoup(html_mammoth, "html.parser"),
        url_listado="https://www.mammothbikes.com/bicicletas-electricas-mtb-dobles-rally-xc/c-3104",
    )
    assert len(bicis_mammoth) == 2
    assert bicis_mammoth[0].titulo == "Scott Lumen 910"
    assert bicis_mammoth[0].precio == 2999.0
    assert bicis_mammoth[0].talla == "M"
    assert bicis_mammoth[0].modalidad == "XC / Downcountry"
    assert bicis_mammoth[0].suspension_trasera == "si"
    assert bicis_mammoth[0].km == 0
    assert bicis_mammoth[1].talla == "S"
    assert bicis_mammoth[1].suspension_trasera == "no"


def test_range_extender_extraccion_y_filtros():
    """Valida la detección, suma de capacidad en Wh y bonificación de Range Extenders."""
    # 1. Extracción positiva vs exclusión de compatibilidad
    assert _extraer_range_extender("Orbea Rise H30 2022. Incluye Range Extender de 252Wh de regalo.") == 252
    assert _extraer_range_extender("BH iLynx Race Carbon 8.4 LT + Batería XPro 180Wh incluida") == 180
    assert _extraer_range_extender("Specialized Turbo Levo SL Expert con range extender") == 160
    assert _extraer_range_extender("Trek Fuel EXe 9.7 con segunda batería de 160Wh incluida") == 160
    assert _extraer_range_extender("Bicicleta con Bosch PowerMore 250Wh incluido") == 250
    # Descarte de compatibilidad / venta por separado
    assert _extraer_range_extender("Cuadro de carbono preparado para Range Extender de 252Wh (no incluido en la venta).") is None
    assert _extraer_range_extender("Compatible con range extender opcional de 252Wh") is None
    assert _extraer_range_extender("Admite batería externa Bosch PowerMore de 250Wh (se vende por separado).") is None

    # 2. Rescate de filtro S4: XC 360 Wh descartada sin extender, pero admitida con extender (612 Wh)
    b_sin = bici_prueba(titulo="BH iLynx Race Carbon 8.6", bateria_wh=360)
    apto_sin, motivo_sin = pasa_filtros_estrictos(b_sin)
    assert apto_sin is False
    assert "Batería <= 500 Wh: 360 Wh" in motivo_sin

    # Con extender en título: enriquecedor / catálogo ajusta capacidad total
    b_con = bici_prueba(
        titulo="BH iLynx Race Carbon 8.6 + Range Extender 252Wh",
        bateria_wh=360,
    )
    b_con = completar_con_catalogo(b_con)
    assert b_con.range_extender_wh == 252
    assert b_con.bateria_wh == 612  # 360 + 252 Wh
    apto_con, _ = pasa_filtros_estrictos(b_con)
    assert apto_con is True, "La bicicleta XC debe pasar el filtro estricto con 612 Wh"

    # 3. Bonificación en puntuación calidad-precio (+0.5 pts)
    p_sin, just_sin = _puntuacion_calidad_precio(b_sin)
    p_con, just_con = _puntuacion_calidad_precio(b_con)
    assert "Range Extender 252Wh incluido: +0.5" in just_con

    # 4. Auditoría pericial (Perito Mecánico Senior)
    audit = auditar_perito_mecanico(b_con)
    assert "Range Extender oficial de 252 Wh" in audit["txt_bateria"]
    assert "Range Extender oficial (+252 Wh" in audit["txt_precio"]

    # 5. Formato de mensaje para Telegram
    msg = formatear_mensaje(b_con, 8.5, "Desglose pericial")
    assert "🔋 Batería: 612 Wh (360 Wh + 🔋 252 Wh Range Extender)" in msg


def test_salud_bateria_soh_disponibilidad_y_extractores():
    """Valida extracción de SoH %, ciclos de batería, filtro anti-reservadas/agotadas y extractores."""
    # 1. Extracción de SoH % y ciclos en Upway y Bike Ocasión
    txt_upway = (
        "Eléctrico Batería Estado de salud: 90\u00a0% Capacidad de la batería: 670 Wh "
        "Número de ciclos de carga de la batería: 164 Ubicación de la batería: Cuadro "
        "En esta bici, la batería se ha comprobado y conserva el 89 % de su capacidad original de 750 Wh, es decir, 670 Wh."
    )
    soh, ciclos = _extraer_salud_bateria(txt_upway)
    assert soh == 90
    assert ciclos == 164
    assert _extraer_bateria(txt_upway) == 750  # Capacidad nominal original preservada

    soh_bo, ciclos_bo = _extraer_salud_bateria("Potencia batería: 540Wh | % batería: 95% | Km: 1200")
    assert soh_bo == 95
    assert ciclos_bo is None

    soh_vacio, _ = _extraer_salud_bateria("Potencia batería: 540Wh | % batería: - | Km: 1837")
    assert soh_vacio is None

    # 2. Motor en formato Upway ("Marca: X Modelo: Y") y EP800
    assert _extraer_motor("Motor Marca: Shimano Modelo: EP800 Ubicación: Central") == "Shimano EP8"
    assert _extraer_motor("Motor Marca: Bosch Modelo: Performance Line CX Par: 85 Nm") == "Bosch Performance Line CX"

    # 3. Año ignorando fechas de entrega estimada o venta
    assert _extraer_ano("Entrega estimada 12 nov. 2026. Envío gratuito.") is None
    assert _extraer_ano("Entrega estimada 12 nov. 2026. Año del modelo: 2023") == 2023

    # 4. Detección de bicicletas reservadas / agotadas y no falsos positivos ("¿Quieres reservarla?")
    assert BaseScraper.es_tarjeta_no_disponible(texto_tarjeta="Orbea Rise H10 - RESERVADA - 2.499 €") is True
    assert BaseScraper.es_tarjeta_no_disponible(texto_tarjeta="BH iLynx Race - Producto agotado") is True
    assert BaseScraper.es_tarjeta_no_disponible(texto_tarjeta="¿Tienes dudas técnicas? ¿Quieres reservarla? Financiación") is False

    b_reservada = bici_prueba(disponible=False)
    apto_res, motivo_res = pasa_filtros_estrictos(b_reservada)
    assert apto_res is False
    assert "reservada o agotada" in motivo_res

    # 5. Impacto de SoH % en Perito Mecánico Escéptico y formato de Telegram
    b_soh_optimo = bici_prueba(
        titulo="Orbea Rise M20 2023",
        bateria_wh=540,
        bateria_salud_pct=96,
        bateria_ciclos=38,
        km=1800,
        peso_kg=19.5,
    )
    audit_opt = auditar_perito_mecanico(b_soh_optimo)
    assert audit_opt["delta_motor"] == 0.0
    assert "SoH medido: 96%" in audit_opt["txt_motor"]
    assert "38 ciclos diagnosticados" in audit_opt["txt_motor"]

    b_soh_malo = bici_prueba(
        titulo="Orbea Rise M20 2023",
        bateria_wh=540,
        bateria_salud_pct=78,
        bateria_ciclos=240,
        km=1200,
        peso_kg=19.5,
    )
    audit_malo = auditar_perito_mecanico(b_soh_malo)
    assert "ALERTA CRÍTICA" in audit_malo["txt_motor"]

    msg_soh = formatear_mensaje(b_soh_optimo, audit_opt["nota_final"], "Desglose")
    assert "540 Wh [SoH: 96% | 38 ciclos]" in msg_soh


def test_todos_historial_catalogo_recorrido_y_stats():
    """Valida los TODOs: extracción de recorrido (mm), prioridad objetiva y tracking de catálogo."""
    # 1. Extractor de recorrido en mm
    assert _extraer_recorrido("Horquilla Fox 34 Float con 130 mm de recorrido") == 130
    assert _extraer_recorrido("Recorrido horquilla: 120mm. Amortiguador Fox DPS.") == 120
    assert _extraer_recorrido("RockShox Pike 140 mm") == 140
    assert _extraer_recorrido("Bicicleta de paseo sin suspension") is None

    # 2. Prioridad objetiva por recorrido de suspensión
    b_xc = bici_prueba(recorrido_mm=120)
    b_trail_ligero = bici_prueba(recorrido_mm=140)
    b_all_mtn = bici_prueba(recorrido_mm=150)
    b_enduro = bici_prueba(recorrido_mm=170)

    assert prioridad_modalidad(b_xc) == 3
    assert prioridad_modalidad(b_trail_ligero) == 2
    assert prioridad_modalidad(b_all_mtn) == 1
    assert prioridad_modalidad(b_enduro) == 0

    # 3. Filtro S2bis: descarte por recorrido excesivo (> 170 mm)
    b_dh = bici_prueba(recorrido_mm=180)
    apto_dh, motivo_dh = pasa_filtros_estrictos(b_dh)
    assert apto_dh is False
    assert "excesivo" in motivo_dh

    # 4. Historial de catálogo y tiempo en stock en SQLite
    fd, path_tmp = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        db = BaseDatos(ruta=path_tmp)
        bici_track = bici_prueba(bici_id="track-001", precio=2999.0)
        
        # Primer registro: días 0, rebajas 0
        res1 = db.registrar_en_catalogo(bici_track)
        assert res1["dias_en_stock"] == 0
        assert res1["rebajas_detectadas"] == 0
        assert res1["precio_actual"] == 2999.0

        # Segundo registro con bajada de precio a 2.750 €
        bici_track.precio = 2750.0
        res2 = db.registrar_en_catalogo(bici_track)
        assert res2["rebajas_detectadas"] == 1
        assert res2["ahorro_eur"] == 249.0
        assert res2["precio_minimo"] == 2750.0

        # Consulta de seguimiento
        seg = db.obtener_seguimiento("track-001")
        assert seg is not None
        assert seg["rebajas_detectadas"] == 1
        assert seg["ahorro_eur"] == 249.0

        # Radar de mercado / estadísticas
        stats = db.obtener_estadisticas_mercado()
        assert stats["total"] == 1
        assert "Bike Ocasión" in stats["por_sitio"]
        assert len(stats["con_rebajas"]) == 1
        assert stats["con_rebajas"][0]["ahorro"] == 249.0

        # Formateo de Telegram con recorrido y seguimiento
        msg = formatear_mensaje(
            bici_track,
            nota=8.5,
            desglose="Desglose test",
            seguimiento={"dias_en_stock": 7, "rebajas_detectadas": 1},
        )
        assert "7 días en catálogo" in msg
        assert "1 rebaja(s)" in msg
    finally:
        try:
            if os.path.exists(path_tmp):
                os.remove(path_tmp)
        except PermissionError:
            pass


def test_extraccion_km_imagenes_ficha_buhobike_vigilancia_y_radar_md():
    """
    Valida:
      1. Normalización de km (string/int) y extracción con formato prefijo 'Km: 1837'.
      2. Extracción estructurada de tabla técnica de Buhobike (peso real de báscula 19,57Kg, recorrido 140mm).
      3. Extracción de km desde galería de imágenes mediante Gemini Vision cuando no aparece en texto/datos.
      4. Alerta proactiva de Entrada desde Zona de Vigilancia (> 3.000 € -> <= 3.000 €).
      5. Exportación automática del informe Markdown docs/radar_mercado.md.
    """
    from bs4 import BeautifulSoup
    from unittest.mock import patch, MagicMock
    from pathlib import Path
    import config as cfg

    # 1. Normalización de km y formato 'Km: 1837' de Bike Ocasión
    assert _normalizar_km_existente(4237) == 4237
    assert _normalizar_km_existente("4.237") == 4237
    assert _normalizar_km_existente("1.837 km") == 1837
    assert _normalizar_km_existente("-") is None
    assert _normalizar_km_existente(None) is None
    assert _extraer_km("Potencia batería: 540Wh | % batería: - | Km: 1837 | Rango: De 500Wh") == 1837

    # 2. Extracción de tabla técnica de Buhobike (peso exacto 19,57Kg y recorrido 140 mm)
    html_buhobike = """
    <div id="description">
      <table class="caracteristicas-tecnicas-2-tablas">
        <tbody>
          <tr><th>AÑO</th><td>2022</td></tr>
          <tr><th>CUADRO</th><td>ALUMINIO</td></tr>
          <tr><th>HORQUILLA</th><td>FOX 34 FACTORY KASHIMA con 140 mm de recorrido</td></tr>
          <tr><th>MOTOR</th><td>SHIMANO EP8-RS</td></tr>
          <tr><th>BATERÍA</th><td>ORBEA INTERNAL 540 WH</td></tr>
          <tr><th>PESO</th><td>19,57Kg </td></tr>
        </tbody>
      </table>
    </div>
    <ul class="product-images">
      <li><img class="js-thumb" data-image-large-src="https://www.buhobike.com/200248-large_default/orbea-rise.jpg" src="thumb1.jpg"/></li>
      <li><img class="js-thumb" data-image-large-src="https://www.buhobike.com/203857-large_default/orbea-rise.jpg" src="thumb2.jpg"/></li>
    </ul>
    """
    soup_bh = BeautifulSoup(html_buhobike, "html.parser")
    pares = dict(_extraer_pares_ficha_estructurada(soup_bh))
    assert "peso" in pares
    assert _extraer_peso(f"Peso: {pares['peso']}") == 19.57
    assert _extraer_recorrido(pares["horquilla"]) == 140

    # 3. Extracción de URLs de galería y lectura de odómetro en imágenes (Gemini Vision mock)
    urls_galeria = _recolectar_urls_imagenes_ficha(soup_bh, url_ficha="https://www.buhobike.com/bici.html")
    assert len(urls_galeria) == 2
    assert "203857-large_default" in urls_galeria[1]

    assert _parsear_respuesta_km_vision('{"km": 4238}') == 4238
    assert _parsear_respuesta_km_vision('{"odometer_total_km": 4237.59}') == 4238
    assert _parsear_respuesta_km_vision('{"km": null}') is None

    mock_get_resp = MagicMock()
    mock_get_resp.status_code = 200
    mock_get_resp.content = b"\xff\xd8\xff\xe0" + (b"0" * 4000)

    mock_post_resp = MagicMock()
    mock_post_resp.status_code = 200
    mock_post_resp.json.return_value = {
        "candidates": [{"content": {"parts": [{"text": '{"km": 4238}'}]}}]
    }

    with patch.object(cfg, "GEMINI_API_KEY", "fake-key-test"), \
         patch("scrapers.enriquecedor_web.requests.get", return_value=mock_get_resp), \
         patch("scrapers.enriquecedor_web.requests.post", return_value=mock_post_resp):
        km_img = _extraer_km_de_imagenes(soup_bh, url_ficha="https://www.buhobike.com/bici.html")
        assert km_img == 4238

    # 4. Alerta de Zona de Vigilancia (> 3.000 € -> <= 3.000 €) y exportación de docs/radar_mercado.md
    fd, path_tmp = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    fd_md, path_md_tmp = tempfile.mkstemp(suffix=".md")
    os.close(fd_md)
    try:
        db = BaseDatos(ruta=path_tmp)
        b_vig = bici_prueba(bici_id="vig-001", titulo="Orbea Rise M10 2023", precio=3250.0)
        r_ini = db.registrar_en_catalogo(b_vig)
        assert r_ini["entrada_desde_vigilancia"] is False

        # Baja a 2.890 € (entra desde Zona de Vigilancia al presupuesto <= 3.000 €)
        b_vig.precio = 2890.0
        r_drop = db.registrar_en_catalogo(b_vig)
        assert r_drop["entrada_desde_vigilancia"] is True
        assert r_drop["ahorro_eur"] == 360.0

        seg_vig = db.obtener_seguimiento("vig-001")
        assert seg_vig is not None and seg_vig["entrada_desde_vigilancia"] is True

        msg_vig = formatear_mensaje(
            b_vig,
            nota=9.0,
            desglose="Desglose vigilancia",
            seguimiento=seg_vig,
        )
        assert "ENTRADA DESDE ZONA DE VIGILANCIA" in msg_vig
        assert "BAJADA DE PRECIO" in msg_vig
        assert "-360" in msg_vig

        # 5. Exportación de radar de mercado a Markdown
        ruta_generada = exportar_radar_mercado_md(ruta=Path(path_md_tmp), db=db)
        contenido_md = ruta_generada.read_text(encoding="utf-8")
        assert "Radar de Mercado e-MTB de Ocasión" in contenido_md
        assert "Orbea Rise M10 2023" in contenido_md
        assert "-360 €" in contenido_md
    finally:
        for p in (path_tmp, path_md_tmp):
            try:
                if os.path.exists(p):
                    os.remove(p)
            except PermissionError:
                pass


def test_proxy_rotator_y_resiliencia_red():
    """
    Valida:
      1. crear_proxy_rotator devuelve None si la lista está vacía.
      2. Rotación cíclica con ProxyRotator entregando proxies en orden secuencial.
      3. Rotación aleatoria con random_rotation.
      4. Inicialización correcta de _proxy_rotator y _session_proxy en BaseScraper.
      5. Limpieza de comillas y formato de proxies.
    """
    # 1. Lista vacía devuelve None
    assert crear_proxy_rotator(proxies=[]) is None
    assert crear_proxy_rotator(proxies=["   "]) is None

    # 2. Rotación cíclica
    proxies_test = ["http://proxy1.test:8080", "http://proxy2.test:8080"]
    rotator_ciclico = crear_proxy_rotator(proxies=proxies_test, rotacion="cyclic")
    assert rotator_ciclico is not None
    p1 = rotator_ciclico.get_proxy()
    p2 = rotator_ciclico.get_proxy()
    p3 = rotator_ciclico.get_proxy()
    assert p1 == "http://proxy1.test:8080"
    assert p2 == "http://proxy2.test:8080"
    assert p3 == "http://proxy1.test:8080"  # Vuelve al inicio

    # 3. Rotación aleatoria
    rotator_random = crear_proxy_rotator(proxies=proxies_test, rotacion="random")
    assert rotator_random is not None
    pr = rotator_random.get_proxy()
    assert pr in proxies_test

    # 4. BaseScraper con proxy rotator activo
    class ScraperPrueba(BaseScraper):
        def extraer_bicicletas(self):
            return []

    sitio_dummy = cfg.SitioObjetivo(
        nombre="SitioPrueba",
        base_url="https://prueba.com",
        seccion_emtb="https://prueba.com/emtb",
    )

    # Inyectamos temporalmente proxies en cfg para probar instanciación
    proxies_originales = cfg.PROXY_LIST
    try:
        cfg.PROXY_LIST = ["http://usuario:pass@proxy.corp:3128"]
        scraper = ScraperPrueba(sitio=sitio_dummy)
        assert scraper._proxy_rotator is not None
        assert scraper._proxy_rotator.get_proxy() == "http://usuario:pass@proxy.corp:3128"
        assert scraper._session_proxy is not None
    finally:
        cfg.PROXY_LIST = proxies_originales


def test_profundizacion_telemetria_bateria_upway_y_mammoth():
    """Valida la profundización de telemetría de batería (SoH % y ciclos) en Upway y Mammoth."""
    # 1. Upway: Batería sustituida / reemplazada / a estrenar
    txt_reemplazada = (
        "Batería Estado: Reemplazada Capacidad de la batería: 750 Wh "
        "Número de ciclos de carga de la batería: 1 Ubicación: Cuadro"
    )
    soh_r, ciclos_r = _extraer_salud_bateria(txt_reemplazada)
    assert soh_r == 100
    assert ciclos_r == 1
    assert _extraer_bateria(txt_reemplazada) == 750

    # 2. Upway: Capacidad restante porcentual
    txt_restante = "En esta bici la batería se ha comprobado y la capacidad restante es del 88% respecto al valor original de 625 Wh."
    soh_rest, _ = _extraer_salud_bateria(txt_restante)
    assert soh_rest == 88
    assert _extraer_bateria(txt_restante) == 625

    # 3. Upway: Ciclos de carga sin salud porcentual explícita
    txt_ciclos_solos = "Batería Estado: De origen Capacidad de la batería: 625 Wh Número de ciclos de carga de la batería: 5"
    soh_cs, ciclos_cs = _extraer_salud_bateria(txt_ciclos_solos)
    assert soh_cs is None
    assert ciclos_cs == 5

    # 4. Mammoth: Capacidad principal (EnergyPak 625) frente a extender opcional/compatible (250 Wh)
    txt_mammoth = "Batería: EnergyPak Smart 625EnergyPak Plus 250Wh range extender compatible"
    bat_m = _extraer_bateria(txt_mammoth)
    assert bat_m == 625

    # 5. Mammoth / Bicicleta nueva a estrenar (km=0 y garantía >= 2 años)
    bici_nueva = bici_prueba(sitio="Mammoth", titulo="Orbea Rise M20 2024", km=0, garantia_anos=3, bateria_wh=625)
    detalle_simulado = {}
    bici_enriquecida = _aplicar_detalle(bici_nueva, detalle_simulado)
    assert bici_enriquecida.bateria_salud_pct == 100
    assert bici_enriquecida.bateria_ciclos == 0

    # Mensaje de Telegram y Perito Mecánico Escéptico para bici nueva con SoH 100% y 0 ciclos (sin bono positivo)
    audit_nueva = auditar_perito_mecanico(bici_enriquecida)
    assert audit_nueva["delta_motor"] == 0.0
    assert audit_nueva["delta_garantia"] == 0.0
    assert "SoH medido: 100%" in audit_nueva["txt_motor"]
    assert "0 ciclos diagnosticados" in audit_nueva["txt_motor"]
    msg_nueva = formatear_mensaje(bici_enriquecida, audit_nueva["nota_final"], "Desglose")
    assert "625 Wh [SoH: 100% | 0 ciclos]" in msg_nueva


def test_radar_mercado_metricas_enriquecidas_y_heartbeat():
    """
    Valida:
      1. Soporte de pvp_original en BaseDatos y cálculo de descuento % vs PVP original.
      2. Enriquecimiento de obtener_estadisticas_mercado con metricas_por_sitio y resumen_global
         (permanencia media en stock, ahorro medio por rebajas y precios medios).
      3. Exportación de docs/radar_mercado.md con las nuevas tablas enriquecidas.
      4. Extractor de PVP original en tarjetas de Upway ('2.499 € 6.000 € nuevo' -> 6000.0).
      5. Formateo y envío de Heartbeat operativo para Telegram.
    """
    fd, path_tmp = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        db = BaseDatos(ruta=path_tmp)

        # 1. Registro con pvp_original en Upway y rebaja posterior
        bici_upway = bici_prueba(
            sitio="Upway",
            bici_id="upway-rise-01",
            titulo="Orbea Rise H30 2023",
            precio=2200.0,
            url="https://upway.es/products/orbea-rise-h30",
            pvp_original=5499.0,
        )
        res_ini = db.registrar_en_catalogo(bici_upway)
        assert res_ini["pvp_original"] == 5499.0
        assert res_ini["rebajas_detectadas"] == 0

        # Rebaja de 200 €
        from dataclasses import replace
        bici_rebajada = replace(bici_upway, precio=2000.0)
        res_reb = db.registrar_en_catalogo(bici_rebajada)
        assert res_reb["rebajas_detectadas"] == 1
        assert res_reb["ahorro_eur"] == 200.0

        # Segunda bici en Zona de Vigilancia (Bike Ocasión)
        bici_vig = bici_prueba(
            sitio="Bike Ocasión",
            bici_id="bo-vig-01",
            titulo="BH iLynx Trail Carbon 8.7",
            precio=3100.0,
            url="https://bike-ocasion.com/bici/bo-vig-01",
            pvp_original=6800.0,
        )
        db.registrar_en_catalogo(bici_vig)

        # 2. Métricas agregadas de mercado
        stats = db.obtener_estadisticas_mercado()
        assert stats["total"] == 2
        assert "metricas_por_sitio" in stats
        m_upway = stats["metricas_por_sitio"]["Upway"]
        assert m_upway["unidades"] == 1
        assert m_upway["precio_medio"] == 2000.0
        assert m_upway["con_rebajas"] == 1
        assert m_upway["ahorro_medio_rebajas"] == 200.0
        assert m_upway["descuento_pvp_medio_pct"] is not None
        assert m_upway["descuento_pvp_medio_pct"] > 60.0  # (5499 - 2000)/5499 = ~63.6%

        res_glob = stats["resumen_global"]
        assert res_glob["total"] == 2
        assert res_glob["con_rebajas"] == 1
        assert res_glob["ahorro_total_acumulado"] == 200.0
        assert res_glob["en_vigilancia"] == 1

        assert "Orbea Rise" in stats["modelos_clave"]
        assert stats["modelos_clave"]["Orbea Rise"]["precio_medio"] == 2000.0

        # 3. Exportación Markdown
        fd_md, path_md = tempfile.mkstemp(suffix=".md")
        os.close(fd_md)
        try:
            exportar_radar_mercado_md(ruta=path_md, db=db)
            with open(path_md, "r", encoding="utf-8") as f:
                md_contenido = f.read()

            assert "Distribución por Portal y Permanencia" in md_contenido
            assert "Días en Stock (medio)" in md_contenido
            assert "Ahorro Medio Rebajas" in md_contenido
            assert "Permanencia media global" in md_contenido
            assert "-200 €" in md_contenido
        finally:
            if os.path.exists(path_md):
                os.remove(path_md)

        # 4. Extractor PVP original de Upway
        scraper_up = UpwayScraper(cfg.SITIOS[2])
        ejemplo_txt = "Mejor precio Recién llegada Focus THRON² 6.9 2023 1m60-1m70 1786 km 2.499 € 6.000 € nuevo"
        pvp_detectado = scraper_up._parsear_pvp_original(ejemplo_txt)
        assert pvp_detectado == 6000.0

        # 5. Heartbeat formateo y envío mockeado
        resumen_hb = {
            "fecha_hora": "2026-11-14 12:00:15",
            "duracion_seg": 42.5,
            "conteo_por_portal": {"Bike Ocasión": 180, "Upway": 65, "Buhobike": 40, "Mammoth": 34},
            "total_procesadas": 319,
            "candidatas_aptas": 4,
            "notificadas": 2,
            "total_en_catalogo": 64,
            "total_en_vigilancia": 27,
            "estado": "🟢 Runner operativo",
        }
        msg_hb = formatear_heartbeat(resumen_hb)
        assert "Heartbeat Buscador e-MTB" in msg_hb
        assert "319 bicicletas" in msg_hb
        assert "Bike Ocasión: *180*" in msg_hb
        assert "*2* enviada(s)" in msg_hb
        assert "64" in msg_hb
        assert "🟢 Runner operativo" in msg_hb

        with patch.object(cfg, "TELEGRAM_BOT_TOKEN", "999999:TEST_RADAR_TOKEN"), \
             patch.object(cfg, "TELEGRAM_CHAT_ID", "123456"), \
             patch("requests.post") as mock_post:
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_post.return_value = mock_resp
            ok = enviar_heartbeat(resumen_hb)
            assert ok is True
            assert mock_post.called

    finally:
        try:
            if os.path.exists(path_tmp):
                os.remove(path_tmp)
        except PermissionError:
            pass


def test_mega_chollo_alerta_y_formato_telegram():
    """Valida que Mega Chollo requiera estrictamente >50% descuento vs PVP Y nota >= 9.0 (si nota < 9.0 es oferta normal)."""
    b_oferta = bici_prueba(
        titulo="Focus THRON² 6.9 2023",
        precio=2499.0,
        pvp_original=6000.0,
        km=1786,
    )

    # 1. Descuento >50% pero nota < 9.0 (ej. 8.5) -> Oferta normal, NO es Mega Chollo
    msg_normal = formatear_mensaje(b_oferta, 8.5, "Desglose pericial")
    assert "MEGA CHOLLO" not in msg_normal
    assert "Nueva oportunidad de e-MTB encontrada" in msg_normal
    assert "PVP Original: ~6000 €~ (*-58%* | Ahorro: *-3501 €*)" in msg_normal

    # 2. Descuento >50% Y nota >= 9.0 (ej. 9.2) -> ¡MEGA CHOLLO certificado!
    msg_mega = formatear_mensaje(b_oferta, 9.2, "Desglose pericial")
    assert "MEGA CHOLLO e-MTB DETECTADO" in msg_mega
    assert "-58% vs PVP" in msg_mega
    assert "PVP Original: ~6000 €~" in msg_mega
    assert "💥 *MEGA CHOLLO* *-58%*" in msg_mega
    assert "Ahorro: *-3501 €*" in msg_mega

    # 3. Mega Chollo (nota >= 9.0) con bajada de precio activa
    msg_mega_bajada = formatear_mensaje(b_oferta, 9.0, "Desglose", precio_anterior=2699.0)
    assert "MEGA CHOLLO + BAJADA DE PRECIO" in msg_mega_bajada
    assert "-58% vs PVP" in msg_mega_bajada
    assert "Ahorro: *-200 €*" in msg_mega_bajada

    # 4. Mega Chollo (nota >= 9.0) con entrada desde vigilancia y bajada
    seg_vig = {"precio_inicial": 3100.0, "entrada_desde_vigilancia": True}
    msg_mega_vig = formatear_mensaje(b_oferta, 9.1, "Desglose", seguimiento=seg_vig)
    assert "MEGA CHOLLO + ENTRADA DE VIGILANCIA" in msg_mega_vig

    # 5. Descuento menor al 50% con cualquier nota (no es Mega Chollo pero muestra PVP original)
    b_bajo_dto = bici_prueba(
        titulo="Trek Fuel EXe 9.5",
        precio=2500.0,
        pvp_original=4000.0,
    )
    msg_bajo = formatear_mensaje(b_bajo_dto, 9.5, "Desglose")
    assert "MEGA CHOLLO" not in msg_bajo
    assert "Nueva oportunidad de e-MTB encontrada" in msg_bajo
    assert "PVP Original: ~4000 €~ (*-38%* | Ahorro: *-1500 €*)" in msg_bajo

    # 6. Bonificación en evaluator._puntuacion_calidad_precio por descuento masivo
    pts_mega, just_mega = _puntuacion_calidad_precio(b_oferta)
    assert "Mega Chollo (58% dto vs PVP): +0.5" in just_mega or "dto vs PVP" in just_mega

    # 7. Diagnóstico en Heartbeat con Mega Chollos
    hb_data = {
        "fecha_hora": "2026-11-16 11:20:00",
        "duracion_seg": 35.0,
        "conteo_por_portal": {"Upway": 20},
        "total_procesadas": 20,
        "candidatas_aptas": 3,
        "notificadas": 1,
        "mega_chollos": 2,
        "total_en_catalogo": 70,
        "total_en_vigilancia": 25,
        "estado": "🟢 Runner operativo",
    }
    msg_hb = formatear_heartbeat(hb_data)
    assert "Mega Chollos (>50% dto y Nota >= 9.0): *2* 💥" in msg_hb


def test_segmentacion_sonora_vs_silenciosa_telegram():
    """Valida que las ofertas normales se envíen en silencio y solo los Mega Chollos con sonido prioritario (TODO 3)."""
    # 1. Función pericial es_mega_chollo
    b_chollo_real = bici_prueba(precio=2499.0, pvp_original=6000.0)
    assert es_mega_chollo(b_chollo_real, 9.2) is True
    assert es_mega_chollo(b_chollo_real, 8.9) is False

    b_bajo_dto = bici_prueba(precio=2500.0, pvp_original=4000.0)
    assert es_mega_chollo(b_bajo_dto, 9.5) is False

    b_sin_pvp = bici_prueba(precio=2500.0, pvp_original=None)
    assert es_mega_chollo(b_sin_pvp, 9.5) is False

    # 2. Despacho silencioso para oferta normal (nota 8.5)
    with patch("requests.post") as mock_post, patch.object(cfg, "TELEGRAM_BOT_TOKEN", "fake_token"), patch.object(cfg, "TELEGRAM_CHAT_ID", "123456"):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_post.return_value = mock_resp

        ok_normal = enviar(b_chollo_real, 8.5, "Desglose normal")
        assert ok_normal is True
        assert mock_post.called
        payload_normal = mock_post.call_args[1]["json"]
        assert payload_normal["disable_notification"] is True, "Las ofertas normales deben despacharse silenciosas (disable_notification=True)"

        # 3. Despacho sonoro prioritario para Mega Chollo (nota 9.2 y dto > 50%)
        mock_post.reset_mock()
        ok_mega = enviar(b_chollo_real, 9.2, "Desglose mega chollo")
        assert ok_mega is True
        payload_mega = mock_post.call_args[1]["json"]
        assert payload_mega["disable_notification"] is False, "Los Mega Chollos deben notificar con sonido prioritario (disable_notification=False)"

        # 4. Forzado explícito del parámetro silencioso
        mock_post.reset_mock()
        enviar(b_chollo_real, 9.2, "Desglose forzado silencio", silencioso=True)
        assert mock_post.call_args[1]["json"]["disable_notification"] is True

        mock_post.reset_mock()
        enviar(b_bajo_dto, 7.5, "Desglose forzado sonoro", silencioso=False)
        assert mock_post.call_args[1]["json"]["disable_notification"] is False

        # 5. Heartbeat se envía siempre en silencio para no molestar
        mock_post.reset_mock()
        enviar_heartbeat({"fecha_hora": "2026-11-17 01:00:00", "duracion_seg": 10.0})
        payload_hb = mock_post.call_args[1]["json"]
        assert payload_hb["disable_notification"] is True, "El Heartbeat debe enviarse en silencio (disable_notification=True)"


def test_rotacion_consecutiva_top3_y_aviso():
    """Valida entrega de 1 mejor bici por página y rotación ping-pong #1 -> #2 -> #1."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        ruta_db = f.name

    try:
        db = BaseDatos(ruta=ruta_db)

        # 1. BaseDatos: obtención inicial vacía y registro con estado_portales
        assert db.obtener_ultimo_analisis() is None

        db.registrar_analisis(
            top3_ids=["u-1", "w-1"],
            enviados_ids=["u-1", "w-1"],
            offset_usado=0,
            repetido=False,
            estado_portales={
                "Upway": {"top1_id": "u-1", "enviado_id": "u-1", "posicion": 1},
                "Wallapop": {"top1_id": "w-1", "enviado_id": "w-1", "posicion": 1},
            },
        )
        ult = db.obtener_ultimo_analisis()
        assert ult is not None
        assert ult["estado_portales"]["Upway"]["enviado_id"] == "u-1"
        assert ult["estado_portales"]["Wallapop"]["posicion"] == 1

        # 2. Formateo de mensajes de rotación por portal (#2) y retorno a #1
        b_alt = bici_prueba(sitio="Upway", bici_id="u-2", titulo="Orbea Rise M20 Alternativa", precio=2600.0)
        msg_rot2 = formatear_mensaje(
            b_alt,
            8.7,
            "Desglose de prueba",
            aviso_top_repetido=True,
            ranking_posicion=2,
            es_rotacion_portal=True,
        )
        assert "🔄 *#1 de Upway sin cambios respecto al análisis anterior*" in msg_rot2
        assert "💡 _Exponiendo alternativa #2 de Upway:_" in msg_rot2

        msg_ret1 = formatear_mensaje(
            b_alt,
            9.0,
            "Desglose de prueba",
            aviso_top_repetido=False,
            ranking_posicion=1,
            aviso_retorno_top1=True,
        )
        assert "🏆 *Confirmada #1 en Upway*" in msg_ret1

        msg_normal = formatear_mensaje(b_alt, 8.7, "Desglose de prueba", aviso_top_repetido=False)
        assert "sin cambios" not in msg_normal
        assert "Confirmada #1" not in msg_normal

        # 3. Heartbeat con rotación por portal activa
        hb_data = {
            "fecha_hora": "2026-11-19 12:00:00",
            "duracion_seg": 20.0,
            "total_procesadas": 15,
            "candidatas_aptas": 6,
            "notificadas": 3,
            "top_repetido": True,
            "portales_rotados": ["Upway", "Wallapop"],
            "portales_retorno_top1": ["Bike Ocasión"],
            "estado": "🟢 Runner operativo",
        }
        msg_hb = formatear_heartbeat(hb_data)
        assert "🔄 Alternativa #2 (misma #1): Upway, Wallapop" in msg_hb
        assert "🏆 Retorno a #1 confirmada: Bike Ocasión" in msg_hb

        # 4. Simular 3 pasadas consecutivas en main.ejecutar_busqueda con 4 portales
        from main import ejecutar_busqueda
        db2_fd, ruta_db2 = tempfile.mkstemp(suffix=".db")
        os.close(db2_fd)
        try:
            db2 = BaseDatos(ruta=ruta_db2)
            oportunidades_4_portales = [
                # Upway (2 válidas XC <21 kg)
                (bici_prueba(sitio="Upway", bici_id="u-1", titulo="BH iLynx Race Carbon 8.6", precio=2500.0, peso_kg=17.5), 9.0, "D"),
                (bici_prueba(sitio="Upway", bici_id="u-2", titulo="BH iLynx Race 8.4", precio=2600.0, peso_kg=17.8), 8.5, "D"),
                # Bike Ocasión (2 válidas XC <21 kg)
                (bici_prueba(sitio="Bike Ocasión", bici_id="bo-1", titulo="Scott Lumen eRIDE 900", precio=2700.0, peso_kg=16.5), 8.8, "D"),
                (bici_prueba(sitio="Bike Ocasión", bici_id="bo-2", titulo="Wilier Urta Hybrid XT", precio=2800.0, peso_kg=16.4), 8.0, "D"),
                # Wallapop (2 válidas XC <21 kg)
                (bici_prueba(sitio="Wallapop", bici_id="w-1", titulo="BH iLynx Race Carbon Pro", precio=2400.0, peso_kg=18.3, garantia_anos=0), 8.0, "D"),
                (bici_prueba(sitio="Wallapop", bici_id="w-2", titulo="Focus VAM2 SL 9.8 XC", precio=2200.0, peso_kg=18.5, garantia_anos=0), 7.0, "D"),
                # Mammoth (solo 1 respaldo >=21 kg -> siempre entrega su mejor opción y no rompe si repite)
                (bici_prueba(sitio="Mammoth", bici_id="m-1", titulo="BH iLynx Race Carbon Test Pesada", precio=3100.0, peso_kg=23.5), 4.0, "D"),
            ]

            with patch("main.BaseDatos", return_value=db2), \
                 patch("main._recolectar_oportunidades", return_value=oportunidades_4_portales), \
                 patch("main.exportar_radar_mercado_md"), \
                 patch("main.enviar", return_value=True) as mock_enviar, \
                 patch("main.enviar_heartbeat"), \
                 patch("main.enviar_heartbeat_black_friday"):

                # Día 1: #1 de cada página (u-1, bo-1, w-1, m-1)
                ejecutar_busqueda(forzar_envio=True)
                ids_dia1 = [c[0][0].bici_id for c in mock_enviar.call_args_list]
                assert set(ids_dia1) == {"u-1", "bo-1", "w-1", "m-1"}
                assert len(ids_dia1) == 4
                assert all(c[1]["aviso_top_repetido"] is False for c in mock_enviar.call_args_list)

                # Día 2 (mismo catálogo): las páginas con >=2 válidas rotan a #2 (u-2, bo-2, w-2), Mammoth sigue en m-1
                mock_enviar.reset_mock()
                ejecutar_busqueda(forzar_envio=True)
                por_sitio_d2 = {c[0][0].sitio: c for c in mock_enviar.call_args_list}
                assert por_sitio_d2["Upway"][0][0].bici_id == "u-2"
                assert por_sitio_d2["Upway"][1]["aviso_top_repetido"] is True
                assert por_sitio_d2["Upway"][1]["es_rotacion_portal"] is True
                assert por_sitio_d2["Upway"][1]["ranking_posicion"] == 2
                assert por_sitio_d2["Bike Ocasión"][0][0].bici_id == "bo-2"
                assert por_sitio_d2["Wallapop"][0][0].bici_id == "w-2"
                assert por_sitio_d2["Mammoth"][0][0].bici_id == "m-1"

                # Día 3 (mismo catálogo): vuelve a #1 (u-1, bo-1, w-1) con aviso_retorno_top1=True
                mock_enviar.reset_mock()
                ejecutar_busqueda(forzar_envio=True)
                por_sitio_d3 = {c[0][0].sitio: c for c in mock_enviar.call_args_list}
                assert por_sitio_d3["Upway"][0][0].bici_id == "u-1"
                assert por_sitio_d3["Upway"][1]["aviso_top_repetido"] is False
                assert por_sitio_d3["Upway"][1]["aviso_retorno_top1"] is True
                assert por_sitio_d3["Bike Ocasión"][0][0].bici_id == "bo-1"
                assert por_sitio_d3["Wallapop"][0][0].bici_id == "w-1"
                assert por_sitio_d3["Mammoth"][0][0].bici_id == "m-1"
        finally:
            try:
                if os.path.exists(ruta_db2):
                    os.unlink(ruta_db2)
            except (PermissionError, OSError):
                pass

    finally:
        # En Windows, SQLite puede mantener el archivo temporal abierto brevemente.
        try:
            if os.path.exists(ruta_db):
                os.unlink(ruta_db)
        except (PermissionError, OSError):
            pass


def test_wallapop_geolocalizado_y_filtros():
    """Valida WallapopScraper: geo-filtro 50 km Fuenlabrada, NLP, garantía particular y enriquecedor sin SPA."""
    from scrapers.wallapop import WallapopScraper, distancia_haversine_km
    from scrapers.enriquecedor_web import enriquecer_bici

    # 1. Config preserva índices 0..3 y registra Wallapop en el índice 4 con radio 50 km desde Fuenlabrada
    assert cfg.SITIOS[0].nombre == "Bike Ocasión"
    assert cfg.SITIOS[3].nombre == "Mammoth"
    assert cfg.SITIOS[4].nombre == "Wallapop"
    assert cfg.SITIOS[4].garantia_anos == 0
    assert cfg.WALLAPOP_RADIO_KM == 50

    dist_getafe = distancia_haversine_km(cfg.WALLAPOP_LAT, cfg.WALLAPOP_LON, 40.3057, -3.7329)
    assert 3.0 <= dist_getafe <= 10.0

    scraper = WallapopScraper(cfg.SITIOS[4])

    pagina_mock = {
        "data": {
            "section": {
                "payload": {
                    "items": [
                        {
                            "id": "abc111",
                            "category_id": 17000,
                            "title": "Orbea Rise H10 Talla M + incluye cargador",
                            "description": "Bicicleta doble suspensión, bateria 540w, 3000km, cadena a estrenar, cuadro carbono, motor Shimano EP8 RS.",
                            "price": {"amount": 2650.0, "currency": "EUR"},
                            "reserved": {"flag": False},
                            "has_warranty": {"flag": False},
                            "is_refurbished": {"flag": False},
                            "location": {"latitude": 40.3057, "longitude": -3.7329, "city": "Getafe"},
                            "web_slug": "orbea-rise-h10-abc111",
                            "images": [
                                {"urls": {"big": "https://cdn.wallapop.com/images/test1.jpg"}},
                            ],
                        },
                        {
                            "id": "lejos222",
                            "category_id": 17000,
                            "title": "Specialized Turbo Levo Talla M chollo",
                            "description": "Doble suspensión 700Wh 500 km.",
                            "price": {"amount": 2500.0, "currency": "EUR"},
                            "reserved": {"flag": False},
                            "location": {"latitude": 41.3851, "longitude": 2.1734, "city": "Barcelona"},
                            "bump": {"type": "country"},
                            "web_slug": "turbo-levo-bcn",
                        },
                        {
                            "id": "res333",
                            "category_id": 17000,
                            "title": "BH iLynx Trail t.M",
                            "description": "Doble suspensión 540Wh.",
                            "price": {"amount": 2400.0, "currency": "EUR"},
                            "reserved": {"flag": True},
                            "location": {"latitude": 40.2842, "longitude": -3.7942, "city": "Fuenlabrada"},
                            "web_slug": "bh-res",
                        },
                        {
                            "id": "grav444",
                            "category_id": 17000,
                            "title": "Orbea Gravel Eléctrica Talla M",
                            "description": "Ideal pistas.",
                            "price": {"amount": 2400.0, "currency": "EUR"},
                            "reserved": {"flag": False},
                            "location": {"latitude": 40.2842, "longitude": -3.7942, "city": "Fuenlabrada"},
                            "web_slug": "gravel-fuenla",
                        },
                        {
                            "id": "sintalla555",
                            "category_id": 17000,
                            "title": "Pivot Shuttle SL Talla M/L",
                            "description": "Doble suspensión.",
                            "price": {"amount": 2990.0, "currency": "EUR"},
                            "reserved": {"flag": False},
                            "location": {"latitude": 40.3200, "longitude": -3.7600, "city": "Leganés"},
                            "web_slug": "pivot-ml",
                        },
                        {
                            "id": "refurb666",
                            "category_id": 17000,
                            "title": "Kenevo SL + extender original 160w Talla S3",
                            "description": "Doble suspensión batería interna 320Wh + extender 160w incluido.",
                            "price": {"amount": 2900.0, "currency": "EUR"},
                            "reserved": {"flag": False},
                            "has_warranty": {"flag": True},
                            "is_refurbished": {"flag": True},
                            "location": {"latitude": 40.3300, "longitude": -3.7600, "city": "Leganés"},
                            "web_slug": "kenevo-s3",
                        },
                    ]
                }
            }
        },
        "meta": {"next_page": None},
    }

    with patch.object(scraper, "_obtener_pagina_api", return_value=pagina_mock):
        bicis = scraper.extraer_bicicletas()

    ids = [b.bici_id for b in bicis]
    assert "wallapop-abc111" in ids
    assert "wallapop-lejos222" not in ids, "Anuncios remotos > 50 km deben bloquearse aunque tengan bump country"
    assert "wallapop-res333" not in ids, "Anuncios reservados deben descartarse (S0)"
    assert "wallapop-grav444" not in ids, "Bicis Gravel/Urbanas deben descartarse"
    assert "wallapop-refurb666" in ids

    b_priv = next(b for b in bicis if b.bici_id == "wallapop-abc111")
    assert b_priv.talla == "M"
    assert b_priv.bateria_wh == 540
    assert b_priv.km == 3000, f"Debía extraer 3000 km pese a mencionar 'cadena a estrenar', obtuvo {b_priv.km}"
    assert b_priv.suspension_trasera == "si"
    assert b_priv.garantia_anos == 0
    assert "Getafe" in (b_priv.ubicacion or "")
    assert b_priv.imagenes == ["https://cdn.wallapop.com/images/test1.jpg"]

    b_ml = next(b for b in bicis if b.bici_id == "wallapop-sintalla555")
    assert b_ml.talla == "ML"
    apto_ml, _ = pasa_filtros_estrictos(b_ml)
    assert apto_ml is False, "Talla M/L no debe pasar el filtro estricto de Talla M"

    b_ref = next(b for b in bicis if b.bici_id == "wallapop-refurb666")
    assert b_ref.talla == "M", f"Specialized S3 equivale a talla M, obtuvo {b_ref.talla}"
    assert b_ref.range_extender_wh == 160
    assert b_ref.garantia_anos == 1

    # 2. Auditoría pericial y Telegram en particulares (garantia_anos=0) sin mentir sobre garantía profesional
    audit_priv = auditar_perito_mecanico(b_priv)
    assert "1 año de garantía" not in audit_priv["txt_motor"]
    assert "1 año de garantía" not in audit_priv["txt_bateria"]
    nota_priv, desglose_priv = valorar_autonomo(b_priv)
    assert "1 año de garantía" not in desglose_priv
    msg_priv = formatear_mensaje(b_priv, nota_priv, desglose_priv)
    assert "Sin garantía comercial (particular)" in msg_priv
    assert "📍 Ubicación: Getafe" in msg_priv

    # 3. Enriquecedor Wallapop usa galería de imágenes pre-cargada sin scrapear HTML SPA
    b_sin_km = bici_prueba(
        sitio="Wallapop",
        bici_id="wallapop-vis999",
        url="https://es.wallapop.com/item/wallapop-vis999",
        km=None,
        garantia_anos=0,
        peso_kg=18.5,
        ano=2023,
        suspension_trasera="si",
        imagenes=["https://cdn.wallapop.com/images/odo.jpg"],
    )
    with patch("scrapers.enriquecedor_web._buscar_en_cache", return_value=None), \
         patch("scrapers.enriquecedor_web._guardar_en_cache"), \
         patch("scrapers.enriquecedor_web._extraer_desde_ficha_sitio") as mock_ficha, \
         patch("scrapers.enriquecedor_web._extraer_km_de_imagenes", return_value=1420) as mock_vis, \
         patch.object(cfg, "GEMINI_API_KEY", "fake_key"):
        b_enr = enriquecer_bici(b_sin_km, url_ficha=b_sin_km.url)
        assert mock_ficha.called is False, "No debe intentar scrapear HTML SPA de Wallapop"
        assert mock_vis.called is True
        assert b_enr.km == 1420

    # 4. Casos borde adversariales: M-Team, 170-180 mm, motor 600W/750W, extender separado, JSON nulo, sin coords
    from scrapers.wallapop import _extraer_talla_wallapop
    assert _extraer_talla_wallapop("Orbea Rise M-Team 2023", "Horquilla 170-180 mm") == "No indicada"
    assert _extraer_range_extender("batería interna de 360Wh + extender 252Wh incluido") == 252
    assert _extraer_range_extender("Orbea Rise + extender incluido, motor 250w") == 252

    pagina_borde = {
        "data": {
            "section": {
                "payload": {
                    "items": [
                        {
                            "id": "sincoords",
                            "category_id": 17000,
                            "title": "Orbea Rise Talla M",
                            "price": {"amount": 2500.0},
                            "reserved": None,
                            "location": {},
                        },
                        {
                            "id": "motorw",
                            "category_id": 17000,
                            "title": "Orbea Rise M-Team 2023",
                            "description": "Bosch SX 600W y batería 360Wh. Extender 252w se vende por separado. 170-180 mm",
                            "price": {"amount": 2500.0},
                            "reserved": None,
                            "location": {"latitude": 40.2842, "longitude": -3.7942, "city": "Fuenlabrada"},
                            "web_slug": "motorw",
                        },
                        "item_corrupto_no_dict",
                    ]
                }
            }
        },
        "meta": None,
    }
    with patch.object(scraper, "_obtener_pagina_api", return_value=pagina_borde):
        bicis_borde = scraper.extraer_bicicletas()
    assert [b.bici_id for b in bicis_borde] == ["wallapop-motorw"]
    bm = bicis_borde[0]
    assert bm.talla == "No indicada"
    assert bm.bateria_wh == 360
    assert bm.range_extender_wh is None


def test_todo2_dedup_interportal_wallapop_estricto_y_cache_ddg():
    """Valida deduplicación cruzada inter-portal, filtros estrictos Wallapop/cuadro AL y caché DuckDuckGo."""
    from db import titulos_equivalentes_dedup
    from main import deduplicar_inter_portal
    from scrapers.wallapop import WallapopScraper
    from scrapers.enriquecedor_web import completar_desde_duckduckgo

    # 1. Deduplicación cruzada inter-portal en corrida y contra bicis_enviadas
    b_buho = bici_prueba(
        sitio="Buhobike",
        bici_id="24839",
        titulo="ORBEA RISE H10 T-M 2022 BICICLETA SEGUNDA MANO",
        precio=2599.0,
    )
    b_wala_clon = bici_prueba(
        sitio="Wallapop",
        bici_id="wallapop-clon-rise",
        titulo="ORBEA RISE H10 T-M 2022 BICICLETA SEGUNDA MANO - Talla: M",
        precio=2599.0,
        garantia_anos=0,
    )
    b_wala_barata = bici_prueba(
        sitio="Wallapop",
        bici_id="wallapop-barata",
        titulo="Orbea Rise H10 2023/24 540w Talla M",
        precio=2200.0,
        garantia_anos=0,
    )
    assert titulos_equivalentes_dedup(b_buho.titulo, b_wala_clon.titulo) is True
    assert titulos_equivalentes_dedup(b_buho.titulo, b_wala_barata.titulo) is False

    dedup = deduplicar_inter_portal([b_wala_clon, b_wala_barata, b_buho])
    ids_dedup = [b.bici_id for b in dedup]
    assert "24839" in ids_dedup
    assert "wallapop-clon-rise" not in ids_dedup, "El clon de Wallapop debe omitirse frente a la tienda oficial"
    assert "wallapop-barata" in ids_dedup

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        ruta_db = f.name
    try:
        db = BaseDatos(ruta=ruta_db)
        db.registrar(b_buho, 7.5)
        assert db.fue_enviada_equivalente(b_wala_clon) is True
        assert db.fue_enviada_equivalente(b_wala_barata) is False
    finally:
        try:
            if os.path.exists(ruta_db):
                os.unlink(ruta_db)
        except (PermissionError, OSError):
            pass

    # 2. Ghost E-ASX 160 Advanced AL y heurística conservadora de peso/cuadro
    b_ghost = Bicicleta(
        sitio="Wallapop",
        bici_id="wallapop-ghost",
        titulo="Ghost E-ASX 160 Advanced AL Shimano XT 2023",
        precio=2849.0,
        url="https://es.wallapop.com/item/ghost",
        talla="M",
    )
    b_ghost = completar_con_catalogo(b_ghost, aplicar_heuristica_peso=True)
    assert b_ghost.cuadro_material == "Aluminio"
    assert b_ghost.peso_kg >= 21.0
    apto_g, _ = pasa_filtros_estrictos(b_ghost)
    assert apto_g is False, "Ghost E-ASX 160 Advanced AL (>=21 kg) debe descartarse en filtro S3"

    b_desconocida = Bicicleta(
        sitio="Wallapop",
        bici_id="wallapop-unk",
        titulo="MTB Trail Carbon X12",
        precio=2500.0,
        url="https://es.wallapop.com/item/unk",
        talla="M",
    )
    b_desconocida = completar_con_catalogo(b_desconocida, aplicar_heuristica_peso=True)
    assert b_desconocida.cuadro_material == "Carbono"
    assert b_desconocida.peso_kg >= 19.0, "Sin batería/peso verificados nunca debe inferir peso pluma <19 kg"

    # 3. Filtros estrictos Wallapop: rechazar urbanas y anuncios genéricos sin modelo doble ni amortiguador
    scraper = WallapopScraper(cfg.SITIOS[4])
    pagina_estricta = {
        "data": {
            "section": {
                "payload": {
                    "items": [
                        {
                            "id": "generica1",
                            "category_id": 17000,
                            "title": "Bicicleta Eléctrica BH 237 km. Esta nueva!!",
                            "description": "Cuadro de carbono, horquilla Fox Rhythm, Talla M.",
                            "price": {"amount": 2100.0},
                            "reserved": {"flag": False},
                            "location": {"latitude": 40.2842, "longitude": -3.7942, "city": "Fuenlabrada"},
                            "web_slug": "bh-gen",
                        },
                        {
                            "id": "urbana2",
                            "category_id": 17000,
                            "title": "Bicicleta Orbea Diem 10 t.M Reacondicionada",
                            "description": "Correa carbono.",
                            "price": {"amount": 3055.0},
                            "reserved": {"flag": False},
                            "location": {"latitude": 40.2842, "longitude": -3.7942, "city": "Fuenlabrada"},
                            "web_slug": "diem-10",
                        },
                    ]
                }
            }
        },
        "meta": {"next_page": None},
    }
    with patch.object(scraper, "_obtener_pagina_api", return_value=pagina_estricta):
        assert scraper.extraer_bicicletas() == []

    # 4. Caché DuckDuckGo y omisión de títulos genéricos
    b_gen_ddg = bici_prueba(sitio="Wallapop", titulo="Bicicleta eléctrica", peso_kg=None, ano=None, suspension_trasera=None)
    with patch("scrapers.enriquecedor_web._buscar_duckduckgo") as mock_ddg:
        completar_desde_duckduckgo(b_gen_ddg)
        assert mock_ddg.called is False, "Títulos genéricos no deben disparar consultas DuckDuckGo"

    b_concreta = bici_prueba(sitio="Wallapop", titulo="Lapierre Overvolt TestX 2023", peso_kg=None, ano=None, suspension_trasera=None)
    cache_ddg_mem = {}

    def _fake_get_cache(k):
        return cache_ddg_mem.get(k)

    def _fake_set_cache(k, v):
        cache_ddg_mem[k] = v

    html_ddg = '<div class="result"><a class="result__a">TestX 2023</a><span class="result__snippet">Peso 19,2 kg doble suspensión</span></div>'
    with patch("scrapers.enriquecedor_web._buscar_en_cache", side_effect=_fake_get_cache), \
         patch("scrapers.enriquecedor_web._guardar_en_cache", side_effect=_fake_set_cache), \
         patch("scrapers.enriquecedor_web._buscar_duckduckgo", return_value=html_ddg) as mock_ddg2:
        b_out1 = completar_desde_duckduckgo(b_concreta)
        assert mock_ddg2.call_count == 1
        assert b_out1.peso_kg == 19.2
        assert b_out1.suspension_trasera == "si"

        b_concreta2 = bici_prueba(sitio="Wallapop", titulo="Lapierre Overvolt TestX 2023", peso_kg=None, ano=None, suspension_trasera=None)
        b_out2 = completar_desde_duckduckgo(b_concreta2)
        assert mock_ddg2.call_count == 1, "La segunda consulta debe resolverse desde caché en disco"
        assert b_out2.peso_kg == 19.2


def test_todo2_edge_cases_y_regresion():
    """Valida regresión de filtros materiales, fronteras regex Wallapop, dedup y caché DDG."""
    from db import titulos_equivalentes_dedup
    from main import deduplicar_inter_portal, _recolectar_oportunidades
    from scrapers.wallapop import WallapopScraper
    from scrapers.enriquecedor_web import completar_desde_duckduckgo

    # 1. Versiones numéricas de modelo distintas no deben colapsar en dedup (8.4 vs 8.6)
    assert titulos_equivalentes_dedup(
        "Lapierre Overvolt AM 8.4 2023",
        "Lapierre Overvolt AM 8.6 2023",
    ) is False
    assert titulos_equivalentes_dedup(
        "ORBEA RISE H10 T-M 2022",
        "ORBEA RISE H10 2022 Talla M",
    ) is True

    # 2. Oficial talla L no debe suprimir clon Wallapop talla M ni en dedup ni en flujo completo
    b_buho_L = bici_prueba(
        sitio="Buhobike",
        bici_id="24840",
        titulo="BH ILYNX RACE 8.4 2022 BICICLETA SEGUNDA MANO",
        precio=2599.0,
        talla="L",
    )
    b_wala_M = bici_prueba(
        sitio="Wallapop",
        bici_id="wala-m-xc",
        titulo="BH ILYNX RACE 8.4 2022 BICICLETA SEGUNDA MANO - Talla: M",
        precio=2599.0,
        talla="M",
        garantia_anos=0,
    )
    dedup_tallas = deduplicar_inter_portal([b_buho_L, b_wala_M])
    assert {b.bici_id for b in dedup_tallas} == {"24840", "wala-m-xc"}

    # 3. _recolectar_oportunidades: clon ya notificado en BD no entra ni en conocidas;
    #    y telemetría se rellena incluso cuando candidatas_pre queda vacío.
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        ruta_db = f.name
    try:
        db = BaseDatos(ruta=ruta_db)
        b_oficial_enviada = bici_prueba(
            sitio="Buhobike",
            bici_id="ofi-99",
            titulo="SCOTT LUMEN ERIDE 910 2023 BICICLETA ELECTRICA",
            precio=2799.0,
            talla="M",
        )
        db.registrar(b_oficial_enviada, 8.2)
        b_wala_clon_env = bici_prueba(
            sitio="Wallapop",
            bici_id="wala-lumen-clon",
            titulo="SCOTT LUMEN ERIDE 910 2023 BICICLETA ELECTRICA",
            precio=2799.0,
            talla="M",
            garantia_anos=0,
        )

        def _fake_scrap_clon(sitio):
            if sitio.nombre == "Wallapop":
                return [b_wala_clon_env]
            if sitio.nombre == "Buhobike":
                return [b_buho_L]  # Talla L -> rechazada en pre-filtro
            return []

        with patch("main._scrapear_sitio", side_effect=_fake_scrap_clon), \
             patch("main.enriquecer_y_valorar_bici", side_effect=lambda b: (b, 8.3, {})):
            res_clon = _recolectar_oportunidades(db, forzar_envio=False)
            assert res_clon == [], "Un clon Wallapop equivalente a una enviada no debe aparecer ni como conocida"

        # Flujo con Wallapop M sobreviviendo frente a Buhobike L
        def _fake_scrap_sobrevive(sitio):
            if sitio.nombre == "Wallapop":
                return [b_wala_M]
            if sitio.nombre == "Buhobike":
                return [b_buho_L]
            return []

        with patch("main._scrapear_sitio", side_effect=_fake_scrap_sobrevive), \
             patch("main.enriquecer_y_valorar_bici", side_effect=lambda b: (b, 8.4, {})):
            res_sobrevive = _recolectar_oportunidades(db, forzar_envio=False)
            assert [b.bici_id for b, _, _ in res_sobrevive] == ["wala-m-xc"]

        # Telemetría con candidatas_pre vacía
        tel_vacia = {}
        with patch("main._scrapear_sitio", side_effect=lambda s: [b_buho_L] if s.nombre == "Buhobike" else []):
            res_vacia = _recolectar_oportunidades(db, forzar_envio=False, telemetria=tel_vacia)
            assert res_vacia == []
            assert tel_vacia.get("total_procesadas") == 1
            assert tel_vacia.get("candidatas_pre") == 0
            assert tel_vacia.get("candidatas_aptas") == 0
            assert tel_vacia.get("conteo_por_portal", {}).get("Buhobike") == 1
    finally:
        try:
            if os.path.exists(ruta_db):
                os.unlink(ruta_db)
        except (PermissionError, OSError):
            pass

    # 4. Cuadro material y Orbea Rise Motor (sin falsos positivos en 'al' ni 'rise m')
    b_carb_al98 = Bicicleta(
        sitio="Wallapop",
        bici_id="w-carb-al98",
        titulo="e-MTB Trail Carbon al 98% de estado, al día",
        precio=2600.0,
        url="https://es.wallapop.com/item/carb",
        talla="M",
        bateria_wh=600,
    )
    b_carb_al98 = completar_con_catalogo(b_carb_al98, aplicar_heuristica_peso=True)
    assert b_carb_al98.cuadro_material == "Carbono", "El español 'al 98%' no debe clasificar el cuadro como Aluminio"

    b_rise_motor = Bicicleta(
        sitio="Wallapop",
        bici_id="w-rise-motor",
        titulo="Orbea Rise Motor Shimano EP801 2023",
        precio=2600.0,
        url="https://es.wallapop.com/item/risem",
        talla="M",
    )
    b_rise_motor = completar_con_catalogo(b_rise_motor, aplicar_heuristica_peso=False)
    assert b_rise_motor.peso_kg != 18.3, "'Orbea Rise Motor' no debe casar con el patrón 'orbea rise m'"

    # 5. Wallapop: fronteras de palabra + superíndice ² (JAM²) vs falsos positivos en español
    scraper = WallapopScraper(cfg.SITIOS[4])
    items_wp = {
        "data": {
            "section": {
                "payload": {
                    "items": [
                        {
                            "id": "jam2-ok",
                            "category_id": 17000,
                            "title": "Focus JAM² 6.8 Talla M 2023",
                            "description": "Motor Bosch 750Wh.",
                            "price": {"amount": 2800.0},
                            "reserved": {"flag": False},
                            "location": {"latitude": 40.2842, "longitude": -3.7942, "city": "Fuenlabrada"},
                            "web_slug": "jam2-ok",
                        },
                        {
                            "id": "falso-trail",
                            "category_id": 17000,
                            "title": "Conor E-Trail 29 Talla M",
                            "description": "Llantas doble pared, manillar riser, llevo luz led y gran volumen.",
                            "price": {"amount": 2100.0},
                            "reserved": {"flag": False},
                            "location": {"latitude": 40.2842, "longitude": -3.7942, "city": "Fuenlabrada"},
                            "web_slug": "falso-trail",
                        },
                    ]
                }
            }
        },
        "meta": {"next_page": None},
    }
    with patch.object(scraper, "_obtener_pagina_api", return_value=items_wp):
        bicis_wp = scraper.extraer_bicicletas()
    assert [b.bici_id for b in bicis_wp] == ["wallapop-jam2-ok"]

    # 6. DDG: extracción completa sin envenenar caché parcial y sin cachear fallos HTTP ("")
    cache_mem = {}
    html_full = (
        '<div class="result"><a class="result__a">X-Model 2023</a>'
        '<span class="result__snippet">Año del modelo: 2023. Peso 19,4 kg, doble suspensión</span></div>'
    )
    b_p1 = bici_prueba(sitio="Wallapop", titulo="Lapierre TestParcial Z9 2023", peso_kg=None, ano=2023, suspension_trasera="si")
    b_p2 = bici_prueba(sitio="Wallapop", titulo="Lapierre TestParcial Z9 2023", peso_kg=19.4, ano=None, suspension_trasera=None)
    with patch("scrapers.enriquecedor_web._buscar_en_cache", side_effect=lambda k: cache_mem.get(k)), \
         patch("scrapers.enriquecedor_web._guardar_en_cache", side_effect=lambda k, v: cache_mem.__setitem__(k, v)), \
         patch("scrapers.enriquecedor_web._buscar_duckduckgo", return_value=html_full) as mock_ddg_p:
        b_p1 = completar_desde_duckduckgo(b_p1)
        b_p2 = completar_desde_duckduckgo(b_p2)
        assert mock_ddg_p.call_count == 1
        assert b_p1.peso_kg == 19.4
        assert b_p2.ano == 2023
        assert b_p2.suspension_trasera == "si"

    cache_fail = {}
    b_fail = bici_prueba(sitio="Wallapop", titulo="Mondraker RetryFallo R5", peso_kg=None, ano=None, suspension_trasera=None)
    with patch("scrapers.enriquecedor_web._buscar_en_cache", side_effect=lambda k: cache_fail.get(k)), \
         patch("scrapers.enriquecedor_web._guardar_en_cache", side_effect=lambda k, v: cache_fail.__setitem__(k, v)), \
         patch("scrapers.enriquecedor_web._buscar_duckduckgo", return_value="") as mock_ddg_f:
        completar_desde_duckduckgo(b_fail)
        assert cache_fail == {}, "Un fallo HTTP/red ('') no debe cachearse 7 días"
        completar_desde_duckduckgo(b_fail)
        assert mock_ddg_f.call_count == 2


def test_perito_esceptico_v2_y_seleccion_por_portal():
    """Valida reglas anti-alucinación, física Full Power, contradicción NUEVA, genéricas, garantía/componentes y selección por portal."""
    from gemini_classifier import (
        auditar_perito_mecanico,
        valorar_autonomo,
        enriquecer_y_valorar_bici,
        _es_anuncio_generico_sin_modelo,
    )
    from main import _recolectar_oportunidades, seleccionar_por_portal
    from scrapers.wallapop import WallapopScraper

    # 1. Anuncios genéricos sin marca+modelo: Línea Roja <= 4.5 (DESCARTADA)
    b_gen_carbon = bici_prueba(
        sitio="Wallapop",
        titulo="BICI MONTAÑA ELECTRICA DOBLE CARBONO NUEVA Talla M",
        precio=2360.0,
        peso_kg=20.8,
        km=None,
        garantia_anos=0,
        componentes=None,
    )
    assert _es_anuncio_generico_sin_modelo(b_gen_carbon) is True
    aud_gen = auditar_perito_mecanico(b_gen_carbon)
    assert aud_gen["nota_final"] <= 4.5
    assert "Cap Línea Roja: Sí" in aud_gen["formula_str"]

    # Contradicción NUEVA + >50 km y marca sin modelo ("BH 237 km Esta nueva")
    b_contra = bici_prueba(
        sitio="Wallapop",
        titulo="Bicicleta Eléctrica BH 237 km. Esta nueva!!",
        km=237,
        peso_kg=19.0,
        garantia_anos=0,
    )
    assert _es_anuncio_generico_sin_modelo(b_contra) is True
    aud_contra = auditar_perito_mecanico(b_contra)
    assert aud_contra["delta_km"] == -2.0
    assert "CONTRADICCIÓN" in aud_contra["txt_km"]
    assert aud_contra["nota_final"] <= 4.5

    # Red Lines: Talla != M -> 0.0; Batería < 500 Wh -> <= 4.0
    b_talla_l = bici_prueba(titulo="Orbea Rise M20 2023", talla="L", km=500, peso_kg=18.5)
    assert auditar_perito_mecanico(b_talla_l)["nota_final"] == 0.0

    b_bat_360 = bici_prueba(titulo="Orbea Rise M20 2022", bateria_wh=360, km=500, peso_kg=18.5)
    assert auditar_perito_mecanico(b_bat_360)["nota_final"] <= 4.0

    # 2. Física anti-optimismo Full Power >= 625Wh vs excepciones ligeras y blindaje post-Gemini
    b_full_sin_modelo = Bicicleta(
        sitio="Wallapop",
        bici_id="w-fp-1",
        titulo="Bicicleta Eléctrica MTB Carbono Bosch CX 750Wh",
        precio=2800.0,
        url="https://es.wallapop.com/item/fp1",
        talla="M",
        bateria_wh=750,
        motor="Bosch Performance Line CX",
        cuadro_material="Carbono",
    )
    b_full_res = completar_con_catalogo(b_full_sin_modelo, aplicar_heuristica_peso=True)
    assert b_full_res.peso_kg >= 23.5

    # Blindaje post-Gemini si Gemini devuelve peso irreal <22.5 kg en Full Power 750Wh no excepción
    b_gem_fp = Bicicleta(
        sitio="Wallapop",
        bici_id="w-fp-gem",
        titulo="Lapierre Overvolt TestX 750Wh Carbono",
        precio=2750.0,
        url="https://es.wallapop.com/item/fpgem",
        talla="M",
        bateria_wh=750,
        motor="Bosch Performance Line CX",
        suspension_trasera="si",
        km=900,
        componentes="XT 12v, Fox 36",
    )
    resp_gem_halluc = {
        "peso_kg": 19.2,
        "cuadro_material": "Carbono",
        "modalidad": "Trail",
        "ano": 2023,
    }
    with patch("gemini_classifier.enriquecer_bici", side_effect=lambda b, **kw: b), \
         patch("gemini_classifier.completar_desde_duckduckgo", side_effect=lambda b: b), \
         patch("gemini_classifier._cargar_cache_ia", return_value={}), \
         patch("gemini_classifier._guardar_entrada_cache_ia"), \
         patch("gemini_classifier._llamar_gemini_api", return_value=resp_gem_halluc):
        b_gem_out, nota_gem_out, _ = enriquecer_y_valorar_bici(b_gem_fp)
        assert b_gem_out.peso_kg >= 22.5
        assert nota_gem_out <= 4.0

    # Excepciones ligeras y corrección de año Orbea Rise
    b_rise_21 = completar_con_catalogo(bici_prueba(titulo="Orbea Rise M20", ano=2021, motor=None))
    assert b_rise_21.motor == "Shimano EP8-RS"
    b_rise_25 = completar_con_catalogo(bici_prueba(titulo="Orbea Rise LT M10", ano=2025, bateria_wh=630, peso_kg=None, motor=None))
    assert b_rise_25.motor == "Shimano EP801-RS Gen2"
    b_amflow = completar_con_catalogo(Bicicleta(sitio="Mammoth", bici_id="amf1", titulo="Amflow PL Carbon 600Wh", precio=2990.0, url="https://m.es/amf", talla="M"))
    assert b_amflow.peso_kg < 21.0

    # 3. Eje Garantía (particular con factura -1.0 vs sin factura -1.5; Wallapop NLP factura) + Eje Precio/Comp
    scraper_wp = WallapopScraper(cfg.SITIOS[4])
    pagina_fact = {
        "data": {
            "section": {
                "payload": {
                    "items": [
                        {
                            "id": "fact1",
                            "category_id": 17000,
                            "title": "Orbea Rise M20 Talla M",
                            "description": "Cuadro carbono, XT 12v, Fox 34, 800 km, doble suspensión. Entrego factura de compra 2025.",
                            "price": {"amount": 2800.0},
                            "reserved": {"flag": False},
                            "has_warranty": {"flag": False},
                            "is_refurbished": {"flag": False},
                            "location": {"latitude": 40.2842, "longitude": -3.7942, "city": "Fuenlabrada"},
                            "web_slug": "rise-fact",
                        }
                    ]
                }
            }
        },
        "meta": {"next_page": None},
    }
    with patch.object(scraper_wp, "_obtener_pagina_api", return_value=pagina_fact):
        b_wp_fact = scraper_wp.extraer_bicicletas()[0]
    assert b_wp_fact.tiene_factura is True
    assert auditar_perito_mecanico(b_wp_fact)["delta_garantia"] == -1.0

    b_sin_fact = bici_prueba(sitio="Wallapop", titulo="Orbea Rise M20 2023", garantia_anos=0, tiene_factura=False, km=500, peso_kg=18.5)
    assert auditar_perito_mecanico(b_sin_fact)["delta_garantia"] == -1.5

    b_comp_basic = bici_prueba(titulo="Orbea Rise H30 2023", precio=2600.0, km=500, peso_kg=20.0, componentes="Deore 11v, frenos MT200, horquilla Judy Silver")
    assert auditar_perito_mecanico(b_comp_basic)["delta_precio"] == -1.0

    b_comp_none = bici_prueba(titulo="Orbea Rise M20 2023", precio=2600.0, km=500, peso_kg=18.5, componentes=None)
    assert auditar_perito_mecanico(b_comp_none)["delta_precio"] == -1.5

    _, fmt_v2 = valorar_autonomo(b_sin_fact)
    assert "🧮 Auditoría Pericial: Base 10.0" in fmt_v2
    assert "Cap Línea Roja:" in fmt_v2
    assert "• 🛣️ Km:" in fmt_v2
    assert "• ⚖️ Peso:" in fmt_v2
    assert "• 🔍 Motor y Batería:" in fmt_v2
    assert "• 🛡️ Garantía y Vendedor:" in fmt_v2
    assert "• 💰 Precio/Componentes:" in fmt_v2

    # 4. Ranking real sin degradar una 8.0 conocida frente a una 6.5 nueva + exclusión de genérica del Día 2
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f_ord:
        ruta_db_ord = f_ord.name
    try:
        db_ord = BaseDatos(ruta=ruta_db_ord)
        b_upway_conocida = bici_prueba(sitio="Upway", bici_id="u-conocida", titulo="BH iLynx Race Carbon 8.6 2023", precio=2600.0, peso_kg=17.5, km=800)
        db_ord.registrar(b_upway_conocida, 9.5)  # Ya notificada antes -> 'conocida'
        b_wala_flojita = bici_prueba(sitio="Wallapop", bici_id="w-flojita", titulo="BH iLynx Race 8.4 2023", precio=2700.0, peso_kg=18.9, km=1800, garantia_anos=0)
        b_wala_gen = bici_prueba(sitio="Wallapop", bici_id="w-gen", titulo="BICI MONTAÑA ELECTRICA DOBLE CARBONO", precio=2300.0, peso_kg=20.5, km=200, garantia_anos=0)

        def _scrap_ord(sitio):
            if sitio.nombre == "Upway":
                return [b_upway_conocida]
            if sitio.nombre == "Wallapop":
                return [b_wala_flojita, b_wala_gen]
            return []

        def _val_ord(b):
            if b.bici_id == "u-conocida":
                return b, 9.5, "OK"
            if b.bici_id == "w-flojita":
                return b, 6.5, "Media"
            return b, 4.5, "Genérica"

        with patch("main._scrapear_sitio", side_effect=_scrap_ord), \
             patch("main.enriquecer_y_valorar_bici", side_effect=_val_ord):
            ops = _recolectar_oportunidades(db_ord, forzar_envio=False)

        assert [x[0].bici_id for x in ops] == ["u-conocida", "w-flojita", "w-gen"]

        # Con w-flojita y w-gen en Wallapop: Día 2 NO debe degradar Wallapop a w-gen (genérica <=4.5)
        plan_d1 = seleccionar_por_portal(ops, ultimo_analisis=None)
        assert {x["item"][0].bici_id for x in plan_d1["seleccionados"]} == {"u-conocida", "w-flojita"}
        plan_d2 = seleccionar_por_portal(ops, ultimo_analisis={"estado_portales": plan_d1["estado_portales"]})
        por_sitio_d2 = {x["sitio"]: x["item"][0].bici_id for x in plan_d2["seleccionados"]}
        assert por_sitio_d2["Wallapop"] == "w-flojita", "No debe rotar hacia un anuncio genérico descartado"
    finally:
        try:
            if os.path.exists(ruta_db_ord):
                os.unlink(ruta_db_ord)
        except (PermissionError, OSError):
            pass

    # 5. Regresiones de auditoría adversaria:
    #    - Contradicción NUEVA con 5000 km conserva -3.5 (nunca suaviza a -2.0)
    b_liar_5000 = bici_prueba(titulo="Orbea Rise M20 NUEVA 5000 km", km=5000, peso_kg=18.5)
    aud_liar = auditar_perito_mecanico(b_liar_5000)
    assert aud_liar["delta_km"] == -3.5
    assert "CONTRADICCIÓN" in aud_liar["txt_km"]

    #    - Post-Gemini con Full Power (Shimano EP6 / Specialized 2.2) y bateria_wh=None también bloquea <22.5 kg
    b_ep6_none = Bicicleta(
        sitio="Wallapop",
        bici_id="w-ep6",
        titulo="Merida eOne-Forty TestEP6",
        precio=2700.0,
        url="https://es.wallapop.com/item/ep6",
        talla="M",
        motor="Shimano EP6",
        km=800,
        componentes="Deore 12v",
    )
    with patch("gemini_classifier.enriquecer_bici", side_effect=lambda b, **kw: b), \
         patch("gemini_classifier.completar_desde_duckduckgo", side_effect=lambda b: b), \
         patch("gemini_classifier._cargar_cache_ia", return_value={}), \
         patch("gemini_classifier._guardar_entrada_cache_ia"), \
         patch("gemini_classifier._llamar_gemini_api", return_value={"peso_kg": 19.5, "modalidad": "Trail"}):
        b_ep6_out, _, _ = enriquecer_y_valorar_bici(b_ep6_none)
        assert b_ep6_out.peso_kg >= 22.5

    #    - Unknown km (None) XC 6.0 NO supera a Trail 500 km 9.5 en clave_orden_estrictas
    from main import clave_orden_estrictas, ejecutar_busqueda
    op_unk_km = (bici_prueba(titulo="BH iLynx Race Carbon 8.4", km=None, peso_kg=16.8, modalidad="XC"), 6.0, "U")
    op_ver_trail = (bici_prueba(titulo="Specialized Turbo Levo SL", km=500, peso_kg=17.9, modalidad="Trail"), 9.5, "V")
    assert clave_orden_estrictas(op_ver_trail) > clave_orden_estrictas(op_unk_km)

    #    - Fallo de enviar() en un portal no avanza ping-pong y corrida vacía preserva estado_portales
    fd_fail, ruta_fail = tempfile.mkstemp(suffix=".db")
    os.close(fd_fail)
    try:
        db_fail = BaseDatos(ruta=ruta_fail)
        ops_fail = [
            (bici_prueba(sitio="Upway", bici_id="u-f1", titulo="BH iLynx Race Carbon 8.6", peso_kg=17.5, km=500), 9.0, "D"),
            (bici_prueba(sitio="Upway", bici_id="u-f2", titulo="BH iLynx Race 8.4", peso_kg=17.8, km=500), 8.5, "D"),
            (bici_prueba(sitio="Wallapop", bici_id="w-f1", titulo="Scott Lumen eRIDE 900", peso_kg=16.5, km=500), 8.5, "D"),
        ]

        # Envío falla en Upway y acierta en Wallapop -> Upway no debe avanzar a u-f2
        with patch("main.BaseDatos", return_value=db_fail), \
             patch("main._recolectar_oportunidades", return_value=ops_fail), \
             patch("main.exportar_radar_mercado_md"), \
             patch("main.enviar", side_effect=lambda b, *a, **kw: b.sitio != "Upway"), \
             patch("main.enviar_heartbeat"), \
             patch("main.enviar_heartbeat_black_friday"):
            ejecutar_busqueda(forzar_envio=True)

        ult_fail = db_fail.obtener_ultimo_analisis()
        assert "Upway" not in ult_fail["estado_portales"]
        assert ult_fail["estado_portales"]["Wallapop"]["enviado_id"] == "w-f1"

        # Corrida vacía conserva estado_portales previo (Wallapop)
        with patch("main.BaseDatos", return_value=db_fail), \
             patch("main._recolectar_oportunidades", return_value=[]), \
             patch("main.exportar_radar_mercado_md"), \
             patch("main.enviar_heartbeat"), \
             patch("main.enviar_heartbeat_black_friday"):
            ejecutar_busqueda(forzar_envio=True)
        ult_vacio = db_fail.obtener_ultimo_analisis()
        assert ult_vacio["estado_portales"]["Wallapop"]["enviado_id"] == "w-f1"
    finally:
        try:
            if os.path.exists(ruta_fail):
                os.unlink(ruta_fail)
        except (PermissionError, OSError):
            pass


def test_black_friday_canal_exclusivo_y_segundo_bot():
    """Valida detección PVP Mammoth, filtros/rúbrica Black Friday <= 3.500 €, dedup SQLite y envío al 2º bot."""
    from bs4 import BeautifulSoup
    from scrapers.mammoth import MammothScraper
    from main import _recolectar_oportunidades, ejecutar_busqueda

    # 1. Extractor Mammoth reconoce .price.is__old y rellena pvp_original (incluso si is__old aparece primero en DOM)
    html_mammoth = """
    <div class="card-content">
      <a href="/ebike-trek-fuel-ex-8/p-599999">
        <div class="card-product-name"><strong>trek</strong> ebike trek fuel+ ex 8 gen 2</div>
        <div class="card-product-price">
          <span class="price is__old">5.499,00 €</span>
          <span class="price is__discount">3.299,40 €</span>
        </div>
        <div class="card--product-sizes form-sizes-group"><ul><li><label>M</label></li></ul></div>
      </a>
    </div>
    <div class="card-content">
      <a href="/ebike-trek-no-pvp/p-599998">
        <div class="card-product-name"><strong>trek</strong> ebike trek powerfly fs 4</div>
        <div class="card-product-price"><span class="price">3.100,00 €</span><del>Proximamente</del></div>
        <div class="card--product-sizes form-sizes-group"><ul><li><label>M</label></li></ul></div>
      </a>
    </div>
    """
    sitio_mammoth = next(s for s in cfg.SITIOS if s.nombre == "Mammoth")
    m_scraper = MammothScraper(sitio_mammoth)
    soup_m = BeautifulSoup(html_mammoth, "html.parser")
    bicis_m = m_scraper._extraer_de_sopa(soup_m, url_listado=sitio_mammoth.seccion_emtb)
    assert len(bicis_m) == 2
    assert bicis_m[0].precio == 3299.4
    assert bicis_m[0].pvp_original == 5499.0
    assert bicis_m[0].talla == "M"
    assert bicis_m[1].pvp_original is None

    # 2. Acepta bici XC nueva hasta 3.500 € (< 21 kg, >= 500 Wh, >= 35% dto, <= 130 mm) pero la mantiene fuera del filtro diario >3300
    b_bf_nueva = bici_prueba(
        sitio="Buhobike",
        bici_id="bf-new-1",
        titulo="BH iLynx Race Carbon 8.6 2025",
        precio=3450.0,
        pvp_original=5999.0,
        km=0,
        peso_kg=17.2,
        bateria_wh=540,
        motor="BH 2EXMAG",
        componentes="Shimano XT 12v Fox Factory Kashima",
        cuadro_material="Carbono",
        modalidad="XC",
        recorrido_mm=120,
        suspension_trasera="si",
        garantia_anos=3,
        url="https://www.buhobike.com/electricas-trail-dobles/123-bh-ilynx-race-carbon.html",
    )
    assert pasa_filtros_estrictos(b_bf_nueva)[0] is False
    assert pasa_prefiltro_black_friday(b_bf_nueva)[0] is True
    ok_bf, nota_bf, dto_bf, etiq_bf, _ = evaluar_oportunidad_black_friday(b_bf_nueva)
    assert ok_bf is True and nota_bf >= 7.5 and dto_bf == 42.5
    assert "NUEVA" in etiq_bf

    #    Exposición 1 km en tienda oficial / particular nuevo exige estrictamente > 500 Wh (500 Wh exactos se rechaza)
    b_expo_500 = bici_prueba(
        sitio="Mammoth",
        bici_id="bf-expo-500",
        titulo="BH iLynx Race Carbon Pro XT",
        precio=2899.0,
        pvp_original=7500.0,
        km=1,
        peso_kg=17.8,
        bateria_wh=500,
        componentes="XT 12v Fox Factory",
        modalidad="XC / Downcountry",
        recorrido_mm=120,
        suspension_trasera="si",
        garantia_anos=3,
        url="https://www.mammothbikes.com/bf-expo-500",
    )
    assert evaluar_oportunidad_black_friday(b_expo_500)[0] is False
    b_expo = bici_prueba(**{**b_expo_500.to_dict(), "bici_id": "bf-expo-1", "bateria_wh": 540})
    ok_expo, nota_expo, dto_expo, etiq_expo, _ = evaluar_oportunidad_black_friday(b_expo)
    assert ok_expo is True and nota_expo >= 8.0 and dto_expo > 60.0
    assert "EXPOSICIÓN" in etiq_expo

    #    Tiendas/anuncios de ocasión o reacondicionadas quedan bloqueadas SIEMPRE en Black Bike Beast
    for b_oc in (
        bici_prueba(sitio="Bike Ocasión", bici_id="oc-bo", precio=2800.0, pvp_original=7000.0, km=1, suspension_trasera="si"),
        bici_prueba(sitio="Upway", bici_id="oc-up", precio=2800.0, pvp_original=7000.0, km=10, suspension_trasera="si"),
        bici_prueba(sitio="Buhobike", bici_id="oc-bh-2m", precio=2800.0, pvp_original=7000.0, km=10, url="https://www.buhobike.com/segunda-mano-electricas/1-bici.html", suspension_trasera="si"),
        bici_prueba(sitio="Wallapop", bici_id="oc-reac", titulo="BH iLynx Race Carbon Reacondicionada", precio=2800.0, pvp_original=7000.0, km=10, suspension_trasera="si"),
    ):
        assert pasa_prefiltro_black_friday(b_oc)[0] is False
        assert evaluar_oportunidad_black_friday(b_oc)[0] is False

    # 3. Rechazos estrictos anti-alucinación / peso / descuento insuficiente / >3500 € / sin doble confirmada / peso estimado IA
    assert evaluar_oportunidad_black_friday(bici_prueba(precio=3501.0, pvp_original=7000.0, km=0, suspension_trasera="si"))[0] is False
    assert evaluar_oportunidad_black_friday(bici_prueba(precio=2800.0, pvp_original=6000.0, km=0, peso_kg=23.2, suspension_trasera="si"))[0] is False
    assert evaluar_oportunidad_black_friday(bici_prueba(precio=2800.0, pvp_original=6000.0, km=0, peso_kg=19.2, suspension_trasera=None))[0] is False
    assert evaluar_oportunidad_black_friday(bici_prueba(precio=3399.0, pvp_original=4499.0, km=0, peso_kg=19.0, suspension_trasera="si"))[0] is False  # 24% dto < 35%
    assert evaluar_oportunidad_black_friday(bici_prueba(titulo="Bike NUEVA a estrenar", precio=2500.0, pvp_original=6000.0, km=120, suspension_trasera="si"))[0] is False
    assert evaluar_oportunidad_black_friday(bici_prueba(precio=2500.0, pvp_original=6000.0, km=None, suspension_trasera="si"))[0] is False
    assert evaluar_oportunidad_black_friday(bici_prueba(precio=2500.0, pvp_original=None, km=0, suspension_trasera="si"))[0] is False

    #    Peso sin dato real rellenado solo por heurística Regla B o Gemini API no debe pasar Black Friday
    from gemini_classifier import enriquecer_y_valorar_bici
    b_peso_desconocido = Bicicleta(
        sitio="Buhobike",
        bici_id="bf-peso-ia",
        titulo="BH iLynx Race Carbon 8.8 2025",
        precio=3400.0,
        pvp_original=6000.0,
        url="https://www.buhobike.com/electricas-trail-dobles/999-bh-ilynx-race.html",
        talla="M",
        bateria_wh=540,
        cuadro_material="Carbono",
        motor="BH 2EXMAG",
        modalidad="XC / Downcountry",
        recorrido_mm=120,
        km=0,
        componentes="XT 12v",
        suspension_trasera="si",
        garantia_anos=3,
        peso_kg=None,
    )
    with patch("gemini_classifier.enriquecer_bici", side_effect=lambda b, **kw: b), \
         patch("gemini_classifier.completar_desde_duckduckgo", side_effect=lambda b: b), \
         patch("gemini_classifier._cargar_cache_ia", return_value={}), \
         patch("gemini_classifier._guardar_entrada_cache_ia"), \
         patch("gemini_classifier._llamar_gemini_api", return_value=None):
        b_out_heur, _, _ = enriquecer_y_valorar_bici(b_peso_desconocido)
    assert b_out_heur.peso_kg is not None and getattr(b_out_heur, "_peso_estimado", False) is True
    assert evaluar_oportunidad_black_friday(b_out_heur)[0] is False

    #    Un anuncio BF oficial >3.300 EUR no debe suprimir a su clon Wallapop <=3.300 EUR en el flujo diario
    b_of_3320 = bici_prueba(
        sitio="Buhobike",
        bici_id="bh-3320",
        titulo="BH iLynx Race Carbon 8.4 2024",
        precio=3320.0,
        pvp_original=6000.0,
        km=0,
        peso_kg=17.5,
        bateria_wh=540,
        suspension_trasera="si",
        url="https://www.buhobike.com/electricas-trail-dobles/3320-ilynx-race.html",
    )
    b_wl_3295 = bici_prueba(
        sitio="Wallapop",
        bici_id="wl-3295",
        titulo="BH iLynx Race Carbon 8.4 2024",
        precio=3295.0,
        km=500,
        peso_kg=17.5,
        bateria_wh=540,
        suspension_trasera="si",
        url="https://es.wallapop.com/item/3295",
    )
    fd_sep, ruta_sep = tempfile.mkstemp(suffix=".db")
    os.close(fd_sep)
    try:
        db_sep = BaseDatos(ruta=ruta_sep)
        fake_b_sep = MagicMock(); fake_b_sep.extraer_bicicletas.return_value = [b_of_3320]
        fake_w_sep = MagicMock(); fake_w_sep.extraer_bicicletas.return_value = [b_wl_3295]
        fake_empty_sep = MagicMock(); fake_empty_sep.extraer_bicicletas.return_value = []
        tele_sep = {}
        with patch.dict(
            "main.SCRAPERS",
            {
                "Buhobike": lambda s: fake_b_sep,
                "Wallapop": lambda s: fake_w_sep,
                "Bike Ocasión": lambda s: fake_empty_sep,
                "Upway": lambda s: fake_empty_sep,
                "Mammoth": lambda s: fake_empty_sep,
            },
            clear=True,
        ), patch("main.enriquecer_y_valorar_bici", side_effect=lambda b: (b, 8.8, "OK")):
            ops_sep = _recolectar_oportunidades(db_sep, telemetria=tele_sep)
        assert [b.bici_id for b, _, _ in ops_sep] == ["wl-3295"]
        assert [x[0].bici_id for x in tele_sep["black_friday_pool"]] == ["bh-3320"]
    finally:
        if os.path.exists(ruta_sep):
            os.unlink(ruta_sep)

    # 4. Formato y envío exclusivo al 2º bot/chat configurado
    msg_bf = formatear_mensaje_black_friday(b_bf_nueva, nota_bf, dto_bf, etiq_bf, "Dto PVP -42.5%")
    assert "BLACK FRIDAY EXCLUSIVO (-42% PVP)" in msg_bf or "BLACK FRIDAY EXCLUSIVO (-43% PVP)" in msg_bf
    assert "NUEVA (0 km)" in msg_bf
    assert "3450 €" in msg_bf and "5999 €" in msg_bf

    resp_ok = MagicMock()
    resp_ok.status_code = 200
    resp_ok.raise_for_status.return_value = None
    with patch.object(cfg, "TELEGRAM_BOT_TOKEN_BLACK_FRIDAY", "999999:TEST_BF_TOKEN"), \
         patch.object(cfg, "TELEGRAM_CHAT_ID_BLACK_FRIDAY", "-100999888"), \
         patch("notifier.requests.post", return_value=resp_ok) as mock_post:
        assert enviar_black_friday(b_bf_nueva, nota_bf, dto_bf, etiq_bf, "Dto PVP") is True
        called_url = mock_post.call_args.args[0]
        called_payload = mock_post.call_args.kwargs["json"]
        assert "999999:TEST_BF_TOKEN" in called_url
        assert called_payload["chat_id"] == "-100999888"
        assert called_payload["disable_notification"] is False

    # 5. Dedup SQLite BF + Integración _recolectar_oportunidades y ejecutar_busqueda sin contaminar el bot #1 (>3300)
    fd_bf, ruta_bf = tempfile.mkstemp(suffix=".db")
    os.close(fd_bf)
    try:
        db_bf = BaseDatos(ruta=ruta_bf)
        assert db_bf.debe_reenviarse_black_friday(b_bf_nueva) is True
        db_bf.registrar_black_friday(b_bf_nueva, nota_bf, dto_bf)
        assert db_bf.debe_reenviarse_black_friday(b_bf_nueva) is False
        b_bf_clon_w = bici_prueba(
            sitio="Wallapop",
            bici_id="wallapop-clon-bf",
            titulo="BH iLynx Race Carbon 8.6 2025 nueva",
            precio=3450.0,
            km=0,
        )
        assert db_bf.fue_enviada_black_friday_equivalente(b_bf_clon_w) is True
        b_bf_rebaja = bici_prueba(**{**b_bf_nueva.to_dict(), "precio": 3199.0})
        assert db_bf.debe_reenviarse_black_friday(b_bf_rebaja) is True

        # Integración end-to-end: bici nueva de 3.450 € va solo al bot Black Friday, mientras una diaria va al bot normal
        b_diaria = bici_prueba(
            sitio="Upway",
            bici_id="upway-diaria-1",
            titulo="BH iLynx Race Carbon 8.4 2023",
            precio=2799.0,
            pvp_original=5999.0,
            km=600,
            peso_kg=17.5,
            bateria_wh=540,
            suspension_trasera="si",
        )
        b_bf_2 = bici_prueba(**{**b_bf_nueva.to_dict(), "bici_id": "bf-new-e2e"})

        fake_buhobike = MagicMock()
        fake_buhobike.extraer_bicicletas.return_value = [b_bf_2]
        fake_upway = MagicMock()
        fake_upway.extraer_bicicletas.return_value = [b_diaria]
        fake_empty = MagicMock()
        fake_empty.extraer_bicicletas.return_value = []

        telemetria = {}
        with patch.dict(
            "main.SCRAPERS",
            {
                "Buhobike": lambda s: fake_buhobike,
                "Upway": lambda s: fake_upway,
                "Bike Ocasión": lambda s: fake_empty,
                "Mammoth": lambda s: fake_empty,
                "Wallapop": lambda s: fake_empty,
            },
            clear=True,
        ), patch("main.enriquecer_y_valorar_bici", side_effect=lambda b: (b, 9.0, "OK")):
            ops_diarias = _recolectar_oportunidades(db_bf, telemetria=telemetria)

        assert [b.bici_id for b, _, _ in ops_diarias] == ["upway-diaria-1"]
        assert len(telemetria["black_friday_pool"]) == 1
        assert telemetria["black_friday_pool"][0][0].bici_id == "bf-new-e2e"

        enviados_normales = []
        enviados_bf = []
        with patch("main.BaseDatos", return_value=db_bf), \
             patch("main._recolectar_oportunidades", side_effect=lambda db, forzar_envio=False, telemetria=None: (
                 telemetria.update({"black_friday_pool": [(b_bf_2, nota_bf, dto_bf, etiq_bf, "BF OK")], "total_procesadas": 2, "conteo_por_portal": {"Upway": 1, "Buhobike": 1}})
                 if telemetria is not None else None,
                 [(b_diaria, 9.0, "OK")],
             )[1]), \
             patch("main.exportar_radar_mercado_md"), \
             patch("main.enviar", side_effect=lambda b, *a, **kw: enviados_normales.append(b.bici_id) or True), \
             patch("main.enviar_black_friday", side_effect=lambda *a, **kw: enviados_bf.append((kw.get("bici") or a[0]).bici_id) or True), \
             patch("main.enviar_heartbeat") as mock_hb, \
             patch("main.enviar_heartbeat_black_friday") as mock_hb_bf, \
             patch.object(cfg, "TELEGRAM_BOT_TOKEN_BLACK_FRIDAY", "999999:TEST_BF_TOKEN"):
            ejecutar_busqueda(forzar_envio=False)
            assert enviados_normales == ["upway-diaria-1"]
            assert enviados_bf == ["bf-new-e2e"]
            assert mock_hb.call_args.args[0]["black_friday_notificadas"] == 1
            assert mock_hb_bf.call_args.args[0]["black_friday_encontradas"] == 1

        # 6. Formato y envío del heartbeat dedicado de Black Friday al 2º bot
        from notifier import formatear_heartbeat_black_friday, enviar_heartbeat_black_friday
        txt_hb_bf = formatear_heartbeat_black_friday({
            "fecha_hora": "2026-11-20 13:55:00",
            "duracion_seg": 78.2,
            "total_procesadas": 350,
            "black_friday_encontradas": 0,
            "black_friday_notificadas": 0,
            "estado": "🟢 Runner operativo",
        })
        assert "Black Bike Beast" in txt_hb_bf
        assert "0* bicis cumplen hoy todos los criterios estrictos" in txt_hb_bf
        with patch.object(cfg, "TELEGRAM_BOT_TOKEN_BLACK_FRIDAY", "999999:TEST_BF_TOKEN"), \
             patch.object(cfg, "TELEGRAM_CHAT_ID_BLACK_FRIDAY", "-100999888"), \
             patch("notifier.requests.post", return_value=resp_ok) as mock_post_hb_bf:
            assert enviar_heartbeat_black_friday({"fecha_hora": "2026-11-20 13:55:00", "duracion_seg": 1.0, "total_procesadas": 10}) is True
            assert "999999:TEST_BF_TOKEN" in mock_post_hb_bf.call_args.args[0]
            assert mock_post_hb_bf.call_args.kwargs["json"]["chat_id"] == "-100999888"
            assert mock_post_hb_bf.call_args.kwargs["json"]["disable_notification"] is True

        # 7. Respaldo Top 3 (<= 3.500 € primero y luego 3.501-4.000 €, XC primero y luego Trail ligera/MTB, > 500 Wh, < 21 kg)
        from evaluator import pasa_prefiltro_respaldo_black_friday, evaluar_respaldo_black_friday
        from notifier import formatear_informe_respaldo_black_friday

        b_over_1 = bici_prueba(
            sitio="Mammoth",
            bici_id="resp-ilynx",
            titulo="BH iLynx Race Carbon 8.8 XT",
            precio=3799.0,
            pvp_original=6999.0,
            km=0,
            peso_kg=17.8,
            bateria_wh=540,
            motor="BH 2EXMAG",
            modalidad="XC / Downcountry",
            recorrido_mm=120,
            suspension_trasera="si",
            url="https://www.mammothbikes.com/ebike-bh-ilynx-race/p-1",
        )
        b_over_2 = bici_prueba(
            sitio="Buhobike",
            bici_id="resp-lumen",
            titulo="Orbea Rise M20 Carbon 2025",
            precio=3490.0,
            pvp_original=5999.0,
            km=0,
            peso_kg=18.3,
            bateria_wh=540,
            motor="Shimano EP801 RS",
            modalidad="Trail",
            recorrido_mm=140,
            suspension_trasera="si",
            url="https://www.buhobike.com/3230-electricas-trail-dobles/resp-lumen.html",
        )
        b_over_3 = bici_prueba(
            sitio="Wallapop",
            bici_id="resp-bmc",
            titulo="BH iLynx Race Carbon LT 7.9",
            precio=3194.0,
            pvp_original=6500.0,
            km=400,
            peso_kg=17.5,
            bateria_wh=540,
            motor="BH 2EXMAG",
            modalidad="XC / Downcountry",
            recorrido_mm=120,
            suspension_trasera="si",
            url="https://es.wallapop.com/item/resp-bmc",
        )
        b_heavy_over = bici_prueba(sitio="Mammoth", bici_id="resp-heavy", precio=3800.0, pvp_original=7000.0, km=0, peso_kg=24.0, bateria_wh=750, suspension_trasera="si")
        b_caro_8399 = bici_prueba(sitio="Mammoth", bici_id="resp-8399", titulo="Scott Lumen 910", precio=8399.0, pvp_original=9999.0, km=0, peso_kg=16.5, bateria_wh=520, modalidad="XC / Downcountry", recorrido_mm=130, suspension_trasera="si")
        b_bat_360 = bici_prueba(sitio="Mammoth", bici_id="resp-360", titulo="Scott Lumen 920", precio=3400.0, pvp_original=5999.0, km=0, peso_kg=16.5, bateria_wh=360, modalidad="XC / Downcountry", recorrido_mm=130, suspension_trasera="si")
        b_ocasion_resp = bici_prueba(sitio="Bike Ocasión", bici_id="resp-oc", titulo="Scott Lumen eRide 920", precio=3400.0, pvp_original=7000.0, km=400, peso_kg=16.5, bateria_wh=520, modalidad="XC / Downcountry", recorrido_mm=120, suspension_trasera="si")
        b_km_alto = bici_prueba(sitio="Wallapop", bici_id="resp-km1400", titulo="BH iLynx Race Carbon", precio=2800.0, pvp_original=6500.0, km=1411, peso_kg=16.8, bateria_wh=540, modalidad="XC / Downcountry", recorrido_mm=120, suspension_trasera="si")

        assert pasa_prefiltro_respaldo_black_friday(b_over_1)[0] is True
        assert pasa_prefiltro_respaldo_black_friday(b_over_2)[0] is True
        assert pasa_prefiltro_respaldo_black_friday(b_over_3)[0] is True
        assert pasa_prefiltro_respaldo_black_friday(b_caro_8399)[0] is False
        assert evaluar_respaldo_black_friday(b_caro_8399)[0] is False
        assert pasa_prefiltro_respaldo_black_friday(b_bat_360)[0] is False
        assert evaluar_respaldo_black_friday(b_bat_360)[0] is False
        assert pasa_prefiltro_respaldo_black_friday(b_ocasion_resp)[0] is False
        assert evaluar_respaldo_black_friday(b_ocasion_resp)[0] is False
        assert pasa_prefiltro_respaldo_black_friday(b_km_alto)[0] is False
        assert evaluar_respaldo_black_friday(b_km_alto)[0] is False
        # Con BH_EN_SEGUNDO_PLANO=False (modo neutro por marca), valida <= 3.500 € XC > <= 3.500 € Trail > 3.501-4.000 € XC y rotación Top 3
        with patch.object(cfg, "BH_EN_SEGUNDO_PLANO", False):
            ok_r1, dto_r1, _, mot_r1, clave_r1 = evaluar_respaldo_black_friday(b_over_1, nota_perito=7.5)
            ok_r2, dto_r2, _, mot_r2, clave_r2 = evaluar_respaldo_black_friday(b_over_2, nota_perito=6.5)
            ok_r3, dto_r3, _, mot_r3, clave_r3 = evaluar_respaldo_black_friday(b_over_3, nota_perito=6.0)
            assert ok_r1 and "+299 € sobre tope 3.500 €" in mot_r1
            assert ok_r2 and "Trail ligera" in mot_r2
            assert ok_r3 and "400 km" in mot_r3
            assert clave_r3 > clave_r2 > clave_r1
            assert evaluar_respaldo_black_friday(b_heavy_over)[0] is False

            # Integración en _recolectar_oportunidades + ejecutar_busqueda sin contaminar diarias ni historial_catalogo
            fake_m_resp = MagicMock(); fake_m_resp.extraer_bicicletas.return_value = [b_over_1]
            fake_w_resp = MagicMock(); fake_w_resp.extraer_bicicletas.return_value = [b_over_3]
            fake_bo_oc = MagicMock(); fake_bo_oc.extraer_bicicletas.return_value = [b_ocasion_resp]
            tele_r = {}
            with patch.dict(
                "main.SCRAPERS",
                {
                    "Mammoth": lambda s: fake_m_resp,
                    "Bike Ocasión": lambda s: fake_bo_oc,
                    "Buhobike": lambda s: fake_empty,
                    "Upway": lambda s: fake_empty,
                    "Wallapop": lambda s: fake_w_resp,
                },
                clear=True,
            ), patch("main.enriquecer_y_valorar_bici", side_effect=lambda b: (b, 7.5, "OK")):
                ops_r = _recolectar_oportunidades(db_bf, telemetria=tele_r)
            assert [b.bici_id for b, _, _ in ops_r] == ["resp-bmc"]
            assert tele_r["black_friday_pool"] == []
            assert [x[0].bici_id for x in tele_r["black_friday_respaldo_pool"]] == ["resp-bmc", "resp-ilynx"]
            assert db_bf.obtener_seguimiento("resp-ilynx") is None

            items_top3 = [
                (b_over_3, dto_r3, 6.0, mot_r3),
                (b_over_2, dto_r2, 6.5, mot_r2),
                (b_over_1, dto_r1, 7.5, mot_r1),
            ]
            txt_top3 = formatear_informe_respaldo_black_friday(items_top3)
            assert "Top 3 Nuevas y Seminuevas Más Interesantes" in txt_top3
            assert "BH iLynx Race Carbon 8.8 XT" in txt_top3 and "BH iLynx Race Carbon LT 7.9" in txt_top3

            enviados_top3 = []
            with patch("main.BaseDatos", return_value=db_bf), \
                 patch("main._recolectar_oportunidades", side_effect=lambda db, forzar_envio=False, telemetria=None: (
                     telemetria.update({"black_friday_pool": [], "black_friday_respaldo_pool": items_top3, "total_procesadas": 10, "conteo_por_portal": {"Mammoth": 1}})
                     if telemetria is not None else None,
                     [],
                 )[1]), \
                 patch("main.exportar_radar_mercado_md"), \
                 patch("main.enviar_informe_respaldo_black_friday", side_effect=lambda items, **kw: enviados_top3.append([x[0].bici_id for x in items]) or True), \
                 patch("main.enviar_heartbeat"), \
                 patch("main.enviar_heartbeat_black_friday") as mock_hb_bf_resp, \
                 patch.object(cfg, "TELEGRAM_BOT_TOKEN_BLACK_FRIDAY", "999999:TEST_BF_TOKEN"):
                ejecutar_busqueda(forzar_envio=False)
                assert enviados_top3 == [["resp-bmc", "resp-lumen", "resp-ilynx"]]
                assert mock_hb_bf_resp.call_args.args[0]["black_friday_respaldo_enviado"] is True
                # Segunda pasada idéntica rota hacia la siguiente en importancia manteniendo las 3
                ejecutar_busqueda(forzar_envio=False)
                assert enviados_top3 == [
                    ["resp-bmc", "resp-lumen", "resp-ilynx"],
                    ["resp-lumen", "resp-ilynx", "resp-bmc"],
                ]
            # Pero si luego baja a <= 3.500 EUR, sí dispara alerta estricta de Black Friday (bici_id real no bloqueado)
            assert db_bf.debe_reenviarse_black_friday(bici_prueba(**{**b_over_1.to_dict(), "precio": 3400.0})) is True
            # Tampoco un respaldo de otro portal dentro de +-25 EUR bloquea una alerta estricta en otro portal
            b_otro_portal = bici_prueba(
                sitio="Buhobike",
                bici_id="bf-otro-portal",
                titulo="BH iLynx Race Carbon LT 7.9",
                precio=3180.0,
            )
            assert db_bf.fue_enviada_black_friday_equivalente(b_otro_portal) is False
    finally:
        try:
            if os.path.exists(ruta_bf):
                os.unlink(ruta_bf)
        except (PermissionError, OSError):
            pass


def test_filtro_estricto_xc_vs_trail():
    """Verifica el bloqueo de Trail/Enduro (>130 mm) en diario y su admisión como respaldo tras XC en Beast."""
    from evaluator import (
        es_full_power_o_pesada,
        evaluar_respaldo_black_friday,
        pasa_prefiltro_respaldo_black_friday,
    )
    from main import _recolectar_oportunidades

    # 1. Modelos Trail / All Mountain / Enduro se rechazan en diario (pasa_filtros_estrictos),
    #    pero en Black Bike Beast sí se admiten como respaldo si tienen > 500 Wh, < 21 kg y <= 3.500/4.000 €.
    trail_titles = [
        "Orbea Rise SL M20 2025",
        "Orbea Rise LT M10 2026",
        "BH iLynx Trail Carbon 8.7 XT",
        "BH iLynx+ Trail Carbon 8.9",
        "Cannondale Moterra SL 2",
        "Ghost Path Riot CF LTD AXS",
        "Mondraker Neat R 2025",
        "Specialized Turbo Levo SL Carbon",
        "Trek Fuel EXe 9.7",
        "Cube AMS Hybrid ONE44 C:68X",
    ]
    for tit in trail_titles:
        b_trail = bici_prueba(
            sitio="Mammoth",
            url="https://www.mammothbikes.com/test-trail",
            titulo=tit,
            precio=2900.0,
            pvp_original=6999.0,
            km=0,
            peso_kg=18.5,
            bateria_wh=540,
            suspension_trasera="si",
            modalidad=None,
            recorrido_mm=None,
        )
        assert pasa_filtros_estrictos(b_trail)[0] is False, f"Trail '{tit}' no debe pasar pasa_filtros_estrictos (diario)"
        assert pasa_prefiltro_black_friday(b_trail)[0] is True, f"Trail ligera >500Wh '{tit}' debe pasar prefiltro BF"
        assert evaluar_oportunidad_black_friday(b_trail)[0] is True, f"Trail ligera >500Wh '{tit}' debe pasar BF"

        b_cat = completar_con_catalogo(bici_prueba(titulo=tit, modalidad=None, recorrido_mm=None), aplicar_heuristica_peso=False)
        assert b_cat.recorrido_mm is not None and b_cat.recorrido_mm >= 140, f"{tit} sin recorrido >=140 en catálogo"

    # 2. Modalidad genérica "Light e-MTB" sin "XC" ni "Downcountry", o recorrido 140 mm, también se rechazan en diario
    b_light_only = bici_prueba(titulo="Modelo Desconocido SL", modalidad="Light e-MTB")
    assert pasa_filtros_estrictos(b_light_only)[0] is False
    b_140 = bici_prueba(titulo="XC Doble 140mm", modalidad="XC", recorrido_mm=140)
    assert pasa_filtros_estrictos(b_140)[0] is False
    assert "excesivo" in pasa_filtros_estrictos(b_140)[1]

    # 3. Modelos XC / Downcountry puros (<=130 mm) incluso alojados en URL '/electricas-trail-dobles/' SÍ pasan
    xc_buho = bici_prueba(
        sitio="Buhobike",
        titulo="BH iLynx Race Carbon 8.6",
        url="https://www.buhobike.com/3230-electricas-trail-dobles/125-bh-ilynx-race-carbon.html",
        modalidad="XC / Downcountry",
        recorrido_mm=120,
        suspension_trasera="si",
    )
    assert pasa_filtros_estrictos(xc_buho)[0] is True

    # 4. Catálogo BMC Fourstroke AMP LT ('amp lt' y 'amplt') + Scott Lumen + _recolectar_oportunidades excluye Trail en diario pero lo capta en Beast
    b_bmc = completar_con_catalogo(Bicicleta(sitio="Bike Ocasión", bici_id="bmc-1", titulo="BMC Fourstroke AMP LT TWO XT", precio=3194.0, url="https://bike-ocasion.com/bmc"), aplicar_heuristica_peso=False)
    assert b_bmc.recorrido_mm == 120 and "XC" in (b_bmc.modalidad or "") and b_bmc.bateria_wh == 360
    b_bmc_sin_esp = completar_con_catalogo(Bicicleta(sitio="Buhobike", bici_id="bmc-2", titulo="BMC FOURSTROKE AMPLT 29 T-M", precio=3799.0, url="https://buhobike.com/bmc", talla="M"), aplicar_heuristica_peso=True)
    assert b_bmc_sin_esp.recorrido_mm == 120 and "XC" in (b_bmc_sin_esp.modalidad or "") and b_bmc_sin_esp.peso_kg == 18.5

    fd_xc, ruta_xc = tempfile.mkstemp(suffix=".db")
    os.close(fd_xc)
    try:
        db_xc = BaseDatos(ruta_xc)
        trail_sneak = bici_prueba(sitio="Mammoth", bici_id="trail-sneak", titulo="Cannondale Moterra SL 2", precio=3000.0, pvp_original=6999.0, km=0, peso_kg=19.8, bateria_wh=600, suspension_trasera="si")
        xc_ok = bici_prueba(sitio="Upway", bici_id="xc-ok", titulo="BH iLynx Race Carbon 8.4", precio=2700.0, km=600, peso_kg=17.5, bateria_wh=540, suspension_trasera="si")
        trail_upway_chollo = bici_prueba(sitio="Upway", bici_id="rk8gq1", titulo="BH iLynx Trail Carbon 8.6", precio=2399.0, pvp_original=6599.0, km=72, peso_kg=18.6, bateria_wh=540, suspension_trasera="si")
        fake_empty = MagicMock(); fake_empty.extraer_bicicletas.return_value = []
        fake_m = MagicMock(); fake_m.extraer_bicicletas.return_value = [trail_sneak]
        fake_u = MagicMock(); fake_u.extraer_bicicletas.return_value = [xc_ok, trail_upway_chollo]
        tel_xc = {}
        with patch.dict("main.SCRAPERS", {"Mammoth": lambda s: fake_m, "Upway": lambda s: fake_u, "Bike Ocasión": lambda s: fake_empty, "Buhobike": lambda s: fake_empty, "Wallapop": lambda s: fake_empty}, clear=True), \
             patch("main.enriquecer_y_valorar_bici", side_effect=lambda b: (b, 9.5 if b.bici_id == "rk8gq1" else 8.8, "OK")):
            ops_xc = _recolectar_oportunidades(db_xc, telemetria=tel_xc)
        # En diario: XC sana ('xc-ok', mod_prio=3) va primero y Trail ligera de ocasión ('rk8gq1', mod_prio=2) entra detrás;
        # la Trail nueva de Mammoth ('trail-sneak') va exclusivamente a black_friday_pool.
        assert [b.bici_id for b, _, _ in ops_xc] == ["xc-ok", "rk8gq1"]
        assert [x[0].bici_id for x in tel_xc["black_friday_pool"]] == ["trail-sneak"]
    finally:
        if os.path.exists(ruta_xc):
            os.unlink(ruta_xc)

    # Componentes OEM por defecto en tiendas oficiales nuevas (km=0) vs segunda mano sin especificar
    b_mammoth_h30 = completar_con_catalogo(
        Bicicleta(
            sitio="Mammoth",
            bici_id="mammoth-583124",
            titulo="Orbea Rise H30 2026",
            precio=3524.25,
            pvp_original=4699.0,
            url="https://www.mammothbikes.com/ebike-orbea-rise-h30-2026/p-583124",
            talla="M",
            km=0,
            garantia_anos=3,
            componentes=None,
        ),
        aplicar_heuristica_peso=False,
    )
    assert b_mammoth_h30.componentes is not None and "Deore" in b_mammoth_h30.componentes
    assert auditar_perito_mecanico(b_mammoth_h30)["nota_final"] >= 6.5


    # 5. Superíndice '²', ruido HTML 'Trail' en Buhobike sobre XC real, y no bloquear clasificación Gemini <21 kg
    b_jam2_sup = bici_prueba(titulo="Focus JAM² 6.8 Talla M", modalidad=None, recorrido_mm=None)
    assert pasa_filtros_estrictos(b_jam2_sup)[0] is False
    b_lumen_buho = completar_con_catalogo(bici_prueba(titulo="SCOTT LUMEN 900", modalidad="Trail", recorrido_mm=None), aplicar_heuristica_peso=False)
    assert b_lumen_buho.recorrido_mm == 130 and "XC" in (b_lumen_buho.modalidad or "")
    b_lumen_mammoth = completar_con_catalogo(bici_prueba(sitio="Mammoth", titulo="Scott Lumen 910", modalidad="XC / Downcountry", recorrido_mm=140, peso_kg=16.5, bateria_wh=360, km=0), aplicar_heuristica_peso=False)
    assert b_lumen_mammoth.recorrido_mm == 130 and "XC" in (b_lumen_mammoth.modalidad or "")
    assert _extraer_range_extender("Batería: TQ Interna 360Wh + Extensor de Rango 160Wh.") == 160
    b_no_cat_ligera = completar_con_catalogo(Bicicleta(sitio="Upway", bici_id="nc-1", titulo="Ghost Lector Hybrid XC", precio=2800.0, url="https://upway.es/lector", talla="M", peso_kg=16.5), aplicar_heuristica_peso=True)
    assert b_no_cat_ligera.modalidad is None, "No debe pre-etiquetar como 'Light e-MTB / Trail' antes de Gemini"

    # 6. Corrección KTM Macina Scarp SX (400 Wh / 140 mm Trail -> rechazada) vs Wilier Urta Hybrid XC y Unicornio XC <3500 €
    b_scarp_real = completar_con_catalogo(Bicicleta(sitio="Bike Ocasión", bici_id="scarp-1", titulo="KTM Macina Scarp SX", precio=2800.0, url="https://bike-ocasion.com/scarp", talla="M"), aplicar_heuristica_peso=False)
    assert b_scarp_real.bateria_wh == 400 and b_scarp_real.recorrido_mm == 140
    assert pasa_filtros_estrictos(b_scarp_real)[0] is False

    # Autonomía "da para 65/70km" no debe confundirse con odómetro, sin romper frases vecinas ni confundir "recorrido 120 mm"
    assert _extraer_km("Con extender da para 65/70km a maxima potencia y unos 120/130 en eco.") is None
    assert _extraer_km("Horquilla con recorrido 120 mm y amortiguador Fox") is None
    assert _extraer_km("Tiene 1.800 km. Batería da para 70 km en modo eco.") == 1800

    # Unicornio XC Diario <= 3.500 € (BH iLynx Race Pro 7.9, 720 Wh, 400 km, 3.400 €) pasa prefiltro, evaluar() y _recolectar_oportunidades post-enriquecimiento
    from evaluator import es_xc_ampliable_en_presupuesto
    from main import _recolectar_oportunidades
    b_unicornio = bici_prueba(titulo="BH iLynx Race Carbon Pro 7.9", precio=3400.0, km=400, peso_kg=17.4, bateria_wh=720, modalidad="XC / Downcountry", recorrido_mm=120, suspension_trasera="si")
    assert pasa_filtros_estrictos(b_unicornio)[0] is True
    assert evaluar(b_unicornio)[1] >= 7.0
    b_normal_3400 = bici_prueba(titulo="BH iLynx Race Carbon 8.4", precio=3400.0, km=1500, peso_kg=17.4, bateria_wh=540, suspension_trasera="si")
    assert pasa_filtros_estrictos(b_normal_3400)[0] is False

    # Post-enriquecimiento en _recolectar_oportunidades rescata unicornio 3.400 € cuyos 720 Wh/400 km vienen solo del detalle
    b_u_card = Bicicleta(sitio="Wallapop", bici_id="u-card-3400", titulo="BH i-Lynx Race Carbon Pro 7.9", precio=3400.0, url="https://es.wallapop.com/item/u3400", talla="M", suspension_trasera="si")
    b_u_rich = bici_prueba(**{**b_u_card.to_dict(), "bateria_wh": 720, "km": 400, "peso_kg": 17.4, "modalidad": "XC / Downcountry", "recorrido_mm": 120})
    fd_u, ruta_u = tempfile.mkstemp(suffix=".db")
    os.close(fd_u)
    try:
        db_u = BaseDatos(ruta=ruta_u)
        fake_w_u = MagicMock(); fake_w_u.extraer_bicicletas.return_value = [b_u_card]
        fake_e_u = MagicMock(); fake_e_u.extraer_bicicletas.return_value = []
        with patch.dict("main.SCRAPERS", {"Wallapop": lambda s: fake_w_u, "Bike Ocasión": lambda s: fake_e_u, "Buhobike": lambda s: fake_e_u, "Upway": lambda s: fake_e_u, "Mammoth": lambda s: fake_e_u}, clear=True), \
             patch("main.enriquecer_y_valorar_bici", return_value=(b_u_rich, 8.2, "OK")):
            ops_u = _recolectar_oportunidades(db_u)
        assert [b.bici_id for b, _, _ in ops_u] == ["u-card-3400"]
    finally:
        if os.path.exists(ruta_u):
            os.unlink(ruta_u)

    # Wilier Urta Hybrid NUEVA (sin estrenar + autonomía 100 km -> km=0; partes sin estrenar != km=0; Haibike Lyke bloqueada; frontera 3050 vs 3051€)
    from scrapers.wallapop import WallapopScraper
    sc_w = WallapopScraper(cfg.SITIOS[4])
    item_urta = {
        "id": "1323820177",
        "category_id": 17000,
        "title": "Wilier Urta Hybrid GX AXS NUEVA",
        "description": "Bicicleta eléctrica de montaña ligera (16,4 kg) SIN ESTRENAR. Autonomia 100 km - Horquilla RockShox SID - SRAM GX AXS - Motor Fazua 60 Nm - Bateria 420Wh Talla M PVP EN 2025 7900 EUROS",
        "price": {"amount": 2850.0},
        "reserved": {"flag": False},
        "location": {"latitude": 40.4168, "longitude": -3.7038, "city": "Madrid"},
        "web_slug": "wilier-urta-hybrid-gx-axs-nueva-1323820177",
    }
    b_urta = sc_w._parsear_item(item_urta, permitir_nacional=True)
    assert b_urta is not None and b_urta.km == 0 and b_urta.pvp_original == 7900.0 and b_urta.bateria_wh == 420 and b_urta.peso_kg == 16.4
    b_urta = completar_con_catalogo(b_urta, aplicar_heuristica_peso=False)
    # Con 420 Wh sin extensor incluido, se rechaza por exigir estrictamente > 500 Wh
    assert evaluar_oportunidad_black_friday(b_urta)[0] is False
    assert evaluar_respaldo_black_friday(b_urta, requerir_descuento_pvp=False)[0] is False
    # Si incluye Range Extender (+210 Wh -> 630 Wh > 500 Wh), sí califica
    b_urta_ext = bici_prueba(**{**b_urta.to_dict(), "bateria_wh": 630, "range_extender_wh": 210})
    ok_u, nota_u, dto_u, _, _ = evaluar_oportunidad_black_friday(b_urta_ext)
    assert ok_u is True and dto_u > 60.0 and nota_u >= 7.5

    assert es_xc_ampliable_en_presupuesto(bici_prueba(titulo="Wilier Urta Hybrid", precio=3050.0, bateria_wh=430, peso_kg=16.4, motor="Fazua Ride 60"), 3500) is True
    assert es_xc_ampliable_en_presupuesto(bici_prueba(titulo="Wilier Urta Hybrid", precio=3051.0, bateria_wh=430, peso_kg=16.4, motor="Fazua Ride 60"), 3500) is False
    assert es_xc_ampliable_en_presupuesto(Bicicleta(sitio="Wallapop", bici_id="lyke1", titulo="Haibike Lyke CF 11", precio=2800.0, url="https://es.wallapop.com/item/lyke", talla="M", peso_kg=18.0, bateria_wh=430, motor="Fazua Ride 60", suspension_trasera="si"), 3500) is False

    # Evitar falsos km=0 por 'horquilla sin estrenar' o 'bicicleta nueva ... 1500kms'
    item_horq_nueva = {**item_urta, "id": "h-nueva", "description": "Vendo bici perfecta, horquilla sin estrenar. Talla M."}
    assert sc_w._parsear_item(item_horq_nueva, permitir_nacional=True).km is None
    item_1500kms = {**item_urta, "id": "kms-1500", "description": "Bicicleta nueva costó 7900€, tiene 1500kms reales. Talla M."}
    assert sc_w._parsear_item(item_1500kms, permitir_nacional=True).km == 1500

    # Límite estricto 50 km alrededor de Fuenlabrada por defecto (rechaza Barcelona/Murcia/Sevilla)
    item_barcelona = {
        **item_urta,
        "id": "u-bcn-500km",
        "title": "Focus Vam 8.7 SL Carbon",
        "location": {"latitude": 41.7282, "longitude": 1.8240, "city": "Manresa"},
    }
    assert sc_w._parsear_item(item_barcelona, permitir_nacional=True) is None
    resp_bcn = {"data": {"section": {"payload": {"items": [item_barcelona]}}}, "meta": {"next_page": None}}
    with patch.object(sc_w, "_obtener_pagina_api", return_value=resp_bcn):
        assert sc_w._buscar_unicornios_nacionales(set(), []) == []

    # Deduplicación nacional (cuando WALLAPOP_PERMITIR_NACIONAL=True) respeta Talla M frente a Talla L más cercana, no agota item_id entre queries y evita falsos 'vam' ('llevamos')
    item_l_cerca = {**item_urta, "id": "u-l-cerca", "title": "BH i-Lynx Race Carbon Pro 7.9 Talla L", "description": "Doble 720Wh 400km", "price": {"amount": 3400.0}, "location": {"latitude": 40.30, "longitude": -3.73, "city": "Getafe"}}
    item_m_lejos = {**item_l_cerca, "id": "u-m-murcia", "title": "BH i-Lynx Race Carbon Pro 7.9 Talla M"}
    item_m_murcia = {**item_m_lejos, "location": {"latitude": 37.55, "longitude": -1.82, "city": "Puerto Lumbreras"}}
    item_m_sev = {**item_m_lejos, "id": "u-m-sev", "location": {"latitude": 37.38, "longitude": -5.98, "city": "Sevilla"}}
    item_falso_vam = {**item_urta, "id": "u-vam", "title": "Focus Jam 6.8 Trail", "description": "Llevamos años con doble suspensión"}
    item_falso_race = {**item_urta, "id": "u-racef", "title": "BH iLynx Trail Carbon", "description": "Ruedas Race Face doble"}
    resp_nac = {"data": {"section": {"payload": {"items": [item_l_cerca, item_m_sev, item_m_murcia, item_falso_vam, item_falso_race]}}}, "meta": {"next_page": None}}
    with patch.object(sc_w, "_obtener_pagina_api", return_value=resp_nac), \
         patch.object(cfg, "WALLAPOP_UNICORN_QUERIES", ["Wilier Urta Hybrid", "BH iLynx Race", "Focus VAM2"]), \
         patch.object(cfg, "WALLAPOP_PERMITIR_NACIONAL", True, create=True):
        b_nac = sc_w._buscar_unicornios_nacionales(set(), [])
    ids_nac = [b.bici_id for b in b_nac]
    assert "wallapop-u-m-murcia" in ids_nac and "wallapop-u-m-sev" not in ids_nac and "wallapop-u-l-cerca" in ids_nac
    assert "wallapop-u-vam" not in ids_nac and "wallapop-u-racef" not in ids_nac


def test_black_friday_siempre_top3_omitiendo_ya_mostradas():
    """
    Verifica que el canal Black Friday (nuevas/seminuevas) intente entregar siempre
    hasta 3 resultados combinando estrictas + respaldo + suplemento sin PVP,
    omitiendo las ya mostradas previamente.
    """
    from evaluator import (
        es_full_power_o_pesada,
        evaluar_respaldo_black_friday,
        pasa_prefiltro_respaldo_black_friday,
    )
    from main import _recolectar_oportunidades, _despachar_alertas_black_friday

    b_no_pvp = bici_prueba(
        sitio="Wallapop",
        bici_id="sup-ilynx-70",
        titulo="BH Ilynx race carbono 70 km",
        precio=2000.0,
        pvp_original=None,
        km=70,
        peso_kg=16.8,
        bateria_wh=720,
        modalidad="XC / Downcountry",
        recorrido_mm=120,
        suspension_trasera="si",
        url="https://es.wallapop.com/item/sup-ilynx-70",
    )
    assert evaluar_respaldo_black_friday(b_no_pvp, nota_perito=8.0)[0] is False
    ok_sup, dto_sup, nota_sup, mot_sup, _ = evaluar_respaldo_black_friday(
        b_no_pvp, nota_perito=8.0, requerir_descuento_pvp=False
    )
    assert ok_sup is True and dto_sup is None and nota_sup == 8.0 and "sin PVP" in mot_sup

    b_strict_shown = bici_prueba(
        sitio="Wallapop",
        bici_id="bf-strict-shown",
        titulo="Wilier Urta Hybrid GX AXS NUEVA",
        precio=2850.0,
        pvp_original=7900.0,
        km=0,
        peso_kg=16.4,
        bateria_wh=630,
        motor="Fazua Ride 60",
        modalidad="XC / Downcountry",
        recorrido_mm=120,
        suspension_trasera="si",
        url="https://es.wallapop.com/item/bf-strict-shown",
    )
    b_resp_shown = bici_prueba(
        sitio="Mammoth",
        bici_id="resp-shown",
        titulo="BMC Fourstroke AMP LT TWO XT",
        precio=3894.0,
        pvp_original=6500.0,
        km=0,
        peso_kg=17.5,
        bateria_wh=520,
        modalidad="XC / Downcountry",
        recorrido_mm=120,
        suspension_trasera="si",
        url="https://www.mammothbikes.com/resp-shown",
    )
    b_resp_new = bici_prueba(
        sitio="Buhobike",
        bici_id="resp-lumen-new",
        titulo="Scott Lumen eRide 920 XX1 AXS",
        precio=3899.0,
        pvp_original=7000.0,
        km=0,
        peso_kg=16.5,
        bateria_wh=520,
        modalidad="XC / Downcountry",
        recorrido_mm=130,
        suspension_trasera="si",
        url="https://www.buhobike.com/electricas-trail-dobles/resp-lumen-new",
    )
    b_sup_2 = bici_prueba(
        sitio="Wallapop",
        bici_id="sup-ilynx-1411",
        titulo="BH iLynx Race Carbon Pro 7.9 Talla M",
        precio=3400.0,
        pvp_original=None,
        km=400,
        peso_kg=17.4,
        bateria_wh=720,
        modalidad="XC / Downcountry",
        recorrido_mm=120,
        suspension_trasera="si",
        url="https://es.wallapop.com/item/sup-ilynx-400",
    )
    b_strict_new = bici_prueba(
        sitio="Buhobike",
        bici_id="bf-strict-new",
        titulo="BH iLynx Race Carbon 8.6 NUEVA",
        precio=3200.0,
        pvp_original=6200.0,
        km=0,
        peso_kg=17.2,
        bateria_wh=540,
        modalidad="XC / Downcountry",
        recorrido_mm=120,
        suspension_trasera="si",
        url="https://buhobike.com/bf-strict-new",
    )

    fd, ruta_tmp = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        db_t = BaseDatos(ruta=ruta_tmp)
        db_t.registrar_black_friday(b_strict_shown, 9.1, 63.9)
        from dataclasses import replace as dc_replace
        db_t.registrar_black_friday(dc_replace(b_resp_shown, bici_id="respaldo:resp-shown"), 4.0, 50.9)

        # Caso 1: 1 estricta ya mostrada + 1 respaldo ya mostrado -> omite ambas y manda Top 3 nuevas/seminuevas
        enviados_strict = []
        enviados_top = []
        bf_pool = [(b_strict_shown, 9.1, 63.9, "A ESTRENAR (0 km)", "OK")]
        bf_resp = [
            (b_resp_shown, 50.9, 4.0, "1544 km"),
            (b_resp_new, 45.0, 4.0, "948 km"),
        ]
        bf_sup = [
            (b_no_pvp, None, 8.0, "70 km | sin PVP"),
            (b_sup_2, None, 7.0, "1411 km | sin PVP"),
        ]
        with patch("main.enviar_black_friday", side_effect=lambda *a, **kw: enviados_strict.append((kw.get("bici") or a[0]).bici_id) or True), \
             patch("main.enviar_informe_respaldo_black_friday", side_effect=lambda items, **kw: enviados_top.append([x[0].bici_id for x in items]) or True), \
             patch.object(cfg, "BH_EN_SEGUNDO_PLANO", False), \
             patch.object(cfg, "TELEGRAM_BOT_TOKEN_BLACK_FRIDAY", "999999:TEST_BF_TOKEN"):
            estado_1 = {}
            total_1 = _despachar_alertas_black_friday(
                db_t,
                bf_pool,
                forzar_envio=False,
                bf_respaldo_pool=bf_resp,
                bf_suplemento_pool=bf_sup,
                estado_extra=estado_1,
            )
        assert total_1 == 3
        assert enviados_strict == []
        # <= 3.500 € (sup-ilynx-70, sup-ilynx-1411) tienen prioridad sobre 3.501-4.000 € (resp-lumen-new 3.899 €)
        assert enviados_top == [["sup-ilynx-70", "sup-ilynx-1411", "resp-lumen-new"]]
        assert estado_1["estrictas_enviadas"] == 0 and estado_1["respaldo_enviado"] is True

        # Caso 2: 1 estricta NUEVA -> envía 1 estricta + completa los 2 huecos restantes (3 - 1 = 2)
        b_sup_3 = bici_prueba(**{**b_sup_2.to_dict(), "bici_id": "sup-pro-79", "titulo": "BH iLynx Race Pro 7.9", "precio": 3400.0, "km": 400})
        b_resp_new_2 = bici_prueba(**{**b_resp_new.to_dict(), "bici_id": "resp-lumen-2", "titulo": "Scott Lumen eRide 910", "precio": 3990.0})
        enviados_strict_2 = []
        enviados_top_2 = []
        with patch("main.enviar_black_friday", side_effect=lambda *a, **kw: enviados_strict_2.append((kw.get("bici") or a[0]).bici_id) or True), \
             patch("main.enviar_informe_respaldo_black_friday", side_effect=lambda items, **kw: enviados_top_2.append([x[0].bici_id for x in items]) or True), \
             patch.object(cfg, "BH_EN_SEGUNDO_PLANO", False), \
             patch.object(cfg, "TELEGRAM_BOT_TOKEN_BLACK_FRIDAY", "999999:TEST_BF_TOKEN"):
            estado_2 = {}
            total_2 = _despachar_alertas_black_friday(
                db_t,
                [(b_strict_new, 8.8, 48.4, "NUEVA (0 km)", "OK")],
                forzar_envio=False,
                bf_respaldo_pool=[(b_resp_new_2, 42.0, 4.0, "948 km")],
                bf_suplemento_pool=[(b_sup_3, None, 6.0, "400 km | sin PVP")],
                estado_extra=estado_2,
            )
        assert total_2 == 3
        assert enviados_strict_2 == ["bf-strict-new"]
        assert enviados_top_2 == [["sup-pro-79", "resp-lumen-2"]]
        assert estado_2["estrictas_enviadas"] == 1 and estado_2["respaldo_enviado"] is True

        # Caso 3: _recolectar_oportunidades puebla black_friday_suplemento_pool sin contaminar black_friday_respaldo_pool
        #         ni aceptar tiendas/anuncios de ocasión
        fake_empty = MagicMock(); fake_empty.extraer_bicicletas.return_value = []
        b_oc_bo = bici_prueba(sitio="Bike Ocasión", bici_id="oc-bo-3", titulo="Scott Lumen 920", precio=3400.0, pvp_original=7000.0, km=200, peso_kg=16.5, bateria_wh=520, modalidad="XC / Downcountry", recorrido_mm=120, suspension_trasera="si")
        b_oc_w = bici_prueba(sitio="Wallapop", bici_id="oc-w-medio", titulo="BH iLynx Race", precio=2000.0, km=None, peso_kg=16.8, bateria_wh=720, modalidad="XC / Downcountry", recorrido_mm=120, suspension_trasera="si", es_ocasion=True)
        fake_w = MagicMock(); fake_w.extraer_bicicletas.return_value = [b_no_pvp, b_oc_w]
        fake_bo = MagicMock(); fake_bo.extraer_bicicletas.return_value = [b_oc_bo]
        tel_sup = {}
        with patch.dict("main.SCRAPERS", {"Wallapop": lambda s: fake_w, "Bike Ocasión": lambda s: fake_bo, "Buhobike": lambda s: fake_empty, "Upway": lambda s: fake_empty, "Mammoth": lambda s: fake_empty}, clear=True), \
             patch("main.enriquecer_y_valorar_bici", side_effect=lambda b: (b, 8.0, "OK")):
            _recolectar_oportunidades(db_t, telemetria=tel_sup)
        assert tel_sup["black_friday_respaldo_pool"] == []
        assert [x[0].bici_id for x in tel_sup["black_friday_suplemento_pool"]] == ["sup-ilynx-70"]

        # Caso 4: Wallapop 'oferta ultima unidad bicicleta nueva' -> km=0, es_ocasion=False (con extender > 500 Wh); 'medio uso' -> es_ocasion=True
        from scrapers.wallapop import WallapopScraper
        sc_w = WallapopScraper(cfg.SITIOS[4])
        item_base = {
            "id": "focus-nueva-outlet",
            "category_id": 17000,
            "title": "Oferta ultima unidad Focus Vam 8.7 SL Carbon",
            "description": "oferta ultima unidad bicicleta nueva Focus vam2 8.7 sl carbon 29 talla M nueva horquilla 130mm motor fazua con bateria fazua 430wh + range extender 210wh",
            "price": {"amount": 2799.0},
            "reserved": {"flag": False},
            "location": {"latitude": 40.4168, "longitude": -3.7038, "city": "Manresa"},
            "web_slug": "focus-vam-8-7-nueva",
        }
        b_focus_nueva = sc_w._parsear_item(item_base, permitir_nacional=True)
        assert b_focus_nueva is not None and b_focus_nueva.km == 0 and b_focus_nueva.es_ocasion is False and b_focus_nueva.bateria_wh == 640
        b_focus_nueva = completar_con_catalogo(b_focus_nueva, aplicar_heuristica_peso=False)
        assert evaluar_respaldo_black_friday(b_focus_nueva, nota_perito=4.0, requerir_descuento_pvp=False)[0] is True

        item_medio_uso = {
            **item_base,
            "id": "bh-medio-uso",
            "title": "BH Ilynx race carbono.2 año de garant de motor",
            "description": "Talla M doble suspension. Con extender da para 65/70km a maxima potencia. Neumaticos a medio uso",
            "price": {"amount": 2000.0},
        }
        b_medio_uso = sc_w._parsear_item(item_medio_uso, permitir_nacional=True)
        assert b_medio_uso is not None and b_medio_uso.km is None and b_medio_uso.es_ocasion is True
        assert evaluar_respaldo_black_friday(b_medio_uso, nota_perito=8.0, requerir_descuento_pvp=False)[0] is False

        # Caso 5: Caché IA con km=70 obsoleto no debe reinyectar km=70 cuando bici.km es None
        from gemini_classifier import enriquecer_y_valorar_bici
        b_sin_km = bici_prueba(sitio="Wallapop", bici_id="stale-km-1", titulo="BH iLynx Race Carbon", precio=2000.0, km=None, peso_kg=16.8, bateria_wh=720, suspension_trasera="si")
        stale_cache = {
            "perito_v6_xc:Wallapop:stale-km-1:2000": {
                "talla": "M", "modalidad": "XC / Downcountry", "peso_kg": 16.8, "bateria_wh": 720,
                "km": 70, "recorrido_mm": 120, "suspension_trasera": "si", "desglose": "OK",
            }
        }
        with patch("gemini_classifier.enriquecer_bici", side_effect=lambda b, **kw: b), \
             patch("gemini_classifier.completar_desde_duckduckgo", side_effect=lambda b: b), \
             patch("gemini_classifier._cargar_cache_ia", return_value=stale_cache), \
             patch("gemini_classifier._guardar_entrada_cache_ia"), \
             patch("gemini_classifier._llamar_gemini_api", return_value=None):
            b_res_cache, _, _ = enriquecer_y_valorar_bici(b_sin_km)
        assert b_res_cache.km is None

        # Caso 6: Si el pool tiene <= 3 (o 1 única estricta ya avisada), nunca devuelve 0 y rota al repetirse la búsqueda
        env_s6, env_top6 = [], []
        est_6a = {}
        with patch("main.enviar_black_friday", side_effect=lambda *a, **kw: env_s6.append((kw.get("bici") or a[0]).bici_id) or True), \
             patch("main.enviar_informe_respaldo_black_friday", side_effect=lambda items, **kw: env_top6.append(([x[0].bici_id for x in items], kw.get("silencioso"))) or True), \
             patch.object(cfg, "TELEGRAM_BOT_TOKEN_BLACK_FRIDAY", "999999:TEST_BF_TOKEN"):
            total_6a = _despachar_alertas_black_friday(
                db_t,
                [(b_strict_shown, 9.1, 63.9, "A ESTRENAR (0 km)", "OK")],
                forzar_envio=False,
                bf_respaldo_pool=[],
                bf_suplemento_pool=[],
                estado_beast_previo=None,
                estado_extra=est_6a,
            )
            assert total_6a == 1 and env_s6 == [] and env_top6 == [(["bf-strict-shown"], False)]

            # Pool de 4 unidades idéntico entre 2 pasadas: rota al #4 primero + #1/#2 para dar las 3
            est_6b = {}
            b_4_items = [
                (b_resp_new, 45.0, 4.0, "0 km"),
                (b_sup_2, None, 7.0, "400 km"),
                (b_sup_3, None, 6.0, "400 km"),
                (b_no_pvp, None, 8.0, "70 km"),
            ]
            # Usar una DB fresca para la simulación de 2 pasadas sobre 4 unidades
            fd6, ruta6 = tempfile.mkstemp(suffix=".db")
            os.close(fd6)
            try:
                db6 = BaseDatos(ruta=ruta6)
                env_top6b = []
                with patch("main.enviar_informe_respaldo_black_friday", side_effect=lambda items, **kw: env_top6b.append(([x[0].bici_id for x in items], kw.get("silencioso"))) or True), \
                     patch.object(cfg, "BH_EN_SEGUNDO_PLANO", False):
                    _despachar_alertas_black_friday(
                        db6, [], forzar_envio=False, bf_respaldo_pool=b_4_items, bf_suplemento_pool=[],
                        estado_beast_previo=None, estado_extra=est_6b,
                    )
                    _despachar_alertas_black_friday(
                        db6, [], forzar_envio=False, bf_respaldo_pool=b_4_items, bf_suplemento_pool=[],
                        estado_beast_previo=est_6b["beast_estado"], estado_extra=est_6b,
                    )
                assert env_top6b[0] == (["sup-ilynx-1411", "sup-pro-79", "sup-ilynx-70"], False)
                assert env_top6b[1] == (["resp-lumen-new", "sup-ilynx-1411", "sup-pro-79"], True)

                # Pool de 5 unidades con prev_offset=2 y enviados=[2, 0, 1] nunca repite [0, 1, 2]: prioriza [3, 4]
                b_sup_5 = bici_prueba(**{**b_resp_new.to_dict(), "bici_id": "resp-5", "titulo": "BH iLynx Race 9.0", "precio": 3950.0})
                b_5_items = [
                    (b_sup_2, None, 7.0, "400 km"),
                    (b_sup_3, None, 6.0, "400 km"),
                    (b_no_pvp, None, 8.0, "70 km"),
                    (b_resp_new, 45.0, 4.0, "0 km"),
                    (b_sup_5, 40.0, 4.0, "0 km"),
                ]
                env_top5 = []
                est_5 = {}
                prev_5 = {
                    "pool_ids": ["sup-ilynx-1411", "sup-pro-79", "sup-ilynx-70", "resp-lumen-new", "resp-5"],
                    "offset": 2,
                    "enviados_ids": ["sup-ilynx-70", "sup-ilynx-1411", "sup-pro-79"],
                }
                with patch("main.enviar_informe_respaldo_black_friday", side_effect=lambda items, **kw: env_top5.append([x[0].bici_id for x in items]) or True), \
                     patch.object(cfg, "BH_EN_SEGUNDO_PLANO", False):
                    _despachar_alertas_black_friday(
                        db6, [], forzar_envio=False, bf_respaldo_pool=b_5_items, bf_suplemento_pool=[],
                        estado_beast_previo=prev_5, estado_extra=est_5, omitir_enviadas=True,
                    )
                assert env_top5[0][:2] == ["resp-lumen-new", "resp-5"]
            finally:
                if os.path.exists(ruta6):
                    os.unlink(ruta6)

        # Caso 7: Bloqueo estricto Full Power (Berria Mako Hybrid Polini/Bafang, Orbea Rise LT H20 Alu 630Wh, BH iLynx 9.8),
        #         dedup clon +130€ mismo km y seleccionar_siguientes_sin_repetir solo con Light e-MTB < 21 kg
        from main import deduplicar_inter_portal, seleccionar_siguientes_sin_repetir
        b_mako = completar_con_catalogo(
            Bicicleta(sitio="Wallapop", bici_id="w-mako", titulo="Berria Mako Hybrid 6 A ESTRENAR", precio=2999.0, pvp_original=4599.0, url="https://es.wallapop.com/item/mako", talla="M", km=0, suspension_trasera="si"),
            aplicar_heuristica_peso=False,
        )
        assert b_mako.peso_kg >= 22.0
        assert pasa_filtros_estrictos(b_mako, permitir_trail_respaldo=True)[0] is False
        assert evaluar_respaldo_black_friday(b_mako, requerir_descuento_pvp=False)[0] is False

        b_rise_lt_alu = completar_con_catalogo(
            Bicicleta(sitio="Mammoth", bici_id="m-lt-h20", titulo="Orbea Rise LT H20 2026", precio=3974.25, pvp_original=5299.0, url="https://www.mammothbikes.com/lt-h20", talla="M", km=0, suspension_trasera="si"),
            aplicar_heuristica_peso=False,
        )
        assert b_rise_lt_alu.peso_kg >= 21.5 and b_rise_lt_alu.cuadro_material == "Aluminio"
        assert evaluar_respaldo_black_friday(b_rise_lt_alu, requerir_descuento_pvp=False)[0] is False

        b_bo_orig = bici_prueba(sitio="Bike Ocasión", bici_id="bo-453011", titulo="BH iLynx Race Carbon 8.6", precio=2999.0, km=2554)
        b_wp_clon = bici_prueba(sitio="Wallapop", bici_id="wp-clon-130", titulo="Promo · Bicicleta BH iLynx Race Carbon 8.6 t.M Reacondicionada", precio=3129.0, km=2554)
        dedup_130 = deduplicar_inter_portal([b_bo_orig, b_wp_clon])
        assert [b.bici_id for b in dedup_130] == ["bo-453011"]
        b_light_nueva = bici_prueba(sitio="Wallapop", bici_id="w-rise-m20", titulo="Orbea Rise M20 Carbono", precio=2599.0, peso_kg=18.3, bateria_wh=540, km=900, modalidad="Trail")
        b_pesada = bici_prueba(sitio="Bike Ocasión", bici_id="heavy-1", titulo="Giant Trance E+3 Pro", precio=2999.0, peso_kg=23.5, km=0)
        ops_sig = [
            (b_bo_orig, 7.5, "Ya vista hoy"),
            (b_light_nueva, 7.0, "Light e-MTB nueva"),
            (b_mako, 7.0, "Full Power bloqueada"),
            (b_pesada, 3.5, "Pesada >= 21 kg"),
        ]
        sel_sig = seleccionar_siguientes_sin_repetir(ops_sig, ids_omitir_todos={"bo-453011"}, ids_omitir_hoy={"bo-453011"}, limite=3)
        assert [x["item"][0].bici_id for x in sel_sig] == ["w-mako" if False else "w-rise-m20"]

        # Caso 8: Dedup colores distintos mismo modelo Mammoth en Beast (gana el más barato),
        #         Cannondale Moterra Neo SL 2 ligera, Amflow TL bloqueada (22.6kg) vs PL,
        #         decimal en _extraer_km ('2.293,8 km' -> 2294) y extender en viñeta '- Range Extender'
        from scrapers.enriquecedor_web import _extraer_km, _extraer_range_extender
        assert _extraer_km("• Sólo 2.293,8 km. Salud de batería: 100 %.") == 2294
        assert _extraer_range_extender("E-Bike Orbea Rise M15\n- Range Extender\n- Cuadro de carbono.") == 252
        assert _extraer_range_extender("Orbea Rise\n- Compatible con Range Extender\n- Cuadro de carbono.") is None

        b_neo_sl = completar_con_catalogo(
            Bicicleta(sitio="Bike Ocasión", bici_id="bo-neo-sl", titulo="Cannondale Moterra Neo SL 2", precio=3431.0, url="https://bike-ocasion.com/neo-sl", talla="M", km=2032, suspension_trasera="si"),
            aplicar_heuristica_peso=False,
        )
        assert b_neo_sl.peso_kg == 19.8 and b_neo_sl.bateria_wh == 601
        assert es_full_power_o_pesada(b_neo_sl)[0] is False

        b_amflow_tl = completar_con_catalogo(
            Bicicleta(sitio="Buhobike", bici_id="buho-tl", titulo="AM FLOW TL CARBON 2027 BICICLETA ELÉCTRICA", precio=3499.0, url="https://buhobike.com/tl", talla="M", km=0, suspension_trasera="si"),
            aplicar_heuristica_peso=False,
        )
        assert b_amflow_tl.peso_kg >= 22.0 and es_full_power_o_pesada(b_amflow_tl)[0] is True
        assert pasa_prefiltro_respaldo_black_friday(b_amflow_tl)[0] is False

        b_h30_caro = bici_prueba(sitio="Mammoth", bici_id="mammoth-583125", titulo="Orbea Rise H30 2026", precio=3524.25, pvp_original=4699.0, km=0, peso_kg=20.5, bateria_wh=540, suspension_trasera="si")
        b_h30_barato = bici_prueba(sitio="Mammoth", bici_id="mammoth-583124", titulo="Orbea Rise H30 2026", precio=3495.73, pvp_original=4699.0, km=0, peso_kg=20.5, bateria_wh=540, suspension_trasera="si")
        b_trail_pin = bici_prueba(sitio="Wallapop", bici_id="w-pinto", titulo="BH iLYNX TRAIL CARBON 8.6 talla M", precio=3750.0, pvp_original=None, km=120, peso_kg=18.6, bateria_wh=540, suspension_trasera="si")
        fd8, ruta8 = tempfile.mkstemp(suffix=".db")
        os.close(fd8)
        try:
            db8 = BaseDatos(ruta=ruta8)
            env_top8 = []
            with patch.object(cfg, "TELEGRAM_BOT_TOKEN_BLACK_FRIDAY", "999999:TEST_BF_TOKEN"), \
                 patch("main.enviar_informe_respaldo_black_friday", side_effect=lambda items, **kw: env_top8.append(([x[0].bici_id for x in items], [x[0].precio for x in items])) or True):
                _despachar_alertas_black_friday(
                    db8, [], forzar_envio=False,
                    bf_respaldo_pool=[(b_h30_caro, 25.0, 6.5, "resp"), (b_h30_barato, 25.6, 6.5, "resp")],
                    bf_suplemento_pool=[(b_trail_pin, None, 4.5, "120 km")],
                )
            assert env_top8[0] == (["mammoth-583124", "w-pinto"], [3495.73, 3750.0])
        finally:
            if os.path.exists(ruta8):
                os.unlink(ruta8)

        # Rechazo de pesadas >=21kg fuera de respaldo_pool en _recolectar_oportunidades
        fd9, ruta9 = tempfile.mkstemp(suffix=".db")
        os.close(fd9)
        try:
            db9 = BaseDatos(ruta=ruta9)
            b_heavy_daily = Bicicleta(sitio="Wallapop", bici_id="w-heavy-99", titulo="Conor WRC Carbono", precio=2100.0, url="https://es.wallapop.com/item/heavy99", talla="M", peso_kg=23.5, bateria_wh=504, suspension_trasera="si")
            fake_w9 = MagicMock(); fake_w9.extraer_bicicletas.return_value = [b_heavy_daily]
            fake_e9 = MagicMock(); fake_e9.extraer_bicicletas.return_value = []
            with patch.dict("main.SCRAPERS", {"Wallapop": lambda s: fake_w9, "Bike Ocasión": lambda s: fake_e9, "Buhobike": lambda s: fake_e9, "Upway": lambda s: fake_e9, "Mammoth": lambda s: fake_e9}, clear=True), \
                 patch("main.enriquecer_y_valorar_bici", return_value=(b_heavy_daily, 0.5, "Pesada")):
                ops9 = _recolectar_oportunidades(db9)
            assert ops9 == []
        finally:
            if os.path.exists(ruta9):
                os.unlink(ruta9)
    finally:
        if os.path.exists(ruta_tmp):
            os.unlink(ruta_tmp)


def test_t1_centralizacion_tienda_nueva_stock_talla_y_frenos():
    """T1: Centralización es_tienda_nueva, stock real talla M/MD, rotor 180 mm y Full Power nuevas."""
    from bs4 import BeautifulSoup
    from evaluator import (
        clasificar_estado_nueva_exposicion,
        es_full_power_o_pesada,
    )
    from main import _encontrar_equivalente_idx
    from scrapers.enriquecedor_web import (
        _extraer_tallas_disponibles_ficha,
        _aplicar_detalle,
    )

    # 1. Centralización de tiendas nuevas oficiales (preserve indices 0..4!)
    assert len(cfg.SITIOS) >= 5
    assert cfg.SITIOS[0].nombre == "Bike Ocasión" and getattr(cfg.SITIOS[0], "es_tienda_nueva", False) is False
    assert cfg.SITIOS[1].nombre == "Buhobike" and getattr(cfg.SITIOS[1], "es_tienda_nueva", False) is True
    assert cfg.SITIOS[3].nombre == "Mammoth" and getattr(cfg.SITIOS[3], "es_tienda_nueva", False) is True
    assert cfg.SITIOS[4].nombre == "Wallapop" and getattr(cfg.SITIOS[4], "es_tienda_nueva", False) is False

    sitio_nuevo_fake = cfg.SitioObjetivo(
        nombre="TiendaNuevaDemo",
        base_url="https://www.tiendanuevademo.es",
        seccion_emtb="https://www.tiendanuevademo.es/dobles",
        garantia_anos=3,
        es_tienda_nueva=True,
    )
    with patch.object(cfg, "SITIOS", cfg.SITIOS + [sitio_nuevo_fake]):
        assert cfg.es_sitio_tienda_nueva("TiendaNuevaDemo", "https://www.tiendanuevademo.es/bici-1") is True
        assert cfg.es_sitio_tienda_nueva("TiendaNuevaDemo", "https://www.tiendanuevademo.es/bicicleta-test-ride-rise") is False
        assert cfg.es_sitio_tienda_nueva("Buhobike", "https://www.buhobike.com/9448-segunda-mano-montana-electricas/1") is False

        b_nueva = Bicicleta(
            sitio="TiendaNuevaDemo",
            bici_id="tnd-1",
            titulo="Orbea Rise H30 2026",
            precio=3450.0,
            pvp_original=4699.0,
            url="https://www.tiendanuevademo.es/orbea-rise-h30",
            talla="M",
            km=0,
            suspension_trasera="si",
            garantia_anos=3,
        )
        ok_est, etiq_est, _ = clasificar_estado_nueva_exposicion(b_nueva)
        assert ok_est is True and etiq_est == "NUEVA (0 km)"

        b_cat = completar_con_catalogo(b_nueva, aplicar_heuristica_peso=False)
        assert b_cat.componentes, "Debe completar componentes OEM en tiendas nuevas oficiales configuradas"

        b_nueva_col2 = Bicicleta(
            sitio="TiendaNuevaDemo",
            bici_id="tnd-2",
            titulo="Orbea Rise H30 2026",
            precio=3490.0,
            url="https://www.tiendanuevademo.es/orbea-rise-h30-verde",
            talla="M",
            km=0,
            suspension_trasera="si",
        )
        assert _encontrar_equivalente_idx(b_nueva_col2, [b_cat]) == 0

    # 2. Normalización de talla (MD -> M, M/L -> ML fuera de M, SM -> S sin confundir con S/M)
    assert cfg.normalizar_codigo_talla("MD") == "M"
    assert cfg.normalizar_codigo_talla("S/M") == "M"
    assert cfg.normalizar_codigo_talla("M/L") == "ML"
    assert cfg.normalizar_codigo_talla("SM") == "S"
    assert cfg.normalizar_codigo_talla("LA") == "L"

    # 3. Stock real de tallas en fichas PrestaShop y BigCommerce
    html_ps_disabled = """
    <div class="product-variants">
      <div class="product-variants-item">
        <span class="control-label">Tallas</span>
        <ul>
          <li><input type="radio" class="input-radio disabled" value="20"/><span class="radio-label disabled">M</span></li>
          <li><input type="radio" class="input-radio" value="21" checked="checked"/><span class="radio-label">L</span></li>
        </ul>
      </div>
    </div>
    """
    talla_ps, disp_ps = _extraer_tallas_disponibles_ficha(BeautifulSoup(html_ps_disabled, "html.parser"))
    assert talla_ps == "L" and disp_ps is True

    html_ps_md_ok = """
    <div class="product-variants">
      <div class="product-variants-item">
        <span class="control-label">Talla</span>
        <ul>
          <li class="input-container"><span class="radio-label">SM</span></li>
          <li class="input-container"><span class="radio-label">MD</span></li>
          <li class="input-container attribute-not-in-stock"><span class="radio-label">LA</span></li>
        </ul>
      </div>
    </div>
    """
    talla_md, disp_md = _extraer_tallas_disponibles_ficha(BeautifulSoup(html_ps_md_ok, "html.parser"))
    assert talla_md == "M" and disp_md is True

    html_ps_sm_only = html_ps_md_ok.replace('<li class="input-container"><span class="radio-label">MD</span></li>', '<li class="input-container attribute-not-in-stock"><span class="radio-label">MD</span></li>')
    talla_sm, disp_sm = _extraer_tallas_disponibles_ficha(BeautifulSoup(html_ps_sm_only, "html.parser"))
    assert talla_sm == "S" and disp_sm is True

    html_bc_xl = """
    <html><body>
      <div data-product-attribute>
        <label class="form-label">Talla Cuadro *</label>
        <input type="radio" id="attr_s" name="attribute[96374]" value="249952"/><label class="form-option" for="attr_s">S</label>
        <input type="radio" id="attr_m" name="attribute[96374]" value="249953"/><label class="form-option" for="attr_m">M</label>
        <input type="radio" id="attr_l" name="attribute[96374]" value="249954"/><label class="form-option" for="attr_l">L</label>
        <input type="radio" id="attr_xl" name="attribute[96374]" value="249955"/><label class="form-option" for="attr_xl">XL</label>
      </div>
      <script>var BCData = {"product_attributes":{"instock":true,"in_stock_attributes":[249956,249955]}}; </script>
    </body></html>
    """
    talla_bc, disp_bc = _extraer_tallas_disponibles_ficha(BeautifulSoup(html_bc_xl, "html.parser"))
    assert talla_bc == "XL" and disp_bc is True

    html_bc_m = html_bc_xl.replace("[249956,249955]", "[249956,249953,249955]")
    talla_bc_m, disp_bc_m = _extraer_tallas_disponibles_ficha(BeautifulSoup(html_bc_m, "html.parser"))
    assert talla_bc_m == "M" and disp_bc_m is True

    # Botón Avísame en tarjeta = no disponible
    card_avisame = BeautifulSoup('<article class="card"><a class="button button--primary">Avísame</a></article>', "html.parser").select_one("article.card")
    assert BaseScraper.es_tarjeta_no_disponible(card_avisame) is True

    # 4. Fix falso recorrido 180 mm por discos de freno
    assert _extraer_recorrido("FRENOS Shimano MT201 180/180 mm. Ruedas 29.") is None
    assert _extraer_recorrido("CUADRO 140 mm Full Suspension. FRENOS Shimano MT201 180/180 mm.") == 140

    # 5. Bloqueo Full Power nuevas vistas en Sanferbike / Fabregues / Bicimarket / Escapa
    for tit_fp in (
        "Bicicleta eléctrica BH iLYNX+ DL Trail 7.9 2027",
        "Bicicleta eléctrica BH iLYNX+ NX Trail 7.9 2027 Bosch CX",
        "Bicicleta Eléctrica Olympia Hekton 160 Pro 2026",
        "Bicicleta Eléctrica Megamo Reason AL 05 29' 2026",
    ):
        b_fp = completar_con_catalogo(bici_prueba(sitio="Sanferbike", titulo=tit_fp, motor=None, bateria_wh=None, peso_kg=None), aplicar_heuristica_peso=False)
        assert es_full_power_o_pesada(b_fp)[0] is True, f"Debe bloquear Full Power nueva: {tit_fp}"
    b_dl = completar_con_catalogo(bici_prueba(titulo="BH iLYNX+ DL Trail 7.9 2027", motor=None), aplicar_heuristica_peso=False)
    assert "EP801" not in (b_dl.motor or ""), f"iLynx+ DL no debe sobreescribirse con Shimano EP801: {b_dl.motor}"

    # Aplicar detalle ignora cache_ts sin errores
    b_det = _aplicar_detalle(bici_prueba(talla=None), {"talla": "M", "cache_ts": 1700000000})
    assert b_det.talla == "M"


def test_t2_sanferbike_y_prestashop_base():
    """T2: PrestaShopBaseScraper + SanferbikeScraper, precio content, PVP y stock talla M."""
    from bs4 import BeautifulSoup
    from main import SCRAPERS
    from scrapers.sanferbike import SanferbikeScraper

    assert cfg.SITIOS[4].nombre == "Wallapop"
    sitio_sf = next(s for s in cfg.SITIOS if s.nombre == "Sanferbike")
    assert cfg.SITIOS.index(sitio_sf) >= 5
    assert sitio_sf.es_tienda_nueva is True and sitio_sf.garantia_anos == 3
    assert "Sanferbike" in SCRAPERS

    html_sf = """
    <div>
      <article class="product-miniature" data-id-product="124109">
        <div class="product-title"><a href="/es/124109-bh-ilynx-trail-79-2026.html#/5-tallas-xl/40-colores-azul">Bicicleta eléctrica BH iLYNX Trail 7.9 2026</a></div>
        <div class="product-price-and-shipping">
          <span class="product-price discounted-price" content="2974.92">2.974,92&nbsp;€</span>
          <span class="regular-price text-muted">3.499,90&nbsp;€</span>
        </div>
        <div class="product-variants js-miniature-product-variants">
          <div class="clearfix product-variants-item">
            <p class="control-label">Tallas</p>
            <ul id="group_1_3909">
              <li><label class="attribute-not-in-stock"><input title="M" data-qty-40="0" data-qty-42="0" /></label></li>
              <li><label class=""><input title="XL" data-qty-40="1" data-qty-42="0" /></label></li>
            </ul>
          </div>
        </div>
      </article>
      <article class="product-miniature" data-id-product="123014">
        <div class="product-title"><a href="/es/123014-orbea-rise-sl-h30-2026.html#/3-tallas-l/41-colores-negro">Bicicleta eléctrica ORBEA Rise SL H30 2026</a></div>
        <div class="product-price-and-shipping">
          <span class="product-price discounted-price" content="3524.25">3.524,25&nbsp;€</span>
          <span class="regular-price text-muted">4.699,00&nbsp;€</span>
        </div>
        <div class="product-variants js-miniature-product-variants">
          <div class="clearfix product-variants-item">
            <p class="control-label">Tallas</p>
            <ul id="group_1_4000">
              <li><label class="attribute-not-in-stock"><input title="M" data-qty-41="0" data-qty-42="2" /></label></li>
              <li><label class=""><input title="L" data-qty-41="1" data-qty-42="0" /></label></li>
            </ul>
          </div>
        </div>
      </article>
      <article class="product-miniature out-of-stock" data-id-product="999">
        <div class="product-title"><a href="/es/999-agotada.html">Orbea Rise Agotada</a></div>
        <div class="product-price-and-shipping"><span class="product-price" content="3000.00">3.000,00 €</span></div>
      </article>
    </div>
    """
    sc = SanferbikeScraper(sitio_sf)
    assert "order=product.price.asc" in sc.construir_url_pagina(2) and "page=2" in sc.construir_url_pagina(2)
    bicis = sc._extraer_de_sopa(BeautifulSoup(html_sf, "html.parser"), url_listado=sitio_sf.seccion_emtb)
    assert len(bicis) == 2
    assert bicis[0].bici_id == "sanferbike-124109"
    assert bicis[0].precio == 2974.92 and bicis[0].pvp_original == 3499.90
    assert bicis[0].talla == "XL", "M no tiene stock -> debe devolver XL para descarte S1"
    assert bicis[1].bici_id == "sanferbike-123014"
    assert bicis[1].talla == "M", "M tiene data-qty-42=2 en segundo color -> debe detectarse M en stock"
    assert bicis[1].km == 0 and bicis[1].garantia_anos == 3 and bicis[1].suspension_trasera == "si"

    # Full Power nuevas observadas en Sanferbike quedan bloqueadas
    from evaluator import es_full_power_o_pesada
    for tit_sf in ("BH ATOMe Lynx Pro 8.2", "MEGAMO Flame CRB 10 2026", "MEGAMO Reach FS 05 2026"):
        assert es_full_power_o_pesada(bici_prueba(sitio="Sanferbike", titulo=tit_sf))[0] is True


def test_t3_bicimarket_scraper():
    """T3: BicimarketScraper sobre PrestaShopBaseScraper (PVPR, faceta Doble Suspensión, talla=None para ficha)."""
    from bs4 import BeautifulSoup
    from main import SCRAPERS
    from scrapers.bicimarket import BicimarketScraper

    sitio_bm = next(s for s in cfg.SITIOS if s.nombre == "Bicimarket")
    assert cfg.SITIOS.index(sitio_bm) == 6
    assert sitio_bm.es_tienda_nueva is True and sitio_bm.garantia_anos == 3
    assert "Bicimarket" in SCRAPERS

    html_bm = """
    <div>
      <article class="product-miniature" data-id-product="54681">
        <a class="product-thumbnail" href="/es/bicicleta-electrica/ebike-mtb-29/54681-bh-ilynx-trail-carbon-8-7.html">
          <img alt="eBike MTB 29 BH iLynx Trail Carbon 8.7" />
        </a>
        <h3 class="product-title"><a href="/es/bicicleta-electrica/ebike-mtb-29/54681-bh-ilynx-trail-carbon-8-7.html">BH iLynx Trail Carbon 8.7</a></h3>
        <div class="product-price-and-shipping">
          <span class="price">3.499&nbsp;€</span>
          <span class="regular-price">PVPR: 6.300&nbsp;€</span>
        </div>
      </article>
      <article class="product-miniature" data-id-product="65558">
        <a class="product-thumbnail" href="/es/bicicleta-electrica/ebike-mtb-29/65558-pardus-demo.html">
          <img alt="eBike MTB 29 Pardus E-Cyclone S3 Avinox M2 2027" />
        </a>
        <h3 class="product-title"><a href="/es/bicicleta-electrica/ebike-mtb-29/65558-pardus-demo.html">Pardus E-Cyclone S3 Avinox M2 DEMO</a></h3>
        <div class="product-price-and-shipping"><span class="price">3.999&nbsp;€</span></div>
      </article>
      <article class="product-miniature" data-id-product="90001">
        <h3 class="product-title"><a href="/es/90001-scale-rigida.html">Scott Scale Rígida eBike</a></h3>
        <div class="product-price-and-shipping"><span class="price">2.200&nbsp;€</span></div>
      </article>
    </div>
    """
    sc = BicimarketScraper(sitio_bm)
    u2 = sc.construir_url_pagina(2)
    assert "order=product.price.asc" in u2 and "page=2" in u2 and "Doble" in u2
    bicis = sc._extraer_de_sopa(BeautifulSoup(html_bm, "html.parser"), url_listado=sitio_bm.seccion_emtb)
    assert len(bicis) == 3
    assert bicis[0].bici_id == "bicimarket-54681"
    assert bicis[0].titulo == "BH iLynx Trail Carbon 8.7", f"Título no debe contaminarse con img alt: {bicis[0].titulo}"
    assert bicis[0].precio == 3499.0 and bicis[0].pvp_original == 6300.0
    assert bicis[0].talla is None and bicis[0].km == 0 and bicis[0].garantia_anos == 3
    assert bicis[0].suspension_trasera == "si"
    assert bicis[1].titulo == "Pardus E-Cyclone S3 Avinox M2 DEMO" and bicis[1].km is None
    assert cfg.es_sitio_tienda_nueva("Bicimarket", bicis[1].url, bicis[1].titulo) is False
    assert bicis[2].suspension_trasera == "no"


def test_t4_escapa_y_fabregues_scrapers():
    """T4: EscapaScraper (BigCommerce + Avísame) y FabreguesScraper (PrestaShop + Test Ride)."""
    from bs4 import BeautifulSoup
    from main import SCRAPERS
    from scrapers.escapa import EscapaScraper
    from scrapers.fabregues import FabreguesScraper

    sitio_es = next(s for s in cfg.SITIOS if s.nombre == "Escapa")
    sitio_fb = next(s for s in cfg.SITIOS if s.nombre == "Fabregues")
    assert cfg.SITIOS.index(sitio_es) == 7
    assert cfg.SITIOS.index(sitio_fb) == 8
    assert sitio_es.es_tienda_nueva is True and sitio_es.garantia_anos == 3
    assert sitio_fb.es_tienda_nueva is True and sitio_fb.garantia_anos == 3
    assert "Escapa" in SCRAPERS and "Fabregues" in SCRAPERS

    html_es = """
    <div>
      <article class="card has-sale-price">
        <a class="card-link" data-product-id="68127" href="https://www.escapa.com/electricas/bicicleta-orbea-rise-sl-h30-2026/"></a>
        <h4 class="card-title"><a href="https://www.escapa.com/electricas/bicicleta-orbea-rise-sl-h30-2026/">Bicicleta Orbea Rise SL H30 2026</a></h4>
        <div class="price-section price-section--withTax non-sale-price--withTax">
          <div class="old-price"><span class="price price--non-sale">4.699,00€</span></div>
        </div>
        <div class="price-section price-section--withTax">
          <span class="price red">3.524,00€</span>
        </div>
      </article>
      <article class="card">
        <a class="card-link" data-product-id="72630" href="/electricas/bicicleta-scott-lumen-910/"></a>
        <h4 class="card-title"><a href="/electricas/bicicleta-scott-lumen-910/">Bicicleta Scott Lumen eRIDE 910</a></h4>
        <div class="price-section price-section--withTax"><span class="price price--withTax">3.899,00€</span></div>
      </article>
      <article class="card">
        <a class="card-link" data-product-id="92985" href="/electricas/bicicleta-bh-ilynx-agotada/"></a>
        <h4 class="card-title"><a>BH iLynx Sin Stock</a></h4>
        <div class="price-section price-section--withTax"><span class="price price--withTax">3.899,90€</span></div>
        <a class="button button--primary">Avísame</a>
      </article>
    </div>
    """
    sc_es = EscapaScraper(sitio_es)
    assert sc_es.usar_requests_primero is True
    assert "sort=priceasc" in sc_es.construir_url_pagina(2) and "page=2" in sc_es.construir_url_pagina(2)
    bicis_es = sc_es._extraer_de_sopa(BeautifulSoup(html_es, "html.parser"), url_listado=sitio_es.seccion_emtb)
    assert len(bicis_es) == 2
    assert bicis_es[0].bici_id == "escapa-68127"
    assert bicis_es[0].precio == 3524.0 and bicis_es[0].pvp_original == 4699.0
    assert bicis_es[0].km == 0 and bicis_es[0].talla is None and bicis_es[0].garantia_anos == 3
    assert bicis_es[1].bici_id == "escapa-72630" and bicis_es[1].precio == 3899.0 and bicis_es[1].pvp_original is None

    html_fb = """
    <div>
      <article class="product-miniature" data-id-product="694120">
        <a class="thumbnail product-thumbnail" href="https://fabreguesbicicletas.com/es/dobles/bicicleta-bh-electrica-ilynx-trail-79-2026-ec796#/35-talla-xl/123-color-azul"></a>
        <h2 class="h3 product-title">
          <a href="https://fabreguesbicicletas.com/es/dobles/bicicleta-bh-electrica-ilynx-trail-79-2026-ec796#/35-talla-xl/123-color-azul">Bicicleta BH Eléctrica Ilynx Trail 7.9 2026 |EC796|</a>
        </h2>
        <div class="product-price-and-shipping">
          <span class="product-price">2.974,92 €</span>
          <span class="regular-price">3.500,00 €</span>
        </div>
      </article>
      <article class="product-miniature" data-id-product="700555">
        <h2 class="h3 product-title">
          <a href="https://fabreguesbicicletas.com/es/dobles/bicicleta-test-ride-orbea-rise-m10-2025#/33-talla-m">Bicicleta TEST RIDE Orbea Rise M10 2025 |S397|</a>
        </h2>
        <div class="product-price-and-shipping">
          <span class="product-price">3.799,00 €</span>
          <span class="regular-price">7.999,00 €</span>
        </div>
      </article>
    </div>
    """
    sc_fb = FabreguesScraper(sitio_fb)
    bicis_fb = sc_fb._extraer_de_sopa(BeautifulSoup(html_fb, "html.parser"), url_listado=sitio_fb.seccion_emtb)
    assert len(bicis_fb) == 2
    assert bicis_fb[0].bici_id == "fabregues-694120"
    assert bicis_fb[0].titulo == "Bicicleta BH Eléctrica Ilynx Trail 7.9 2026"
    assert bicis_fb[0].talla is None, "No debe fijar XL desde el fragmento por defecto"
    assert "#" not in bicis_fb[0].url
    assert bicis_fb[0].km == 0 and bicis_fb[0].precio == 2974.92 and bicis_fb[0].pvp_original == 3500.0
    assert bicis_fb[1].km is None, "Unidades TEST RIDE no deben asumir 0 km"
    assert cfg.es_sitio_tienda_nueva("Fabregues", bicis_fb[1].url, bicis_fb[1].titulo) is False

    from evaluator import es_full_power_o_pesada
    for tit_fp in ("Bicicleta Eléctrica Mondraker SCREE S 600 2026", "Raymon TrailRay 170 Ultra", "Raymon Ridok Comp 2027"):
        assert es_full_power_o_pesada(bici_prueba(sitio="Fabregues", titulo=tit_fp))[0] is True


def test_regresion_nuevas_tiendas_bordes_y_ttl():
    """S1, S3, S4, S5, S6, S7: caché TTL 6h/#fragment, stock BC/PS, Rise SL H Alu, Test Ride y E2E Black Friday."""
    import time
    from bs4 import BeautifulSoup
    from evaluator import clasificar_estado_nueva_exposicion, es_full_power_o_pesada
    from main import _recolectar_oportunidades, _despachar_alertas_black_friday
    from scrapers.enriquecedor_web import (
        FICHA_TIENDA_TTL_SEG,
        _extraer_desde_ficha_sitio,
        _extraer_recorrido,
        _extraer_talla,
        _extraer_tallas_disponibles_ficha,
    )
    from scrapers.sanferbike import SanferbikeScraper
    from scrapers.escapa import EscapaScraper

    # S3: word boundary en 'demo', TTL 6h y caché sin fragmento
    assert cfg.es_sitio_tienda_nueva("Bicimarket", "https://www.bicimarket.com/es/1.html", "Sin demostracion") is True
    assert cfg.es_sitio_tienda_nueva("Bicimarket", "https://www.bicimarket.com/es/1.html", "Orbea Rise DEMO") is False

    mem_cache = {}
    html_nueva = (
        "<html><body><main><h1>Scott Lumen</h1>"
        "<p>Permite 100 km con una carga. Peso: 17,6 kg. Recorrido: 130 mm.</p>"
        "<div class='product-variants-item'><span class='control-label'>Talla</span><ul>"
        "<li><span class='radio-label'>MD</span></li></ul></div></main></body></html>"
    )
    with patch("scrapers.enriquecedor_web._buscar_en_cache", side_effect=lambda k: mem_cache.get(k)), \
         patch("scrapers.enriquecedor_web._guardar_en_cache", side_effect=lambda k, v: mem_cache.__setitem__(k, v)), \
         patch("scrapers.enriquecedor_web.SCRAPLING_AVAILABLE", True), \
         patch("scrapers.enriquecedor_web.Fetcher.get", return_value=MagicMock(status=200, html_content=html_nueva)) as m_fetch:
        det1 = _extraer_desde_ficha_sitio("https://fabreguesbicicletas.com/es/1-lumen#/35-talla-xl", "Fabregues", km_ya_conocido=True)
        assert "https://fabreguesbicicletas.com/es/1-lumen" in mem_cache
        assert "km" not in det1 and det1.get("talla") == "M"
        assert m_fetch.call_count == 1
        _extraer_desde_ficha_sitio("https://fabreguesbicicletas.com/es/1-lumen#/10-color-rojo", "Fabregues", km_ya_conocido=True)
        assert m_fetch.call_count == 1
        mem_cache["https://fabreguesbicicletas.com/es/1-lumen"]["cache_ts"] = int(time.time()) - FICHA_TIENDA_TTL_SEG - 5
        _extraer_desde_ficha_sitio("https://fabreguesbicicletas.com/es/1-lumen", "Fabregues", km_ya_conocido=True)
        assert m_fetch.call_count == 2

    # S4: _extraer_talla (preserva M/L -> ML de línea base), <label><span class='radio-label disabled'>, PS agotado, BCData
    assert _extraer_talla("Talla M/L disponible") == "ML"
    assert _extraer_talla("Talla MD disponible") == "M"
    assert _extraer_tallas_disponibles_ficha(BeautifulSoup(
        "<div class='product-variants-item'><span class='control-label'>Tallas</span><ul>"
        "<li><label><span class='radio-label disabled'>M</span></label></li>"
        "<li><label><span class='radio-label'>L</span></label></li></ul></div>", "html.parser"
    )) == ("L", True)
    assert _extraer_tallas_disponibles_ficha(BeautifulSoup(
        "<div class='product-variants-item'><span class='control-label'>Talla</span><ul>"
        "<li class='attribute-not-in-stock'><span class='radio-label'>M</span></li></ul></div>", "html.parser"
    )) == (None, False)
    assert _extraer_tallas_disponibles_ficha(BeautifulSoup(
        "<div data-product-attribute><label class='form-label'>Talla</label>"
        "<input type='radio' id='a1' name='attribute[1]' value='10'/><label for='a1'>M</label></div>"
        "<script>var BCData = {\n\"product_attributes\":{\"instock\":false,\"in_stock_attributes\":[10]}};</script>", "html.parser"
    )) == (None, False)
    assert _extraer_recorrido("Discos SRAM Centerline 180/180 mm") is None
    assert _extraer_recorrido("Horquilla SR Suntour XCR34 120 mm. Frenos Tektro 180/180 mm") == 120

    # Orbea Rise SL H30 = Aluminio ~20.2 kg (no Carbono 18.3 kg)
    b_sl_h = completar_con_catalogo(bici_prueba(sitio="Escapa", titulo="Bicicleta Orbea Rise SL H30 2026", cuadro_material=None, peso_kg=None, km=0), aplicar_heuristica_peso=False)
    assert b_sl_h.cuadro_material == "Aluminio" and b_sl_h.peso_kg == 20.2

    # S5 + S7: Sanferbike dedup multi-página; Escapa requests directo + DEMO km=None + prioridad PVP
    sc_sf = SanferbikeScraper(cfg.SITIOS[5])
    p1 = BeautifulSoup(
        "<article class='product-miniature' data-id-product='101'><div class='product-title'><a href='/es/101.html'>BH iLynx Race 8.6</a></div>"
        "<div class='product-price-and-shipping'><span class='product-price' content='3100.00'>3.100,00 €</span></div>"
        "<div class='js-miniature-product-variants'><div class='product-variants-item'><p class='control-label'>Tallas</p>"
        "<ul><li><label><input title='MD' data-qty-1='1'/></label></li></ul></div></div></article>", "html.parser"
    )
    p2 = BeautifulSoup(str(p1).replace("3100.00", "2999.00"), "html.parser")
    with patch.object(sc_sf, "sopa", side_effect=[p1, p2]):
        sf_res = sc_sf.extraer_bicicletas()
    assert len(sf_res) == 1 and sf_res[0].precio == 2999.0

    sc_es = EscapaScraper(cfg.SITIOS[7])
    html_es = (
        "<article class='card'><a class='card-link' data-product-id='11' href='/electricas/lumen-demo/'></a>"
        "<h4 class='card-title'><a href='/electricas/lumen-demo/'>Scott Lumen 910 DEMO</a></h4>"
        "<div class='price--non-sale'>6.200,00€</div>"
        "<div class='old-price'><span class='price price--non-sale'>6.500,00€</span></div>"
        "<div class='price-section--withTax'><span class='price red'>4.500,00€</span></div></article>"
    )
    with patch("scraper_base.obtener_html_requests_simple", return_value=html_es) as m_req, \
         patch("scraper_base.Fetcher.get") as m_f_es:
        es_res = sc_es.extraer_bicicletas()
        assert m_req.call_count == 1 and not m_f_es.called and len(es_res) == 1
        assert es_res[0].km is None and es_res[0].pvp_original == 6500.0

    # S1: E2E Black Friday priorizando XC <=3500 > Trail <=3500 > XC respaldo <=4000 y excluyendo Full Power nuevas
    fd_db, tmp_db = tempfile.mkstemp(suffix=".db")
    os.close(fd_db)
    try:
        db = BaseDatos(ruta=tmp_db)
        b_xc = bici_prueba(sitio="Sanferbike", bici_id="sf-xc", titulo="Scott Lumen eRIDE 910 2025", precio=3450.0, pvp_original=5999.0, url="https://www.sanferbike.com/es/lumen.html", talla="M", peso_kg=17.6, bateria_wh=540, km=0, garantia_anos=3, bateria_salud_pct=100, bateria_ciclos=0, modalidad="XC", recorrido_mm=130, componentes="Fox 34 / XT 12v")
        b_fp = bici_prueba(sitio="Bicimarket", bici_id="bm-fp", titulo="Megamo Reason AL 05 2026", precio=3100.0, pvp_original=5000.0, url="https://www.bicimarket.com/es/reason.html", talla="M", km=0, garantia_anos=3)
        b_resp = bici_prueba(sitio="Fabregues", bici_id="fb-resp", titulo="BH iLynx Race Carbon 8.6", precio=3850.0, pvp_original=5999.0, url="https://fabreguesbicicletas.com/es/bh.html", talla="M", peso_kg=18.2, bateria_wh=540, km=0, garantia_anos=3, bateria_salud_pct=100, bateria_ciclos=0, modalidad="XC", recorrido_mm=120, componentes="Fox 34 / XT")
        assert es_full_power_o_pesada(b_fp)[0] is True
        assert clasificar_estado_nueva_exposicion(b_xc)[:2] == (True, "NUEVA (0 km)")
        tel = {}
        with patch("main._scrapear_sitio", side_effect=lambda s: [b_xc] if s.nombre == "Sanferbike" else ([b_fp] if s.nombre == "Bicimarket" else ([b_resp] if s.nombre == "Fabregues" else []))), \
             patch("scrapers.enriquecedor_web._buscar_en_cache", return_value=None), \
             patch("scrapers.enriquecedor_web._guardar_en_cache"), \
             patch("scrapers.enriquecedor_web._extraer_desde_ficha_sitio", return_value={}), \
             patch("scrapers.enriquecedor_web.completar_desde_duckduckgo", side_effect=lambda b: b), \
             patch("gemini_classifier.completar_desde_duckduckgo", side_effect=lambda b: b):
            _recolectar_oportunidades(db, telemetria=tel)
        assert [x[0].bici_id for x in tel["black_friday_pool"]] == ["sf-xc"]
        assert [x[0].bici_id for x in tel["black_friday_respaldo_pool"]] == ["fb-resp"]
        sent = []
        with patch.object(cfg, "TELEGRAM_BOT_TOKEN_BLACK_FRIDAY", "999999:TEST_BF_TOKEN"), \
             patch("main.enviar_black_friday", side_effect=lambda **kw: sent.append(kw["bici"].bici_id) or True), \
             patch("main.enviar_informe_respaldo_black_friday", side_effect=lambda items, **kw: sent.extend([x[0].bici_id for x in items]) or True):
            _despachar_alertas_black_friday(db, tel["black_friday_pool"], forzar_envio=True, bf_respaldo_pool=tel["black_friday_respaldo_pool"], bf_suplemento_pool=tel["black_friday_suplemento_pool"])
        assert sent == ["sf-xc", "fb-resp"]
    finally:
        try:
            os.unlink(tmp_db)
        except OSError:
            pass


def test_afinado_9_portales_ilynx_plus_enduro_avinox_y_ahorro_gemini():
    """Verifica bloqueo BH iLynx+ SL/Enduro/8.7 Full Power, Enduro, Avinox M2, SUV, Ilynx Fabregues y corto antes de Gemini."""
    from evaluator import (
        es_full_power_o_pesada,
        es_modalidad_mtb_doble_valida,
        evaluar_respaldo_black_friday,
        pasa_prefiltro_black_friday,
        pasa_prefiltro_respaldo_black_friday,
    )
    from gemini_classifier import _es_motor_full_power, completar_con_catalogo, enriquecer_y_valorar_bici
    from scraper_base import es_modelo_no_mtb_doble

    # 1. BH iLynx+ SL (Aluminio EP6/EP801 630Wh), BH iLynx+ Enduro (160-170mm) y Trail Carbon 8.7 (~21.2kg) rechazadas
    b_sl_trail = completar_con_catalogo(
        bici_prueba(sitio="Bicimarket", titulo="BH iLynx+ SL Trail 8.0", motor="Shimano EP6", bateria_wh=630, cuadro_material=None, modalidad=None, peso_kg=None, km=0, precio=3599.0, pvp_original=4699.9)
    )
    assert b_sl_trail.motor == "Shimano EP6", f"No debe pisar Shimano EP6 con EP801: {b_sl_trail.motor}"
    assert b_sl_trail.cuadro_material == "Aluminio"
    assert b_sl_trail.peso_kg is not None and b_sl_trail.peso_kg >= 22.0
    assert es_full_power_o_pesada(b_sl_trail)[0] is True
    assert evaluar_respaldo_black_friday(b_sl_trail, nota_perito=4.0, requerir_descuento_pvp=False)[0] is False

    for tit_enduro, rec_mm in (("BH iLynx+ Enduro Carbon 9.7", 170), ("BH iLynx+ SL Enduro 9.0", 160)):
        b_end = completar_con_catalogo(
            bici_prueba(sitio="Bicimarket", titulo=tit_enduro, cuadro_material=None, modalidad=None, peso_kg=None, recorrido_mm=rec_mm, km=0, precio=3999.0, pvp_original=6999.9)
        )
        assert b_end.peso_kg is not None and b_end.peso_kg >= 21.0
        assert es_full_power_o_pesada(b_end)[0] is True
        assert pasa_prefiltro_respaldo_black_friday(b_end)[0] is False
        assert evaluar_respaldo_black_friday(b_end, nota_perito=4.0, requerir_descuento_pvp=False)[0] is False

    b_87 = completar_con_catalogo(
        bici_prueba(sitio="Bicimarket", titulo="BH iLynx+ Trail Carbon 8.7", cuadro_material=None, modalidad=None, peso_kg=None, bateria_wh=630, km=0, precio=3999.0, pvp_original=6999.9)
    )
    assert b_87.peso_kg is not None and b_87.peso_kg >= 21.0
    assert evaluar_respaldo_black_friday(b_87, nota_perito=4.0, requerir_descuento_pvp=False)[0] is False

    # 2. Fabregues "Bicicleta BH Eléctrica Ilynx Trail 7.9 2026" (con 'Eléctrica' intercalada) cruza el catálogo
    b_fab = completar_con_catalogo(bici_prueba(sitio="Fabregues", titulo="Bicicleta BH Eléctrica Ilynx Trail 7.9 2026", cuadro_material=None, modalidad=None, peso_kg=None, bateria_wh=None, motor=None))
    assert b_fab.motor == "BH 2EXMAG"
    assert b_fab.peso_kg == 19.6 and b_fab.bateria_wh == 540

    # 3. DJI Avinox Full Power (Pulse Falcon, Pardus E-Cyclone) y SUV bloqueados, preservando Amflow PL
    for tit_av in ("Pulse Falcon Avinox M2", "Pardus E-Cyclone S3 Avinox M2 DEMO"):
        assert es_full_power_o_pesada(bici_prueba(sitio="Bicimarket", titulo=tit_av, motor="DJI Avinox M2", modalidad=None))[0] is True
        assert _es_motor_full_power("DJI Avinox M2", tit_av) is True
    assert es_full_power_o_pesada(bici_prueba(sitio="Mammoth", titulo="Amflow PL Carbon", motor="DJI Avinox", peso_kg=19.8, modalidad=None))[0] is False

    b_suv = bici_prueba(sitio="Bicimarket", titulo="Superior eXF 8069 B SUV", precio=2450.0, modalidad=None)
    assert es_modelo_no_mtb_doble(b_suv.titulo, b_suv.url) is True
    assert es_modalidad_mtb_doble_valida(b_suv) is False

    # 4. Enduro explícita (>165mm o nombre Enduro) fuera de Beast incluso si pasara peso
    b_end_lig = bici_prueba(sitio="Escapa", titulo="Canyon Torque Enduro Race", peso_kg=20.0, recorrido_mm=170, bateria_wh=600, modalidad=None, km=0, precio=3400.0, pvp_original=6000.0)
    assert pasa_prefiltro_black_friday(b_end_lig)[0] is False
    assert evaluar_respaldo_black_friday(b_end_lig, nota_perito=6.5, requerir_descuento_pvp=False)[0] is False

    # 5. Cortocircuito antes de Gemini/DuckDuckGo cuando el enriquecedor web ya detecta talla != M (sin gastar API)
    b_talla_l = bici_prueba(sitio="Bicimarket", bici_id="bicimarket-54681", titulo="BH iLynx Trail Carbon 8.7", talla=None, peso_kg=None, bateria_wh=None, km=0, precio=3499.0)
    with patch("gemini_classifier.enriquecer_bici", side_effect=lambda b, **kw: bici_prueba(**{**b.to_dict(), "talla": "L", "peso_kg": 18.6, "bateria_wh": 540})), \
         patch("gemini_classifier.completar_desde_duckduckgo", side_effect=AssertionError("No debe consultar DDG en Talla != M")), \
         patch("gemini_classifier._llamar_gemini_api", side_effect=AssertionError("No debe llamar Gemini en Talla != M")), \
         patch("gemini_classifier._cargar_cache_ia", return_value={}):
        b_res, nota_res, _ = enriquecer_y_valorar_bici(b_talla_l)
    assert b_res.talla == "L" and nota_res == 0.0


def test_afinado_26nov_full_power_gravel_y_upway_rigida():
    """Verifica bloqueo e-Gravel/SUV (Denna, Goroc), rígidas en Upway (AllTrack) y Full Power detectadas el 26/11."""
    from bs4 import BeautifulSoup
    from evaluator import es_full_power_o_pesada
    from scraper_base import es_modelo_no_mtb_doble

    for tit in (
        "ORBEA DENNA M30 T-M 2026 BICICLETA SEGUNDA MANO",
        "Bicicleta Flyer Goroc X 4.10 t.M Reacondicionada",
    ):
        assert es_modelo_no_mtb_doble(tit) is True

    html_up = """
    <div>
      <a class="w-full" href="/products/haibike-alltrack-7-rk6jf3">
        Haibike AllTrack 7 2024 1m65-1m80 702 km 2.049 € 4.254 € nuevo
      </a>
    </div>
    """
    bicis_up = UpwayScraper(cfg.SITIOS[2])._extraer_de_sopa(BeautifulSoup(html_up, "html.parser"))
    assert len(bicis_up) == 1 and bicis_up[0].suspension_trasera == "no"

    for tit_fp in (
        "Canyon Spectral:ON CF GX AXS",
        "Canyon Neuron:ON 8 talla M OCASION!",
        "Canyon Torque:ON CF X01 AXS",
        "Stevens E-Inception ED 7.6.1 GTF",
        "Bicicleta Eléctrica MMR X-Bolt 120",
        "Bicicleta Eléctrica MTB All-Mountain E-Feel 700 S",
        "Bicicleta eléctrica montaña 29\" doble suspensión E-EXPL 520",
    ):
        assert es_full_power_o_pesada(bici_prueba(titulo=tit_fp))[0] is True, f"Faltó bloquear Full Power: {tit_fp}"


def test_bh_segundo_plano_y_excepcion_irrechazable():
    """S2: Relega BH a segundo plano en Daily y Beast salvo oferta irrechazable (carbono <=19 kg, precio/dto top)."""
    from evaluator import (
        es_bh_irrechazable,
        prioridad_marca,
        evaluar_respaldo_black_friday,
    )
    from main import clave_orden_estrictas, seleccionar_por_portal, _despachar_alertas_black_friday
    from notifier import formatear_informe_respaldo_black_friday

    assert cfg.BH_EN_SEGUNDO_PLANO is True

    b_bh_ord = bici_prueba(
        sitio="Bicimarket",
        bici_id="bm-54681",
        titulo="BH iLynx Trail Carbon 8.7",
        precio=3499.0,
        pvp_original=6299.9,
        km=0,
        peso_kg=18.6,
        bateria_wh=540,
        motor="BH 2EXMAG",
        modalidad="Trail",
        recorrido_mm=150,
        suspension_trasera="si",
        garantia_anos=3,
    )
    assert es_bh_irrechazable(b_bh_ord) is False
    assert prioridad_marca(b_bh_ord) == 0

    b_bh_irr_1 = bici_prueba(
        sitio="Fabregues",
        bici_id="fb-bh-irr1",
        titulo="BH iLynx Race Carbon 8.6",
        precio=2850.0,
        pvp_original=6299.0,
        km=0,
        peso_kg=18.3,
        bateria_wh=540,
        motor="BH 2EXMAG",
        modalidad="XC / Downcountry",
        recorrido_mm=120,
        suspension_trasera="si",
        garantia_anos=3,
    )
    b_bh_irr_2 = bici_prueba(**{**b_bh_irr_1.to_dict(), "bici_id": "fb-bh-irr2", "precio": 3050.0, "pvp_original": 6300.0})
    b_bh_pesada = bici_prueba(**{**b_bh_irr_1.to_dict(), "bici_id": "bh-pesada", "peso_kg": 19.3})
    b_bh_alu = bici_prueba(**{**b_bh_irr_1.to_dict(), "bici_id": "bh-alu", "titulo": "BH iLynx Race 8.4", "cuadro_material": "Aluminio"})
    b_bh_oc_ok = bici_prueba(
        sitio="Bike Ocasión", bici_id="bo-bh-ok", titulo="BH iLynx Race Carbon 8.6",
        precio=2250.0, pvp_original=5999.0, km=800, peso_kg=18.3, bateria_wh=540, motor="BH 2EXMAG", modalidad="XC", suspension_trasera="si",
    )
    b_bh_oc_caro = bici_prueba(**{**b_bh_oc_ok.to_dict(), "bici_id": "bo-bh-caro", "precio": 2400.0})
    b_bh_oc_km = bici_prueba(**{**b_bh_oc_ok.to_dict(), "bici_id": "bo-bh-km", "km": 1500})

    assert es_bh_irrechazable(b_bh_irr_1) is True and prioridad_marca(b_bh_irr_1) == 1
    assert es_bh_irrechazable(b_bh_irr_2) is True and prioridad_marca(b_bh_irr_2) == 1
    assert es_bh_irrechazable(b_bh_pesada) is False
    assert es_bh_irrechazable(b_bh_alu) is False
    assert es_bh_irrechazable(b_bh_oc_ok) is True
    assert es_bh_irrechazable(b_bh_oc_caro) is False
    assert es_bh_irrechazable(b_bh_oc_km) is False

    # En Beast: Orbea (3524 €) y Scott (3899 €) ganan a BH ordinaria (3499 €); BH irrechazable vuelve a #1
    b_orbea = bici_prueba(
        sitio="Escapa", bici_id="esc-rise", titulo="Orbea Rise SL H30 2026",
        precio=3524.0, pvp_original=4699.0, km=0, peso_kg=20.2, bateria_wh=540,
        motor="Shimano EP6 RS Gen2", modalidad="Trail", recorrido_mm=140, suspension_trasera="si", garantia_anos=3,
    )
    b_scott = bici_prueba(
        sitio="Sanferbike", bici_id="sf-lumen", titulo="Scott Lumen eRIDE 910",
        precio=3899.0, pvp_original=6499.0, km=0, peso_kg=17.6, bateria_wh=520,
        motor="TQ HPR50", modalidad="XC / Downcountry", recorrido_mm=130, suspension_trasera="si", garantia_anos=3,
    )
    _, _, _, _, cl_bh = evaluar_respaldo_black_friday(b_bh_ord, nota_perito=7.5)
    _, _, _, _, cl_or = evaluar_respaldo_black_friday(b_orbea, nota_perito=7.0)
    _, _, _, _, cl_sc = evaluar_respaldo_black_friday(b_scott, nota_perito=7.5)
    _, _, _, _, cl_irr = evaluar_respaldo_black_friday(b_bh_irr_1, nota_perito=8.0)
    assert cl_sc > cl_or > cl_bh
    assert cl_irr > cl_sc

    fd_bh, ruta_bh = tempfile.mkstemp(suffix=".db")
    os.close(fd_bh)
    try:
        db_bh = BaseDatos(ruta=ruta_bh)
        env_rep = []
        est_bh = {}
        with patch("main.enviar_black_friday", return_value=True), \
             patch("main.enviar_informe_respaldo_black_friday", side_effect=lambda items, **kw: env_rep.append([x[0].bici_id for x in items]) or True), \
             patch.object(cfg, "TELEGRAM_BOT_TOKEN_BLACK_FRIDAY", "999999:TEST_BF_TOKEN"):
            _despachar_alertas_black_friday(
                db_bh,
                [],
                forzar_envio=True,
                bf_respaldo_pool=[
                    (b_bh_ord, 44.5, 7.5, "Trail ligera"),
                    (b_orbea, 25.0, 7.0, "+24 € sobre tope"),
                    (b_scott, 40.0, 7.5, "+399 € sobre tope"),
                ],
                estado_extra=est_bh,
            )
        assert env_rep == [["sf-lumen", "esc-rise", "bm-54681"]]

        # En Daily: en Wallapop, Orbea 7.0 supera a BH ordinaria 7.5 (20.0 kg); en Buhobike sin otra opción, BH sale
        b_w_bh = bici_prueba(sitio="Wallapop", bici_id="w-bh-ord", titulo="BH iLynx Trail Carbon 8.6", precio=2299.0, km=1500, peso_kg=20.0, bateria_wh=540, modalidad="XC", garantia_anos=0)
        b_w_or = bici_prueba(sitio="Wallapop", bici_id="w-orbea", titulo="Orbea Rise H10 2023", precio=2599.0, km=1200, peso_kg=19.5, bateria_wh=540, modalidad="Trail", garantia_anos=0)
        b_bu_bh = bici_prueba(sitio="Buhobike", bici_id="bu-bh", titulo="BH iLynx Race 8.4", precio=2599.0, km=1000, peso_kg=18.2, bateria_wh=540, modalidad="XC")
        assert es_bh_irrechazable(b_w_bh) is False
        assert clave_orden_estrictas((b_w_or, 7.0, "OK")) > clave_orden_estrictas((b_w_bh, 7.5, "OK"))

        ops_bh = sorted([(b_w_bh, 7.5, "OK"), (b_w_or, 7.0, "OK"), (b_bu_bh, 7.0, "OK")], key=clave_orden_estrictas, reverse=True)
        plan_bh = seleccionar_por_portal(ops_bh)
        sel_ids = {x["sitio"]: x["item"][0].bici_id for x in plan_bh["seleccionados"]}
        assert sel_ids["Wallapop"] == "w-orbea"
        assert sel_ids["Buhobike"] == "bu-bh"
    finally:
        if os.path.exists(ruta_bh):
            os.unlink(ruta_bh)

    txt_rep = formatear_informe_respaldo_black_friday([
        (b_bh_irr_1, 54.8, 8.0, "OK"),
        (b_bh_ord, 44.5, 7.5, "Trail"),
    ])
    assert "[🔥 BH IRRECHAZABLE]" in txt_rep
    assert "[2º plano BH]" in txt_rep


def test_sniper_rescata_ocasion_premium_y_bloquea_bh_ordinaria():
    """S3: Verifica detector Sniper transversal (nueva/semi/ocasión/flash), dedup SQLite y despacho previo a caps."""
    from evaluator import evaluar_chollo_sniper
    from main import _recolectar_oportunidades, ejecutar_busqueda

    assert cfg.SNIPER_ACTIVO is True

    # 1. Ocasión premium >3.300 € (Moterra Neo SL 2 3.431 € -47% PVP 19.8 kg 2.032 km) -> Sniper True
    b_moterra = bici_prueba(
        sitio="Bike Ocasión",
        bici_id="bo-464328",
        titulo="Cannondale Moterra Neo SL 2",
        precio=3431.0,
        pvp_original=6500.0,
        km=2032,
        peso_kg=19.8,
        bateria_wh=600,
        motor="Shimano EP801",
        modalidad="Trail",
        recorrido_mm=150,
        talla="M",
        suspension_trasera="si",
        es_ocasion=True,
        garantia_anos=1,
    )
    ok_m, mot_m = evaluar_chollo_sniper(b_moterra, nota=8.0)
    assert ok_m is True and "Ocasión" in mot_m

    # 2. BH ordinaria (-44.5% pero > 2900/3100 €) -> NO dispara Sniper
    b_bh_ord = bici_prueba(
        sitio="Bicimarket", bici_id="bm-54681", titulo="BH iLynx Trail Carbon 8.7",
        precio=3499.0, pvp_original=6299.9, km=0, peso_kg=18.6, bateria_wh=540,
        motor="BH 2EXMAG", modalidad="Trail", recorrido_mm=150, suspension_trasera="si", garantia_anos=3,
    )
    ok_bh, mot_bh = evaluar_chollo_sniper(b_bh_ord, nota=7.5)
    assert ok_bh is False and "BH" in mot_bh

    # 3. Dos chollazos nuevos en la MISMA tienda (Mammoth) disparan ambos en Sniper (sin tope 1/portal)
    b_rise_m20 = bici_prueba(
        sitio="Mammoth", bici_id="mam-rise-m20", titulo="Orbea Rise SL M20 2025",
        precio=3299.0, pvp_original=6499.0, km=0, peso_kg=18.5, bateria_wh=540,
        motor="Shimano EP801 RS", modalidad="Trail", recorrido_mm=140, suspension_trasera="si", garantia_anos=3,
    )
    b_lumen_910 = bici_prueba(
        sitio="Mammoth", bici_id="mam-lumen-910", titulo="Scott Lumen eRIDE 910",
        precio=3450.0, pvp_original=6500.0, km=0, peso_kg=17.6, bateria_wh=540,
        motor="TQ HPR50", modalidad="XC / Downcountry", recorrido_mm=130, suspension_trasera="si", garantia_anos=3,
    )
    assert evaluar_chollo_sniper(b_rise_m20, nota=8.0)[0] is True
    assert evaluar_chollo_sniper(b_lumen_910, nota=8.0)[0] is True

    # 4. Bajada Flash >= 150 € sin PVP declarado -> dispara T3
    b_flash = bici_prueba(
        sitio="Buhobike", bici_id="bu-flash", titulo="Orbea Rise M20 2025",
        precio=3350.0, pvp_original=None, km=0, peso_kg=18.5, bateria_wh=540,
        motor="Shimano EP801 RS", modalidad="Trail", recorrido_mm=140, suspension_trasera="si", garantia_anos=3,
    )
    assert evaluar_chollo_sniper(b_flash, nota=7.5, precio_previo=None)[0] is False
    ok_fl, mot_fl = evaluar_chollo_sniper(b_flash, nota=7.5, precio_previo=3600.0)
    assert ok_fl is True and "Bajada Flash" in mot_fl

    # 5. Invariantes duros respetados en Sniper
    for bad in (
        bici_prueba(**{**b_rise_m20.to_dict(), "titulo": "Canyon Spectral:ON CF", "motor": "Shimano EP8"}),
        bici_prueba(**{**b_rise_m20.to_dict(), "recorrido_mm": 170, "modalidad": "Enduro"}),
        bici_prueba(**{**b_rise_m20.to_dict(), "titulo": "ORBEA DENNA M30", "modalidad": "Gravel"}),
        bici_prueba(**{**b_rise_m20.to_dict(), "bateria_wh": 420}),
        bici_prueba(**{**b_rise_m20.to_dict(), "peso_kg": 21.5}),
        bici_prueba(**{**b_rise_m20.to_dict(), "talla": "L"}),
        bici_prueba(**{**b_rise_m20.to_dict(), "suspension_trasera": "no"}),
    ):
        assert evaluar_chollo_sniper(bad, nota=8.5)[0] is False

    # 6. Persistencia SQLite (reenvía solo si nueva o baja >= 50 €) + integración E2E + envío siempre sonoro
    fd_sn, ruta_sn = tempfile.mkstemp(suffix=".db")
    os.close(fd_sn)
    try:
        db_sn = BaseDatos(ruta=ruta_sn)
        assert db_sn.debe_enviar_sniper(b_moterra) is True
        db_sn.marcar_sniper_enviada(b_moterra, mot_m)
        assert db_sn.debe_enviar_sniper(b_moterra) is False
        assert db_sn.debe_enviar_sniper(bici_prueba(**{**b_moterra.to_dict(), "precio": 3400.0})) is False
        assert db_sn.debe_enviar_sniper(bici_prueba(**{**b_moterra.to_dict(), "precio": 3380.0})) is True

        # Reset table para E2E completo con _recolectar_oportunidades y ejecutar_busqueda
        db_sn2_fd, ruta_sn2 = tempfile.mkstemp(suffix=".db")
        os.close(db_sn2_fd)
        try:
            db_sn2 = BaseDatos(ruta=ruta_sn2)
            fake_empty = MagicMock(); fake_empty.extraer_bicicletas.return_value = []
            fake_bo = MagicMock(); fake_bo.extraer_bicicletas.return_value = [b_moterra]
            fake_ma = MagicMock(); fake_ma.extraer_bicicletas.return_value = [b_rise_m20, b_lumen_910]
            enviados_sniper_calls = []
            resp_ok = MagicMock(); resp_ok.status_code = 200; resp_ok.raise_for_status.return_value = None

            with patch.dict("main.SCRAPERS", {
                "Bike Ocasión": lambda s: fake_bo,
                "Mammoth": lambda s: fake_ma,
                "Buhobike": lambda s: fake_empty,
                "Upway": lambda s: fake_empty,
                "Wallapop": lambda s: fake_empty,
                "Sanferbike": lambda s: fake_empty,
                "Bicimarket": lambda s: fake_empty,
                "Escapa": lambda s: fake_empty,
                "Fabregues": lambda s: fake_empty,
            }, clear=True), \
                 patch("main.enriquecer_y_valorar_bici", side_effect=lambda b: (b, 8.0, "OK")), \
                 patch("main.BaseDatos", return_value=db_sn2), \
                 patch("main.exportar_radar_mercado_md"), \
                 patch("main.enviar", return_value=True), \
                 patch("main.enviar_black_friday", return_value=True), \
                 patch("main.enviar_informe_respaldo_black_friday", return_value=True), \
                 patch("main.enviar_heartbeat"), \
                 patch("main.enviar_heartbeat_black_friday"), \
                 patch("notifier.requests.post", side_effect=lambda url, **kw: (enviados_sniper_calls.append(kw["json"]), resp_ok)[1]), \
                 patch.object(cfg, "TELEGRAM_BOT_TOKEN", "888888:DAILY_TOKEN"), \
                 patch.object(cfg, "TELEGRAM_CHAT_ID", "-100111"), \
                 patch.object(cfg, "TELEGRAM_BOT_TOKEN_BLACK_FRIDAY", ""):
                ejecutar_busqueda(forzar_envio=False)
            assert len(enviados_sniper_calls) == 3
            assert all("ALERTA SNIPER" in p["text"] and p["disable_notification"] is False for p in enviados_sniper_calls)
        finally:
            if os.path.exists(ruta_sn2):
                os.unlink(ruta_sn2)
    finally:
        if os.path.exists(ruta_sn):
            os.unlink(ruta_sn)


def test_es_mega_chollo_no_silencia_rango_3200_3500():
    """S3: Verifica que bicis > 3.150 € con gran dto no queden silenciadas por la penalización -2.0 del perito."""
    b_lumen_3300 = bici_prueba(
        sitio="Escapa", bici_id="esc-3300", titulo="Scott Lumen eRIDE 910",
        precio=3300.0, pvp_original=6600.0, km=0, peso_kg=17.6, bateria_wh=540, suspension_trasera="si",
    )
    assert es_mega_chollo(b_lumen_3300, 7.5) is True
    assert es_mega_chollo(b_lumen_3300, 8.0) is True

    b_moterra_3431 = bici_prueba(
        sitio="Bike Ocasión", bici_id="bo-3431", titulo="Cannondale Moterra Neo SL 2",
        precio=3431.0, pvp_original=6500.0, km=1800, peso_kg=19.8, bateria_wh=600, suspension_trasera="si",
    )
    assert es_mega_chollo(b_moterra_3431, 8.0) is True

    with patch("notifier.requests.post") as mock_post, \
         patch.object(cfg, "TELEGRAM_BOT_TOKEN", "fake_token"), \
         patch.object(cfg, "TELEGRAM_CHAT_ID", "123456"):
        mock_resp = MagicMock(); mock_resp.status_code = 200
        mock_post.return_value = mock_resp
        assert enviar(b_lumen_3300, 8.0, "Perito OK") is True
        assert mock_post.call_args.kwargs["json"]["disable_notification"] is False


def test_modo_caza_sin_cambios_no_envia_spam_ni_heartbeat():
    """S4: En --modo-caza, sin novedades ni bajadas no rota ni manda mensajes/Heartbeats; lock de concurrencia evita colisiones."""
    import os
    import time
    from pathlib import Path
    from main import ejecutar_busqueda

    assert hasattr(cfg, "MODO_CAZA_BF")
    assert cfg.FICHA_TIENDA_TTL_CAZA_SEG == 45 * 60
    assert cfg.BUSCADOR_LOCK_STALE_SEG == 15 * 60

    fd_c, ruta_c = tempfile.mkstemp(suffix=".db")
    os.close(fd_c)
    try:
        db_c = BaseDatos(ruta=ruta_c)
        b_d1 = bici_prueba(sitio="Upway", bici_id="u-c1", titulo="Orbea Rise M20 2023", precio=2799.0, peso_kg=18.5, km=600, modalidad="XC", recorrido_mm=130, suspension_trasera="si")
        b_d2 = bici_prueba(sitio="Upway", bici_id="u-c2", titulo="Scott Lumen eRIDE 900", precio=2899.0, peso_kg=17.5, km=800, modalidad="XC", recorrido_mm=130, suspension_trasera="si")
        b_bf_1 = bici_prueba(sitio="Escapa", bici_id="esc-1", titulo="Orbea Rise SL H30 2026", precio=3524.0, pvp_original=4699.0, km=0, peso_kg=20.2, bateria_wh=540, modalidad="Trail", recorrido_mm=140, suspension_trasera="si")
        b_bf_2 = bici_prueba(sitio="Sanferbike", bici_id="sf-2", titulo="Scott Lumen eRIDE 910", precio=3899.0, pvp_original=6499.0, km=0, peso_kg=17.6, bateria_wh=520, modalidad="XC", recorrido_mm=130, suspension_trasera="si")
        b_bf_3 = bici_prueba(sitio="Fabregues", bici_id="fb-3", titulo="Focus VAM2 SL 9.8", precio=3799.0, pvp_original=5999.0, km=0, peso_kg=18.4, bateria_wh=540, modalidad="XC", recorrido_mm=130, suspension_trasera="si")
        b_bf_4 = bici_prueba(sitio="Mammoth", bici_id="mam-4", titulo="Wilier Urta Hybrid", precio=3950.0, pvp_original=6999.0, km=0, peso_kg=16.8, bateria_wh=640, modalidad="XC", recorrido_mm=120, suspension_trasera="si")

        tel_fixture = {
            "black_friday_pool": [],
            "black_friday_respaldo_pool": [
                (b_bf_2, 40.0, 7.5, "+399 €"),
                (b_bf_3, 36.7, 7.5, "+299 €"),
                (b_bf_4, 43.6, 7.5, "+450 €"),
                (b_bf_1, 25.0, 7.0, "+24 €"),
            ],
            "black_friday_suplemento_pool": [],
            "sniper_pool": [],
            "total_procesadas": 20,
            "conteo_por_portal": {"Upway": 2, "Escapa": 1, "Sanferbike": 1},
        }

        daily_calls, beast_calls, hb_calls = [], [], []
        with patch("main.BaseDatos", return_value=db_c), \
             patch("main._recolectar_oportunidades", side_effect=lambda db, forzar_envio=False, telemetria=None: (
                 telemetria.update(tel_fixture) if telemetria is not None else None,
                 [(b_d1, 8.8, "OK"), (b_d2, 8.2, "OK")],
             )[1]), \
             patch("main.exportar_radar_mercado_md"), \
             patch("main.enviar", side_effect=lambda b, *a, **kw: daily_calls.append(b.bici_id) or True), \
             patch("main.enviar_informe_respaldo_black_friday", side_effect=lambda items, **kw: beast_calls.append([x[0].bici_id for x in items]) or True), \
             patch("main.enviar_heartbeat", side_effect=lambda r: hb_calls.append("daily")), \
             patch("main.enviar_heartbeat_black_friday", side_effect=lambda r: hb_calls.append("beast")), \
             patch.object(cfg, "TELEGRAM_BOT_TOKEN_BLACK_FRIDAY", "999999:TEST_BF"):
            # Pasada 1 normal (12:00): envía Daily + Beast + Heartbeats
            ejecutar_busqueda(forzar_envio=False, modo_caza=False)
            assert daily_calls == ["u-c1"]
            assert len(beast_calls) == 1
            assert hb_calls == ["daily", "beast"]

            # Pasada 2 en --modo-caza sin cambios: 0 envíos y 0 Heartbeats (no rota u-c2 ni mam-4)
            daily_calls.clear(); beast_calls.clear(); hb_calls.clear()
            ejecutar_busqueda(forzar_envio=False, modo_caza=True)
            assert daily_calls == []
            assert beast_calls == []
            assert hb_calls == []

        # Verificar lock de concurrencia activo vs expirado (>15 min)
        lock_file = Path(cfg.BASE_DIR) / "cache" / "buscador_test_lock.lock"
        lock_file.parent.mkdir(parents=True, exist_ok=True)
        try:
            lock_file.write_text("99999", encoding="utf-8")
            with patch("main.LOCK_FILE_PATH", lock_file), \
                 patch("main._recolectar_oportunidades", side_effect=AssertionError("No debe correr si hay lock activo")):
                ejecutar_busqueda(forzar_envio=False, modo_caza=True)

            # Expirar mtime (> 15 min) -> limpia lock huérfano y ejecuta normalmente
            old_ts = time.time() - cfg.BUSCADOR_LOCK_STALE_SEG - 30
            os.utime(lock_file, (old_ts, old_ts))
            ran = []
            with patch("main.LOCK_FILE_PATH", lock_file), \
                 patch("main.BaseDatos", return_value=db_c), \
                 patch("main._recolectar_oportunidades", side_effect=lambda db, **kw: (ran.append(True), [])[1]), \
                 patch("main.exportar_radar_mercado_md"), \
                 patch("main.enviar_heartbeat"), \
                 patch("main.enviar_heartbeat_black_friday"):
                ejecutar_busqueda(forzar_envio=False, modo_caza=True)
            assert ran == [True]
            assert not lock_file.exists()
        finally:
            if lock_file.exists():
                lock_file.unlink()
    finally:
        if os.path.exists(ruta_c):
            os.unlink(ruta_c)


def test_modo_caza_dispara_al_instante_en_reposicion_o_bajada():
    """S4: Verifica caché fresca 45 min, invalidación por precio/PVP y disparo inmediato ante novedad/bajada en --modo-caza."""
    import time
    from gemini_classifier import enriquecer_y_valorar_bici
    from main import ejecutar_busqueda
    from scrapers.enriquecedor_web import _extraer_desde_ficha_sitio

    # 1. TTL de 45 min en modo caza detecta reposición Talla L -> Talla M; cambio de precio invalida al instante
    mem_cache = {}
    html_l = (
        "<html><body><main><h1>Scott Lumen</h1><p>Peso: 17,6 kg.</p>"
        "<div class='product-variants-item'><span class='control-label'>Talla</span><ul>"
        "<li><span class='radio-label'>L</span></li></ul></div></main></body></html>"
    )
    html_m = html_l.replace(">L<", ">M<")
    url_f = "https://www.sanferbike.com/es/scott-lumen-910.html"
    with patch("scrapers.enriquecedor_web._buscar_en_cache", side_effect=lambda k: mem_cache.get(k)), \
         patch("scrapers.enriquecedor_web._guardar_en_cache", side_effect=lambda k, v: mem_cache.__setitem__(k, v)), \
         patch("scrapers.enriquecedor_web.SCRAPLING_AVAILABLE", True), \
         patch("scrapers.enriquecedor_web.Fetcher.get", side_effect=[
             MagicMock(status=200, html_content=html_l),
             MagicMock(status=200, html_content=html_m),
             MagicMock(status=200, html_content=html_m),
         ]) as m_fetch:
        d1 = _extraer_desde_ficha_sitio(url_f, "Sanferbike", km_ya_conocido=True, precio_actual=3899.0, modo_caza=True)
        assert d1.get("talla") == "L" and m_fetch.call_count == 1
        # A los 46 min en modo caza (>45 min), re-consulta y capta Talla M
        mem_cache[url_f]["cache_ts"] = int(time.time()) - (46 * 60)
        d2 = _extraer_desde_ficha_sitio(url_f, "Sanferbike", km_ya_conocido=True, precio_actual=3899.0, modo_caza=True)
        assert d2.get("talla") == "M" and m_fetch.call_count == 2
        # Con solo 2 min pero cambio de precio en listado (3899 -> 3499), re-consulta al instante
        d3 = _extraer_desde_ficha_sitio(url_f, "Sanferbike", km_ya_conocido=True, precio_actual=3499.0, modo_caza=True)
        assert d3.get("talla") == "M" and m_fetch.call_count == 3

    # 2. Caché IA invalida si cambia pvp_original
    b_pvp = bici_prueba(
        sitio="Wallapop", bici_id="w-pvp-chg", titulo="Scott Lumen eRIDE 910",
        precio=3000.0, pvp_original=6500.0, km=500, peso_kg=17.5, bateria_wh=520, suspension_trasera="si",
    )
    cache_ia_pvp = {
        "perito_v6_xc:Wallapop:w-pvp-chg:3000": {
            "talla": "M", "modalidad": "XC", "peso_kg": 17.5, "bateria_wh": 520,
            "km": 500, "pvp_original_int": 0, "recorrido_mm": 130, "suspension_trasera": "si", "desglose": "Old",
        }
    }
    with patch("gemini_classifier.enriquecer_bici", side_effect=lambda b, **kw: b), \
         patch("gemini_classifier.completar_desde_duckduckgo", side_effect=lambda b: b), \
         patch("gemini_classifier._cargar_cache_ia", return_value=cache_ia_pvp), \
         patch("gemini_classifier._guardar_entrada_cache_ia"), \
         patch("gemini_classifier._llamar_gemini_api", return_value={"peso_kg": 17.5, "modalidad": "XC"}) as m_gem:
        enriquecer_y_valorar_bici(b_pvp)
        assert m_gem.call_count == 1

    # 3. En --modo-caza, un nuevo #1 en Daily o bajada de precio dispara alerta al instante (sin Heartbeat)
    fd_d, ruta_d = tempfile.mkstemp(suffix=".db")
    os.close(fd_d)
    try:
        db_d = BaseDatos(ruta=ruta_d)
        b_old = bici_prueba(sitio="Upway", bici_id="u-old", titulo="Orbea Rise M20", precio=2800.0, peso_kg=18.5, km=900, modalidad="XC", recorrido_mm=130, suspension_trasera="si")
        b_new_top = bici_prueba(sitio="Upway", bici_id="u-new", titulo="Scott Lumen eRIDE 900", precio=2650.0, pvp_original=6000.0, peso_kg=16.5, km=300, modalidad="XC", recorrido_mm=130, suspension_trasera="si")
        db_d.registrar(b_old, 8.2)
        db_d.registrar_analisis(
            top3_ids=["u-old"], enviados_ids=["u-old"],
            estado_portales={"Upway": {"top1_id": "u-old", "enviado_id": "u-old", "posicion": 1}},
        )

        env_caza, hb_caza = [], []
        with patch("main.BaseDatos", return_value=db_d), \
             patch("main._recolectar_oportunidades", side_effect=lambda db, forzar_envio=False, telemetria=None: (
                 telemetria.update({"black_friday_pool": [], "black_friday_respaldo_pool": [], "black_friday_suplemento_pool": [], "sniper_pool": [], "total_procesadas": 1, "conteo_por_portal": {"Upway": 1}})
                 if telemetria is not None else None,
                 [(b_new_top, 9.2, "Top"), (b_old, 8.2, "Old")],
             )[1]), \
             patch("main.exportar_radar_mercado_md"), \
             patch("main.enviar", side_effect=lambda b, *a, **kw: env_caza.append(b.bici_id) or True), \
             patch("main.enviar_black_friday", return_value=True), \
             patch("main.enviar_informe_respaldo_black_friday", return_value=True), \
             patch("main.enviar_alerta_sniper", return_value=True), \
             patch("main.enviar_heartbeat", side_effect=lambda r: hb_caza.append(True)), \
             patch("main.enviar_heartbeat_black_friday", side_effect=lambda r: hb_caza.append(True)):
            ejecutar_busqueda(forzar_envio=False, modo_caza=True)
        assert env_caza == ["u-new"]
        assert hb_caza == []
    finally:
        if os.path.exists(ruta_d):
            os.unlink(ruta_d)


def test_upway_paginacion_y_corte_temprano():
    """S5: Valida paginación 1..4 en Upway con corte temprano ante página vacía o repetida y guardia de rígidas."""
    from bs4 import BeautifulSoup
    from scrapers.upway import UpwayScraper

    sc = UpwayScraper(cfg.SITIOS[2])
    assert sc.MAX_PAGINAS == 4
    assert "page=2" in sc.construir_url_pagina(2)

    p1 = BeautifulSoup(
        """
        <div>
          <a class="w-full" href="/products/orbea-rise-m20-rk101">Orbea Rise M20 2023 1m68-1m81 500 km 2.899 € 6.500 € nuevo</a>
          <a class="w-full" href="/products/haibike-alltrack-7-rk102">Haibike AllTrack 7 2024 1m68-1m81 700 km 2.049 € 4.254 € nuevo</a>
        </div>
        """,
        "html.parser",
    )
    p2 = BeautifulSoup(
        "<div><a class='w-full' href='/products/scott-lumen-900-rk103'>Scott Lumen eRIDE 900 2024 1m68-1m81 400 km 3.199 € 6.999 € nuevo</a></div>",
        "html.parser",
    )
    p3_rep = BeautifulSoup(str(p2), "html.parser")
    p4_should_not = BeautifulSoup(
        "<div><a class='w-full' href='/products/no-debe-rk104'>No Debe 2024 1m68-1m81 100 km 2.500 €</a></div>",
        "html.parser",
    )

    with patch.object(sc, "sopa", side_effect=[p1, p2, p3_rep, p4_should_not]) as m_sopa:
        res = sc.extraer_bicicletas()
    assert m_sopa.call_count == 3
    ids = {b.bici_id: b for b in res}
    assert set(ids.keys()) == {"rk101", "rk102", "rk103"}
    assert ids["rk102"].suspension_trasera == "no"
    assert ids["rk101"].suspension_trasera == "si"

    # Corte ante página 2 vacía (no llama página 3 ni 4)
    p_empty = BeautifulSoup("<div></div>", "html.parser")
    with patch.object(sc, "sopa", side_effect=[p1, p_empty, p2, p4_should_not]) as m_sopa2:
        res2 = sc.extraer_bicicletas()
    assert m_sopa2.call_count == 2 and len(res2) == 2


def test_corte_temprano_sanferbike_escapa_por_techo_precio():
    """S5: Verifica MAX_PAGINAS=4 con corte por techo, queries Wallapop Light e-MTB, Mammoth 4400 y Levo SL Alloy."""
    from bs4 import BeautifulSoup
    from scrapers.sanferbike import SanferbikeScraper
    from scrapers.escapa import EscapaScraper
    from scrapers.mammoth import MammothScraper
    from scrapers.buhobike import BuhobikeScraper

    sc_sf = SanferbikeScraper(cfg.SITIOS[5])
    sc_es = EscapaScraper(cfg.SITIOS[7])
    assert sc_sf.MAX_PAGINAS == 4
    assert sc_es.MAX_PAGINAS == 4

    sf_p1 = BeautifulSoup(
        "<article class='product-miniature' data-id-product='11'><div class='product-title'><a href='/es/11.html'>Scott Lumen 910</a></div>"
        "<div class='product-price-and-shipping'><span class='product-price' content='3500.00'>3.500,00 €</span></div></article>",
        "html.parser",
    )
    sf_p2_over = BeautifulSoup(
        "<article class='product-miniature' data-id-product='12'><div class='product-title'><a href='/es/12.html'>Scott Lumen 900</a></div>"
        "<div class='product-price-and-shipping'><span class='product-price' content='4300.00'>4.300,00 €</span></div></article>",
        "html.parser",
    )
    sf_p3 = BeautifulSoup(
        "<article class='product-miniature' data-id-product='13'><div class='product-title'><a href='/es/13.html'>Otra</a></div>"
        "<div class='product-price-and-shipping'><span class='product-price' content='4900.00'>4.900,00 €</span></div></article>",
        "html.parser",
    )
    with patch.object(sc_sf, "sopa", side_effect=[sf_p1, sf_p2_over, sf_p3]) as m_sf:
        sf_bicis = sc_sf.extraer_bicicletas()
    assert m_sf.call_count == 2 and len(sf_bicis) == 2

    es_p1 = BeautifulSoup(
        "<article class='card'><a class='card-link' data-product-id='21' href='/e/21/'></a>"
        "<h4 class='card-title'><a href='/e/21/'>Orbea Rise M20</a></h4><span class='price red'>3.500,00€</span></article>",
        "html.parser",
    )
    es_p2 = BeautifulSoup(
        "<article class='card'><a class='card-link' data-product-id='22' href='/e/22/'></a>"
        "<h4 class='card-title'><a href='/e/22/'>Scott Lumen 910</a></h4><span class='price price--withTax'>4.100,00€</span></article>",
        "html.parser",
    )
    es_p3_over = BeautifulSoup(
        "<article class='card'><a class='card-link' data-product-id='23' href='/e/23/'></a>"
        "<h4 class='card-title'><a href='/e/23/'>Scott Lumen SL</a></h4><span class='price price--withTax'>4.600,00€</span></article>",
        "html.parser",
    )
    with patch.object(sc_es, "sopa", side_effect=[es_p1, es_p2, es_p3_over]) as m_es:
        es_bicis = sc_es.extraer_bicicletas()
    assert m_es.call_count == 3 and len(es_bicis) == 3

    # Queries Wallapop Light e-MTB priorizadas (BH al final)
    qs = cfg.WALLAPOP_UNICORN_QUERIES
    for q in ("Specialized Levo SL", "Trek Fuel EXe", "Mondraker Neat", "Lapierre E-Zesty", "Cube AMS Hybrid", "MMR Kaizen", "Amflow PL"):
        assert q in qs, f"Falta query Wallapop: {q}"
    assert qs.index("Orbea Rise") < qs.index("BH iLynx Race")
    assert qs.index("Specialized Levo SL") < qs.index("BH iLynx Trail")

    # Mammoth AJAX precioMaximo >= 4400
    sc_mam = MammothScraper(cfg.SITIOS[3])
    payloads = []
    fake_resp = MagicMock(status_code=200, text="<html></html>")
    with patch("requests.post", side_effect=lambda url, **kw: (payloads.append(kw["json"]), fake_resp)[1]):
        sc_mam._extraer_filtrados_precio()
    assert payloads and int(payloads[0]["precioMaximo"]) >= 4400

    # Buhobike incluye pag 2 XC (3229) con corte temprano ante repetidos
    sc_bu = BuhobikeScraper(cfg.SITIOS[1])
    assert any("3229" in u and "page=2" in u for u in sc_bu.URLS_ADICIONALES)

    # Catálogo distingue Turbo Levo SL Comp Alloy (Aluminio >= 19.5 kg) de Carbon
    b_levo_alu = completar_con_catalogo(
        bici_prueba(titulo="Specialized Turbo Levo SL Comp Alloy 2024", cuadro_material=None, peso_kg=None, bateria_wh=None),
        aplicar_heuristica_peso=False,
    )
    assert b_levo_alu.cuadro_material == "Aluminio" and b_levo_alu.peso_kg >= 19.5


def test_modo_caza_no_respamea_entrada_desde_vigilancia_ni_omite_bajada_beast():
    """S4: Verifica que --modo-caza no reenvíe entradas de vigilancia ya notificadas ni omita bajadas >= 50 € en Beast."""
    from dataclasses import replace
    from pathlib import Path
    import main as m

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp1, \
         tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp2:
        ruta_vig = tmp1.name
        ruta_b6 = tmp2.name

    try:
        # 1. Daily: bici entra desde vigilancia (3400 -> 2950) en pasada 1; pasadas 2 y 3 en --modo-caza sin cambios = 0 spam
        vdb = BaseDatos(ruta_vig)
        b_old = bici_prueba(
            sitio="Bike Ocasión", bici_id="bo-vig-reg", titulo="Scott Lumen eRIDE 910",
            precio=3400.0, pvp_original=5000.0, km=600, peso_kg=16.5, bateria_wh=540, suspension_trasera="si",
        )
        vdb.registrar_en_catalogo(b_old)
        b_drop = replace(b_old, precio=2950.0)
        envios_daily = []

        def fake_rec(db_arg, forzar_envio=False, telemetria=None):
            db_arg.registrar_en_catalogo(b_drop)
            if telemetria is not None:
                telemetria["conteo_por_portal"] = {"Bike Ocasión": 1}
                telemetria["total_procesadas"] = 1
                telemetria["black_friday_pool"] = []
                telemetria["black_friday_respaldo_pool"] = []
                telemetria["black_friday_suplemento_pool"] = []
                telemetria["sniper_pool"] = []
            return [(b_drop, 8.8, "Perito OK")]

        with patch.object(cfg, "TELEGRAM_BOT_TOKEN", "t1"), \
             patch.object(cfg, "TELEGRAM_CHAT_ID", "c1"), \
             patch.object(cfg, "TELEGRAM_BOT_TOKEN_BLACK_FRIDAY", ""), \
             patch("main.BaseDatos", return_value=vdb), \
             patch("main._recolectar_oportunidades", side_effect=fake_rec), \
             patch("main.exportar_radar_mercado_md", return_value=Path(ruta_vig).with_suffix(".md")), \
             patch("main.enviar", side_effect=lambda b, *a, **kw: envios_daily.append(b.bici_id) or True), \
             patch("main.enviar_black_friday", return_value=True), \
             patch("main.enviar_informe_respaldo_black_friday", return_value=True), \
             patch("main.enviar_alerta_sniper", return_value=True), \
             patch("main.enviar_heartbeat", return_value=True), \
             patch("main.enviar_heartbeat_black_friday", return_value=True):
            m.ejecutar_busqueda(modo_caza=False)
            m.ejecutar_busqueda(modo_caza=True)
            m.ejecutar_busqueda(modo_caza=True)

        assert envios_daily == ["bo-vig-reg"], f"Spam detectado en vigilancia --modo-caza: {envios_daily}"

        # 2. Beast con >= 6 ítems cuando el #1 baja >= 50 €: debe incluir la rebajada y no respamear después
        b6db = BaseDatos(ruta_b6)
        items6 = [
            (bici_prueba(
                sitio="Mammoth", bici_id=f"reg-b-{i}", titulo=f"Wilier Urta Hybrid {i}",
                precio=3500.0, pvp_original=4900.0, km=0, peso_kg=16.4, bateria_wh=540, suspension_trasera="si",
            ), 28.6, 8.0, "Respaldo")
            for i in range(1, 7)
        ]
        envios_beast = []
        with patch.object(cfg, "TELEGRAM_BOT_TOKEN_BLACK_FRIDAY", "t2"), \
             patch.object(cfg, "TELEGRAM_CHAT_ID_BLACK_FRIDAY", "c2"), \
             patch("main.enviar_informe_respaldo_black_friday", side_effect=lambda its, **kw: envios_beast.append(([x[0].bici_id for x in its], kw.get("silencioso"))) or True):
            ex1, ex2, ex3 = {}, {}, {}
            m._despachar_alertas_black_friday(b6db, [], bf_respaldo_pool=items6, estado_extra=ex1, modo_caza=False)
            items6_drop = [(replace(items6[0][0], precio=3300.0), 32.7, 8.0, "Respaldo")] + items6[1:]
            m._despachar_alertas_black_friday(b6db, [], bf_respaldo_pool=items6_drop, estado_beast_previo=ex1["beast_estado"], estado_extra=ex2, modo_caza=True)
            m._despachar_alertas_black_friday(b6db, [], bf_respaldo_pool=items6_drop, estado_beast_previo=ex2.get("beast_estado", ex1["beast_estado"]), estado_extra=ex3, modo_caza=True)

        assert len(envios_beast) == 2, f"Debe enviar exactamente 2 veces (inicial y bajada), obtenido: {envios_beast}"
        assert "reg-b-1" in envios_beast[1][0], f"La bici rebajada debe notificarse en la pasada de bajada: {envios_beast}"
        assert envios_beast[1][1] is False, "La bajada en --modo-caza no debe silenciarse como rotación sin cambios"
    finally:
        for p in (ruta_vig, ruta_b6, str(Path(ruta_vig).with_suffix(".md"))):
            if os.path.exists(p):
                os.unlink(p)


def test_sniper_no_filtra_clon_wallapop_en_segunda_pasada_cross_bucket():
    """S3/S4: Un clon de Wallapop en sniper_ocasion_pre no debe dispararse en la 2ª pasada tras enviarse la tienda."""
    from pathlib import Path
    import main as m

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        ruta_db = tmp.name

    try:
        db = BaseDatos(ruta_db)
        b_tienda = bici_prueba(
            sitio="Buhobike", bici_id="bu-cb-1", titulo="Orbea Rise M10 2025 Carbon",
            precio=3350.0, pvp_original=6500.0, km=0, peso_kg=18.3, bateria_wh=540,
            modalidad="Trail", recorrido_mm=140, suspension_trasera="si",
        )
        b_wal = bici_prueba(
            sitio="Wallapop", bici_id="wa-cb-1", titulo="Orbea Rise M10 2025 Carbon",
            precio=3360.0, pvp_original=6500.0, km=800, peso_kg=18.3, bateria_wh=540,
            modalidad="Trail", recorrido_mm=140, suspension_trasera="si", garantia_anos=0,
        )
        sniper_envios = []

        def fake_scrape(sitio):
            if sitio.nombre == "Buhobike":
                return [b_tienda]
            if sitio.nombre == "Wallapop":
                return [b_wal]
            return []

        with patch("main.BaseDatos", return_value=db), \
             patch("main._scrapear_sitio", side_effect=fake_scrape), \
             patch("main.enriquecer_y_valorar_bici", side_effect=lambda b: (b, 8.0, "ok")), \
             patch("main.exportar_radar_mercado_md", return_value=Path(ruta_db).with_suffix(".md")), \
             patch("main.enviar", return_value=True), \
             patch("main.enviar_black_friday", return_value=True), \
             patch("main.enviar_informe_respaldo_black_friday", return_value=True), \
             patch("main.enviar_heartbeat", return_value=True), \
             patch("main.enviar_heartbeat_black_friday", return_value=True), \
             patch("main.enviar_alerta_sniper", side_effect=lambda *a, **kw: sniper_envios.append(((kw.get("bici") or a[0]).sitio, (kw.get("bici") or a[0]).bici_id)) or True):
            m.ejecutar_busqueda(modo_caza=False)
            m.ejecutar_busqueda(modo_caza=True)

        assert sniper_envios == [("Buhobike", "bu-cb-1")], f"Clon Wallapop filtrado en 2ª pasada: {sniper_envios}"
    finally:
        for p in (ruta_db, str(Path(ruta_db).with_suffix(".md"))):
            if os.path.exists(p):
                os.unlink(p)


def test_umbrales_borde_bh_sniper_cache_y_lock():
    """S2/S3/S4: Bordes numéricos (BH irrechazable, badge redondeo, Sniper T3 149/150 €, cache_precio no-leak)."""
    from dataclasses import replace
    from evaluator import es_bh_irrechazable, evaluar_chollo_sniper

    bh_ok = bici_prueba(
        sitio="Mammoth", bici_id="bh-b1", titulo="BH iLynx Race Carbon 8.2",
        precio=2900.0, pvp_original=5273.0, km=0, peso_kg=19.0, bateria_wh=540,
        cuadro_material="Carbono", suspension_trasera="si",
    )
    assert es_bh_irrechazable(bh_ok, dto_pvp=45.0) is True
    assert es_bh_irrechazable(bh_ok, dto_pvp=44.9) is False
    assert es_bh_irrechazable(replace(bh_ok, precio=2901.0), dto_pvp=45.0) is False
    assert es_bh_irrechazable(replace(bh_ok, precio=3100.0), dto_pvp=50.0) is True
    assert es_bh_irrechazable(replace(bh_ok, precio=3100.0), dto_pvp=49.9) is False
    assert es_bh_irrechazable(replace(bh_ok, precio=3101.0), dto_pvp=50.0) is False
    assert es_bh_irrechazable(replace(bh_ok, peso_kg=19.1), dto_pvp=55.0) is False

    # Coherencia de redondeo entre prioridad_marca (44.97% -> 45.0%) y badge en formatear_mensaje
    bh_round = bici_prueba(
        sitio="Mammoth", bici_id="bh-round", titulo="BH iLynx Race Carbon 8.2",
        precio=2900.0, pvp_original=5270.0, km=0, peso_kg=18.5, bateria_wh=540,
        cuadro_material="Carbono", suspension_trasera="si",
    )
    assert es_bh_irrechazable(bh_round) is True
    msg_bh_r = formatear_mensaje(bh_round, 8.5, "OK")
    assert "[🔥 BH IRRECHAZABLE]" in msg_bh_r and "[2º plano BH]" not in msg_bh_r

    # Sniper T3 Bajada Flash exacto 149 vs 150 €
    b_fl = bici_prueba(
        sitio="Wallapop", bici_id="wa-fl", titulo="Orbea Rise H20",
        precio=3350.0, pvp_original=None, km=1200, peso_kg=18.5, bateria_wh=540,
        cuadro_material="Aluminio", suspension_trasera="si",
    )
    assert evaluar_chollo_sniper(b_fl, 8.0, precio_previo=3500.0)[0] is True
    assert evaluar_chollo_sniper(b_fl, 8.0, precio_previo=3499.0)[0] is False

    # _aplicar_detalle no filtra metadata cache_precio sobre Bicicleta
    b_clean = _aplicar_detalle(bici_prueba(talla=None), {"talla": "M", "cache_ts": 1700000000, "cache_precio": 2500.0})
    assert b_clean.talla == "M" and not hasattr(b_clean, "cache_precio")


def test_auditoria_27nov_modelos_2027_full_power_y_focus_sam():
    """TODO 3 (27/11): Bloquea modelos 2026/2027 Full Power/Enduro detectados en vivo (Megamo Ryal/Reason Air, Merida ETMO/eOne-Eighty, Focus Sam, Raymon railray)."""
    from evaluator import es_full_power_o_pesada, pasa_prefiltro_respaldo_black_friday

    modelos_fp = (
        ("Sanferbike", "Bicicleta eléctrica MEGAMO Ryal 10 2027"),
        ("Buhobike", "MEGAMO REASON AIR 05 29 T-M"),
        ("Buhobike", "MERIDA ETMO 500 PRO 2026 BICICLETA ELÉCTRICA TRAIL"),
        ("Buhobike", "MERIDA EONE EIGHTY 700 2025 BICICLETA ELÉCTRICA ENDURO"),
        ("Upway", "Focus Sam 26.7"),
        ("Upway", "Raymon railray 180 Pro"),
    )
    for sitio, titulo in modelos_fp:
        b = bici_prueba(
            sitio=sitio,
            bici_id=f"fp-27nov-{titulo[:10]}",
            titulo=titulo,
            precio=3599.0,
            pvp_original=5999.0,
            km=0 if sitio in ("Sanferbike", "Buhobike") else 800,
            peso_kg=None,
            bateria_wh=800,
            motor=None,
            modalidad=None,
            recorrido_mm=None,
            suspension_trasera="si",
        )
        es_fp, _ = es_full_power_o_pesada(b)
        assert es_fp is True, f"Debió bloquear Full Power/Enduro: {titulo}"
        if sitio in ("Sanferbike", "Buhobike"):
            ok_resp, _ = pasa_prefiltro_respaldo_black_friday(b)
            assert ok_resp is False, f"Debió bloquear respaldo Beast para {titulo}"

        b_cat = completar_con_catalogo(b, aplicar_heuristica_peso=False)
        assert b_cat.peso_kg is not None and b_cat.peso_kg >= 21.0, f"Falta peso >= 21 kg en CATALOGO_EMTB para {titulo}: {b_cat.peso_kg}"

    # No romper excepciones ligeras reales
    for titulo_ok in ("Orbea Rise M20 2025", "Amflow PL Carbon 2025", "Cannondale Moterra Neo SL 2"):
        b_ok = bici_prueba(sitio="Mammoth", titulo=titulo_ok, precio=3499.0, km=0, motor=None, peso_kg=None, bateria_wh=600, suspension_trasera="si")
        assert es_full_power_o_pesada(b_ok)[0] is False, f"Falso positivo Full Power en ligera: {titulo_ok}"


def test_prestashop_bicimarket_colores_y_boton_no_disponible():
    """Valida bloqueo de button.add-to-cart 'No disponible' y chequeo color x M en PrestaShop."""
    from bs4 import BeautifulSoup
    from scrapers.enriquecedor_web import (
        _extraer_disponibilidad_ficha,
        _extraer_desde_ficha_sitio,
        _variante_ps_m_en_stock,
    )

    # 1. _extraer_disponibilidad_ficha detecta button.add-to-cart 'No disponible' / disabled / clase / input
    html_no_disp_sin_attr = """
    <html><body><main>
      <span id="product-availability">Envío de 2 a 6 días</span>
      <button class="btn btn-primary add-to-cart">No disponible</button>
    </main></body></html>
    """
    soup_no_disp = BeautifulSoup(html_no_disp_sin_attr, "html.parser")
    assert _extraer_disponibilidad_ficha(soup_no_disp, soup_no_disp.get_text(" ", strip=True)) is False

    html_btn_disabled = """
    <html><body><main>
      <button class="btn btn-primary add-to-cart" disabled="disabled">Añadir al carrito</button>
    </main></body></html>
    """
    soup_dis = BeautifulSoup(html_btn_disabled, "html.parser")
    assert _extraer_disponibilidad_ficha(soup_dis, soup_dis.get_text(" ", strip=True)) is False

    soup_cls_dis = BeautifulSoup("<main><button class='add-to-cart disabled'>Comprar</button></main>", "html.parser")
    assert _extraer_disponibilidad_ficha(soup_cls_dis, "Comprar") is False

    soup_inp_no = BeautifulSoup("<main><input type='submit' data-button-action='add-to-cart' value='No disponible'/></main>", "html.parser")
    assert _extraer_disponibilidad_ficha(soup_inp_no, "") is False

    html_btn_ok = """
    <html><body><main>
      <button class="btn btn-primary add-to-cart">Comprar ahora</button>
    </main></body></html>
    """
    soup_ok = BeautifulSoup(html_btn_ok, "html.parser")
    assert _extraer_disponibilidad_ficha(soup_ok, soup_ok.get_text(" ", strip=True)) is True
    assert _extraer_disponibilidad_ficha(BeautifulSoup("<main><p>Sin botón</p></main>", "html.parser"), "Sin botón") is True

    # 1b. Regresión carrusel relacionados: un botón activo en carrusel NO enmascara un formulario principal agotado,
    #     y _variante_ps_m_en_stock rechaza JSON vacío, fallback a talla L y m_val con comillas.
    html_carrusel = """
    <html><body>
      <form id="add-to-cart-or-refresh">
        <div class="product-variants-item"><span class="control-label">Tallas</span><ul>
          <li><input type="radio" name="group[2]" value="20" checked="checked"/><span>M</span></li>
        </ul></div>
        <button class="btn btn-primary add-to-cart">No disponible</button>
      </form>
      <div class="related-products"><button class="btn btn-primary add-to-cart">Comprar ahora</button></div>
    </body></html>
    """
    soup_car = BeautifulSoup(html_carrusel, "html.parser")
    assert _extraer_disponibilidad_ficha(soup_car, soup_car.get_text(" ", strip=True)) is False
    assert _variante_ps_m_en_stock({}, "20") is False
    assert _variante_ps_m_en_stock({
        "product_variants": (
            "<div><input type='radio' name='group[2]' value='20'/><span>M</span>"
            "<input type='radio' name='group[2]' value='21' checked='checked'/><span>L</span></div>"
        ),
        "product_add_to_cart": "<button class='add-to-cart'>Comprar ahora</button>",
    }, "20") is False
    assert _variante_ps_m_en_stock({
        "product_variants": "<div><input type='radio' name='group[2]' value=\"20'x\" checked='checked'/><span>M</span></div>",
        "product_add_to_cart": "<button class='add-to-cart'>Comprar ahora</button>",
    }, "20'x") is True

    # 2. Bicimarket 54681-like: ningún color tiene talla M disponible (incl. carrusel con 'Comprar ahora')
    html_bm_54681 = """
    <html><body><main><h1>BH iLynx Trail Carbon 8.7</h1>
      <p>Motor BH 2EXMAG 540Wh. Recorrido 150 mm. Cuadro Carbono.</p>
      <form id="add-to-cart-or-refresh" action="https://www.bicimarket.com/es/carrito">
        <input type="hidden" name="token" value="tok123"/>
        <input type="hidden" name="id_product" value="54681"/>
        <div class="product-variants">
          <div class="product-variants-item grupo-1">
            <span class="control-label">Colores</span>
            <ul>
              <li class="input-container"><input class="input-color" type="radio" name="group[1]" value="2" checked="checked"/><span class="sr-only">rojo</span></li>
              <li class="input-container"><input class="input-color" type="radio" name="group[1]" value="8"/><span class="sr-only">negro</span></li>
            </ul>
          </div>
          <div class="product-variants-item grupo-2">
            <span class="control-label">Tallas</span>
            <ul>
              <li class="input-container"><input class="input-radio disabled" type="radio" name="group[2]" value="20"/><span class="radio-label">M</span></li>
              <li class="input-container"><input class="input-radio" type="radio" name="group[2]" value="21" checked="checked"/><span class="radio-label">L</span></li>
            </ul>
          </div>
        </div>
        <button class="btn btn-primary add-to-cart">No disponible</button>
      </form>
      <div class="related-products"><button class="btn btn-primary add-to-cart">Comprar ahora</button></div>
    </main></body></html>
    """

    def _ajax_sin_stock_m(_url, payload):
        return {
            "product_variants": (
                "<div class='product-variants-item grupo-2'><ul>"
                "<li class='input-container'><input class='input-radio' type='radio' name='group[2]' value='20' checked='checked'/><span>M</span></li>"
                "<li class='input-container'><input class='input-radio' type='radio' name='group[2]' value='21'/><span>L</span></li>"
                "</ul></div>"
            ),
            "product_add_to_cart": "<button class='btn btn-primary add-to-cart' disabled>No disponible</button>",
        }

    mem_cache_1 = {}
    with patch("scrapers.enriquecedor_web._buscar_en_cache", side_effect=lambda k: mem_cache_1.get(k)), \
         patch("scrapers.enriquecedor_web._guardar_en_cache", side_effect=lambda k, v: mem_cache_1.__setitem__(k, v)), \
         patch("scrapers.enriquecedor_web.SCRAPLING_AVAILABLE", True), \
         patch("scrapers.enriquecedor_web.Fetcher.get", return_value=MagicMock(status=200, html_content=html_bm_54681)), \
         patch("scrapers.enriquecedor_web._post_prestashop_refresh", side_effect=_ajax_sin_stock_m):
        det_54681 = _extraer_desde_ficha_sitio("https://www.bicimarket.com/es/54681.html", "Bicimarket", km_ya_conocido=True, precio_actual=3499.0)
        assert det_54681.get("talla") == "L"

    # Si solo existe M y ningún color la tiene comprable, disponible debe ser False
    html_solo_m = html_bm_54681.replace(
        '<li class="input-container"><input class="input-radio" type="radio" name="group[2]" value="21" checked="checked"/><span class="radio-label">L</span></li>',
        "",
    )
    mem_cache_1b = {}
    with patch("scrapers.enriquecedor_web._buscar_en_cache", side_effect=lambda k: mem_cache_1b.get(k)), \
         patch("scrapers.enriquecedor_web._guardar_en_cache", side_effect=lambda k, v: mem_cache_1b.__setitem__(k, v)), \
         patch("scrapers.enriquecedor_web.SCRAPLING_AVAILABLE", True), \
         patch("scrapers.enriquecedor_web.Fetcher.get", return_value=MagicMock(status=200, html_content=html_solo_m)), \
         patch("scrapers.enriquecedor_web._post_prestashop_refresh", side_effect=_ajax_sin_stock_m):
        det_solo_m = _extraer_desde_ficha_sitio("https://www.bicimarket.com/es/54681b.html", "Bicimarket", km_ya_conocido=True, precio_actual=3499.0)
        assert det_solo_m.get("disponible") is False

    # 3. Bicimarket 54682 / 58720-like: color por defecto (negro) sin M ni stock (#product-availability Agotado + btn No disponible),
    #    pero color secundario (rojo) SÍ tiene M ('Comprar ahora') -> rescata talla M y disponible != False
    html_bm_otro_color = (
        html_bm_54681.replace('value="54681"', 'value="54682"')
        .replace('value="2" checked="checked"', 'value="2"')
        .replace('value="8"/>', 'value="8" checked="checked"/><span id="product-availability">Producto agotado</span>')
    )

    def _ajax_rojo_ok(_url, payload):
        if payload.get("group[1]") == "2":  # rojo
            return {
                "product_variants": (
                    "<div class='product-variants-item grupo-2'><ul>"
                    "<li class='input-container'><input class='input-radio' type='radio' name='group[2]' value='20' checked='checked'/><span>M</span></li>"
                    "<li class='input-container'><input class='input-radio' type='radio' name='group[2]' value='21'/><span>L</span></li>"
                    "</ul></div>"
                ),
                "product_add_to_cart": "<button class='btn btn-primary add-to-cart'>Comprar ahora</button>",
            }
        return _ajax_sin_stock_m(_url, payload)

    mem_cache_2 = {}
    with patch("scrapers.enriquecedor_web._buscar_en_cache", side_effect=lambda k: mem_cache_2.get(k)), \
         patch("scrapers.enriquecedor_web._guardar_en_cache", side_effect=lambda k, v: mem_cache_2.__setitem__(k, v)), \
         patch("scrapers.enriquecedor_web.SCRAPLING_AVAILABLE", True), \
         patch("scrapers.enriquecedor_web.Fetcher.get", return_value=MagicMock(status=200, html_content=html_bm_otro_color)), \
         patch("scrapers.enriquecedor_web._post_prestashop_refresh", side_effect=_ajax_rojo_ok):
        det_54682 = _extraer_desde_ficha_sitio("https://www.bicimarket.com/es/54682.html", "Bicimarket", km_ya_conocido=True, precio_actual=3999.0)
        assert det_54682.get("talla") == "M" and det_54682.get("disponible") is not False

    # 4. Fabregues allow_oosp: aunque product_add_to_cart diga 'Añadir al carrito', attribute-not-in-stock sigue excluyendo MD
    html_fab_oosp = """
    <html><body><main><h1>BH iLynx Trail 8.0</h1>
      <form id="add-to-cart-or-refresh" action="https://fabreguesbicicletas.com/es/carrito">
        <input type="hidden" name="token" value="tokf"/>
        <input type="hidden" name="id_product" value="682746"/>
        <div class="product-variants">
          <div class="product-variants-item"><span class="control-label">Colores</span><ul>
            <li class="input-container"><input class="input-color" type="radio" name="group[6]" value="1" checked="checked"/><span>NEGRO</span></li>
            <li class="input-container"><input class="input-color" type="radio" name="group[6]" value="2"/><span>ROJO</span></li>
          </ul></div>
          <div class="product-variants-item"><span class="control-label">Talla</span><ul>
            <li class="input-container attribute-not-in-stock"><input class="input-radio" type="radio" name="group[4]" value="130"/><span>MD</span></li>
            <li class="input-container"><input class="input-radio" type="radio" name="group[4]" value="131" checked="checked"/><span>LA</span></li>
          </ul></div>
        </div>
        <button class="btn btn-primary add-to-cart">Añadir al carrito</button>
      </form>
    </main></body></html>
    """

    def _ajax_fab_oosp(_url, payload):
        return {
            "product_variants": (
                "<div class='product-variants-item'><ul>"
                "<li class='input-container attribute-not-in-stock'><input class='input-radio' type='radio' name='group[4]' value='130' checked='checked'/><span>MD</span></li>"
                "<li class='input-container'><input class='input-radio' type='radio' name='group[4]' value='131'/><span>LA</span></li>"
                "</ul></div>"
            ),
            "product_add_to_cart": "<button class='btn btn-primary add-to-cart'>Añadir al carrito</button>",
        }

    mem_cache_3 = {}
    with patch("scrapers.enriquecedor_web._buscar_en_cache", side_effect=lambda k: mem_cache_3.get(k)), \
         patch("scrapers.enriquecedor_web._guardar_en_cache", side_effect=lambda k, v: mem_cache_3.__setitem__(k, v)), \
         patch("scrapers.enriquecedor_web.SCRAPLING_AVAILABLE", True), \
         patch("scrapers.enriquecedor_web.Fetcher.get", return_value=MagicMock(status=200, html_content=html_fab_oosp)), \
         patch("scrapers.enriquecedor_web._post_prestashop_refresh", side_effect=_ajax_fab_oosp):
        det_fab = _extraer_desde_ficha_sitio("https://fabreguesbicicletas.com/es/682746", "Fabregues", km_ya_conocido=True, precio_actual=3654.0)
        assert det_fab.get("talla") == "L"

    # 5. Fast-path Sanferbike (data-qty-41='0' en color por defecto + btn 'No disponible' pero data-qty-42='2' > 0): 0 Ajax y disponible
    html_sf_qty = html_bm_54681.replace('value="20"/>', 'value="20" data-qty-41="0" data-qty-42="2"/>')
    mem_cache_4 = {}
    with patch("scrapers.enriquecedor_web._buscar_en_cache", side_effect=lambda k: mem_cache_4.get(k)), \
         patch("scrapers.enriquecedor_web._guardar_en_cache", side_effect=lambda k, v: mem_cache_4.__setitem__(k, v)), \
         patch("scrapers.enriquecedor_web.SCRAPLING_AVAILABLE", True), \
         patch("scrapers.enriquecedor_web.Fetcher.get", return_value=MagicMock(status=200, html_content=html_sf_qty)), \
         patch("scrapers.enriquecedor_web._post_prestashop_refresh") as m_post:
        det_sf = _extraer_desde_ficha_sitio("https://www.sanferbike.com/es/123.html", "Sanferbike", km_ya_conocido=True, precio_actual=3524.0)
        assert m_post.call_count == 0 and det_sf.get("talla") == "M" and det_sf.get("disponible") is not False

    # 6. PrestaShop monocolor con talla S agotada seleccionada por defecto (btn 'No disponible') pero M disponible sin marcar,
    #    más fast-path con badge agotado dentro de .related-products sin falsos positivos
    html_monocolor_s = """
    <html><body><main><h1>Orbea Rise SL H30</h1>
      <form id="add-to-cart-or-refresh">
        <div class="product-variants-item"><span class="control-label">Talla</span><ul>
          <li><input class="input-radio disabled" type="radio" name="group[2]" value="19" checked="checked"/><span>S</span></li>
          <li><input class="input-radio" type="radio" name="group[2]" value="20"/><span>M</span></li>
        </ul></div>
        <button class="btn btn-primary add-to-cart" disabled>No disponible</button>
      </form>
      <div class="related-products"><span class="out-of-stock">Agotado</span></div>
    </main></body></html>
    """
    mem_cache_5 = {}
    with patch("scrapers.enriquecedor_web._buscar_en_cache", side_effect=lambda k: mem_cache_5.get(k)), \
         patch("scrapers.enriquecedor_web._guardar_en_cache", side_effect=lambda k, v: mem_cache_5.__setitem__(k, v)), \
         patch("scrapers.enriquecedor_web.SCRAPLING_AVAILABLE", True), \
         patch("scrapers.enriquecedor_web.Fetcher.get", return_value=MagicMock(status=200, html_content=html_monocolor_s)):
        det_mc = _extraer_desde_ficha_sitio("https://www.bicimarket.com/es/monocolor.html", "Bicimarket", km_ya_conocido=True, precio_actual=3524.0)
        assert det_mc.get("talla") == "M" and det_mc.get("disponible") is not False


def test_bloqueo_raymon_durok_full_power():
    """Bloquea Raymon Durok (Enduro/Avinox 24.5 kg) en pre-filtros y catálogo antes de Gemini."""
    from evaluator import (
        es_full_power_o_pesada,
        pasa_filtros_estrictos,
        pasa_prefiltro_black_friday,
        pasa_prefiltro_respaldo_black_friday,
    )
    from gemini_classifier import completar_con_catalogo

    b_durok = bici_prueba(
        sitio="Bicimarket",
        bici_id="bicimarket-61671",
        titulo="Raymon Durok Comp",
        precio=3799.0,
        pvp_original=None,
        km=0,
        peso_kg=None,
        bateria_wh=None,
        motor=None,
        modalidad=None,
        recorrido_mm=None,
        suspension_trasera="si",
    )
    es_fp, _ = es_full_power_o_pesada(b_durok)
    assert es_fp is True, "Debió bloquear Raymon Durok Comp como Full Power/pesada"
    ok_bf, _ = pasa_prefiltro_black_friday(b_durok)
    assert ok_bf is False, "Debió descartar Raymon Durok Comp en pre-filtro Black Friday"
    ok_resp, _ = pasa_prefiltro_respaldo_black_friday(b_durok)
    assert ok_resp is False, "Debió descartar Raymon Durok Comp en pre-filtro respaldo Beast"

    b_durok_rebajada = bici_prueba(
        sitio="Bicimarket",
        bici_id="bicimarket-61671-rebaja",
        titulo="Raymon Durok Comp",
        precio=3299.0,
        pvp_original=None,
        km=0,
        peso_kg=None,
        bateria_wh=None,
        motor=None,
        modalidad=None,
        recorrido_mm=None,
        suspension_trasera="si",
    )
    ok_diario, motivo_diario = pasa_filtros_estrictos(b_durok_rebajada)
    assert ok_diario is False and "Full Power" in motivo_diario, f"Debió descartar Raymon Durok en Diario por Full Power: {ok_diario}, {motivo_diario}"

    b_cat = completar_con_catalogo(b_durok, aplicar_heuristica_peso=False)
    assert b_cat.peso_kg is not None and b_cat.peso_kg >= 21.0, f"Falta peso >= 21 kg en CATALOGO_EMTB: {b_cat.peso_kg}"
    assert b_cat.bateria_wh == 800
    assert b_cat.modalidad == "Enduro"
    assert b_cat.recorrido_mm == 150


def test_bloqueo_olympia_ex900_full_power():
    """Bloquea Olympia EX900 (900 Wh, 24.5 kg) antes de Gemini y completa su catálogo."""
    from evaluator import (
        es_full_power_o_pesada,
        pasa_filtros_estrictos,
        pasa_prefiltro_black_friday,
        pasa_prefiltro_respaldo_black_friday,
    )
    from gemini_classifier import completar_con_catalogo

    for titulo in ("Olympia EX900 Trail", "Olympia Ex 900 Sport"):
        b_ex = bici_prueba(
            sitio="Bike Ocasión",
            bici_id=f"bo-{titulo[:10]}",
            titulo=titulo,
            precio=2543.0,
            pvp_original=None,
            km=200,
            peso_kg=None,
            bateria_wh=900,
            motor="Olympia",
            modalidad=None,
            recorrido_mm=None,
            suspension_trasera="si",
        )
        assert es_full_power_o_pesada(b_ex)[0] is True, f"Debió bloquear {titulo} como Full Power"
        ok_diario, motivo_diario = pasa_filtros_estrictos(b_ex, permitir_trail_respaldo=True)
        assert ok_diario is False and "Full Power" in motivo_diario, f"Debió descartar {titulo} en Diario: {motivo_diario}"
        assert pasa_prefiltro_black_friday(b_ex)[0] is False
        assert pasa_prefiltro_respaldo_black_friday(b_ex)[0] is False

        b_cat = completar_con_catalogo(b_ex, aplicar_heuristica_peso=False)
        assert b_cat.peso_kg is not None and b_cat.peso_kg >= 21.0
        assert b_cat.bateria_wh == 900
        assert b_cat.modalidad == "Trail"
        assert b_cat.recorrido_mm == 150


def test_t1_bicispasaje_scraper():
    """S1: Valida BicispasajeScraper (SITIOS[9], requests directo, PrestaShop y corte de precio)."""
    from scrapers.bicispasaje import BicispasajeScraper
    import main as _main

    assert len(cfg.SITIOS) >= 10 and cfg.SITIOS[9].nombre == "Bicispasaje"
    assert cfg.SITIOS[9].es_tienda_nueva is True and cfg.SITIOS[9].garantia_anos == 3
    assert cfg.es_sitio_tienda_nueva("Bicispasaje") is True
    assert _main.SCRAPERS.get("Bicispasaje") is BicispasajeScraper
    assert BicispasajeScraper.usar_requests_primero is True
    assert "?order=" not in cfg.SITIOS[9].seccion_emtb

    sc = BicispasajeScraper(cfg.SITIOS[9])
    html_p1 = """
    <html><body>
      <article class="product-miniature js-product-miniature" data-id-product="15685">
        <span class="h3 product-title">
          <a href="https://www.bicispasaje.es/es/montana/15685-166187-bicicleta-mmr-kaizen-30-2025.html#/30-colores_todos-rojo/3632-accesorio-sin_extender_powermore/4326-tamano_marco-m_de_170_a_182_m">Bicicleta MMR Kaizen 30 2025</a>
        </span>
        <div class="product-price-and-shipping">
          <span class="price" itemprop="price">2.799,00 €</span>
          <span class="regular-price">5.999,00 €</span>
        </div>
      </article>
      <article class="product-miniature js-product-miniature" data-id-product="99999">
        <ul class="product-flags"><li class="product-flag out-of-stock">Agotado</li></ul>
        <span class="h3 product-title"><a href="/es/montana/99999-agotada.html">Bicicleta Orbea Rise Agotada</a></span>
        <div class="product-price-and-shipping"><span class="price">2.500,00 €</span></div>
      </article>
    </body></html>
    """
    html_p2_cara = """
    <html><body>
      <article class="product-miniature js-product-miniature" data-id-product="22480">
        <span class="h3 product-title"><a href="/es/montana/22480-haibike-lyke.html">Bicicleta Haibike LYKE CF 11</a></span>
        <div class="product-price-and-shipping">
          <span class="price" itemprop="price">4.299,20 €</span>
          <span class="regular-price">8.000,00 €</span>
        </div>
      </article>
    </body></html>
    """
    with patch("scraper_base.obtener_html_requests_simple", side_effect=[html_p1, html_p2_cara]) as m_req, \
         patch("scraper_base.Fetcher.get") as m_f:
        res = sc.extraer_bicicletas()
    assert m_req.call_count == 2 and not m_f.called
    assert len(res) == 2
    kaizen = res[0]
    assert kaizen.bici_id == "bicispasaje-15685" and kaizen.sitio == "Bicispasaje"
    assert kaizen.precio == 2799.0 and kaizen.pvp_original == 5999.0
    assert kaizen.talla is None and kaizen.km == 0 and kaizen.garantia_anos == 3
    assert "#" not in kaizen.url and kaizen.url.endswith("bicicleta-mmr-kaizen-30-2025.html")


def test_t2_prestashop_accesorio_extender_powermore():
    """S2: Resuelve 3er grupo Accesorio (PowerMore +250 Wh), precio/PVP real y fallback POST requests."""
    from scrapers.enriquecedor_web import (
        _extraer_bateria,
        _post_prestashop_refresh,
        enriquecer_bici,
    )

    assert _extraer_bateria("Sin extender Powermore 250 Wh. Batería Bosch 400 Wh") == 400

    # Fallback _post_prestashop_refresh cuando Fetcher.post devuelve status=200 cuerpo vacío
    with patch("scrapers.enriquecedor_web.SCRAPLING_AVAILABLE", True), \
         patch("scrapers.enriquecedor_web.Fetcher.post", return_value=MagicMock(status=200, text="", body=b"", json=MagicMock(side_effect=ValueError("empty")))), \
         patch("scrapers.enriquecedor_web.requests.post", return_value=MagicMock(status_code=200, json=lambda: {"ok": True}, text='{"ok": true}')) as m_rpost:
        assert _post_prestashop_refresh("https://www.bicimarket.com/es/x.html?ajax=1", {"a": "1"}) == {"ok": True}
        assert m_rpost.call_count == 1

    html_kaizen = """
    <html><body><main>
      <h1>Bicicleta MMR Kaizen 30 2025 Peso 19 kg</h1>
      <form id="add-to-cart-or-refresh" action="https://www.bicispasaje.es/es/carro">
        <input type="hidden" name="token" value="tokbp"/>
        <input type="hidden" name="id_product" value="15685"/>
        <div class="product-variants">
          <div class="product-variants-item"><span class="control-label">Color</span><ul>
            <li><input class="input-color" type="radio" name="group[2]" value="626"/><span>Dorado</span></li>
            <li><input class="input-color" type="radio" name="group[2]" value="30" checked="checked"/><span>Rojo</span></li>
          </ul></div>
          <div class="product-variants-item"><span class="control-label">Accesorio</span><ul>
            <li><input class="input-radio" type="radio" name="group[361]" value="3631"/><span>Con extender Powermore 250 Wh extra</span></li>
            <li><input class="input-radio" type="radio" name="group[361]" value="3632" checked="checked"/><span>Sin extender Powermore</span></li>
          </ul></div>
          <div class="product-variants-item"><span class="control-label">Tamaño marco</span><ul>
            <li><input class="input-radio" type="radio" name="group[362]" value="4326" checked="checked"/><span>M (De 1,70 a 1,82 m)</span></li>
            <li><input class="input-radio" type="radio" name="group[362]" value="4327"/><span>L</span></li>
          </ul></div>
        </div>
        <button class="btn btn-primary add-to-cart" type="submit">Añadir al carrito</button>
        <span id="product-availability">Últimas unidades en stock</span>
      </form>
      <div class="product-description">
        Motor Bosch Performance Line SX. Batería de 400 Wh con extender Powermore opcional (400+250= 650 Wh).
        Horquilla Fox Performance 34 140 mm. Cuadro Kaizen Carbon.
      </div>
    </main></body></html>
    """

    def _ajax_ext_ok(_url, payload):
        if payload.get("group[2]") == "30" and payload.get("group[361]") == "3631" and payload.get("group[362]") == "4326":
            return {
                "product_prices": "<span class='regular-price'>7.001,16 €</span><span class='current-price-value'>3.266,59 €</span>",
                "product_details": "<div id='product-details' data-product='{\"price_amount\": 3266.59, \"quantity\": 3}'></div>",
                "product_variants": (
                    "<div class='product-variants-item'><ul>"
                    "<li><input class='input-radio' type='radio' name='group[362]' value='4326' checked='checked'/><span>M</span></li>"
                    "</ul></div>"
                ),
                "product_add_to_cart": "<button class='btn btn-primary add-to-cart'>Añadir al carrito</button><span id='product-availability'>Últimas unidades en stock</span>",
            }
        return {
            "product_variants": "<div class='product-variants-item'><ul><li class='disabled'><input class='input-radio disabled' type='radio' name='group[362]' value='4326' checked='checked'/><span>M</span></li></ul></div>",
            "product_add_to_cart": "<button class='btn btn-primary add-to-cart' disabled>Agotado</button><span id='product-availability'>Agotado</span>",
        }

    b_k = bici_prueba(
        sitio="Bicispasaje",
        bici_id="bicispasaje-15685",
        titulo="Bicicleta MMR Kaizen 30 2025",
        precio=2799.0,
        pvp_original=5999.0,
        url="https://www.bicispasaje.es/es/montana/15685-166187-bicicleta-mmr-kaizen-30-2025.html",
        talla=None, bateria_wh=None, peso_kg=None, km=0, garantia_anos=3,
        cuadro_material=None, suspension_trasera="si", componentes=None, modalidad=None, recorrido_mm=None,
    )
    mem_c1 = {}
    with patch("scrapers.enriquecedor_web._buscar_en_cache", side_effect=lambda k: mem_c1.get(k)), \
         patch("scrapers.enriquecedor_web._guardar_en_cache", side_effect=lambda k, v: mem_c1.__setitem__(k, v)), \
         patch("scrapers.enriquecedor_web.obtener_html_requests_simple", return_value=html_kaizen) as m_get, \
         patch("scrapers.enriquecedor_web.Fetcher.get") as m_fg, \
         patch("scrapers.enriquecedor_web._post_prestashop_refresh", side_effect=_ajax_ext_ok):
        b_out = enriquecer_bici(b_k, url_ficha=b_k.url, usar_duckduckgo=False)
    assert m_get.call_count == 1 and not m_fg.called
    assert b_out.talla == "M"
    assert b_out.range_extender_wh == 250
    assert b_out.bateria_wh == 650
    assert b_out.precio == 3266.59 and b_out.pvp_original == 7001.16

    # Caso agotado con extender -> preserva 2.799 € y 400 Wh sin extender falso
    def _ajax_ext_sin_stock(_url, payload):
        return {
            "product_variants": "<div class='product-variants-item'><ul><li class='disabled'><input class='input-radio disabled' type='radio' name='group[362]' value='4326' checked='checked'/><span>M</span></li></ul></div>",
            "product_add_to_cart": "<button class='btn btn-primary add-to-cart' disabled>Agotado</button><span id='product-availability'>Agotado</span>",
        }

    b_k2 = bici_prueba(
        sitio="Bicispasaje",
        bici_id="bicispasaje-15685-agot",
        titulo="Bicicleta MMR Kaizen 30 2025",
        precio=2799.0,
        pvp_original=5999.0,
        url="https://www.bicispasaje.es/es/montana/15685-agot.html",
        talla=None, bateria_wh=None, peso_kg=None, km=0, garantia_anos=3,
        cuadro_material=None, suspension_trasera="si", componentes=None, modalidad=None, recorrido_mm=None,
    )
    mem_c2 = {}
    with patch("scrapers.enriquecedor_web._buscar_en_cache", side_effect=lambda k: mem_c2.get(k)), \
         patch("scrapers.enriquecedor_web._guardar_en_cache", side_effect=lambda k, v: mem_c2.__setitem__(k, v)), \
         patch("scrapers.enriquecedor_web.obtener_html_requests_simple", return_value=html_kaizen), \
         patch("scrapers.enriquecedor_web._post_prestashop_refresh", side_effect=_ajax_ext_sin_stock):
        b_out2 = enriquecer_bici(b_k2, url_ficha=b_k2.url, usar_duckduckgo=False)
    assert b_out2.talla == "M" and b_out2.range_extender_wh is None and b_out2.bateria_wh == 400
    assert b_out2.precio == 2799.0 and b_out2.pvp_original == 5999.0


def test_s2_prestashop_accesorio_snapback_y_select():
    """S2: Rechaza fallback PrestaShop que revierte Accesorio a Sin extender, soporta <select> y SRAM SX."""
    from bs4 import BeautifulSoup
    from evaluator import extender_estimado_info
    from scrapers.enriquecedor_web import (
        _sondear_variante_extender_ps,
        _variante_ps_m_en_stock,
        enriquecer_bici,
    )

    html_form = """
    <form id="add-to-cart-or-refresh">
      <input type="hidden" name="token" value="tokbp"/>
      <input type="hidden" name="id_product" value="15685"/>
      <div class="product-variants">
        <div class="product-variants-item"><span class="control-label">Color</span><ul>
          <li><input class="input-color" type="radio" name="group[2]" value="30" checked="checked"/><span>Rojo</span></li>
        </ul></div>
        <div class="product-variants-item"><span class="control-label">Accesorio</span>
          <select name="group[361]">
            <option value="3632" selected="selected">Sin extender Powermore</option>
            <option value="3631">Con extender Powermore 250 Wh</option>
          </select>
        </div>
        <div class="product-variants-item"><span class="control-label">Tamaño marco</span><ul>
          <li><input class="input-radio" type="radio" name="group[362]" value="4326" checked="checked"/><span>M (De 1,70 a 1,82 m)</span></li>
        </ul></div>
      </div>
    </form>
    """
    form = BeautifulSoup(html_form, "html.parser").select_one("#add-to-cart-or-refresh")

    # Snap-back: PrestaShop ignora group[361]=3631 y devuelve Sin extender (3632) selected a 2.799 €
    ajax_snapback = {
        "product_prices": "<span class='current-price-value'>2.799,00 €</span>",
        "product_details": "<div id='product-details' data-product='{\"price_amount\": 2799.0, \"quantity\": 2}'></div>",
        "product_variants": (
            "<div class='product-variants-item'>"
            "<select name='group[361]'>"
            "<option value='3632' selected='selected'>Sin extender Powermore</option>"
            "<option value='3631'>Con extender Powermore 250 Wh</option>"
            "</select>"
            "<ul><li><input class='input-radio' type='radio' name='group[362]' value='4326' checked='checked'/><span>M</span></li></ul>"
            "</div>"
        ),
        "product_add_to_cart": "<button class='btn add-to-cart'>Añadir al carrito</button>",
    }
    with patch("scrapers.enriquecedor_web._post_prestashop_refresh", return_value=ajax_snapback):
        assert _sondear_variante_extender_ps("https://www.bicispasaje.es/es/15685.html", form, 400) is None

    # Snap-back en radios (<input>) también se rechaza
    ajax_snapback_radio = {
        **ajax_snapback,
        "product_variants": (
            "<div class='product-variants-item'>"
            "<ul>"
            "<li><input type='radio' name='group[361]' value='3632' checked='checked'/><span>Sin extender</span></li>"
            "<li><input type='radio' name='group[361]' value='3631'/><span>Con extender Powermore 250 Wh</span></li>"
            "</ul>"
            "<ul><li><input class='input-radio' type='radio' name='group[362]' value='4326' checked='checked'/><span>M</span></li></ul>"
            "</div>"
        ),
    }
    with patch("scrapers.enriquecedor_web._post_prestashop_refresh", return_value=ajax_snapback_radio):
        assert _sondear_variante_extender_ps("https://www.bicispasaje.es/es/15685.html", form, 400) is None

    # Variante M en <select> también soportada por _variante_ps_m_en_stock
    ajax_select_m = {
        "product_variants": "<select name='group[1]'><option value='20' selected='selected'>M</option></select>",
        "product_add_to_cart": "<button class='btn add-to-cart'>Añadir</button>",
    }
    assert _variante_ps_m_en_stock(ajax_select_m, "20") is True

    # Si Sin extender está agotado en M pero Con extender +250 Wh tiene stock en M, se rescata
    html_solo_con_ext = """
    <html><body>
      <h1>Bicicleta MMR Kaizen 30 2025</h1>
      <p>Motor Bosch Performance Line SX, batería 400 Wh, peso 19 kg, Trail 140 mm doble suspensión.</p>
      <form id="add-to-cart-or-refresh">
        <input type="hidden" name="token" value="tokbp"/>
        <input type="hidden" name="id_product" value="15685"/>
        <div class="product-variants">
          <div class="product-variants-item"><span class="control-label">Color</span><ul>
            <li><input class="input-color" type="radio" name="group[2]" value="30" checked="checked"/><span>Rojo</span></li>
          </ul></div>
          <div class="product-variants-item"><span class="control-label">Accesorio</span><ul>
            <li><input class="input-radio" type="radio" name="group[361]" value="3632" checked="checked"/><span>Sin extender Powermore</span></li>
            <li><input class="input-radio" type="radio" name="group[361]" value="3631"/><span>Con extender Powermore</span></li>
          </ul></div>
          <div class="product-variants-item"><span class="control-label">Tamaño marco</span><ul>
            <li><input class="input-radio" type="radio" name="group[362]" value="4326" checked="checked"/><span>M (De 1,70 a 1,82 m)</span></li>
          </ul></div>
        </div>
        <button class="add-to-cart" disabled>Agotado</button>
      </form>
    </body></html>
    """
    def _ajax_solo_con_ext(_u, payload):
        if payload.get("group[361]") == "3631":
            return {
                "product_prices": "<span class='current-price-value'>3.266,59 €</span><span class='regular-price'>7.001,16 €</span>",
                "product_details": "<div id='product-details' data-product='{\"price_amount\":3266.59,\"quantity\":3}'></div>",
                "product_variants": (
                    "<ul>"
                    "<li><input type='radio' name='group[361]' value='3632'/><span>Sin extender</span></li>"
                    "<li><input type='radio' name='group[361]' value='3631' checked='checked'/><span>Con extender</span></li>"
                    "<li><input type='radio' name='group[362]' value='4326' checked='checked'/><span>M</span></li>"
                    "</ul>"
                ),
                "product_add_to_cart": "<button class='btn add-to-cart'>Añadir al carrito</button>",
            }
        return {
            "product_details": "<div id='product-details' data-product='{\"quantity\":0}'></div>",
            "product_variants": "<ul><li><input type='radio' name='group[362]' value='4326' checked='checked'/><span>M</span></li></ul>",
            "product_add_to_cart": "<button class='btn add-to-cart' disabled>Agotado</button>",
        }

    b_oos_base = bici_prueba(
        sitio="Bicispasaje", bici_id="bp-15685-res", titulo="Bicicleta MMR Kaizen 30 2025",
        precio=2799.0, pvp_original=5999.0, url="https://www.bicispasaje.es/es/15685-res.html",
        talla=None, bateria_wh=None, peso_kg=None, km=0, garantia_anos=3,
        suspension_trasera="si", componentes=None, modalidad=None, recorrido_mm=None,
    )
    mem_c3 = {}
    with patch("scrapers.enriquecedor_web._buscar_en_cache", side_effect=lambda k: mem_c3.get(k)), \
         patch("scrapers.enriquecedor_web._guardar_en_cache", side_effect=lambda k, v: mem_c3.__setitem__(k, v)), \
         patch("scrapers.enriquecedor_web.obtener_html_requests_simple", return_value=html_solo_con_ext), \
         patch("scrapers.enriquecedor_web._post_prestashop_refresh", side_effect=_ajax_solo_con_ext):
        b_res = enriquecer_bici(b_oos_base, url_ficha=b_oos_base.url, usar_duckduckgo=False)
    assert b_res.disponible is True and b_res.talla == "M"
    assert b_res.range_extender_wh == 250 and b_res.bateria_wh == 650 and b_res.precio == 3266.59

    # S3: SRAM SX no debe confundir Fazua con Bosch SX
    b_sram_sx = bici_prueba(titulo="Focus VAM2 SL 8.7 SRAM SX", motor="Fazua Ride 60", bateria_wh=430)
    assert extender_estimado_info(b_sram_sx) == (210, 450, "Fazua")


def test_t3_ampliables_powermore_y_trail_ligeras():
    """S3: Extiende ampliables (Bosch SX +250 Wh / Fazua +210 Wh) a Trail ligeras <=150 mm y valida Beast/Sniper."""
    from evaluator import (
        es_light_ampliable_en_presupuesto,
        es_modelo_trail_o_enduro,
        es_xc_ampliable_en_presupuesto,
        evaluar_chollo_sniper,
        evaluar_oportunidad_black_friday,
        pasa_filtros_estrictos,
        pasa_prefiltro_black_friday,
        pasa_prefiltro_respaldo_black_friday,
    )
    from notifier import formatear_mensaje_black_friday

    b_kaizen_base = bici_prueba(
        sitio="Bicispasaje", bici_id="bp-kaizen30", titulo="Bicicleta MMR Kaizen 30 2025",
        precio=2799.0, pvp_original=5999.0, talla="M", km=0, garantia_anos=3,
        bateria_wh=400, peso_kg=19.0, motor="Bosch Performance Line SX",
        cuadro_material="Carbono", suspension_trasera="si", modalidad="Trail", recorrido_mm=140,
    )
    assert es_modelo_trail_o_enduro(b_kaizen_base) is True
    assert es_xc_ampliable_en_presupuesto(b_kaizen_base, 3500) is False
    assert es_light_ampliable_en_presupuesto(b_kaizen_base, 3500) is True
    assert pasa_filtros_estrictos(b_kaizen_base)[0] is False  # Diario nuevas sigue XC estricto
    assert pasa_prefiltro_black_friday(b_kaizen_base)[0] is True

    b_kaizen_cara = bici_prueba(**{**b_kaizen_base.to_dict(), "precio": 3100.0})
    assert es_light_ampliable_en_presupuesto(b_kaizen_cara, 3500) is False

    b_jam_sl = bici_prueba(
        sitio="Bicispasaje", bici_id="bp-jamsl", titulo="Bicicleta Focus Jam² SL 9.9 2023",
        precio=3500.0, pvp_original=8999.0, talla="M", km=0, garantia_anos=3,
        bateria_wh=430, peso_kg=18.8, motor="Fazua Ride 60",
        cuadro_material="Carbono", suspension_trasera="si", modalidad="Trail", recorrido_mm=150,
    )
    assert es_light_ampliable_en_presupuesto(b_jam_sl, 4000) is True
    assert pasa_prefiltro_respaldo_black_friday(b_jam_sl)[0] is True

    # Rechazar Enduro >= 160 mm o Full Power o peso base >= 19.5 kg con extender
    b_enduro = bici_prueba(**{**b_kaizen_base.to_dict(), "recorrido_mm": 165, "modalidad": "Enduro"})
    assert es_light_ampliable_en_presupuesto(b_enduro, 3500) is False
    b_pesada = bici_prueba(**{**b_kaizen_base.to_dict(), "peso_kg": 19.8})
    assert es_light_ampliable_en_presupuesto(b_pesada, 3500) is False

    # Tras resolver variante PowerMore en T2 -> entra en Beast y Sniper
    b_kaizen_ext = bici_prueba(
        **{
            **b_kaizen_base.to_dict(),
            "precio": 3266.59,
            "pvp_original": 7001.16,
            "bateria_wh": 650,
            "range_extender_wh": 250,
            "bateria_salud_pct": 100,
            "bateria_ciclos": 0,
        }
    )
    ok_bf, nota_bf, dto_bf, _, _ = evaluar_oportunidad_black_friday(b_kaizen_ext)
    assert ok_bf is True and dto_bf > 50.0 and nota_bf >= 7.5
    ok_sn, _ = evaluar_chollo_sniper(b_kaizen_ext, nota=8.5)
    assert ok_sn is True
    from gemini_classifier import _es_excepcion_ligera
    assert _es_excepcion_ligera(b_kaizen_ext) is True

    # Copia dinámica Bosch PowerMore (+250 Wh) vs Fazua (+210 Wh) en formateo BF
    msg_bosch = formatear_mensaje_black_friday(b_kaizen_base, 8.0, 53.3, "NUEVA (0 km)", "DTO")
    assert "+250 Wh" in msg_bosch and "PowerMore" in msg_bosch
    b_vam = bici_prueba(**{**b_jam_sl.to_dict(), "titulo": "Focus VAM2 SL 8.7", "modalidad": "XC / Downcountry", "recorrido_mm": 130, "precio": 2199.0})
    msg_fazua = formatear_mensaje_black_friday(b_vam, 8.5, 62.0, "NUEVA (0 km)", "DTO")
    assert "+210 Wh" in msg_fazua


def test_rotacion_semanal_consecutiva_3_ocasiones_y_retorno():
    """Diario: ante repetición vs semana anterior, rota 3 ocasiones siguientes y al 4.º día vuelve a primeros."""
    import json
    import sqlite3
    from main import ejecutar_busqueda, seleccionar_diario_con_rotacion_semanal
    from notifier import formatear_heartbeat, formatear_mensaje

    # 1. Ciclo completo 5 días con 13 bicis estrictas (3 base + pingpong alt + 9 siguientes)
    fd, ruta_db = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        db = BaseDatos(ruta=ruta_db)

        def _b(bid, sitio, peso=17.5, precio=2400.0):
            return bici_prueba(
                sitio=sitio,
                bici_id=bid,
                titulo=f"Wilier Urta Hybrid {bid}",
                precio=precio,
                peso_kg=peso,
                bateria_wh=540,
                modalidad="XC",
                recorrido_mm=110,
                suspension_trasera="si",
                garantia_anos=0 if sitio == "Wallapop" else 2,
                es_ocasion=True,
            )

        ops = [
            (_b("b0", "Wallapop", 16.5, 2200.0), 9.6, "D"),
            (_b("b1", "Buhobike", 16.8, 2400.0), 9.5, "D"),
            (_b("b2", "Bike Ocasión", 17.0, 2500.0), 9.4, "D"),
            (_b("w-alt", "Wallapop", 17.2, 2450.0), 9.3, "D"),
            (_b("b3", "Wallapop", 17.3, 2550.0), 9.0, "D"),
            (_b("b4", "Wallapop", 17.4, 2600.0), 8.9, "D"),
            (_b("b5", "Wallapop", 17.5, 2650.0), 8.8, "D"),
            (_b("b6", "Wallapop", 17.6, 2700.0), 8.5, "D"),
            (_b("b7", "Wallapop", 17.7, 2750.0), 8.4, "D"),
            (_b("b8", "Wallapop", 17.8, 2800.0), 8.3, "D"),
            (_b("b9", "Wallapop", 17.9, 2850.0), 8.0, "D"),
            (_b("b10", "Wallapop", 18.0, 2900.0), 7.9, "D"),
            (_b("b11", "Wallapop", 18.1, 2950.0), 7.8, "D"),
        ]

        # Sembrar historial de la semana anterior (-7d y -1d) con ping-pong entre [b0,b1,b2] y [w-alt,b1,b2]
        with sqlite3.connect(ruta_db) as conn:
            conn.execute(
                "INSERT INTO analisis_ejecuciones (fecha, top3_ids, enviados_ids, offset_usado, repetido, estado_portales) "
                "VALUES (datetime('now', '-7 days'), ?, ?, 0, 0, ?)",
                (
                    json.dumps(["b0", "b1", "b2"]),
                    json.dumps(["b0", "b1", "b2"]),
                    json.dumps({
                        "Wallapop": {"top1_id": "b0", "enviado_id": "b0", "posicion": 1},
                        "Buhobike": {"top1_id": "b1", "enviado_id": "b1", "posicion": 1},
                        "Bike Ocasión": {"top1_id": "b2", "enviado_id": "b2", "posicion": 1},
                    }),
                ),
            )
            conn.execute(
                "INSERT INTO analisis_ejecuciones (fecha, top3_ids, enviados_ids, offset_usado, repetido, estado_portales) "
                "VALUES (datetime('now', '-1 day'), ?, ?, 0, 1, ?)",
                (
                    json.dumps(["b0", "b1", "b2"]),
                    json.dumps(["w-alt", "b1", "b2"]),
                    json.dumps({
                        "Wallapop": {"top1_id": "b0", "enviado_id": "w-alt", "posicion": 2},
                        "Buhobike": {"top1_id": "b1", "enviado_id": "b1", "posicion": 1},
                        "Bike Ocasión": {"top1_id": "b2", "enviado_id": "b2", "posicion": 1},
                    }),
                ),
            )
            for bid in ("b0", "b1", "b2", "w-alt"):
                conn.execute(
                    "INSERT INTO bicis_enviadas (bici_id, sitio, titulo, precio, url, nota, fecha_envio) "
                    "VALUES (?, 'Wallapop', ?, 2400.0, ?, 9.0, datetime('now', '-2 days'))",
                    (bid, f"Wilier {bid}", f"https://ex/{bid}"),
                )
            conn.commit()

        envios_seq = []
        hbs_seq = []
        with patch("main.BaseDatos", return_value=db), \
             patch("main._recolectar_oportunidades", return_value=ops), \
             patch("main.exportar_radar_mercado_md"), \
             patch("main.enviar", side_effect=lambda b, *a, **kw: envios_seq.append((b.bici_id, dict(kw))) or True), \
             patch("main.enviar_heartbeat", side_effect=lambda r: hbs_seq.append(dict(r)) or True), \
             patch("main.enviar_heartbeat_black_friday"):

            # Ocasión 1 (detecta repetición vs semana anterior): salta ping-pong y pone [b3, b4, b5]
            ejecutar_busqueda(forzar_envio=False)
            assert [x[0] for x in envios_seq] == ["b3", "b4", "b5"]
            assert envios_seq[0][1].get("rotacion_semanal_paso") == 1
            msg_o1 = formatear_mensaje(ops[4][0], 9.0, "D", **envios_seq[0][1])
            assert "ocasión 1/3" in msg_o1.lower()
            assert "Rotación semanal" in formatear_heartbeat(hbs_seq[-1])

            # Ocasión 2 (día siguiente sin cambios): [b6, b7, b8]
            envios_seq.clear()
            ejecutar_busqueda(forzar_envio=False)
            assert [x[0] for x in envios_seq] == ["b6", "b7", "b8"]
            assert envios_seq[0][1].get("rotacion_semanal_paso") == 2

            # Ocasión 3 (tercer día consecutivo): [b9, b10, b11]
            envios_seq.clear()
            ejecutar_busqueda(forzar_envio=False)
            assert [x[0] for x in envios_seq] == ["b9", "b10", "b11"]
            assert envios_seq[0][1].get("rotacion_semanal_paso") == 3

            # Ocasión 4 (el cuarto día no ha cambiado -> vuelven los primeros [b0, b1, b2])
            envios_seq.clear()
            ejecutar_busqueda(forzar_envio=False)
            assert {x[0] for x in envios_seq} == {"b0", "b1", "b2"}
            assert all(x[1].get("rotacion_semanal_retorno") is True for x in envios_seq)
            msg_ret = formatear_mensaje(ops[0][0], 9.6, "D", **envios_seq[0][1])
            assert "primeros puestos" in msg_ret.lower()

            # Ocasión 5 (día siguiente continúa sin cambios -> vuelve a [b3, b4, b5])
            envios_seq.clear()
            ejecutar_busqueda(forzar_envio=False)
            assert [x[0] for x in envios_seq] == ["b3", "b4", "b5"]
            assert envios_seq[0][1].get("rotacion_semanal_paso") == 1

            # Fallo de envío en ocasión 2 no debe avanzar salto ni pisar vistos_ciclo
            envios_seq.clear()
            with patch("main.enviar", return_value=False):
                ejecutar_busqueda(forzar_envio=False)
            ult_fallo = db.obtener_ultimo_analisis()
            assert ult_fallo["estado_portales"]["__diario_rotacion__"]["salto"] == 1

            # Cambio real de mercado (b_nuevo supera a b0) interrumpe el ciclo y vuelve a Base nueva
            b_new = _b("b-new", "Wallapop", 15.9, 2100.0)
            ops_new = [(b_new, 9.9, "Nueva #1")] + ops
            with patch("main._recolectar_oportunidades", return_value=ops_new):
                envios_seq.clear()
                ejecutar_busqueda(forzar_envio=False)
            assert envios_seq[0][0] == "b-new"
            assert all(x[1].get("rotacion_semanal_paso", 0) == 0 for x in envios_seq)

        # 2. Agotamiento antes de 3 pasos con piscina pequeña (solo 7 estrictas + 1 pesada >=21 kg ignorada)
        ops_corto = ops[:3] + ops[4:8] + [
            (bici_prueba(sitio="Wallapop", bici_id="pes-22", titulo="BH Pesada", precio=2500.0, peso_kg=22.5, bateria_wh=600), 4.0, "Pesada")
        ]
        ctx_corto = {
            "top_conjuntos": {frozenset(["b0", "b1", "b2"])},
            "env_conjuntos": {frozenset(["b0", "b1", "b2"])},
            "pingpong_ids_por_firma": {("b0", "b1", "b2"): {"b0", "b1", "b2"}},
            "ids_enviadas_semana": {"b0", "b1", "b2"},
        }
        p1 = seleccionar_diario_con_rotacion_semanal(ops_corto, ultimo_analisis=None, contexto_semana=ctx_corto)
        assert [x["item"][0].bici_id for x in p1["seleccionados"]] == ["b3", "b4", "b5"]
        p2 = seleccionar_diario_con_rotacion_semanal(ops_corto, ultimo_analisis={"estado_portales": p1["estado_portales"]}, contexto_semana=ctx_corto)
        assert [x["item"][0].bici_id for x in p2["seleccionados"]] == ["b6"]  # nunca rellena con pes-22
        p3 = seleccionar_diario_con_rotacion_semanal(ops_corto, ultimo_analisis={"estado_portales": p2["estado_portales"]}, contexto_semana=ctx_corto)
        assert {x["item"][0].bici_id for x in p3["seleccionados"]} == {"b0", "b1", "b2"}
        assert p3["rotacion_semanal_retorno"] is True
    finally:
        try:
            if os.path.exists(ruta_db):
                os.unlink(ruta_db)
        except (PermissionError, OSError):
            pass


def test_rotacion_semanal_regresiones_adversariales():
    """Regresión ODD: portal inactivo en estado_portales, JSON anómalo y paridad seleccionar_por_portal."""
    import json
    import sqlite3
    from main import seleccionar_diario_con_rotacion_semanal, seleccionar_por_portal

    # 1. Risk item 3 (ccd3e12 parity): estricta genérica (<21 kg, <=4.5) debe seguir ganando a respaldo (>=21 kg)
    g1 = bici_prueba(sitio="Wallapop", bici_id="gen-18", titulo="Bici electrica", peso_kg=18.0, garantia_anos=0, es_ocasion=True)
    r1 = bici_prueba(sitio="Wallapop", bici_id="resp-22", titulo="Orbea Rise Heavy", peso_kg=22.5, garantia_anos=0, es_ocasion=True)
    plan_gr = seleccionar_por_portal([(g1, 4.0, "G"), (r1, 4.0, "R")], ultimo_analisis=None)
    assert [x["item"][0].bici_id for x in plan_gr["seleccionados"]] == ["gen-18"]

    # 2. Portal inactivo heredado en estado_portales (ej. Upway) + JSON malformado en DB
    fd, ruta_db = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        db = BaseDatos(ruta=ruta_db)
        ep_con_inactivo = {
            "Wallapop": {"top1_id": "w-top1", "enviado_id": "w-alt", "posicion": 2},
            "Buhobike": {"top1_id": "b-top1", "enviado_id": "b-top1", "posicion": 1},
            "Bike Ocasión": {"top1_id": "bo-top1", "enviado_id": "bo-top1", "posicion": 1},
            "Upway": {"top1_id": "up-stale", "enviado_id": "up-stale", "posicion": 1},
        }
        ep_con_inactivo_2 = {
            "Wallapop": {"top1_id": "w-top1", "enviado_id": "w-top1", "posicion": 1},
            "Buhobike": {"top1_id": "b-top1", "enviado_id": "b-alt", "posicion": 2},
            "Bike Ocasión": {"top1_id": "bo-top1", "enviado_id": "bo-top1", "posicion": 1},
            "Upway": {"top1_id": "up-stale", "enviado_id": "up-stale", "posicion": 1},
        }
        with sqlite3.connect(ruta_db) as conn:
            conn.execute(
                "INSERT INTO analisis_ejecuciones (fecha, top3_ids, enviados_ids, estado_portales) "
                "VALUES (datetime('now', '-2 days'), ?, ?, ?)",
                (json.dumps(["bo-top1", "b-top1", "w-top1"]), json.dumps(["w-alt", "b-top1", "bo-top1"]), json.dumps(ep_con_inactivo)),
            )
            conn.execute(
                "INSERT INTO analisis_ejecuciones (fecha, top3_ids, enviados_ids, estado_portales) "
                "VALUES (datetime('now', '-1 day'), ?, ?, ?)",
                (json.dumps(["bo-top1", "b-top1", "w-top1"]), json.dumps(["w-top1", "b-alt", "bo-top1"]), json.dumps(ep_con_inactivo_2)),
            )
            # Manual --omitir-enviadas y JSON corrupto/tipos inválidos no deben romper ni contaminar ping-pong
            conn.execute(
                "INSERT INTO analisis_ejecuciones (fecha, top3_ids, enviados_ids, estado_portales) "
                "VALUES (datetime('now', '-1 day'), ?, ?, ?)",
                (json.dumps(["man-1", "man-2", "man-3"]), json.dumps(["man-1", "man-2", "man-3"]), json.dumps(ep_con_inactivo_2)),
            )
            conn.execute(
                "INSERT INTO analisis_ejecuciones (fecha, top3_ids, enviados_ids, estado_portales) "
                "VALUES (datetime('now', '-2 days'), ?, ?, ?)",
                (json.dumps({"k": "v"}), "{bad", json.dumps({"__diario_rotacion__": {"salto": "bad"}})),
            )
            conn.commit()

        ctx = db.obtener_contexto_semana_anterior(dias=8)
        firma = ("b-top1", "bo-top1", "w-top1")
        assert firma in ctx["pingpong_ids_por_firma"]
        assert {"w-alt", "b-alt"} <= ctx["pingpong_ids_por_firma"][firma]
        assert ("man-1", "man-2", "man-3") not in ctx["pingpong_ids_por_firma"]

        def _mk(bid, sitio, gar=0):
            return bici_prueba(sitio=sitio, bici_id=bid, titulo=f"Wilier Urta Hybrid {bid}", garantia_anos=gar, es_ocasion=True)

        ops = [
            (_mk("w-top1", "Wallapop"), 9.6, "D"),
            (_mk("bo-top1", "Bike Ocasión", 1), 9.5, "D"),
            (_mk("b-top1", "Buhobike", 2), 9.4, "D"),
            (_mk("w-alt", "Wallapop"), 9.3, "D"),
            (_mk("b-alt", "Buhobike", 2), 9.2, "D"),
            (_mk("sig-1", "Wallapop"), 9.0, "D"),
            (_mk("sig-2", "Wallapop"), 8.9, "D"),
            (_mk("sig-3", "Wallapop"), 8.8, "D"),
        ]
        ult = db.obtener_ultimo_analisis()
        plan = seleccionar_diario_con_rotacion_semanal(ops, ultimo_analisis=ult, contexto_semana=ctx)
        assert plan["rotacion_semanal_paso"] == 1
        assert [x["item"][0].bici_id for x in plan["seleccionados"]] == ["sig-1", "sig-2", "sig-3"]

        # JSON corrupto en ultimo_analisis tampoco debe lanzar excepción
        plan_bad = seleccionar_diario_con_rotacion_semanal(
            ops, ultimo_analisis={"estado_portales": {"__diario_rotacion__": {"salto": "bad"}}}, contexto_semana={}
        )
        assert plan_bad["rotacion_semanal_paso"] == 0
    finally:
        try:
            if os.path.exists(ruta_db):
                os.unlink(ruta_db)
        except (PermissionError, OSError):
            pass


def test_todos_04dic_jarifa_karga_y_sanferbike_failover():
    """TODOs 04/12: bloquea Focus Jarifa² y Wilier Karga antes de Gemini + failover rápido en Sanferbike."""
    from bs4 import BeautifulSoup
    from evaluator import (
        es_full_power_o_pesada,
        evaluar_chollo_sniper,
        pasa_filtros_estrictos,
        pasa_prefiltro_black_friday,
        pasa_prefiltro_respaldo_black_friday,
    )
    from gemini_classifier import completar_con_catalogo
    from scraper_base import es_modelo_no_mtb_doble
    from scrapers.bicispasaje import BicispasajeScraper
    from scrapers.enriquecedor_web import _extraer_desde_ficha_sitio
    from scrapers.sanferbike import SanferbikeScraper

    # 1. Focus Jarifa² (rígida/SUV trekking) bloqueada en scraper y evaluator
    for tit_j, url_j in (
        ("Bicicleta Focus Jarifa² 6.7 2026", "https://www.bicispasaje.es/es/montana/22756-focus-jarifa.html"),
        ("Bicicleta Focus Jarifa² 6.7 X 2026", ""),
        ("Bicicleta Focus Jarifa² 6.8 2024", ""),
    ):
        assert es_modelo_no_mtb_doble(tit_j, url_j) is True, f"Debió bloquear {tit_j}"

    sc_bp = BicispasajeScraper(cfg.SITIOS[9])
    html_bp_jarifa = """
    <html><body>
      <article class="product-miniature">
        <h3 class="product-title"><a href="https://www.bicispasaje.es/es/montana/22756-jarifa.html">Bicicleta Focus Jarifa² 6.7 2026</a></h3>
        <span class="price">2.999,00 €</span>
      </article>
    </body></html>
    """
    jarifa_cards = sc_bp._extraer_de_sopa(
        BeautifulSoup(html_bp_jarifa, "html.parser"), "https://www.bicispasaje.es/es/395-montana"
    )
    assert len(jarifa_cards) == 1 and jarifa_cards[0].suspension_trasera == "no"
    assert pasa_filtros_estrictos(jarifa_cards[0])[0] is False
    assert pasa_prefiltro_black_friday(jarifa_cards[0])[0] is False
    assert pasa_prefiltro_respaldo_black_friday(jarifa_cards[0])[0] is False
    assert evaluar_chollo_sniper(jarifa_cards[0], nota=8.0)[0] is False

    # 2. Wilier Karga Comp (Enduro 160 mm, ~23.5 kg, 720 Wh) bloqueada antes de Gemini + catálogo completo
    b_karga = bici_prueba(
        sitio="Bicispasaje",
        bici_id="bp-karga",
        titulo="Bicicleta Wilier Karga Comp 35 2023",
        precio=3999.93,
        pvp_original=6500.0,
        km=0,
        peso_kg=None,
        bateria_wh=720,
        motor=None,
        modalidad=None,
        recorrido_mm=None,
        suspension_trasera="si",
        garantia_anos=3,
    )
    assert es_full_power_o_pesada(b_karga)[0] is True
    assert pasa_filtros_estrictos(b_karga, permitir_trail_respaldo=True)[0] is False
    assert pasa_prefiltro_black_friday(b_karga)[0] is False
    assert pasa_prefiltro_respaldo_black_friday(b_karga)[0] is False
    assert evaluar_chollo_sniper(b_karga, nota=7.0)[0] is False
    b_karga_cat = completar_con_catalogo(b_karga, aplicar_heuristica_peso=False)
    assert b_karga_cat.peso_kg is not None and b_karga_cat.peso_kg >= 23.0
    assert b_karga_cat.modalidad == "Enduro" and b_karga_cat.recorrido_mm == 160

    # 3. Talla con "De" sin espacio (ej. MMR Kaizen 10: "M (De1,70 m a 1,82 m)")
    assert cfg.normalizar_codigo_talla("M (De1,70 m a 1,82 m)") == "M"

    # 4. Sanferbike failover rápido: 1 intento Fetcher timeout=12 retries=1 y conmuta sesión a StealthyFetcher
    sc_sf = SanferbikeScraper(cfg.SITIOS[5])
    assert sc_sf.timeout_fetcher == 12
    assert sc_sf.reintentos_fetcher == 1
    assert sc_sf.retries_fetcher == 1

    with patch("scraper_base.time.sleep"), \
         patch("scraper_base.Fetcher.get", side_effect=RuntimeError("curl 28 timeout")) as m_fg, \
         patch("scraper_base.StealthyFetcher.fetch", return_value=MagicMock(status=200, html_content="<html>p1</html>")) as m_st:
        h1 = sc_sf.obtener_html("https://www.sanferbike.com/es/bicis?page=1")
        h2 = sc_sf.obtener_html("https://www.sanferbike.com/es/bicis?page=2")
    assert h1 == "<html>p1</html>" and h2 == "<html>p1</html>"
    assert m_fg.call_count == 1
    assert m_fg.call_args.kwargs.get("timeout") == 12
    assert m_fg.call_args.kwargs.get("retries") == 1
    assert m_st.call_count == 2

    # 5. Enriquecedor web: si Fetcher.get lanza timeout en Sanferbike, hace fallback a StealthyFetcher
    html_sf_ficha = "<html><body><h1>Orbea Rise Test</h1><p>Talla M Peso 18,5 kg Batería 540 Wh</p></body></html>"
    mem_sf = {}
    with patch("scrapers.enriquecedor_web._buscar_en_cache", side_effect=lambda k: mem_sf.get(k)), \
         patch("scrapers.enriquecedor_web._guardar_en_cache", side_effect=lambda k, v: mem_sf.__setitem__(k, v)), \
         patch("scrapers.enriquecedor_web.SCRAPLING_AVAILABLE", True), \
         patch("scrapers.enriquecedor_web.Fetcher.get", side_effect=TimeoutError("curl 28")) as m_ef, \
         patch("scrapers.enriquecedor_web.StealthyFetcher.fetch", return_value=MagicMock(status=200, html_content=html_sf_ficha)) as m_es:
        det_sf = _extraer_desde_ficha_sitio("https://www.sanferbike.com/es/rise-test.html", "Sanferbike", km_ya_conocido=True)
    assert m_ef.call_count == 1 and m_es.call_count == 1
    assert m_ef.call_args.kwargs.get("timeout") == 12
    assert m_ef.call_args.kwargs.get("retries") == 1
    assert det_sf.get("peso_kg") == 18.5


def test_regresion_odd_04dic_edge_cases_jarifa_karga_y_stealth():
    """S1/S2/S3/S4: bordes Jarifa2/Karga antes de enriquecer y failover aislado/fallo doble en Scraper/Enriquecedor."""
    from unittest.mock import MagicMock, patch
    from bs4 import BeautifulSoup
    import config as cfg
    import main as mn
    from models import Bicicleta
    from scraper_base import es_modelo_no_mtb_doble
    from evaluator import es_full_power_o_pesada
    from scrapers.sanferbike import SanferbikeScraper
    from scrapers.bicimarket import BicimarketScraper
    from scrapers.enriquecedor_web import _extraer_desde_ficha_sitio, _extraer_tallas_disponibles_ficha

    # S1 + S2: bordes + preservacion de ligeras y corte temprano antes de enriquecer
    assert es_modelo_no_mtb_doble("Focus Jarifa-2 6.8") is True
    assert es_modelo_no_mtb_doble("Focus VAM² SL 8.7") is False
    assert es_modelo_no_mtb_doble("Focus JAM² SL 9.9") is False
    assert es_full_power_o_pesada(Bicicleta(sitio="Bicispasaje", bici_id="k1", titulo="wilier  karga comp", precio=3200.0, url="u"))[0] is True
    assert es_full_power_o_pesada(Bicicleta(sitio="Bicispasaje", bici_id="u1", titulo="Wilier Urta Hybrid XT", precio=3200.0, url="u"))[0] is False

    b_j = Bicicleta(sitio="Bicispasaje", bici_id="bp-jv", titulo="Focus Jarifa² 6.8", precio=3400.0, pvp_original=5500.0, url="https://www.bicispasaje.es/es/jv.html", talla="M", km=0, suspension_trasera="no", bateria_wh=625, garantia_anos=3)
    b_k = Bicicleta(sitio="Bicispasaje", bici_id="bp-kv", titulo="Wilier Karga 2025", precio=3400.0, pvp_original=6500.0, url="https://www.bicispasaje.es/es/kv.html", talla="M", km=0, suspension_trasera="si", bateria_wh=720, garantia_anos=3)
    with patch("main._scrapear_sitio", side_effect=lambda s: [b_j, b_k] if s.nombre == "Bicispasaje" else []), \
         patch("main.enriquecer_y_valorar_bici") as m_enr:
        mn._recolectar_oportunidades(db=MagicMock())
    assert m_enr.call_count == 0

    # S3: aislamiento entre instancias, fallo doble y _extraer_desde_ficha_sitio ante errores dobles
    sitio_sf = next(s for s in cfg.SITIOS if s.nombre == "Sanferbike")
    sitio_bm = next(s for s in cfg.SITIOS if s.nombre == "Bicimarket")
    sf1, sf2 = SanferbikeScraper(sitio_sf), SanferbikeScraper(sitio_sf)
    with patch("scraper_base.time.sleep"), \
         patch("scraper_base.Fetcher.get", side_effect=TimeoutError("t")) as m_fg, \
         patch("scraper_base.StealthyFetcher.fetch", return_value=MagicMock(status=200, html_content="<html>ok</html>")):
        assert sf1.obtener_html("https://www.sanferbike.com/es/p1") == "<html>ok</html>"
        assert sf1.obtener_html("https://www.sanferbike.com/es/p2") == "<html>ok</html>"
        assert sf2.obtener_html("https://www.sanferbike.com/es/p1") == "<html>ok</html>"
    assert sf1._usar_stealth_en_sesion is True and sf2._usar_stealth_en_sesion is True
    assert m_fg.call_count == 2  # 1 intento en sf1 + 1 en sf2 (sf1 p2 salto directo)

    sf3 = SanferbikeScraper(sitio_sf)
    with patch("scraper_base.time.sleep"), \
         patch("scraper_base.Fetcher.get", return_value=MagicMock(status=500, html_content="")), \
         patch("scraper_base.StealthyFetcher.fetch", side_effect=RuntimeError("down")):
        assert sf3.obtener_html("https://www.sanferbike.com/es/p3") is None
    assert sf3._usar_stealth_en_sesion is False

    bm = BicimarketScraper(sitio_bm)
    with patch("scraper_base.time.sleep"), \
         patch("scraper_base.Fetcher.get", return_value=MagicMock(status=403, html_content="")) as m_bm, \
         patch("scraper_base.StealthyFetcher.fetch", return_value=MagicMock(status=200, html_content="<html>bm</html>")):
        assert bm.obtener_html("https://www.bicimarket.com/es/1") == "<html>bm</html>"
    assert m_bm.call_count == 1 and m_bm.call_args.kwargs["timeout"] == 15 and m_bm.call_args.kwargs["retries"] == 1

    with patch("scrapers.enriquecedor_web._buscar_en_cache", return_value=None), \
         patch("scrapers.enriquecedor_web.SCRAPLING_AVAILABLE", True), \
         patch("scrapers.enriquecedor_web.Fetcher.get", side_effect=TimeoutError("t")) as m_ef, \
         patch("scrapers.enriquecedor_web.StealthyFetcher.fetch", side_effect=RuntimeError("st")):
        assert _extraer_desde_ficha_sitio("https://www.sanferbike.com/es/x.html", "Sanferbike", km_ya_conocido=True) == {}
    assert m_ef.call_args.kwargs["timeout"] == 12 and m_ef.call_args.kwargs["retries"] == 1

    # S4: variante PrestaShop sin espacio tras 'De'
    soup_k = BeautifulSoup('<form id="add-to-cart-or-refresh"><div class="product-variants-item"><span class="control-label">Talla</span><ul><li><input type="radio" checked title="M (De1,70 m a 1,82 m)"><span>M (De1,70 m a 1,82 m)</span></li></ul></div></form>', "html.parser")
    assert _extraer_tallas_disponibles_ficha(soup_k) == ("M", True)


def test_higiene_odd_06dic_proxy_session_normalizacion_y_sin_env():
    """TODO #3 (06/12): FetcherSession con proxy, normalizacion tildes/espacios, unificacion Buhobike/Mammoth y suite sin .env."""
    from bs4 import BeautifulSoup
    from evaluator import es_full_power_o_pesada
    from models import Bicicleta
    from scraper_base import BaseScraper, es_modelo_no_mtb_doble, normalizar_texto_busqueda
    from scrapers.buhobike import BuhobikeScraper
    from scrapers.mammoth import MammothScraper
    import scrapling.engines.static as st_static

    # 1. normalizar_texto_busqueda: minúsculas, ²->2, tildes y espacios colapsados
    assert normalizar_texto_busqueda("  Focus   Járifa²   6.8  ") == "focus jarifa2 6.8"
    assert es_modelo_no_mtb_doble("Focus  Járifa²  6.8") is True
    assert es_modelo_no_mtb_doble("Focus  VAM²   SL  8.7") is False
    assert es_full_power_o_pesada(Bicicleta(sitio="Sanferbike", bici_id="k2", titulo="Wilier   Karga   2025", precio=3400.0, url="u"))[0] is True
    assert es_full_power_o_pesada(Bicicleta(sitio="Sanferbike", bici_id="lt2", titulo="Orbea  Rise  LT  H10", precio=3400.0, url="u"))[0] is True
    assert es_full_power_o_pesada(Bicicleta(sitio="Sanferbike", bici_id="jsl", titulo="Focus  JAM²   SL  8.8", precio=3400.0, url="u"))[0] is False

    # 2. FetcherSession con PROXY_LIST: usa context manager (__enter__) sin lanzar AttributeError .get
    class _DummyProxyScraper(BaseScraper):
        timeout_fetcher = 11
        retries_fetcher = 1
        def extraer_bicicletas(self):
            return []

    sitio_p = cfg.SitioObjetivo(nombre="DummyProxy", base_url="https://ejemplo.es", seccion_emtb="https://ejemplo.es/e")
    proxies_orig = cfg.PROXY_LIST
    try:
        cfg.PROXY_LIST = ["http://user:pass@127.0.0.1:8888"]
        sc_p = _DummyProxyScraper(sitio_p)
        assert sc_p._session_proxy is not None
        with patch.object(st_static._SyncSessionLogic, "get", return_value=MagicMock(status=200, html_content="<html>proxy_ok</html>")) as m_sget, \
             patch("scraper_base.StealthyFetcher.fetch") as m_st:
            html_p = sc_p._obtener_con_fetcher("https://ejemplo.es/test")
        assert html_p == "<html>proxy_ok</html>"
        assert m_sget.call_count == 1
        assert m_sget.call_args.kwargs.get("timeout") == 11
        assert m_sget.call_args.kwargs.get("retries") == 1
        assert m_st.call_count == 0
    finally:
        cfg.PROXY_LIST = proxies_orig

    # 3. Unificación Buhobike y Mammoth con es_modelo_no_mtb_doble + excepciones locales preservadas
    bh_s = BuhobikeScraper(next(s for s in cfg.SITIOS if s.nombre == "Buhobike"))
    soup_bh = BeautifulSoup(
        '<article class="product-miniature" data-id-product="10"><h2 class="product-title"><a href="/es/jarifa-68">Focus Járifa² 6.8</a></h2><span class="price">2.499,00 €</span></article>'
        '<article class="product-miniature" data-id-product="11"><h2 class="product-title"><a href="/es/rise-garantia">Orbea Rise H30 Garantia 1 año</a></h2><span class="price">2.599,00 €</span></article>'
        '<article class="product-miniature" data-id-product="12"><h2 class="product-title"><a href="/es/electricas-trail-dobles/ilynx-86">BH iLynx Race 8.6</a></h2><span class="price">3.199,00 €</span></article>',
        "html.parser",
    )
    bh_res = {b.bici_id: b for b in bh_s._extraer_de_sopa(soup_bh, url_listado="/3230-electricas-trail-dobles")}
    assert bh_res["10"].suspension_trasera == "no"
    assert bh_res["11"].suspension_trasera == "no"
    assert bh_res["12"].suspension_trasera == "si"

    mm_s = MammothScraper(next(s for s in cfg.SITIOS if s.nombre == "Mammoth"))
    soup_mm = BeautifulSoup(
        '<div class="card-content"><a href="/p-1"></a><span class="card-product-name">Focus Jarifa² 6.8</span><div class="card-product-price"><span class="price is__full">2.499,00 €</span></div></div>'
        '<div class="card-content"><a href="/p-2"></a><span class="card-product-name">Orbea Alma M30</span><div class="card-product-price"><span class="price is__full">2.399,00 €</span></div></div>'
        '<div class="card-content"><a href="/p-3"></a><span class="card-product-name">Scott Lumen 910</span><div class="card-product-price"><span class="price is__full">3.499,00 €</span></div></div>',
        "html.parser",
    )
    mm_res = {b.bici_id: b for b in mm_s._extraer_de_sopa(soup_mm, url_listado="/bicicletas-electricas-mtb-dobles-rally-xc/c-3104")}
    assert mm_res["mammoth-1"].suspension_trasera == "no" and mm_res["mammoth-1"].modalidad is None
    assert mm_res["mammoth-2"].suspension_trasera == "no" and mm_res["mammoth-2"].modalidad is None
    assert mm_res["mammoth-3"].suspension_trasera == "si" and mm_res["mammoth-3"].modalidad == "XC / Downcountry"

    # 4. Resiliencia de la suite cuando faltan variables .env de Telegram
    with patch.object(cfg, "TELEGRAM_BOT_TOKEN", ""), \
         patch.object(cfg, "TELEGRAM_CHAT_ID", ""), \
         patch.object(cfg, "TELEGRAM_BOT_TOKEN_BLACK_FRIDAY", ""), \
         patch.object(cfg, "TELEGRAM_CHAT_ID_BLACK_FRIDAY", ""), \
         patch("requests.post", return_value=MagicMock(status_code=200)):
        test_radar_mercado_metricas_enriquecidas_y_heartbeat()
        test_black_friday_siempre_top3_omitiendo_ya_mostradas()
        test_regresion_nuevas_tiendas_bordes_y_ttl()


def test_regresion_verifier_odd_06dic_sesion_proxy_bordes_y_aislamiento():
    """S1/S2/S3: reutilización secuencial y lock FetcherSession, bordes NFD/espacios y aislamiento inter-portal."""
    import concurrent.futures
    import unicodedata
    from bs4 import BeautifulSoup
    import scrapling.engines.static as st_static
    from evaluator import es_full_power_o_pesada
    from models import Bicicleta
    from scraper_base import BaseScraper, es_modelo_no_mtb_doble, normalizar_texto_busqueda
    from scrapers.buhobike import BuhobikeScraper
    from scrapers.mammoth import MammothScraper

    class _DummyProxyScraper(BaseScraper):
        timeout_fetcher = 11
        retries_fetcher = 2
        reintentos_fetcher = 1

        def extraer_bicicletas(self):
            return []

    sitio_p = cfg.SitioObjetivo(nombre="DummyV", base_url="https://ejemplo.es", seccion_emtb="https://ejemplo.es/e")
    proxies_orig = cfg.PROXY_LIST
    try:
        cfg.PROXY_LIST = ["http://u:p@127.0.0.1:8881", "http://u:p@127.0.0.1:8882"]
        sc = _DummyProxyScraper(sitio_p)

        # S1: Reutilización secuencial >= 2 llamadas, override timeout y limpieza de lock/sesión tras excepción
        with patch.object(
            st_static._SyncSessionLogic,
            "get",
            side_effect=[
                MagicMock(status=200, html_content="<html>p1</html>"),
                MagicMock(status=200, html_content="<html>p2</html>"),
            ],
        ) as m_get:
            assert sc._obtener_con_fetcher("https://ejemplo.es/1") == "<html>p1</html>"
            assert sc._obtener_con_fetcher("https://ejemplo.es/2", timeout=7) == "<html>p2</html>"
        assert m_get.call_args_list[0].kwargs["timeout"] == 11
        assert m_get.call_args_list[1].kwargs["timeout"] == 7
        assert not sc._proxy_session_lock.locked()
        assert sc._session_proxy._client is None and sc._session_proxy._is_alive is False

        with patch.object(st_static._SyncSessionLogic, "get", side_effect=RuntimeError("proxy error")), \
             patch("scraper_base.time.sleep"), \
             patch("scraper_base.StealthyFetcher.fetch", return_value=MagicMock(status=200, html_content="<html>st</html>")) as m_st:
            assert sc.obtener_html("https://ejemplo.es/err") == "<html>st</html>"
        assert m_st.call_count == 1
        assert not sc._proxy_session_lock.locked()
        assert sc._session_proxy._client is None
        sc._usar_stealth_en_sesion = False

        with patch.object(st_static._SyncSessionLogic, "get", return_value=MagicMock(status=200, html_content="<html>thr</html>")):
            with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
                res = [f.result() for f in [ex.submit(sc._obtener_con_fetcher, f"https://ejemplo.es/t{i}") for i in range(4)]]
        assert res == ["<html>thr</html>"] * 4
    finally:
        cfg.PROXY_LIST = proxies_orig

    # S2: NFD, NBSP, saltos de línea y preservación de excepciones ligeras con espacios múltiples
    assert normalizar_texto_busqueda(None) == ""
    assert normalizar_texto_busqueda("Orbea\u00a0Rise\n\tLT") == "orbea rise lt"
    assert normalizar_texto_busqueda(unicodedata.normalize("NFD", "  Focus   Járifa²   6.8  ")) == "focus jarifa2 6.8"
    assert es_modelo_no_mtb_doble(unicodedata.normalize("NFD", "Bicicleta rígida")) is True
    assert es_full_power_o_pesada(Bicicleta(sitio="T", bici_id="1", titulo="Orbea \n Rise  LT H10", precio=3000.0, url="u"))[0] is True
    assert es_full_power_o_pesada(Bicicleta(sitio="T", bici_id="2", titulo="Amflow   PL  Carbon", motor="DJI Avinox", precio=3000.0, url="u"))[0] is False
    assert es_full_power_o_pesada(Bicicleta(sitio="T", bici_id="3", titulo="Focus  JAM²   SL  8.8", motor="Bosch Performance Line CX", precio=3000.0, url="u"))[0] is False

    # S3: Aislamiento inter-portal (tokens Mammoth/Buhobike no filtran en es_modelo_no_mtb_doble) y variantes Powerfly
    for tit, url in (
        ("Orbea Rise con alma XC", ""),
        ("Orbea Rise H30 Garantia 1 año", ""),
        ("Trek Marlin 6", ""),
        ("Orbea Urrun 30", ""),
        ("Specialized Turbo Tero 4.0", ""),
        ("Orbea Rise H30", "https://www.buhobike.com/es/garantia-1-ao/rise"),
    ):
        assert es_modelo_no_mtb_doble(tit, url) is False

    bh_s = BuhobikeScraper(next(s for s in cfg.SITIOS if s.nombre == "Buhobike"))
    soup_bh = BeautifulSoup(
        '<article class="product-miniature" data-id-product="20"><h2 class="product-title"><a href="/es/gar">Orbea Rise H30 Garantía  1  año</a></h2><span class="price">2.499,00 €</span></article>'
        '<article class="product-miniature" data-id-product="21"><h2 class="product-title"><a href="/es/pf4">Trek Powerfly 4</a></h2><span class="price">2.499,00 €</span></article>'
        '<article class="product-miniature" data-id-product="22"><h2 class="product-title"><a href="/es/pffs">Trek Powerfly FS 4</a></h2><span class="price">2.499,00 €</span></article>',
        "html.parser",
    )
    bh_res = {b.bici_id: b.suspension_trasera for b in bh_s._extraer_de_sopa(soup_bh, url_listado="/3230-electricas-trail-dobles")}
    assert bh_res == {"20": "no", "21": "no", "22": "si"}

    mm_s = MammothScraper(next(s for s in cfg.SITIOS if s.nombre == "Mammoth"))
    soup_mm = BeautifulSoup(
        '<div class="card-content"><a href="/p-1"></a><span class="card-product-name">Trek Powerfly+ 4</span><div class="card-product-price"><span class="price is__full">2.499,00 €</span></div></div>'
        '<div class="card-content"><a href="/p-2"></a><span class="card-product-name">Trek Powerfly FS 4</span><div class="card-product-price"><span class="price is__full">2.499,00 €</span></div></div>',
        "html.parser",
    )
    mm_res = {b.bici_id: (b.suspension_trasera, b.modalidad) for b in mm_s._extraer_de_sopa(soup_mm, url_listado="/bicicletas-electricas-mtb-dobles-rally-xc/c-3104")}
    assert mm_res == {"mammoth-1": ("no", None), "mammoth-2": ("si", "XC / Downcountry")}


if __name__ == "__main__":
    import requests as _req

    _orig_session_request = _req.sessions.Session.request

    def _bloquear_telegram_real_en_tests(self, method, url, *args, **kwargs):
        if "api.telegram.org" in str(url):
            raise AssertionError("Test sin mock intentó enviar petición HTTP real a api.telegram.org")
        return _orig_session_request(self, method, url, *args, **kwargs)

    with patch.object(_req.sessions.Session, "request", _bloquear_telegram_real_en_tests):
        test_pasa_filtros_valida()
        test_descarta_talla_no_m()
        test_descarta_bateria_500_wh()
        test_descarta_peso_mas_21_kg()
        test_descarta_precio_fuera_rango()
        test_nota_alta_bici_excelente()
        test_nota_baja_kilometraje_alto()
        test_filtro_nota_minimo_8()
        test_clasificador_hibrido_catalogo_y_5_ejes()
        test_dedup_sqlite()
        test_formateo_mensaje_telegram()
        test_extraccion_titulo_sin_dto_y_suspension_rigidez()
        test_perito_mecanico_senior_reglas_y_lineas_rojas()
        test_optimizacion_tarjetas_upway_y_buhobike()
        test_range_extender_extraccion_y_filtros()
        test_salud_bateria_soh_disponibilidad_y_extractores()
        test_todos_historial_catalogo_recorrido_y_stats()
        test_extraccion_km_imagenes_ficha_buhobike_vigilancia_y_radar_md()
        test_proxy_rotator_y_resiliencia_red()
        test_profundizacion_telemetria_bateria_upway_y_mammoth()
        test_radar_mercado_metricas_enriquecidas_y_heartbeat()
        test_mega_chollo_alerta_y_formato_telegram()
        test_segmentacion_sonora_vs_silenciosa_telegram()
        test_rotacion_consecutiva_top3_y_aviso()
        test_wallapop_geolocalizado_y_filtros()
        test_todo2_dedup_interportal_wallapop_estricto_y_cache_ddg()
        test_todo2_edge_cases_y_regresion()
        test_perito_esceptico_v2_y_seleccion_por_portal()
        test_black_friday_canal_exclusivo_y_segundo_bot()
        test_filtro_estricto_xc_vs_trail()
        test_black_friday_siempre_top3_omitiendo_ya_mostradas()
        test_t1_centralizacion_tienda_nueva_stock_talla_y_frenos()
        test_t2_sanferbike_y_prestashop_base()
        test_t3_bicimarket_scraper()
        test_t4_escapa_y_fabregues_scrapers()
        test_regresion_nuevas_tiendas_bordes_y_ttl()
        test_afinado_9_portales_ilynx_plus_enduro_avinox_y_ahorro_gemini()
        test_afinado_26nov_full_power_gravel_y_upway_rigida()
        test_bh_segundo_plano_y_excepcion_irrechazable()
        test_sniper_rescata_ocasion_premium_y_bloquea_bh_ordinaria()
        test_es_mega_chollo_no_silencia_rango_3200_3500()
        test_modo_caza_sin_cambios_no_envia_spam_ni_heartbeat()
        test_modo_caza_dispara_al_instante_en_reposicion_o_bajada()
        test_upway_paginacion_y_corte_temprano()
        test_corte_temprano_sanferbike_escapa_por_techo_precio()
        test_modo_caza_no_respamea_entrada_desde_vigilancia_ni_omite_bajada_beast()
        test_sniper_no_filtra_clon_wallapop_en_segunda_pasada_cross_bucket()
        test_umbrales_borde_bh_sniper_cache_y_lock()
        test_auditoria_27nov_modelos_2027_full_power_y_focus_sam()
        test_prestashop_bicimarket_colores_y_boton_no_disponible()
        test_bloqueo_raymon_durok_full_power()
        test_bloqueo_olympia_ex900_full_power()
        test_t1_bicispasaje_scraper()
        test_t2_prestashop_accesorio_extender_powermore()
        test_s2_prestashop_accesorio_snapback_y_select()
        test_t3_ampliables_powermore_y_trail_ligeras()
        test_rotacion_semanal_consecutiva_3_ocasiones_y_retorno()
        test_rotacion_semanal_regresiones_adversariales()
        test_todos_04dic_jarifa_karga_y_sanferbike_failover()
        test_regresion_odd_04dic_edge_cases_jarifa_karga_y_stealth()
        test_higiene_odd_06dic_proxy_session_normalizacion_y_sin_env()
        test_regresion_verifier_odd_06dic_sesion_proxy_bordes_y_aislamiento()
        print("Todas las pruebas pasaron (GREEN).")
