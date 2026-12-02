"""
scrapers/bicispasaje.py
Adaptador para Bicispasaje (bicispasaje.es sobre PrestaShop).
Usa requests directo con cabecera estándar de navegador (evita el cuerpo vacío de Fetcher
y 403 en ordenaciones con parámetros) sobre la categoría /es/395-montana.
"""

from typing import Optional

from scrapers.prestashop_base import PrestaShopBaseScraper


class BicispasajeScraper(PrestaShopBaseScraper):
    """Scraper PrestaShop para e-MTB de montaña nuevas (0 km) en Bicispasaje."""

    usar_requests_primero: bool = True
    PREFIJO_ID: str = "bicispasaje"
    MAX_PAGINAS: int = 5
    TECHO_CORTE_PRECIO: Optional[float] = 4200.0
    RESPETAR_TALLA_URL: bool = False
