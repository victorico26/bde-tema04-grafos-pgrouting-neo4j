"""Arma el paquete del taller (taller_tema04.zip) que se envía por correo a los asistentes.

El paquete contiene lo que la guía del taller supone en la carpeta del asistente:

    taller_tema04/
    ├── docker-compose.yml                       (servicio de Neo4j del taller)
    ├── 04_taller_grafos_pgrouting_neo4j.html    (la guía, con las imágenes incrustadas)
    ├── data_heavy/
    │   └── import/                              (vacía: Neo4j la ve como /import)
    └── taller/
        ├── datos/                               (red de Chapinero)
        └── datos_alto_suarez/                   (vias.csv, líneas de vías del IGAC)

La guía se compila primero con Quarto, de modo que el paquete siempre lleva la versión
actual del taller. El resultado queda en _salida/taller_tema04.zip, que no se versiona.

Uso, desde la carpeta del tema:
    python codigo/12_empaquetar_taller.py
    python codigo/12_empaquetar_taller.py --sin-compilar   (usa la guía ya compilada)
"""

import argparse
import subprocess
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
GUIA_QMD = RAIZ / "04_taller_grafos_pgrouting_neo4j.qmd"
GUIA_HTML = RAIZ / "_salida" / "04_taller_grafos_pgrouting_neo4j.html"
SALIDA = RAIZ / "_salida" / "taller_tema04.zip"
CARPETA = "taller_tema04"

# (archivo en el repositorio, ruta dentro del paquete)
ARCHIVOS = [
    (RAIZ / "taller" / "docker-compose.yml", "docker-compose.yml"),
    (GUIA_HTML, "04_taller_grafos_pgrouting_neo4j.html"),
    (RAIZ / "taller" / "datos" / "nodos.csv", "taller/datos/nodos.csv"),
    (RAIZ / "taller" / "datos" / "aristas.csv", "taller/datos/aristas.csv"),
    (RAIZ / "taller" / "datos" / "metadatos.json", "taller/datos/metadatos.json"),
    (RAIZ / "taller" / "datos_alto_suarez" / "vias.csv", "taller/datos_alto_suarez/vias.csv"),
]
CARPETAS_VACIAS = ["data_heavy/import/"]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sin-compilar", action="store_true", help="No volver a compilar la guía")
    args = parser.parse_args()

    if not args.sin_compilar:
        print("Compilando la guía del taller con Quarto...")
        subprocess.run(["quarto", "render", str(GUIA_QMD.name), "--to", "html"], cwd=RAIZ, check=True)

    faltantes = [str(origen.relative_to(RAIZ)) for origen, _ in ARCHIVOS if not origen.exists()]
    if faltantes:
        raise SystemExit(f"Faltan archivos para el paquete: {', '.join(faltantes)}")

    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(SALIDA, "w", compression=zipfile.ZIP_DEFLATED) as paquete:
        for carpeta in CARPETAS_VACIAS:
            paquete.writestr(f"{CARPETA}/{carpeta}", "")
        for origen, destino in ARCHIVOS:
            paquete.write(origen, f"{CARPETA}/{destino}")

    print(f"\nPaquete: {SALIDA} ({SALIDA.stat().st_size / 1e6:.1f} MB)")
    with zipfile.ZipFile(SALIDA) as paquete:
        for entrada in paquete.infolist():
            print(f"  {entrada.filename:<60} {entrada.file_size / 1e3:>9.1f} kB")


if __name__ == "__main__":
    main()
