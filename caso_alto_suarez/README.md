# Caso de estudio rural: red vial del Alto Suárez

Esta carpeta reúne lo que se tiene para incorporar al proyecto un segundo escenario de análisis: una red vial rural y extensa, la de la unidad hidrográfica (UH) Río Alto Suárez, entre Ubaté, Chiquinquirá y Ráquira. La propuesta es que el proyecto compare los dos motores en dos contextos opuestos: una zona urbana muy pequeña con muchas aristas por kilómetro cuadrado (Chapinero, escala `s`) y una zona rural muy grande con pocas aristas por kilómetro cuadrado (Alto Suárez).

La red de Bogotá completa (escala `m`) no se usa en esta propuesta. Con 148.177 aristas exigió ampliar la memoria de Docker y la memoria virtual de Windows, lo que pone en riesgo el taller en los equipos de la cohorte. La red del Alto Suárez carga con la configuración de memoria por defecto.

## Contenido

| Ruta | Descripción |
|:--|:--|
| `datos/vias/Vias_clip_uh.*` | Red vial 1:25.000 recortada al límite de la UH |
| `datos/sedes/Puntos_Sede.*` | Sedes de Ubaté, Chiquinquirá y Ráquira, usadas como orígenes de rutas e isócronas |
| `datos/limite/Limite_UH.*` | Límite de la UH Río Alto Suárez (código 2401-01) |
| `codigo/00_diagnostico_topologia.py` | Diagnóstico de conectividad de la red, antes y después de partir los tramos en los cruces |
| `resultados/diagnostico_topologia.json` | Salida del diagnóstico |
| `figuras/vias_25k_area_estudio.png` | Mapa de la red por tipo de vía, con las tres sedes |

El diagnóstico se ejecuta desde esta carpeta con `python codigo/00_diagnostico_topologia.py`. Requiere `geopandas`, `shapely` y `numpy`, que ya están en el entorno del proyecto.

## Fuente de los datos

La red vial proviene de la base de datos vectorial básica escala 1:25.000 del Instituto Geográfico Agustín Codazzi (IGAC), publicada en Colombia en Mapas con licencia CC BY 4.0. La capa fue consolidada por planchas para la cuenca de los ríos Ubaté y Suárez y luego recortada al límite de la UH. Conserva el modelo de datos del IGAC: tipo de vía (`TIPO_VIA`), estado de la superficie, número de carriles y accesibilidad. El sistema de referencia de origen es MAGNA-SIRGAS Bogotá (EPSG:3116); todo el análisis se hace en MAGNA-SIRGAS Origen Nacional (EPSG:9377).

El servicio REST de la base 1:25.000 no publica la capa de vías, y la base 1:100.000 solo tiene 174 tramos en el área. Por eso se trabaja con la capa consolidada por planchas.

## Lo que ya se encontró en la red

### Tamaño y composición

La UH cubre 1.926 km² y la red suma 10.133 tramos y 7.336 km. La mayor parte corresponde a vías de menor jerarquía:

| TIPO_VIA | Longitud (km) |
|:-:|--:|
| 1 | 179 |
| 2 | 92 |
| 3 | 35 |
| 4 | 469 |
| 5 | 1.317 |
| 6 | 825 |
| 7 | 4.419 |

: Longitud de la red por tipo de vía {#tbl-km-tipo-via}

### Integridad topológica

La red tal como viene no sirve para rutear. Los tramos se tocan en los cruces, pero en la mayoría de casos el extremo de un tramo cae sobre el interior de otro, sin que ese otro tramo tenga un vértice en el cruce. Al unir los tramos solo por sus extremos, la red queda partida en miles de fragmentos. Después de partir los tramos en todos los puntos donde se tocan (lo que hace `ST_Node` en PostGIS), la red queda conectada casi por completo:

| Indicador | Red tal como viene | Red partida en los cruces |
|:--|--:|--:|
| Tramos | 10.133 | 20.645 |
| Nodos | 17.348 | 17.348 |
| Extremos colgantes (nodos de grado 1) | 15.456 | 5.497 |
| Componentes conexas | 7.231 | 486 |
| Componente principal | | 16.035 nodos, 19.797 tramos y 7.085 km (97% de la red) |

: Conectividad de la red antes y después de partir los tramos en los cruces {#tbl-topologia-red}

El número de nodos no cambia, debido a que cada cruce ya existía como extremo de alguno de los tramos que llegan a él. Lo que faltaba era que el tramo atravesado también se cortara en ese punto. Los extremos colgantes que quedan corresponden a caminos sin salida y a vías cortadas por el límite de la UH.

Las tres sedes quedan en la componente principal, a menos de 170 m de una vía (Ráquira a 0,5 m, Chiquinquirá a 83 m y Ubaté a 170 m), por lo que las rutas entre sedes y las isócronas desde cada sede se pueden resolver sobre esta red.

Este resultado es material directo para el experimento E5 y para la segunda pregunta orientadora. PostGIS tiene las herramientas para detectar y corregir estos errores antes de construir el grafo. En Neo4j el grafo se carga ya armado, y el motor no tiene cómo saber que dos tramos debían estar unidos.

![Red vial 1:25.000 de la UH Río Alto Suárez por tipo de vía, con las tres sedes](figuras/vias_25k_area_estudio.png){#fig-red-alto-suarez}

## Contraste entre la zona urbana y la zona rural

| Indicador | Chapinero (escala `s`) | Alto Suárez |
|:--|--:|--:|
| Área aproximada (km²) | 38 | 1.926 |
| Longitud de red (km) | 277,6 | 7.336 |
| Aristas | 2.964 arcos dirigidos | 20.645 tramos, unos 41.300 arcos dirigidos |
| Aristas por km² | unas 78 | unas 21 (en arcos dirigidos) |
| Km de vía por km² | 7,3 | 3,8 |
| Longitud de las rutas | Pocos kilómetros | Decenas de kilómetros |

: Contraste entre la red urbana y la red rural {#tbl-urbano-rural}

El área de Chapinero es aproximada y debe confirmarse con el polígono de OSM usado en la descarga. El conteo de arcos dirigidos del Alto Suárez supone que todas las vías son de doble sentido, porque la capa del IGAC no registra sentido de circulación; así se compara en la misma unidad que las aristas de OSM.

El contraste es interesante por tres razones:

1. **Tamaño del grafo.** Con unos 41.300 arcos, la red rural queda entre la escala `s` (2.964) y la escala `m` (148.177). En las mediciones de la escala `s` ganó pgRouting y en la `m` ganó Neo4j GDS, de modo que la red rural permite ubicar en qué tamaño ocurre el cruce, con datos reales y sin exigir más memoria.
2. **Longitud de las rutas.** En la escala `m` el tiempo de GDS creció con la distancia de la ruta (de 6 a 33 ms), mientras que el de pgRouting se mantuvo casi constante. En la red rural las rutas entre sedes recorren decenas de kilómetros y muchos tramos, lo que pone a prueba justamente ese comportamiento.
3. **Densidad y forma de la red.** La red urbana es una malla densa con muchos caminos alternativos. La rural es extensa, ramificada y con muchos caminos sin salida. Los algoritmos exploran el grafo de forma distinta en cada caso, y A* podría comportarse diferente que en la ciudad.

## Acople con el código existente

La red del Alto Suárez entra al flujo actual sin cambiar la lógica de los guiones de carga ni del benchmark:

1. Un guion nuevo, `codigo/01b_preparar_red_igac.py`, partirá los tramos en los cruces, conservará la componente principal, asignará la velocidad por `TIPO_VIA` y exportará `nodos.csv`, `aristas.csv` y `metadatos.json` con el mismo formato que produce `01_descargar_red_osm.py`. Cada tramo se exportará como dos arcos, uno por sentido.
2. Los guiones `02_cargar_postgis.sql`, `03_cargar_neo4j.cypher` y `04_benchmark.py` se usan tal como están. En PostGIS se propone agregar la geometría en EPSG:9377 con `ST_Transform`, para las mediciones métricas de E5.
3. Las tres sedes se agregan como orígenes fijos para las isócronas (E2) y para el caso de cierre de vía (E3).

## Pendientes

1. Definir con el dominio del IGAC la velocidad de cada `TIPO_VIA` para calcular el tiempo de recorrido.
2. Construir `01b_preparar_red_igac.py` y cargar la red en los dos motores.
3. Repetir el experimento E1 en la red rural y compararlo con la escala `s`.
4. Isócronas de 30, 60 y 90 minutos desde cada sede (E2) y cierre de una vía principal (E3).
5. Confirmar el área de Chapinero para la tabla de contraste.
