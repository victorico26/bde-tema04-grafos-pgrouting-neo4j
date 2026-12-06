# Tema 04: Neo4j Spatial frente a pgRouting

Espacio de trabajo del Equipo 04 para el proyecto final de Bases de datos espaciales.
Sesión 14B (semana 14): 30 min de exposición, 60 min de taller guiado, 15 min de debate.

## Contenido de la carpeta

| Archivo | Para qué sirve | Entregable oficial |
|:--|:--|:-:|
| `04_informe_grafos_pgrouting_neo4j.qmd` | Reporte científico (capítulo del libro) | Sí |
| `04_slides_grafos_pgrouting_neo4j.qmd` | Diapositivas RevealJS del Bloque 1 | Sí |
| `04_taller_grafos_pgrouting_neo4j.qmd` | Guía del laboratorio del Bloque 2 | Sí |
| `taller/datos/` | Red de Chapinero (nodos, aristas y metadatos) para el taller | Apoyo |
| `references.bib` | Bibliografía en BibTeX | Sí |
| `requirements.txt` | Dependencias de Python del proyecto | Apoyo |
| `docker-compose.neo4j.yml` | Servicio de Neo4j que se suma al compose del curso | Apoyo |
| `codigo/01_descargar_red_osm.py` | Descarga la red vial de OSM y la exporta a CSV | Apoyo |
| `codigo/02_cargar_postgis.sql` | Carga los CSV en PostgreSQL/PostGIS | Apoyo |
| `codigo/03_cargar_neo4j.cypher` | Carga los mismos CSV en Neo4j y proyecta el grafo | Apoyo |
| `codigo/04_benchmark.py` | E1: latencias de camino mínimo (Dijkstra, Dijkstra bidireccional, A*) en ambos motores | Apoyo |
| `codigo/05_pesos_dinamicos.py` | E3: tiempo hasta una ruta correcta tras congestión o cierre de vías | Apoyo |
| `codigo/06_isocronas.py` | E2: isócronas (nodos alcanzados, polígono y área) en ambos motores | Apoyo |
| `codigo/11_perfil_recursos.py` | E6: CPU, memoria y disco por motor, y planes de ejecución | Apoyo |
| `codigo/12_empaquetar_taller.py` | Arma `_salida/taller_tema04.zip`, el paquete del taller que se envía a los asistentes | Apoyo |
| `codigo/07_figuras.py` | Genera las figuras del informe a partir de `resultados/` | Apoyo |
| `resultados/` | CSV de cada experimento y resumen de las redes (`redes.csv`) | Apoyo |
| `figuras/` | Figuras del informe, generadas por `07_figuras.py` | Apoyo |
| `data_heavy/` | Datos descargados, caché de OSM y extracto PBF (ignorado por Git) | No se versiona |

La carpeta de código se llama `codigo/` y no `scripts/` porque el `.gitignore`
del curso excluye cualquier carpeta `scripts/`. Por la misma regla, todo lo que
quede en `data_heavy/` no se sube al repositorio.

## Idea central del proyecto

Ambos motores reciben **exactamente el mismo grafo** (los mismos CSV de nodos y
aristas), de modo que cualquier diferencia medida se debe al motor y no a los datos.

La comparación se hace en tres niveles:

1. **Motor puro:** CTE recursiva en SQL frente a un recorrido en Cypher.
2. **Librería de grafos:** pgRouting frente a Graph Data Science (GDS).
3. **Costo de preparación:** pgRouting arma el grafo en cada consulta; GDS lo
   proyecta una vez en memoria y debe reproyectar si cambian los pesos.

## Experimentos

| Código | Experimento | Estado |
|:--|:--|:--|
| E1 | Camino mínimo (Dijkstra, A*) por rangos de distancia | Completo en las tres escalas |
| E2 | Isócronas | Medido en `l` y en el Alto Suárez (desde las sedes) |
| E3 | Pesos dinámicos (cierres y congestión) | Medido en `l` y en el Alto Suárez |
| E4 | Concurrencia (1, 4, 16, 32 clientes) | Medido en el Alto Suárez, equipos A y B (`09_concurrencia.py`) |
| E5 | Precisión métrica e integridad topológica frente a OGC | Medido en el Alto Suárez y Chapinero (`08_precision_topologia.py`) y con Neo4j Spatial (`10_neo4j_spatial.py`) |
| E6 | Perfil de recursos (CPU, memoria, disco) y planes de ejecución | Medido en `l` (equipo A) y en el Alto Suárez (equipo B), en caliente y en frío |

## Bitácora de resultados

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

| Motor | Algoritmo | Servidor 0–1 km | Servidor 4–8 km | Cliente (todos) |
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
- Sobrecosto cliente–servidor: unos 1,5 ms en pgRouting y unos 3 ms en Neo4j.
- **`pgr_bdDijkstra` no es óptimo en pgRouting 4.0.0:** costo mayor que Dijkstra en
  3 de 40 pares con `tiempo_s` (exceso de 0,07 % a 3,3 %) y 1 de 40 con `longitud_m`
  (7,0 %), determinista entre repeticiones. Los mismos pares fallaron en una prueba
  con pgRouting 3.6.1. Dijkstra, A* y GDS coinciden en todos los pares.

## Primeros pasos

Todos los comandos se ejecutan desde la terminal integrada de Visual Studio Code.

1. Levantar Neo4j junto al entorno del curso, desde la raíz del repositorio:

   ```bash
   docker compose -f docker-compose.yml -f proyectos/tema_04_grafos_pgrouting_neo4j/docker-compose.neo4j.yml up -d neo4j
   ```

2. Comprobar que pgRouting existe en la base del curso y anotar la versión:

   ```bash
   psql -h localhost -p 5434 -U profe_unal -d sig_db_unal -c "CREATE EXTENSION IF NOT EXISTS pgrouting; SELECT pgr_version();"
   ```

3. Crear el entorno virtual del proyecto (una sola vez) y descargar la red pequeña
   (escala `s`), desde la carpeta del tema:

   ```bash
   python -m venv .venv
   .venv\Scripts\Activate.ps1      # Linux o macOS: source .venv/bin/activate
   pip install -r requirements.txt
   python codigo/01_descargar_red_osm.py --escala s
   ```

4. Cargar en PostgreSQL/PostGIS:

   ```bash
   psql -h localhost -p 5434 -U profe_unal -d sig_db_unal -c "CREATE DATABASE bde_tema04;"
   psql -h localhost -p 5434 -U profe_unal -d bde_tema04 -f codigo/02_cargar_postgis.sql
   ```

5. Cargar en Neo4j:

   ```bash
   docker cp codigo/03_cargar_neo4j.cypher contenedor_neo4j_tema04:/tmp/03_cargar_neo4j.cypher
   docker exec contenedor_neo4j_tema04 cypher-shell -u neo4j -p geomatica2025 -f /tmp/03_cargar_neo4j.cypher
   ```

6. Medir:

   ```bash
   python codigo/04_benchmark.py --escala s
   python codigo/04_benchmark.py --escala s --peso longitud_m
   ```

### 2026-11-17: escala `m` (Bogotá D. C.), el cruce

- Red: 59.314 nodos, 148.177 aristas, 10.988,4 km; idéntica en ambos motores.
  Proyección en GDS: 1,34 s (casi igual que en `s`: domina un costo fijo).
- Entorno: Neo4j con heap 2G y caché 1G; WSL limitado a 10 GB; archivo de paginación
  de Windows ampliado a 16–32 GB (con 2 GB, Docker se caía por falta de memoria confirmada).

Latencia en el servidor, mediana en ms, peso `tiempo_s` (70 pares × 5 repeticiones):

| Motor | Algoritmo | Escala `s` | Escala `m` | `m`, rutas 0–1 km | `m`, rutas 32–64 km |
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
  1,9 %) y 9 de 70 con `longitud_m` (hasta 5,0 %), repartidos en todos los rangos.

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

| Rango (km) | 0–1 | 2–4 | 8–16 | 32–64 | 128–256 |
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
- `pgr_bdDijkstra` no óptimo en `l`: 5 de 90 pares con `tiempo_s` (hasta 1,4 %) y
  10 de 90 con `longitud_m` (hasta 1,7 %). En total, 33 rutas no óptimas en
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
  costo real entre 5 % y 48 % en congestión y hasta casi 100 % en cierres, es decir,
  recomienda pasar por vías cerradas. La proyección es una copia, no una vista.
- Precaución metodológica: con cierres de 5 km, el origen o el destino suelen quedar
  dentro de la zona cerrada y la ruta se ve obligada a cruzarla (aumento mediano del
  costo de ×525). Para el informe conviene separar esos escenarios.

### 2026-11-20: E2 (isócronas) y E1 con APOC en la escala `l`

**E2**, 10 orígenes al azar × 10, 20 y 30 min × 3 repeticiones. Mediana en ms desde el
cliente, hasta tener el polígono:

| Motor | 10 min | 20 min | 30 min | Nodos coinciden |
|:--|--:|--:|--:|--:|
| pgRouting (`pgr_drivingDistance` + `ST_ConcaveHull`) | 629 | 816 | 1.117 | — |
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

| Rango (km) | 0–1 | 2–4 | 8–16 | 32–64 | 64–128 | 128–256 | Todos |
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
  46 ms; APOC 2,65 y 377 ms. Memoria: PostgreSQL ≈420 MiB, Neo4j ≈2,9 GB.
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
  3,2 ms; APOC 270,7 y 3,4 ms. Memoria: PostgreSQL ≈100 MiB, Neo4j ≈1,3 a 1,4 GB.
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

## Pendientes por confirmar

- [ ] Con el profesor: fecha exacta de la sesión 14B y del avance de la semana 10.
- [x] Con el profesor: la entrega es en Classroom50 (ver sección *Entrega*).
- [x] Versión de pgRouting del contenedor `postgis_unal:v1.12`: 4.0.0 (PostgreSQL 18.1).
- [ ] Que el primer arranque de Neo4j descargue GDS y APOC sin errores (`docker logs contenedor_neo4j_tema04`).
- [x] Región de las tres escalas: Chapinero ⊂ Bogotá D. C. ⊂ Bogotá D. C. + Cundinamarca.
- [ ] Soporte de CRS en los puntos nativos de Neo4j frente a EPSG:9377.
- [ ] Unidades de la heurística de A* en GDS (millas náuticas según la documentación).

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

## Reparto sugerido para dos personas

| Frente | Integrante A | Integrante B |
|:--|:--|:--|
| Motor | PostgreSQL/PostGIS y pgRouting | Neo4j, GDS y plugin Spatial |
| Experimentos | E1 y E2 en pgRouting, E4 | E1 y E2 en Neo4j, E3 |
| Informe | Marco relacional, diseño experimental, resultados | Marco de grafos, E5, discusión |
| Sesión | Conduce el taller en PostGIS | Conduce el taller en Neo4j |
| Compartido | Datos, benchmark, diapositivas y ensayo cronometrado | |

## Cronograma

| Semana | Meta |
|:--|:--|
| 10 | Entorno funcionando, red `s` en ambos motores, un camino mínimo en cada uno (avance) ✔ |
| 11 | Escalas `m` y `l` ✔, E1 ✔ y E2 completos |
| 12 | E3, E4, E5 y gráficas |
| 13 | Informe, diapositivas y ensayo del taller |
| 14 | Sesión 14B |

## Reglas de trabajo

- Un *commit* por avance pequeño, con mensaje descriptivo. La rúbrica penaliza la entrega en un único *commit*.
- Cada integrante trabaja en su rama y se integra por *pull request* al otro.
- Etiquetas de bloque en `kebab-case` con prefijos `setup-`, `docker-`, `ddl-`, `dml-`, `query-`, `audit-`, `export-`.
- Encabezados en *Sentence case*, redacción impersonal y una línea en blanco antes de listas, tablas y bloques de código.
