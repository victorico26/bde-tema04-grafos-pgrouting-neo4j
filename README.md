# Tema 04: Neo4j Spatial frente a pgRouting

Proyecto final del Equipo 04 en Bases de datos espaciales (Maestría en Geomática, Universidad Nacional de Colombia). Compara pgRouting, sobre PostgreSQL y PostGIS, con Neo4j, usando Graph Data Science (GDS) y APOC para las rutas y el complemento Neo4j Spatial para la comparación con OGC. Se usan tres redes anidadas de OpenStreetMap en Bogotá y la red vial 1:25.000 del IGAC en la unidad hidrográfica del río Alto Suárez. El proyecto se presenta en la sesión 14B, con exposición, taller guiado y debate.

## Contenido de la carpeta

| Archivo o carpeta | Para qué sirve | Entregable oficial |
|:--|:--|:-:|
| `04_informe_grafos_pgrouting_neo4j.qmd` | Informe científico (capítulo del libro) | Sí |
| `04_slides_grafos_pgrouting_neo4j.qmd` | Diapositivas RevealJS de la exposición y del taller | Sí |
| `04_taller_grafos_pgrouting_neo4j.qmd` | Guía del taller | Sí |
| `references.bib` | Bibliografía en BibTeX | Sí |
| `_quarto.yml`, `apa.csl` | Configuración de Quarto (idioma, referencias cruzadas, salida en `_salida/`) y estilo APA | Apoyo |
| `estilos/` | Plantilla de las diapositivas (`unal.scss`, barra y escudo) y resaltado de Cypher (`cypher.xml`) | Apoyo |
| `requirements.txt` | Dependencias de Python del proyecto | Apoyo |
| `docker-compose.neo4j.yml` | Servicio de Neo4j del proyecto, que se suma al compose del curso | Apoyo |
| `codigo/01_descargar_red_osm.py` | Descarga una red de OpenStreetMap (Overpass o extracto PBF) y la exporta a CSV | Apoyo |
| `codigo/01b_preparar_red_igac.py` | Prepara la red vehicular del Alto Suárez desde la capa del IGAC y la exporta a los mismos CSV | Apoyo |
| `codigo/02_cargar_postgis.sql` | Carga los CSV en PostgreSQL/PostGIS | Apoyo |
| `codigo/03_cargar_neo4j.cypher` | Carga los mismos CSV en Neo4j y proyecta el grafo en GDS | Apoyo |
| `codigo/04_benchmark.py` | E1: camino mínimo (Dijkstra, Dijkstra bidireccional y A*) en los motores; con `--apoc`, también APOC | Apoyo |
| `codigo/05_pesos_dinamicos.py` | E3: tiempo hasta una ruta correcta tras congestión o cierre de vías | Apoyo |
| `codigo/06_isocronas.py` | E2: isócronas (nodos alcanzados, polígono y área) en los dos motores | Apoyo |
| `codigo/07_figuras.py` | Genera las figuras del informe en `figuras/` a partir de `resultados/` | Apoyo |
| `codigo/08_precision_topologia.py` | E5: integridad topológica, precisión métrica y sistemas de referencia | Apoyo |
| `codigo/09_concurrencia.py` | E4: consultas por segundo y latencia con varios clientes simultáneos | Apoyo |
| `codigo/10_neo4j_spatial.py` | E5 con el complemento Neo4j Spatial | Apoyo |
| `codigo/11_perfil_recursos.py` | E6: CPU, memoria y disco por motor, y planes de ejecución | Apoyo |
| `codigo/12_empaquetar_taller.py` | Compila la guía del taller y arma `_salida/taller_tema04.zip`, el paquete que se envía a los asistentes | Apoyo |
| `caso_alto_suarez/` | Caso rural: datos del IGAC (vías, sedes y límite de la UH), guiones del diagnóstico topológico y del análisis de `pgr_bdDijkstra`, resultados y figuras. Tiene su propio `README.md` | Apoyo |
| `taller/` | Material del taller: `docker-compose.yml` de Neo4j, red de Chapinero (`datos/`), líneas de vías del IGAC (`datos_alto_suarez/`) y capturas (`figuras/`) | Apoyo |
| `resultados/` | CSV y JSON de cada experimento, resumen de las redes (`redes.csv`), registro de PostgreSQL de E4 y su diagnóstico | Apoyo |
| `figuras/` | Figuras del informe, generadas por `07_figuras.py` | Apoyo |
| `figuras_clase/` | Figuras y capturas de las diapositivas | Apoyo |
| `avance/` | Informe de avance de la semana 10 | Apoyo |
| `data_heavy/` | Datos descargados, caché de OSM, extracto PBF y CSV de la red cargada | No se versiona |
| `_salida/` | HTML compilados y paquete del taller | No se versiona |

La carpeta de código se llama `codigo/` y no `scripts/` porque el `.gitignore`
del curso excluye cualquier carpeta `scripts/`. Por la misma regla, todo lo que
quede en `data_heavy/` no se sube al repositorio.

## Idea central del proyecto

Los dos motores reciben **exactamente el mismo grafo** (los mismos CSV de nodos y
aristas), de modo que cualquier diferencia medida se debe al motor y no a los datos.

La comparación se hace entre tres formas de recorrer la misma red:

1. **pgRouting:** en cada consulta lee la tabla de aristas, arma el grafo en memoria y lo descarta. No usa SQL recursivo ni índices GiST para las rutas.
2. **Neo4j con APOC:** recorre directamente el almacenamiento de la base, nodo por nodo (adyacencia libre de índices), sin copia.
3. **Neo4j con GDS:** proyecta una vez el grafo en memoria y lo reutiliza; si cambian los costos, hay que volver a proyectar.

La segunda pregunta del tema (precisión métrica e integridad topológica frente a OGC) se responde comparando PostGIS con Neo4j y con el complemento Neo4j Spatial.

## Entorno y versiones

| Componente | Versión |
|:--|:--|
| PostgreSQL | 18.1 (imagen del curso `postgis_unal:v1.12`) |
| PostGIS | 3.6.1 (GEOS 3.13.1, PROJ 9.6.0) |
| pgRouting | 4.0.0 |
| Neo4j | 5.26.0 Community |
| Graph Data Science | 2.13.2, edición comunitaria |
| APOC | Core, incluido en la imagen de Neo4j |
| Neo4j Spatial | 5.26.0 (solo E5) |
| Python | 3.13, con las bibliotecas de `requirements.txt` |
| Equipo A | AMD Ryzen 5 4600H (6 núcleos, 12 hilos), 24 GB de RAM: escalas de OpenStreetMap |
| Equipo B | Intel Core Ultra 7 265K (20 núcleos), Docker Desktop sobre WSL 3.0.5: Alto Suárez y Chapinero |

Las cifras absolutas no se comparan entre equipos; sí las proporciones entre motores dentro de cada equipo.

## Experimentos

| Código | Experimento | Dónde se midió |
|:--|:--|:--|
| E1 | Camino mínimo (Dijkstra, Dijkstra bidireccional, A*) por rangos de distancia | `s`, `m` y `l` (equipo A); Chapinero y Alto Suárez (equipo B) |
| E2 | Isócronas | `l` (equipo A); Alto Suárez, desde las sedes (equipo B) |
| E3 | Pesos dinámicos (congestión y cierres) | `l` (equipo A); Alto Suárez (equipo B) |
| E4 | Concurrencia (1, 4, 16 y 32 clientes) | Alto Suárez (equipos A y B) |
| E5 | Precisión métrica e integridad topológica frente a OGC, también con Neo4j Spatial | Alto Suárez y Chapinero (equipo B) |
| E6 | Perfil de recursos (CPU, memoria, disco) y planes de ejecución, en caliente y en frío | `l` (equipo A); Alto Suárez (equipo B) |

## Cómo reproducir

Todos los comandos se ejecutan en la terminal integrada de Visual Studio Code en
Windows (PowerShell), desde la carpeta del tema, salvo que se indique otra cosa.
PostgreSQL es el contenedor del curso (`contenedor_postgis_unal`, puerto 5434).

### Entorno

1. Entorno virtual de Python (una sola vez):

   ```bash
   python -m venv .venv
   .venv\Scripts\Activate.ps1      # Linux o macOS: source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. Neo4j, junto al entorno del curso, desde la raíz del repositorio del curso (`C:\bde2026`):

   ```bash
   docker compose -f docker-compose.yml -f proyectos/tema_04_grafos_pgrouting_neo4j/docker-compose.neo4j.yml up -d neo4j
   ```

   La memoria de Neo4j se ajusta por escala con `NEO4J_HEAP` y `NEO4J_PAGECACHE`
   (ver *Escalas m y l*). Para E5 con Neo4j Spatial, el `.jar` 5.26.0 se descarga en
   `data_heavy/plugins` y se activa la línea comentada de `docker-compose.neo4j.yml`.

3. pgRouting en la base del curso y base de datos del proyecto:

   ```bash
   psql -h localhost -p 5434 -U profe_unal -d sig_db_unal -c "CREATE EXTENSION IF NOT EXISTS pgrouting; SELECT pgr_version();"
   psql -h localhost -p 5434 -U profe_unal -d sig_db_unal -c "CREATE DATABASE bde_tema04;"
   ```

Los guiones toman la conexión de las variables `PGHOST`, `PGPORT`, `PGUSER`,
`PGPASSWORD`, `PGDATABASE`, `NEO4J_URI`, `NEO4J_USER` y `NEO4J_PASSWORD`, con los
valores del curso por defecto. Cada motor tiene cargada una red a la vez, y los
guiones toman su nombre de `data_heavy/import/metadatos.json`.

### Cargar una red de OpenStreetMap (Chapinero, escala `s`)

```bash
python codigo/01_descargar_red_osm.py --escala s
psql -h localhost -p 5434 -U profe_unal -d bde_tema04 -f codigo/02_cargar_postgis.sql
docker cp codigo/03_cargar_neo4j.cypher contenedor_neo4j_tema04:/tmp/03_cargar_neo4j.cypher
docker exec contenedor_neo4j_tema04 cypher-shell -u neo4j -p geomatica2025 -f /tmp/03_cargar_neo4j.cypher
```

Las escalas `m` y `l` siguen el mismo procedimiento, con la memoria de Neo4j
ajustada (sección *Escalas m y l*).

### Cargar la red del Alto Suárez

```bash
python codigo/01b_preparar_red_igac.py
psql -h localhost -p 5434 -U profe_unal -d bde_tema04 -f codigo/02_cargar_postgis.sql
docker cp codigo/03_cargar_neo4j.cypher contenedor_neo4j_tema04:/tmp/03_cargar_neo4j.cypher
docker exec contenedor_neo4j_tema04 cypher-shell -u neo4j -p geomatica2025 -f /tmp/03_cargar_neo4j.cypher
```

`01b_preparar_red_igac.py` lee las vías de `caso_alto_suarez/datos/vias/`, parte los
tramos en los cruces, conserva la componente principal, asigna la velocidad del INVIAS
por `TIPO_VIA` y escribe los mismos CSV en `data_heavy/import`, además de
`sedes_nodos.csv`. Para conservar otra red en `bde_tema04`, se puede cargar en otra
base (por ejemplo `bde_alto_suarez`) y definir `PGDATABASE`. El diagnóstico de la red
completa y el análisis de `pgr_bdDijkstra` están en `caso_alto_suarez/codigo/`
(ver `caso_alto_suarez/README.md`).

### Medir

Con la red cargada en los dos motores:

```bash
python codigo/04_benchmark.py --apoc                 # E1, peso tiempo_s
python codigo/04_benchmark.py --peso longitud_m      # E1, peso longitud_m
python codigo/06_isocronas.py                        # E2
python codigo/05_pesos_dinamicos.py                  # E3
python codigo/09_concurrencia.py --equipo b --repeticiones 2   # E4
python codigo/08_precision_topologia.py              # E5 (Alto Suárez)
python codigo/10_neo4j_spatial.py                    # E5 con Neo4j Spatial
python codigo/11_perfil_recursos.py                  # E6 en caliente
python codigo/11_perfil_recursos.py --frio           # E6 en frío
```

En la escala `l` conviene reducir la muestra de E1 (`--pares-por-rango 5 --repeticiones 3`).
En el Alto Suárez, E2 se midió desde las sedes:
`python codigo/06_isocronas.py --origenes 1671,1682,3509 --umbrales-min 30,60,90 --repeticiones 5`.
Con `--equipo`, E4 guarda el resultado con el nombre del equipo y no reemplaza el del otro.
El diagnóstico del fallo de PostgreSQL con más procesos que núcleos en el equipo B está
en `resultados/e4_diagnostico_equipo_b.txt`.

### Figuras, documentos y paquete del taller

```bash
python codigo/07_figuras.py                  # figuras del informe en figuras/
python codigo/12_empaquetar_taller.py        # compila la guía del taller y arma _salida/taller_tema04.zip
```

El informe, las diapositivas y la guía del taller se compilan con `quarto render`
desde la carpeta del tema; la salida queda en `_salida/`. Los documentos usan el motor
`knitr`, por lo que la compilación necesita R, como el del contenedor del curso
(`contenedor_sig_unal`).

## Escalas m y l

Las escalas están anidadas: `s` (Chapinero) dentro de `m` (Bogotá D. C.) dentro de
`l` (Bogotá D. C. y Cundinamarca). Cada motor tiene cargada una escala a la vez, y
los resultados del benchmark se guardan con la etiqueta de la escala, así que se
acumulan. Volver a descargar una escala ya descargada es rápido, porque osmnx
guarda las respuestas de Overpass en `data_heavy/cache_osmnx`.

Memoria sugerida para Neo4j (con 24 GB de RAM y Docker limitado a unos 12 GB):

| Escala | `NEO4J_HEAP` | `NEO4J_PAGECACHE` |
|:--|:--|:--|
| s | 1G (valor por defecto) | 512m (valor por defecto) |
| m | 2G | 1G |
| l | 4G | 2G |

Procedimiento para una escala (ejemplo con `m`). Los comandos de `docker compose`
van desde `C:\bde2026`; los demás, desde la carpeta del tema.

```bash
# 1. Descargar la red (en la carpeta del tema)
python codigo/01_descargar_red_osm.py --escala m

# 2. Recrear Neo4j con más memoria (en C:\bde2026, en la misma terminal)
#    En bash: export NEO4J_HEAP=2G NEO4J_PAGECACHE=1G
$env:NEO4J_HEAP = "2G"; $env:NEO4J_PAGECACHE = "1G"
docker compose -f docker-compose.yml -f proyectos/tema_04_grafos_pgrouting_neo4j/docker-compose.neo4j.yml up -d neo4j

# 3. Cargar la red en ambos motores (en la carpeta del tema)
psql -h localhost -p 5434 -U profe_unal -d bde_tema04 -f codigo/02_cargar_postgis.sql
docker cp codigo/03_cargar_neo4j.cypher contenedor_neo4j_tema04:/tmp/03_cargar_neo4j.cypher
docker exec contenedor_neo4j_tema04 cypher-shell -u neo4j -p geomatica2025 -f /tmp/03_cargar_neo4j.cypher

# 4. Medir (la escala se toma de data_heavy/import/metadatos.json)
python codigo/04_benchmark.py
python codigo/04_benchmark.py --peso longitud_m
```

En la escala `l` conviene reducir la muestra, porque cada consulta de pgRouting
reconstruye un grafo grande: `--pares-por-rango 5 --repeticiones 3`.

### Escala `l` desde un archivo de Geofabrik

Los servidores públicos de Overpass no responden la consulta de Bogotá más
Cundinamarca (seis intentos agotados en tres servidores el 2026-11-17). En su lugar
se descarga el extracto de Colombia de Geofabrik y la red se recorta localmente con
el mismo filtro `drive` de osmnx:

```bash
pip install -r requirements.txt
New-Item -ItemType Directory -Force data_heavy\osm
curl.exe -L -o data_heavy\osm\colombia-latest.osm.pbf https://download.geofabrik.de/south-america/colombia-latest.osm.pbf
python codigo/01_descargar_red_osm.py --escala l --pbf data_heavy/osm/colombia-latest.osm.pbf
```

Con `--pbf` también se pueden regenerar `s` y `m` desde el mismo archivo, para que
las tres escalas compartan fecha de corte.

## Registro de resultados

### 2026-11-17: Fase 1 completa (red `s`, Chapinero)

- Red: 1.530 nodos, 2.964 aristas, 277,6 km; conteos idénticos en PostGIS y Neo4j, 0 geometrías inválidas.
- Proyección del grafo en GDS: 1,3 s.
- E1, Dijkstra, 50 pares × 5 repeticiones, latencia medida desde el cliente: 0 de 50 pares con costo distinto entre motores.

| Motor | p50 (ms) | p95 (ms) | Primera consulta en frío (ms) |
|:--|--:|--:|--:|
| pgRouting | 3,7 | 4,5 | 45 |
| Neo4j GDS | 9,9 | 17,1 | 2.241 |

: Latencias en caliente (repeticiones 2 a 5) y primera consulta absoluta.

Lectura preliminar: en una red pequeña, pgRouting construye el grafo en
memoria tan rápido que el costo fijo de Neo4j (Bolt, planificación de Cypher y
llamada al procedimiento GDS) domina. La hipótesis para la Fase 2 es que la
ventaja se invierte al crecer la red, porque pgRouting reconstruye el grafo en
cada consulta y GDS no.

### 2026-11-17: benchmark de E1 ampliado

- Mide latencia desde el cliente y dentro del servidor, con calentamiento descartado,
  pares estratificados por distancia en línea recta y orden de ejecución aleatorio.
- A* en pgRouting usa la heurística 4 (euclidiana) con un factor admisible calculado
  desde los datos; la heurística por defecto (5, Manhattan) puede sobrestimar.

Resultados en red `s` (40 pares estratificados × 5 repeticiones, mediana en ms):

| Motor | Algoritmo | Servidor de 0 a 1 km | Servidor de 4 a 8 km | Cliente (todos) |
|:--|:--|--:|--:|--:|
| pgRouting | Dijkstra | 2,07 | 2,18 | 3,66 |
| pgRouting | Dijkstra bidireccional | 2,11 | 2,38 | 3,79 |
| pgRouting | A* | 2,30 | 2,45 | 3,97 |
| Neo4j GDS | Dijkstra | 3 | 4 | 7,34 |
| Neo4j GDS | A* | 4 | 5 | 7,95 |

: Peso `tiempo_s`. Con `longitud_m` el patrón es el mismo.

Lecturas:

- En pgRouting el tiempo casi no crece con la distancia: lo domina la construcción
  del grafo a partir de la consulta de aristas, no la búsqueda. En GDS, con el grafo
  ya proyectado, el tiempo sí crece con la distancia. Es el mecanismo de la hipótesis
  de cruce al aumentar el tamaño de la red.
- A* no mejora a Dijkstra en esta escala en ningún motor.
- Sobrecosto entre cliente y servidor: unos 1,5 ms en pgRouting y unos 3 ms en Neo4j.
- **`pgr_bdDijkstra` no es óptimo en pgRouting 4.0.0:** costo mayor que Dijkstra en
  3 de 40 pares con `tiempo_s` (exceso de 0,07% a 3,3%) y 1 de 40 con `longitud_m`
  (7,0%), determinista entre repeticiones. Los mismos pares fallaron en una prueba
  con pgRouting 3.6.1. Dijkstra, A* y GDS coinciden en todos los pares.

### 2026-11-17: escala `m` (Bogotá D. C.), el cruce

- Red: 59.314 nodos, 148.177 aristas, 10.988,4 km; idéntica en ambos motores.
  Proyección en GDS: 1,34 s (casi igual que en `s`: domina un costo fijo).
- Entorno: Neo4j con heap 2G y caché 1G; WSL limitado a 10 GB; archivo de paginación
  de Windows ampliado a 16 a 32 GB (con 2 GB, Docker se caía por falta de memoria confirmada).

Latencia en el servidor, mediana en ms, peso `tiempo_s` (70 pares × 5 repeticiones):

| Motor | Algoritmo | Escala `s` | Escala `m` | `m`, rutas de 0 a 1 km | `m`, rutas de 32 a 64 km |
|:--|:--|--:|--:|--:|--:|
| pgRouting | Dijkstra | 2,1 | 161,0 | 175,2 | 167,7 |
| pgRouting | Dijkstra bidireccional | 2,3 | 160,5 | 173,2 | 164,8 |
| pgRouting | A* | 2,4 | 179,6 | 187,9 | 196,7 |
| Neo4j GDS | Dijkstra | 4 | 12 | 6 | 33 |
| Neo4j GDS | A* | 5 | 22 | 6,5 | 78 |

Lecturas:

- **La ventaja se invierte entre `s` y `m`.** Con 50 veces más aristas, pgRouting pasa
  de 2,1 a 161 ms (unas 77 veces) y GDS de 4 a 12 ms. En `m`, GDS es unas 13 veces
  más rápido en la mediana y unas 5 veces más rápido en las rutas más largas.
- pgRouting tiene un piso de unos 150 ms que no depende de la distancia: es la lectura
  de las 148.177 aristas y la construcción del grafo en cada consulta. GDS, con el grafo
  ya en memoria, crece con la distancia (de 6 a 33 ms).
- A* empeora en ambos motores. En GDS, la heurística en millas náuticas es despreciable
  frente a pesos en segundos o metros, y su costo de cálculo no se compensa. En
  pgRouting, A* además lee cuatro columnas más (x1, y1, x2, y2) en cada consulta.
- `pgr_bdDijkstra` sigue sin ser óptimo: 5 de 70 pares con `tiempo_s` (exceso hasta
  1,9%) y 9 de 70 con `longitud_m` (hasta 5,0%), repartidos en todos los rangos.

### 2026-11-17: escala `l` (Bogotá D. C. + Cundinamarca) y cierre de E1

- Red extraída del PBF de Geofabrik (319 MB, 1,16 millones de vías revisadas, 237 s):
  120.854 nodos, 297.809 aristas, 52.992,9 km; idéntica en ambos motores.
  Proyección en GDS: 1,0 s. Neo4j con heap 4G y caché 2G.
- Overpass no respondió esta región (seis intentos en tres servidores).

Dijkstra, latencia en el servidor, mediana en ms:

| Escala | Aristas | pgRouting | Neo4j GDS | pgRouting / GDS |
|:--|--:|--:|--:|--:|
| `s` | 2.964 | 2,1 | 4 | 0,5 |
| `m` | 148.177 | 161,0 | 12 | 13,4 |
| `l` | 297.809 | 347,8 | 19 | 18,3 |

: Peso `tiempo_s`; con `longitud_m` las razones son 0,7, 16,3 y 17,2.

Escala `l` por rango de distancia en línea recta (Dijkstra, ms):

| Rango (km) | 0 a 1 | 2 a 4 | 8 a 16 | 32 a 64 | 128 a 256 |
|:--|--:|--:|--:|--:|--:|
| pgRouting | 335,9 | 340,3 | 345,6 | 353,8 | 362,4 |
| Neo4j GDS | 2 | 4 | 21 | 36 | 60 |

Lecturas de E1:

- El piso de pgRouting crece en proporción al número de aristas, unos 1,1 a 1,2 ms por
  cada mil aristas (161 ms con 148 mil, 348 ms con 298 mil): leer la tabla y armar el
  grafo en cada consulta domina, y la distancia de la ruta casi no influye.
- En GDS el tiempo depende de la porción del grafo que explora la búsqueda, no del
  tamaño total: las rutas cortas tardan 2 a 6 ms en `m` y en `l`.
- La brecha a favor de GDS pasa de 13 a 18 veces de `m` a `l`.
- A* sigue sin mejorar a Dijkstra; en GDS lo duplica o triplica en rutas largas.
- `pgr_bdDijkstra` no óptimo en `l`: 5 de 90 pares con `tiempo_s` (hasta 1,4%) y
  10 de 90 con `longitud_m` (hasta 1,7%). En total, 33 rutas no óptimas en
  3 escalas, 2 pesos y 2 versiones de pgRouting.

### 2026-11-19: E3 preparado y APOC como tercera estrategia

- `codigo/05_pesos_dinamicos.py` afecta las aristas alrededor del centro de una ruta
  óptima (radios de 0,5, 2 y 5 km) con congestión (×3) o cierre (×10.000) y mide, por
  estrategia, actualización + preparación + consulta hasta obtener la ruta correcta:
  pgRouting (UPDATE y consulta), Neo4j con APOC (SET y `apoc.algo.dijkstra`, que lee
  la base sin proyección), Neo4j con GDS (SET, volver a proyectar y consultar) y GDS
  sin volver a proyectar (resultado obsoleto). Restaura los costos al terminar cada
  escenario. Probado con PostgreSQL real y un Neo4j simulado.
- `04_benchmark.py --apoc` agrega a E1 el Dijkstra de APOC: Neo4j recorriendo su
  almacenamiento nativo sin GDS, que es el nivel "motor puro" de la comparación.

### 2026-11-19: resultados de E3 en la escala `l`

60 escenarios (10 pares de 4 a 32 km × radios de 0,5, 2 y 5 km × congestión o cierre).
Tiempo total hasta una ruta correcta, mediana en ms medida desde el cliente:

| Estrategia | Radio 0,5 km (≈300 aristas) | Radio 2 km (≈5.200) | Radio 5 km (≈24.000) | Correctas |
|:--|--:|--:|--:|--:|
| pgRouting (UPDATE + consulta) | 425 | 536 | 992 | 60 de 60 |
| Neo4j APOC (SET + consulta sobre la base) | 145 | 287 | 775 | 60 de 60 |
| Neo4j GDS (SET + reproyección + consulta) | 153 | 215 | 525 | 60 de 60 |
| Neo4j GDS sin reproyectar | 39 | 105 | 388 | **0 de 60** |

Lecturas:

- **La hipótesis de que pgRouting recuperaría terreno con pesos dinámicos no se
  cumple en esta red.** Volver a proyectar en GDS tarda unos 100 ms en caliente
  (p95 124 ms); el segundo que mostró la primera proyección incluía el arranque en frío.
  La consulta de pgRouting (≈410 ms) sigue dominando.
- El costo de actualizar crece con el número de aristas afectadas en ambos motores:
  con 24.000 aristas, el UPDATE de PostgreSQL tarda ≈570 ms (escribe nuevas versiones
  de fila y mantiene sus índices) y el SET de Neo4j ≈440 ms.
- APOC gana en los cierres pequeños (11 de 20 escenarios de 0,5 km), porque no paga
  la reproyección; GDS gana en los radios de 2 y 5 km (31 de 40). pgRouting ganó 1 de 60.
- **GDS sin reproyectar devuelve rutas con costos viejos sin advertirlo:** subestima el
  costo real entre 5% y 48% en congestión y hasta casi 100% en cierres, es decir,
  recomienda pasar por vías cerradas. La proyección es una copia, no una vista.
- Precaución metodológica: con cierres de 5 km, el origen o el destino suelen quedar
  dentro de la zona cerrada y la ruta se ve obligada a cruzarla (aumento mediano del
  costo de ×525). Para el informe conviene separar esos escenarios.

### 2026-11-20: E2 (isócronas) y E1 con APOC en la escala `l`

**E2**, 10 orígenes al azar × 10, 20 y 30 min × 3 repeticiones. Mediana en ms desde el
cliente, hasta tener el polígono:

| Motor | 10 min | 20 min | 30 min | Nodos coinciden |
|:--|--:|--:|--:|--:|
| pgRouting (`pgr_drivingDistance` + `ST_ConcaveHull`) | 629 | 816 | 1.117 | Referencia |
| Neo4j GDS Dijkstra + polígono en el cliente | 3.455 | 4.132 | 4.446 | 84 de 90 |
| Neo4j GDS Delta-Stepping + polígono en el cliente | 34.327 | 38.767 | 37.689 | 84 de 90 |

- **pgRouting gana con claridad (entre 4 y 5,5 veces frente a GDS Dijkstra).**
  `pgr_drivingDistance` detiene la búsqueda en el umbral; los algoritmos de una sola
  fuente de GDS no tienen umbral y recorren toda la red alcanzable antes de filtrar,
  por lo que tardan casi lo mismo (≈3,3 s en el servidor) con cualquier umbral.
- Neo4j no construye polígonos ni calcula áreas: el cliente lo hace (15 a 47 ms con
  shapely). Con la misma operación de GEOS, las áreas coinciden exactamente con PostGIS.
- Delta-Stepping es unas 10 veces más lento que Dijkstra con su configuración por
  defecto (`delta` = 2,0, muy pequeño frente a pesos en segundos). No se ajustó.
- Las 6 discrepancias son 2 isócronas en las que GDS incluye **un nodo más** que
  pgRouting (37.623 frente a 37.622 y 61.525 frente a 61.524): un nodo en el borde
  del umbral, probablemente por redondeo al sumar costos en distinto orden. El área no
  cambia.

**E1 con APOC** (Neo4j recorriendo su almacenamiento, sin proyección), Dijkstra,
mediana en el servidor (ms):

| Rango (km) | 0 a 1 | 2 a 4 | 8 a 16 | 32 a 64 | 64 a 128 | 128 a 256 | Todos |
|:--|--:|--:|--:|--:|--:|--:|--:|
| pgRouting | 376,7 | 374,1 | 394,7 | 403,0 | 398,8 | 420,2 | 386,8 |
| Neo4j APOC | 3,0 | 13,5 | 176,0 | 351,5 | 603,5 | 813,0 | 109,5 |
| Neo4j GDS | 3,0 | 5,0 | 23,0 | 36,5 | 51,5 | 64,0 | 18,0 |

- Los tres niveles de la comparación: la adyacencia nativa de Neo4j (APOC) es tan
  rápida como GDS en rutas cortas y unas 125 veces más rápida que pgRouting, pero crece
  mucho con la distancia y pierde frente a pgRouting desde unos 64 km. La proyección en
  memoria de GDS mantiene la ventaja en todo el rango. APOC acertó en los 90 pares.

### 2026-11-23: integración del caso Alto Suárez

- Se unió la rama `caso-alto-suarez` (red IGAC 1:25.000 con velocidades del INVIAS,
  E1 a E5 en el Alto Suárez, taller con la mitad rural y diapositivas) y su contenido
  se integró en el informe principal. Los resultados del caso están en
  `caso_alto_suarez/README.md`.
- Se retiraron del repositorio las páginas HTML compiladas; se generan con
  `quarto render` en `_salida/`.
- Resumen, introducción y marco teórico del informe de avance pasados al informe
  principal.
- Pendientes: probar Neo4j Spatial en E5; guardar el registro de PostgreSQL de la caída
  con 32 clientes y repetir la prueba en el equipo A; redactar las conclusiones.

### 2026-11-24: Neo4j Spatial en E5 y registro de la caída de E4

- E5 se repitió con el complemento Neo4j Spatial 5.26.0 (`codigo/10_neo4j_spatial.py`):
  encuentra los mismos 2.606 extremos sin nodo que PostGIS, unas 4.500 veces más lento,
  pero no valida ni parte las líneas, no admite EPSG:9377 y sus distancias suponen grados.
- El registro de PostgreSQL con los fallos `signal 11` de E4 quedó en
  `resultados/e4_registro_postgresql.txt`.

### 2026-11-30: E6 (perfil de recursos) en la escala `l`

- Neo4j con heap 2G y caché 512m. Con 4G y 2G, tras horas sin uso, la máquina virtual
  de Docker tenía 2,2 GB en intercambio y GDS leía hasta 1,5 GB de disco durante la
  carga; con la memoria ajustada, el intercambio se mantuvo en unos 110 MB.
- En caliente: pgRouting 2,35 consultas/s y ≈400 ms de CPU por consulta; GDS 24,2 y
  46 ms; APOC 2,65 y 377 ms. Memoria: PostgreSQL ≈441 MB, Neo4j ≈3,1 GB (`docker stats` la da en MiB: 420 y 2.931).
- En frío: pgRouting lee 234,5 MB de disco; GDS 49 MB al proyectar (2,4 s) y 3 MB en la
  carga; APOC 38 MB.

### 2026-11-30: E4 repetido en el equipo A

- Alto Suárez cargado en la base `bde_alto_suarez` (para conservar la escala `l` en
  `bde_tema04`) y en Neo4j; dos corridas con `--equipo a --repeticiones 2`.
- Sin errores ni fallos `signal 11` con 32 clientes: el fallo del equipo B es intermitente
  o depende del entorno.
- GDS supera a pgRouting en todos los niveles (1,8 veces con 1 cliente, 1,1 desde 16);
  ambos se estabilizan cerca de 460 a 515 consultas/s, con el procesador saturado.

### 2026-12-06: E6 (perfil de recursos) en el Alto Suárez, equipo B

- Neo4j con los valores por defecto del proyecto (heap 1G y caché 512m); 20 s de carga
  por estrategia, en caliente y con `--frio`.
- En caliente: pgRouting 183,2 consultas/s y 4,3 ms de CPU por consulta; GDS 381,4 y
  3,2 ms; APOC 270,7 y 3,4 ms. Memoria: PostgreSQL ≈106 MB, Neo4j ≈1,4 a 1,5 GB (en MiB: 101 y 1.349 a 1.444).
- En frío: pgRouting lee 28,6 MB de disco (la tabla de aristas ocupa 28,1 MB); GDS 14 MB
  al proyectar (1,1 s) y nada en la carga; APOC 5 MB.
- La diferencia de CPU entre motores casi desaparece en la red pequeña (1,4 veces frente
  a 8,6 en `l`); la de memoria se mantiene. Figura: `figuras/e6_recursos_alto_suarez.png`.

### 2026-12-06: diagnóstico del fallo de E4 en el equipo B

- La consulta de E4 con `pgbench` dentro del contenedor, 60 s por nivel: 16 y 20 clientes sin
  fallas (más de 210.000 consultas); 24, 32 y 48 clientes, PostgreSQL se reinicia en segundos.
  El equipo B tiene 20 núcleos. Con 16 clientes y 8 procesos ajenos ocupando el procesador
  también falla: la condición es tener más procesos activos que núcleos.
- En siete volcados de memoria (gdb, símbolos de PostgreSQL 18.1 y pgRouting 4.0.0), seis caen
  al leer la columna `id` de una fila; el registro del procesador no coincide con la memoria de
  la que se acaba de copiar. No es un error de lógica de pgRouting; está en el entorno del
  equipo B (WSL 3.0.5, núcleo 6.18.58.1, Intel Core Ultra 7 265K), sin identificar la capa.
- Cambiar la reserva de memoria de glibc no lo evita. Detalle en
  `resultados/e4_diagnostico_equipo_b.txt`.

## Entrega

La entrega es en Classroom50, según la guía del profesor. El repositorio de la tarea
se crea vacío y admite grupos de hasta dos integrantes.

1. **Un solo integrante** acepta la tarea en el enlace de Classroom50, crea el grupo,
   agrega al otro integrante y copia la URL del repositorio asignado. El otro
   integrante no acepta el enlace por su cuenta.
2. Desde la carpeta del tema, con todo al día:

   ```bash
   git pull
   git status
   git branch -M main
   git remote add classroom <URL-del-repositorio-asignado>
   git push -u classroom --all
   git push classroom --tags
   git branch --set-upstream-to=origin/main main
   ```

   El último comando devuelve el seguimiento de `main` a GitHub (`origin`), para que
   `git pull` y `git push` sigan trabajando contra el repositorio del equipo.

3. **Cada push a `main` en Classroom50 actualiza la entrega.** Se sigue trabajando en
   `origin`, y quien tenga configurado el remoto `classroom` sincroniza al terminar
   cada sesión:

   ```bash
   git pull
   git push classroom main
   ```

## Cronograma

| Semana | Meta | Estado |
|:--|:--|:-:|
| 10 | Entorno funcionando, red `s` en los dos motores, un camino mínimo en cada uno (avance) | ✔ |
| 11 | Escalas `m` y `l`, E1 y E2 | ✔ |
| 12 | E3, E4, E5 y caso del Alto Suárez | ✔ |
| 13 | E6, informe, diapositivas y taller | ✔ |
| 14 | Sesión 14B (lunes 7 de diciembre de 2026) | |

## Reglas de trabajo

- Un *commit* por avance pequeño, con mensaje descriptivo. La rúbrica penaliza la entrega en un único *commit*.
- El caso del Alto Suárez se desarrolló en la rama `caso-alto-suarez` y se integró a `main`; los ajustes posteriores se suben a `main`.
- Etiquetas de bloque en `kebab-case` con prefijos `setup-`, `docker-`, `ddl-`, `dml-`, `query-`, `audit-`, `export-`.
- Encabezados en *Sentence case*, redacción impersonal y una línea en blanco antes de listas, tablas y bloques de código.
