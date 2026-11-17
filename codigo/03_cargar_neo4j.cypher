// Carga de la red vial en Neo4j y proyección en memoria para GDS.
//
// Ejecutar desde la carpeta del tema:
//   docker cp codigo/03_cargar_neo4j.cypher contenedor_neo4j_tema04:/tmp/03_cargar_neo4j.cypher
//   docker exec contenedor_neo4j_tema04 cypher-shell -u neo4j -p geomatica2025 -f /tmp/03_cargar_neo4j.cypher

// 1. Limpieza de una carga previa
CALL gds.graph.drop('red_vial', false) YIELD graphName RETURN graphName;

MATCH (n:Interseccion)
CALL { WITH n DETACH DELETE n } IN TRANSACTIONS OF 10000 ROWS;

// 2. Restricción de unicidad (crea además el índice para buscar por id)
CREATE CONSTRAINT interseccion_id IF NOT EXISTS
FOR (n:Interseccion) REQUIRE n.id IS UNIQUE;

// 3. Nodos: lat y lon como propiedades (las exige A* en GDS) y como punto nativo
LOAD CSV WITH HEADERS FROM 'file:///nodos.csv' AS fila
CALL {
    WITH fila
    CREATE (:Interseccion {
        id: toInteger(fila.id),
        lat: toFloat(fila.lat),
        lon: toFloat(fila.lon),
        ubicacion: point({latitude: toFloat(fila.lat), longitude: toFloat(fila.lon)})
    })
} IN TRANSACTIONS OF 10000 ROWS;

// 4. Relaciones dirigidas con los mismos pesos que usa pgRouting
LOAD CSV WITH HEADERS FROM 'file:///aristas.csv' AS fila
CALL {
    WITH fila
    MATCH (origen:Interseccion {id: toInteger(fila.source)})
    MATCH (destino:Interseccion {id: toInteger(fila.target)})
    CREATE (origen)-[:TRAMO {
        id: toInteger(fila.id),
        longitud_m: toFloat(fila.longitud_m),
        tiempo_s: toFloat(fila.tiempo_s)
    }]->(destino)
} IN TRANSACTIONS OF 10000 ROWS;

// 5. Índice espacial sobre el punto nativo
CREATE POINT INDEX interseccion_ubicacion IF NOT EXISTS
FOR (n:Interseccion) ON (n.ubicacion);

// 6. Proyección del grafo en memoria para GDS
CALL gds.graph.project(
    'red_vial',
    'Interseccion',
    'TRAMO',
    {
        nodeProperties: ['lat', 'lon'],
        relationshipProperties: ['longitud_m', 'tiempo_s']
    }
)
YIELD graphName, nodeCount, relationshipCount, projectMillis
RETURN graphName, nodeCount, relationshipCount, projectMillis;

// 7. Auditoría: estos conteos deben coincidir con los de PostGIS
MATCH (n:Interseccion)
WITH count(n) AS total_nodos
MATCH ()-[t:TRAMO]->()
RETURN total_nodos, count(t) AS total_aristas, round(sum(t.longitud_m) / 1000, 1) AS longitud_total_km;
