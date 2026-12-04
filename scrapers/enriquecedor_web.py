"""
enriquecedor_web.py
Búsqueda web automática para completar datos faltantes de bicicletas
cuando el scraping de detalle no los tiene.

Estrategia (en orden de fiabilidad):
  1. Ficha del producto del propio sitio (Scrapling) - mas fiable, datos reales.
  2. DuckDuckGo HTML (sin API key) - fallback general.

Solo se usa como fallback para campos críticos: peso, suspension, ano, km,
talla, bateria y motor.
"""

import re
import json
import logging
import os
import base64
import time
from urllib.parse import urljoin
import requests
from typing import Optional, Dict, Tuple, List, Any, Set
from pathlib import Path
from bs4 import BeautifulSoup
from models import Bicicleta
import config as cfg

log = logging.getLogger("enriquecedor")

try:
    from scrapling.fetchers import Fetcher, StealthyFetcher
    SCRAPLING_AVAILABLE = True
except ImportError:
    SCRAPLING_AVAILABLE = False

try:
    from scraper_base import crear_proxy_rotator, obtener_html_requests_simple, parsear_precio_euro
except Exception:
    crear_proxy_rotator = lambda: None
    obtener_html_requests_simple = lambda url, timeout=15: None
    parsear_precio_euro = lambda texto: None

FICHA_TIENDA_TTL_SEG = 6 * 3600
FICHA_TIENDA_TTL_CAZA_SEG = getattr(cfg, "FICHA_TIENDA_TTL_CAZA_SEG", 45 * 60)


import threading

# ---------------------------------------------------------------------------
# Caché de fichas de detalle (tarea 12, Fase D)
# ---------------------------------------------------------------------------
CACHE_DIR = cfg.BASE_DIR / "cache"
CACHE_FILE = CACHE_DIR / "fichas_detalle.json"
_CACHE_LOCK = threading.Lock()


def _cargar_cache() -> Dict[str, dict]:
    """Carga el caché de fichas de detalle desde disco."""
    if not CACHE_FILE.exists():
        return {}
    try:
        with open(CACHE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        log.warning(f"[Caché] No se pudo leer {CACHE_FILE}: {e}")
        return {}


def _guardar_cache(cache: Dict[str, dict]) -> None:
    """Guarda el caché de fichas de detalle en disco."""
    CACHE_DIR.mkdir(exist_ok=True)
    try:
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, indent=2)
    except OSError as e:
        log.warning(f"[Caché] No se pudo escribir {CACHE_FILE}: {e}")


def _buscar_en_cache(url: str) -> Optional[dict]:
    """Busca los datos extraídos de una ficha en el caché (thread-safe)."""
    with _CACHE_LOCK:
        cache = _cargar_cache()
        return cache.get(url)


def _guardar_en_cache(url: str, datos: dict) -> None:
    """Guarda los datos extraídos de una ficha en el caché (thread-safe)."""
    with _CACHE_LOCK:
        cache = _cargar_cache()
        cache[url] = datos
        _guardar_cache(cache)


# ---------------------------------------------------------------------------
# 1. Enriquecimiento desde la ficha del propio sitio (Scrapling)
# ---------------------------------------------------------------------------

def _extraer_pares_ficha_estructurada(soup: BeautifulSoup) -> List[Tuple[str, str]]:
    """
    Extrae pares (etiqueta, valor) de la ficha técnica estructurada:
      1. Listas de definición <dt>/<dd> (Upway, PrestaShop dl.data-sheet).
      2. Tablas técnicas <tr><th>/<td> o <tr><td>/<td> (Buhobike table.caracteristicas-tecnicas-2-tablas,
         #description table, .product-features table, .data-sheet table).
      3. Atributo JSON #product-details[data-product] de PrestaShop (features).
    """
    pares: List[Tuple[str, str]] = []

    # 1. Pares <dt>/<dd>
    for dt in soup.find_all("dt"):
        dd = dt.find_next_sibling("dd")
        if not dd:
            continue
        label = dt.get_text(" ", strip=True).lower()
        val = dd.get_text(" ", strip=True)
        if label and val:
            pares.append((label, val))

    # 2. Filas de tablas técnicas (Buhobike / PrestaShop)
    tablas = soup.select(
        "table.caracteristicas-tecnicas-2-tablas, #description table, "
        "#product-details table, .product-features table, .data-sheet table, "
        ".product-description table"
    )
    for tabla in tablas:
        for tr in tabla.find_all("tr"):
            celdas = tr.find_all(["th", "td"])
            if len(celdas) >= 2:
                label = celdas[0].get_text(" ", strip=True).lower().rstrip(":")
                val = celdas[1].get_text(" ", strip=True)
                if label and val:
                    pares.append((label, val))

    # 3. Atributo JSON data-product en #product-details (PrestaShop)
    pd = soup.select_one("#product-details[data-product]")
    if pd and pd.get("data-product"):
        try:
            dp = json.loads(pd["data-product"])
            for feat in dp.get("features", []) or []:
                if isinstance(feat, dict):
                    label = str(feat.get("name", "")).strip().lower()
                    val = str(feat.get("value", "")).strip()
                    if label and val:
                        pares.append((label, val))
        except Exception:
            pass

    # 4. Listas técnicas <li> clave-valor (ej. Mammoth: <li>Batería: ...</li>, .technical-specifications li)
    elementos_li = soup.select(
        "ul.specifications li, ul.features li, .product-features li, "
        ".technical-specifications li, .tech-specs li, #specs li, "
        ".caracteristicas li, .product-attributes li, ul.data-sheet li"
    )
    for li in elementos_li:
        txt_li = li.get_text(" ", strip=True)
        if ":" in txt_li:
            partes = txt_li.split(":", 1)
            lbl = partes[0].strip().lower()
            val_li = partes[1].strip()
            if lbl and val_li and len(lbl) <= 50:
                pares.append((lbl, val_li))

    return pares


def _recolectar_urls_imagenes_ficha(soup: BeautifulSoup, url_ficha: str = "") -> List[str]:
    """
    Extrae las URLs de las fotografías de la galería de producto antes de descomponer el DOM.
    Soporta Buhobike, Bike Ocasión, Upway y Mammoth Bikes.
    """
    if soup is None:
        return []

    img_urls: List[str] = []
    palabras_excluidas = ("sello-", "logo", "icon", "avatar", "banner", "badge", ".svg", ".gif")

    def _agregar_url(raw_url: Optional[str], exigir_patron_galeria: bool = False) -> None:
        if not raw_url:
            return
        u = raw_url.strip()
        if not u or u.startswith("data:"):
            return
        if url_ficha:
            u = urljoin(url_ficha, u)
        u_low = u.lower()
        if any(p in u_low for p in palabras_excluidas):
            return
        if exigir_patron_galeria and not any(
            k in u_low for k in ("default", "large", "product", "uploads", "cdn", "shopify", "upway", "mammoth", ".jpg", ".jpeg", ".webp", ".png")
        ):
            return
        if u not in img_urls:
            img_urls.append(u)

    for img in soup.select(
        "img.js-thumb, .product-images img, ul.product-images img, "
        ".images-container img, .product-gallery img, [data-image-large-src], [data-full-size-image-url]"
    ):
        u = (
            img.get("data-image-large-src")
            or img.get("data-full-size-image-url")
            or img.get("data-src")
            or img.get("src")
        )
        _agregar_url(u, exigir_patron_galeria=True)

    if not img_urls:
        for a in soup.select("ul.product-images a.thumb, .js-thumb, a[data-image], a.js-thumb-mask"):
            u = a.get("data-image") or a.get("href")
            _agregar_url(u, exigir_patron_galeria=False)

    return img_urls[:8]


def _tiene_marca_sin_stock(el) -> bool:
    """Detecta si un elemento o sus nodos internos indican variante agotada/deshabilitada."""
    if el is None:
        return False
    if hasattr(el, "has_attr") and el.has_attr("disabled"):
        return True
    clases = " ".join(el.get("class") or []).lower() if hasattr(el, "get") else ""
    return any(
        tok in clases
        for tok in ("attribute-not-in-stock", "not-in-stock", "out-of-stock", "out_of_stock", "unavailable", "no-stock", "disabled")
    )


def _extraer_tallas_bc(soup: BeautifulSoup) -> Tuple[Optional[str], bool, bool]:
    """Extrae tallas en stock de fichas BigCommerce via BCData.in_stock_attributes.
    Devuelve (talla_elegida, hay_stock, se_detecto_grupo).
    """
    in_stock_ids = None
    bc_instock = True
    for sc in soup.find_all("script"):
        st = sc.string or ""
        if "BCData" in st and "product_attributes" in st:
            m = re.search(r"var\s+BCData\s*=\s*(\{.*?\});", st, re.DOTALL)
            if m:
                try:
                    pa = json.loads(m.group(1)).get("product_attributes", {})
                    if pa.get("instock") is False:
                        bc_instock = False
                    if isinstance(pa.get("in_stock_attributes"), list):
                        in_stock_ids = {str(x) for x in pa.get("in_stock_attributes") or []}
                    break
                except Exception:
                    pass

    tallas_bc: List[str] = []
    hay_grupo = False
    for campo in soup.select("[data-product-attribute]"):
        lbl = campo.select_one(".form-label")
        lbl_txt = lbl.get_text(" ", strip=True).lower() if lbl else ""
        inputs = campo.select("input[name^='attribute[']")
        if not inputs:
            continue
        es_talla = bool(re.search(r"\b(?:talla|size|cuadro)\b", lbl_txt))
        if not es_talla:
            muestras = [
                (soup.select_one(f"label[for='{inp.get('id')}']").get_text(" ", strip=True)
                 if inp.get("id") and soup.select_one(f"label[for='{inp.get('id')}']") else "")
                for inp in inputs
            ]
            es_talla = any(cfg.normalizar_codigo_talla(mt) for mt in muestras if mt)
        if not es_talla:
            continue

        hay_grupo = True
        for inp in inputs:
            opt_lbl = soup.select_one(f"label[for='{inp.get('id')}']") if inp.get("id") else None
            norm = cfg.normalizar_codigo_talla(opt_lbl.get_text(" ", strip=True) if opt_lbl else "")
            if not norm:
                continue
            attr_val = str(inp.get("value", ""))
            deshab = _tiene_marca_sin_stock(inp) or _tiene_marca_sin_stock(opt_lbl)
            if in_stock_ids is not None and attr_val not in in_stock_ids:
                deshab = True
            if bc_instock and not deshab:
                tallas_bc.append(norm)

    if not hay_grupo:
        return None, True, False
    if not tallas_bc:
        return None, False, True
    return cfg.seleccionar_talla_disponible(tallas_bc), True, True


_NO_DISP_TEXTO_RE = re.compile(
    r"\b(?:reservad[oa]s?|agotad[oa]s?|vendid[oa]s?|sin\s+stock|no\s+disponible|fuera\s+de\s+stock)\b",
    re.IGNORECASE,
)
_NO_DISP_BOTON_RE = re.compile(
    r"\b(?:no\s+disponible|agotad[oa]s?|sin\s+stock|fuera\s+de\s+stock|av[ií]same|reservad[oa]s?|vendid[oa]s?)\b",
    re.IGNORECASE,
)
_CARRUSEL_RELACIONADO_RE = re.compile(
    r"(?:related-products|product-accessories|crossselling|featured-products|products-section|product-miniature)"
)


def _es_en_carrusel_relacionados(el) -> bool:
    """Devuelve True si el nodo pertenece a un carrusel o tarjeta de relacionados."""
    return hasattr(el, "find_parent") and el.find_parent(class_=_CARRUSEL_RELACIONADO_RE) is not None


def _boton_carrito_no_disponible(soup: Optional[BeautifulSoup]) -> bool:
    """Devuelve True si los botones del formulario principal indican producto agotado o deshabilitado."""
    if soup is None:
        return False
    form = soup.select_one("#add-to-cart-or-refresh")
    if form is not None:
        btns = form.select("button.add-to-cart, [data-button-action='add-to-cart']")
    else:
        btns = [
            b
            for b in soup.select("button.add-to-cart, [data-button-action='add-to-cart']")
            if not _es_en_carrusel_relacionados(b)
        ]
    if not btns:
        return False
    return all(
        btn.has_attr("disabled")
        or _tiene_marca_sin_stock(btn)
        or bool(_NO_DISP_BOTON_RE.search(f"{btn.get_text(' ', strip=True)} {btn.get('value', '')}"))
        for btn in btns
    )


def _nodos_variante_prestashop(el) -> Tuple[Any, Any, Any, str]:
    """Extrae input, label, span y texto visible de una opción de variante PrestaShop."""
    inp = el.select_one("input") if hasattr(el, "select_one") else None
    lbl_sub = el.select_one("label") if hasattr(el, "select_one") else None
    span_sub = el.select_one(".radio-label, span.radio-label") if hasattr(el, "select_one") else None
    txt = (
        (span_sub.get_text(" ", strip=True) if span_sub else "")
        or (lbl_sub.get_text(" ", strip=True) if lbl_sub else "")
        or (inp.get("title", "") if inp else "")
        or el.get_text(" ", strip=True)
    )
    return inp, lbl_sub, span_sub, txt


def _grupos_variantes_prestashop(scope: BeautifulSoup) -> List[Any]:
    """Devuelve grupos de variantes excluyendo carruseles de productos relacionados."""
    if scope is None:
        return []
    return [
        g
        for g in scope.select(".product-variants-item, .js-miniature-product-variants .clearfix")
        if not _es_en_carrusel_relacionados(g)
    ]


def _debe_comprobar_boton_carrito(soup: Optional[BeautifulSoup]) -> bool:
    """
    Evita usar button.add-to-cart del estado inicial cuando el botón representa otra talla
    (ej. S agotada con M en stock) o una tienda con data-qty-* por color (Sanferbike).
    """
    if soup is None:
        return False
    scope = soup.select_one("#add-to-cart-or-refresh") or soup
    tallas_checked: List[str] = []
    hay_tallas = False
    for grupo in _grupos_variantes_prestashop(scope):
        lbl = grupo.select_one(".control-label, p, span.control-label")
        lbl_txt = lbl.get_text(" ", strip=True).lower() if lbl else ""
        if any(k in lbl_txt for k in ("color", "acabado")) or bool(grupo.select_one("input.input-color")):
            continue
        elementos = grupo.select("ul li") or grupo.select("option")
        es_talla = bool(re.search(r"\b(?:talla|size|tallas)\b", lbl_txt)) or any(
            cfg.normalizar_codigo_talla(_nodos_variante_prestashop(el)[3]) for el in elementos
        )
        if not es_talla or not elementos:
            continue
        hay_tallas = True
        for el in elementos:
            inp, _, _, txt = _nodos_variante_prestashop(el)
            if inp is not None and any(k.startswith("data-qty-") for k in inp.attrs):
                return False
            if inp is not None and inp.has_attr("checked"):
                norm = cfg.normalizar_codigo_talla(txt)
                if norm:
                    tallas_checked.append(norm)
    if not hay_tallas:
        return True
    if tallas_checked and "M" not in tallas_checked:
        return False
    return True


def _parsear_json_dict(resp: Any) -> Optional[dict]:
    """Extrae un dict JSON válido desde una respuesta HTTP (o None si viene vacía/HTML)."""
    if resp is None:
        return None
    try:
        data = resp.json()
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    try:
        body = getattr(resp, "body", b"")
        raw = getattr(resp, "text", None) or (body.decode("utf-8", errors="ignore") if isinstance(body, (bytes, bytearray)) else "")
        if not raw:
            return None
        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _post_prestashop_refresh(url_ajax: str, payload: dict) -> Optional[dict]:
    """Consulta el endpoint AJAX estándar de PrestaShop para una combinación color x talla."""
    ua = (
        cfg.USER_AGENTS[0]
        if getattr(cfg, "USER_AGENTS", None)
        else "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )
    headers = {
        "X-Requested-With": "XMLHttpRequest",
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "User-Agent": ua,
    }
    preferir_requests = "bicispasaje.es" in url_ajax.lower() or "escapa.com" in url_ajax.lower()
    if SCRAPLING_AVAILABLE and not preferir_requests:
        try:
            kwargs_post: Dict[str, Any] = {
                "data": payload,
                "headers": headers,
                "impersonate": "chrome120",
                "timeout": 15,
            }
            rotator = crear_proxy_rotator()
            if rotator is not None:
                kwargs_post["proxy_rotator"] = rotator
            resp = Fetcher.post(url_ajax, **kwargs_post)
            if getattr(resp, "status", 200) == 200:
                data = _parsear_json_dict(resp)
                if data is not None:
                    return data
        except Exception:
            pass
    try:
        resp_req = requests.post(url_ajax, data=payload, headers=headers, timeout=15)
        if getattr(resp_req, "status_code", 200) != 200:
            return None
        return _parsear_json_dict(resp_req)
    except Exception:
        return None


def _opcion_ps_valida_en_variantes(
    vs_soup: BeautifulSoup,
    val: str,
    group_name: Optional[str] = None,
    permitir_grupo_ausente: bool = False,
) -> bool:
    """Valida en product_variants que una opción (<input> o <select>) siga elegida y con stock."""
    if group_name:
        inputs = vs_soup.find_all("input", attrs={"name": group_name})
        if inputs:
            inp = next((i for i in inputs if str(i.get("value", "")) == str(val)), None)
            if inp is None:
                return False
            cont = inp.find_parent("li") or inp.find_parent("option")
            lbl_sub = cont.select_one("label") if cont is not None else None
            span_sub = cont.select_one(".radio-label, span.radio-label") if cont is not None else None
            if any(_tiene_marca_sin_stock(n) for n in (cont, inp, lbl_sub, span_sub)):
                return False
            if not inp.has_attr("checked") and any(i is not inp and i.has_attr("checked") for i in inputs):
                return False
            return True

        select = vs_soup.find("select", attrs={"name": group_name})
        if select is not None:
            opt = next((o for o in select.find_all("option") if str(o.get("value", "")) == str(val)), None)
            if opt is None or _tiene_marca_sin_stock(opt):
                return False
            seleccionadas = select.find_all("option", selected=True)
            if seleccionadas and opt not in seleccionadas:
                return False
            return True

        return permitir_grupo_ausente

    inp = vs_soup.find("input", attrs={"value": val})
    if inp is not None:
        cont = inp.find_parent("li") or inp.find_parent("option")
        lbl_sub = cont.select_one("label") if cont is not None else None
        span_sub = cont.select_one(".radio-label, span.radio-label") if cont is not None else None
        if any(_tiene_marca_sin_stock(n) for n in (cont, inp, lbl_sub, span_sub)):
            return False
        gname = inp.get("name")
        if gname and not inp.has_attr("checked"):
            if any(i is not inp and i.has_attr("checked") for i in vs_soup.find_all("input", attrs={"name": gname})):
                return False
        return True

    opt = vs_soup.find("option", attrs={"value": val})
    if opt is not None:
        if _tiene_marca_sin_stock(opt):
            return False
        sel = opt.find_parent("select")
        if sel is not None:
            seleccionadas = sel.find_all("option", selected=True)
            if seleccionadas and opt not in seleccionadas:
                return False
        return True

    return False


def _variante_ps_extender_confirmada(ajax_json: dict, ext_name: str, ext_val: str) -> bool:
    """Evita falsos positivos si PrestaShop revierte Accesorio a Sin extender tras el refresh."""
    vs_html = ajax_json.get("product_variants") or ""
    if not vs_html:
        return True
    vs_soup = BeautifulSoup(vs_html, "html.parser")
    return _opcion_ps_valida_en_variantes(
        vs_soup, ext_val, group_name=ext_name, permitir_grupo_ausente=True
    )


def _variante_ps_m_en_stock(ajax_json: dict, m_val: str) -> bool:
    """Comprueba si la respuesta AJAX de PrestaShop deja Talla M realmente comprable."""
    vs_html = ajax_json.get("product_variants") or ""
    atc_html = ajax_json.get("product_add_to_cart") or ""
    if not vs_html and not atc_html:
        return False

    if vs_html:
        vs_soup = BeautifulSoup(vs_html, "html.parser")
        if not _opcion_ps_valida_en_variantes(vs_soup, m_val):
            return False

    if atc_html:
        atc_soup = BeautifulSoup(atc_html, "html.parser")
        if _boton_carrito_no_disponible(atc_soup):
            return False

    for frag_html in (ajax_json.get("product_details") or "", atc_html):
        if not frag_html:
            continue
        frag_soup = BeautifulSoup(frag_html, "html.parser")
        if frag_soup.select_one(".product-unavailable, #product-availability .product-unavailable"):
            return False
        avail_el = frag_soup.select_one("#product-availability, .product-availability, .availability-label")
        if avail_el and _NO_DISP_TEXTO_RE.search(avail_el.get_text(" ", strip=True)):
            return False

    return True


def _tiene_marca_disponibilidad_negativa_dom(scope: BeautifulSoup) -> bool:
    """Detecta badges o texto de no disponibilidad en el contenedor principal."""
    for badge in scope.select(
        ".product-unavailable, .out-of-stock, .out_of_stock, .sold-out, "
        ".agotado, .reservado, #product-availability .product-unavailable"
    ):
        if not _es_en_carrusel_relacionados(badge):
            return True
    for avail_el in scope.select("#product-availability, .product-availability, .availability-label"):
        if not _es_en_carrusel_relacionados(avail_el) and _NO_DISP_TEXTO_RE.search(avail_el.get_text(" ", strip=True)):
            return True
    return False


def _campo_variante_ps(el: Any, inp: Any) -> Tuple[str, str, bool]:
    """Obtiene (name, value, checked) desde radio <input> o <option> dentro de <select>."""
    if inp is not None:
        return str(inp.get("name") or ""), str(inp.get("value") or ""), inp.has_attr("checked")
    if getattr(el, "name", None) == "option":
        sel = el.find_parent("select")
        name = str(sel.get("name") or "") if sel is not None else ""
        return name, str(el.get("value") or ""), el.has_attr("selected")
    return "", "", False


def _analizar_grupos_ps(grupos: List[Any]) -> Dict[str, Any]:
    """Clasifica grupos PrestaShop en colores, talla M, defaults extra y opciones extender."""
    colores: List[Tuple[str, str, bool]] = []
    m_info: Optional[Tuple[Any, Any, Any, Any, str, str, bool]] = None
    tiene_data_qty = False
    extra_defaults: Dict[str, str] = {}
    extender_con: List[Tuple[str, str, str]] = []

    for grupo in grupos:
        lbl = grupo.select_one(".control-label, p, span.control-label")
        lbl_txt = lbl.get_text(" ", strip=True).lower() if lbl else ""
        elementos = grupo.select("ul li") or grupo.select("option")
        if not elementos:
            continue

        es_color = any(k in lbl_txt for k in ("color", "acabado")) or bool(grupo.select_one("input.input-color"))
        if es_color:
            for el in elementos:
                inp, _, _, _ = _nodos_variante_prestashop(el)
                name, val, chk = _campo_variante_ps(el, inp)
                if name and val:
                    colores.append((name, val, chk))
            continue

        es_talla = bool(re.search(r"\b(?:talla|size|tallas)\b", lbl_txt)) or any(
            cfg.normalizar_codigo_talla(_nodos_variante_prestashop(el)[3]) for el in elementos
        )
        if es_talla:
            for el in elementos:
                inp, lbl_sub, span_sub, txt = _nodos_variante_prestashop(el)
                if inp is not None and any(k.startswith("data-qty-") for k in inp.attrs):
                    tiene_data_qty = True
                name, val, chk = _campo_variante_ps(el, inp)
                if m_info is None and cfg.normalizar_codigo_talla(txt) == "M" and name and val:
                    m_info = (el, inp, lbl_sub, span_sub, name, val, chk)
            continue

        for el in elementos:
            inp, _, _, txt = _nodos_variante_prestashop(el)
            name, val, chk = _campo_variante_ps(el, inp)
            if not name or not val:
                continue
            if chk and name not in extra_defaults:
                extra_defaults[name] = val
            txt_low = txt.lower()
            es_sin = any(neg in txt_low for neg in ("sin extender", "sin extensor", "sin batería", "sin bateria", "no incluye"))
            if not es_sin and any(pos in txt_low for pos in ("extender", "extensor", "powermore", "batería externa", "bateria externa")):
                extender_con.append((name, val, txt))

    return {
        "colores": colores,
        "m_info": m_info,
        "tiene_data_qty": tiene_data_qty,
        "extra_defaults": extra_defaults,
        "extender_con": extender_con,
    }


def _verificar_stock_prestashop_m_por_colores(url_fetch: str, soup: BeautifulSoup) -> Optional[bool]:
    """Verifica si existe stock real en Talla M combinando colores disponibles en PrestaShop."""
    if soup is None or "buhobike.com" in url_fetch.lower():
        return None
    form = soup.select_one("#add-to-cart-or-refresh")
    if form is None:
        return None
    tok_el = form.select_one("input[name='token']")
    pid_el = form.select_one("input[name='id_product']")
    token = str(tok_el.get("value", "")) if tok_el is not None else ""
    id_product = str(pid_el.get("value", "")) if pid_el is not None else ""
    if not token or not id_product:
        return None

    grupos = _grupos_variantes_prestashop(form) or _grupos_variantes_prestashop(soup)
    parsed = _analizar_grupos_ps(grupos)
    colores = parsed["colores"]
    m_info = parsed["m_info"]
    if parsed["tiene_data_qty"] or not colores or m_info is None:
        return None

    m_el, m_inp, m_lbl, m_span, m_name, m_val, m_checked = m_info
    m_deshab_inicial = any(_tiene_marca_sin_stock(n) for n in (m_el, m_inp, m_lbl, m_span))
    scope_disp = soup.select_one("#main .product-container, .product-container, main") or form

    if (
        m_checked
        and not m_deshab_inicial
        and not _boton_carrito_no_disponible(form)
        and not _tiene_marca_disponibilidad_negativa_dom(scope_disp)
    ):
        return True

    candidatos: List[Tuple[str, str]] = []
    if not m_checked and not m_deshab_inicial:
        candidatos.extend((c_name, c_val) for c_name, c_val, is_chk in colores if is_chk)
    candidatos.extend((c_name, c_val) for c_name, c_val, is_chk in colores if not is_chk)
    if not candidatos:
        return False

    sep = "&" if "?" in url_fetch else "?"
    url_ajax = f"{url_fetch.split('#')[0]}{sep}controller=product&ajax=1&action=refresh"

    respuestas_ok = 0
    fallos_red = 0
    for c_name, c_val in candidatos[:6]:
        payload = {
            **parsed["extra_defaults"],
            "token": token,
            "id_product": id_product,
            "id_customization": "0",
            c_name: c_val,
            m_name: m_val,
            "qty": "1",
        }
        data = _post_prestashop_refresh(url_ajax, payload)
        if data is not None:
            respuestas_ok += 1
            if _variante_ps_m_en_stock(data, m_val):
                return True
        else:
            fallos_red += 1
            if fallos_red >= 2 and respuestas_ok == 0:
                break

    return False if respuestas_ok > 0 else None


def _extraer_precios_ajax_ps(data: dict) -> Tuple[Optional[float], Optional[float]]:
    """Extrae (precio_actual, pvp_original) desde product_prices / data-product AJAX."""
    precio: Optional[float] = None
    pvp: Optional[float] = None
    pp_html = data.get("product_prices") or ""
    if pp_html:
        pp_soup = BeautifulSoup(pp_html, "html.parser")
        p_el = pp_soup.select_one(".current-price-value, .product-price, [itemprop='price'], .price")
        if p_el is not None:
            p_raw = p_el.get("content")
            if p_raw:
                try:
                    precio = float(str(p_raw).replace(",", "."))
                except ValueError:
                    precio = None
            if not precio:
                precio = parsear_precio_euro(p_el.get_text(" ", strip=True))
        old_el = pp_soup.select_one(".regular-price, del, .old-price, .price-before-discount")
        if old_el is not None:
            pvp = parsear_precio_euro(old_el.get_text(" ", strip=True))

    pd_html = data.get("product_details") or ""
    if pd_html:
        det_el = BeautifulSoup(pd_html, "html.parser").select_one("#product-details")
        raw_dp = det_el.get("data-product") if det_el is not None else None
        if raw_dp:
            try:
                dp = json.loads(raw_dp)
                if not precio and dp.get("price_amount"):
                    precio = float(dp["price_amount"])
                if not pvp and dp.get("regular_price_amount"):
                    pvp = float(dp["regular_price_amount"])
            except Exception:
                pass

    if pvp is not None and precio is not None and pvp <= precio:
        pvp = None
    return precio, pvp


def _sondear_variante_extender_ps(
    url_fetch: str,
    form: Any,
    bateria_base: int,
    titulo: str = "",
) -> Optional[dict]:
    """Si PrestaShop ofrece variante Con extender y hay stock en M, devuelve su precio y Wh reales."""
    if form is None or bateria_base > cfg.BATERIA_MIN_WH:
        return None
    tok_el = form.select_one("input[name='token']")
    pid_el = form.select_one("input[name='id_product']")
    token = str(tok_el.get("value", "")) if tok_el is not None else ""
    id_product = str(pid_el.get("value", "")) if pid_el is not None else ""
    if not token or not id_product:
        return None

    parsed = _analizar_grupos_ps(_grupos_variantes_prestashop(form))
    extender_con = parsed["extender_con"]
    m_info = parsed["m_info"]
    if not extender_con or m_info is None or parsed["tiene_data_qty"]:
        return None

    _, _, _, _, m_name, m_val, _ = m_info
    colores_ord = [c for c in parsed["colores"] if c[2]] + [c for c in parsed["colores"] if not c[2]]
    combos_color: List[Optional[Tuple[str, str]]] = [(c[0], c[1]) for c in colores_ord[:4]] or [None]

    sep = "&" if "?" in url_fetch else "?"
    url_ajax = f"{url_fetch.split('#')[0]}{sep}controller=product&ajax=1&action=refresh"

    for ext_name, ext_val, ext_txt in extender_con[:2]:
        m_wh = re.search(r"(\d{3})\s*wh\b", ext_txt, re.IGNORECASE)
        ext_wh = int(m_wh.group(1)) if (m_wh and 140 <= int(m_wh.group(1)) <= 380) else _extraer_range_extender(f"con {ext_txt} {titulo}")
        if not ext_wh:
            continue
        for col in combos_color:
            payload = {
                **parsed["extra_defaults"],
                "token": token,
                "id_product": id_product,
                "id_customization": "0",
                m_name: m_val,
                ext_name: ext_val,
                "qty": "1",
            }
            if col is not None:
                payload[col[0]] = col[1]
            data = _post_prestashop_refresh(url_ajax, payload)
            if (
                data is None
                or not _variante_ps_m_en_stock(data, m_val)
                or not _variante_ps_extender_confirmada(data, ext_name, ext_val)
            ):
                continue

            pd_html = data.get("product_details") or ""
            if pd_html:
                det_el = BeautifulSoup(pd_html, "html.parser").select_one("#product-details")
                raw_dp = det_el.get("data-product") if det_el is not None else None
                if raw_dp:
                    try:
                        dp = json.loads(raw_dp)
                        if dp.get("quantity") is not None and int(dp["quantity"]) <= 0 and int(dp.get("allow_oosp") or 0) == 0:
                            continue
                    except Exception:
                        pass

            precio_ext, pvp_ext = _extraer_precios_ajax_ps(data)
            if precio_ext and precio_ext > 0:
                out = {
                    "range_extender_wh": int(ext_wh),
                    "bateria_wh": int(bateria_base) + int(ext_wh),
                    "precio_variante_extender": float(precio_ext),
                }
                if pvp_ext:
                    out["pvp_variante_extender"] = float(pvp_ext)
                return out
    return None


def _extraer_tallas_prestashop(
    soup: BeautifulSoup,
    excluir_tallas: Optional[Set[str]] = None,
) -> Tuple[Optional[str], bool, bool]:
    """Extrae tallas en stock de variantes PrestaShop (.product-variants-item / js-miniature)."""
    tallas_ps: List[str] = []
    hay_grupo = False
    for grupo in _grupos_variantes_prestashop(soup):
        lbl = grupo.select_one(".control-label, p, span.control-label")
        lbl_txt = lbl.get_text(" ", strip=True).lower() if lbl else ""
        if any(k in lbl_txt for k in ("color", "acabado")):
            continue
        elementos = grupo.select("ul li") or grupo.select("option")
        es_talla = bool(re.search(r"\b(?:talla|size|tallas)\b", lbl_txt)) or any(
            cfg.normalizar_codigo_talla(_nodos_variante_prestashop(el)[3]) for el in elementos
        )
        if not es_talla or not elementos:
            continue

        hay_grupo = True
        for el in elementos:
            inp, lbl_sub, span_sub, txt = _nodos_variante_prestashop(el)
            norm = cfg.normalizar_codigo_talla(txt)
            if not norm or (excluir_tallas and norm in excluir_tallas):
                continue
            qtys = [int(v) for k, v in (inp.attrs if inp else {}).items() if k.startswith("data-qty-") and str(v).isdigit()]
            if qtys:
                en_stock = any(q > 0 for q in qtys)
            else:
                en_stock = not any(_tiene_marca_sin_stock(n) for n in (el, inp, lbl_sub, span_sub))
            if en_stock:
                tallas_ps.append(norm)

    if not hay_grupo:
        return None, True, False
    if not tallas_ps:
        return None, False, True
    return cfg.seleccionar_talla_disponible(tallas_ps), True, True


def _extraer_tallas_disponibles_ficha(
    soup: BeautifulSoup,
    excluir_tallas: Optional[Set[str]] = None,
) -> Tuple[Optional[str], bool]:
    """
    Inspecciona selectores de variantes en fichas PrestaShop y BigCommerce (BCData)
    para determinar si Talla M ('M', 'MD', 'S/M', 'M/L') está realmente en stock.
    Devuelve (talla_seleccionada_o_None, hay_stock_disponible).
    """
    if soup is None:
        return None, True

    talla_bc, disp_bc, hallado_bc = _extraer_tallas_bc(soup)
    if hallado_bc:
        return talla_bc, disp_bc

    talla_ps, disp_ps, hallado_ps = _extraer_tallas_prestashop(soup, excluir_tallas=excluir_tallas)
    if hallado_ps:
        return talla_ps, disp_ps

    return None, True


def _extraer_desde_ficha_sitio(
    url: str,
    sitio_nombre: str,
    km_ya_conocido: bool = False,
    precio_actual: Optional[float] = None,
    modo_caza: Optional[bool] = None,
) -> dict:
    """
    Entra a la ficha de producto del sitio y extrae los campos que pueda:
    talla, bateria_wh, km, motor, cuadro_material, ano, peso_kg,
    suspension_trasera, componentes, modalidad, recorrido_mm.
    Devuelve un dict con los campos encontrados (puede estar parcialmente vacio).
    """
    detalle: dict = {}
    es_tienda_nueva_ficha = cfg.es_sitio_tienda_nueva(sitio_nombre, url)
    modo_caza_activo = bool(modo_caza) if modo_caza is not None else bool(getattr(cfg, "MODO_CAZA_BF", False))
    ttl_seg = (
        getattr(cfg, "FICHA_TIENDA_TTL_CAZA_SEG", FICHA_TIENDA_TTL_CAZA_SEG)
        if modo_caza_activo
        else FICHA_TIENDA_TTL_SEG
    )
    url_fetch = url.split("#")[0] if "#" in url else url
    cache_key = url_fetch if es_tienda_nueva_ficha else url
    usar_requests_directo = "escapa.com" in url_fetch.lower() or "bicispasaje.es" in url_fetch.lower()
    if not SCRAPLING_AVAILABLE and not usar_requests_directo:
        return detalle

    # --- Caché: verificar si ya consultamos esta ficha antes ---
    cache_hit = _buscar_en_cache(cache_key)
    if cache_hit:
        tiene_km_cache = _normalizar_km_existente(cache_hit.get("km")) is not None
        vision_ya_verificada = bool(cache_hit.get("km_vision_checked"))
        cache_ts = cache_hit.get("cache_ts")
        precio_cached = cache_hit.get("cache_precio")
        precio_cambio = (
            precio_actual is not None
            and precio_cached is not None
            and abs(float(precio_actual) - float(precio_cached)) >= 1.0
        )
        stock_fresco = (not precio_cambio) and (
            not es_tienda_nueva_ficha
            or (isinstance(cache_ts, (int, float)) and (time.time() - cache_ts) <= ttl_seg)
        )
        if stock_fresco and (km_ya_conocido or tiene_km_cache or vision_ya_verificada or not cfg.GEMINI_API_KEY):
            log.info(f"[Caché] Ficha ya consultada: {cache_key} -> {list(cache_hit.keys())}")
            return dict(cache_hit)
        log.info(f"[Caché] Re-analizando ficha (stock/km/precio actualizado): {cache_key}")

    html: Optional[str] = None
    if usar_requests_directo:
        html = obtener_html_requests_simple(url_fetch, timeout=15)

    if html is None:
        if not SCRAPLING_AVAILABLE:
            return dict(cache_hit) if cache_hit else detalle
        try:
            rotator = crear_proxy_rotator()
            timeout_ficha = 12 if "sanferbike.com" in url_fetch.lower() else 15
            kwargs_fetcher = {"impersonate": "chrome120", "timeout": timeout_ficha, "retries": 1}
            kwargs_stealth = {"headless": True, "solve_cloudflare": True, "timeout": 60}
            if rotator is not None:
                kwargs_fetcher["proxy_rotator"] = rotator
                kwargs_stealth["proxy_rotator"] = rotator

            es_buhobike = "buhobike.com" in url_fetch.lower() or sitio_nombre.lower() == "buhobike"
            if es_buhobike:
                page = StealthyFetcher.fetch(url_fetch, **kwargs_stealth)
            else:
                try:
                    page = Fetcher.get(url_fetch, **kwargs_fetcher)
                except Exception:
                    page = None
                if page is None or getattr(page, "status", None) != 200:
                    page = StealthyFetcher.fetch(url_fetch, **kwargs_stealth)
            if page.status != 200:
                log.warning(f"[Enriquecedor] No se pudo abrir ficha {url_fetch} (status {page.status})")
                return dict(cache_hit) if cache_hit else detalle
            html = str(page.html_content)
        except Exception as e:
            log.warning(f"[Enriquecedor] Error abriendo ficha {url_fetch}: {e}")
            return dict(cache_hit) if cache_hit else detalle

    soup = BeautifulSoup(html, "html.parser")

    # 0. Stock real por talla antes de descomponer scripts/variantes (BCData vive en <script>)
    form_ps_raw = soup.select_one("#add-to-cart-or-refresh") if es_tienda_nueva_ficha else None
    form_ps_snapshot = (
        BeautifulSoup(str(form_ps_raw), "html.parser").select_one("#add-to-cart-or-refresh")
        if form_ps_raw is not None
        else None
    )
    m_en_stock_ps = _verificar_stock_prestashop_m_por_colores(url_fetch, soup) if es_tienda_nueva_ficha else None
    excluir_tallas = {"M"} if m_en_stock_ps is False else None
    talla_var, stock_var_ok = _extraer_tallas_disponibles_ficha(soup, excluir_tallas=excluir_tallas)
    if m_en_stock_ps is True:
        detalle["talla"] = "M"
    elif not stock_var_ok:
        detalle["disponible"] = False
    elif talla_var:
        detalle["talla"] = talla_var

    # 0. Recolectar URLs de imágenes de la galería antes de descomponer nodos del DOM
    img_urls_galeria = _recolectar_urls_imagenes_ficha(soup, url_ficha=url)

    # 1. Extraer pares estructurados (<dt>/<dd>, tablas técnicas de Buhobike y data-product)
    for label, val in _extraer_pares_ficha_estructurada(soup):
        if label in ("año", "ano", "año del modelo", "temporada") and "ano" not in detalle:
            ano_dt = _extraer_ano(val)
            if ano_dt:
                detalle["ano"] = ano_dt
        elif "peso" in label and not any(x in label for x in ("embalaje", "máximo", "maximo", "ciclista")) and "peso_kg" not in detalle:
            peso_dt = _extraer_peso(f"Peso: {val}") or _extraer_peso(val)
            if peso_dt is not None:
                detalle["peso_kg"] = peso_dt
        elif ("batería" in label or "bateria" in label) and "bateria_wh" not in detalle:
            bat_dt = _extraer_bateria(val)
            if bat_dt is not None:
                detalle["bateria_wh"] = bat_dt
        elif any(k in label for k in ("salud", "soh", "estado de salud", "capacidad restante", "vida útil", "vida util")) and "bateria_salud_pct" not in detalle:
            soh_dt, _ = _extraer_salud_bateria(f"{label}: {val}")
            if soh_dt is not None:
                detalle["bateria_salud_pct"] = soh_dt
        elif any(k in label for k in ("ciclo", "ciclos", "recargas", "cargas")) and "bateria_ciclos" not in detalle:
            _, cic_dt = _extraer_salud_bateria(f"{label}: {val}")
            if cic_dt is not None:
                detalle["bateria_ciclos"] = cic_dt
        elif "talla" in label and "talla" not in detalle:
            talla_limpia = cfg.normalizar_codigo_talla(
                val.split(":")[0].strip() if ":" in val else val.split()[0].strip()
            )
            if talla_limpia:
                detalle["talla"] = talla_limpia
        elif "motor" in label and "motor" not in detalle:
            detalle["motor"] = _extraer_motor(val) or val
        elif ("cuadro" in label or "material" in label) and "cuadro_material" not in detalle:
            cuadro_dt = _extraer_cuadro(val)
            if cuadro_dt:
                detalle["cuadro_material"] = cuadro_dt
        elif any(k in label for k in ("recorrido", "travel", "horquilla", "amortiguador")) and "recorrido_mm" not in detalle:
            rec_dt = _extraer_recorrido(val)
            if rec_dt:
                detalle["recorrido_mm"] = rec_dt
        elif any(k in label for k in ("kilometraje", "kilómetros", "kilometros", "odómetro", "odometro", "km", "kms")) and "km" not in detalle:
            km_dt = _extraer_km(f"Km: {val}") or _normalizar_km_existente(val)
            if km_dt is not None:
                detalle["km"] = km_dt
        if ("suspensión" in label or "suspension" in label or "amortiguador" in label) and "suspension_trasera" not in detalle:
            if "semi" in val.lower() or "rígida" in val.lower() or "hardtail" in val.lower():
                detalle["suspension_trasera"] = "no"
            elif any(k in val.lower() for k in ["doble", "total", "completa", "full", "mm", "fox", "rockshox"]):
                detalle["suspension_trasera"] = "si"

    # 2. Eliminar menús, cabeceras, pies de página, pestañas genéricas de taller (#extra-0)
    # y carruseles de productos relacionados para no contaminar el texto de la ficha.
    for tag in soup.select(
        "header, nav, footer, aside, script, style, noscript, "
        ".header, .footer, .menu, .megamenu, #header, #footer, #extra-0, "
        ".related-products, .product-accessories, .crossselling, .featured-products, "
        ".products-section, .block-categories"
    ):
        tag.decompose()

    contenedor_ficha = (
        soup.select_one("#main .product-container, .product-container, #product-details, main, article")
        or soup
    )
    # Excluir etiquetas de variantes (.product-variants) solo del texto libre para no
    # confundir opciones 'Con/Sin extender' sin destruir _debe_comprobar_boton_carrito(soup).
    if contenedor_ficha.select(".product-variants"):
        contenedor_sin_var = BeautifulSoup(str(contenedor_ficha), "html.parser")
        for pv in contenedor_sin_var.select(".product-variants"):
            pv.decompose()
        texto_completo = contenedor_sin_var.get_text(" ", strip=True)
    else:
        texto_completo = contenedor_ficha.get_text(" ", strip=True)

    # --- Año ---
    if "ano" not in detalle:
        ano = _extraer_ano(texto_completo)
        if ano:
            detalle["ano"] = ano

    # --- Peso ---
    if "peso_kg" not in detalle:
        peso = _extraer_peso(texto_completo)
        if peso is not None:
            detalle["peso_kg"] = peso

    # --- Batería ---
    if "bateria_wh" not in detalle:
        bateria = _extraer_bateria(texto_completo)
        if bateria is not None:
            detalle["bateria_wh"] = bateria

    # --- Salud de Batería (SoH %) y Ciclos ---
    salud_pct, ciclos_bat = _extraer_salud_bateria(texto_completo)
    if salud_pct is not None:
        detalle["bateria_salud_pct"] = salud_pct
    if ciclos_bat is not None:
        detalle["bateria_ciclos"] = ciclos_bat

    # --- Disponibilidad (Reservada / Agotada) ---
    if not _extraer_disponibilidad_ficha(
        soup,
        texto_completo,
        ignorar_boton_carrito=(m_en_stock_ps is True),
        variante_m_confirmada=(m_en_stock_ps is True),
    ):
        detalle["disponible"] = False

    # --- Range Extender ---
    if "range_extender_wh" not in detalle:
        extender = _extraer_range_extender(texto_completo)
        if extender is not None:
            detalle["range_extender_wh"] = extender
            if "bateria_wh" in detalle and detalle["bateria_wh"] is not None:
                if detalle["bateria_wh"] <= 600:
                    detalle["bateria_wh"] += extender
        elif (
            form_ps_snapshot is not None
            and isinstance(detalle.get("bateria_wh"), int)
            and detalle["bateria_wh"] <= cfg.BATERIA_MIN_WH
            and (detalle.get("disponible") is not False or m_en_stock_ps is False)
        ):
            h1_ext = soup.select_one("h1")
            titulo_ext = f"{h1_ext.get_text(' ', strip=True) if h1_ext else ''} {detalle.get('motor') or ''}".strip()
            ext_ps = _sondear_variante_extender_ps(
                url_fetch, form_ps_snapshot, int(detalle["bateria_wh"]), titulo=titulo_ext
            )
            if ext_ps:
                detalle.update(ext_ps)
                if m_en_stock_ps is False:
                    detalle["disponible"] = True
                    detalle["talla"] = "M"

    # --- Kilometraje ---
    if "km" not in detalle and not (es_tienda_nueva_ficha and km_ya_conocido):
        km = _extraer_km(texto_completo)
        if km is not None:
            detalle["km"] = km
        elif not km_ya_conocido:
            # Fallback a visión por IA si los kilómetros no aparecen en string ni int en los datos
            km_foto = _extraer_km_de_imagenes(soup, url_ficha=url, img_urls=img_urls_galeria)
            detalle["km_vision_checked"] = True
            if km_foto is not None:
                detalle["km"] = km_foto

    # --- Motor ---
    if "motor" not in detalle:
        motor = _extraer_motor(texto_completo)
        if motor:
            detalle["motor"] = motor

    # --- Talla ---
    if "talla" not in detalle:
        talla = _extraer_talla(texto_completo)
        if talla:
            detalle["talla"] = talla

    # --- Suspensión trasera ---
    if "suspension_trasera" not in detalle:
        if "doble-suspension" in url.lower():
            detalle["suspension_trasera"] = "si"
        else:
            susp = _detectar_suspension_trasera(texto_completo)
            if susp is not None:
                detalle["suspension_trasera"] = "si" if susp else "no"

    # --- Material de cuadro ---
    if "cuadro_material" not in detalle:
        cuadro = _extraer_cuadro(texto_completo)
        if cuadro:
            detalle["cuadro_material"] = cuadro

    # --- Componentes ---
    if "componentes" not in detalle:
        componentes = _extraer_componentes(texto_completo)
        if componentes:
            detalle["componentes"] = componentes

    # --- Modalidad ---
    if "modalidad" not in detalle:
        modalidad = _extraer_modalidad(texto_completo)
        if modalidad:
            detalle["modalidad"] = modalidad

    # --- Recorrido de suspensión (mm) ---
    if "recorrido_mm" not in detalle:
        recorrido = _extraer_recorrido(texto_completo)
        if recorrido:
            detalle["recorrido_mm"] = recorrido

    # --- Guardar en caché para futuras consultas ---
    if detalle:
        detalle_cache = dict(detalle)
        detalle_cache["cache_ts"] = int(time.time())
        if precio_actual is not None:
            detalle_cache["cache_precio"] = float(precio_actual)
        _guardar_en_cache(cache_key, detalle_cache)

    return detalle


# ---------------------------------------------------------------------------
# 2. DuckDuckGo (fallback general)
# ---------------------------------------------------------------------------

def _buscar_duckduckgo(consulta: str) -> str:
    """Hace una búsqueda en DuckDuckGo HTML y devuelve el HTML de resultados."""
    import requests
    url = "https://html.duckduckgo.com/html/"
    try:
        resp = requests.post(url, data={"q": consulta}, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "Chrome/124.0.0.0 Safari/537.36",
            "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
        }, timeout=6)
        if resp.status_code == 200:
            return resp.text
    except Exception:
        pass
    return ""


_STOPWORDS_DDG = {
    "bicicleta", "bici", "electrica", "ebike", "e-bike", "mtb", "emtb", "e-mtb",
    "montana", "doble", "suspension", "talla", "nueva", "nuevo",
    "estrenar", "reacondicionada", "segunda", "mano", "vendo", "oferta", "chollo",
    "carbono", "aluminio", "shimano", "bosch", "specialized", "orbea", "bh",
    "con", "sin", "para", "del", "las", "los", "una", "uno", "como", "esta",
}


def _es_consulta_web_especifica(titulo: str) -> bool:
    """Evita consultar DuckDuckGo en títulos genéricos sin nombre concreto de modelo."""
    import unicodedata
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFD", (titulo or "").lower())
        if unicodedata.category(c) != "Mn"
    )
    tokens = [
        t for t in re.findall(r"[a-z0-9\-]+", sin_tildes)
        if len(t) >= 2 and t not in _STOPWORDS_DDG and not t.isdigit()
    ]
    return len(tokens) >= 2


DDG_CACHE_TTL_SEG = 7 * 24 * 3600
_DDG_KEY_LOCKS: Dict[str, threading.Lock] = {}
_DDG_KEY_LOCKS_GUARD = threading.Lock()


def _obtener_lock_ddg(cache_key: str) -> threading.Lock:
    """Devuelve un lock dedicado por clave de consulta para evitar carreras en DDG."""
    with _DDG_KEY_LOCKS_GUARD:
        lock = _DDG_KEY_LOCKS.get(cache_key)
        if lock is None:
            lock = threading.Lock()
            _DDG_KEY_LOCKS[cache_key] = lock
        return lock


# ---------------------------------------------------------------------------
# Extractores de texto
# ---------------------------------------------------------------------------

def _extraer_ano(texto: str) -> Optional[int]:
    texto_norm = texto.replace("\u202f", " ")
    # 1. Priorizar etiquetas explícitas de año del modelo
    for m in re.finditer(
        r"\b(?:año(?:\s+del\s+modelo)?|ano|temporada)\s*[:\-]?\s*(20[12]\d)\b",
        texto_norm,
        re.IGNORECASE,
    ):
        ano = int(m.group(1))
        if 2015 <= ano <= 2030:
            return ano

    # 2. Fallback general ignorando fechas de entrega, compra/venta o copyright
    palabras_fecha = (
        "entrega", "estimada", "envío", "envio", "recíbela", "recibela",
        "vendida", "comprada", "copyright", "©",
        "enero", "febrero", "marzo", "abril", "mayo", "junio",
        "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
        "ene.", "feb.", "mar.", "abr.", "may.", "jun.",
        "jul.", "ago.", "sep.", "oct.", "nov.", "dic.",
    )
    for match in re.finditer(r"\b(20[12]\d)\b", texto_norm):
        inicio = max(0, match.start() - 45)
        fin = min(len(texto_norm), match.end() + 25)
        contexto = f"{texto_norm[inicio:match.start()]} {texto_norm[match.end():fin]}".lower()
        if any(p in contexto for p in palabras_fecha):
            continue
        ano = int(match.group(1))
        if 2015 <= ano <= 2030:
            return ano
    return None


def _extraer_peso(texto: str) -> Optional[float]:
    texto_norm = texto.replace("\u202f", " ")
    # 1. Priorizar 'Peso: XX kg' directo sin 'embalaje' ni 'ciclista'/'máximo'
    for match in re.finditer(
        r"\bpeso(?:\s+aprox\.?|\s+aproximado)?\s*[:\-]?\s*(\d+(?:[.,]\d+)?)\s*kg\b",
        texto_norm,
        re.IGNORECASE,
    ):
        try:
            val = float(match.group(1).replace(",", "."))
            if 10.0 <= val <= 32.0:
                return val
        except ValueError:
            pass

    # 2. Fallback general ignorando peso con embalaje o peso máximo de ciclista
    for match in re.finditer(r"(\d+(?:[.,]\d+)?)\s*kg\b", texto_norm, re.IGNORECASE):
        inicio = max(0, match.start() - 45)
        contexto = texto_norm[inicio:match.start()].lower()
        if any(p in contexto for p in ("embalaje", "ciclista", "máximo", "maximo", "autorizado", "carga")):
            continue
        try:
            val = float(match.group(1).replace(",", "."))
            if 10.0 <= val <= 32.0:
                return val
        except ValueError:
            pass
    return None


def _extraer_bateria(texto: str) -> Optional[int]:
    if not texto:
        return None
    texto_norm = texto.replace("\u202f", " ").replace("\u00a0", " ")
    # 1. Si menciona la capacidad nominal original (ej. Upway: "capacidad original de 750 Wh, es decir, 670 Wh"),
    # usar la capacidad nominal del modelo y dejar la degradación en bateria_salud_pct.
    match_orig = re.search(
        r"(?:capacidad|valor)\s+original\s+de\s+(\d{3,4})\s*wh\b",
        texto_norm,
        re.IGNORECASE,
    )
    if match_orig:
        val_orig = int(match_orig.group(1))
        if 250 <= val_orig <= 1200:
            return val_orig

    # 2. Búsqueda de modelos conocidos de batería donde los Wh vienen en el nombre
    # (ej. Giant EnergyPak Smart 625, Bosch PowerTube 750, Yamaha InTube 630)
    patrones_modelo = (
        r"EnergyPak\s*(?:Smart\s*)?(\d{3,4})",
        r"PowerTube\s*(\d{3,4})",
        r"PowerPack\s*(\d{3,4})",
        r"InTube\s*(\d{3,4})",
        r"Simplo\s*(\d{3,4})",
        r"Darfon\s*(\d{3,4})",
        r"Flyer\s*(?:FIB\s*)?(\d{3,4})",
    )
    for p_mod in patrones_modelo:
        m_mod = re.search(p_mod, texto_norm, re.IGNORECASE)
        if m_mod:
            try:
                val_mod = int(m_mod.group(1))
                if 250 <= val_mod <= 1200:
                    return val_mod
            except ValueError:
                pass

    # 3. Búsqueda general de Wh ignorando menciones de Range Extender compatible/opcional
    palabras_extender_opcional = (
        "range extender compatible", "compatible con extender", "extender compatible",
        "extender opcional", "opción de extender", "opcion de extender",
        "compatible con batería externa", "compatible con bateria externa",
        "se vende por separado", "se adquiere por separado", "no incluido", "no incluida",
        "sin extender", "sin extensor", "sin batería adicional", "sin bateria adicional",
    )
    for match in re.finditer(r"(\d+)\s*wh\b", texto_norm, re.IGNORECASE):
        ini = max(0, match.start() - 50)
        fin = min(len(texto_norm), match.end() + 50)
        pref_ctx = re.split(r"(?<!\d)\.(?!\d)|[;\n]", texto_norm[ini:match.start()])[-1]
        suf_ctx = re.split(r"(?<!\d)\.(?!\d)|[;\n]", texto_norm[match.end():fin])[0]
        ctx = f"{pref_ctx} {match.group(0)} {suf_ctx}".lower()
        if any(exc in ctx for exc in palabras_extender_opcional):
            continue
        try:
            val = int(match.group(1))
            if 250 <= val <= 1200:
                return val
        except ValueError:
            pass
    return None


def _extraer_salud_bateria(texto: str) -> Tuple[Optional[int], Optional[int]]:
    """
    Extrae el estado de salud real de la batería (SoH en %, ej. 90% en Upway o Bike Ocasión)
    y el número de ciclos de carga diagnosticados cuando están presentes en la ficha.
    Devuelve (salud_pct, ciclos).
    """
    if not texto:
        return None, None

    texto_norm = texto.replace("\u202f", " ").replace("\u00a0", " ")
    salud_pct: Optional[int] = None
    ciclos: Optional[int] = None

    patrones_salud = (
        r"estado\s+de\s+salud\s*[:\-]?\s*(\d{2,3})\s*%",
        r"conserva\s+el\s+(\d{2,3})\s*%\s+de\s+(?:su\s+)?capacidad",
        r"capacidad\s+(?:restante|real|comprobada|residual|actual)\s*(?:es\s+del\s*|:\s*|\-\s*)?(\d{2,3})\s*%",
        r"(?:salud|estado|rendimiento|vida\s+[úu]til|condici[óo]n)\s+(?:de\s+(?:la\s+)?)?bater[ií]a\s*[:\-]?\s*(\d{2,3})\s*%",
        r"bater[ií]a\s+(?:al|con(?:\s+el)?)\s*(\d{2,3})\s*%\s*(?:de\s+capacidad|de\s+salud)?",
        r"diagn[óo]stico\s+(?:de\s+)?bater[ií]a\s*[:\-]?\s*(\d{2,3})\s*%",
        r"test\s+(?:de\s+)?bater[ií]a\s*[:\-]?\s*(\d{2,3})\s*%",
        r"%\s*bater[ií]a\s*[:\-]?\s*(\d{2,3})\s*%?",
        r"\bsoh\s*[:\-]?\s*(\d{2,3})\s*%",
    )
    for patron in patrones_salud:
        m = re.search(patron, texto_norm, re.IGNORECASE)
        if m:
            val = int(m.group(1))
            if 40 <= val <= 100:
                salud_pct = val
                break

    # Si dice explícitamente "batería nueva", "batería sustituida", "batería reemplazada",
    # "batería a estrenar" o en Upway "Batería Estado: Nueva" / "Batería Estado: Reemplazada"
    if salud_pct is None:
        if re.search(
            r"bater[ií]a\s+(?:estado\s*:\s*)?(?:nueva|reemplazada|sustituida|a\s+estrenar)\b|"
            r"(?:bater[ií]a\s+de\s+reemplazo|bater[ií]a\s+sin\s+usar)\b",
            texto_norm,
            re.IGNORECASE,
        ):
            salud_pct = 100
            if ciclos is None:
                ciclos = 0

    patrones_ciclos = (
        r"(?:n[úu]mero|n[ºo]|n\.º)\s+de\s+ciclos(?:\s+de\s+carga)?(?:\s+de\s+la\s+bater[ií]a)?\s*[:\-]?\s*(\d{1,4})\b",
        r"ciclos\s+de\s+carga(?:\s+de\s+la\s+bater[ií]a)?\s*[:\-]?\s*(\d{1,4})\b",
        r"\b(\d{1,4})\s+ciclos\s+de\s+carga\b",
        r"(?:ciclos|recargas|cargas)\s+(?:de\s+)?bater[ií]a\s*[:\-]?\s*(\d{1,4})\b",
        r"bater[ií]a\s*[:\-]?\s*.*?(\d{1,4})\s+ciclos\b",
        r"\b(\d{1,4})\s+ciclos\b",
    )
    for patron in patrones_ciclos:
        m = re.search(patron, texto_norm, re.IGNORECASE)
        if m:
            val_c = int(m.group(1))
            if 0 <= val_c <= 3000:
                ciclos = val_c
                break

    return salud_pct, ciclos


def _extraer_disponibilidad_ficha(
    soup: BeautifulSoup,
    texto_completo: str,
    ignorar_boton_carrito: bool = False,
    variante_m_confirmada: bool = False,
) -> bool:
    """
    Verifica en la ficha de detalle si la bicicleta sigue disponible para compra
    o si está marcada como Reservada, Agotada o Fuera de stock.
    """
    if variante_m_confirmada:
        return True

    if soup is not None:
        if _tiene_marca_disponibilidad_negativa_dom(soup):
            return False

        if not ignorar_boton_carrito and _debe_comprobar_boton_carrito(soup) and _boton_carrito_no_disponible(soup):
            return False

    if texto_completo:
        if re.search(
            r"\b(?:bicicleta\s+reservada|producto\s+agotado|fuera\s+de\s+stock| temporalmente\s+sin\s+stock)\b",
            texto_completo,
            re.IGNORECASE,
        ):
            return False

    return True


PALABRAS_EXCLUSION_EXTENDER = (
    "compatible con", "compatibilidad con", "extender compatible",
    "opcional", "opción de", "opcion de",
    "posibilidad de", "admite", "preparado para", "preparada para",
    "no incluye", "no incluido", "no incluida", "se vende por separado",
    "se adquiere por separado", "sin extender", "sin batería adicional",
)


def _extraer_range_extender(texto: str) -> Optional[int]:
    """
    Detecta si una bicicleta incluye un Range Extender o segunda batería externa.
    Distingue inclusión real ("+ extender", "incluye batería externa 252wh", "con range extender")
    frente a mera compatibilidad de catálogo ("compatible con extender", "opcional", "no incluido").

    Devuelve la capacidad en Wh del extender (int) o None si no incluye.
    """
    if not texto:
        return None

    texto_norm = texto.replace("\u202f", " ")
    texto_lower = texto_norm.lower()

    terminos_extender = (
        "extender", "extensor", "range extender", "batería externa", "bateria externa",
        "batería adicional", "bateria adicional", "batería suplementaria", "bateria suplementaria",
        "segunda batería", "segunda bateria", "2 baterías", "2 baterias",
        "batería extra", "bateria extra", "xpro", "x-pro", "powermore",
    )
    if not any(t in texto_lower for t in terminos_extender):
        return None

    palabras_exclusion = PALABRAS_EXCLUSION_EXTENDER

    termino_bateria = (
        r"(?:range\s*extender|extender|extensor(?:\s+de\s+(?:rango|bater[ií]a))?|"
        r"bater[ií]a\s+(?:externa|adicional|extra|suplementaria|secundaria)|"
        r"(?:segunda|2ª|2a)\s+bater[ií]a|"
        r"x-?pro|powermore)"
    )

    # 1a. Rama directa con Wh/W explícito tras el término del extender (misma cláusula, sin cruzar comas ni 'motor')
    patron_directo = re.finditer(
        rf"(?:\+|con|incluye|incluido|incluida|regalo|segunda|extra|pack)\s+[^.,;\n]{{0,35}}?"
        rf"{termino_bateria}"
        rf"[^.,;\n]{{0,25}}?(\d{{3}})\s*wh?\b",
        texto_norm,
        re.IGNORECASE,
    )
    for m in patron_directo:
        fragmento = m.group(0).lower()
        if any(exc in fragmento for exc in palabras_exclusion):
            continue
        if re.search(r"\b(?:motor|potencia|pico)\b", fragmento):
            continue
        val = int(m.group(1))
        if 140 <= val <= 380:
            return val

    # 1b. Rama inversa ("252Wh range extender incluido"), descartando baterías internas previas
    patron_inverso = re.finditer(
        rf"(\d{{3}})\s*wh\b[^.,;\n]{{0,25}}?"
        rf"{termino_bateria}"
        rf"[^.,;\n]{{0,35}}?(?:incluid[oa]|de\s+regalo|\+)",
        texto_norm,
        re.IGNORECASE,
    )
    for m in patron_inverso:
        inicio = max(0, m.start() - 30)
        ctx_previo = texto_norm[inicio:m.start()].lower()
        if any(b_int in ctx_previo for b_int in ("interna", "principal", "integrada", "batería", "bateria")):
            continue
        fragmento = m.group(0).lower()
        if any(exc in fragmento for exc in palabras_exclusion):
            continue
        val = int(m.group(1))
        if 140 <= val <= 380:
            return val

    # 2. Patrón de inclusión nominal sin Wh explícito -> inferir por marca/modelo
    patrones_inclusion = (
        r"\+\s*(?:range\s*extender|extender|extensor(?:\s+de\s+(?:rango|bater[ií]a))?|bater[ií]a\s+externa|x-?pro|powermore)\b",
        r"\bincluye\s+(?:range\s*extender|extender|extensor(?:\s+de\s+(?:rango|bater[ií]a))?|bater[ií]a\s+externa|segunda\s+bater[ií]a|x-?pro|powermore)\b",
        r"\bcon\s+(?:range\s*extender|extender|extensor(?:\s+de\s+(?:rango|bater[ií]a))?|bater[ií]a\s+externa|bater[ií]a\s+adicional|x-?pro|powermore)\b",
        r"\b(?:range\s*extender|extender|extensor(?:\s+de\s+(?:rango|bater[ií]a))?|bater[ií]a\s+externa|x-?pro|powermore)\s+incluid[oa]\b",
        r"\b(?:2|dos)\s+bater[ií]as\s+incluidas\b",
        r"(?:^|[\n•\-\*])\s*(?:range\s*extender|extensor(?:\s+de\s+(?:rango|bater[ií]a))?|bater[ií]a\s+externa|powermore)\b(?:\s+[\w]{1,12})*\s*(?:$|[\n,;])",
    )

    for patron in patrones_inclusion:
        for m in re.finditer(patron, texto_norm, re.IGNORECASE):
            inicio = max(0, m.start() - 50)
            fin = min(len(texto_norm), m.end() + 50)
            contexto = texto_norm[inicio:fin].lower()
            if any(exc in contexto for exc in palabras_exclusion):
                continue

            if any(k in texto_lower for k in ("orbea", "rise")):
                return 252
            if any(k in texto_lower for k in ("bh", "ilynx", "atomx", "xpro", "x-pro")):
                return 180
            if any(k in texto_lower for k in ("specialized", "levo sl", "kenevo sl")):
                return 160
            if any(k in texto_lower for k in ("trek", "fuel exe", "scott lumen", "tq")):
                return 160
            if "powermore" in texto_lower:
                return 250
            if any(k in texto_lower for k in ("fazua", "ride 60")):
                return 210
            return 250

    return None



def _parsear_entero_km(raw_num: str) -> Optional[int]:
    """Convierte '1.250', '2.293,8' o '150,4' en entero redondeado sin concatenar decimales."""
    if not raw_num:
        return None
    limpio = raw_num.strip()
    try:
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})*,\d{1,2}", limpio):
            return int(round(float(limpio.replace(".", "").replace(",", "."))))
        if re.fullmatch(r"\d+,\d{1,2}", limpio):
            return int(round(float(limpio.replace(",", "."))))
        if re.fullmatch(r"\d{1,3}(?:,\d{3})*\.\d{1,2}", limpio):
            return int(round(float(limpio.replace(",", ""))))
        if re.fullmatch(r"\d+\.\d{1,2}", limpio):
            return int(round(float(limpio)))
        return int(limpio.replace(".", "").replace(",", ""))
    except ValueError:
        return None


def _normalizar_km_existente(valor: Any) -> Optional[int]:
    """
    Normaliza un valor de kilómetros si ya viene como int, float o string numérico/etiquetado.
    Devuelve int si es válido (0 <= km <= 99999) o None si no existe/no es válido.
    """
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float)):
        val_int = int(round(float(valor)))
        return val_int if 0 <= val_int <= 99999 else None
    if isinstance(valor, str):
        limpio = valor.strip()
        if not limpio or limpio in ("-", "null", "none", "n/a"):
            return None
        if re.fullmatch(r"\d[\d.,]*", limpio):
            val_int = _parsear_entero_km(limpio)
            return val_int if (val_int is not None and 0 <= val_int <= 99999) else None
        return _extraer_km(limpio)
    return None


def _descargar_bytes_imagen(img_url: str) -> Optional[bytes]:
    """Descarga los bytes de una imagen de galería usando cabeceras de navegador real."""
    headers = {
        "User-Agent": cfg.USER_AGENTS[0] if getattr(cfg, "USER_AGENTS", None) else "Mozilla/5.0",
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    }
    try:
        r = requests.get(img_url, headers=headers, timeout=10)
        if r.status_code == 200 and len(r.content) >= 2500:
            return r.content
    except Exception:
        pass

    if SCRAPLING_AVAILABLE:
        try:
            rotator = crear_proxy_rotator()
            kwargs_img = {"impersonate": "chrome120", "timeout": 12}
            if rotator is not None:
                kwargs_img["proxy_rotator"] = rotator
            page = Fetcher.get(img_url, **kwargs_img)
            body = getattr(page, "body", None)
            if page.status == 200 and body and len(body) >= 2500:
                return bytes(body)
        except Exception:
            pass
    return None


def _parsear_respuesta_km_vision(texto_json: str) -> Optional[int]:
    """Extrae el entero de kilómetros del JSON devuelto por Gemini Vision."""
    if not texto_json:
        return None
    limpio = texto_json.replace("```json", "").replace("```", "").strip()
    match = re.search(r"\{.*\}", limpio, re.DOTALL)
    if match:
        limpio = match.group(0)
    try:
        parsed = json.loads(limpio)
    except Exception:
        return None
    if not isinstance(parsed, dict):
        return None

    for key in ("km", "odometer_total_km", "total_km", "kilometros", "odometro"):
        km_val = parsed.get(key)
        if km_val is not None and not isinstance(km_val, bool):
            if isinstance(km_val, (int, float)) and 0 < km_val <= 99999:
                return int(round(float(km_val)))
            if isinstance(km_val, str):
                norm = _normalizar_km_existente(km_val)
                if norm is not None and norm > 0:
                    return norm
    return None


def _extraer_km_de_imagenes(
    soup: Optional[BeautifulSoup] = None,
    url_ficha: str = "",
    img_urls: Optional[List[str]] = None,
) -> Optional[int]:
    """
    Si la tienda no incluye el kilometraje en la ficha de texto ni en el SKU,
    pero incluye fotografías del cuentakilómetros/odómetro del display en la galería
    (caso habitual en Buhobike segunda mano), inspecciona las imágenes de la galería
    con Gemini Flash Vision para extraer el valor exacto de km.
    """
    if not cfg.GEMINI_API_KEY:
        return None

    candidatas = list(img_urls) if img_urls else _recolectar_urls_imagenes_ficha(soup, url_ficha=url_ficha)
    if not candidatas:
        return None

    candidatas = candidatas[:6]
    imagenes_b64: List[Tuple[str, str]] = []
    for img_url in candidatas:
        raw_bytes = _descargar_bytes_imagen(img_url)
        if raw_bytes:
            b64 = base64.b64encode(raw_bytes).decode("utf-8")
            mime = "image/webp" if img_url.lower().endswith(".webp") else (
                "image/png" if img_url.lower().endswith(".png") else "image/jpeg"
            )
            imagenes_b64.append((img_url, mime, b64))

    if not imagenes_b64:
        return None

    prompt = (
        'Analiza estas imágenes de la galería de una bicicleta eléctrica o su display. '
        'Si en alguna imagen ves una pantalla, display o ciclocomputador mostrando el odómetro '
        'o kilometraje total acumulado (ODO / km / dst), devuelve el número entero de kilómetros '
        'en formato JSON: {"km": 1234}. '
        'Si en ninguna imagen se ve el kilometraje acumulado en pantalla, devuelve estrictamente {"km": null}.'
    )

    modelos_vision = ["gemini-3.5-flash-lite"]
    for m in getattr(cfg, "GEMINI_MODELS", []):
        if m not in modelos_vision:
            modelos_vision.append(m)

    parts: List[dict] = [{"text": prompt}]
    for _, mime, b64 in imagenes_b64:
        parts.append({"inline_data": {"mime_type": mime, "data": b64}})

    payload = {
        "contents": [{"parts": parts}],
        "generationConfig": {
            "temperature": 0.0,
            "responseMimeType": "application/json",
        },
    }

    for model in modelos_vision:
        url_api = f"{cfg.GEMINI_API_URL.format(model=model)}?key={cfg.GEMINI_API_KEY}"
        gen_cfg_v = dict(payload["generationConfig"])
        if "3-flash" in model:
            gen_cfg_v["thinkingConfig"] = {"thinkingBudget": 0}
        payload_m = {**payload, "generationConfig": gen_cfg_v}
        try:
            res = requests.post(url_api, json=payload_m, timeout=20)
            if res.status_code != 200:
                log.debug(f"[Visión IA {model}] HTTP {res.status_code}: {res.text[:160]}")
                continue
            data = res.json()
            res_parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
            txt = "".join(p.get("text", "") for p in res_parts if "text" in p)
            km_detectado = _parsear_respuesta_km_vision(txt)
            if km_detectado is not None:
                log.info(
                    f"[Visión IA {model}] Odómetro detectado en galería ({len(imagenes_b64)} fotos): {km_detectado} km"
                )
                return km_detectado
            # Si el modelo respondió válidamente {"km": null}, no hay odómetro en las fotos
            if '"km": null' in txt.lower() or '"km":null' in txt.lower():
                return None
        except Exception as e:
            log.debug(f"[Visión IA {model}] Excepción analizando galería: {e}")
            continue

    return None


def _extraer_km(texto: str) -> Optional[int]:
    texto_norm = texto.replace("\u202f", " ")

    # 1. Patrones con '< 5 km' o '< 10 km' (típicos de Upway o filtros de reestreno)
    match_menor = re.search(r"<\s*(\d+)\s*km\b", texto_norm, re.IGNORECASE)
    if match_menor:
        return int(match_menor.group(1))

    # 2. Patrones con etiqueta explícita de odómetro / kilometraje del vehículo
    # Ej: "Kilometraje: 1.250 km", "Odómetro: 3400 km", "Km: 1.837" ("recorrido" exige sufijo km para no capturar mm de horquilla)
    for match_etiqueta in re.finditer(
        r"\b(?:"
        r"(?:kilometraje|kil[oó]metros|kilometros|od[oó]metro|odometro)\s*[:\-]?\s*(\d[\d.,]*)\s*(?:kms?\b)?(?!\s*mm\b)"
        r"|kms?\s*[:\-]\s*(\d[\d.,]*)\s*(?:kms?\b)?(?!\s*mm\b)"
        r"|(?:recorrido|rodaje)\s*[:\-]?\s*(\d[\d.,]*)\s*(?:kms?|kil[oó]metros?)\b(?!\s*mm\b)"
        r")",
        texto_norm,
        re.IGNORECASE,
    ):
        raw_num = match_etiqueta.group(1) or match_etiqueta.group(2) or match_etiqueta.group(3)
        val = _parsear_entero_km(raw_num)
        if val is not None and 0 <= val <= 99999:
            return val

    # 3. Fallback general: buscar 'XXXX km'/'kms'/'kilómetros' acotado a su frase (sin cruzar '.')
    for match in re.finditer(r"(\d[\d.,]*)\s*(?:kms?|kil[oó]metros?)\b", texto_norm, re.IGNORECASE):
        frag_prev = re.split(r"[.;!\n]", texto_norm[max(0, match.start() - 80):match.start()])[-1].lower()
        frag_post = re.split(r"[.;!\n]", texto_norm[match.end():min(len(texto_norm), match.end() + 80)])[0].lower()
        contexto_total = f"{frag_prev} {frag_post}"

        palabras_bloqueadas = (
            "engrasar", "engrase", "engrasado", "cera", "mantenimiento",
            "cambies la cadena", "cambiar la cadena", "cambiar cadena", "cambio de cadena",
            "después de la compra", "tras la compra", "autonomía", "autonomia", "alcance",
            "da para", "en eco", "en modo eco", "modo eco", "en turbo", "modo turbo",
            "en trail", "modo trail", "en boost", "con una carga", "por carga",
            "maxima potencia", "máxima potencia",
            "radio", "distancia", "radio de", "a menos de", "garantía de",
        )
        if any(p in contexto_total for p in palabras_bloqueadas):
            continue

        val = _parsear_entero_km(match.group(1))
        if val is not None and 0 <= val <= 99999:
            return val

    return None


def _extraer_motor(texto: str) -> Optional[str]:
    texto_lower = texto.lower()
    patrones_motor = [
        (r"\bshimano\b.{0,25}?\bep801\b", "Shimano EP801"),
        (r"\bshimano\b.{0,25}?\bep8(?:00)?[\-\s]*rs\b", "Shimano EP8 RS"),
        (r"\bshimano\b.{0,25}?\bep8(?:00)?\b", "Shimano EP8"),
        (r"\bshimano\b.{0,25}?\bep6(?:00)?\b", "Shimano EP6"),
        (r"\bbosch\b.{0,30}?\bperformance\s+line\s+sx\b|\bbosch\s+sx\b", "Bosch Performance Line SX"),
        (r"\bbosch\b.{0,30}?\bperformance\s+line\s+cx\b|\bbosch\s+cx\b", "Bosch Performance Line CX"),
        (r"\bbosch\b.{0,30}?\bperformance\s+line\b", "Bosch Performance Line"),
        (r"\bbh\s*2exmag\b|\b2exmag\b|\bbh\s*2e\b", "BH 2EXMAG"),
        (r"\bfazua\b.{0,25}?\bride\s*60\b", "Fazua Ride 60"),
        (r"\bfazua\b", "Fazua"),
        (r"\btq\b.{0,25}?\bhpr\s*\d*\b|\bmotor\s+tq\b", "TQ HPR50"),
        (r"\bmahle\b", "Mahle"),
        (r"\bspecialized\b.{0,20}?\bsl\b", "Specialized SL"),
        (r"\bbrose\b", "Brose"),
        (r"\byamaha\b.{0,25}?\bpw[\-\s]*x3\b", "Yamaha PW-X3"),
        (r"\byamaha\b", "Yamaha"),
        (r"\bgiant\b.{0,20}?\bsyncdrive\b|\bsyncdrive\b", "Giant SyncDrive"),
    ]
    for patron, nombre in patrones_motor:
        if re.search(patron, texto_lower):
            return nombre
    return None


def _extraer_talla(texto: str) -> Optional[str]:
    # 0. Tallas compuestas explícitas (ej. "Talla M/L", "Size S/M") antes que letra suelta
    m_comp = re.search(
        r"\b(?:Talla|Size|T)\s*[:.\-]?\s*(S\s*/\s*M|M\s*/\s*L|L\s*/\s*XL)\b",
        texto,
        re.IGNORECASE,
    )
    if m_comp:
        return re.sub(r"[\s/]+", "", m_comp.group(1)).upper()

    patrones_directos = [
        r"\btalla\s*:\s*([A-Za-z0-9]+)\b",
        r"\b(?:Talla|Size)\s*[:.\-]?\s*(XXL|XL|XS|SM|ML|MD|LA|LG|S|M|L)\b",
        r"(?<!\w)[tT]\.(?!\d)\s*(XXL|XL|XS|SM|ML|MD|LA|LG|S|M|L)\b",
        r"\b(?:Talla|T)[\s\-]+(XXL|XL|XS|SM|ML|MD|LA|LG|S|M|L)\b",
    ]
    for p in patrones_directos:
        m = re.search(p, texto, re.IGNORECASE)
        if m:
            t_raw = m.group(1).upper()
            t_norm = cfg.normalizar_codigo_talla(t_raw)
            if t_norm and t_raw in ("XS", "S", "M", "L", "XL", "XXL", "SM", "ML", "MD", "LA", "LG"):
                return t_norm
            if t_raw in ("50", "51", "52", "53", "54", "55", "56", "57", "58", "59", "60", "61", "62", "17", "18", "19", "20", "21"):
                m_eq = re.search(r"\b(?:5\d|1\d)\s*\(\s*(XS|S|M|L|XL)\b", texto, re.IGNORECASE)
                if m_eq:
                    return m_eq.group(1).upper()
                return t_raw

    m_spec = re.search(
        r"\b(?:Talla|Size|Cuadro)\s*[:.\-]?\s*S([1-6])\b(?:\s*\(\s*(XS|S|M|L|XL|XXL)\s*\))?",
        texto,
        re.IGNORECASE,
    )
    if m_spec:
        if m_spec.group(2):
            return m_spec.group(2).upper()
        mapa_spec = {"1": "XS", "2": "S", "3": "M", "4": "L", "5": "XL", "6": "XXL"}
        return mapa_spec.get(m_spec.group(1))

    m_word = re.search(
        r"\b(?:Talla|Size)\s*[:.\-]?\s*(PEQUE[NÑ]A|SMALL|MEDIANA|MEDIUM|GRANDE|LARGE)\b",
        texto,
        re.IGNORECASE,
    )
    if m_word:
        w = m_word.group(1).upper()
        if w in ("PEQUEÑA", "PEQUENA", "SMALL"):
            return "S"
        if w in ("MEDIANA", "MEDIUM"):
            return "M"
        if w in ("GRANDE", "LARGE"):
            return "L"

    return None


def _detectar_suspension_trasera(texto: str) -> Optional[bool]:
    texto_lower = texto.lower()
    negativos = [
        "no tiene suspensión trasera", "sin amortiguador", "solo horquilla",
        "hardtail", "semirrígida", "semirrigida", "sin suspensión trasera", "no amortiguador",
    ]
    if any(k in texto_lower for k in negativos):
        return False
    positivos = [
        "amortiguador", "suspensión trasera", "doble suspensión", "doble suspension",
        "full suspension", "full-suspension", "suspension trasera",
    ]
    if any(k in texto_lower for k in positivos):
        return True
    if re.search(r"\br[ií]gid[ao]\b", texto_lower):
        return False
    return None


def _extraer_cuadro(texto: str) -> Optional[str]:
    texto_lower = texto.lower()
    if re.search(r"\b(carbono|carbon|fibra de carbono)\b", texto_lower):
        return "Carbono"
    if re.search(r"\b(aluminio|aluminium|aluminum|alloy)\b", texto_lower):
        return "Aluminio"
    return None


def _extraer_componentes(texto: str) -> Optional[str]:
    texto_lower = texto.lower()
    partes = []
    if re.search(r"\b(xt|xtr|axs|x01|xx1|gx\s+eagle)\b", texto_lower):
        partes.append("XT/AXS")
    elif re.search(r"\bshimano\s+slx\b|\bslx\b", texto_lower):
        partes.append("Shimano SLX")
    elif re.search(r"\bshimano\s+deore\b", texto_lower):
        partes.append("Shimano Deore")
    elif re.search(r"\bsram\s+gx\b", texto_lower):
        partes.append("SRAM GX")

    if re.search(r"\b(kashima|ultimate|factory)\b", texto_lower):
        partes.append("Suspensión premium")
    elif re.search(r"\bfox\s+(?:34|36|38|float)\b", texto_lower):
        partes.append("Fox Float")
    elif re.search(r"\bmarzocchi\s+bomber\b", texto_lower):
        partes.append("Marzocchi Bomber")
    elif re.search(r"\brock\s*shox\s+(?:sid|pike|lyrik|revelation|deluxe)\b", texto_lower):
        partes.append("RockShox")

    if partes:
        return "; ".join(partes)
    return None


_RE_CONTEXTO_FRENO_MM = re.compile(
    r"\b(?:freno|frenos|disco|discos|rotor|rotores|brake|brakes|shimano\s+(?:mt|br)|"
    r"tektro|magura|sram\s+(?:db|level|code|guide)|pinza|sm-?rt|centerline)\b",
    re.IGNORECASE,
)


def _extraer_recorrido(texto: str) -> Optional[int]:
    """
    Extrae el recorrido de suspensión en mm (ej. 100, 120, 130, 140, 150, 160 mm).
    Prioriza etiquetas explícitas de recorrido/travel o suspensiones reconocidas,
    descartando diámetros de disco de freno (ej. '180/180 mm').
    Rango válido e-MTB: 100 <= mm <= 180.
    """
    texto_norm = texto.replace("\u202f", " ")

    # 1. Patrones explícitos con etiqueta de recorrido / travel
    for p in (
        r"\b(?:recorrido(?:\s+(?:de\s+)?suspensi[oó]n|\s+horquilla|\s+delantero|\s+trasero)?|travel)\s*[:\-]?\s*(\d{2,3})\s*mm\b",
        r"\b(\d{2,3})\s*mm\s*(?:de\s+)?(?:recorrido|travel)\b",
    ):
        for m in re.finditer(p, texto_norm, re.IGNORECASE):
            val = int(m.group(1))
            if 100 <= val <= 180:
                return val

    # 2. Patrones con marcas/modelos de suspensión o cuadro y recorrido explícito
    m_susp = re.search(
        r"\b(?:fox\s*(?:32|34|36|38|float)?|rock\s*shox\s*(?:sid|pike|lyrik|revelation|yari|deluxe)?|sr\s+suntour\s*\w*|marzocchi|ohlins|horquilla|amortiguador|cuadro)\b.{0,30}?\b(\d{2,3})\s*mm\b",
        texto_norm,
        re.IGNORECASE,
    )
    if m_susp:
        val = int(m_susp.group(1))
        if 100 <= val <= 180:
            return val

    # 3. Patrón '140/140 mm' excluyendo contexto de frenos ('FRENOS Shimano MT201 180/180 mm')
    for m in re.finditer(r"\b(\d{2,3})\s*/\s*\d{2,3}\s*mm\b", texto_norm, re.IGNORECASE):
        ctx = texto_norm[max(0, m.start() - 45):m.start()]
        if _RE_CONTEXTO_FRENO_MM.search(ctx):
            continue
        val = int(m.group(1))
        if 100 <= val <= 180:
            return val

    return None


def _extraer_modalidad(texto: str) -> Optional[str]:
    texto_lower = texto.lower()
    patrones_modalidad = [
        (r"\bdowncountry\b", "Downcountry"),
        (r"\blight\s+e-?mtb\b", "Light e-MTB"),
        (r"\bcross\s+country\b|\bxc\b", "XC"),
        (r"\ball\s+mountain\b", "All Mountain"),
        (r"\benduro\b", "Enduro"),
        (r"\btrail\b", "Trail"),
    ]
    for patron, nombre in patrones_modalidad:
        if re.search(patron, texto_lower):
            return nombre
    return None


# ---------------------------------------------------------------------------
# API principal
# ---------------------------------------------------------------------------

def completar_desde_duckduckgo(bici: Bicicleta) -> Bicicleta:
    """
    Completa campos críticos faltantes (peso_kg, suspension_trasera, ano) consultando
    DuckDuckGo HTML con caché en disco (TTL 7 días), bloqueo por clave y sin
    envenenamiento por campos parciales ni cacheo de errores HTTP/red.
    """
    faltan_criticos = (
        bici.peso_kg is None or bici.suspension_trasera is None or bici.ano is None
    )
    if not faltan_criticos or not _es_consulta_web_especifica(bici.titulo):
        return bici

    es_wallapop = bici.sitio.lower() == "wallapop"
    prefijo = "" if es_wallapop else f"{bici.sitio} "
    consulta = f"{prefijo}{bici.titulo} especificaciones peso kg año".strip()
    cache_key = f"ddg_v2:{consulta.lower()}"

    with _obtener_lock_ddg(cache_key):
        cache_hit = _buscar_en_cache(cache_key)
        ahora = time.time()
        if cache_hit and (ahora - float(cache_hit.get("ts", 0))) < DDG_CACHE_TTL_SEG:
            detalle_cache = cache_hit.get("detalle") or {}
            if detalle_cache:
                bici = _aplicar_detalle(bici, detalle_cache)
            return bici

        try:
            html = _buscar_duckduckgo(consulta)
            if not html or "anomaly-modal" in html or "bots use duckduckgo" in html.lower():
                log.debug(f"[Enriquecedor] DuckDuckGo sin respuesta cacheable para {bici.titulo}")
                return bici

            soup = BeautifulSoup(html, "html.parser")
            fragmentos = []
            for res in soup.select(".result")[:5]:
                titulo_el = res.select_one(".result__a")
                snippet_el = res.select_one(".result__snippet")
                texto = ""
                if titulo_el:
                    texto += titulo_el.get_text(" ", strip=True) + " "
                if snippet_el:
                    texto += snippet_el.get_text(" ", strip=True) + " "
                fragmentos.append(texto)

            detalle: dict = {}
            texto_completo = " ".join(fragmentos)
            if texto_completo:
                # Extraer siempre todos los campos soportados para evitar cache parcial
                peso = _extraer_peso(texto_completo)
                if peso is not None:
                    detalle["peso_kg"] = peso
                ano = _extraer_ano(texto_completo)
                if ano is not None:
                    detalle["ano"] = ano
                susp = _detectar_suspension_trasera(texto_completo)
                if susp is not None:
                    detalle["suspension_trasera"] = "si" if susp else "no"

            if detalle or not (cache_hit and cache_hit.get("detalle")):
                _guardar_en_cache(cache_key, {"ts": ahora, "detalle": detalle})
            if detalle:
                bici = _aplicar_detalle(bici, detalle)
                log.info(
                    f"[Enriquecedor] {bici.titulo} completado desde DuckDuckGo: "
                    f"{list(detalle.keys())}"
                )
        except Exception as e:
            log.warning(f"[Enriquecedor] DuckDuckGo fallo para {bici.titulo}: {e}")

    return bici


def enriquecer_bici(
    bici: Bicicleta,
    url_ficha: Optional[str] = None,
    usar_duckduckgo: bool = True,
    modo_caza: Optional[bool] = None,
) -> Bicicleta:
    """
    Intenta completar datos faltantes de una bici.

    Orden:
      1. Ficha del producto del propio sitio (Scrapling) - si se pasa url_ficha.
      2. DuckDuckGo HTML cacheado - fallback general si usar_duckduckgo=True.

    Solo busca los campos que faltan: peso_kg, suspension_trasera, ano, km,
    talla, bateria_wh, motor, cuadro_material, componentes, modalidad, recorrido_mm.

    Devuelve la bici con los campos que se lograron completar.
    """
    bici.km = _normalizar_km_existente(bici.km)

    faltan = (
        bici.peso_kg is None or bici.suspension_trasera is None or bici.ano is None
        or bici.km is None or bici.talla is None or bici.bateria_wh is None
        or bici.motor is None or bici.cuadro_material is None
        or bici.componentes is None or bici.modalidad is None
        or bici.recorrido_mm is None
    )

    if not faltan:
        return bici

    es_wallapop = bici.sitio.lower() == "wallapop" or (
        bool(url_ficha) and "wallapop.com" in str(url_ficha).lower()
    )

    # Paso 1: ficha del propio sitio (mas fiable) o galería pre-cargada en Wallapop
    if es_wallapop:
        clave_cache = url_ficha or bici.url
        cache_hit = _buscar_en_cache(clave_cache) if clave_cache else None
        if bici.km is None and cache_hit and _normalizar_km_existente(cache_hit.get("km")) is not None:
            bici.km = _normalizar_km_existente(cache_hit.get("km"))
        elif (
            bici.km is None
            and getattr(bici, "imagenes", None)
            and cfg.GEMINI_API_KEY
            and not (cache_hit and cache_hit.get("km_vision_checked"))
        ):
            try:
                km_vis = _extraer_km_de_imagenes(img_urls=list(bici.imagenes)[:6])
                if clave_cache:
                    datos_cache = dict(cache_hit) if cache_hit else {}
                    datos_cache["km_vision_checked"] = True
                    if km_vis is not None:
                        datos_cache["km"] = km_vis
                    _guardar_en_cache(clave_cache, datos_cache)
                if km_vis is not None:
                    bici.km = km_vis
                    log.info(f"[Enriquecedor/Wallapop] Odómetro en imagen para {bici.titulo}: {km_vis} km")
            except Exception as e:
                log.warning(f"[Enriquecedor/Wallapop] Error en Visión IA para {bici.titulo}: {e}")
    elif url_ficha:
        try:
            detalle = _extraer_desde_ficha_sitio(
                url_ficha,
                bici.sitio,
                km_ya_conocido=(bici.km is not None),
                precio_actual=getattr(bici, "precio", None),
                modo_caza=modo_caza,
            )
            if detalle:
                bici = _aplicar_detalle(bici, detalle)
                log.info(
                    f"[Enriquecedor] {bici.titulo} completado desde ficha del sitio: "
                    f"{list(detalle.keys())}"
                )
        except Exception as e:
            log.warning(f"[Enriquecedor] Ficha del sitio fallo para {bici.titulo}: {e}")

    # Paso 2 opcional: DuckDuckGo como fallback con caché
    if usar_duckduckgo:
        bici = completar_desde_duckduckgo(bici)

    return bici


def _aplicar_detalle(bici: Bicicleta, detalle: dict) -> Bicicleta:
    """Aplica los campos del detalle a la bici solo si faltan o actualiza el total con range extender."""
    if detalle.get("disponible") is False:
        bici.disponible = False

    extender = detalle.get("range_extender_wh")
    if extender is not None and bici.range_extender_wh is None:
        bici.range_extender_wh = extender
        if bici.bateria_wh is not None:
            if "bateria_wh" in detalle and detalle["bateria_wh"] > bici.bateria_wh:
                bici.bateria_wh = detalle["bateria_wh"]
            elif bici.bateria_wh <= 600:
                bici.bateria_wh += extender
        if detalle.get("precio_variante_extender"):
            bici.precio = float(detalle["precio_variante_extender"])
            if detalle.get("pvp_variante_extender"):
                bici.pvp_original = float(detalle["pvp_variante_extender"])

    for campo, valor in detalle.items():
        if campo in (
            "range_extender_wh", "bateria_wh", "disponible", "km_vision_checked",
            "cache_ts", "cache_precio", "precio_variante_extender", "pvp_variante_extender",
        ):
            continue
        if valor is not None and getattr(bici, campo, None) is None:
            setattr(bici, campo, valor)

    if "bateria_wh" in detalle and detalle["bateria_wh"] is not None and bici.bateria_wh is None:
        bici.bateria_wh = detalle["bateria_wh"]

    # Bicicleta nueva a estrenar con garantía oficial (ej. Mammoth Bikes km=0, garantia_anos >= 2)
    if getattr(bici, "km", None) == 0 and (getattr(bici, "garantia_anos", 0) or 0) >= 2:
        if getattr(bici, "bateria_salud_pct", None) is None:
            bici.bateria_salud_pct = 100
        if getattr(bici, "bateria_ciclos", None) is None:
            bici.bateria_ciclos = 0

    return bici
