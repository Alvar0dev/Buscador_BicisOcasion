# 🚵‍♂️ Buscador de e-MTB de Ocasión

> **Estado: ARCHIVADO (`11/12/2026`)** — Objetivo cumplido (bicicleta adquirida). Automatización, dependencias, cachés y copia local desinstaladas de Windows; código y documentación preservados como archivo histórico en `origin/main`.

Script modular en Python para rastrear automáticamente tiendas profesionales de reacondicionado de bicicletas y encontrar ofertas de bicicletas eléctricas de montaña (e-MTB) doble suspensión que cumplan con filtros estrictos de talla, modalidad, peso, batería y precio.

Cuando encuentra bicicletas aptas tras superar los filtros estrictos, las audita con un **Perito Mecánico Escéptico y Estricto (v2)** y envía por Telegram **1 mejor bicicleta por cada portal con stock** (con rotación ping-pong `#1 -> #2 -> #1` si la mejor opción de una página no cambia entre corridas consecutivas), evitando alertas repetitivas salvo bajadas de precio o verificación de liderazgo.

## Tabla de contenidos

- [¿Qué hace este proyecto?](#qué-hace-este-proyecto)
- [Requisitos estrictos de filtrado](#requisitos-estrictos-de-filtrado)
- [Algoritmo de Nota de Oportunidad (Perito Mecánico Escéptico v2)](#algoritmo-de-nota-de-oportunidad-perito-mecánico-escéptico-v2)
- [Integración con Telegram](#integración-con-telegram)
- [Automatización y programación](#automatización-y-programación)
- [Plataformas objetivo y garantía](#plataformas-objetivo-y-garantía)
- [Arquitectura modular](#arquitectura-modular)
- [Requisitos previos](#requisitos-previos)
- [Instalación](#instalación)
- [Configuración](#configuración)
- [Cómo usar](#cómo-usar)
- [Pruebas](#pruebas)
- [Advertencias importantes](#advertencias-importantes)
- [Próximos pasos y Roadmap](#próximos-pasos-y-roadmap)
- [Por qué se ha construido así (Arquitectura e Ingeniería de Decisiones)](#por-qué-se-ha-construido-así-arquitectura-e-ingeniería-de-decisiones)
- [Proceso de desarrollo y dificultades encontradas](#proceso-de-desarrollo-y-dificultades-encontradas)
- [Estado actual y cierre definitivo](#estado-actual-y-cierre-definitivo-11122026)
- [Modo Caza Black Friday & Cyber Monday (`--modo-caza`)](#26-modo-caza-black-friday--cyber-monday---modo-caza-2611)
- [Auditoría Black Friday y Bloqueo Modelos 2026/2027 (`27/11`)](#27-auditoría-black-friday-en-vivo-y-bloqueo-de-modelos-20262027-2711)
- [Stock Real PrestaShop Color y Talla M (`28/11`)](#28-stock-real-prestashop-color-y-talla-m-y-botón-add-to-cart-2811)
- [Auditoría Cyber Monday, Bloqueo `Raymon Durok` y `--omitir-enviadas` (`30/11`)](#29-auditoría-cyber-monday-bloqueo-raymon-durok-y-modo---omitir-enviadas-3011)
- [Bicispasaje, 3.er grupo PrestaShop `PowerMore` y Trail ligeras (`02/12`)](#30-bicispasaje-3er-grupo-prestashop-accesorio-powermore-y-trail-ligeras-ampliables-0212)
- [Rotación semanal consecutiva hasta 3 ocasiones en Diario (`03/12`)](#31-rotación-semanal-consecutiva-hasta-3-ocasiones-en-diario-y-retorno-0312)
- [Bloqueo Jarifa2, Wilier Karga, failover Sanferbike, Ocasión 2/3 y Retorno #1 (`04/12`)](#32-bloqueo-jarifa2-wilier-karga-failover-sanferbike-ocasión-23-y-retorno-1-0412)
- [Auditoría 05-06/12, sesión proxy, normalización y unificación no-MTB (`06/12`)](#33-auditoría-05-0612-sesión-proxy-normalización-y-unificación-no-mtb-0612)
- [Desinstalación de automatización en Windows y cierre operativo (`09/12`)](#34-desinstalación-de-automatización-en-windows-y-cierre-operativo-0912)
- [Auditoría de archivo, verificación post-12:00 y bloqueo de borrado irreversible (`10/12`)](#35-auditoría-de-archivo-verificación-post-1200-y-bloqueo-de-borrado-irreversible-1012)
- [Archivo definitivo, limpieza de ramas y borrado completo del entorno local (`11/12`)](#36-archivo-definitivo-limpieza-de-ramas-y-borrado-completo-del-entorno-local-1112)
- [Licencia](#licencia)

---

## ¿Qué hace este proyecto?

Este script rastrea diariamente las secciones de e-MTB doble suspensión de portales de reacondicionado, anuncios geolocalizados de Wallapop (radio de 50 km desde Fuenlabrada, Madrid) y **7 tiendas oficiales españolas online de bicicletas nuevas (`0 km`, 3 años de garantía)** para compra en toda España:

- **Bike Ocasión** (bike-ocasion.com)
- **Buhobike** (buhobike.com — nuevas + segunda mano)
- **Upway** (upway.es)
- **Mammoth Bikes** (mammothbikes.com — nuevas `0 km`)
- **Sanferbike** (sanferbike.com — nuevas `0 km`, stock en vivo por talla)
- **Bicimarket** (bicimarket.com — nuevas `0 km`, faceta Doble Suspensión)
- **Escapa** (escapa.com — nuevas `0 km`, BigCommerce + stock por `BCData`)
- **Fabregues Bicicletas** (fabreguesbicicletas.com — nuevas `0 km` + *Test Ride*)
- **Bicispasaje** (bicispasaje.es — nuevas `0 km`, PrestaShop + sondeo `PowerMore +250 Wh`)
- **Wallapop** (es.wallapop.com — radio estricto `<= 50 km` desde Fuenlabrada + búsqueda local por modelos clave)

Para cada bicicleta encontrada aplica una serie de filtros estrictos y, si pasa, le asigna una **Nota de Oportunidad del 0 al 10**. Solo las bicicletas con nota **≥ 8.0** se guardan en una base de datos local SQLite y se envían por Telegram para evitar alertas duplicadas (salvo que bajen de precio).

La ejecución automática en Windows Task Scheduler (`BuscadorBiciOcasion`) estuvo programada todos los días a las **12:00** (`python main.py --once`) hasta su desinstalación el `09/12/2026` tras completarse la compra de la bicicleta, mientras que el modo demonio integrado (`python main.py` con `schedule`) utiliza `config.HORA_EJECUCION` (**12:30**).

---

## Requisitos estrictos de filtrado

| ID | Requisito | Detalle |
|----|-----------|---------|
| **S0** | Disponibilidad | Exclusivamente unidades **en stock** (se descartan preventivamente unidades marcadas como *Reservada*, *Agotada*, *Vendida* o *Sin stock*). |
| **S1** | Talla | Exclusivamente **Talla M** (aprox. 165 cm - 179 cm). |
| **S2** | Modalidad | Estrictamente **XC / Cross Country / Downcountry puro (`<= 130 mm`)** (bloquea Trail `>= 140 mm`, All Mountain y Enduro aunque sean ligeras). |
| **S3** | Peso | Máximo **19 kg** (se priorizan cuadros de carbono y motores ligeros; se descartan modelos > **21 kg**). |
| **S4** | Batería | En flujo diario: estrictamente **> 500 Wh** (interna + Range Extender incluido). En Beast/Sniper: **> 500 Wh** reales en oferta o pre-filtrado XC (`<= 130 mm`) y Trail ligera (`<= 150 mm`, `< 19.5 kg` base) con `400–499 Wh` ampliable (`Bosch SX +250 Wh PowerMore` o `Fazua +210 Wh`) dentro del tope (`3.500 / 4.000 €`), requiriendo variante con extender confirmada para disparar alerta. |
| **S5** | Precio principal | Rango de **2.000 € a 3.000 €**. |
| **S6** | Precio excepcional | Hasta **3.300 €** en flujo general, o hasta **3.500 €** en diario solo para **Unicornios XC** (`>= 600 Wh`, `<= 500 km`, `< 19 kg`, `<= 130 mm`). |

---

## Algoritmo de Nota de Oportunidad (Perito Mecánico Escéptico v2)

El sistema opera bajo las reglas deterministas de un **Perito Mecánico Escéptico y Estricto (`perito_v6_xc`)**: parte de **BASE = 10.0 sin bonos positivos**, prohíbe inventar componentes, aplica física realista anti-optimismo de peso (`Full Power + >= 625 Wh` o sin batería confirmada `>= 22.5 kg` salvo excepciones ligeras explícitas), distingue modelos XC (`<= 130 mm`: `BH iLynx Race`, `Wilier Urta Hybrid`, `Scott Lumen <= 130 mm`, `BMC Fourstroke AMP LT`, `Focus VAM2 SL`) de modelos Trail (`>= 140 mm`: `Orbea Rise`, `BH iLynx Trail`, `KTM Macina Scarp SX`, `Moterra SL`, `Levo SL`, `Fuel EXe`), corrige erratas de motor (`BH iLynx Race/Trail` sin `+` = `BH 2EXMAG` cerrado; `BH iLynx+` = `Shimano EP801` abierto; `Orbea Rise 2021-2022` = `EP8-RS`; `2025+` = `EP801-RS Gen2`; `Bosch` = solo taller oficial sin SoH en app de usuario) y limita la nota final mediante **Líneas Rojas**:

| Línea Roja Eliminatoria | Tope de Nota |
|-------------------------|--------------|
| Talla distinta de `M` (`S`, `L`, `XL`, etc.) | **0.0 / 10** (`DESCARTADA`) |
| Batería interna/total `< 500 Wh` | **4.0 / 10** (`DESCARTADA`) |
| Peso real o estimado `> 21.0 kg` | **4.0 / 10** (`DESCARTADA`) |
| Kilometraje `> 6.000 km` | **4.5 / 10** (`DESCARTADA`) |
| Anuncio genérico sin marca ni modelo identificable | **4.5 / 10** (`DESCARTADA`) |

### 1. Kilometraje y Desgaste (incluye contradicciones)
* **0 a 1.000 km** (sin contradicciones): **-0.0 pts**
* **1.001 a 2.000 km**: **-1.0 pt**
* **2.001 a 4.000 km**: **-2.5 pts**
* **4.001 a 6.000 km**: **-3.5 pts**
* **> 6.000 km**: **-4.5 pts** (activa Línea Roja `4.5`)
* **No especificado o contradicción** (`"NUEVA"` / `"ESTRENAR"` + `km > 50`): **-2.0 pts** (o mantiene la resta mayor de tramo si supera `2.000 km` mediante `min(delta_km, -2.0)`).

### 2. Peso Real Estimado (sin bonos y anti-optimismo)
* **<= 19.0 kg**: **-0.0 pts**
* **19.1 a 20.0 kg**: **-0.5 pts**
* **20.1 a 21.0 kg**: **-1.5 pts**
* **> 21.0 kg**: **-6.0 pts** (activa Línea Roja `4.0`)

### 3. Motor, Diagnosis y Batería (SoH / Ciclos)
* **Shimano EP8 / EP801 / EP6** (incluida `BH iLynx+`) o **Specialized**: **-0.0 pts** (auditables vía app propia o PCE02).
* **Bosch Performance CX / SX** sin informe oficial completo de taller: **-0.5 pts** (Bosch no expone ciclos ni SoH en la app de usuario).
* **Motor propietario cerrado** (`BH 2EXMAG` sin `+`, `Brose` antiguo, otros): **-0.5 pts** (`<= 2.000 km`) o **-1.0 pt** (`> 2.000 km` / desconocido).
* **Penalización extra sin SoH ni ciclos**: **-0.5 pts** adicionales si no aporta SoH/ciclos y tiene `> 1.500 km` o kilometraje desconocido.

### 4. Garantía y Canal de Venta
* **Tienda profesional en España** (`>= 1 año` garantía legal): **-0.0 pts**
* **Tienda extranjera / sin reseñas verificadas**: **-1.0 pt**
* **Particular con factura vigente** (`< 2 años`, detectada vía `tiene_factura`): **-1.0 pt**
* **Particular sin garantía comercial ni mención de factura**: **-1.5 pts**

### 5. Precio y Componentes Declarados
* **2.000 € - 3.000 €** con transmisión 12v (SLX/XT/GX) y suspensiones gama media-alta: **-0.0 pts**
* **Precio 3.001 € - 3.150 €** (margen negociable): **-0.5 pts** | **> 3.150 €**: **-2.0 pts**
* **Montaje básico/obsoleto** (`10v/11v`, frenos `MT200/MT401`, horquilla básica) costando `> 2.400 €`: **-0.5 a -1.0 pt**
* **Componentes principales no detallados** en el anuncio (`NO ESPECIFICADO`): **-1.5 pts**

---

## Integración con Telegram

El script usa la API de Telegram vía `requests` y envía un mensaje en **Markdown** con:

- Título de la bicicleta y precio.
- **Nota de Oportunidad destacada** (ej. 🔥 8.5/10).
- Kilómetros, capacidad de batería y material del cuadro.
- **Desglose breve** de por qué sacó esa nota.
- **Enlace directo de compra**.
- **Segmentación sonora (TODO 3)**: Las ofertas normales y el Heartbeat se entregan en silencio (`disable_notification=True`). Únicamente los verdaderos **Mega Chollos** (Nota $\ge$ 9.0 y dto $\ge$ 50% vs PVP nuevo) disparan notificación sonora/prioritaria con timbre (`disable_notification=False`), configurable mediante `TELEGRAM_SILENCIAR_OFERTAS_NORMALES=true`.
- **Canal exclusivo Black Friday (`Black_Bike_Beast`)**: Segundo bot independiente (`TELEGRAM_BOT_TOKEN_BLACK_FRIDAY` y `TELEGRAM_CHAT_ID_BLACK_FRIDAY`, con fallback a `TELEGRAM_CHAT_ID`) que vigila e-MTB **XC/Downcountry (`<= 130 mm`) nuevas o de exposición (`<= 50 km`, Talla M, `< 21.0 kg`, `>= 500 Wh` — o XC ligero Fazua `420–430 Wh` con margen `<= 3.050 €` para añadir extender `+210 Wh` = `640 Wh` dentro de `3.500 €` —, doble suspensión) hasta `3.500 €`** con descuento real **`>= 35%` sobre PVP** (`nota_bf >= 7.5/10`), sin alterar el techo diario de `3.300 €` (salvo unicornios XC `>= 600 Wh` y `<= 500 km` hasta `3.500 €`). Si `0` unidades cumplen el estricto en presupuesto, envía un informe **Top 3 XC Puro fuera de tope/criterio** (admitiendo en respaldo baterías ligeras TQ `>= 360 Wh`, `km <= 2.000` y advertencia explícita).

Requiere configurar `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` en el archivo `.env` (y opcionalmente `TELEGRAM_BOT_TOKEN_BLACK_FRIDAY` / `TELEGRAM_CHAT_ID_BLACK_FRIDAY` para el canal Black Friday).

### Cómo conectar tu cuenta de Telegram (paso a paso)

Para recibir las notificaciones del buscador en tu chat de Telegram, seguí estos pasos:

#### 1. Creá un bot con @BotFather

1. Abrí Telegram y buscá al usuario **@BotFather**.
2. Enviá el comando `/newbot`.
3. Seguí las instrucciones: poné un nombre para tu bot (ej. "Buscador e-MTB") y un nombre de usuario único (ej. `buscador_ebtm_bot`).
4. Al terminar, @BotFather te dará un **token** que se ve así: `123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11`.
5. **Copiá ese token**: es tu `TELEGRAM_BOT_TOKEN`.

#### 2. Obtené tu `chat_id`

Hay dos formas:

**Opción A (más fácil):** Enviá cualquier mensaje a tu bot recién creado y luego entrá a esta URL en tu navegador (reemplazá `TU_TOKEN` por el token del paso 1):

```
https://api.telegram.org/bot<TU_TOKEN>/getUpdates
```

Buscá en el JSON la sección `"chat": {"id": -1001234567890, ...}`. Ese número (ej. `-1001234567890`) es tu `TELEGRAM_CHAT_ID`.

**Opción B:** Usá el bot **@userinfobot** en Telegram. Enviá `/start` y te dirá tu `chat_id` directamente.

#### 3. Configurá el archivo `.env`

1. Copiá la plantilla: `cp .env.example .env`
2. Editá `.env` y pegá tus valores reales:

```ini
TELEGRAM_BOT_TOKEN=123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11
TELEGRAM_CHAT_ID=-1001234567890
# Opcional: ruta personalizada de la base de datos SQLite
# BUSCADOR_DB_PATH=bicis_enviadas.db
```

⚠️ **Importante:** Nunca subas el archivo `.env` a GitHub. Contiene tu token de bot y tu chat_id. Ya está excluido por `.gitignore`.

#### 4. Probá el envío

El script solo envía notificaciones cuando encuentra una bici con **Nota de Oportunidad ≥ 8.0** que no haya sido notificada antes (o que bajó de precio). Para probar que Telegram funciona sin esperar a que aparezca una bici real, podés ejecutar los tests:

```bash
python test_buscador.py
```

Aunque los tests no envían mensajes reales a Telegram (require credenciales configuradas), validan que la lógica de formateo del mensaje es correcta.

Cuando el script encuentre una bici real con nota ≥ 8.0, recibirás un mensaje en tu chat de Telegram con algo como:

```
🚵‍♂️ *Nueva oportunidad de e-MTB encontrada*

*Moustache Samedi 29 Trail 3*
🏪 Tienda: Upway
💰 Precio: *1.999 €*
🔥 Nota de Oportunidad: *8.5/10*

📏 Talla: M: ideal para ciclistas entre 1m69 - 1m85
⚙️ Modalidad: De doble suspensión
⚖️ Peso: 24 kg
🔋 Batería: 687 Wh
🛞 Cuadro: Aluminio
⚡ Motor: Bosch Performance Line CX
📅 Año: 2023
🛣️ Kilómetros: 10.152 km
🛡️ Garantía: 1 año(s)

_Desglose de la nota:_
Kilometraje: Km moderados (10152 km): +1.5 | Calidad-precio: cuadro carbono: +1.0; ...

🔗 [Enlace directo de compra](https://upway.es/products/moustache-samedi-29-trail-3-rk7fu0)
```

#### 5. Seguridad

- **No compartas tu `TELEGRAM_BOT_TOKEN`** con nadie. Cualquiera con ese token puede enviar mensajes en nombre de tu bot.
- **No subas el archivo `.env`** a ningún repositorio público. Está en `.gitignore` para evitar que se suba por error.

---

## Automatización y programación

El script soporta dos modos de automatización:

- **Programador de tareas de Windows / `cron` (recomendado en operación; desregistrada en Windows el `09/12/2026`)**: ejecuta `python main.py --once` diariamente a las **12:00** con despertar automático (`WakeToRun: True` en `BuscadorBiciOcasion`, ver [CRON.md](CRON.md)).
- **Modo Caza Black Friday & Cyber Monday (`python main.py --once --modo-caza`)**: barrido intensivo cada **2 horas** (tarea paralela `BuscadorBiciOcasion_BlackFriday`, ver [CRON.md](CRON.md)) con caché de fichas a **45 min**, invalidación por variación de `pvp_original`/`cache_precio`, lock atómico `cache/buscador.lock` (15 min stale timeout), silenciado anti-spam cuando no hay novedades reales y detector transversal **Sniper** con timbre sonoro para chollos excepcionales (relegando BH ordinaria a 2.º plano salvo excepciones irrechazables).
- **Bucle `schedule` integrado (`python main.py`)**: queda residente y dispara la búsqueda todos los días a las **12:30** (`config.HORA_EJECUCION`).

Consulta [CRON.md](CRON.md) para ver tanto la configuración de cronjob en Linux/macOS como el script PowerShell de Windows Task Scheduler.

---

## Plataformas objetivo y garantía

El scraper rastrea tiendas profesionales y portales de ocasión en España con garantía mínima de 1–3 años más Wallapop (con auditoría de factura y sin garantía comercial cuando es particular):

- bike-ocasion.com (ocasión, 1 año garantía)
- upway.es (reacondicionadas, 1 año garantía)
- wallapop.com (geo-radio `<= 50 km` desde Fuenlabrada)
- buhobike.com (nuevas `0 km` + segunda mano)
- mammothbikes.com (nuevas `0 km`, 3 años garantía)
- sanferbike.com (nuevas `0 km`, 3 años garantía)
- bicimarket.com (nuevas `0 km`, 3 años garantía)
- escapa.com (nuevas `0 km`, 3 años garantía)
- fabreguesbicicletas.com (nuevas `0 km` + *Test Ride*, 3 años garantía)

---

## Arquitectura modular

El proyecto está separado en módulos con responsabilidad única:

| Archivo | Responsabilidad |
|---------|-----------------|
| `config.py` | Configuración central: URLs objetivo optimizadas, filtros estrictos XC (`RECORRIDO_MAX_XC_MM = 130`), prioridades BH en 2.º plano (`BH_EN_SEGUNDO_PLANO`, `BH_IRRECHAZABLE_*`), umbrales `SNIPER_*`, `FICHA_TIENDA_TTL_CAZA_SEG = 2700`, `BUSCADOR_LOCK_STALE_SEG = 900`, `WALLAPOP_UNICORN_QUERIES` ampliadas, `GEMINI_MODELS`, credenciales y horarios. |
| `models.py` | Dataclass `Bicicleta` con todos los campos necesarios para scoring, telemetría de batería (`bateria_salud_pct`, `bateria_ciclos`), `pvp_original`, `ubicacion` y `tiene_factura`. |
| `db.py` | Base de datos SQLite (`WAL`): registro de bicicletas ya enviadas, tabla `bicis_black_friday_enviadas` (`respaldo:` aislado), tabla `alertas_sniper_enviadas` (`sitio`/`titulo` y equivalencia cross-bucket), `estado_portales`, `historial_catalogo`, permanencia en stock y métricas del Radar. |
| `evaluator.py` | Filtros estrictos (S1-S6), ranking con `es_bh_irrechazable` / `prioridad_marca`, detector transversal `evaluar_chollo_sniper`, purga XC `<= 130 mm`, `es_xc_ampliable_en_presupuesto` (Fazua `420–430 Wh` + extender), Perito y rúbrica Black Friday (`evaluar_oportunidad_black_friday` / `evaluar_respaldo_black_friday`). |
| `gemini_classifier.py` | Motor Perito Mecánico Senior (`perito_v6_xc`), catálogo técnico `CATALOGO_EMTB` (incluyendo `Levo SL Comp Alloy`), desambiguación BH (`2EXMAG` vs `EP801`), marca `_peso_catalogo`, invalidación de caché ante cambio de `pvp_original_int` y clasificador híbrido (`gemini-3.5-flash-lite` -> `gemini-3-flash-preview` con `thinkingBudget: 0`). |
| `notifier.py` | Notificador unificado de Telegram vía `requests` (`_enviar_telegram`), etiquetas BH (`_etiqueta_prioridad_bh`), alerta sonora transversal `enviar_alerta_sniper`, regla dual `es_mega_chollo` (preserva `<= 3.150 €` y desbloquea `> 3.150 €`), informe Top 3 Beast y Heartbeats operativos diarios. |
| `scraper_base.py` | Clase base con **motor Scrapling**: `Fetcher` (HTTP con impersonación TLS) → `StealthyFetcher` (navegador stealth con `solve_cloudflare=True`), con `usar_stealth_directo` y salto inmediato ante bloqueos HTTP 403/503 de Cloudflare. |
| `scrapers/bike_ocasion.py` | Adaptador específico para Bike Ocasión. Extrae título limpio (`h3.s_title_block a`), talla, batería, km, marca del motor (`Km / <Marca>`), PVP original y doble suspensión directamente de la tarjeta del listado. Paginación de hasta 6 páginas (180+ bicis). |
| `scrapers/buhobike.py` | Adaptador específico para Buhobike con modo stealth directo (`usar_stealth_directo=True`), rastreo combinado de `/3230-electricas-trail-dobles` (págs. 1 y 2 + `?q=MODELO-LUMEN`), `/3229-enduro-electricas` (págs. 1 y 2) y segunda mano (`/9448-...`, `/3225-...`). |
| `scrapers/upway.py` | Adaptador específico para Upway sobre `/collections/doble-suspension` con paginación `MAX_PAGINAS = 4` y corte temprano cuando no hay IDs nuevos o el catálogo termina, conservando la guardia anti-rígidas. |
| `scrapers/mammoth.py` | Adaptador específico para Mammoth Bikes sobre `/c-3104` y `POST /filtrarproductos` en `/c-2139` (`precioMaximo = 4400`), extrayendo precio (`:not(.is__old)`), tallas en stock (`M`), PVP tachado (`.is__old`) y telemetría nueva. |
| `scrapers/wallapop.py` | Adaptador para API v3 de Wallapop (`source="quick_filters"`, geo-radio `<= 50 km` desde Fuenlabrada) + búsqueda local por modelo (`WALLAPOP_UNICORN_QUERIES` Light e-MTB priorizadas sobre BH), dedup por talla/precio y detección segura de `km=0`. |
| `scrapers/prestashop_base.py` | Base reutilizable para tiendas PrestaShop: paginación con preservación de parámetros, corte temprano por página sin ítems nuevos o `TECHO_CORTE_PRECIO`, extracción sin badges, detección `TEST RIDE` / `DEMO` y anti-rígidas. |
| `scrapers/sanferbike.py` | Adaptador PrestaShop para Sanferbike (`MAX_PAGINAS = 4`, `TECHO_CORTE_PRECIO = 4200.0`) con stock real por talla desde `.js-miniature-product-variants` (`data-qty-*` / `attribute-not-in-stock`) y precio `span.product-price[content]`. |
| `scrapers/bicimarket.py` | Adaptador PrestaShop para Bicimarket sobre faceta de Doble Suspensión ordenada por precio ascendente (`PVPR`), delegando validación real de talla M a la ficha del producto. |
| `scrapers/escapa.py` | Adaptador BigCommerce para Escapa (`MAX_PAGINAS = 4`) con descarga HTTP directa vía `requests`, corte temprano por página repetida o techo de precio y validación de stock `M`/`MD` por `BCData.in_stock_attributes`. |
| `scrapers/fabregues.py` | Adaptador PrestaShop para Fabregues Bicicletas con limpieza de códigos SKU BH (`\|EC796\|`), tratamiento de unidades *Test Ride* y verificación real de talla `M`/`MD` en ficha. |
| `scrapers/enriquecedor_web.py` | Enriquecedor web paralelo con caché JSON (`cache/fichas_detalle.json`, TTL 6h normal / 45m en `--modo-caza`) e invalidación inmediata ante variación de `cache_precio`; extrae variantes en stock, SoH/ciclos, recorrido y `_extraer_km`. |
| `main.py` | Orquestador: lock atómico `cache/buscador.lock` (15m stale), scrape paralelo de 9 portales → health check → pre-filtro + `sniper_ocasion_pre` → dedup separada → enriquecimiento → despacho **Sniper** (sin caps) + Diario + Beast (sin spam en `--modo-caza`) → Radar. |
| `test_buscador.py` | Suite de pruebas unitarias e integración con mocks para validar ranking BH en 2.º plano, Sniper + `es_mega_chollo`, `--modo-caza` anti-spam/TTL/lock, paginación `Upway`/`Sanferbike`/`Escapa`, rotación y dedup SQLite. |
| `CRON.md` | Instrucciones para ejecutar mediante cronjob en Linux/Mac o Programador de tareas de Windows. |
| `.env.example` | Plantilla de variables de entorno. |
| `requirements.txt` | Dependencias de Python. |

---

## Requisitos previos

- **Python 3.10 o superior** instalado en tu sistema.
- `pip` disponible en el PATH.
- Una cuenta de Telegram y un bot creado (vía [@BotFather](https://t.me/botfather)) para obtener `TELEGRAM_BOT_TOKEN`.
- El `chat_id` de tu chat de Telegram (puedes obtenerlo con [@userinfobot](https://t.me/userinfobot) o enviando un mensaje al bot y consultando `https://api.telegram.org/bot<TOKEN>/getUpdates`).

---

## Instalación

1. Cloná el repositorio:

```bash
git clone https://github.com/tu-usuario/buscador-bici-ocasion.git
cd buscador-bici-ocasion
```

2. Instalá las dependencias:

```bash
pip install -r requirements.txt
```

### Opcional: capas anti-baneo

Scrapling ya incluye todo lo necesario (HTTP con impersonación TLS, navegador stealth con Playwright/Patchright, y `solve_cloudflare=True` para Cloudflare). Se instala con:

```bash
pip install -r requirements.txt
```

Esto instala `scrapling`, `patchright`, `browserforge` y `msgspec`. No hace falta instalar `curl_cffi` ni `playwright` por separado.

### Proxies (opcional, para sitios con Cloudflare agresivo)

Si un sitio bloquea por IP (ej. Buhobike con Cloudflare muy agresivo), configurá proxies rotatorios en `.env`:

```ini
PROXY_LIST=http://usuario:contraseña@ip:puerto,http://otro-proxy:puerto
PROXY_ROTATION=cyclic
```

Scrapling usará `ProxyRotator` para rotar entre ellos automáticamente.

---

## Configuración

1. Copiá el archivo de ejemplo:

```bash
cp .env.example .env
```

2. Editá `.env` y completá tus credenciales:

```ini
TELEGRAM_BOT_TOKEN=123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11
TELEGRAM_CHAT_ID=-1001234567890
# Opcional: ruta personalizada de la base de datos SQLite
# BUSCADOR_DB_PATH=bicis_enviadas.db
```

---

## Cómo usar

### Opción A: Ejecución puntual (`--once`) y Modo Caza (`--modo-caza`)

```bash
# Corrida única diaria normal (envía ofertas, rotación y heartbeats)
python main.py --once

# Corrida intensiva Black Friday / Cyber Monday (caché 45m + anti-spam si no hay cambios)
python main.py --once --modo-caza
```

### Opción B: Ejecución manual con bucle diario (schedule)

```bash
python main.py
```

El script quedará corriendo y ejecutará la búsqueda todos los días a la hora configurada en `config.HORA_EJECUCION` (`12:30`). Presiona `Ctrl+C` para detenerlo.

### Opción C: Cronjob (Linux / Mac) / Windows Task Scheduler

Consultá el archivo `CRON.md` para la configuración exacta. Ejemplo de entrada en crontab:

```cron
0 12 * * * /usr/bin/python3 /ruta/absoluta/al/proyecto/main.py >> /ruta/absoluta/al/proyecto/logs/buscador.log 2>&1
```

---

## Pruebas

El proyecto incluye `test_buscador.py` con pruebas RED/GREEN usando datos simulados (no depende de la web real ni de credenciales de Telegram). Valida:

- Filtros estrictos (talla, modalidad, batería, peso, precio).
- Algoritmo de Nota de Oportunidad.
- Deduplicación de SQLite y re-alerta por bajada de precio.
- Formateo del mensaje de Telegram.

Ejecutá:

```bash
python test_buscador.py
```

Deberías ver: `Todas las pruebas pasaron (GREEN).`

---

## Advertencias importantes

1. **Selectores CSS inspeccionados.** Los selectores de Bike Ocasión, Buhobike y Upway ya fueron inspeccionados en el HTML real de cada web (vía ego-browser).

2. **Protecciones anti-baneo.** Las 4 tiendas objetivo probablemente usen Cloudflare o renderizado JavaScript. `scraper_base.py` usa **Scrapling** con dos capas: `Fetcher` (HTTP rápido con impersonación TLS) y `StealthyFetcher` (navegador stealth con `solve_cloudflare=True` para Cloudflare). Buhobike requiere la capa stealth porque devuelve 503 con HTTP simple. Si seguís teniendo bloqueos, configurá proxies rotatorios (`PROXY_LIST` en `.env`).

3. **Datos inferidos.** Peso, talla, batería y motor a menudo no vienen como campos directos en el listado. Bike Ocasión ya extrae talla, batería, km, motor, suspensión, cuadro y componentes desde la tarjeta de listado. Los campos que falten (peso, año) se completan con el enriquecedor web (ficha del sitio + DuckDuckGo) antes de notificar por Telegram.

4. **Health check.** Antes de cada ejecución, `main.py` verifica que cada scraper devuelva al menos 1 producto. Si alguno devuelve 0, se lanza una alerta por log y Telegram (posibles selectores rotos por cambio de HTML).

5. **Caché de fichas.** Las fichas de producto ya consultadas se guardan en `cache/fichas_detalle.json` para no re-scrapear URLs repetidas y acelerar la corrida.

6. **Criterio separado tienda vs particular.** Wallapop solo entra en diario/BF pasando Haversine `<= 50 km` (salvo los 5 modelos XC unicornio autorizados a nivel nacional) y con deducción por ausencia de garantía comercial salvo factura vigente.

---

## Roadmap / próximos pasos

- [x] Instalar Python y dependencias en tu máquina local.
- [x] Ejecutar `python test_buscador.py` y verificar que pase todo (GREEN).
- [x] Probar scraping real sitio por sitio (Upway, Bike Ocasión y Buhobike probados con Scrapling).
- [x] Configurar `.env` con los bots de Telegram (Diario + `@BlackBikeBeast_bot`) y verificar el envío en vivo.
- [x] Automatizar la ejecución diaria con Windows Task Scheduler (`BuscadorBiciOcasion` a las `12:00` con `main.py --once`) y documentar `CRON.md`.
- [x] Configurar proxies rotatorios (`PROXY_LIST` en `.env`) con soporte nativo de rotación cíclica y aleatoria en Scrapling (`scraper_base.py`).

---

## Estado actual del proyecto

| Tarea | Estado | Detalle |
|-------|--------|---------|
| `config.py` | ✅ Hecho | URLs de los 4 sitios, filtros S1-S6, credenciales Telegram, user-agents, proxies (opcional), horario 12:30. |
| `requirements.txt` + `.env.example` | ✅ Hecho | Dependencias (Scrapling + Patchright + Browserforge + Msgspec) y plantilla de variables de entorno. |
| `models.py` | ✅ Hecho | Dataclass `Bicicleta` con todos los campos para scoring y Telegram. |
| `db.py` | ✅ Hecho | SQLite: dedup por ID, no reenvía salvo bajada de precio. |
| `evaluator.py` | ✅ Hecho | Filtros estrictos S1-S6 y algoritmo de Nota de Oportunidad 0-10 (S7, S8). |
| `notifier.py` | ✅ Hecho | Telegram vía `requests`, mensaje Markdown con todos los campos (S9). |
| `scraper_base.py` | ✅ Hecho | Motor Scrapling: `Fetcher` → `StealthyFetcher` con `solve_cloudflare`. Delays aleatorios, `ProxyRotator` opcional, paginación, salud de scrapers. |
| `scrapers/` (3 sitios) | ✅ Hecho | Bike Ocasión, Buhobike y Upway con selectores reales verificados y scraping real probado. |
| `scrapers/enriquecedor_web.py` | ✅ Hecho | Enriquece campos faltantes (peso, año, suspensión, cuadro, componentes, modalidad) desde ficha del sitio + DuckDuckGo fallback. Caché JSON en disco. |
| `main.py` | ✅ Hecho | Orquestador + health check + enriquecimiento paralelo (3 workers) + logging a archivo + bucle `schedule` diario a las 12:30. |
| `CRON.md` | ✅ Hecho | Instrucciones para cronjob Linux/Mac. |
| `test_buscador.py` | ✅ Hecho | Pruebas RED/GREEN con datos simulados. |
| `README.md` | ✅ Hecho | Documentación completa (este archivo). |

---

## Resultados de scraping real (validación de sesión)

Se ejecutó scraping real contra **Bike Ocasión** y **Buhobike** con Scrapling (`Fetcher` + `StealthyFetcher` con `solve_cloudflare=True`).

### Bike Ocasión — ✅ 153 bicicletas extraídas (5 páginas)

El scraper extrae 30 bicicletas por página y recorre 5 páginas (paginación `?page=N`). Campos extraídos directamente de la tarjeta de listado:

| Campo | Tasa de extracción |
|-------|-------------------|
| Talla | 100% |
| Batería | 100% |
| Kilometraje | 100% |
| Motor | 100% |
| Suspensión trasera | 100% |
| Material de cuadro | 100% |
| Componentes | 56% |
| Año | 0% (completado por enriquecedor web) |
| Peso | 0% (completado por enriquecedor web) |

Tiempo: ~28 segundos para 153 bicicletas (sin visitar ficha de detalle de cada una).

Luego se aplicaron los filtros estrictos (S1–S6) y la regla de nota ≥ 8.0 (S8). **Ninguna bici pasó todos los filtros** en el inventario actual:

| Motivo de descarte | Cantidad |
|--------------------|----------|
| Talla no es M (S1) | mayoría de bicis |
| Precio > 3.300 € (S5/S6) | varias bicis |
| Batería ≤ 500 Wh (S4) | algunas bicis |
| Nota < 8.0 tras pasar filtros | varias bicis |

Las bicicletas con precios más interesantes dentro del rango fueron descartadas principalmente por talla (no M) o por precio superior a 3.300 €. El inventario cambia constantemente; se recomienda ejecutar el buscador periódicamente.

### Buhobike — ✅ 32 bicicletas extraídas

El Fetcher HTTP devolvió 503 (Cloudflare agresivo), pero `StealthyFetcher` con `solve_cloudflare=True` resolvió el desafío y obtuvo 200.

Se extrajeron **32 bicicletas** de la categoría Trail Eléctricas. Tras aplicar los filtros estrictos:

| Filtro | Resultado |
|--------|-----------|
| Precio en rango 2.000–3.300 € (S5/S6) | **0 bicis** — el más barato es 3.399 € |
| Talla M (S1) | 10 bicis |
| Ambas condiciones | **0 bicis** |
| Pasan filtros estrictos completos | **0 bicis** |

El principal obstáculo en Buhobike es el precio: todos los modelos de trail eléctrica superan los 3.300 €.

### Upway — ✅ Ya validado previamente

Scraping real probado exitosamente con Playwright (23 productos extraídos con títulos y precios correctos).

### Resumen de sitios activos

| Sitio | Estado | Bicis extraídas |
|-------|--------|-----------------|
| Bike Ocasión | ✅ Funciona con Scrapling Fetcher | 182 (6 páginas) |
| Buhobike | ✅ Funciona con Scrapling StealthyFetcher (`usar_stealth_directo=True`) | 48 (dobles + segunda mano) |
| Upway | ✅ Funciona con Scrapling Fetcher (en tarjeta ~0.8s) | 23 (/collections/doble-suspension) |
| Mammoth Bikes | ✅ Funciona con Scrapling Fetcher (en tarjeta ~2.6s) | 65 (Rally/XC dobles + Trail dobles) |

---

## Estado operativo actual

El sistema se encuentra en **producción activa y 100% automatizado**, con operación estándar diaria tras el cierre de la campaña Black Friday / Cyber Monday:
- **Scrapers en producción (10 fuentes)**: Bike Ocasión (6 páginas), Buhobike (dobles págs. 1-2 + `?q=MODELO-LUMEN` + enduro págs. 1-2 + segunda mano), Upway (`/collections/doble-suspension` págs. 1-4 con corte temprano), Mammoth Bikes (`c-3104` / `c-2139` / `c-3102` + AJAX `POST /filtrarproductos` hasta `4.400 €`), **Sanferbike** (PrestaShop 4 págs. con techo `4.200 €` + stock por talla en tarjeta), **Bicimarket** (PrestaShop faceta Doble Suspensión), **Escapa** (BigCommerce 4 págs. vía `requests` directo + `BCData`), **Fabregues Bicicletas** (PrestaShop 4 págs. + *Test Ride*), **Bicispasaje** (PrestaShop `/es/395-montana` págs. 1-5 vía `requests` directo + sondeo `PowerMore +250 Wh`) y Wallapop (radio estricto `<= 50 km` desde Fuenlabrada + búsquedas locales priorizando Light e-MTB sobre BH).
- **Ranking no-BH + Canal Diario + Rotación semanal + Beast + Sniper**: `prioridad_marca` relega BH ordinaria a 2.º plano salvo excepciones irrechazables (`es_bh_irrechazable`). El Canal Diario conserva techo `3.300 €` (`3.500 €` unicornios XC) y en tiendas nuevas mantiene el enfoque `XC <= 130 mm`: cuando las mejores de cada portal repiten respecto a la semana anterior (`últimos 8 días`), **`seleccionar_diario_con_rotacion_semanal`** rota automáticamente hasta **3 ocasiones consecutivas** mostrando los siguientes grupos de 3 por valoración de compra y retornando al **4.º día** a los primeros puestos (`#1`); `@BlackBikeBeast_bot` vigila nuevas/seminuevas (`<= 500 km`, `<= 3.500 / 4.000 €`, incluyendo Trail ligeras `<= 150 mm` ampliables con extender confirmado), y el **Sniper** transversal (`evaluar_chollo_sniper`) rescata cualquier chollo excepcional nuevo, seminuevo o de ocasión premium (`<= 3.600 / 3.500 €`) con timbre sonoro antes de los topes de rotación.
- **Auditoría híbrida optimizada (`perito_v6_xc` + `[Perito Rápido]`)**: Catálogo local (`CATALOGO_EMTB`) + enriquecedor web con TTL adaptable (`6 h` en `--once`, **`45 min`** en `--modo-caza` e invalidación automática ante cambios de precio/PVP) + Gemini Flash/Vision (`gemini-3.5-flash-lite` -> `gemini-3-flash-preview`), cortocircuitando antes de DuckDuckGo/Gemini cuando no hay stock en Talla M (`~51.8s` completo en **10 portales**).
- **Anti-spam y concurrencia**: En `--modo-caza`, Diario/Beast y Heartbeats se omiten cuando no hay novedades reales ni bajadas `>= 50 €`; además `cache/buscador.lock` (stale timeout `15 min`) serializa ejecuciones concurrentes.
- **Automatización diaria en Windows Task Scheduler**: Tarea diaria `BuscadorBiciOcasion` a las **12:00** (`main.py --once`, `WakeToRun: True` y `StartWhenAvailable: True`); `BuscadorBiciOcasion_BlackFriday` quedó desregistrada tras expirar el `01/12/2026` (modo bucle `main.py` usa `config.HORA_EJECUCION = "12:30"`).

## Próximos pasos y Roadmap

| # | Tarea | Estado | Detalle |
|---|-------|--------|---------|
| 1 | **Calibración continua de scoring y ordenamiento** | ✅ Completado | Priorización de salud mecánica (`nota >= 6.0`, `km <= 4.000`) antes que modalidad XC para evitar que unidades muy castigadas (> 4.000 km) encabecen el Top 3. |
| 2 | **Alertas de bajada de precio con historial visual** | ✅ Completado | Notificación explícita con cálculo de ahorro en euros cuando una bicicleta previamente registrada baja de precio. |
| 3 | **Nuevos portales profesionales certificados** | ✅ Completado | Integrado `MammothScraper` (`mammothbikes.com`, categorías Rally/XC y Trail doble suspensión con 3 años de garantía oficial) tras descartar definitivamente Tuvalum. |
| 4 | **Detección multimodal de odómetros y filtro anti-falsos positivos** | ✅ Completado | Extracción con Gemini Vision de displays en fotos de segunda mano y bloqueo de texto de lubricación/cadena. |
| 5 | **Despertar automático en Task Scheduler (`WakeToRun`)** | ✅ Completado | Configurado `WakeToRun: True`, `StartWhenAvailable: True` y ejecución en batería en la tarea `BuscadorBiciOcasion` de Windows Task Scheduler. |
| 6 | **Detección de Range Extender en descripción** | ✅ Completado | Detección de inclusión real (+180 Wh en BH / +252 Wh en Orbea / +160 Wh en TQ y Specialized / +250 Wh en Bosch PowerMore), rescate de filtro estricto S4 (Rise 360 Wh + 252 Wh = 612 Wh > 500 Wh), bonificación de +0.5 pts en calidad-precio, reflejo en desglose pericial y mensaje de Telegram. |
| 7 | **Telemetría real de Salud de Batería (SoH % y ciclos)** | ✅ Completado | Extracción automática de `bateria_salud_pct` (`Estado de salud: 90 %`, `% batería: 95%`, `conserva el 89 % de su capacidad original`) y `bateria_ciclos` (`Número de ciclos de carga: 164`), preservando los Wh nominales en `bateria_wh` y ponderando el SoH real en el Perito Mecánico Senior y en Telegram (`[SoH: XX% | YY ciclos]`). |
| 8 | **Filtro preventivo anti-Reservadas/Agotadas y Scraping Multi-Portal Paralelo** | ✅ Completado | Descarte inmediato de unidades reservadas/agotadas en los 4 scrapers (`es_tarjeta_no_disponible`), en la ficha de detalle (`_extraer_disponibilidad_ficha`) y en el filtro `S0`, más ejecución en paralelo de los 4 portales (`ThreadPoolExecutor`) reduciendo el tiempo de corrida a ~57s. |
| 9 | **Historial de evolución de precios y "Tiempo en Stock" (`historial_catalogo`)** | ✅ Completado | Registro persistente en SQLite de todas las candidatas pre-filtradas con cálculo de días en catálogo, detección de rebajas acumuladas y ahorro total, visible en Telegram (`⏳ X días en catálogo | 🏷️ Y rebaja(s)`). |
| 10 | **Clasificación objetiva de modalidad por recorrido de suspensión (mm)** | ✅ Completado | Extracción en `enriquecedor_web.py` de milímetros físicos de horquilla/amortiguador (`_extraer_recorrido`), ponderación directa en `prioridad_modalidad` (`≤130 mm` XC > `140 mm` Light Trail > `150-160 mm` All-Mountain) y descarte por S2bis de modelos `> 170 mm` (Enduro/DH). |
| 11 | **Modo radar de mercado CLI (`python main.py --stats`) y exportación Markdown (`docs/radar_mercado.md`)** | ✅ Completado | Comando de consola (`--stats` o `--radar`) y generación automática de `docs/radar_mercado.md` en cada corrida con unidades por tienda, precios medios/mínimos de modelos estrella (*Orbea Rise*, *BH iLynx*), unidades en vigilancia (2.900–3.500 €) y rebajas activas. |
| 12 | **Extracción multimodal en lote de odómetros en imágenes (`gemini-3.5-flash-lite`) y tabla técnica Buhobike** | ✅ Completado | Cuando `km` no aparece en string ni int en los datos/ficha, inspecciona hasta 6 fotos de galería en una única llamada multimodal a Gemini Vision (`4238 km` detectados en foto #3 de Orbea Rise H10) y extrae peso de báscula (`19,57Kg`) de `table.caracteristicas-tecnicas-2-tablas` y `#product-details`. |
| 13 | **Alertas proactivas de Entrada desde Zona de Vigilancia** | ✅ Completado | Seguimiento activo de bicicletas hasta 3.500 € en `historial_catalogo` y disparo de cabecera prioritaria `🚨 ¡ENTRADA DESDE ZONA DE VIGILANCIA! BAJADA DE PRECIO DETECTADA` cuando bajan a `<= 3.000 €` o acumulan `>= 200 €` de descuento. |
| 14 | **Soporte robusto de Proxies Rotatorios (`PROXY_LIST` y `PROXY_ROTATION`)** | ✅ Completado | Integración de `ProxyRotator` en `scraper_base.py` y `enriquecedor_web.py` con soporte para rotación cíclica y aleatoria en `Fetcher` y `StealthyFetcher` ante bloqueos de IP en Cloudflare. |

---

## Por qué se ha construido así (Arquitectura e Ingeniería de Decisiones)

El sistema no es un simple scraper de precios: está diseñado como un **embudo pericial determinista en dos fases** que combina velocidad de red, evasión selectiva anti-bot y auditoría mecánica estricta. Cada decisión arquitectónica responde a un problema real encontrado en producción:

### 1. Embudo en 2 fases: Extracción densa en tarjeta → Enriquecimiento paralelo selectivo
* **Por qué**: Rastrear las ~320 bicicletas de los 4 portales entrando una por una a su ficha de producto requeriría > 320 peticiones HTTP/Stealth por corrida (> 12 minutos) y provocaría bloqueos por *rate-limiting* en Cloudflare.
* **Cómo se construyó**:
  1. **Fase 1 (Listado en paralelo)**: Los 4 scrapers (`bike_ocasion`, `buhobike`, `upway`, `mammoth`) corren en paralelo mediante `ThreadPoolExecutor(max_workers=4)`. Cada adaptador extrae directamente del HTML de la tarjeta de listado la mayor cantidad de metadatos posible (talla, precio, doble suspensión, disponibilidad, y en Bike Ocasión/Upway también batería, km y motor).
  2. **Pre-filtro en memoria (`_pasa_prefiltro`)**: Descarta en milisegundos el ~92% del catálogo (tallas S/L/XL, rígidas, precios > 3.300 €, agotadas/reservadas).
  3. **Fase 2 (`EnriquecedorWeb` con 5 workers y caché en disco)**: Solo las ~10-25 candidatas viables visitan su ficha individual de detalle (y DuckDuckGo como respaldo de catálogo) para completar peso exacto, odómetro, SoH % de batería y componentes. Las fichas ya visitadas se persisten en `cache/fichas_detalle.json`.

### 2. Motor dual anti-baneo (`Fetcher` TLS vs `StealthyFetcher` Cloudflare)
* **Por qué**: Levantar un navegador headless Chromium para todas las tiendas consume mucha RAM y multiplica por 10x la latencia, pero usar `requests` estándar falla con HTTP 403/503 en tiendas protegidas por Cloudflare.
* **Cómo se construyó**: `BaseScraper` utiliza **Scrapling** en dos niveles:
  * **Nivel 1 (`Fetcher`)**: Peticiones HTTP ultrarrápidas con *TLS fingerprinting* de Chrome real. Extrae Upway en `0.8s`, Mammoth en `2.6s` y 6 páginas de Bike Ocasión en `~18s`.
  * **Nivel 2 (`StealthyFetcher` con `solve_cloudflare=True`)**: Se activa automáticamente ante un HTTP 403/503 o de forma directa (`usar_stealth_directo=True` en Buhobike) para resolver el desafío JavaScript de Cloudflare sin intervención humana.

### 3. Regla Maestra del Perito Mecánico Senior (Deducción irreversible vs Media ponderada)
* **Por qué**: En un sistema de puntuación por suma o media ponderada tradicional, una bicicleta con cuadro de carbono, cambio Shimano XT y suspensión Fox Kashima pero con **6.200 km** de desgaste o **22.5 kg** de peso seguiría obteniendo ~7.5/10, engañando al comprador con una falsa ganga que requiere 900 € en taller.
* **Cómo se construyó**:
  * Toda bicicleta parte de **10.0 puntos** y solo puede **perder** puntos por desgaste mecánico (salvo bonificaciones acotadas por peso pluma `< 19 kg`, transmisión electrónica/XT, Range Extender incluido o batería con `SoH >= 92%`).
  * **Líneas Rojas irreversibles**: Si `km > 6.000` (nota capada a máx `4.5/10`) o `peso > 21.0 kg` (nota capada a máx `4.0/10`), ningún componente tope de gama puede rescatarla.
  * **Escalón de salud mecánica en el ranking (`clave_orden_estrictas`)**: Antes de ordenar por modalidad preferida (`XC / Downcountry` > `Light e-MTB` > `Trail`), el orquestador exige un escalón primario de salud (`nota >= 6.0` y `km <= 4.000`). Así, una XC muy castigada jamás supera en el Top 3 a una Light e-MTB mecánicamente impecable.

### 4. Telemetría de Batería en 3 dimensiones: Capacidad Nominal, Range Extender y SoH %
* **Por qué**: El análisis de las fichas reales reveló dos trampas opuestas en los portales de segunda mano:
  1. **Trampa de descarte por batería interna pequeña en Light e-MTB**: Modelos ultraligeros de 18 kg (ej. *Orbea Rise 360 Wh* o *BH iLynx*) se descartaban en el filtro `S4 (<= 500 Wh)` aunque incluyeran en el precio el **Range Extender oficial** (+252 Wh / +180 Wh = 540–612 Wh reales).
  2. **Trampa de descarte por capacidad efectiva degradada en Upway**: Upway publica frases de laboratorio como *"conserva el 89 % de su capacidad original de 750 Wh, es decir, 670 Wh"*. En una batería de 540 Wh al 90% de salud (~486 Wh efectivos), tomar el valor efectivo hacía que la bici cayera falsamente en el filtro `S4 (<= 500 Wh)`.
* **Cómo se construyó**:
  * `_extraer_bateria` prioriza siempre la `"capacidad original de XXX Wh"` para preservar la capacidad nominal de diseño en `bateria_wh`.
  * `_detectar_range_extender` analiza el contexto semántico: suma los Wh externos (`+252 Wh`, `+180 Wh`, `+160 Wh`, `+250 Wh`) **solo** cuando hay inclusión explícita (`+`, `incluye`, `con`, `regalo`) e ignora menciones comerciales de compatibilidad (`compatible con`, `opcional`, `no incluido`).
  * `_extraer_salud_bateria` captura por separado `bateria_salud_pct` (`% SoH`) y `bateria_ciclos` para premiar o castigar la degradación química real de las celdas en el Perito Mecánico Senior (`>= 92%: +0.5`, `80-84%: -1.0`, `< 80%: -2.5`).

### 5. Auditoría de Odómetro en Doble Capa: Bloqueo Léxico + Visión Multimodal (Gemini Flash)
* **Por qué**: Caso real detectado en producción con la *Orbea Rise H10 T-M* en Buhobike: la tienda no puso los kilómetros ni en el título, ni en el SKU, ni en la tabla técnica; solo subió una **foto del display Shimano marcando 4.237 km**. A la vez, el texto comercial del anuncio decía *"permite hacerle unos 700 km sin necesidad de engrasar la cadena con cera al agua"*, provocando que un regex numérico ingenuo le asignara `700 km` y nota `10/10`.
* **Cómo se construyó**:
  1. **Capa 1 (Filtro de contexto negativo en `_extraer_km`)**: Se analiza una ventana de ±70 caracteres alrededor de cada mención de `km` y se descarta si aparece vocabulario de taller/mantenimiento (`cadena`, `cera`, `engrasar`, `lubricar`, `autonomía`, `garantía`, `revisión`).
  2. **Capa 2 (Inspección visual con `_extraer_km_de_imagenes`)**: Cuando una bici usada no declara su odómetro en texto, se descargan hasta 6 imágenes de la galería del producto y se envían en una sola llamada multimodal a **Gemini 2.5 Flash Vision** para leer pantallas de Bosch Kiox/Purion, Shimano Steps, Specialized MasterMind o Garmin. Si sigue sin existir dato confirmado en una bici usada, el Perito aplica `-2.0 pts` preventivos por incertidumbre.

### 6. Filtro Transversal Anti-Reservadas / Agotadas (`S0`)
* **Por qué**: Las tiendas de ocasión mantienen visibles durante semanas las bicicletas ya **Reservadas** o **Vendidas** para captar tráfico orgánico de Google. Sin un filtro dedicado, esas bicis consumían llamadas de enriquecimiento e IA y ocupaban huecos en el Top 3 de Telegram.
* **Cómo se construyó**: `BaseScraper.es_tarjeta_no_disponible` inspecciona clases CSS (`.product-unavailable`, `.out-of-stock`, `.reserved`, `.sold-out`) y etiquetas cortas en los 4 scrapers antes siquiera de instanciar la `Bicicleta`. Luego, `_extraer_disponibilidad_ficha` verifica la ficha de producto completa ignorando frases trampa como *"¿Quieres reservarla?"* o *"Reserva tu cita"*.

### 7. Historial Dinámico de Catálogo y Detección de Inmovilización (`historial_catalogo`)
* **Por qué**: Si solo registramos en SQLite las bicicletas que se envían por Telegram (el Top 3 del día), somos ciegos ante la dinámica global de precios: no sabemos cuántos días lleva una unidad sin venderse en la tienda (métrica clave para negociar o detectar sobreprecio) ni podemos avisar cuando una bici de 3.350 € baja a 2.890 € si antes nunca entró en el Top 3.
* **Cómo se construyó**:
  * Se implementó la tabla `historial_catalogo` en `db.py`.
  * Toda bicicleta que pasa el pre-filtro de listado se inserta o actualiza automáticamente registrando `fecha_primera_vez`, `fecha_ultima_vez`, `precio_actual`, `precio_inicial`, `precio_minimo`, `dias_en_stock` y `rebajas_detectadas`.
  * En cada notificación por Telegram, el mensaje incorpora la línea de trazabilidad: `📊 Seguimiento: ⏳ X días en catálogo | 🏷️ Y rebaja(s) (Ahorro: -Z €)`.

### 8. Clasificación Determinista por Recorrido Físico de Suspensión en Milímetros
* **Por qué**: Las tiendas de reacondicionado usan nomenclaturas comerciales inconsistentes en sus títulos (ej. llamar "XC" a una bici de 150 mm o "All Mountain" a una Light e-MTB de 140 mm). Depender exclusivamente de texto o nombres comerciales provocaba que bicis con geometrías pesadas compitieran indebidamente con verdaderas e-MTB de Cross Country / Downcountry.
* **Cómo se construyó**:
  * `_extraer_recorrido` en `enriquecedor_web.py` extrae los milímetros reales de suspensión (`100-180 mm`) analizando tablas `<dt>/<dd>` y menciones directas de horquillas/amortiguadores (`Fox 34 130mm`, `RockShox SID 120 mm`, `Pike 140 mm`).
  * `prioridad_modalidad` en `evaluator.py` supedita el ranking a la cota física: **`≤ 130 mm` -> Nivel 3 (XC / Downcountry)**, **`131–145 mm` -> Nivel 2 (Light Trail / Downcountry largo)**, **`146–165 mm` -> Nivel 1 (Trail / All-Mountain)** y `> 165 mm` -> Nivel 0 (Enduro).
  * Filtro `S2bis`: Descarte automático e inapelable de unidades con recorrido `> 170 mm` (bicicletas de Enduro severo o Freeride incompatibles con el pliego).

### 9. Radiografía de Mercado en CLI (`python main.py --stats`) y Exportación Markdown
* **Por qué**: El usuario y el desarrollador necesitan ver en cualquier momento qué está pasando en el mercado (precios medios de Orbea Rise o BH iLynx, unidades estancadas, oportunidades en zona de vigilancia) sin depender exclusivamente del push diario de las 12:00 ni consultar tablas SQL a mano.
* **Cómo se construyó**: Se implementó `mostrar_radar_mercado()` activable mediante el flag `--stats` (o `--radar`) y la función `exportar_radar_mercado_md()`, que genera automáticamente `docs/radar_mercado.md` en cada corrida resumiendo cuotas de mercado por tienda, modelos clave, alertas de vigilancia (2.900–3.500 €) y rebajas acumuladas.

### 10. Resiliencia de Red y Rotación de Proxies (`ProxyRotator` en Scrapling 0.5)
* **Por qué**: En tiendas con Cloudflare agresivo (Buhobike y Bike Ocasión), realizar scraping frecuente o enriquecer docenas de fichas de detalle desde una misma IP residencial puede provocar bloqueos preventivos por reputación de IP (HTTP 403/503 o CAPTCHAs interactivos). Aunque `StealthyFetcher` resuelve el handshake y JS de Cloudflare, una IP penalizada en origen bloquea cualquier capa de fetch.
* **Cómo se construyó**:
  * Se implementó `crear_proxy_rotator()` en `scraper_base.py`, integrando el `ProxyRotator` nativo de Scrapling con soporte para rotación secuencial cíclica (`cyclic`) y rotación aleatoria (`random`).
  * El rotador se inyecta de forma transparente tanto en peticiones HTTP rápidas (`FetcherSession` y `Fetcher.get`) como en el navegador stealth (`StealthyFetcher.fetch`).
  * Se extendió a `scrapers/enriquecedor_web.py` para que la apertura paralela de fichas de detalle y la descarga binaria de fotos de odómetro también roten proxies si `PROXY_LIST` está configurada en `.env`.

### 11. Odómetros en Lote Multimodal vs Timeouts de Inferencia Individual
* **Por qué**: Al inspeccionar imágenes de galería de producto para leer displays de cuentakilómetros, las llamadas individuales foto por foto con `gemini-flash-latest` (que mapea internamente a Gemini 3.8 Flash con thinking activado) tardaban > 15s por petición y provocaban `ReadTimeout`.
* **Cómo se construyó**: Se agrupan hasta 6 fotos de la galería en un único payload multimodal enviado a `gemini-3.5-flash-lite` (con fallback a `gemini-3.5-flash`), resolviendo toda la galería en 3–5 segundos con 100% de precisión en la extracción del odómetro (ej. `4.238 km` leídos en el display Shimano de Buhobike) y cacheando el resultado con invalidación reactiva si cambia el dato.

### 12. Aislamiento de Peso de Báscula vs Peso con Embalaje en Buhobike
* **Por qué**: En Buhobike, el bloque de descripción y ficha técnica declara `Peso estimado del producto + embalaje: 22,000 Kg` (caja de transporte y protecciones), mientras que el peso neto de la bicicleta (`19,57 Kg`) se encuentra en una tabla estructurada interna. Un extractor genérico tomaba los 22 kg activando el filtro `S3` (> 21 kg) y descartando bicicletas ultraligeras aptas.
* **Cómo se construyó**: Se implementó el parseo estructurado de `table.caracteristicas-tecnicas-2-tablas` (`<tr><th>/<td>`) y del atributo JSON `#product-details[data-product]`, aislando el peso neto de báscula antes de la descomposición del DOM y descartando cualquier valor asociado al texto contextual de `embalaje`.

### 13. Detección y Alerta de "Mega Chollos" (>50% vs PVP) Condicionada a Excelencia Mecánica (Nota ≥ 9.0)
* **Por qué**: Una e-MTB puede tener un 55% de descuento sobre su PVP nuevo, pero si acumula 5.000 km, holguras de basculante o una batería degradada (nota 3.5 o 5.5/10), calificarla de "Mega Chollo" genera falso FOMO, alerta innecesaria y destruye la credibilidad del peritaje técnico. Un precio de liquidación por desgaste mecánico no es una oportunidad; es simplemente su valor residual real.
* **Cómo se construyó**:
  * Se diseñó una regla bicondicional estricta: `descuento_pvp >= 50%` **Y** `nota >= 9.0`.
  * Solo cuando ambos criterios se cumplen simultáneamente, el notificador (`notifier.py`) dispara la cabecera destacada: `💥🏷️ ¡MEGA CHOLLO e-MTB DETECTADO! (-XX% vs PVP)` y el badge `💥 *MEGA CHOLLO*`.
  * Si la bicicleta acumula un descuento masivo (≥ 50%) pero su nota pericial es `< 9.0`, el sistema la degrada automáticamente a **oferta normal** (`🚵‍♂️ Nueva oportunidad...` o `📉 Bajada de precio`), manteniendo la línea informativa de fábrica (`🏷️ PVP Original: ~XXXX €~ (-XX% | Ahorro: -XXXX €)`) sin estridencias alarmistas.
  * Se incorporó el conteo de Mega Chollos en el Heartbeat diario y la bonificación pericial en `evaluator.py`.

### 14. Segmentación Sonora en Telegram (`disable_notification`): Silencio Operativo vs Alerta Sonora Prioritaria
* **Por qué**: Recibir notificaciones con sonido o vibración todos los días a las 12:00 por ofertas normales de catálogo o por el pulso de diagnóstico diario (Heartbeat) provoca fatiga de alertas (*alert fatigue*) y desensibilización. Si el móvil suena por cualquier bicicleta de rutina, el usuario termina silenciando el canal completo de Telegram y perdiendo las verdaderas oportunidades excepcionales.
* **Cómo se construyó**:
  * Se integró el parámetro nativo `disable_notification: True` de la Telegram Bot API para todas las ofertas estándar de catálogo y para el mensaje diario de diagnóstico Heartbeat en `notifier.py`.
  * La función pericial `es_mega_chollo(bici, nota)` actúa como árbitro centralizado: si y solo si una e-MTB alcanza la excelencia pericial (`nota >= 9.0`) con descuento masivo de liquidación (`>= 50% vs PVP nuevo`), se despacha con `disable_notification: False` (activando el timbre y la vibración sonora prioritaria en el móvil).
  * El comportamiento es configurable de forma reactiva mediante `TELEGRAM_SILENCIAR_OFERTAS_NORMALES` en `.env` / `config.py` y admite anulación manual mediante el parámetro `silencioso: Optional[bool]` en `enviar()`.

### 15. Rotación Dinámica de Alternativas en Análisis Consecutivos (Top 3 Idéntico -> Bloque 4-6)
* **Por qué**: En ejecuciones consecutivas del buscador o en días sucesivos con baja rotación de stock en las tiendas, el Top 3 de oportunidades óptimas suele mantenerse invariable. Volver a notificar exactamente las mismas 3 bicicletas satura la atención y no aporta valor nuevo al comprador; mientras que no notificar nada genera incertidumbre sobre qué otras opciones interesantes existen en el catálogo.
* **Cómo se construyó**:
  * **Persistencia de ejecuciones en SQLite (`db.py`)**: Se creó la tabla `analisis_ejecuciones` (`id`, `fecha`, `top3_ids`, `enviados_ids`, `offset_usado`, `repetido`) que almacena la huella exacta del Top 3 de cada análisis.
  * **Preservación íntegra del pool de candidatas (`main.py`)**: Se refactorizó `_recolectar_oportunidades()` para que devuelva la totalidad de candidatas aptas ordenadas por estricta prioridad (estrictas nuevas -> estrictas conocidas -> respaldo nuevas -> respaldo conocidas), eliminando el truncamiento prematuro a 3 unidades que impedía acceder a los puestos 4, 5 y 6.
  * **Cálculo de rotación por offset cíclico**: Si `ultimo_analisis["top3_ids"] == top3_actual_ids` y existen más de 3 opciones en catálogo, el orquestador avanza automáticamente el offset (`offset_a_usar = 3`), seleccionando las alternativas posicionadas en los puestos #4, #5 y #6 (`oportunidades[3:6]`). Si se vuelve a ejecutar sin cambios, continúa rotando o cicla elegantemente.
  * **Cabecera contextual en Telegram (`notifier.py`)**: Cuando se detecta repetición, el formateador antepone un banner informativo en cada ficha:
    ```markdown
    🔄 *Top 3 sin cambios respecto al análisis anterior*
    💡 _Exponiendo siguiente mejor alternativa #4 del catálogo:_
    ```
  * **Diagnóstico en Heartbeat**: El pulso operativo diario de Telegram reporta la rotación activa con el rango de posiciones expuestas (`🔄 Rotación activa: Top 3 idéntico (exponiendo #4 a #6)`).

### 16. Integración de Wallapop Geolocalizado (Fuenlabrada +50 km) y Peritaje Honesto de Particulares
* **Por qué**: Ampliar el alcance más allá de las 4 tiendas profesionales permite detectar e-MTB de gama alta puestas a la venta por particulares en el entorno cercano (50 km alrededor de Fuenlabrada) a precios muy competitivos (ej. `BH iLynx Race Carbon` por 2.000 €), conservando exactamente los filtros estrictos (`Talla M`, doble suspensión, `> 500 Wh`, `< 21 kg`, `2.000-3.300 €`) sin mezclar envíos lejanos ni ofertas urbanas.
* **Cómo se construyó**:
  * **API de búsqueda por subcategoría (`scrapers/wallapop.py`)**: Consulta `/api/v3/search` con `source="quick_filters"`, `category_id="17000"`, `subcategory_ids="10215"` (Bicicletas eléctricas), coordenadas de Fuenlabrada (`40.2842, -3.7942`), `distance_in_km=50` y rango `2.000-3.500 €` (cubre también la Zona de Vigilancia).
  * **Guardia geográfica Haversine**: Descarta cualquier ítem cuya coordenada supere los `50.0 km` reales aunque Wallapop lo inyecte con promoción nacional (`bump: country`).
  * **NLP sobre descripción libre + Visión IA sin SPA**: Reutiliza los extractores de `enriquecedor_web.py` (mejorados para `t.M`, `size M`, Specialized `S3`, `M/L -> ML`, `540w`, `extender 160w`) sobre título y descripción. Si falta `km`, `enriquecer_bici` inspecciona directamente las URLs de `bici.imagenes` mediante Gemini Vision sin intentar scrapear el HTML Next.js vacío de `es.wallapop.com/item/...`.
  * **Transparencia de garantía (`garantia_anos=0`)**: Distingue vendedores particulares (`has_warranty=False`, `is_refurbished=False` -> `garantia_anos=0`) de tiendas verificadas en Wallapop (`1` año), reflejando `"Sin garantía comercial (particular)"` y la ubicación exacta (`📍 Ubicación: Ciudad (X.X km)`) en `notifier.py` y en `gemini_classifier.py`.

### 17. Deduplicación Inter-Portal, Endurecimiento de Filtros Wallapop/AL y Caché DuckDuckGo
* **Por qué**: Tras integrar Wallapop se detectaron tres fricciones en producción: (1) tiendas como Buhobike republicaban sus mismas bicis en Wallapop exactamente al mismo precio, duplicando alertas u ocultando opciones reales; (2) modelos genéricos de aluminio como `Ghost E-ASX 160 Advanced AL` y títulos vagos (`"Bicicleta Eléctrica BH 237 km"`) o urbanos (`Orbea Diem 10`) se colaban en el análisis; (3) consultar DuckDuckGo sin caché previa tras el orden antiguo disparaba la corrida a ~440–580 segundos.
* **Cómo se construyó**:
  * **Deduplicación cruzada inter-portal (`db.py`, `main.py`)**: `tokens_titulo_dedup` normaliza ruido de anuncio extrayendo explícitamente talla (`talla`/`size`) antes que palabras genéricas y preservando versiones numéricas de modelo (`8.4` vs `8.6`). En `main.py`, `pasa_filtros_estrictos` corre antes de `deduplicar_inter_portal` (evitando que una tienda Talla `L` tape un clon Talla `M`), `deduplicar_inter_portal` verifica compatibilidad de disponibilidad/talla dentro de un margen `±25 €`, y los clones de Wallapop equivalentes a registros ya notificados en `bicis_enviadas` se omiten totalmente.
  * **Fronteras estrictas de modelo y material (`scrapers/wallapop.py`, `gemini_classifier.py`)**: En Wallapop se descartaron urbanas (`diem`, `vibe`, `gain`, etc.), títulos genéricos sin confirmación de amortiguador ni modelo doble, y se reemplazó la lista de subcadenas por el regex con fronteras de palabra `_MODELOS_DOBLE_RE` + normalización `² -> 2` (`Focus JAM²`, `THRON²`), evitando falsos positivos con `"trail"`, `"llevo"`, `"volumen"`, `"riser"` o `"doble pared"`. En `gemini_classifier.py`, `AL` solo se detecta con mayúsculas sobre texto crudo excluyendo frases españolas (`"al 98%"`, `"al día"`), se acotó `CATALOGO_EMTB` (`orbea rise m10/m20/...` sin `"orbea rise m"` que capturaba `"Orbea Rise Motor"`) y se añadió `ghost e-asx` (`24.2 kg Aluminio`).
  * **Caché resiliente de DuckDuckGo (`scrapers/enriquecedor_web.py`)**: Reordenado el catálogo local antes de DuckDuckGo, filtradas consultas sin modelo específico (`_es_consulta_web_especifica` con normalización Unicode NFD) y blindado `completar_desde_duckduckgo` (`ddg_v2:`) con lock por clave (`_obtener_lock_ddg`), extracción incondicional de `peso_kg`, `ano` y `suspension_trasera` sin envenenamiento parcial y sin cachear fallos HTTP/anti-bot (`""`, `anomaly-modal`), reduciendo el tiempo total en vivo a **115.3s**.

### 18. Entrega por Página (1 por Portal) con Rotación Ping-Pong (`#1 -> #2 -> #1`)
* **Por qué**: Al ordenar el catálogo entero priorizando solo bicis no notificadas previamente (`estrictas_nuevas > estrictas_conocidas`) y recortar globalmente a `[:3]`, los anuncios nuevos de Wallapop (`6.5/10`) expulsaban del Telegram mejores oportunidades vigentes de Upway (`8.0/10`), Bike Ocasión o Buhobike, dando la falsa impresión de que solo buscaba en Wallapop.
* **Cómo se construyó**:
  * **Ranking por calidad real (`main.py`)**: `_recolectar_oportunidades` y `clave_orden_estrictas` ordenan primero por salud mecánica verificada (`km is not None and km <= 4000`), ausencia de Línea Roja/anuncio genérico, modalidad (`XC > Light e-MTB > Trail`), nota pericial y menor peso, dejando la novedad solo como desempate final.
  * **Selección por portal (`seleccionar_por_portal`, `db.py`)**: Elige exactamente **1 mejor bicicleta por cada portal** con stock apto (`Wallapop`, `Bike Ocasión`, `Upway`, `Buhobike`, `Mammoth`). Si la `#1` real de un portal no cambió desde la corrida anterior: el **Día 2** expone la `#2` válida (nunca anuncios genéricos descartados `<= 4.5`), y el **Día 3** retorna a la `#1` confirmando que sigue liderando ese portal. El estado (`estado_portales`) solo avanza para portales cuyo envío Telegram tuvo éxito y no se borra ante corridas vacías.

### 19. Perito Mecánico Escéptico y Estricto v2 (`gemini_classifier.py`, `models.py`, `scrapers/wallapop.py`)
* **Por qué**: Los anuncios genéricos de Wallapop sin marca/modelo (`"BICI MONTAÑA ELECTRICA DOBLE CARBONO NUEVA"`) o contradicciones (`"NUEVA"` con >50 km) alcanzaban notas altas (`8.5/10`), y motores Full Power + `>= 625 Wh` recibían estimaciones de peso optimistas (`< 21 kg`).
* **Cómo se construyó**:
  * **Reglas anti-alucinación y física realista (`_es_anuncio_generico_sin_modelo`, `_detectar_contradiccion_nueva`, `_es_motor_full_power`, `_es_excepcion_ligera`)**: Prohibido inventar componentes no declarados (`-1.5 pts` si faltan); las e-MTB Full Power (`>= 625 Wh` o batería sin confirmar) no pueden bajar de `22.5 kg` salvo excepciones ligeras explícitas (`Orbea Rise`, `BH iLynx Race/Trail Carbon`, `Cannondale Moterra SL`, `Amflow PL Carbon`, `Mondraker Neat/Dune >=500Wh`, `Pivot Shuttle SL >=500Wh`), con clamp post-Gemini.
  * **Corrección estricta de motores**: `BH iLynx Race/Trail` sin `+` fijado a `BH 2EXMAG` (cerrado), `BH iLynx+` fijado a `Shimano EP801` (abierto), `Orbea Rise 2021-2022` a `Shimano EP8-RS`, `2025+` a `Shimano EP801-RS Gen2`, y Bosch marcado como dependiente de taller oficial (no muestra SoH/ciclos en app de usuario).
  * **5 Líneas Rojas y rúbrica sin bonos (`perito_v5`)**: Base `10.0` con 5 ejes estrictos incluyendo **Garantía/Canal** (`tienda España 0.0`, `extranjera -1.0`, `particular con factura -1.0`, `sin factura -1.5` con extracción `tiene_factura` en Wallapop) y topes: Talla != M (`0.0`), Batería < 500 Wh (`4.0`), Peso > 21.0 kg (`4.0`), Km > 6.000 (`4.5`) y Anuncio genérico (`4.5`), en formato `🧮 Auditoría Pericial`.

### 20. Canal Exclusivo Black Friday (`<= 3.500 €`, `Black_Bike_Beast`) y PVP en Mammoth (`.is__old`)
* **Por qué**: Las ofertas exclusivas de Black Friday en bicis **completamente nuevas (`0 km`) o de exposición (`<= 50 km`)** suelen situarse entre `3.000 €` y `3.500 €` y quedaban descartadas por el techo diario de segunda mano (`3.300 €`), además de que `scrapers/mammoth.py` no capturaba el PVP tachado porque Mammoth usa `<span class="price is__old">` (devolvía `0` bicis con PVP antes del fix vs `28/66` después).
* **Cómo se construyó**:
  * **Pre-filtro y rúbrica dedicada (`pasa_prefiltro_black_friday`, `evaluar_oportunidad_black_friday` en `evaluator.py`)**: rescata unidades nuevas/exposición entre `2.000 €` y `3.500 €` para enriquecimiento único en `_recolectar_oportunidades` sin contaminar el flujo diario (`<= 3.300 €`), exigiendo datos confirmados de **Talla M**, **doble suspensión**, **peso `< 21.0 kg`**, **batería `>= 500 Wh`**, **`km <= 50` sin contradicciones** (`km=None` queda descartado) y **descuento verificado `>= 35%` sobre PVP** (`nota_bf >= 7.5/10`).
  * **Segundo bot independiente y tabla SQLite propia**: configurado mediante `TELEGRAM_BOT_TOKEN_BLACK_FRIDAY` y `TELEGRAM_CHAT_ID_BLACK_FRIDAY` (con fallback a `TELEGRAM_CHAT_ID`), notificador unificado `_enviar_telegram` + `enviar_black_friday` + pulso operativo `enviar_heartbeat_black_friday` en `notifier.py`, informe consolidado automático **Top 3 más interesantes fuera de tope/criterio** (`enviar_informe_respaldo_black_friday` cuando 0 unidades cumplen `<= 3.500 €`) y deduplicación aislada en `bicis_black_friday_enviadas` (`db.py`, con clave `respaldo:` separada para no bloquear futuras alertas estrictas si bajan a `<= 3.500 €`).

### 21. Purga Radical a XC Puro (`<= 130 mm`), Bloqueo Post-Enriquecimiento y Resiliencia en `GEMINI_MODELS` (`perito_v6_xc`)
* **Por qué**: Aceptar `"Light e-MTB"`, `"Trail"` y `"All Mountain"` hasta `170 mm` provocaba que modelos Trail/All Mountain (`Orbea Rise`, `BH iLynx Trail`, `Moterra SL`, `Levo SL`, `Fuel EXe`, `Haibike Lyke`, `Santa Cruz Heckler SL`, `Focus JAM²/THRON²`, `KTM Macina Scarp SX` —que en ficha real monta `400 Wh` y `140 mm` Trail—) coparan las alertas y el Top 3 en lugar de verdaderas e-MTB de Cross Country / Downcountry. Además, en llamadas en vivo `gemini-3.5-flash` devolvía `HTTP 429` y `gemini-3-flash-preview` superaba los 20s de timeout cuando ejecutaba razonamiento interno (*thinking*) por defecto.
* **Cómo se construyó**:
  * **Restricción dura XC (`config.py`, `evaluator.py`, `main.py`)**: Se redujo `MODALIDADES_VALIDAS` estrictamente a `["XC", "Cross Country", "Downcountry"]` y se fijó `RECORRIDO_MAX_XC_MM = 130`. Las funciones `es_modalidad_xc`, `es_modelo_trail_o_enduro` (`_PATRONES_MODELO_TRAIL_ENDURO` con normalización `² -> 2`) y el chequeo de `recorrido_mm > 130` filtran primero con `completar_con_catalogo` antes de enriquecer, vuelven a validar tras el enriquecimiento web/IA en `_recolectar_oportunidades` (`[Descarte Trail/Enduro]`) y excluyen Trail/Enduro incluso de `historial_catalogo` / Radar.
  * **Separación entre peso empírico real y catálogo estático (`gemini_classifier.py`)**: En `enriquecer_y_valorar_bici`, `peso_empirico_previo` ya no considera empírico el peso estimado por el diccionario local `CATALOGO_EMTB` (`peso_tras_cat`): solo se considera verificado si proviene de la ficha web/anuncio (`peso_despues_web`) o de DuckDuckGo real (`ddg_aporto_peso`). Así, en Black Friday no entra ninguna unidad con peso teórico sin báscula/fuente real (`_peso_estimado = True`).
  * **Fallback IA rápido sin timeouts (`config.py`, `gemini_classifier.py`, `scrapers/enriquecedor_web.py`)**: Se reordenó `GEMINI_MODELS` priorizando `gemini-3.5-flash-lite` -> `gemini-3-flash-preview` -> `gemini-3.5-flash`, inyectando `thinkingConfig: {"thinkingBudget": 0}` para `3-flash` tanto en texto como en visión por lotes e invalidando automáticamente caché previa mediante la versión `perito_v6_xc`.

### 22. Caza Nacional de Unicornios XC (`<= 3.500 €`) y Fazua Ampliable (`420–430 Wh` + Extender)
* **Por qué**:
  1. Limitar Wallapop a `50 km` de Fuenlabrada dejaba fuera escasas e-MTB XC puras de toda España (`Wilier Urta Hybrid`, `Scott Lumen`, `Focus VAM²`, `BMC Fourstroke AMP`, `BH iLynx Race Pro`) en presupuesto.
  2. Elevar sin condiciones el tope diario a `3.500 €` habría llenado Telegram de modelos Trail o usados caros; solo merece romper el tope diario de `3.300 €` si es un **Unicornio XC** casi nuevo (`<= 500 km`) y de alta autonomía real (`>= 600 Wh`).
  3. Exigir `>= 500 Wh` nativos en Black Friday descartaba e-MTB XC ligeras con motor Fazua Ride 60 (`420–430 Wh`, ej. *Wilier Urta Hybrid*) incluso cuando su precio (`<= 3.050 €`) permite comprar el Range Extender oficial de `+210 Wh` (~`450 €`) y obtener `630–640 Wh` totales sin pasarse del presupuesto de `3.500 €`.
* **Cómo se construyó**:
  * **Búsqueda nacional dedicada (`config.py`, `scrapers/wallapop.py`)**: `WALLAPOP_UNICORN_QUERIES` lanza consultas nacionales en Wallapop filtradas con `_UNICORNIOS_NACIONALES_PATRONES` por límites de palabra (`\bi[\-\s]?lynx\s+race\b`, `\bwilier\s+urta\b`, etc., evitando falsos positivos como `"Race Face"` o `"llevamos"`), deduplica anuncios multi-ciudad comparando `(talla, precio ± 10 €, titulos_equivalentes_dedup)` y priorizando la menor distancia Haversine a Fuenlabrada, extrae PVP declarado (`_extraer_pvp_wallapop`) y baterías `420/430/480 Wh`, y mapea `"sin estrenar"`/`"a estrenar"` a `km=0` solo cuando no acompaña recambios (`cadena`, `cubiertas`, `frenos`, etc.).
  * **Reglas `es_unicornio_xc` y `es_xc_ampliable_en_presupuesto` (`evaluator.py`, `main.py`, `notifier.py`)**:
    * En flujo diario, las unidades en Vigilancia (`3.301–3.500 €`) que cumplen `es_unicornio_xc` (`<= 130 mm`, `< 19 kg`, `>= 600 Wh`, `<= 500 km`, `<= 3.500 €`) promocionan al flujo diario tras el enriquecimiento (`en_flujo_diario`, `+1.5` en `_puntuacion_precio_excepcional`).
    * En Black Friday (`@BlackBikeBeast_bot`), `es_xc_ampliable_en_presupuesto(bici, 3500)` admite e-MTB XC puras verificadas Fazua `420–430 Wh` `< 19 kg` cuando `bici.precio <= 3.050 €` (`>= 450 €` libres para el extender `+210 Wh`), informando en Telegram el coste y capacidad totales estimados (`~640 Wh`, `~3.300 €`).
  * **Extracción acotada de odómetro (`scrapers/enriquecedor_web.py`)**: `_extraer_km` exige sufijo `km`/`kilómetros` tras `recorrido`/`rodaje` (y lookahead negativo `(?!\s*mm\b)`) para no confundir recorridos de suspensión (`120 mm`), y recorta la ventana contextual del Paso 3 en fronteras de oración (`[.;!\n]`) bloqueando expresiones de autonomía (`da para`, `modo eco`, `modo turbo`, `modo trail`, `con una carga`, `máxima potencia`).

### 23. Blindaje Black Friday (`> 500 Wh`, `< 21 kg`, `<= 3.500 / 4.000 €`), `Mammoth /filtrarproductos`, Radio Wallapop `<= 50 km` y Afinado Anti-Full-Power (`23–24/11`)
* **Por qué**: El pliego definitivo de compra exige no mezclar rígidas ni e-MTB Full Power pesadas (`>= 21 kg`) con chollos ligeros, acotar Wallapop estrictamente a recogida local (`<= 50 km` desde Fuenlabrada) dejando la compra online nacional exclusivamente a tiendas oficiales `0 km`, evitar que un mismo modelo en dos colores ocupe dos huecos en Beast, y rotar automáticamente a las siguientes candidatas cuando la búsqueda se repite sin novedades.
* **Cómo se construyó**:
  * **Jerarquía `XC (3) > Trail ligera (2) > MTB (1)` en dos escalones (`evaluator.py`, `main.py`)**: Tanto el Canal Diario (para ocasión/Wallapop) como `@BlackBikeBeast_bot` aplican `es_full_power_o_pesada` (bloqueando `Berria Mako Hybrid`, `Orbea Rise LT H` Alu `21.8 kg`, `BH iLynx 9.8`, `Amflow TL` `22.6 kg`, `Cube Stereo Hybrid`, `Trek Rail`, `Wild`, etc. y reconociendo `Cannondale Moterra Neo SL 2` `19.8 kg` `601 Wh`), exigiendo estrictamente doble suspensión y batería `> 500 Wh`. Beast prioriza `<= 3.500 €` antes del respaldo `3.501–4.000 €`, y deduplica variantes de color dentro del mismo portal conservando siempre la más barata (`_encontrar_equivalente_idx`).
  * **Mammoth AJAX completo + Inferencia OEM (`scrapers/mammoth.py`, `gemini_classifier.py`)**: `MammothScraper` consulta `POST /filtrarproductos` en `PrecioAscendente` y `DescuentoDescendente` (conservando el menor precio por `bici_id` y saltando de 60 tarjetas aleatorias a ~139-143 unidades), mientras `CATALOGO_EMTB` aporta `componentes_default` solo para unidades `km=0` de tiendas nuevas cuando su ficha omite la tabla HTML de montaje.
  * **Wallapop estrictamente local y coma decimal español (`config.py`, `scrapers/wallapop.py`, `enriquecedor_web.py`)**: Fijado `WALLAPOP_PERMITIR_NACIONAL = False` en todo flujo Wallapop, `_parsear_precio` con `€` opcional para `"antes 4599€"`, `_parsear_entero_km` respetando decimales españoles (`"2.293,8 km" -> 2294`), filtro de viñeta `"- Range Extender"` y flag CLI `python main.py --omitir-enviadas` + rotación `__beast__` persistente.

### 24. Expansión a 9 Portales Españoles (`Sanferbike`, `Bicimarket`, `Escapa`, `Fabregues`), Stock Real Talla M y `[Perito Rápido]` (`24–25/11`)
* **Por qué**: Con solo 2 tiendas online de bicis nuevas (`Mammoth` y `Buhobike`), la cobertura Black Friday nacional de Light e-MTB `0 km` perdía múltiples ofertas activas en distribuidores oficiales españoles. Tras auditar 8 webs candidatas vía HTTP/DOM (descartando `Bicispasaje` por HTTP 403, `Pedalmoto` por 0 Light e-MTB `<= 4.100 €` y `BikePhilosophy` por latencia > 4s), se seleccionaron las 4 tiendas viables con mejor catálogo y tiempos de respuesta (`0.7s–2.7s`).
* **Cómo se construyó**:
  * **Centralización de tiendas nuevas (`config.py`)**: Se sustituyeron comprobaciones hardcodeadas `("mammoth", "buhobike")` repartidas en 4 módulos por `SitioObjetivo.es_tienda_nueva` + `config.es_sitio_tienda_nueva(sitio, url, titulo)` (verificando además `es_unidad_test_o_demo` con borde `\bdemo\b` para no marcar `0 km` unidades *Test Ride* o *Demo*). Los nuevos sitios se añadieron en `SITIOS[5..8]` para no alterar ningún test acoplado a `SITIOS[0..4]`.
  * **Adaptadores modulares (`prestashop_base.py`, `sanferbike.py`, `bicimarket.py`, `escapa.py`, `fabregues.py`)**:
    * `PrestaShopBaseScraper` unifica paginación, precios/PVP y guardas comunes para `Sanferbike` (con lectura directa de stock por talla vía `.js-miniature-product-variants` / `data-qty-*` en tarjeta), `Bicimarket` (faceta Doble Suspensión) y `Fabregues` (limpieza de códigos SKU `|EC796|`).
    * `EscapaScraper` (BigCommerce) activa `usar_requests_primero = True` porque CloudFront/BigCommerce bloquea TLS de `curl_cffi` con 403 pero responde HTTP 200 en ~0.7s con `requests`, descartando tarjetas con botón `Avísame`.
  * **Stock real en Talla M y bloqueo Enduro / `BH iLynx+` / `Avinox` (`enriquecedor_web.py`, `evaluator.py`, `gemini_classifier.py`)**:
    * `_extraer_tallas_disponibles_ficha` ignora el `#fragment` por defecto de PrestaShop (ej. `#/...-talla-xl`), parsea `.product-variants-item` (incluyendo `.disabled` en `span.radio-label` hijo) y `BCData.product_attributes.in_stock_attributes` en BigCommerce, normaliza `MD -> M` evitando confundir `SM` (=Small BH) y respeta `M/L -> ML`, con caché TTL de 6 horas indexada sin `#fragment`.
    * En vivo se detectaron y bloquearon nuevas familias Full Power / Enduro: `BH iLynx+ SL` (Aluminio, `Shimano EP6`, `630 Wh`, `~22.8 kg`), `BH iLynx+ Enduro` (`160–170 mm`, `22.4–22.6 kg`), `BH iLynx+ Trail Carbon 8.7` (`21.2 kg`), `BH iLynx+ DL/NX`, `Olympia Hekton`, `Megamo Reason AL/Flame/Reach`, `Mondraker Scree`, `Raymon`, motores `DJI Avinox` (preservando `Amflow PL`) y modelos `SUV` (`Superior eXF 8069 B SUV`, `BH ATOMe SUV`), más `_motivo_descarte_enduro` (`> 165 mm` o título `Enduro` en Beast) y patrones `ilynx trail` / `ilynx race` para títulos con palabra intermedia de Fabregues (`"Bicicleta BH Eléctrica Ilynx Trail..."`).
    * Añadido cortocircuito **`[Perito Rápido]`** en `enriquecer_y_valorar_bici` antes de DuckDuckGo y Gemini API cuando la ficha ya confirma `disponible=False`, `talla != M` o ausencia de doble suspensión, recortando la corrida total de 9 portales de **`75.5s` a `37.5s`**.

### 25. Refuerzo Anti-Gravel/SUV, Guardia de Rígidas en Upway y Nuevas Full Power (`26/11`)
* **Por qué**: Tras revisar la ejecución programada (`#31`, `25/11 12:00:45`, `42.6s`) y auditar los catálogos en vivo de los 9 portales hoy `26/11` (descartando de nuevo `Pedalmoto` y `BikePhilosophy` por `HTTP 404` / ausencia de stock útil), afloraron tres vectores residuales de ruido: bicicletas e-gravel (`ORBEA DENNA`) y trekking/SUV (`Flyer Goroc`), rígidas listadas dentro de `/collections/doble-suspension` en `Upway` (como `Haibike AllTrack 7`) porque `UpwayScraper` asignaba `suspension_trasera="si"` sin pasar por el filtro de modelo no doble, y familias Full Power `>= 22 kg` detectadas en fichas de tienda (`Canyon Spectral:ON`, `Neuron:ON`, `Torque:ON`, `Stevens E-Inception`, `MMR X-Bolt 120`, `Rockrider E-FEEL 700 S`, `E-EXPL 520`).
* **Cómo se construyó**:
  * **Guardia de rígidas en Upway (`scrapers/upway.py`, `scraper_base.py`)**: `UpwayScraper` importa `es_modelo_no_mtb_doble` y marca `suspension_trasera="no"` antes de aceptar la tarjeta cuando el título coincide con modelos no doble (como `Haibike AllTrack`), además de ampliar `_PATRONES_NO_MTBD_COMUNES` con `"denna"` (`ORBEA DENNA`) y `"goroc"` (`Flyer Goroc`).
  * **Bloqueo Full Power verificado (`evaluator.py`, `test_buscador.py`)**: Tras contrastar pesos empíricos (`MMR X-Bolt 120` `22.3–23.5 kg`, `Rockrider E-FEEL 700 S` `24.8–25.4 kg`, `Canyon Spectral:ON` `21.8–22.9 kg`, `Canyon Neuron:ON` `22.6–25.5 kg`, `Stevens E-Inception` `22.5–25.3 kg`), se amplió `_PATRONES_MODELO_FULL_POWER_PESADA` (`spectral:on`, `spectral on`, `neuron:on`, `neuron on`, `torque:on`, `torque on`, `stevens e-inception`, `e-inception`, `x-bolt`, `e-feel`, `e-expl`) cubierto con la regresión TDD `test_afinado_26nov_full_power_gravel_y_upway_rigida`.
  * **Validación dinámica de reposición en tiempo real (`#32`, `44.1s`)**: En la ejecución en vivo de hoy, la caché TTL 6h y el lector de variantes PrestaShop detectaron al instante la reposición de Talla M en `Bicimarket` para `BH iLynx Trail Carbon 8.7` (`3.499 €`, `-44.5%`), promocionándola al `#1` de `@BlackBikeBeast_bot`, mientras filtraron por `[Perito Rápido]` la `BH iLynx Trail Carbon 8.8 2023` al quedarse solo en `talla=L`.

### 26. Modo Caza Black Friday & Cyber Monday (`--modo-caza`) (`26/11`)
* **Por qué**: En campañas de picos rápidos de stock y rebajas (Black Friday y Cyber Monday), ejecutar una sola vez al día (`12:00`) con TTL de 6 horas hace perder reposiciones fugaces o chollos flash, mientras que re-ejecutar `--once` cada 2 horas sin cambios generaría spam constante en Telegram. Además, **BH** dominaba los Top 3 por encima de modelos prioritarios (**Orbea Rise**, **Scott Lumen**, **Cannondale Moterra SL**, **Specialized Levo SL**, **Trek Fuel EXe**, **Mondraker Neat**, **Focus VAM²**), y existían dos bloqueos estructurales ocultos: `es_mega_chollo` exigía `nota >= 9.0` cuando el Perito (`auditar_perito_mecanico`) penaliza `-2.0` pts por encima de `3.150 €` (tope `8.0/10`), y elevar `PRECIO_MAX_EXCEPCIONAL_EUR = 3300` para cazar ocasión premium habría roto las garantías del canal diario.
* **Cómo se construyó** (spec ODD en [odd/tasks/modo-caza-black-friday.md](odd/tasks/modo-caza-black-friday.md)):
  * **Priorización no-BH y excepción irrechazable (`config.py`, `evaluator.py`, `main.py`, `notifier.py`)**: `prioridad_marca` sitúa las marcas no-BH por delante en Diario (`clave_orden_estrictas`, `clave_orden_respaldo`) y en `@BlackBikeBeast_bot` (`black_friday_pool`, `pool_beast`), relegando BH a 2.º plano (`[2º plano BH]`) salvo cuando cumple `es_bh_irrechazable` (`[🔥 BH IRRECHAZABLE]`: nueva/semi `<= 2.900 €` con `>= 45%` o `<= 3.100 €` con `>= 50%`, ocasión `<= 2.300 €` con `<= 1.200 km`, o carbono ultraligero `<= 19.0 kg` con `>= 40%`). Se integró tras `sin_linea_roja` y antes de `mod_prio` para no ocultar marcas objetivo sanas sin impedir mostrar una BH sana si es la única oferta en ese portal.
  * **Detector transversal Sniper y regla dual `es_mega_chollo` (`evaluator.py`, `db.py`, `notifier.py`, `main.py`)**: `evaluar_chollo_sniper` evalúa **antes** de los topes de rotación cualquier candidata que supere los guardas mecánicos duros en 3 disparadores (`T1` nueva/semi `<= 3.600 €` con `>= 40%` y peso empírico/catálogo `_peso_catalogo` `<= 20.5 kg`; `T2` carbono `<= 2.850 €` y `<= 2.000 km`; `T3` bajada flash `>= 150 €` con ocasión `<= 3.500 €` y `<= 2.500 km`), excluyendo BH ordinaria. Para no contaminar el diario con `3.301–3.500 €`, `main.py` alimenta el bucket aislado `sniper_ocasion_pre` en el prefiltro; persiste alertas en `alertas_sniper_enviadas` (con deduplicación cross-bucket también contra clones Wallapop `±25 €`), y `es_mega_chollo` mantiene intacto `pct_dto >= 50% and nota >= 9.0` hasta `3.150 €` mientras habilita `(pct_dto >= 50% and nota >= 7.5) or (pct_dto >= 40% and nota >= 8.0)` en `> 3.150 €`.
  * **Infraestructura `--modo-caza` anti-spam, cobertura ampliada y automatización (`enriquecedor_web.py`, `gemini_classifier.py`, `main.py`, `scrapers/*`, `CRON.md`)**: TTL de ficha reducido a **45 min** en modo caza, re-evaluación automática ante cambios de `cache_precio` o `pvp_original_int` en IA, lock atómico `cache/buscador.lock` (stale timeout 15 min), silenciado completo de rotaciones Diario/Beast/Heartbeats sin novedades ni bajadas `>= 50 €`, paginación ampliada (`Upway`, `Sanferbike`, `Escapa`, `Buhobike`, `Mammoth` hasta `4.400 €`), nuevas queries locales Light e-MTB en Wallapop, ficha `Levo SL Comp Alloy` (`20.1 kg`), y tarea programada paralela `BuscadorBiciOcasion_BlackFriday` usando el binario directo `pythoncore-3.15-64\python.exe`.

### 27. Auditoría Black Friday en vivo y Bloqueo de Modelos 2026/2027 (`27/11`)
* **Por qué**: Tras la primera noche de operación de `BuscadorBiciOcasion_BlackFriday` (`23:55` en `64.4s` y `01:55` en `56.5s`, ambas `LastTaskResult: 0` y `0` spam), la auditoría matinal de Black Friday reveló: (1) `NumberOfMissedRuns: 4` (`03:55–09:55`) por apagado total del equipo a las `02:37` (`Shutdown Off`, ya que `WakeToRun` solo despierta desde Modo de espera S3); (2) la entrada en vivo al prefiltro/Perito IA de modelos Enduro/Full Power sin bloqueo previo (`Focus Sam 26.7` `25.0 kg` / `180 mm` y `Raymon railray 180 Pro` `26.0 kg` con typo de título en Upway) junto con referencias nuevas 2026/2027 (`Megamo Ryal 10 2027` Avinox M2 `800 Wh`, `Megamo Reason Air 2027` `22.04 kg`, `Merida ETMO 500 Pro` `~26.8 kg` y `Merida eOne-Eighty 700` `~27.0 kg`). También se validó que `Trek Fuel+ EX 8 Gen 2` (`Mammoth`, `3.299,40 €`) queda descartada correctamente por `21.08 kg` (`>= 21.0 kg`) y `KTM Macina Scarp SX Elite` por `400 Wh`, mientras en `Buhobike Segunda Mano` apareció `ORBEA RISE H20 29 T-M` a `1.999 €` (fuera de filtro diario `< 2.000 €` y `peso_kg: 24.0` en su ficha).
* **Cómo se construyó** (`daa088c`):
  * **Bloqueo Full Power/Enduro 2026–2027 (`evaluator.py`, `gemini_classifier.py`, `test_buscador.py`)**: Añadidos `"megamo ryal"`, `"megamo reason air"`, `"merida etmo"`, `"eone-eighty"`, `"eone eighty"`, `"focus sam"` y `"raymon railray"` en `_PATRONES_MODELO_FULL_POWER_PESADA` más sus fichas reales en `CATALOGO_EMTB`, validados por la regresión TDD `test_auditoria_27nov_modelos_2027_full_power_y_focus_sam`. La corrida posterior `python main.py --once --modo-caza` recortó el prefiltro de `44` a **`41` candidatas** y bajó la duración de `54.2s` a **`44.1s`** eliminando llamadas innecesarias a Gemini.
  * **Documentación operativa de energía y limpieza (`CRON.md`)**: Documentada la diferencia S3 (`WakeToRun`) vs S5 (`Shutdown Off`), la recuperación manual tras apagados y el comando `Unregister-ScheduledTask` para limpiar `BuscadorBiciOcasion_BlackFriday` tras el `01/12/2026`.

### 28. Stock real PrestaShop Color y Talla M y botón add-to-cart (`28/11`)
* **Por qué**: En tiendas PrestaShop multicolores sin matriz `data-qty-*` (**Bicimarket**), el servidor devuelve una única combinación por defecto en HTML estático según el color activo en caché/CDN. Al inspeccionar las fichas en vivo se detectaron dos fallos inversos: (1) **`bicimarket-54681` (`BH iLynx Trail Carbon 8.7`, `3.499 €`, `-44.5%`)** mostraba el botón `<button class="btn btn-primary add-to-cart">No disponible</button>` (en ocasiones sin atributo `disabled` y manteniendo `"Envío de 2 a 6 días"` en `#product-availability`) sin marcar `.disabled` en el radio `M` para ciertos colores, entrando falsamente en el Top 3 Beast cuando en realidad estaba agotada en `M` en los 4 colores (`rojo`, `naranja`, `negro`, `Cobre`); (2) **`bicimarket-54682` (`BH iLynx Trail Carbon 8.8 2023`, `3.999 €`, `M` comprable en `rojo`)**, **`bicimarket-58720` (`BH iLynx Trail 8.1`, `3.599 €`, `M` comprable en `Verde/oro` y `Verde/Turquesa`)** y **`bicimarket-58721` (`BH iLynx Trail 8.2`, `3.999 €`, `M` comprable en `Verde/Turquesa`)** entraban y salían del pool de Beast según qué color sirviera Bicimarket por defecto (`negro` o `azul/Turquesa` tienen `M` deshabilitada). Adicionalmente se auditaron en vivo **Upway** (`20` extraídas a las `10:37`: `Focus Vam² SL 9.8` `2.349 €` solo en `XL`, resto Full Power/Enduro/SUV) y **Mammoth** (`120` unidades `<= 4.500 €`: `Orbea Rise LT H20 2026` `3.974,25 €` descartada por `21.8 kg` en Aluminio `>= 21 kg` y `Orbea Rise H30 2026` `3.524,25 €` ya cubierta), confirmando que no había Light e-MTBs Talla `M` válidas omitidas.
* **Cómo se construyó**:
  * **Sonda AJAX PrestaShop Color × Talla M (`scrapers/enriquecedor_web.py`)**: `_verificar_stock_prestashop_m_por_colores`, `_post_prestashop_refresh` (reutilizando `crear_proxy_rotator()`, fallback `Fetcher.post` → `requests.post` y corte temprano tras 2 fallos consecutivos de red) y `_variante_ps_m_en_stock`. Si `#add-to-cart-or-refresh` tiene grupo de colores y talla `M` sin `data-qty-*` (omitiendo `Buhobike`), aplica *fast-path* `0` AJAX cuando `M` ya viene `checked`, sin `.disabled` ni disponibilidad negativa; si no, consulta `?controller=product&ajax=1&action=refresh` por color (máx. 6) exigiendo JSON con `product_variants`/`product_add_to_cart` reales, radio `M` presente y sin fallback silencioso a otra talla marcada (`L`/`S`), sin `attribute-not-in-stock`/`.disabled`, sin `#product-availability` agotado y con botón de compra habilitado. Si ningún color tiene `M` comprable, excluye `"M"` (`excluir_tallas={"M"}`) en `_extraer_tallas_disponibles_ficha`; si un color secundario sí tiene `M`, fija `talla="M"` y `variante_m_confirmada=True` para no heredar badges agotados del color por defecto.
  * **Compatibilidad con `Sanferbike`, `Fabregues` y carruseles relacionados (`_debe_comprobar_boton_carrito`, `_es_en_carrusel_relacionados`)**: `Sanferbike` mantiene `0` peticiones AJAX al llevar `data-qty-*` por color en el HTML y evita falsos bloqueos si el color/talla inicial marca `0`; `Fabregues` (`allow_oosp: 1`) conserva la prioridad de `attribute-not-in-stock` aunque el botón diga `'Añadir al carrito'`; en monocolor con otra talla marcada (`S` agotada y `M` en stock) `_debe_comprobar_boton_carrito` no aplica el botón de `S` sobre `M`; y `_grupos_variantes_prestashop` / `_tiene_marca_disponibilidad_negativa_dom` ignoran carruseles `.related-products` y `.product-miniature` antes de descomponer el DOM.
  * **Validación TDD y revisión adversarial (`test_buscador.py`, `jd-judge-a`)**: `test_prestashop_bicimarket_colores_y_boton_no_disponible` verifica los 6 escenarios offline (`54681` sin stock en ningún color, `54682` rescate por color secundario frente a DOM agotado, `Fabregues allow_oosp`, `Sanferbike data-qty-*`, monocolor `S` agotada + `M` libre, aislamiento frente a `.related-products` y selectores seguros con comillas), con auditoría independiente de `jd-judge-a` sin bloqueantes ni críticos.

### 29. Auditoría Cyber Monday, Bloqueo `Raymon Durok` y Modo `--omitir-enviadas` (`30/11`)
* **Por qué**:
  1. Tras un apagado el sábado (`28/11 14:16`, `Kernel-Power 109`) y un reinicio inesperado el lunes (`30/11 11:53`, `Kernel-Power 41`), Task Scheduler acumuló `NumberOfMissedRuns: 2` en `BuscadorBiciOcasion` y `23` en `BuscadorBiciOcasion_BlackFriday`. Al lanzar manualmente el barrido de Cyber Monday (`30/11 12:48`, `53.5s`, `EXEC 45`) apareció una nueva ficha en Bicimarket (`Raymon Durok Comp` 2027, `3.799 €`, motor `Avinox M2` `125 Nm`, `800 Wh`, cuadro de Aluminio, Enduro `150 mm`, `24.5 kg`) que cruzó el pre-filtro hasta enriquecimiento y Gemini (`1.5/10` por peso `> 21 kg`) porque `"raymon durok"` aún no estaba en la lista de exclusión previa.
  2. Tanto en `EXEC 45` (`12:48`) como en la franja horaria de `--modo-caza` (`13:55`, `54.1s`, silenciosa sin spam), el catálogo se mantuvo congelado sin altas nuevas ni bajadas de precio (`0` Snipers, `0` rebajas, mismo pool Beast de `7` bicis), por lo que se activó una corrida con `--once --omitir-enviadas` para inspeccionar el resto del catálogo apto sin repetir las ya enviadas y validar en vivo el ahorro del nuevo filtro.
* **Cómo se construyó**:
  * **Bloqueo temprano y ficha técnica dedicada (`evaluator.py`, `gemini_classifier.py`, `test_buscador.py`)**: Se añadió `"raymon durok"` a `_PATRONES_MODELO_FULL_POWER_PESADA` (descartándolo antes de enriquecer en `pasa_filtros_estrictos`, `pasa_prefiltro_black_friday` y `pasa_prefiltro_respaldo_black_friday`) y se creó su entrada propia en `CATALOGO_EMTB` (`24.5 kg`, `800 Wh`, `Avinox M2`, `Aluminio`, `Enduro`, `150 mm`), separándola intencionadamente del bloque `Raymon` con Yamaha/`630 Wh` para reflejar con precisión la plataforma Avinox 2027. Cubierto siguiendo TDD (`RED → GREEN`) en `test_bloqueo_raymon_durok_full_power()`.
  * **Validación en vivo con `--once --omitir-enviadas` (`30/11 15:10`, `45.4s`, `EXEC 46`)**: El embudo bajó de `42` (`13` respaldo) a **`41` candidatas pre-filtradas (`12` respaldo)** confirmando `0` consultas a ficha/Gemini para `Raymon Durok Comp` (`-8.1s` de ejecución), con `9/9` portales activos (`Bike Ocasión` `179`, `Wallapop` `513`, `Mammoth` `142`, `Buhobike` `110`, `Fabregues` `96`, `Sanferbike` `72`, `Bicimarket` `55`, `Escapa` `33`, `Upway` `22`), despachando `3` alternativas distintas en Diario (`BH iLYNX TRAIL CARBON 8.6` `2.299 €`, `Orbea Rise M20` `2.599 €`, `ORBEA RISE H10 2022` `2.599 €`) y `3` distintas en `@BlackBikeBeast_bot` (`BH iLynx Trail Carbon 8.8 2023` `3.999 €`, `8.1` `3.599 €`, `8.2` `3.999 €`).

### 30. Bicispasaje, 3.er grupo PrestaShop `Accesorio` (`PowerMore`) y Trail ligeras ampliables (`02/12`)
* **Por qué**:
  1. Tras cerrar Cyber Monday y desregistrar la tarea temporal `BuscadorBiciOcasion_BlackFriday` (`01/12`, más bloqueo temprano de `Olympia EX900 Full Power 900 Wh` en `a7dfdc1`), se detectó una oportunidad real fuera de radar en una 10.ª tienda española oficial: **`Bicispasaje`** (`bicispasaje.es/es/395-montana`), donde la **`Bicicleta MMR Kaizen 30 2025`** figuraba a `2.799 €` (`400 Wh` Bosch SX sin extender) pero ofrecía stock (`qty: 3`) en combinación **`Rojo + M (De 1,70 a 1,82 m) + Con extender Powermore 250 Wh`** a **`3.266,59 €`** (PVP `7.001,16 €`, `-53.3%`, `650 Wh`, `19.0 kg`, Trail `140 mm`), junto a referencias Fazua `430 Wh` (`Focus VAM² SL`, `Focus Jam² SL`).
  2. La integración expuso 4 barreras técnicas encadenadas: (a) en `bicispasaje.es`, `Fetcher.get` devolvía `status=200` con `0 bytes` y añadir `?order=product.price.asc` sin sesión disparaba `HTTP 403`; (b) las variantes usaban etiquetas como `"M (De 1,70 a 1,82 m)"`, fallando `normalizar_codigo_talla`, y añadían un **3.er grupo PrestaShop `Accesorio`** (`group[361]`) cuyo botón `"Sin extender Powermore 250 Wh"` contaminaba `_extraer_bateria` (mientras descomponer `.product-variants` antes de leer el DOM rompía `_debe_comprobar_boton_carrito` y si PrestaShop revertía `Accesorio` tras AJAX producía falso positivo); (c) `MMR Kaizen` (`Bosch SX`) es **Trail ligera (`140 mm`)** y no entraba en la excepción previa `es_xc_ampliable_en_presupuesto` (solo XC Fazua), además de que `extender_estimado_info` podía confundir `"SRAM SX"` con `"Bosch SX"` si no exigía `"bosch"`.
* **Cómo se construyó**:
  * **Nuevo scraper (`scrapers/bicispasaje.py`, `config.py`, `main.py` — commit `e441727`)**: `BicispasajeScraper(PrestaShopBaseScraper)` con `usar_requests_primero = True` (cabecera `Accept: text/html...` y **sin** `?order=` sobre `/es/395-montana` págs. `1–5`), `TECHO_CORTE_PRECIO = 4200.0`, `RESPETAR_TALLA_URL = False`, `SITIOS[9]` (`garantia_anos=3`, `es_tienda_nueva=True`) y registro en `main.SCRAPERS`.
  * **Sonda PrestaShop de 3.er grupo `Accesorio` y protección contra snap-back (`scrapers/enriquecedor_web.py`, `config.py` — commits `4357916` y `cec86dc`)**: `normalizar_codigo_talla` limpia rangos entre paréntesis `(De ...)` y prefijos `Talla`/`Size`; `_post_prestashop_refresh` prioriza `requests.post` en `bicispasaje.es`/`escapa.com` y hace fallback si `Fetcher.post` devuelve `200` vacío; `_analizar_grupos_ps` y `_sondear_variante_extender_ps` combinan `Color × Accesorio × M`, `_opcion_ps_valida_en_variantes` / `_variante_ps_extender_confirmada` validan `<select>` e `<input>` evitando falsos positivos si PrestaShop revierte a `Sin extender` y rescatan `M` cuando solo `Con extender` tiene stock; `contenedor_sin_var` clona el nodo antes de eliminar `.product-variants` para preservar `_debe_comprobar_boton_carrito`; y `_extraer_bateria` excluye `"sin extender"` / `"sin extensor"` / `"sin batería adicional"`.
  * **Trail ligeras ampliables `Bosch SX +250 Wh` y `Fazua +210 Wh` en Beast/Sniper (`evaluator.py`, `gemini_classifier.py`, `notifier.py` — commits `04a7fbf` y `cec86dc`)**: creada `es_light_ampliable_en_presupuesto` (sobre `es_xc_ampliable_en_presupuesto`) admitiendo en pre-filtro Beast/Respaldo XC `<= 130 mm` y Trail ligeras `<= 150 mm` (`prioridad_modalidad >= 2`, `< 19.5 kg` base, `400–499 Wh`, margen `470 €` Bosch PowerMore o `450 €` Fazua vía `extender_estimado_info`, exigiendo `"bosch"` + `\bsx\b` para no confundir `"SRAM SX"`), mientras el post-enriquecimiento en Beast/Sniper conserva la barrera real `> 500 Wh` con extender confirmado y Diario en tiendas nuevas mantiene `XC <= 130 mm`. Añadido `"mmr kaizen"` a `_PATRONES_MODELO_TRAIL_ENDURO` y `_es_excepcion_ligera`.
  * **Validación TDD, verificador independiente y disparo en vivo (`02/12 13:08`, `51.8s`, 10/10 portales)**: Verificador ODD (`a7dfdc1..cec86dc`) sin bloqueantes tras resolver snap-back `Accesorio`; corrida en vivo con **10 portales** extrajo **44 bicis de `Bicispasaje`**, resolvió la **`MMR Kaizen 30 2025`** a **`650 Wh` (`+250 Wh` PowerMore) / `3.266,59 €` / `-53.3%` PVP / `19.0 kg` (`BF 9.2/10`)** y disparó alertas reales en **Sniper Daily**, **Sniper Beast** y **Black Bike Beast**.

### 31. Rotación semanal consecutiva hasta 3 ocasiones en Diario y retorno (`03/12`)
* **Por qué**:
  1. Con el mercado de ocasión prácticamente estático durante días consecutivos, el ping-pong anterior `#1 → #2 → #1` de `seleccionar_por_portal` alternaba únicamente dos combinaciones (`[mzn290yp0gzn, 25259, 464215]` vs `[x6qm5xme7qjy, 24839, 464215]`) respecto a la semana anterior — repitiendo además `464215` cada día porque Bike Ocasión solo tenía 1 estricta. En la pasada del `03/12 12:01` (`EXEC 53`), el cron volvió a enviar exactamente ese mismo trío mientras `@BlackBikeBeast_bot` ya rotaba su pool a `offset: 3`.
  2. Rotar `#1 → #2 → #3` *dentro* de cada portal habría dejado atascadas las tiendas con 1–2 unidades (`Bike Ocasión`, `Buhobike`), por lo que se optó por avanzar **globalmente entre portales sobre las siguientes en importancia / valoración de compra** durante hasta **3 ocasiones consecutivas** antes de reiniciar en el **4.º día** a los primeros puestos (`#1`).
  3. Además, como `bicis_enviadas` usa `INSERT OR REPLACE` sobrescribiendo `fecha_envio` en cada reenvío y `estado_portales` arrastra claves de portales que dejaron de tener candidatas activas (`Upway`), una detección ingenua habría fallado tras el primer envío del día o al comprobar `set(top3) == top1_ep`.
* **Cómo se construyó**:
  * **Contexto semanal append-only (`db.py`)**: `BaseDatos.obtener_contexto_semana_anterior(dias=8)` consulta principalmente `analisis_ejecuciones` en la ventana `date('now', '-8 days') .. < date('now')` (más `bicis_enviadas` previas a hoy) sin que corridas repetidas en el mismo día contaminen ni disparen falsos positivos en tests; identifica corridas normales mediante `set(top3) <= top1_ep` (tolerando portales inactivos heredados), aísla pasadas `--omitir-enviadas` (`__modo_manual__`) y pasadas rotadas (`salto > 0`), y tolera JSON malformado o con tipos incompatibles.
  * **Selector progresivo por valoración en 3 ocasiones (`main.py`)**: `seleccionar_diario_con_rotacion_semanal` delega el cálculo base en `seleccionar_por_portal` (preservando la prioridad `estrictas_no_gen → estrictas_sitio → respaldo_sitio`), usa `_filtrar_estrictas_validas` y, si los resultados coinciden con la semana anterior, persiste `estado_portales["__diario_rotacion__"]` únicamente tras confirmar el envío por Telegram:
    * **Ocasiones `1/3`, `2/3` y `3/3`**: omite las bases y ping-pong previos de la firma semanal más `vistos_ciclo`, enviando los siguientes bloques de hasta **3 bicicletas estrictas** ordenadas por importancia / valoración (`clave_orden_estrictas`).
    * **4.º día consecutivo (o agotamiento temprano del pool estricto)**: reinicia el ciclo (`salto = 0`) devolviendo los primeros puestos (`#1` de cada portal), y reanuda la rotación en los días sucesivos mientras no entre un `#1` nuevo. En `--modo-caza` no entra nunca en rotación semanal para no romper el anti-spam.
  * **Banners explícitos (`notifier.py`)**: `formatear_mensaje` y `formatear_heartbeat` añaden encabezados específicos para `rotacion_semanal_paso` (`1/3`, `2/3`, `3/3`) y `rotacion_semanal_retorno` manteniendo byte-a-byte las llamadas previas por defecto.
  * **Validación TDD, verificador independiente y disparo en vivo (`03/12 13:28–13:36`, `EXEC 54`)**: Verificador ODD (`ccd3e12..a16da7f`) confirmó resueltos los 3 hallazgos adversarios (`pingpong_ids_por_firma` sobre copia real de `bicis_enviadas.db`, prioridad `estrictas_sitio` vs `respaldo` y endurecimiento JSON); en la corrida en vivo con los **10 portales** (donde `Sanferbike` superó timeouts `curl 28` vía fallback automático a `StealthyFetcher` con `72` bicis), Diario detectó la repetición semanal y activó **`Ocasión 1/3`**, omitiendo los 5 IDs del ping-pong semanal y enviando **`Orbea Rise M20` (`2.599 €`, `6.0/10`)**, **`Orbea Rise H30` (`2.700 €`, `4.5/10`)** y **`Orbea RiseH15` (`2.950 €`, `3.0/10`)**, mientras Beast rotaba a `offset: 6`.

### 32. Bloqueo Jarifa2, Wilier Karga, failover Sanferbike, Ocasión 2/3 y Retorno #1 (`04/12`)
* **Por qué**:
  1. Cerrar los 4 TODOs planificados para `04/12`: auditar `BuscadorBiciOcasion`, eliminar las fugas tempranas de rígidas **`Focus Jarifa²`** y Full Power **`Wilier Karga Comp`** antes de consumir enriquecimiento/Gemini, comprobar en vivo `MMR Kaizen 10` / `Focus VAM² SL` / `MMR Kaizen 30` en Bicispasaje manteniendo Diario en `XC <= 130 mm` sobre tiendas nuevas, y cortar los `~450s` de espera acumulados el `03/12` en `sanferbike.com` por los reintentos encadenados de `curl_cffi` (`Fetcher.get`).
* **Cómo se construyó**:
  * **Bloqueo temprano `Focus Jarifa²` y `Wilier Karga Comp` (`scraper_base.py`, `evaluator.py`, `gemini_classifier.py` — commit `ddee7e0`)**:
    * Añadido `"jarifa"` a `_PATRONES_NO_MTBD_COMUNES` en `scraper_base.py`. Por diseño, `PrestaShopBaseScraper._extraer_de_sopa()` **conserva la tarjeta marcada con `suspension_trasera="no"`** en lugar de suprimirla al vuelo, asegurando que el conteo por página y la parada temprana por `TECHO_CORTE_PRECIO` sigan funcionando, mientras los pre-filtros la descartan antes de entrar a enriquecimiento o Gemini.
    * Añadidos `"wilier karga"` y `"karga comp"` a `_PATRONES_MODELO_FULL_POWER_PESADA` en `evaluator.py`, más ficha técnica en `CATALOGO_EMTB` de `gemini_classifier.py` (`23.5 kg`, `720 Wh`, `Shimano EP801`, `Aluminio`, `Enduro`, `160 mm`) por si alcanza evaluación directa.
  * **Failover rápido y sticky de sesión en `Sanferbike` y enriquecedor (`scraper_base.py`, `scrapers/sanferbike.py`, `scrapers/enriquecedor_web.py` — commit `ddee7e0`)**:
    * En `BaseScraper` se parametrizaron `timeout_fetcher = 15`, `retries_fetcher = 1`, `reintentos_fetcher = 2` y el estado por instancia `self._usar_stealth_en_sesion = False`: `_obtener_con_fetcher()` pasa explícitamente `retries=self.retries_fetcher` a `Fetcher.get` (eliminando el `retries=3` interno por defecto de Scrapling, pero preservando intacta la firma de `FetcherSession.get` en rama proxy), `obtener_html()` evita dormir tras el último intento fallido de `Fetcher` y conmuta toda la sesión a `StealthyFetcher` en cuanto el fallback tiene éxito.
    * `SanferbikeScraper` afina `timeout_fetcher = 12` y `reintentos_fetcher = 1` sin alterar los valores del resto de portales; en `scrapers/enriquecedor_web.py`, `_extraer_desde_ficha_sitio` aplica `timeout_ficha = 12` en `sanferbike.com` (`15` en el resto) con `retries: 1` y envuelve `Fetcher.get` en `try/except Exception` para caer a `StealthyFetcher.fetch` ante timeouts o errores HTTP.
  * **Auditoría en vivo `Bicispasaje`, verificación ODD y doble validación real (`04/12`, `EXEC 55` & cron `12:00` `EXEC 56`, commits `ddee7e0` y `5797ff4`)**:
    * Verificada la ficha viva de Bicispasaje (`44` bicis): `MMR Kaizen 30 2025` (`2.799 €` base / `3.266,59 €` con PowerMore `+250 Wh`) mantiene stock en `M` con `Accesorio`; `MMR Kaizen 10 2025` (`3.399,37 €`) no ofrece grupo `Accesorio` extender (permanece en `400 Wh`, talla `M (De1,70 m a 1,82 m)` validada en parser); `Focus VAM² SL 8.7` y `9.8` siguen únicamente en `L/XL` (`0` stock `M`). Se conserva **`XC <= 130 mm`** en Diario para tiendas nuevas al no existir autorización expresa para abrirlo a Trail `<= 150 mm`.
    * Verificador independiente ODD (`f5b9ff2..ddee7e0`) dio `MET` en `S1`–`S4` con `0` bloqueantes, incorporando además sus sondas de borde en `test_regresion_odd_04dic_edge_cases_jarifa_karga_y_stealth()` (`5797ff4`). En la corrida manual previa (`EXEC 55`, `11:29–11:30 CET`, `59.2s`) Diario envió **`Ocasión 2/3`** agotando las `10/10` aptas del ciclo y bajando pre-filtradas de `56` a **`50`** (`0` fugas de `Jarifa²`/`Karga`). A las **`12:00:01`**, el cron automático **`BuscadorBiciOcasion` (`EXEC 56`, `48.4s`)** recuperó `72` bicis de `Sanferbike` en `~6.5s` sin timeouts, mantuvo Beast sin reenvío redundante (`offset: 1`) y activó automáticamente **`retorno semanal #1`** (`salto = 0`) devolviendo los `#1`.

### 33. Auditoría 05-06/12, sesión proxy, normalización y unificación no-MTB (`06/12`)
* **Por qué**:
  1. Auditar la evolución automática del cron diario entre el `05/12` (`EXEC 57`) y el `06/12` (`EXEC 58`), verificar el estado vivo de `MMR Kaizen 30`, `Focus VAM² SL` y la **Zona de Vigilancia**, y resolver la deuda técnica heredada documentada en la auditoría ODD de `f5b9ff2`.
* **Cómo se construyó**:
  * **Auditoría automática de crons (`05/12` `EXEC 57` y `06/12` `EXEC 58`)**:
    * **`05/12 12:01` (`EXEC 57`):** entró **`rk9bm3` (`Orbea Rise H30`, Upway, `2.049 €`, `7.0/10`)** modificando el `top3` (`["24839", "rk9bm3", "wallapop-mzn290yp0gzn"]`), por lo que Diario permaneció en `salto = 0` (`env: ["rk9bm3", "wallapop-x6qm5xme7qjy", "25259"]`) y Beast rotó a `offset: 4`.
    * **`06/12 12:06:16` (`EXEC 58`, `61.4s`):** cron completo `10/10` portales OK (`Sanferbike` `72` bicis, `50` pre-filtradas con `0` fugas `Jarifa²`/`Karga`, `10` aptas en Diario); al salir `rk9bm3` y `464215`, Diario coincidió con la semana anterior y arrancó limpiamente **`Ocasión 1/3` (`salto = 1`)** enviando `BH iLYNX TRAIL CARBON 8.6` (`2.299 €`, `7.5/10`), `Orbea Rise M20` (`2.599 €`, `6.0/10`) y `Orbea Rise H30 Talla M con Extender` (`2.600 €`, `4.5/10`), mientras Beast rotaba a `offset: 7`.
  * **Ciclo `FetcherSession` con `PROXY_LIST` y locks (`scraper_base.py` — commit `026d92b`)**:
    * `_crear_sesion_con_proxy()` configura `FetcherSession(impersonate="chrome120", timeout=self.timeout_fetcher, retries=self.retries_fetcher, proxy_rotator=self._proxy_rotator)`, e `_obtener_con_fetcher()` entra mediante `with self._session_proxy as sesion:` protegido por `self._proxy_session_lock` (`threading.Lock`) para soportar uso secuencial y concurrente sin `AttributeError` ni `RuntimeError`, preservando compatibilidad con mocks que exponen `.get`.
  * **Normalización compartida y aislamiento inter-portal (`scraper_base.py`, `evaluator.py`, `scrapers/buhobike.py`, `scrapers/mammoth.py` — commit `026d92b`)**:
    * Extraído `normalizar_texto_busqueda()` (minúsculas, `²->2`, eliminación de diacríticos combinantes NFKD y colapso `\s+ -> " "`) compartido por `es_modelo_no_mtb_doble()` y `evaluator.es_full_power_o_pesada()`, corrigiendo tanto falsos negativos por tildes/espacios dobles (`Focus  Járifa²`, `Wilier   Karga`) como falsos positivos en excepciones ligeras (`Focus  JAM²   SL`, `Amflow   PL`).
    * `BuhobikeScraper` y `MammothScraper` delegan los patrones compartidos en `es_modelo_no_mtb_doble()`, manteniendo aislados sus tokens específicos (`montaa-rgidas`, `garantia-1-ao`, `garantia 1 ano` en Buhobike; `marlin`, `urrun`, `tempt`, `lurra`, `tero `, `fathom`, `alma` en Mammoth) para evitar falsos positivos en Wallapop (ej. `"alma"`).
  * **Tests independientes de `.env` y verificación ODD (`test_buscador.py`)**: añadidas inyecciones mock de tokens Telegram en `test_radar_mercado_metricas_enriquecidas_y_heartbeat`, `test_black_friday_siempre_top3_omitiendo_ya_mostradas` y `test_regresion_nuevas_tiendas_bordes_y_ttl`, más `test_higiene_odd_06dic_proxy_session_normalizacion_y_sin_env()` y `test_regresion_verifier_odd_06dic_sesion_proxy_bordes_y_aislamiento()`, verificando ODD (`368a76e..026d92b`) con `MET` en `S1`–`S4` (`0` bloqueantes) y salida `GREEN` en copia limpia `git archive` sin `.env`.

### 34. Desinstalación de automatización en Windows y cierre operativo (`09/12`)
* **Por qué**:
  1. Tras encontrar y adquirir la bicicleta buscada, el usuario solicitó detener y desinstalar de Windows todos los buscadores automáticos activos antes del disparo diario de las `12:00` (`09/12/2026`), sin dejar tareas programadas, procesos residentes ni navegadores headless instalados en el sistema.
  2. Se planteó un único dilema irreversible: eliminar únicamente la automatización y el entorno de scraping en Windows conservando el repositorio, frente a borrar también la carpeta local del proyecto y el intérprete `Python 3.15.2`. Dado que el árbol local conservaba **3 commits sin subir a `origin/main`** (`026d92b`, `0398c0f`, `1d316f3`), actualización pendiente de `docs/radar_mercado.md` (`07/12`), credenciales en `.env` y las bases SQLite históricas, se acordó la **desinstalación limpia del runtime Windows manteniendo intacto el repositorio**.
* **Auditoría del tramo final (`07/12` – `09/12`) y cómo se construyó la retirada**:
  * **Cierre de `EXEC 59` (`07/12 12:01:09`, `64.7s`, `10/10` portales)**: el último cron diario exitoso extrajo **`1.282` anuncios** (`Wallapop` `515`, `Bike Ocasión` `179`, `Mammoth` `151`, `Buhobike` `111`, `Fabregues` `96`, `Sanferbike` `72`, `Bicimarket` `57`, `Bicispasaje` `44`, `Escapa` `35`, `Upway` `22`), analizó **`49` candidatas pre-filtradas** (`14` extra de respaldo) sobre **`10` aptas** en Diario y avanzó limpiamente a **`Ocasión 2/3` (`salto = 2`)** enviando `Orbea Rise H30` (`4.5/10`), `Orbea RiseH15` (`3.0/10`) y `E-biker BH carbono` (`5.0/10`), además de rotar Beast (`offset: 2`) y actualizar [docs/radar_mercado.md](docs/radar_mercado.md) (`19` unidades activas, `8.9 días` de permanencia media, `Orbea RiseH15` con `14 días`).
  * **Interrupción del `08/12 17:47:27` y lock huérfano**: una corrida iniciada el `08/12` terminó de forma abrupta tras extraer `Bike Ocasión` pág. 2 (`LastTaskResult: 3221225786` / `0xC000013A`), dejando escrito `cache/buscador.lock` (`PID 22084`).
  * **Auditoría integral del equipo (`09/12 11:10`)**: se inspeccionaron todas las tareas de Windows Task Scheduler, carpetas `Startup`, claves de registro `Run`/`RunOnce`/`StartupApproved`, servicios `Win32_Service`, procesos activos `Win32_Process`, WSL (`docker-desktop` detenido) y proyectos hermanos del workspace (`SearchJob`, `LearnHarness`, etc.). Se confirmó que **solo `\BuscadorBiciOcasion` estaba activo** (`WakeToRun: True`, `StartWhenAvailable: True`, próxima ejecución `09/12/2026 12:00:00`), mientras `BuscadorBiciOcasion_BlackFriday` ya había sido desregistrada el `01/12` y los proyectos hermanos solo importan librería estándar (`stdlib`) sin automatismos en Windows.
  * **Desinstalación limpia en 4 pasos (`09/12 11:18`, ver comandos en [CRON.md](CRON.md))**:
    1. Desregistro de `\BuscadorBiciOcasion` con `Unregister-ScheduledTask`.
    2. Eliminación del lock huérfano `cache/buscador.lock` tras confirmar `0` procesos Python activos.
    3. Ejecución de `python -m playwright uninstall --all` y borrado de `C:\Users\alvar\AppData\Local\ms-playwright` (**`718,0 MB`** liberados: `chromium-1248`, `chromium_headless_shell-1248`, `ffmpeg-1013`, `winldd-1007`).
    4. Desinstalación mediante `pip uninstall -y` de los **`27` paquetes de scraping/automatización** en `C:\Users\alvar\AppData\Local\Python\pythoncore-3.15-64\python.exe`, dejando únicamente `pip 26.2.2` sin tocar `Python315` ni los archivos del proyecto.
  * **Verificación posterior**: `0` tareas programadas coincidentes en Task Scheduler, `ms-playwright` y `cache/buscador.lock` inexistentes, `0` procesos Python/Chromium corriendo, `pip list` reducido a `pip 26.2.2` y repositorio preservado íntegramente. Como efecto esperado al retirar los paquetes globales, ejecutar `python test_buscador.py` ahora falla con `ModuleNotFoundError: No module named 'requests'` hasta reinstalar dependencias en un entorno virtual aislado (`.venv`).

### 35. Auditoría de archivo, verificación post-12:00 y bloqueo de borrado irreversible (`10/12`)
* **Por qué**:
  1. Confirmar de forma empírica, pasada la franja diaria de las `12:00`, que la retirada de `\BuscadorBiciOcasion` y del runtime en Windows impidió cualquier nueva ejecución automática el `09/12` y el `10/12`.
  2. Inventariar los elementos pendientes para el archivo definitivo (`TODOs` del `10/12`: ramas locales fusionadas, artefactos en disco, caché de `pip`, doble instalación de `Python 3.15.2` y credenciales externas) antes de ejecutar acciones destructivas irreversibles.
* **Auditoría técnica y protocolo aplicado (`10/12 11:21–12:44`)**:
  * **Verificación post-12:00 en Windows (`10/12 12:44`)**: `0` tareas programadas coincidentes en Task Scheduler, `0` procesos `python`/`chromium`/`playwright` activos, `ms-playwright` y `cache/buscador.lock` inexistentes, y [logs/buscador.log](logs/buscador.log) congelado en `08/12/2026 17:47:28` (`5.473.204 B`), confirmando cero disparos automáticos tras la desinstalación.
  * **Auditoría de ramas Git (`git log main..<rama>`)**: comprobado que `feat/bicispasaje-powermore-trail` (`f5b9ff2`) y `feat/modo-caza-black-friday` (`5d8b4bf`) tienen `0` commits sin integrar respecto a `main` (`af436fe`), por lo que pueden eliminarse de forma segura con `git branch -d`.
  * **Inventario exacto de residuos y runtimes en disco**:
    * En el proyecto local: `.env` (`277 B`), `bicis_enviadas.db` (`98.304 B`), `buscador.db` (`0 B`), `logs/buscador.log` (`5.473.204 B`), `cache/fichas_detalle.json` (`110.429 B`) y `cache/valoraciones_ia.json` (`1.270.488 B`).
    * En Windows: `C:\Users\alvar\AppData\Local\pip` (`89,1 MB` de caché de ruedas), `C:\Users\alvar\AppData\Local\Python` (`175,1 MB` — `pythoncore-3.15-64` con solo `pip 26.2.2`) y `C:\Users\alvar\AppData\Local\Programs\Python` (`176,3 MB` — `Python 3.15.2 (64-bit)` limpio).
  * **Separación de revocación externa sin exponer secretos (`.env.example`)**: sin leer ni exponer los valores reales de `.env`, se identificaron las credenciales a revocar manualmente en sus plataformas origen: `TELEGRAM_BOT_TOKEN` y `TELEGRAM_BOT_TOKEN_BLACK_FRIDAY` (`@BlackBikeBeast_bot`, vía `@BotFather`) más `GEMINI_API_KEY` (Google AI Studio).
  * **Bloqueo seguro ante decisión irreversible abierta**: al existir dos opciones excluyentes de archivo y limpieza total (`Opción 1`: conservar carpeta local limpia sin borrar repo ni Python vs `Opción 2`: respaldo en GitHub y borrado completo de `Buscador BiciOcasion` + `pythoncore-3.15-64` del disco), se preservó el disco intacto hasta recibir la confirmación literal (`1` o `2`).

### 36. Archivo definitivo, limpieza de ramas y borrado completo del entorno local (`11/12`)
* **Por qué**:
  1. Tras confirmar la ejecución íntegra de los TODOs y el borrado completo en el equipo (*"haz los todo y borrea bien todo"*), se procedió al cierre definitivo del proyecto (Opción 2): respaldar primero el estado final en `origin/main` y eliminar después todo rastro local y de runtime del buscador en Windows.
* **Secuencia ejecutada (`11/12 11:24`)**:
  1. **Limpieza de ramas locales fusionadas**: eliminadas `feat/bicispasaje-powermore-trail` (`f5b9ff2`) y `feat/modo-caza-black-friday` (`5d8b4bf`) mediante `git branch -d` tras comprobar `0` commits sin integrar respecto a `main` (`origin` solo contenía `origin/main`).
  2. **Archivo documental y respaldo en `origin/main`**: actualizado `README.md` con el estado `ARCHIVADO (11/12/2026)`, commiteado y pusheado a `origin/main` antes de borrar la copia de trabajo local.
  3. **Desinstalación de `pythoncore-3.15-64` y purga de caché `pip`**: desinstalado `Python 3.15.2 (pythoncore-3.15-64)` mediante `pymanager.exe uninstall --yes --by-id "pythoncore-3.15-64"` (`175,1 MB`, conservando `Python 3.15.2 (64-bit)` limpio en `Programs\Python\Python315` para otros proyectos), eliminado el instalador cacheado residual `C:\Users\alvar\AppData\Local\Python\_cache\pythoncore-3.15-64-3.15.2.zip` (`37.272.560 B`) tras auto-actualizarse `pymanager` a `26.5` y verificarse `0` runtimes gestionados con `pymanager list`, y eliminada la caché de ruedas `C:\Users\alvar\AppData\Local\pip` (`89,1 MB`).
  4. **Borrado completo de la carpeta local del proyecto**: eliminado el `100%` del contenido interno de `G:\Proyectos OpenCode\Buscador BiciOcasion` (`.env`, `bicis_enviadas.db`, `buscador.db`, `logs/buscador.log`, `cache/`, `.atl/`, `.engram/`, código, documentación y `.git`, quedando `0` elementos dentro) tras el push final a GitHub; el directorio raíz vacío permanece bloqueado por el `cwd` de la terminal activa hasta cerrar la sesión (`rmdir`).
  5. **Sincronización posterior desde clon temporal (`11/12 16:14`)**: al documentar estas incidencias reales de borrado con la copia local ya eliminada, se editó `README.md` mediante un clon efímero en `%TEMP%` y se eliminó inmediatamente tras hacer push a `origin/main` para mantener limpio el equipo.
  6. **Acción manual exclusiva del propietario**: la revocación externa de `TELEGRAM_BOT_TOKEN`, `TELEGRAM_BOT_TOKEN_BLACK_FRIDAY` (`@BlackBikeBeast_bot` en `@BotFather`) y `GEMINI_API_KEY` (Google AI Studio) queda únicamente en manos del usuario por requerir acceso a sus cuentas.

---

## Proceso de desarrollo y dificultades encontradas

### Dificultades encontradas y soluciones de ingeniería

| Dificultad | Sitio afectado | Causa técnica | Solución arquitectónica / Estado |
|------------|---------------|---------------|----------------------------------|
| **Odómetro fotografiado vs texto de mantenimiento ("700 km")** | Buhobike | Buhobike no escribe el odómetro en el texto ni en el SKU en ciertas unidades usadas; solo sube una foto del display (ej. 4.237 km). Un regex simple `\d+ km` capturaba el texto de garantía: *"hacerle unos 700 km sin engrasar la cadena con cera al agua"*, asignando falsamente 700 km (10/10). | **Doble capa**: 1) Filtro de contexto negativo en `_extraer_km` que descarta menciones de cadena, cera, engrase, garantía y autonomía. 2) Fallback con Gemini Flash Vision (`_extraer_km_de_imagenes`) que analiza las fotos del display y extrae el odómetro exacto (`4237 km` -> nota 5.5/10). Si no hay dato confirmado, aplica -2.0 pts preventivos. |
| **Bicis castigadas superando a bicis sanas por modalidad** | Todos / Orquestador | `clave_orden_estrictas` ordenaba por `(sin_linea_roja, prioridad_modalidad, nota)`. Una XC con 5.000 km y nota 3.5/10 quedaba #1 sobre bicis Trail/Light sanas de < 2.000 km (7.5/10). | **Escalón de salud mecánica**: se agregó `salud_mecanica = 1 if (nota >= 6.0 and km <= 4000) else 0` como criterio #1 de ordenación, preservando la prioridad XC estrictamente dentro de cada escalón de salud. |
| **Descarte prematuro de bicis ligeras con batería interna < 500 Wh** | Todos (Orbea Rise, BH iLynx, Levo SL) | e-MTBs superligeras con batería interna de 360 Wh o 480 Wh que incluían el Range Extender oficial eran descartadas por filtro S4 (<= 500 Wh) antes del enriquecimiento, o se confundía la mera compatibilidad comercial ("compatible con extender opcional") con la inclusión real. | **Extractor robusto de Range Extender**: 1) Distingue inclusión real (`+`, `incluye`, `con`, `regalo`) de exclusión comercial (`compatible con`, `opcional`, `no incluido`, `por separado`). 2) Suma la capacidad externa al total (`bateria_wh`) para rescatar oportunidades ligeras de 18 kg y > 600 Wh. 3) Bonifica +0.5 pts en relación calidad-precio y lo refleja en Telegram. |
| **Capacidad efectiva degradada vs capacidad nominal en Upway** | Upway | Upway publica frases como *"conserva el 89 % de su capacidad original de 750 Wh, es decir, 670 Wh"*. Si el extractor tomaba los Wh efectivos degradados en una batería de 540 Wh al 90% (~486 Wh), la bici caía falsamente en el filtro S4 (`<= 500 Wh`). | **Separación Nominal vs SoH**: `_extraer_bateria` prioriza `"capacidad original de XXX Wh"` para conservar la capacidad nominal en `bateria_wh`, mientras `_extraer_salud_bateria` guarda el `% SoH` y los ciclos de carga para evaluarlos en el Perito Mecánico Senior (`>=92%: +0.5`, `80-84%: -1.0`, `<80%: -2.5`). |
| **Bicicletas "Reservadas" o "Agotadas" infiltradas en el Top 3** | Bike Ocasión / Buhobike / Upway / Mammoth | Las tiendas mantienen publicadas las fichas de unidades reservadas o recién vendidas por posicionamiento SEO. | **Filtro S0 en doble barrera**: `BaseScraper.es_tarjeta_no_disponible` descarta tarjetas con badges/clases de reserva o sin stock en los 4 scrapers, y `_extraer_disponibilidad_ficha` valida botones y etiquetas de ficha sin caer en falsos positivos (*"¿Quieres reservarla?"*). |
| **Motor separado en etiquetas `Marca` y `Modelo` + Fechas de entrega como año** | Upway / Mammoth | Upway estructura el motor como `Marca: Shimano Modelo: EP800` (no adyacente), y Mammoth incluye `"Entrega estimada 12 nov. 2026"` que se interpretaba como año del modelo `2026`. | **Regex estructurados con contexto**: `_extraer_motor` soporta `Marca: X ... Modelo: Y` en Upway, y `_extraer_ano` prioriza etiquetas explícitas e ignora contextos de entrega/envío/garantía. |
| **Confusión de motores en gama BH (BH 2EXMAG vs Shimano EP801)** | Bike Ocasión / Buhobike | Los anuncios de `BH iLynx Race/Trail` e `iLynx+` a veces omiten el modelo exacto del motor. Ambos comparten chasis similar pero la serie `iLynx+` monta **Shimano EP801** (diagnóstico abierto, pero con batería/centralita BH) mientras que la serie `iLynx Race/Trail` monta el motor propietario **BH 2EXMAG**. | **Desambiguación en catálogo técnico (`gemini_classifier.py`)**: Se separaron las firmas de catálogo de `bh ilynx+` (Shimano EP801) y `bh ilynx race/trail` (BH 2EXMAG), manteniendo la penalización de -1.0 pt en BH por ecosistema de batería cerrado que impide extraer informe PDF oficial de salud de celdas. |
| **Archivo `logs/buscador.log` vacío (0 bytes)** | Orquestador / `scraper_base.py` | `scraper_base.py` ejecutaba `logging.basicConfig()` al importarse antes de `main.py`, haciendo que Python ignorara silenciosamente el `FileHandler` configurado posteriormente en `main.py`. | Se eliminó `logging.basicConfig()` de `scraper_base.py` y se añadió `force=True` en `main.py`. |
| **URL de categoría 404** | Bike Ocasión | La URL original (`bicicletas-electronicas/doble-suspension/`) devolvía 404. Se inspeccionó el menú y se encontró la URL correcta: `bicicletas-electricas-de-montana-doble-suspension-2020`. | Selectores y URLs actualizados tras inspección en vivo. |
| **Protección anti-baneo (503)** | Buhobike | `Fetcher` HTTP devuelve 503 por desafío JS de Cloudflare. | `StealthyFetcher` con `solve_cloudflare=True` y `usar_stealth_directo=True`. |
| **Incompatibilidad TextHandler vs BeautifulSoup** | Bike Ocasión | `page.html_content` de Scrapling es un `TextHandler` (subclase de `str`). | Se normaliza con `str(html)` en `scraper_base.py`. |
| **Pérdida de corrida por suspensión del PC** | Task Scheduler | A las 12:00 el PC estaba suspendido y Task Scheduler marcó `NumberOfMissedRuns: 1`. | Configurado `WakeToRun: True`, `StartWhenAvailable: True` y ejecución en batería en la tarea `BuscadorBiciOcasion` mediante PowerShell. |
| **Bloqueo de archivo SQLite en Windows (`WinError 32`)** | Base de datos / Tests | En Windows, abrir conexiones SQLite mediante `with sqlite3.connect(...)` sin invocar `.close()` mantiene abierto el descriptor del archivo temporal hasta que el recolector de basura lo destruye, causando `PermissionError: [WinError 32]` en los tests. | Se encapsuló la limpieza de bases de datos temporales en bloques `try...except PermissionError` para garantizar tests atómicos y confiables. |
| **Ambigüedad entre milímetros de suspensión vs ruedas, bielas o discos** | Enriquecedor / Evaluador | Regex ingenuos sobre `\d+ mm` capturaban diámetros de rueda (`29" / 622 mm`), discos de freno (`180 mm`, `203 mm`) o longitud de biela (`170 mm`, `175 mm`), contaminando el recorrido. | `_extraer_recorrido` restringe la búsqueda a prefijos explícitos (`recorrido`, `travel`, `horquilla`, `suspensión`, `amortiguador`) o marcas reconocidas (`Fox 34`, `RockShox SID/Pike`, `Marzocchi`), validando el rango estricto entre 100 y 180 mm. |
| **Trazabilidad de catálogo sin penalizar latencia de scraping** | Orquestador / Base de datos | Si para registrar el historial de precios tuviéramos que entrar a las 320 fichas de detalle, la búsqueda tardaría >12 minutos por corrida. | `registrar_en_catalogo` se nutre directamente del flujo de pre-filtrado en memoria de los 4 scrapers paralelos, manteniendo la corrida completa en ~51 segundos. |
| **Scrapling 0.5 ProxyRotator sin método `.add()` e inicialización posicional** | BaseScraper / Enriquecedor | En Scrapling 0.5 `ProxyRotator()` no admite constructor vacío ni tiene método `.add()`; exige `proxies: List[str]` en `__init__`. Además `FetcherSession` guarda `_proxy_rotator` como atributo privado y no público. | Se diseñó la factoría `crear_proxy_rotator(proxies, rotacion)` con sanitización de comillas/líneas en `config.py`, inyectando el rotador directamente en los argumentos de `FetcherSession`, `StealthyFetcher.fetch` y `Fetcher.get`. |
| **Tracking accidental de archivo dinámico `logs/buscador.log` en Git** | Repositorio / Git | Aunque `logs/` figuraba en `.gitignore`, `logs/buscador.log` había sido indexado en commits anteriores, ensuciando los diffs y el árbol de trabajo en cada corrida. | Se desindexó mediante `git rm --cached logs/buscador.log` manteniendo el archivo local y limpiando los commits de producción. |
| **Timeout de inferencia individual en odómetros por imagen** | Enriquecedor / Visión IA | `gemini-flash-latest` con thinking tardaba >15s por foto en llamadas secuenciales, disparando timeouts en galerías de 6 fotos. | Agrupación de la galería completa en un único lote multimodal hacia `gemini-3.5-flash-lite`, resolviendo toda la galería en 3–5 segundos. |
| **Peso con embalaje (22 kg) enmascarando peso real en Buhobike** | Buhobike / Enriquecedor | Buhobike mezcla el peso de envío (`22,000 Kg`) con el peso de báscula (`19,57 Kg`), provocando descarte por filtro S3 (> 21 kg). | Parseo estructurado previo de `table.caracteristicas-tecnicas-2-tablas` y `#product-details`, extrayendo peso neto de báscula antes de limpiar el DOM. |
| **Extracción de PVP original nuevo vs precio de ocasión** | Upway / Bike Ocasión / Mammoth / Buhobike | Las tiendas muestran en la misma tarjeta o ficha el precio actual y el PVP original de fábrica tachado (ej. *"2.499 € 6.000 € nuevo"* en Upway, `<del>` o `.price-before-discount`). Un regex simple capturaba el primer valor o confundía el descuento con el precio real de venta. | Implementado extractor específico `_parsear_pvp_original` que compara los montos adyacentes mayores al precio ofertado, persistiendo `pvp_original` en SQLite para calcular el descuento real vs nuevo (~57% en Upway). |
| **Extenders opcionales vs batería principal en Mammoth (`EnergyPak 625` + extender compatible)** | Mammoth / Enriquecedor | Fichas técnicas en Mammoth declaran cadenas compuestas como *"Batería: EnergyPak Smart 625EnergyPak Plus 250Wh range extender compatible"*. Un extractor ingenuo tomaba los 250 Wh o sumaba una batería opcional no incluida. | Aislamiento de capacidades comerciales de catálogo sin 'Wh' explícito (`EnergyPak 625`, `PowerTube 750`, etc.) y filtrado estricto que descarta menciones adyacentes de compatibilidad comercial (`compatible`, `opcional`). |
| **Telemetría de bicis nuevas (km=0) y baterías sustituidas** | Mammoth / Upway / Enriquecedor | Unidades nuevas de liquidación (km=0 con 3 años de garantía) o de ocasión con batería a estrenar ("Batería: Reemplazada") no publican informe de degradación en texto, arriesgando quedar sin telemetría o penalizadas. | Detección contextual de batería sustituida/a estrenar fijando `SoH: 100%` y `0 ciclos`, y normalización automática para bicis con `km=0` y `garantia_anos >= 2`, otorgando la bonificación de +0.5 pts en el Perito Mecánico Senior. |
| **Heartbeat operativo diario sin saturar alertas en Telegram** | Notificador / Orquestador | En días donde ninguna e-MTB supera el corte de oportunidad (nota >= 8.0), el usuario no tenía certeza de si el cron de las 12:00 corrió con éxito, se suspendió o fue bloqueado por Cloudflare. | Implementado `enviar_heartbeat` (`formatear_heartbeat`) que reporta duración, conteo por tienda, candidatas aptas analizadas, tamaño del radar activo y unidades en vigilancia diaria con flag `TELEGRAM_HEARTBEAT`. |
| **Migración no destructiva de base de datos SQLite en producción** | Base de datos (`db.py`) | Añadir `pvp_original` a la tabla `historial_catalogo` en entornos con bases de datos preexistentes causaba `OperationalError` al no existir la columna. | Migración preventiva idempotente con `ALTER TABLE historial_catalogo ADD COLUMN pvp_original REAL` encapsulada en `try...except` durante la inicialización de la conexión. |
| **Falsos positivos de "Mega Chollo" en bicis desgastadas (nota < 9.0)** | Notificador / Orquestador | Un descuento >50% vs PVP original en una bicicleta con alto kilometraje o batería mermada (ej. nota 3.5 o 5.5/10) activaba la cabecera `💥 ¡MEGA CHOLLO!`, generando falso FOMO cuando en realidad se trataba de un precio de liquidación acorde a su desgaste. | Se aplicó una regla bicondicional estricta: `descuento_pvp >= 50%` Y `nota >= 9.0`. Si la nota es inferior a 9.0, se degrada a oferta normal mostrando el PVP original a título informativo sin cabecera alarmista. |
| **Fatiga de alertas y ruido sonoro diario en Telegram** | Notificador / UX de usuario | Si el bot activa timbre y vibración en el móvil todos los días a las 12:00 para ofertas rutinarias o heartbeats de diagnóstico, el usuario silencia el canal y se desensibiliza, ignorando alertas críticas. | Segmentación acústica nativa en Telegram Bot API: `disable_notification=True` para ofertas estándar y Heartbeat diario, reservando el timbre sonoro y vibración exclusivamente para verdaderos Mega Chollos (`nota >= 9.0` y `dto >= 50%`). |
| **Repetición estéril del Top 3 en análisis consecutivos** | Orquestador / Base de datos / Notificador | Al ejecutar búsquedas consecutivas o en períodos sin cambios de catálogo, notificar el mismo Top 3 no aporta valor, mientras que silenciarlo oculta alternativas viables. Además `_recolectar_oportunidades()` truncaba el pool a 3 unidades impidiendo acceder a puestos inferiores. | Refactorizado `_recolectar_oportunidades()` para preservar todo el catálogo apto; persistencia de la huella en tabla `analisis_ejecuciones` y rotación automática con offset cíclico (#4-#6) con cabecera de aviso contextual en Telegram (`🔄 Top 3 sin cambios respecto al análisis anterior`). |
| **Paginación híbrida de Wallapop (`items=[]` con `next_page=True`) y parámetros de categoría** | Wallapop (`scrapers/wallapop.py`) | Consultar `/api/v3/search` sin keywords con `category_ids=17000` devolvía coches (`category_id=100`); además el motor de blending de Wallapop devuelve páginas intermedias vacías (`items=[]` en la pág. 3) manteniendo `meta.next_page`, lo que cortaba la extracción en solo 5 ítems. | Migrado a `source="quick_filters"` + `category_id="17000"` + `subcategory_ids="10215"` (Bicicletas eléctricas), paginando hasta agotar `next_page` (24 páginas / 592 anuncios en vivo) con guarda Haversine `<= 50 km` contra anuncios `bump: country`. |
| **HTML SPA sin hidratar y falsos negativos en NLP libre de Wallapop** | Wallapop / `enriquecedor_web.py` | La ficha web `es.wallapop.com/item/...` es Next.js SPA (`imgs=0` en Scrapling estático); además anuncios reales incluían `"t.M"`, `"Talla S3"`, `"M/L"`, `"540w"`, `"3000km ... cadena a estrenar"` (bloqueado por ventana `-65/+65` de `'cadena'`) o `"batería interna 320Wh + extender 160w incluido"` (capturando `320` en lugar de `160`). | En Wallapop `enriquecer_bici` lee directamente `bici.imagenes` mediante Gemini Vision sin scrapear el SPA HTML; `_extraer_talla` soporta `t.M`, `S1-S6` y compuestas (`M/L -> ML`); `_extraer_range_extender` ignora capacidades precedidas por `interna/principal`; `_extraer_km` refina la lista de bloqueo de mantenimiento de cadena. |
| **Clones de tiendas en Wallapop y falsos positivos de aluminio / doble suspensión** | `db.py` / `main.py` / `wallapop.py` / `gemini_classifier.py` | Tiendas oficiales (ej. Buhobike) republicaban las mismas bicicletas al mismo precio en Wallapop (`ORBEA RISE H10`, `MONDRAKER DUSK R`, `BH ILYNX RACE`). Además `Ghost E-ASX 160 Advanced AL` se clasificaba como Carbono (`18.6 kg`), `'al 98%'` disparaba aluminio y subcadenas en Wallapop (`trail`/`llevo`/`volumen`/`riser`) daban falsos positivos de doble suspensión. | `deduplicar_inter_portal` y `fue_enviada_equivalente` omiten clones Wallapop dentro de `±25 €` (tras pre-filtrar talla `M`), conservando versiones numéricas (`8.4` vs `8.6`). `_MODELOS_DOBLE_RE` usa `\b` + `²->2`, `AL` solo matchea mayúsculas con lookahead y `orbea rise m` ambiguo fue acotado. |
| **Latencia ~580s en DuckDuckGo, caché parcial y cacheo de errores HTTP** | `scrapers/enriquecedor_web.py` | Consultar DuckDuckGo antes del catálogo local y sin caché previa bloqueaba ~440–580s; además extraer solo campos `None` envenenaba la caché para bicis posteriores y los fallos HTTP/timeouts (`""`) quedaban cacheados 7 días. | Reordenado `completar_con_catalogo` antes de DuckDuckGo, añadido filtro de especificidad (NFD), lock por clave (`_obtener_lock_ddg`), extracción incondicional (`ddg_v2:`) de los 3 campos críticos y exclusión de respuestas vacías/anti-bot (`anomaly-modal`), bajando la corrida total a **115.3s** (y **31.9s** en pasadas cacheadas). |
| **Cupos globales saturados por Wallapop ocultando tiendas profesionales** | `main.py` / `db.py` / `notifier.py` | Priorizar globalmente `estrictas_nuevas` sobre `estrictas_conocidas` y recortar a `[:3]` hacía que 3 anuncios nuevos de Wallapop (`6.5/10`) expulsaran bicis mejores ya vistas de Upway (`8.0/10`) o Bike Ocasión. | `seleccionar_por_portal` entrega **1 mejor opción de cada página** con stock apto sin degradar bicis ya conocidas frente a inferiores, con rotación diaria por portal `#1 -> #2 -> #1` persistida en `estado_portales` solo si el envío Telegram acierta. |
| **Falsos positivos de genéricas/contradicciones y pesos irreales en Full Power** | `gemini_classifier.py` / `models.py` / `wallapop.py` | Anuncios vagos (`"BICI MONTAÑA ELECTRICA DOBLE CARBONO NUEVA"`), contradicciones `"NUEVA"` + km elevados, y baterías `>= 625 Wh` con peso optimista `< 21 kg` inflaban notas hasta `8.5/10`. | Nuevo **Perito Escéptico v2** (`perito_v5`): 5 Líneas Rojas (genérica `<= 4.5`, Talla `0.0`, `<500Wh 4.0`, `>21kg 4.0`, `>6000km 4.5`), física Full Power `>= 22.5 kg` post-Gemini, corrección `BH iLynx+`/`Orbea Rise`/Bosch, eje Garantía (`tiene_factura` en Wallapop) y aritmética sin bonos positivos. |

| **Segundo bot bloqueado (`403`) hasta `/start` + Markdown v1 roto con `_`** | `notifier.py` / `.env` / Telegram | Telegram prohíbe a un bot nuevo (`@BlackBikeBeast_bot`) iniciar chat privado (`getUpdates = 0`) hasta que el usuario pulsa `/start`; además escribir `Black_Bike_Beast` dentro de `parse_mode='Markdown'` interpretaría `_Bike_` como cursiva. | Validación `getMe`/`getUpdates`, variables separadas (`TELEGRAM_BOT_TOKEN_BLACK_FRIDAY` y `TELEGRAM_CHAT_ID_BLACK_FRIDAY` con fallback a `TELEGRAM_CHAT_ID`), texto libre de guiones bajos (`Black Bike Beast`) y `enviar_heartbeat_black_friday` dedicado para confirmar pulso vivo. |
| **PVP tachado invisible en Mammoth (`0/66` vs `28/66`) y orden DOM** | `scrapers/mammoth.py` | El selector antiguo (`.card-price-old / del`) ignoraba `<span class="price is__old">` dentro de `.card-product-price`, dejando `pvp_original=None`; además un selector unión sin `:not(.is__old)` en `precio_el` corría riesgo de coger el precio viejo según el orden del DOM y dejar `0.0` al fallar el parseo. | Añadido `.is__old, .price.is__old` con limpieza de `<= precio` / `0.0` a `None` (desbloqueando `28/66` bicis con PVP real en vivo) y selección secuencial en `precio_el` excluyendo `:not(.is__old)`. |
| **Contaminación dedup `>3.300 €` y bypass de peso estimado / `suspension_trasera=None`** | `main.py` / `evaluator.py` / `gemini_classifier.py` | Unir `pre_aptas` y extras `>3.300 €` antes de `deduplicar_inter_portal` dejaba que una bici oficial no apta en flujo diario ocultara una Wallapop elegible; además `enriquecer_y_valorar_bici` rellenaba `peso_kg` con heurística/IA sin marca de origen y `suspension_trasera=None` pasaba `_pasa_requisitos_base_mecanicos`. | Deduplicación separada (`pre_aptas_dedup` vs `bf_extra_dedup`), marca `_peso_estimado = True` si no hubo dato empírico (ficha, catálogo o DuckDuckGo) rechazada en `evaluar_oportunidad_black_friday`, y exigencia explícita `suspension_trasera == "si"`. |
| **Aislamiento de dedup entre Top 3 de respaldo (`>3.500 €`) y alertas futuras `<=3.500 €`** | `db.py` / `main.py` | Registrar el informe Top 3 fuera de tope con su `bici_id` real en `bicis_black_friday_enviadas` habría bloqueado alertas estrictas futuras si la bici bajaba a `<=3.500 €` o suprimido clones equivalentes (`±25 €`) de otro portal; además `with sqlite3.connect` no cerraba descriptores en Windows. | Registro bajo prefijo `respaldo:{bici_id}` y filtro `AND bici_id NOT LIKE 'respaldo:%'` en `_fue_enviada_equivalente_en_tabla`, más `@contextmanager` con `timeout=30.0`, `WAL` y `conn.close()` en `db.py`. |
| **Fuga de modelos Trail (`140-160 mm`) vía `"Light e-MTB"`, fallos `429`/timeout en Gemini y falta de pág. 2 en Buhobike** | `config.py` / `evaluator.py` / `gemini_classifier.py` / `main.py` / `buhobike.py` | `"Light e-MTB"` y el respaldo diario `respaldo_pool` dejaban colarse modelos Trail (`Orbea Rise`, `Moterra SL`, `iLynx Trail`, `Ghost Path Riot`, `BMC Fourstroke` mal etiquetado). Además `gemini-3.5-flash` daba HTTP `429` y `gemini-3-flash-preview` excedía timeout sin `thinkingBudget: 0`, mientras `BuhobikeScraper` solo leía página 1. | Restringida `MODALIDADES_VALIDAS` exclusivamente a `XC / Cross Country / Downcountry` (`RECORRIDO_MAX_XC_MM = 130`), añadido `es_modelo_trail_o_enduro` y bloqueo post-enriquecimiento en `main.py`, incorporado `BMC Fourstroke` (`amplt`/`amp lt`) en catálogo, reordenado `GEMINI_MODELS` (`gemini-3.5-flash-lite` -> `gemini-3-flash-preview` con `thinkingBudget: 0` y caché `perito_v6_xc`) y añadida página 2 + filtro `Scott Lumen` en `BuhobikeScraper`. |
| **`KTM Macina Scarp SX` mal catalogada (`>500 Wh` XC) y superíndices `²` rompiendo regex en `Focus VAM²` / `JAM²`** | `gemini_classifier.py` / `evaluator.py` / `db.py` / `wallapop.py` | Se había catalogado la `KTM Macina Scarp SX` como XC `> 500 Wh` cuando monta `400 Wh` y `140 mm` Trail; además títulos con el carácter Unicode `²` (`VAM²`, `JAM²`, `THRON²`) no coincidían con patrones ASCII `vam2`/`jam2`. | Corregida la ficha de `KTM Macina Scarp SX` (`400 Wh`, `140 mm` Trail) e incluida en `_PATRONES_MODELO_TRAIL_ENDURO` / Nivel 2; aplicada normalización `.replace("²", "2")` en `evaluator.py`, `db.py` y `scrapers/wallapop.py` (`Focus VAM2` en Nivel 3 XC). |
| **Falsos positivos de odómetro por `recorrido 120 mm` o autonomía (`da para 90 km en modo eco`)** | `scrapers/enriquecedor_web.py` | En descripciones largas, `"recorrido: 120"` o frases con un punto intermedio arrastraban palabras clave lejanas de autonomía (`con una carga`, `en eco`, `da para`) dentro de la ventana fija de ±65 caracteres en `_extraer_km`. | En el Paso 2 de `_extraer_km`, `recorrido`/`rodaje` exige explícitamente unidad `km`/`kilómetros` con lookahead negativo `(?!\s*mm\b)`; en el Paso 3 la ventana contextual se trunca en límites de oración `[.;!\n]` ampliando la lista de bloqueo de autonomía. |
| **Peso de catálogo estático tomado como empírico, extender Fazua (`430 Wh`) excluido y clones multi-ciudad sin talla** | `gemini_classifier.py` / `evaluator.py` / `wallapop.py` | `enriquecer_y_valorar_bici` preservaba el peso del diccionario local como si fuese dato real de ficha; `Wilier Urta Hybrid` (`430 Wh`) quedaba descartada pese a caber con extender dentro de `3.500 €`; `"Race Face"` / `"a estrenar cubiertas"` generaban falsos positivos en búsqueda nacional. | Restringido `peso_empirico_previo` a fuentes reales (ficha web / DuckDuckGo); creada `es_xc_ampliable_en_presupuesto` (Fazua `420–430 Wh` XC `<= 3.050 €` + extender `+210 Wh`); `_UNICORNIOS_NACIONALES_PATRONES` con `\b`, `ids_vistos.add` antes de parsear, dedup por talla/precio y protección léxica de recambios en `km=0`. |
| **Filtración de bicis de ocasión/reacondicionadas y caché obsoleto `km=70` en el canal de nuevas/seminuevas (`@BlackBikeBeast_bot`)** | `models.py` / `evaluator.py` / `scrapers/wallapop.py` / `gemini_classifier.py` | Se colaban unidades de portales de segunda mano (`Bike Ocasión`, `Upway`, sección `/segunda-mano-` de Buhobike) y anuncios Wallapop con `"reacondicionada"` o `"neumáticos a medio uso"`; además `valoraciones_ia.json` reinyectaba un falso `km=70` (extraído antes de corregir la frase de autonomía `"da para 65/70km"`) cuando `bici.km` pasaba a `None`. | Añadido `es_ocasion: bool = False` en `Bicicleta`, filtro transversal `es_bici_de_ocasion(bici)` en las 4 funciones de evaluación de Beast (`KM_MAX_SEMINUEVA_BLACK_FRIDAY = 500`), y eliminado `"km"` del backfill de `valoraciones_ia.json` invalidando la entrada siempre que `entry.get("km") != bici.km`. |
| **Anuncios fuera de radio (Barcelona/Murcia/Sevilla) en Wallapop vs compra online nacional de bicis nuevas** | `config.py` / `scrapers/wallapop.py` | El bypass `permitir_nacional=True` en `_buscar_unicornios_nacionales` inyectaba anuncios de Barcelona (`Manresa`, `502 km`) en Wallapop, mientras que apagar las búsquedas por keyword perdía anuncios locales (`<= 50 km` de Fuenlabrada) situados más allá de la página 12 del listado general. | Fijado `WALLAPOP_PERMITIR_NACIONAL = False` para exigir siempre Haversine `<= 50 km` alrededor de Fuenlabrada en cualquier anuncio de Wallapop, reconvirtiendo `_buscar_unicornios_nacionales` en búsqueda local por modelo (`distance_in_km=50`, `max_sale_price=4000`, `permitir_nacional=False`), mientras las tiendas online oficiales (`Mammoth`, `Buhobike`) cubren toda España para compra online de bicis nuevas (`0 km`). |
| **Falsos positivos de rígidas (`Scott Aspect`, `Giant Talon`) y fugas fuera de presupuesto/batería (`Scott Lumen` `8.399–9.899 €` / `360 Wh`)** | `scrapers/mammoth.py` / `scrapers/buhobike.py` / `evaluator.py` / `gemini_classifier.py` / `scrapers/enriquecedor_web.py` | En Mammoth y Buhobike había rígidas (`Scott Aspect eRIDE 900/910`, `Giant Talon E+`, `Scott Scale`, `Merida eBig`, `Haibike Alltrack`) no listadas en `es_rigida` y marcadas como doble suspensión; además `evaluar_respaldo_black_friday` no tenía techo de precio y aceptaba desde `360 Wh`, colando las `Scott Lumen 910/900` (`8.399 €` y `9.899 €`, `360 Wh`, cuyo amortiguador oculto dentro del tubo vertical además parece rígido en foto). También `Focus Jam2` Full Power (`23.8 kg`, Bosch CX) compartía patrón con `Focus Jam2 SL` (`18.5 kg`, Fazua) y fichas nuevas de Mammoth extraían falsos `km` (`25`, `32`, `170`) de `25 km/h` o recorridos `170 mm`. | Ampliado el bloqueo de rígidas en `MammothScraper` y `BuhobikeScraper` (más soporte `talla-s_m -> M` y `"extensor"` en `_extraer_range_extender`), exigencia estricta de `bateria_wh > 500` en Beast, bloqueo de `km` espurios en tiendas nuevas (`km=0`), separación de `Focus Jam2 SL` vs `Focus Jam2`, y presupuesto en dos escalones cerrados: principal `<= 3.500 €` y respaldo `3.501–4.000 €` (`PRECIO_RESPALDO_BLACK_FRIDAY_EUR = 4000`, rechazo absoluto `> 4.000 €`). |
| **Bloqueo excesivo de Trail ligera en Beast, portada aleatoria de 60 ítems en Mammoth (`/c-2139`) y rotación Top 3 en búsquedas repetidas** | `main.py` / `evaluator.py` / `scrapers/mammoth.py` / `scrapers/wallapop.py` / `notifier.py` | Descartar `Trail > 130 mm` antes de evaluar Beast eliminaba todas las ofertas Black Friday de `Orbea Rise`, `BH iLynx Trail` y `Berria Mako Hybrid` (`< 21 kg`, `> 500 Wh`); la portada HTML de Mammoth (`/c-2139`) solo servía 60 ítems aleatorios de 139 (ocultando en algunas ejecuciones las `Orbea Rise H30 / LT H20 2026` rebajadas `-25%`), el regex de PVP en Wallapop fallaba en `"antes 4599€"` por usar `€\b`, y al repetirse la misma búsqueda Beast enviaba `0` bicis. | Beast evalúa antes del filtro XC diario con jerarquía determinista (`1º <= 3.500 € vs 3.501–4.000 €`, `2º prioridad_modalidad: XC [3] > Trail ligera [2] > MTB [1]`, `3º 0–50 km > <= 500 km`, `4º dto PVP / nota / peso`); `MammothScraper` consulta `POST /filtrarproductos` (`orden="PrecioAscendente"`, `1.500–4.200 €`, con `€` opcional en `_parsear_precio`, pasando de `66` a `143` unidades extraídas); `_es_equivalente_en_lista` deduplica clones de color del mismo portal y `_despachar_alertas_black_friday` persiste `estado_portales["__beast__"]` (`pool_ids`, `offset`, `enviados_ids`) para rotar automáticamente a las siguientes en importancia cuando la búsqueda se repite. |
| **Falsos URL `#fragment` PrestaShop (`talla-xl`), tallas `SM` (=BH Small) vs `MD`, Escapa 403 en `curl_cffi` y discos `180/180 mm` como recorrido** | `prestashop_base.py` / `sanferbike.py` / `escapa.py` / `enriquecedor_web.py` / `config.py` | En PrestaShop (`Sanferbike`, `Bicimarket`, `Fabregues`) la URL de listado apunta por defecto a `#/...-talla-xl` ocultando la M real en stock; en `Fabregues` el prefijo BH `SM` (Small) corría riesgo de confundirse con `S/M` o `M`, y en ficha PrestaShop la clase `.disabled` puede residir en el `<span>` hijo. Además `Escapa` devolvía 403 ante el TLS de `Fetcher`, y las fichas con frenos `180/180 mm` se capturaban erróneamente como `180 mm` de suspensión. | Ignorado el `#fragment` por defecto en listado PrestaShop e indexada caché de ficha sin `#fragment` (TTL 6h); añadida lectura de `.js-miniature-product-variants` (`data-qty-*`), `.product-variants-item` (recorriendo `el/inp/lbl/span`), `BCData.in_stock_attributes` y botón `Avísame`; `normalizar_codigo_talla` mapea `MD->M` y `SM->S` preservando `M/L->ML`; `usar_requests_primero=True` en `Escapa` y filtro negativo de rotores/discos en `_extraer_recorrido`. |
| **Fuga de `BH iLynx+ SL / Enduro / 8.7`, motores `Avinox M2`, `SUV`, `Orbea Rise` repetidas en Mammoth y 11+ llamadas inútiles a Gemini para `Talla != M`** | `evaluator.py` / `gemini_classifier.py` / `scraper_base.py` / `enriquecer_y_valorar_bici` | Un patrón genérico `"ilynx+"` asignaba falsamente `20.4 kg`, `Carbono` y `Shimano EP801` a modelos `SL` de Aluminio (`Shimano EP6`, `630 Wh`, `~22.8 kg`), `Enduro` (`160–170 mm`) y `Trail Carbon 8.7` (`21.2 kg`); además `Bicicleta BH Eléctrica Ilynx Trail...` en Fabregues no cruzaba `"bh ilynx trail"`, las variantes de color en Mammoth duplicaban 2/3 del Top 3, modelos `Avinox M2` / `SUV` pasaban pre-filtro y fichas `Bicimarket`/`Fabregues` sin stock M llamaban a Gemini antes del descarte S1. | Separación en `CATALOGO_EMTB` y bloqueo Full Power de `ilynx+ sl`, `ilynx+ enduro`, `ilynx+ trail carbon 8.7`, `Avinox` (salvo `Amflow PL`), `SUV` (`es_modelo_no_mtb_doble`) y Enduro (`_motivo_descarte_enduro >165mm`); patrones `"ilynx trail"` / `"ilynx race"`; dedup por variante de color en Beast y cortocircuito `[Perito Rápido]` antes de DuckDuckGo/Gemini (`75.5s -> 37.5s` en vivo). |
| **Bypass de rígidas en `Upway /doble-suspension`, fugas e-Gravel (`ORBEA DENNA`) / `Flyer Goroc` y Full Power `>= 22 kg` (`Spectral:ON`, `X-Bolt`, `E-FEEL`)** | `scrapers/upway.py` / `scraper_base.py` / `evaluator.py` | `UpwayScraper` asignaba incondicionalmente `suspension_trasera="si"` al venir de `/collections/doble-suspension`, permitiendo colarse a rígidas como `Haibike AllTrack 7`; además faltaban patrones para `ORBEA DENNA` (e-gravel), `Flyer Goroc` (trekking SUV) y familias Full Power `21.8–25.5 kg` (`Canyon Spectral:ON / Neuron:ON / Torque:ON`, `Stevens E-Inception`, `MMR X-Bolt 120`, `Rockrider E-FEEL 700 S`, `E-EXPL 520`). | `UpwayScraper` consulta `es_modelo_no_mtb_doble` antes de fijar `suspension_trasera="si"`; ampliado `_PATRONES_NO_MTBD_COMUNES` (`"denna"`, `"goroc"`) y `_PATRONES_MODELO_FULL_POWER_PESADA` con las 11 variantes validadas empíricamente; cubierto con test TDD y verificado con reposición en vivo Talla M en `Bicimarket`. |
| **Modo Caza (`--modo-caza`): re-spam desde Vigilancia, bajadas ocultas en pools Beast `>= 6`, dedup Sniper cross-bucket y atributo `cache_precio`** | `main.py` / `db.py` / `notifier.py` / `scrapers/enriquecedor_web.py` | Durante la auditoría independiente (`T5`) afloraron 4 bordes reales: (1) una bici reaparecida desde `Zona de Vigilancia` con `reaparecio=False` omitía `db.debe_reenviarse`, repitiendo envíos en corridas cada 2h; (2) `misma_busqueda` en Beast silenciaba bajadas `>= 50 €` en candidatos en posición 4+ cuando el pool tenía `>= 6` unidades; (3) `alertas_sniper_enviadas` carecía de `sitio`/`titulo` y `dedup` cross-bucket para clones Wallapop (`±25 €`) ya enviados en Sniper; (4) una BH con `44.97%` de descuento mostraba `[🔥 BH IRRECHAZABLE]` con texto redondeado `45%` pero `es_bh_irrechazable` exigía `>= 45.0%` sin redondeo, y `_aplicar_detalle` propagaba la clave interna `cache_precio` como atributo. | En `main.py` se exige `and db.debe_reenviarse(...)` incluso para `vigilancia`; Beast comprueba cambios de `set(pool_ids)` y bajadas `>= 50 €` en todo el pool; `db.py` migra columnas `sitio`/`titulo` en `alertas_sniper_enviadas` con `fue_enviada_sniper_equivalente` + tracking intralote `vistos_lote`; `notifier.py` pasa `descuento_pct=None` en `BH` para evitar incoherencia de redondeo y `_aplicar_detalle` ignora `"cache_precio"`. Cubierto con regresiones TDD en `test_buscador.py`. |
| **Catálogo genérico `Levo SL` en aluminio, latencia al ampliar paginación y stub `WindowsApps\python.exe` en Task Scheduler** | `gemini_classifier.py` / `scrapers/*` / `CRON.md` / Task Scheduler | `"specialized turbo levo sl"` clasificaba montajes `Comp Alloy` como carbono (`18.3 kg`); ampliar paginación en `Upway`/`Sanferbike`/`Escapa` a 4 páginas sin parada temprana disparaba HTTP innecesario; y en Windows `(Get-Command python.exe).Source` resolvía el alias `WindowsApps\python.exe` en vez del ejecutable real que corre `BuscadorBiciOcasion`. | Anteponer `"specialized turbo levo sl comp alloy"` (`Aluminio`, `20.1 kg`) en `CATALOGO_EMTB`; cortar paginación por `TECHO_CORTE_PRECIO` (`4.200–4.400 €`) o ausencia de IDs nuevos; y registrar `BuscadorBiciOcasion_BlackFriday` directamente con `C:\Users\alvar\AppData\Local\Python\pythoncore-3.15-64\python.exe`. |
| **Fuga real a Telegram desde regresión en `test_buscador.py` (`Orbea Rise M10 2025 Carbon` ficticia)** | `test_buscador.py` | El test `test_sniper_no_filtra_clon_wallapop_en_segunda_pasada_cross_bucket` mockeaba solo `main.enviar_alerta_sniper` al llamar `ejecutar_busqueda` con un fixture sintético (`Orbea Rise M10 2025 Carbon`, `3.350 €`, URL dummy `bike-ocasion.com/bici/test-001`), permitiendo que `enviar_black_friday` y los heartbeats disparasen peticiones reales a Telegram al ejecutar la suite. | Añadidos mocks completos (`enviar`, `enviar_black_friday`, `enviar_informe_respaldo_black_friday`, `enviar_heartbeat*`) en las regresiones de `test_buscador.py` más un bloqueo duro en `__main__` sobre `requests.sessions.Session.request` que falla con `AssertionError` si cualquier test intenta contactar `api.telegram.org`. |
| **`NumberOfMissedRuns: 4` nocturnos (`03:55–09:55` del `27/11`) en `BuscadorBiciOcasion_BlackFriday`** | `CRON.md` / Windows Task Scheduler | Las franjas de `26/11 23:55` (`64.4 s`) y `27/11 01:55` (`56.5 s`) finalizaron en `LastTaskResult: 0` sin spam, pero el equipo apagó a las `02:37:07` (`Microsoft-Windows-Kernel-Power` `109`, `Power Action Shutdown Off` S5) hasta las `10:11:02`; `WakeToRun` solo despierta desde suspensión S3, no desde S5. | Documentado en `CRON.md` (`Nota 3`: suspensión S3 frente a apagado S5 y recuperación manual con `python main.py --once --modo-caza`) + procedimiento de limpieza post-campaña (`01/12/2026`); wake timer verificado para las `11:54:31`. |
| **Modelos 2026/2027 Full Power sin peso explícito en ficha (`Focus Sam`, `Raymon railray`, `Megamo Ryal`, `Reason Air`, `Merida ETMO/eOne-Eighty`)** | `evaluator.py`, `gemini_classifier.py`, `test_buscador.py` | En la auditoría en vivo de Black Friday (`27/11`), estas variantes nuevas sin peso en HTML superaban el prefiltro (`44` candidatas, `54.2 s`). | Incorporados los patrones a `_PATRONES_MODELO_FULL_POWER_PESADA` y sus specs a `CATALOGO_EMTB` en `daa088c` con test TDD (`test_auditoria_27nov_modelos_2027_full_power_y_focus_sam`), reduciendo el prefiltro a `41` candidatas y el barrido `--modo-caza` a `44.1 s`. |
| **Verificación de `Buhobike 26224`, `Sanferbike Rise SL H30`, `Trek Fuel+ EX 8 Gen 2` y `KTM Scarp SX Elite`** | `evaluator.py`, `main.py` | Revisión manual de fichas candidatas y excluidas durante la auditoría de Black Friday (`27/11`). | Validado comportamiento esperado: `Buhobike 26224 ORBEA RISE H20 29 T-M` (`1.999 €`) excluida por suelo `< 2.000 €` y `peso_kg: 24.0` en ficha HTML; `Trek Fuel+ EX 8 Gen 2` (`21.08 kg`) y `KTM Macina Scarp SX Elite` (`400 Wh`) filtradas; `Sanferbike Orbea Rise SL H30 2026` (`3.524,25 €`) deduplicada bajo `Escapa` (`3.524,0 €`). |
| **Falso disponible en `button.add-to-cart` `"No disponible"` sin atributo `disabled` y vaivén por color en Bicimarket** | `scrapers/enriquecedor_web.py` | `bicimarket-54681` (`3.499 €`) no ponía `.disabled` en el radio `M` en varios colores aunque `<button class="add-to-cart">` mostrara `"No disponible"` y `#product-availability` siguiera diciendo `"Envío de 2 a 6 días"`; a la inversa, `54682`, `58720` y `58721` desaparecían de `M` cuando Bicimarket devolvía otro color por defecto (`negro` o `azul/Turquesa`). | Añadido `_boton_carrito_no_disponible` y sonda AJAX PrestaShop Color × Talla M (`_verificar_stock_prestashop_m_por_colores`), descartando `54681` (`talla=L`) en los 4 colores y rescatando en vivo `54682`/`58720`/`58721`/`58722` con stock real en `M`. |
| **Regresiones compartidas al inspeccionar botón de carrito (`Sanferbike` `data-qty-*`, monocolor `S` agotada, `Fabregues` `allow_oosp` y fallback a `L` en AJAX)** | `scrapers/enriquecedor_web.py`, `test_buscador.py` | Leer ciegamente el botón `add-to-cart` inicial o aceptar `product_add_to_cart` sin comprobar variantes rompería tiendas con `data-qty-41='0'` / `data-qty-42='2'` (`Sanferbike`), monocolores con `S` por defecto agotada, `Fabregues` con `allow_oosp: 1` + `attribute-not-in-stock` o respuestas AJAX donde PrestaShop re-selecciona `L`. | Introducido `_debe_comprobar_boton_carrito` (`False` si hay `data-qty-*` o talla marcada `!= M`), validación estricta en `_variante_ps_m_en_stock` (rechaza JSON vacío, fallback a otra talla marcada y `attribute-not-in-stock`, usando `find(..., attrs=...)` seguro ante comillas) y `variante_m_confirmada` para ignorar badges del color por defecto. |
| **Contaminación de `.related-products` antes de descomponer el DOM y auditoría `Upway` / `Mammoth`** | `scrapers/enriquecedor_web.py` | `_verificar_stock_prestashop_m_por_colores` y `_extraer_tallas_prestashop` se ejecutan antes de limpiar `.related-products`, `.crossselling` y `.product-miniature`, arriesgando falsos positivos/negativos por botones o badges `.out-of-stock` de relacionados. | Aislados selectores con `_es_en_carrusel_relacionados`, preferido `#add-to-cart-or-refresh` e ignorados relacionados en `_tiene_marca_disponibilidad_negativa_dom`; verificada además en vivo ausencia de omisiones en `Upway` (`20` ítems) y `Mammoth` (`120 <= 4.500 €`). |
| **Fuga hasta Gemini de `Raymon Durok Comp 2027` (`Avinox M2`, `800 Wh`, `24.5 kg`)** | `evaluator.py`, `gemini_classifier.py`, `test_buscador.py` | Durante la barrida de Cyber Monday (`30/11 12:48`), `Raymon Durok Comp` (`3.799 €`, Enduro `150 mm`) no coincidía con los patrones Raymon previos y consumía enriquecimiento y Gemini (`1.5/10`) antes del descarte. | Añadido `"raymon durok"` a `_PATRONES_MODELO_FULL_POWER_PESADA` y entrada propia `Avinox M2 / 800 Wh / 24.5 kg` en `CATALOGO_EMTB` con test TDD `test_bloqueo_raymon_durok_full_power()`, bajando pre-filtradas de `42` a `41` (`45.4s`). |
| **Hueco de fin de semana (`MissedRuns: 2 / 23`) y Cyber Monday plano sin spam ni repetición** | Windows Task Scheduler / `main.py` | Apagado del sábado (`Kernel-Power 109`) + reinicio del lunes (`Kernel-Power 41`) saltaron ejecuciones programadas; al recuperar en Cyber Monday el mercado registró `0` altas nuevas y `0` rebajas, por lo que `--modo-caza` (`13:55`) silenció reenvíos y las corridas normales rotaban sobre lo ya visto. | Validada recuperación con `main.py --once` (`EXEC 45`), silencio limpio en cron (`13:55`, `54.1s`) y exploración alternativa de catálogo mediante `main.py --once --omitir-enviadas` (`EXEC 46`: `3` alternativas en Diario + `3` en Beast sin repetir). |
| **Fuga `Olympia EX900` (`900 Wh`) y bloqueo `Fetcher` `0 bytes` / `?order=` `HTTP 403` en `bicispasaje.es`** | `evaluator.py` / `scrapers/bicispasaje.py` | `Olympia EX900` (Full Power `900 Wh`) pasaba a Gemini antes del descarte; en `bicispasaje.es`, `Fetcher.get` devolvía cuerpo vacío (`status=200, len=0`) y `?order=product.price.asc` sin cookies de sesión disparaba `HTTP 403`. | Bloqueada `olympia ex900` en `_PATRONES_MODELO_FULL_POWER_PESADA` (`a7dfdc1`); implementado `BicispasajeScraper(PrestaShopBaseScraper)` con `usar_requests_primero = True` (`Accept: text/html...`) sobre `/es/395-montana` (ya ordenado ascendente, `TECHO_CORTE_PRECIO = 4200.0`, `44` bicis en vivo). |
| **3.er grupo PrestaShop `Accesorio` (`PowerMore`), tallas `"M (De ...)"`, snap-back AJAX y clone `.product-variants`** | `config.py` / `scrapers/enriquecedor_web.py` / `evaluator.py` | Las fichas de Bicispasaje tenían estatura tras la talla (`M (De 1,70 a 1,82 m)`), un 3.er grupo `Accesorio` (`Sin extender` vs `Con extender Powermore 250 Wh`), respuestas `200` vacías en `Fetcher.post`, snap-back silencioso a `Sin extender` en AJAX, regresión en `_debe_comprobar_boton_carrito` si se descomponía `.product-variants` antes de leerlo, y riesgo de confundir `"SRAM SX"` con `"Bosch SX"`. | Limpieza de `(De ...)` en `normalizar_codigo_talla`; `contenedor_sin_var` clonado antes de limpiar `.product-variants`; `_sondear_variante_extender_ps` + `_opcion_ps_valida_en_variantes` rechazando snap-back en `<select>`/`<input>` y rescatando `M` si solo `Con extender` tiene stock; y `es_light_ampliable_en_presupuesto` + `extender_estimado_info` exigiendo `"bosch"` + `\bsx\b` (`MMR Kaizen 30` capturada a `3.266,59 €` con `650 Wh`). |
| **Portales inactivos heredados en `estado_portales`, `INSERT OR REPLACE` en `bicis_enviadas` y regresión en `seleccionar_por_portal`** | `db.py` / `main.py` / `notifier.py` | Durante la auditoría ODD sobre la DB real: (1) `estado_portales` arrastraba claves de portales sin stock previo (`Upway`), haciendo que `set(top3) == top1_ep` fuese `False` y dejase vacío `pingpong_ids_por_firma`; (2) `bicis_enviadas` sobrescribía `fecha_envio` en cada pasada diaria; (3) refactorizar `_es_estricta_diario_valida` invirtió la prioridad `respaldo >= 21 kg` sobre `estrictas genéricas < 21 kg`; y (4) valores JSON de tipo inesperado rompían `int(...)` / `.get(...)`. | Consultada la tabla append-only `analisis_ejecuciones` con subconjunto `set(top3) <= top1_ep`, etiqueta `__modo_manual__` para `--omitir-enviadas`, restauración de orden `estrictas_no_gen → estrictas_sitio → respaldo_sitio`, parsing defensivo en DB/orquestador (`test_rotacion_semanal_regresiones_adversariales`), y timeout lento de `sanferbike.com` (`curl 28`) resuelto en vivo por fallback `StealthyFetcher`. |
| **Fugas de `Focus Jarifa²` / `Wilier Karga` a Gemini, `retries=3` ocultos de Scrapling y excepción sin capturar en ficha de detalle** | `scraper_base.py` / `scrapers/sanferbike.py` / `scrapers/enriquecedor_web.py` / `evaluator.py` | `Focus Jarifa²` (rígida) y `Wilier Karga Comp` (Full Power) entraban al enriquecimiento antes del descarte; Scrapling `Fetcher.get()` aplicaba `retries=3` internos bajo el bucle de `BaseScraper` (`30s x 3 x 2` por página -> `~450s` el `03/12` en `sanferbike.com`), `_extraer_desde_ficha_sitio()` no capturaba excepciones de `Fetcher.get` para caer a `StealthyFetcher`, y eliminar tarjetas en `PrestaShopBaseScraper` habría roto el corte por `TECHO_CORTE_PRECIO`. | Añadidos `"jarifa"` a `_PATRONES_NO_MTBD_COMUNES` (conservando tarjeta en `PrestaShopBaseScraper` con `suspension_trasera="no"`) y `"wilier karga"` / `"karga comp"` a `_PATRONES_MODELO_FULL_POWER_PESADA` + `CATALOGO_EMTB`; parametrizados `retries_fetcher=1`, `SanferbikeScraper` (`timeout_fetcher=12`, `reintentos_fetcher=1`), conmutación sticky `_usar_stealth_en_sesion` y `try/except -> StealthyFetcher` en `_extraer_desde_ficha_sitio`, bajando la corrida de **`509.4s` a `48.4–59.2s`** (`Sanferbike` `~3.5–6.5s`) y pre-filtradas de `56` a **`50`**. |
| **Hallazgos menores de auditoría ODD en entorno aislado (`FetcherSession` con proxy, `.env` de Telegram en tests y normalización de texto)** | `scraper_base.py` / `evaluator.py` / `scrapers/buhobike.py` / `scrapers/mammoth.py` / `test_buscador.py` | Al verificar `f5b9ff2..ddee7e0` en copia aislada sin `.env`: (1) `FetcherSession` sin `__enter__()` lanzaba `AttributeError: ... no attribute 'get'` con `PROXY_LIST`; (2) `test_radar_mercado`, `test_black_friday_siempre_top3` y `test_regresion_nuevas_tiendas` fallaban sin `.env`; (3) dobles espacios/tildes NFD engañaban matchers y excepciones ligeras; y (4) mover `"alma"` o `"garantia 1 año"` a `_PATRONES_NO_MTBD_COMUNES` habría creado falsos positivos en Wallapop. | Resuelto en `026d92b`: `with self._session_proxy as sesion:` bajo `_proxy_session_lock`, `normalizar_texto_busqueda()` compartido, delegación en `es_modelo_no_mtb_doble()` conservando listas locales aisladas por tienda, y mocks Telegram explícitos en `test_buscador.py` (`MET` en `S1`–`S4` con suite `GREEN` sin `.env`; `respuesta_scrapling()` sin invocaciones actuales queda anotada aparte). |
| **Lock huérfano `cache/buscador.lock` tras terminación abrupta (`LastTaskResult: 3221225786` el `08/12`)** | `main.py` / Windows Task Scheduler | La corrida del `08/12 17:47:27` terminó por señal `0xC000013A` antes de alcanzar el bloque `finally` de `_adquirir_lock_ejecucion()`, dejando `cache/buscador.lock` (`PID 22084`) en disco. | Comprobada la inexistencia real de procesos Python activos (`Win32_Process`) antes de eliminar manualmente `cache/buscador.lock` junto con la tarea programada `\BuscadorBiciOcasion`. |
| **Doble Python `3.15.2`, binarios `ms-playwright` (`718 MB`) y acoplamiento global frente a proyectos hermanos** | Entorno Windows (`pythoncore-3.15-64`, `Python315`, `%LOCALAPPDATA%`) | Convivían dos instalaciones de Python `3.15.2` (`Programs\Python\Python315` vacío y `Python\pythoncore-3.15-64` con `27` paquetes globales y `ms-playwright` descargados para el buscador), junto a otros proyectos en `G:\Proyectos OpenCode` (`SearchJob`, `LearnHarness`). Borrar Python o paquetes a ciegas habría podido romper herramientas ajenas o dejar `718 MB` de Chromium sin limpiar. | Se auditaron imports en los proyectos hermanos (únicamente `stdlib`), tareas, servicios, registro `StartupApproved` y WSL antes de desinstalar solo los `27` paquetes globales de `pythoncore-3.15-64` y `ms-playwright`; para futuras reactivaciones se documenta aislar dependencias en `.venv`. |
| **Riesgo de pérdida de commits locales, radar y datos al desinstalar del equipo** | Repositorio Git / SQLite / `.env` | El árbol local mantenía `3` commits sin pushear a `origin/main` (`026d92b`, `0398c0f`, `1d316f3`), actualización pendiente de `docs/radar_mercado.md` (`07/12`) e histórico en `bicis_enviadas.db`. | Se desacopló la desinstalación del runtime Windows (Opción 1) de la eliminación del repositorio, preservando todos los artefactos y sincronizando documentación + commits pendientes hacia `origin/main`. |
| **Ambigüedad entre archivar/revocar y borrado irreversible total del repositorio en disco (`10/12`)** | Gestión de cierre / Windows / Git | Tras solicitar ejecutar los TODOs y "dejarlo desinstalado todo", coexistían dos alcances irreconciliables (conservar repositorio limpio sin artefactos vs borrar por completo la carpeta `Buscador BiciOcasion` y `pythoncore-3.15-64`), sin selección explícita (`1` o `2`). | Se aplicó una puerta de confirmación explícita (`Opción 1` vs `Opción 2`) antes de tocar `.env`, `bicis_enviadas.db`, el directorio local o Python, evitando pérdida irreversible de datos no autorizada. |
| **Revocación remota de credenciales Telegram / Gemini sin exponer `.env`** | `.env` / `@BotFather` / Google AI Studio | Invalidar `TELEGRAM_BOT_TOKEN`, `TELEGRAM_BOT_TOKEN_BLACK_FRIDAY` y `GEMINI_API_KEY` requiere sesión personal del propietario en Telegram y Google AI Studio, y las reglas de seguridad prohíben leer o imprimir secretos reales de `.env`. | Inspección exclusiva de `.env.example` para listar las claves exactas y documentar los pasos de revocación manual por parte del usuario manteniendo `.env` intacto mientras decide su eliminación. |
| **Zip residual en `_cache` tras auto-update de `pymanager 26.5` y bloqueo `cwd` de la carpeta raíz vacía (`11/12`)** | `AppData\Local\Python\_cache` / `Buscador BiciOcasion` | Al desinstalar `pythoncore-3.15-64`, `pymanager.exe` se auto-actualizó a `26.5` y conservó `pythoncore-3.15-64-3.15.2.zip` (`35,5 MB`) en `_cache`; además, `Remove-Item -Recurse -Force` vació los `0` elementos internos del proyecto pero Windows bloqueó la eliminación del directorio raíz vacío porque la sesión activa mantenía `cwd` en esa ruta (y luego impidió editar documentación en local). | Se borró explícitamente el `.zip` residual en `_cache` verificando `0` runtimes con `pymanager list`, se dejó documentado el comando `rmdir` para ejecutar al cerrar la terminal y se actualizó `README.md` mediante clon temporal efímero en `%TEMP%` tras el cierre local. |

---

## Estado actual y cierre definitivo (`11/12/2026`)

### Fotografía final del proyecto (`11/12/2026` — ARCHIVADO en GitHub y borrado íntegro del equipo local)
- **Respaldo en GitHub (`origin/main`)**: código completo, historial de ingeniería (secciones `1`–`36`), tabla de dificultades y `docs/radar_mercado.md` sincronizados en `origin/main`.
- **Automatización, dependencias, cachés y copia local en Windows**: desinstalados y eliminados por completo (tarea `\BuscadorBiciOcasion`, `ms-playwright` `718,0 MB`, `27` paquetes de scraping, `pythoncore-3.15-64` `175,1 MB`, caché `pip` `89,1 MB` y carpeta local `Buscador BiciOcasion`).

### Estado final del sistema

| Componente | Estado |
|------------|--------|
| Código fuente y documentación en `origin/main` | ✅ Archivado en GitHub |
| Ramas locales fusionadas (`feat/*`) | 🧹 Eliminadas (`origin` solo mantiene `main`) |
| Automatización Windows (`\BuscadorBiciOcasion` + lock) | 🧹 Desregistrada y limpia |
| Navegadores, paquetes pip, caché `pip` y `pythoncore-3.15-64` | 🧹 Desinstalados y purgados (`Python315` base limpio conservado) |
| Carpeta local (`Buscador BiciOcasion`, `.env`, logs, cache, DBs) | 🧹 Contenido eliminado (`0` ítems); solo resta `rmdir` al directorio vacío tras cerrar la terminal |
| Credenciales externas (`@BotFather` y Google AI Studio) | ⚠️ Revocación manual pendiente por el usuario en sus cuentas |

### Cierre de TODOs (`11/12/2026`) y pasos para mañana (`12/12/2026`)

- [x] **1. Confirmar alcance final (`Opción 2` — Archivo en GitHub + borrado total de Windows)**.
- [x] **2. Limpieza de ramas locales fusionadas y artefactos locales/Windows (`feat/*`, `pip` cache, `pythoncore-3.15-64` + zip `_cache`, contenido completo del proyecto)**.
- [ ] **3. Eliminar directorio raíz vacío al cerrar la sesión**: ejecutar `rmdir "G:\Proyectos OpenCode\Buscador BiciOcasion"` desde fuera de la carpeta una vez liberado el `cwd` de la terminal.
- [ ] **4. Revocar credenciales externas en cuentas propias**: invalidar en `@BotFather` los tokens `TELEGRAM_BOT_TOKEN` y `TELEGRAM_BOT_TOKEN_BLACK_FRIDAY` (`@BlackBikeBeast_bot`), y eliminar `GEMINI_API_KEY` en Google AI Studio (`aistudio.google.com/apikey`).
- [ ] **5. Solo si algún día se continúa/reactiva el proyecto**: clonar `https://github.com/Alvar0dev/Buscador_BicisOcasion.git`, crear `.venv` aislado (`python -m venv .venv && .venv\Scripts\pip install -r requirements.txt`) para correr `python test_buscador.py`, y abordar la deuda menor opcional (`BaseScraper.respuesta_scrapling()` + criterio Diario `0 km`).

### Dependencias requeridas (`requirements.txt`)

*(Desinstaladas del intérprete global de Windows el `09/12/2026`; para reactivar el entorno, instalarlas dentro de un `.venv`)*:

- `scrapling>=0.5` (motor principal de scraping)
- `patchright>=1.64` (fork de Playwright usado por Scrapling)
- `browserforge>=1.2` (fingerprint generation)
- `msgspec>=0.22` (serialización rápida)

---

## Licencia

MIT

---

## Créditos

Desarrollado como asistente de código bajo la identidad **el Gentleman** (Pi-specific coding-agent harness), siguiendo el flujo de desarrollo **Organic Driven Development (ODD)**.
