# Caso de estudio rural: red vial del Alto Suárez

Esta carpeta reúne lo que se tiene para incorporar al proyecto un segundo escenario de análisis: una red vial rural y extensa, la de la unidad hidrográfica (UH) Río Alto Suárez, entre Ubaté, Chiquinquirá y Ráquira. La propuesta es que el proyecto compare los dos motores en dos contextos opuestos: una zona urbana muy pequeña con muchos arcos por kilómetro cuadrado (Chapinero, escala `s`) y una zona rural muy grande con pocos arcos por kilómetro cuadrado (Alto Suárez).

En el informe se usan las tres escalas de OSM ya medidas (Chapinero, Bogotá D. C. y Bogotá D. C. con Cundinamarca) para mostrar cómo cambia el rendimiento con el tamaño de la red, y el Alto Suárez para el contraste entre la zona urbana y la rural y para los problemas de topología. En el taller solo se usan Chapinero y el Alto Suárez. La red de Bogotá, con 148.177 arcos, exigió ampliar la memoria de Docker y la memoria virtual de Windows, lo que pone en riesgo el taller en los equipos de la cohorte. La red del Alto Suárez carga con la configuración de memoria por defecto.

## Términos

En este documento se usan tres términos con un significado preciso:

- **Nodo:** cruce, o inicio o final de una vía. Es el único punto donde una ruta puede pasar de una vía a otra.
- **Tramo (arista):** pedazo de vía entre dos nodos, sin sentido de circulación. En la capa original del IGAC se llama tramo a cada línea de la capa, aunque atraviese cruces sin cortarse; después de partir la red en los cruces, cada tramo va de un nodo al siguiente.
- **Arco:** tramo con sentido, de un nodo origen (`source`) a un nodo destino (`target`), con un costo. Cada tramo del Alto Suárez se carga como dos arcos, uno por sentido.

Los nombres de los archivos y las tablas vienen del flujo común del proyecto y se conservan para no cambiar los guiones de carga ni el benchmark: `aristas.csv`, la tabla `red.aristas` y la relación `:TRAMO` de Neo4j guardan **arcos**, una fila o relación por sentido. Por eso, cuando un guion reporta 9.626 aristas en el Alto Suárez, se trata de 9.626 arcos, que corresponden a 4.813 tramos.

## Contenido

| Ruta | Descripción |
|:--|:--|
| `datos/vias/Vias_clip_uh.*` | Red vial 1:25.000 recortada al límite de la UH |
| `datos/sedes/Puntos_Sede.*` | Sedes de Ubaté, Chiquinquirá y Ráquira, usadas como orígenes de rutas e isócronas |
| `datos/limite/Limite_UH.*` | Límite de la UH Río Alto Suárez (código 2401-01) |
| `codigo/00_diagnostico_topologia.py` | Diagnóstico de conectividad de la red, antes y después de partir los tramos en los cruces |
| `resultados/diagnostico_topologia.json` | Salida del diagnóstico |
| `../codigo/01b_preparar_red_igac.py` | Preparación de la red vehicular y exportación a los CSV del flujo común |
| `figuras/vias_25k_area_estudio.png` | Mapa de la red por tipo de vía, con las tres sedes |
| `figuras/red_vehicular_velocidad.png` | Red vehicular que se usa para el ruteo, por velocidad de diseño |
| `codigo/02_analisis_bddijkstra.py` | Análisis de por qué Dijkstra bidireccional de pgRouting no siempre da la ruta óptima |
| `resultados/analisis_bddijkstra.json` | Salida de ese análisis |
| `figuras/bddijkstra_caso.png` | Ejemplo de un par en el que falla Dijkstra bidireccional |
| `figuras/e2_isocronas_sedes.png` | Isócronas de 30, 60 y 90 minutos desde cada sede (E2) |
| `figuras/e2_envolvente.png` | Por qué la isócrona de 60 minutos no siempre contiene a la de 30 |
| `figuras/e3_pesos_dinamicos.png` | Resultado de E3 en el Alto Suárez y en Bogotá con Cundinamarca |
| `../codigo/09_concurrencia.py` | E4: consultas por segundo y latencia con varios clientes simultáneos |
| `figuras/e4_concurrencia.png` | Resultado de E4 |
| `../codigo/08_precision_topologia.py` | E5: integridad topológica, precisión métrica y sistemas de referencia en los dos motores |
| `resultados/e5_precision_topologia.json` | Salida de E5 |
| `figuras/e5_topologia.png` | Componentes de la red antes y después de partirla en los cruces |
| `figuras/e5_precision.png` | Longitud real de la vía frente a la recta entre nodos |
| `figuras/e1_chapinero_vs_alto_suarez.png` | Resultado de E1 en Chapinero y en el Alto Suárez, medidos en el mismo equipo |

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

## Red vehicular y velocidades

Para el ruteo se toman solo las vías vehiculares, TIPO_VIA 1 a 6. Los caminos y senderos (TIPO_VIA 7) quedan por fuera, porque el IGAC los clasifica como vías para peatones y animales. En algunos casos pasa un vehículo por ellos, pero son casos puntuales que la capa no permite identificar.

La velocidad de cada tipo de vía se toma de la velocidad de diseño de la Tabla 2.1 del Manual de Diseño Geométrico de Carreteras del INVIAS (2008), que la define según la categoría de la carretera y el tipo de terreno. El IGAC clasifica las vías por la superficie y el ancho, y el INVIAS por su función, por lo que se hizo una equivalencia entre las dos clasificaciones. Se tomaron valores conservadores, debido a que el área combina valles planos con terreno montañoso:

| TIPO_VIA | Descripción IGAC | Equivalencia INVIAS | Velocidad (km/h) |
|:-:|:--|:--|:-:|
| 1 | Pavimentada, dos o más carriles | Primaria de una calzada o secundaria | 60 |
| 2 | Sin pavimentar, dos o más carriles | Secundaria | 40 |
| 3 | Pavimentada angosta | Terciaria | 40 |
| 4 | Sin pavimentar angosta, en afirmado | Terciaria | 30 |
| 5 | Placa huella | Terciaria veredal de bajo tránsito | 20 |
| 6 | Carreteable sin afirmado | No la cubre el manual | 15 |

: Velocidad de diseño por tipo de vía {#tbl-velocidad-tipo-via}

El valor del TIPO_VIA 6 es un supuesto, ya que el manual no trata vías sin afirmado y su valor más bajo es 20 km/h. La velocidad de diseño es un tope y no la velocidad a la que se circula, por lo que los tiempos de recorrido son optimistas. Para comparar los dos motores esto no pesa, porque ambos usan los mismos pesos.

Con este filtro la red vehicular suma 2.918 km. Después de partir los tramos en los cruces queda en 204 componentes, y la principal tiene 4.226 nodos, 4.813 tramos y 2.658 km (91% de la red vehicular). Las tres sedes quedan en ella. Cada tramo se exporta como dos arcos, uno por sentido, para un total de 9.626 arcos.

La red pavimentada y en afirmado (TIPO_VIA 1 a 4) no es continua por sí sola: queda partida en 27 componentes y cada sede cae en una distinta. Las vías principales entre los cascos urbanos se conectan a través de tramos de placa huella o carreteable, todos con accesibilidad solo en tiempo seco. Esto se debe revisar antes de plantear el cierre de vías por lluvias en E3, porque cerrar todas las vías de tiempo seco deja las sedes incomunicadas.

## Contraste entre la zona urbana y la zona rural

| Indicador | Chapinero (escala `s`) | Alto Suárez |
|:--|--:|--:|
| Área aproximada (km²) | 38 | 1.926 |
| Longitud de red vehicular (km) | 277,6 | 2.658 |
| Nodos | 1.530 | 4.226 |
| Arcos dirigidos | 2.964 | 9.626 |
| Arcos por km² | unos 78 | unos 5 |
| Km de vía por km² | 7,3 | 1,4 |
| Longitud de las rutas | Pocos kilómetros | Decenas de kilómetros |

: Contraste entre la red urbana y la red rural {#tbl-urbano-rural}

El área de Chapinero es aproximada y debe confirmarse con el polígono de OSM usado en la descarga. Las cifras del Alto Suárez corresponden a la componente principal de la red vehicular. El conteo de arcos dirigidos supone que todas las vías son de doble sentido, porque la capa del IGAC no registra sentido de circulación; así se compara en la misma unidad que los arcos de OSM, donde cada sentido de circulación es un arco.

El contraste es interesante por tres razones:

1. **Tamaño y densidad del grafo.** La red rural tiene unas tres veces los arcos de Chapinero, repartidos en un área cincuenta veces mayor. Queda entre la escala `s` (2.964 arcos) y la escala `m` (148.177), donde pgRouting y Neo4j GDS cambiaron de posición, y carga sin exigir más memoria.
2. **Longitud de las rutas.** En la escala `m` el tiempo de GDS creció con la distancia de la ruta (de 6 a 33 ms), mientras que el de pgRouting se mantuvo casi constante. En la red rural las rutas entre sedes recorren decenas de kilómetros y muchos tramos, lo que pone a prueba justamente ese comportamiento.
3. **Densidad y forma de la red.** La red urbana es una malla densa con muchos caminos alternativos. La rural es extensa, ramificada y con muchos caminos sin salida. Los algoritmos exploran el grafo de forma distinta en cada caso, y A* podría comportarse diferente que en la ciudad.

## Camino mínimo (E1)

E1 se corrió con `04_benchmark.py` sin cambios, con los pesos `tiempo_s` y `longitud_m`. Para que la comparación con la zona urbana sea válida, Chapinero se midió de nuevo en el mismo equipo que el Alto Suárez, con la etiqueta de escala `s_sebastian` (los datos son los de `taller/datos`). Así la diferencia entre las dos redes no depende del computador.

| Motor | Algoritmo | Chapinero (2.964 arcos) | Alto Suárez (9.626 arcos) |
|:--|:--|--:|--:|
| pgRouting | Dijkstra | 1,79 | 5,41 |
| pgRouting | Dijkstra bidireccional | 1,78 | 5,49 |
| pgRouting | A* | 1,86 | 5,67 |
| Neo4j GDS | Dijkstra | 2,62 | 4,67 |
| Neo4j GDS | A* | 3,05 | 5,26 |

: Latencia desde el cliente, mediana en ms, con el peso `tiempo_s` {#tbl-e1-urbano-rural}

En Chapinero gana pgRouting y en el Alto Suárez gana Neo4j GDS, por lo que el cruce ocurre entre unos 3.000 y unos 10.000 arcos. En el servidor, pgRouting pasa de 1,2 a 4,7 ms, casi en proporción al número de arcos, porque arma el grafo completo en cada consulta. GDS pasa de 1 a 3 ms (su reloj tiene resolución de 1 ms). Con el peso `longitud_m` el patrón es el mismo.

En el Alto Suárez la distancia casi no cambia la latencia de ningún motor, aun en rutas de 64 a 128 km en línea recta, debido a que la red completa es pequeña. En Bogotá, en cambio, GDS pasó de 6 a 33 ms entre rutas cortas y largas.

Dijkstra y A* dan el mismo costo en los dos motores en todos los pares. Dijkstra bidireccional de pgRouting da un costo mayor en algunos pares (Chapinero: 3 de 40 con `tiempo_s` y 1 de 40 con `longitud_m`; Alto Suárez: 0 de 80 y 3 de 80), lo que confirma lo encontrado en las escalas de Bogotá.

### Por qué falla Dijkstra bidireccional de pgRouting

El error no depende de los datos ni del equipo. Está en la lógica que pgRouting usa para decidir dónde se encuentran las dos búsquedas y cuándo detenerse (clase `Pgr_bidirectional`, archivo `include/cpp_common/pgr_bidirectional.hpp`):

1. Solo acepta como punto de encuentro un nodo que ya cerraron las dos búsquedas, la que sale del origen y la que sale del destino. Si la ruta óptima cruza de una búsqueda a la otra por un arco cuyos extremos cerró cada búsqueda por su lado, el costo de esa ruta nunca se calcula.
2. Se detiene cuando aparece un segundo nodo cerrado por las dos búsquedas con un costo mayor que el del primero. El criterio correcto es detenerse cuando la suma de los costos de los dos frentes ya alcanza el mejor costo encontrado.

En el algoritmo de libro, el mejor costo se actualiza cada vez que una búsqueda llega a un nodo que la otra ya alcanzó, sumando el costo del arco que los une.

![Par 3452 a 3517 del Alto Suárez con peso `longitud_m`: la ruta óptima pasa por el tramo entre los nodos 3505 y 3509, cuyos extremos cerró cada búsqueda por su lado](figuras/bddijkstra_caso.png){#fig-bddijkstra-caso}

El guion `codigo/02_analisis_bddijkstra.py` replica en Python la lógica de pgRouting y da el mismo costo que `pgr_bdDijkstra` en los 240 pares medidos en E1, incluidos los que fallan. Con las dos correcciones del algoritmo de libro, el costo es igual al de Dijkstra en todos los pares. La réplica también se comprobó directamente con pgRouting 3.6.1, que da los mismos costos que la versión 4.0.0 del contenedor del curso.

| Red | Peso | Pares no óptimos (de 2.000 al azar) | Exceso mediano | Exceso máximo |
|:--|:--|--:|--:|--:|
| Chapinero | `tiempo_s` | 76 (3,8%) | 2,6% | 17,5% |
| Chapinero | `longitud_m` | 115 (5,8%) | 0,4% | 17,5% |
| Alto Suárez | `tiempo_s` | 12 (0,6%) | 1,8% | 31,9% |
| Alto Suárez | `longitud_m` | 35 (1,8%) | 1,1% | 9,4% |

: Frecuencia del error de `pgr_bdDijkstra` {#tbl-bddijkstra-frecuencia}

El error es más frecuente en Chapinero que en el Alto Suárez, pero en el Alto Suárez el exceso máximo es mayor. Una explicación probable es que en la malla urbana hay muchas rutas de costo parecido, y es más fácil que la óptima cruce entre las dos búsquedas por un arco, mientras que en la red rural, más ramificada, la ruta alternativa suele ser un desvío largo.

## Isócronas desde las sedes (E2)

E2 se corrió con `06_isocronas.py` sin cambios, con las tres sedes como orígenes (nodos 1671, 1682 y 3509), umbrales de 30, 60 y 90 minutos y cinco repeticiones. En la red rural los umbrales de 10, 20 y 30 minutos de las escalas de Bogotá se quedan cortos, porque las velocidades son bajas y las distancias largas.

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

: Isócronas desde las sedes. Tiempo desde el cliente, mediana de cinco repeticiones; en Neo4j se suma la mediana del tiempo de construcción del polígono fuera del motor {#tbl-e2-sedes}

![Isócronas de 30, 60 y 90 minutos desde cada sede](figuras/e2_isocronas_sedes.png){#fig-e2-sedes}

Los dos motores alcanzan exactamente los mismos nodos en las 45 mediciones, y las áreas son idénticas. En E2 gana pgRouting en todos los casos, al contrario de E1 en esta misma red:

1. `pgr_drivingDistance` detiene la búsqueda en el umbral, y PostGIS arma el polígono y calcula su área en la misma consulta.
2. `gds.allShortestPaths.dijkstra` no tiene umbral: recorre toda la red desde el origen, y el filtro por tiempo se hace después en Cypher. Su tiempo en el servidor es casi constante (de 23 a 30 ms), y el tiempo desde el cliente crece con el número de nodos que se devuelven.
3. Neo4j no construye polígonos ni calcula áreas. Ese paso se hace en Python con la misma operación de GEOS que usa PostGIS, y se suma al tiempo total.
4. Delta-Stepping, la versión paralela de GDS, es la más lenta en una red de este tamaño.

Ubaté es la sede con mejor acceso: en 90 minutos alcanza 3.232 nodos y 1.335 km². Ráquira, en terreno montañoso y rodeada de placa huella y carreteable, solo cubre 88 km² en 30 minutos.

El polígono se construye con la envolvente cóncava (`ST_ConcaveHull`, parámetro 0,3) de los nodos alcanzados. Esta envolvente cubre zonas sin vías entre los nodos, por lo que las áreas son una aproximación del territorio alcanzable.

Además, la envolvente de un umbral mayor no siempre contiene por completo a la de uno menor. Los nodos sí: todo nodo alcanzado en 30 minutos también se alcanza en 60. Lo que cambia es la forma en que se construye el polígono. La envolvente cóncava parte de la triangulación de Delaunay de los nodos y retira, desde el borde hacia adentro, los triángulos que tienen lados más largos que un umbral. Ese umbral no es una distancia fija: es el lado más corto más el 30% de la diferencia entre el lado más largo y el más corto de la triangulación, por lo que depende del conjunto de puntos. En Ubaté, los 815 nodos nuevos de 60 minutos rellenan huecos, el lado más largo baja de 23,1 a 19,8 km y el umbral baja de 6,9 a 5,9 km. (Aquí los lados son los de los triángulos, no tramos de la red vial.) Con un umbral más corto, la envolvente de 60 minutos recorta un borde que la de 30 minutos sí cubría, de 3,5 km². En Chiquinquirá y Ráquira las envolventes solo difieren en bordes casi coincidentes, sin área apreciable.

![La isócrona de 60 minutos de Ubaté no contiene toda la de 30 minutos](figuras/e2_envolvente.png){#fig-e2-envolvente}

## Pesos dinámicos (E3)

E3 se corrió con `05_pesos_dinamicos.py` sin cambios: 10 pares de origen y destino entre 4 y 32 km. En cada par se toma el nodo central de la ruta óptima y se afectan los arcos que salen de los nodos que están a menos de 0,5, 2 o 5 km de él. Hay dos tipos de escenario: congestión, que multiplica el tiempo por 3, y cierre, que lo multiplica por 10.000. Se mide cuánto tarda cada estrategia en devolver una ruta correcta con los costos nuevos.

| Estrategia | Radio 0,5 km (22 arcos) | Radio 2 km (186 arcos) | Radio 5 km (1.234 arcos) | Rutas correctas |
|:--|--:|--:|--:|--:|
| pgRouting: actualiza la tabla y consulta | 9,4 | 10,1 | 15,2 | 60 de 60 |
| Neo4j APOC: actualiza y consulta en la base, sin proyección | 11,2 | 14,2 | 19,9 | 60 de 60 |
| Neo4j GDS: actualiza, vuelve a proyectar y consulta | 26,1 | 28,4 | 32,7 | 60 de 60 |
| Neo4j GDS sin volver a proyectar | 10,0 | 12,6 | 19,0 | 0 de 60 |

: Tiempo total hasta una ruta con los costos nuevos, mediana en ms {#tbl-e3-alto-suarez}

![Tiempo hasta una ruta correcta en el Alto Suárez y en Bogotá con Cundinamarca](figuras/e3_pesos_dinamicos.png){#fig-e3}

1. La proyección de GDS es una copia en memoria del grafo, que no se entera de los cambios en la base. Si no se vuelve a proyectar, GDS devuelve la ruta calculada con los costos viejos en todos los casos, sin ninguna advertencia.
2. En el Alto Suárez gana pgRouting en todos los radios. Volver a proyectar el grafo en GDS cuesta unos 15 ms, más que la consulta misma.
3. APOC queda cerca de pgRouting, porque lee los costos directamente de la base y la red es pequeña.
4. En Bogotá con Cundinamarca, medida por Victor, el orden cambia: pgRouting tarda de 430 a 1.000 ms, porque cada consulta reconstruye un grafo de casi 300.000 arcos, y GDS gana en todos los radios aun volviendo a proyectar (unos 100 ms).
5. En los dos motores, actualizar los costos tarda más a medida que crece el número de arcos afectados.

## Concurrencia (E4)

E4 se corrió con `codigo/09_concurrencia.py`, con las mismas consultas de camino mínimo de E1 (Dijkstra, peso `tiempo_s`). Para cada nivel de concurrencia (1, 4, 16 y 32 clientes) se lanza un hilo por cliente, cada uno con su propia conexión, que pide rutas sin pausa entre pares tomados al azar de una lista fija de 500. Cada nivel tiene 3 segundos de calentamiento y 20 segundos de medición. Antes de medir se verificó que los dos motores dieran el mismo costo en 30 pares. El equipo tiene 20 núcleos lógicos.

| Clientes | pgRouting (consultas/s) | pgRouting p95 (ms) | Neo4j GDS (consultas/s) | Neo4j GDS p95 (ms) |
|--:|--:|--:|--:|--:|
| 1 | 170 | 7,9 | 489 | 2,9 |
| 4 | 630 | 7,2 | 1.173 | 5,6 |
| 16 | 1.642 | 12,9 | 1.550 | 19,2 |
| 32 | 1.180 (con caída) | 40,0 | 1.538 | 40,4 |

: Consultas por segundo y latencia p95 con varios clientes simultáneos {#tbl-e4}

![Consultas por segundo y latencia con varios clientes simultáneos](figuras/e4_concurrencia.png){#fig-e4}

1. Con pocos clientes gana Neo4j, por la misma razón que en E1.
2. Con 16 clientes pgRouting alcanza y pasa a Neo4j. Cada conexión de PostgreSQL es un proceso aparte, que arma su grafo en su propio núcleo, y su rendimiento crece casi en proporción al número de clientes.
3. Neo4j se estanca en unas 1.540 consultas por segundo desde 16 clientes. Con más clientes cada consulta espera más su turno, pero no hubo ningún error.
4. Con 32 clientes, en las dos corridas, un proceso de PostgreSQL terminó con un fallo de segmentación (`signal 11`) mientras ejecutaba `pgr_dijkstra`, y PostgreSQL cortó todas las conexiones para reiniciarse. En la primera corrida, ocho segundos antes, otro proceso reportó "Unexpected Null value in column id", aunque `id` es la llave primaria de `red.aristas`. La consulta que se cayó funciona bien sola, el contenedor usaba 48 MB de 11,7 GB y con 1, 4 y 16 clientes no hubo errores en más de 90.000 consultas. La causa exacta no se pudo determinar; el resultado es que en este entorno (pgRouting 4.0.0, PostgreSQL 18.1) pgRouting no resistió 32 consultas simultáneas, y Neo4j sí.

## Precisión métrica e integridad topológica (E5)

E5 se corrió con `codigo/08_precision_topologia.py`. La red vehicular sin corregir se carga en un esquema aparte de PostGIS (`topo`) y con etiquetas aparte en Neo4j (`NodoCrudo`, `TRAMO_CRUDO`), que se borran al terminar.

### Integridad topológica

| Revisión (red vehicular sin corregir, 2.674 líneas) | PostGIS | Neo4j |
|:--|--:|--:|
| Líneas inválidas (una línea de largo cero) | 1 | No puede revisarlo |
| Líneas que se cruzan a sí mismas | 2 | No puede revisarlo |
| Extremos sobre el interior de otra línea, sin nodo en el cruce | 2.606 | No puede revisarlo |
| Cruces en X sin nodo | 0 | No puede revisarlo |
| Componentes de la red tal como viene | 2.191 | 2.191 |
| Extremos colgantes tal como viene | 4.494 | 4.498 |
| Componentes después de corregir | 204 (`ST_Node`) | No tiene cómo corregir |

: Integridad topológica de la red vehicular en los dos motores {#tbl-e5-topologia}

![Componentes de la red vehicular tal como viene y después de partirla en los cruces](figuras/e5_topologia.png){#fig-e5-topologia}

Los dos motores ven el síntoma: la red sin corregir está partida en 2.191 componentes, y la más grande tiene solo 23 nodos. Neo4j lo mide con el algoritmo de componentes conexas de GDS. La diferencia de cuatro extremos colgantes viene de la forma en que cada consulta cuenta los bucles. Solo PostGIS encuentra la causa, porque para saber que un extremo cae sobre el interior de otro tramo hay que compararlo con la línea completa, y en Neo4j la relación no tiene línea. Solo PostGIS corrige la red: `ST_Node` la deja en 204 componentes. Neo4j no tiene una función equivalente, y el plugin Neo4j Spatial no está instalado.

### Precisión métrica

Neo4j usa la longitud que llega en el CSV, calculada en PostGIS. Por su cuenta, solo podría medir la recta entre los dos nodos (`point.distance`), porque no conoce la forma de la vía.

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

En Chapinero la mitad de los tramos son rectos entre cruces, y medir con rectas pierde 4,9% de la longitud. En el Alto Suárez las vías de montaña son curvas y se pierde 16,9%, más de tres veces. Por tipo de vía, las pavimentadas (tipos 1 y 3) pierden cerca de 9% y las vías sin pavimentar y los carreteables (tipos 2 y 6) cerca de 20%. La esfera que usa `point.distance` da una mediana de 0,34% más que la misma recta medida sobre el elipsoide, y el plano EPSG:9377 da 0,07% menos que el elipsoide, por el factor de escala de la proyección.

### Sistemas de referencia

Neo4j rechaza un punto en EPSG:9377 ("Unknown coordinate reference system"). Solo acepta WGS84 y coordenadas cartesianas, en 2D y 3D. Puede guardar las coordenadas de 9377 como cartesianas, pero como números sin sistema, sin poder transformarlas. Sus funciones espaciales son tres: `point`, `point.distance` y `point.withinBBox`.

La instalación de PostGIS del contenedor del curso no traía EPSG:9377 en la tabla `spatial_ref_sys`. El guion lo agregó a la base `bde_tema04` con la definición de MAGNA-SIRGAS Origen Nacional, y se verificó que transforma igual que la librería PROJ. En PostGIS eso es una instrucción `INSERT`; en Neo4j no hay forma de agregar un sistema de referencia.

## Acople con el código existente

La red del Alto Suárez entra al flujo actual sin cambiar la lógica de los guiones de carga ni del benchmark:

1. El guion `codigo/01b_preparar_red_igac.py` toma las vías vehiculares, parte los tramos en los cruces, conserva la componente principal, asigna la velocidad por `TIPO_VIA` y exporta `nodos.csv`, `aristas.csv` (una fila por arco) y `metadatos.json` en `data_heavy/import`, con el mismo formato que produce `01_descargar_red_osm.py` y con la escala `alto_suarez`. Además escribe `aristas_atributos.csv` (tipo de vía, accesibilidad y velocidad de cada arco, para E3) y `sedes_nodos.csv` (nodo más cercano a cada sede). Se ejecuta desde la carpeta del tema con `python codigo/01b_preparar_red_igac.py`.
2. Los guiones `02_cargar_postgis.sql`, `03_cargar_neo4j.cypher` y `04_benchmark.py` se usan tal como están. En PostGIS se propone agregar la geometría en EPSG:9377 con `ST_Transform`, para las mediciones métricas de E5.
3. Las tres sedes se agregan como orígenes fijos para las isócronas (E2) y para el caso de cierre de vía (E3).

## Pendientes

1. Escenario de lluvias para E3: cierre de las vías transitables solo en tiempo seco (se deja para después).
2. Confirmar el área de Chapinero para la tabla de contraste.
