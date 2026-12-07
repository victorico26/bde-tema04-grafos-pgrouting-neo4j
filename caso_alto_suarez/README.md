# Caso de estudio rural: red vial del Alto Suárez

Esta carpeta contiene el segundo escenario de análisis del proyecto, correspondiente a la red vial de la unidad hidrográfica (UH) Río Alto Suárez, entre los municipios de Ubaté, Chiquinquirá y Ráquira. El propósito es comparar los dos motores en dos contextos opuestos: una zona urbana pequeña y densa, con muchos arcos por kilómetro cuadrado (Chapinero, escala `s`), y una zona rural extensa, con pocos arcos por kilómetro cuadrado (Alto Suárez).

En el informe se utilizan las tres escalas de OpenStreetMap (Chapinero, Bogotá D. C. y Bogotá D. C. con Cundinamarca) para evaluar el cambio en el rendimiento según el tamaño de la red, y el Alto Suárez para el contraste entre la zona urbana y la rural y para el análisis de topología. En el taller se utilizan únicamente Chapinero y el Alto Suárez, teniendo en cuenta que la red de Bogotá, con 148.177 arcos, exigió ampliar la memoria de Docker y la memoria virtual de Windows, mientras que la red del Alto Suárez carga con la configuración por defecto.

## Términos

En este documento se entiende por **nodo** un cruce, o el inicio o el final de una vía, siendo el único punto donde una ruta puede pasar de una vía a otra. Un **tramo** (o arista) es el segmento de vía entre dos nodos, sin sentido de circulación, y un **arco** es un tramo con sentido, desde un nodo origen (`source`) hasta un nodo destino (`target`), con un costo asociado. En la capa original del IGAC se denomina tramo a cada línea, aunque atraviese cruces sin cortarse; después de partir la red en los cruces, cada tramo va de un nodo al siguiente.

Los nombres de archivos y tablas provienen del flujo común del proyecto y se conservan para no modificar los guiones de carga ni el benchmark. En consecuencia, `aristas.csv`, la tabla `red.aristas` y la relación `:TRAMO` de Neo4j almacenan arcos, una fila o relación por sentido, de tal forma que los 9.626 arcos del Alto Suárez corresponden a 4.813 tramos.

## Contenido

| Ruta | Descripción |
|:--|:--|
| `datos/vias/Vias_clip_uh.*` | Red vial 1:25.000 recortada al límite de la UH |
| `datos/sedes/Puntos_Sede.*` | Sedes de Ubaté, Chiquinquirá y Ráquira |
| `datos/limite/Limite_UH.*` | Límite de la UH Río Alto Suárez (código 2401-01) |
| `codigo/00_diagnostico_topologia.py` | Diagnóstico de conectividad de la red completa |
| `codigo/02_analisis_bddijkstra.py` | Análisis del resultado de Dijkstra bidireccional de pgRouting |
| `../codigo/01b_preparar_red_igac.py` | Preparación de la red vehicular y exportación a los CSV del flujo común |
| `../codigo/08_precision_topologia.py` | E5: integridad topológica, precisión métrica y sistemas de referencia |
| `../codigo/09_concurrencia.py` | E4: consultas por segundo y latencia con varios clientes simultáneos |
| `../codigo/10_neo4j_spatial.py` | E5 con el complemento Neo4j Spatial |
| `resultados/` | Salidas en formato JSON del diagnóstico, del análisis de Dijkstra bidireccional y de E5 |
| `figuras/` | Mapas y gráficas de cada sección |

## Fuente de los datos

La red vial proviene de la base de datos vectorial básica escala 1:25.000 del Instituto Geográfico Agustín Codazzi (IGAC), publicada en Colombia en Mapas con licencia CC BY 4.0. La capa fue consolidada por planchas para la cuenca de los ríos Ubaté y Suárez y posteriormente recortada al límite de la UH, conservando el modelo de datos del IGAC: tipo de vía (`TIPO_VIA`), estado de la superficie, número de carriles y accesibilidad. El sistema de referencia de origen es MAGNA-SIRGAS Bogotá (EPSG:3116) y las longitudes se calculan en MAGNA-SIRGAS Origen Nacional (EPSG:9377). Se trabaja con la capa consolidada por planchas, debido a que el servicio REST de la base 1:25.000 no publica la capa de vías y la base 1:100.000 solo tiene 174 tramos en el área.

## Diagnóstico de la red

La UH cubre 1.926 km² y la red suma 10.133 tramos y 7.336 km, en su mayoría vías de menor jerarquía.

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

![Red vial 1:25.000 de la UH Río Alto Suárez por tipo de vía, con las tres sedes](figuras/vias_25k_area_estudio.png){#fig-red-alto-suarez}

La red tal como se descarga no permite calcular rutas. Los tramos se tocan en los cruces, sin embargo, en la mayoría de los casos el extremo de un tramo cae sobre el interior de otro, sin que este último tenga un vértice en el cruce. Al unir los tramos solo por sus extremos, la red queda dividida en miles de fragmentos. Después de partir los tramos en todos los puntos donde se tocan, operación que en PostGIS realiza `ST_Node`, la red queda conectada casi por completo.

| Indicador | Red tal como viene | Red partida en los cruces |
|:--|--:|--:|
| Tramos | 10.133 | 20.645 |
| Nodos | 17.348 | 17.348 |
| Extremos colgantes (nodos de grado 1) | 15.456 | 5.497 |
| Componentes conexas | 7.231 | 486 |
| Componente principal | | 16.035 nodos, 19.797 tramos y 7.085 km (97% de la red) |

: Conectividad de la red completa antes y después de partir los tramos en los cruces {#tbl-topologia-red}

El número de nodos se mantiene, debido a que cada cruce ya existía como extremo de alguno de los tramos que llegan a él; lo que faltaba era cortar el tramo atravesado en ese punto. Los extremos colgantes restantes corresponden a caminos sin salida y a vías cortadas por el límite de la UH.

## Red vehicular y velocidades

Para el ruteo se toman las vías vehiculares, TIPO_VIA 1 a 6. Los caminos y senderos (TIPO_VIA 7) se excluyen, teniendo en cuenta que el IGAC los clasifica como vías para peatones y animales, y aunque en algunos casos pueda transitar un vehículo, la capa no permite identificarlos.

La velocidad de cada tipo de vía corresponde a la velocidad de diseño de la Tabla 2.1 del Manual de Diseño Geométrico de Carreteras del INVIAS (2008), definida según la categoría de la carretera y el tipo de terreno. Dado que el IGAC clasifica las vías por superficie y ancho, y el INVIAS por su función, se estableció una equivalencia entre las dos clasificaciones con valores conservadores, considerando que el área combina valles planos y terreno montañoso.

| TIPO_VIA | Descripción IGAC | Equivalencia INVIAS | Velocidad (km/h) |
|:-:|:--|:--|:-:|
| 1 | Pavimentada, dos o más carriles | Primaria de una calzada o secundaria | 60 |
| 2 | Sin pavimentar, dos o más carriles | Secundaria | 40 |
| 3 | Pavimentada angosta | Terciaria | 40 |
| 4 | Sin pavimentar angosta, en afirmado | Terciaria | 30 |
| 5 | Placa huella | Terciaria veredal de bajo tránsito | 20 |
| 6 | Carreteable sin afirmado | No incluida en el manual | 15 |

: Velocidad de diseño por tipo de vía {#tbl-velocidad-tipo-via}

El valor del TIPO_VIA 6 es un supuesto, ya que el manual no contempla vías sin afirmado y su valor mínimo es 20 km/h. La velocidad de diseño es un valor máximo y no la velocidad de circulación, por lo que los tiempos de recorrido son optimistas; sin embargo, esto no afecta la comparación entre motores, porque ambos utilizan los mismos pesos.

Con este filtro la red vehicular suma 2.918 km. Después de partir los tramos en los cruces queda en 204 componentes, y la componente principal tiene 4.226 nodos, 4.813 tramos y 2.658 km (91% de la red vehicular), incluyendo las tres sedes. Se exporta únicamente la componente principal, con el fin de que todo par de nodos tenga ruta, y cada tramo se exporta como dos arcos, uno por sentido, para un total de 9.626 arcos.

![Red vehicular utilizada para el ruteo, por velocidad de diseño](figuras/red_vehicular_velocidad.png){#fig-red-vehicular}

La red pavimentada y en afirmado (TIPO_VIA 1 a 4) no es continua por sí sola, quedando dividida en 27 componentes con cada sede en una distinta. Las vías entre los cascos urbanos se conectan a través de tramos de placa huella o carreteable, todos con accesibilidad solo en tiempo seco.

## Contraste entre la zona urbana y la zona rural

| Indicador | Chapinero (escala `s`) | Alto Suárez |
|:--|--:|--:|
| Área (km²) | 38,5 | 1.926 |
| Longitud de los arcos (km) | 277,6 | 5.315,2 |
| Nodos | 1.530 | 4.226 |
| Arcos | 2.964 | 9.626 |
| Arcos por km² | 77 | 5 |
| Km de arcos por km² | 7,2 | 2,8 |

: Contraste entre la red urbana y la red rural {#tbl-urbano-rural}

El área de Chapinero es la del polígono de la localidad en OpenStreetMap, el mismo de la descarga, y la del Alto Suárez la de la UH. La longitud se cuenta en arcos, es decir, sumando los dos sentidos, como en el informe (en el Alto Suárez son 2.657,6 km de vía). El conteo de arcos del Alto Suárez supone doble sentido en todas las vías, debido a que la capa del IGAC no registra sentido de circulación, y así se compara en la misma unidad que OpenStreetMap, donde cada sentido de circulación es un arco. La red rural tiene cerca de tres veces los arcos de Chapinero en un área cincuenta veces mayor, sus rutas recorren decenas de kilómetros y su forma es extensa y ramificada, mientras que la red urbana es una malla densa con muchas rutas alternativas.

## Camino mínimo (E1)

E1 se ejecutó con `04_benchmark.py`, con los pesos `tiempo_s` y `longitud_m`. Con el fin de que la comparación con la zona urbana no dependa del equipo, Chapinero se midió nuevamente en el mismo equipo que el Alto Suárez, con la etiqueta de escala `s_sebastian` y los datos de `taller/datos`.

| Motor | Algoritmo | Chapinero (2.964 arcos) | Alto Suárez (9.626 arcos) |
|:--|:--|--:|--:|
| pgRouting | Dijkstra | 1,79 | 5,41 |
| pgRouting | Dijkstra bidireccional | 1,78 | 5,49 |
| pgRouting | A* | 1,86 | 5,67 |
| Neo4j GDS | Dijkstra | 2,62 | 4,67 |
| Neo4j GDS | A* | 3,05 | 5,26 |

: Latencia desde el cliente, mediana en ms, con el peso `tiempo_s` {#tbl-e1-urbano-rural}

![Latencia de camino mínimo por distancia en Chapinero y en el Alto Suárez](figuras/e1_chapinero_vs_alto_suarez.png){#fig-e1}

En Chapinero el menor tiempo lo obtiene pgRouting y en el Alto Suárez lo obtiene Neo4j GDS, por lo que el cambio de ventaja ocurre entre unos 3.000 y unos 10.000 arcos. En el servidor, pgRouting pasa de 1,2 a 4,7 ms, casi en proporción al número de arcos, debido a que construye el grafo completo en cada consulta, mientras que GDS pasa de 1 a 3 ms. En el Alto Suárez la distancia entre origen y destino casi no modifica la latencia, aun en rutas de 64 a 128 km en línea recta, a diferencia de Bogotá, donde GDS pasó de 6 a 33 ms entre rutas cortas y largas. Con el peso `longitud_m` se obtiene el mismo comportamiento.

Dijkstra y A* obtienen el mismo costo en los dos motores en todos los pares. Dijkstra bidireccional de pgRouting obtiene un costo mayor en algunos pares (en Chapinero, 3 de 40 con `tiempo_s` y 1 de 40 con `longitud_m`; en el Alto Suárez, 0 de 80 y 3 de 80), coincidiendo con lo encontrado en las escalas de Bogotá.

### Resultado de Dijkstra bidireccional en pgRouting

La diferencia no depende de los datos ni del equipo, sino de la lógica con la que pgRouting define el punto de encuentro de las dos búsquedas y el momento de detenerse (clase `Pgr_bidirectional`). En primer lugar, solo acepta como punto de encuentro un nodo que ya cerraron las dos búsquedas, la que sale del origen y la que sale del destino; si la ruta óptima pasa de una búsqueda a la otra por un arco cuyos extremos cerró cada búsqueda por su lado, el costo de esa ruta no se calcula. En segundo lugar, se detiene cuando aparece un segundo nodo común con un costo mayor que el primero, mientras que en el algoritmo de referencia la búsqueda se detiene cuando la suma de los costos de los dos frentes alcanza el mejor costo encontrado, actualizándolo cada vez que una búsqueda llega a un nodo que la otra ya alcanzó.

![Par 3452 a 3517 del Alto Suárez con peso `longitud_m`: la ruta óptima pasa por el tramo entre los nodos 3505 y 3509, cuyos extremos cerró cada búsqueda por su lado](figuras/bddijkstra_caso.png){#fig-bddijkstra-caso}

El guion `codigo/02_analisis_bddijkstra.py` reproduce la lógica de pgRouting y obtiene el mismo costo que `pgr_bdDijkstra` en los 240 pares medidos en E1, incluidos los que difieren; con el criterio de referencia, el costo es igual al de Dijkstra en todos los pares.

| Red | Peso | Pares no óptimos (de 2.000 al azar) | Exceso mediano | Exceso máximo |
|:--|:--|--:|--:|--:|
| Chapinero | `tiempo_s` | 76 (3,8%) | 2,6% | 17,5% |
| Chapinero | `longitud_m` | 115 (5,8%) | 0,4% | 17,5% |
| Alto Suárez | `tiempo_s` | 12 (0,6%) | 1,8% | 31,9% |
| Alto Suárez | `longitud_m` | 35 (1,8%) | 1,1% | 9,4% |

: Frecuencia de rutas no óptimas con `pgr_bdDijkstra` {#tbl-bddijkstra-frecuencia}

El resultado no óptimo es más frecuente en Chapinero, aunque en el Alto Suárez el exceso máximo es mayor. Una explicación probable es que en la malla urbana existen muchas rutas de costo similar, mientras que en la red rural, más ramificada, la alternativa suele ser un desvío largo.

## Isócronas desde las sedes (E2)

E2 se ejecutó con `06_isocronas.py`, con las tres sedes como orígenes (nodos 1671, 1682 y 3509), umbrales de 30, 60 y 90 minutos y cinco repeticiones. Los umbrales de 10, 20 y 30 minutos utilizados en Bogotá resultan cortos para la red rural, por sus velocidades bajas y distancias largas.

| Sede | Umbral (min) | Nodos alcanzados | Área (km²) | pgRouting (ms) | Neo4j Dijkstra (ms) | Neo4j Delta-Stepping (ms) |
|:--|--:|--:|--:|--:|--:|--:|
| Chiquinquirá | 30 | 341 | 369 | 8,4 | 39,0 | 728 |
| Chiquinquirá | 60 | 414 | 548 | 8,5 | 36,4 | 737 |
| Chiquinquirá | 90 | 869 | 884 | 10,7 | 37,8 | 734 |
| Ubaté | 30 | 1.938 | 412 | 17,7 | 57,3 | 831 |
| Ubaté | 60 | 2.753 | 802 | 22,4 | 80,3 | 842 |
| Ubaté | 90 | 3.232 | 1.335 | 26,2 | 97,0 | 868 |
| Ráquira | 30 | 841 | 88 | 10,7 | 34,7 | 772 |
| Ráquira | 60 | 911 | 174 | 10,8 | 37,5 | 777 |
| Ráquira | 90 | 1.423 | 696 | 13,5 | 59,5 | 798 |

: Isócronas desde las sedes. Tiempo desde el cliente, mediana de cinco repeticiones; en Neo4j incluye la construcción del polígono fuera del motor {#tbl-e2-sedes}

![Isócronas de 30, 60 y 90 minutos desde cada sede](figuras/e2_isocronas_sedes.png){#fig-e2-sedes}

Los dos motores alcanzan los mismos nodos en las 45 mediciones y las áreas son idénticas. En este experimento pgRouting obtiene el menor tiempo en todos los casos, debido a que `pgr_drivingDistance` detiene la búsqueda en el umbral y PostGIS construye el polígono y calcula su área en la misma consulta. Por el contrario, `gds.allShortestPaths.dijkstra` no tiene umbral, recorre toda la red desde el origen y el filtro por tiempo se aplica después en Cypher, por lo que su tiempo en el servidor es casi constante (de 23 a 30 ms); así mismo, Neo4j no construye polígonos ni calcula áreas, y ese paso se realiza en Python con la misma operación de GEOS que utiliza PostGIS. Delta-Stepping, la versión paralela de GDS, presenta el mayor tiempo en una red de este tamaño.

En términos de accesibilidad, Ubaté alcanza 3.232 nodos y 1.335 km² en 90 minutos, mientras que Ráquira, rodeada de placa huella y carreteable, cubre 88 km² en 30 minutos.

El polígono corresponde a la envolvente cóncava (`ST_ConcaveHull`, parámetro 0,3) de los nodos alcanzados, que cubre zonas sin vías entre los nodos, por lo que el área es una aproximación del territorio alcanzable. Adicionalmente, la envolvente de un umbral mayor no siempre contiene por completo a la de uno menor, aunque los nodos sí lo estén. La envolvente parte de la triangulación de Delaunay de los nodos y retira desde el borde los triángulos con lados más largos que un umbral, calculado como el lado más corto más el 30% de la diferencia entre el lado más largo y el más corto, por lo que depende de cada conjunto de puntos. En Ubaté, los 815 nodos adicionales de 60 minutos reducen el lado más largo de 23,1 a 19,8 km y el umbral de 6,9 a 5,9 km, de tal forma que la envolvente de 60 minutos excluye un borde de 3,5 km² que la de 30 minutos sí cubría.

![La isócrona de 60 minutos de Ubaté no contiene toda la de 30 minutos](figuras/e2_envolvente.png){#fig-e2-envolvente}

## Pesos dinámicos (E3)

E3 se ejecutó con `05_pesos_dinamicos.py` sobre 10 pares de origen y destino entre 4 y 32 km. En cada par se toma el nodo central de la ruta óptima y se modifican los arcos que salen de los nodos ubicados a menos de 0,5, 2 o 5 km, en dos escenarios: congestión, que multiplica el tiempo por 3, y cierre, que lo multiplica por 10.000. Se mide el tiempo que tarda cada estrategia en obtener una ruta correcta con los costos nuevos.

| Estrategia | Radio 0,5 km (22 arcos) | Radio 2 km (186 arcos) | Radio 5 km (1.234 arcos) | Rutas correctas |
|:--|--:|--:|--:|--:|
| pgRouting: actualiza la tabla y consulta | 9,4 | 10,1 | 15,2 | 60 de 60 |
| Neo4j APOC: actualiza y consulta en la base | 11,2 | 14,2 | 19,9 | 60 de 60 |
| Neo4j GDS: actualiza, vuelve a proyectar y consulta | 26,1 | 28,4 | 32,7 | 60 de 60 |
| Neo4j GDS sin volver a proyectar | 10,0 | 12,6 | 19,0 | 0 de 60 |

: Tiempo total hasta una ruta con los costos nuevos, mediana en ms {#tbl-e3-alto-suarez}

![Tiempo hasta una ruta correcta en el Alto Suárez y en Bogotá con Cundinamarca](figuras/e3_pesos_dinamicos.png){#fig-e3}

La proyección de GDS es una copia en memoria del grafo que no registra los cambios en la base; por tanto, si no se vuelve a proyectar, GDS devuelve la ruta calculada con los costos anteriores en todos los casos, sin ninguna advertencia. En el Alto Suárez pgRouting obtiene el menor tiempo en todos los radios, teniendo en cuenta que volver a proyectar el grafo en GDS toma cerca de 15 ms, más que la consulta misma, mientras que APOC, que lee los costos directamente de la base, obtiene tiempos cercanos a los de pgRouting. En Bogotá con Cundinamarca el resultado se invierte: pgRouting tarda de 430 a 1.000 ms, debido a que cada consulta reconstruye un grafo de casi 300.000 arcos, y GDS obtiene el menor tiempo aun volviendo a proyectar (cerca de 100 ms).

## Concurrencia (E4)

E4 se ejecutó con `codigo/09_concurrencia.py`, utilizando las mismas consultas de camino mínimo de E1 (Dijkstra, peso `tiempo_s`). Para cada nivel de concurrencia (1, 4, 16 y 32 clientes) se ejecuta un hilo por cliente, cada uno con su propia conexión, que solicita rutas de forma continua entre pares tomados al azar de una lista fija de 500, con 3 segundos de calentamiento y 20 segundos de medición. Antes de medir se verificó que los dos motores obtuvieran el mismo costo en 30 pares. El equipo cuenta con 20 núcleos lógicos.

| Clientes | pgRouting (consultas/s) | pgRouting p95 (ms) | Neo4j GDS (consultas/s) | Neo4j GDS p95 (ms) |
|--:|--:|--:|--:|--:|
| 1 | 170 | 7,9 | 489 | 2,9 |
| 4 | 630 | 7,2 | 1.173 | 5,6 |
| 16 | 1.642 | 12,9 | 1.550 | 19,2 |
| 32 | 1.180 (con caída) | 40,0 | 1.538 | 40,4 |

: Consultas por segundo y latencia p95 con varios clientes simultáneos {#tbl-e4}

![Consultas por segundo y latencia con varios clientes simultáneos](figuras/e4_concurrencia.png){#fig-e4}

Con pocos clientes Neo4j resuelve más consultas por segundo, por la misma razón que en E1. Con 16 clientes pgRouting supera a Neo4j, debido a que cada conexión de PostgreSQL es un proceso independiente que construye su grafo en su propio núcleo, y su rendimiento crece casi en proporción al número de clientes. Neo4j se estabiliza en cerca de 1.540 consultas por segundo a partir de 16 clientes y, aunque cada consulta espera más su turno, no presentó errores.

Con 32 clientes, en las dos corridas, PostgreSQL se reinició porque un proceso terminó con un fallo de segmentación (`signal 11`) mientras ejecutaba `pgr_dijkstra`. El registro de PostgreSQL, guardado en `resultados/e4_registro_postgresql.txt`, muestra los dos eventos, uno en cada corrida, cada uno seguido del reinicio de todos los procesos del servidor y de la recuperación automática de la base. Neo4j soportó la misma carga sin errores.

En el equipo A (12 hilos), con dos corridas, no hubo fallos, y GDS fue más rápido en todos los niveles. Para ubicar la falla del equipo B (Intel Core Ultra 7 265K, 20 núcleos), la consulta se ejecutó con `pgbench` dentro del contenedor: con 16 y 20 clientes no falló en más de 210.000 consultas, y desde 24 clientes PostgreSQL se reinició en segundos; con 16 clientes y 8 procesos ajenos ocupando el procesador también falló. La condición es que haya más procesos activos que núcleos. En los volcados de memoria de los procesos que fallaron, el registro del procesador no coincidía con la memoria de la que se acababa de copiar, lo que no produce la lógica de un programa de un solo hilo: la falla corresponde al entorno de ejecución del equipo B y no a la lógica de pgRouting, sin que se haya identificado la capa. El detalle está en `resultados/e4_diagnostico_equipo_b.txt`.

## Precisión métrica e integridad topológica (E5)

E5 se ejecutó con `codigo/08_precision_topologia.py`. La red vehicular sin corregir se carga en un esquema aparte de PostGIS (`topo`) y con etiquetas aparte en Neo4j (`NodoCrudo`, `TRAMO_CRUDO`), que se eliminan al terminar. Las mismas revisiones se repitieron con el complemento Neo4j Spatial 5.26.0, con `codigo/10_neo4j_spatial.py`, que guarda las 2.674 líneas como geometrías WKT en una capa con índice R-tree; sus resultados están en `resultados/e5_neo4j_spatial.json`.

### Integridad topológica

| Revisión (red vehicular sin corregir, 2.674 líneas) | PostGIS | Neo4j | Neo4j Spatial |
|:--|--:|--:|--:|
| Líneas inválidas (una línea de largo cero) | 1 | No lo puede revisar | No lo revisa |
| Líneas que se cruzan a sí mismas | 2 | No lo puede revisar | No lo revisa |
| Extremos sobre el interior de otra línea, sin nodo en el cruce | 2.606 | No lo puede revisar | 2.606 |
| Tiempo para encontrar esos extremos | 39 ms | | 177 s |
| Cruces en X sin nodo | 0 | No lo puede revisar | No calcula el punto de corte |
| Componentes de la red tal como viene | 2.191 | 2.191 | |
| Extremos colgantes tal como viene | 4.494 | 4.498 | |
| Componentes después de corregir | 204 (`ST_Node`) | No tiene cómo corregir | No tiene cómo corregir |

: Integridad topológica de la red vehicular en los dos motores {#tbl-e5-topologia}

![Componentes de la red vehicular tal como viene y después de partirla en los cruces](figuras/e5_topologia.png){#fig-e5-topologia}

Los dos motores identifican el síntoma: la red sin corregir está dividida en 2.191 componentes y la más grande tiene 23 nodos, valor que Neo4j obtiene con el algoritmo de componentes conexas de GDS. La diferencia de cuatro extremos colgantes se debe a la forma en que cada consulta cuenta los bucles. Sin el complemento, solo PostGIS identifica la causa, ya que para determinar que un extremo cae sobre el interior de otro tramo es necesario compararlo con la línea completa, y en Neo4j la relación no tiene geometría. Con Neo4j Spatial, `spatial.intersects` encuentra los mismos 2.606 extremos que PostGIS, uno a uno; sin embargo, la distancia del extremo a la línea debe calcularse en Cypher a partir de los vértices de la línea, y la búsqueda tarda 177 s frente a 39 ms en PostGIS, unas 4.500 veces más. El complemento no tiene funciones para validar las líneas (aceptó la línea inválida y las dos que se cruzan a sí mismas) ni para partirlas en los cruces, de tal forma que solo PostGIS corrige la red, dejándola en 204 componentes con `ST_Node`. Adicionalmente, la capa de Neo4j Spatial queda aparte del grafo de ruteo, ya que GDS y APOC recorren los nodos `Interseccion` y las relaciones `TRAMO`, que siguen sin geometría.

### Precisión métrica

Neo4j utiliza la longitud que llega en el CSV, calculada en PostGIS; por su cuenta, solo podría medir la recta entre los dos nodos (`point.distance`), ya que no conoce la forma de la vía. Con Neo4j Spatial la forma de la vía sí queda en la base, y sumando en Cypher la distancia entre los vértices de cada línea se obtienen los mismos 2.917,77 km que `ST_Length` en EPSG:9377. Sin embargo, el complemento no tiene una función de longitud, y ese cálculo solo es correcto porque las coordenadas son planas y en metros, teniendo en cuenta que sus funciones de distancia suponen grados de WGS 84: `spatial.withinDistance` informa 1.111,9 km para un punto situado a 10 m de una vía.

| Medida | Alto Suárez | Chapinero |
|:--|--:|--:|
| Razón mediana entre la vía y la recta | 1,071 | 1,000 |
| Razón en el percentil 95 | 1,668 | 1,208 |
| Longitud que se pierde midiendo con rectas | 16,9% | 4,9% |

: Longitud de la vía frente a la recta entre nodos {#tbl-e5-precision}

| Ruta entre sedes | Longitud real (km) | Suma de rectas (km) | Diferencia |
|:--|--:|--:|--:|
| Chiquinquirá a Ubaté | 55,08 | 49,84 | 9,5% |
| Chiquinquirá a Ráquira | 43,80 | 38,11 | 13,0% |
| Ubaté a Ráquira | 41,88 | 36,78 | 12,2% |

: Rutas entre sedes medidas sobre la línea y con rectas entre nodos {#tbl-e5-rutas}

![Ruta de Chiquinquirá a Ráquira y longitud perdida por tipo de vía](figuras/e5_precision.png){#fig-e5-precision}

En Chapinero la mitad de los tramos son rectos entre cruces y medir con rectas pierde 4,9% de la longitud, mientras que en el Alto Suárez las vías de montaña son curvas y se pierde 16,9%, más de tres veces. Por tipo de vía, las pavimentadas (tipos 1 y 3) pierden cerca de 9% y las vías sin pavimentar y los carreteables (tipos 2 y 6) cerca de 20%. La esfera que utiliza `point.distance` obtiene una mediana de 0,34% más que la misma recta medida sobre el elipsoide, y el plano EPSG:9377 obtiene 0,07% menos que el elipsoide, por el factor de escala de la proyección.

### Sistemas de referencia

Neo4j rechaza un punto en EPSG:9377 ("Unknown coordinate reference system") y solo acepta WGS84 y coordenadas cartesianas, en 2D y 3D. Las coordenadas de 9377 se pueden almacenar como cartesianas, pero como valores sin sistema de referencia y sin posibilidad de transformarlas. Sus funciones espaciales son `point`, `point.distance` y `point.withinBBox`.

Neo4j Spatial tampoco admite EPSG:9377: rechaza una capa en ese sistema ("Unsupported CRS name: EPSG:9377") y todos sus tipos de capa usan WGS 84. Al importar el shapefile del IGAC guarda en la capa el sistema de su archivo `.prj` (MAGNA-SIRGAS Colombia Bogotá), pero después no permite leer esas geometrías en Cypher ("Cypher type system does not support CRS"), y no tiene funciones para transformarlas.

La instalación de PostGIS del contenedor del curso no incluía EPSG:9377 en la tabla `spatial_ref_sys`, por lo que el guion lo agrega a la base `bde_tema04` con la definición de MAGNA-SIRGAS Origen Nacional. En PostGIS esto corresponde a una instrucción `INSERT`, mientras que en Neo4j no es posible agregar un sistema de referencia.

## Ejecución

La red del Alto Suárez se integra al flujo del proyecto sin modificar los guiones de carga ni el benchmark. El guion `codigo/01b_preparar_red_igac.py` toma las vías vehiculares, parte los tramos en los cruces, conserva la componente principal, asigna la velocidad por `TIPO_VIA` y exporta `nodos.csv`, `aristas.csv` y `metadatos.json` en `data_heavy/import`, con el mismo formato de `01_descargar_red_osm.py` y la escala `alto_suarez`. Adicionalmente escribe `aristas_atributos.csv`, con el tipo de vía, la accesibilidad y la velocidad de cada arco, y `sedes_nodos.csv`, con el nodo más cercano a cada sede. Se ejecuta desde la carpeta del tema con `python codigo/01b_preparar_red_igac.py`, y posteriormente se cargan los dos motores con `02_cargar_postgis.sql` y `03_cargar_neo4j.cypher`.

## Trabajo futuro

1. Escenario de lluvias para E3: cierre de las vías transitables solo en tiempo seco.
