"""Genera las figuras del informe a partir de los CSV de resultados/.

Las figuras se guardan en figuras/ y el informe las incluye por su nombre. Volver a
ejecutar este guion después de repetir un experimento actualiza las figuras.

Uso, desde la carpeta del tema:
    python codigo/07_figuras.py
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.ticker import FuncFormatter, LogLocator  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
RESULTADOS = RAIZ / "resultados"
FIGURAS = RAIZ / "figuras"

# Color por entidad, igual en todas las figuras (paleta validada para daltonismo)
COLOR = {"pgrouting": "#2a78d6", "neo4j_gds": "#eb6834", "neo4j_apoc": "#1baf7a"}
NOMBRE = {"pgrouting": "pgRouting", "neo4j_gds": "Neo4j GDS", "neo4j_apoc": "Neo4j APOC (sin proyección)"}
TEXTO, TEXTO_2, REJILLA, FONDO = "#0b0b0b", "#52514e", "#e4e3df", "#ffffff"

plt.rcParams.update({
    "figure.facecolor": FONDO, "axes.facecolor": FONDO, "savefig.facecolor": FONDO,
    "font.size": 10, "axes.edgecolor": REJILLA, "axes.labelcolor": TEXTO_2,
    "xtick.color": TEXTO_2, "ytick.color": TEXTO_2, "axes.titlecolor": TEXTO,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": REJILLA, "grid.linewidth": 0.6,
    "axes.axisbelow": True, "legend.frameon": False, "legend.labelcolor": TEXTO_2,
})


def numero(valor, decimales=0):
    """Formato colombiano: punto de miles y coma decimal."""
    texto = f"{valor:,.{decimales}f}"
    return texto.replace(",", "§").replace(".", ",").replace("§", ".")


def eje_log_ms(ax):
    ax.set_yscale("log")
    ax.yaxis.set_major_locator(LogLocator(base=10, subs=(1, 2, 5)))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: numero(v, 0 if v >= 1 else 1)))
    ax.yaxis.set_minor_formatter(FuncFormatter(lambda *_: ""))
    ax.grid(axis="x", visible=False)


def orden_rangos(rangos):
    return sorted(rangos, key=lambda r: float(r.split("-")[0]))


def guardar(fig, nombre):
    FIGURAS.mkdir(exist_ok=True)
    fig.savefig(FIGURAS / nombre, dpi=200, bbox_inches="tight")
    plt.close(fig)
    print(f"  figuras/{nombre}")


def figura_e1_escalas():
    redes = pd.read_csv(RESULTADOS / "redes.csv").set_index("escala")
    filas = []
    for escala in ["s", "m", "l"]:
        d = pd.read_csv(RESULTADOS / f"e1_caminos_{escala}_tiempo_s.csv")
        d = d[d.algoritmo == "dijkstra"]
        for motor, valor in d.groupby("motor").latencia_servidor_ms.median().items():
            filas.append((escala, motor, valor))
    datos = pd.DataFrame(filas, columns=["escala", "motor", "ms"])

    etiquetas = {"s": "Chapinero", "m": "Bogotá", "l": "Bogotá +\nCundinamarca"}
    x = list(range(3))
    fig, ax = plt.subplots(figsize=(7, 4))
    for motor in ["pgrouting", "neo4j_gds"]:
        serie = datos[datos.motor == motor].set_index("escala").loc[["s", "m", "l"], "ms"]
        ax.plot(x, serie.values, color=COLOR[motor], linewidth=2, marker="o", markersize=7,
                markeredgecolor=FONDO, markeredgewidth=1.5, label=NOMBRE[motor])
        ax.annotate(f"{NOMBRE[motor]}: {numero(serie.values[-1], 0)} ms", (x[-1], serie.values[-1]),
                    xytext=(10, 0), textcoords="offset points", va="center", color=TEXTO, fontsize=9)
    ax.set_xticks(x, [f"{etiquetas[e]}\n{numero(redes.loc[e, 'aristas'])} aristas" for e in "sml"])
    ax.set_xlim(-0.3, 2.9)
    eje_log_ms(ax)
    ax.set_ylabel("Latencia en el servidor, mediana (ms, escala log)")
    ax.set_title("Camino mínimo (Dijkstra) según el tamaño de la red", loc="left", fontsize=11)
    ax.legend(loc="upper left")
    guardar(fig, "e1_escalas.png")


def figura_e1_distancia():
    d = pd.read_csv(RESULTADOS / "e1_caminos_l_tiempo_s_apoc.csv")
    d = d[d.algoritmo == "dijkstra"]
    tabla = d.pivot_table(index="rango_km", columns="motor", values="latencia_servidor_ms", aggfunc="median")
    tabla = tabla.loc[orden_rangos(tabla.index)]
    x = list(range(len(tabla)))
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    for motor in ["pgrouting", "neo4j_apoc", "neo4j_gds"]:
        ax.plot(x, tabla[motor].values, color=COLOR[motor], linewidth=2, marker="o", markersize=6,
                markeredgecolor=FONDO, markeredgewidth=1.2, label=NOMBRE[motor])
    ax.set_xticks(x, [r.replace("-", "–") for r in tabla.index])
    eje_log_ms(ax)
    ax.set_xlabel("Distancia en línea recta entre origen y destino (km)")
    ax.set_ylabel("Latencia en el servidor, mediana (ms, escala log)")
    ax.set_title("Camino mínimo según la distancia, red Bogotá + Cundinamarca", loc="left", fontsize=11)
    ax.legend(loc="lower right")
    guardar(fig, "e1_distancia_l.png")


def barras_agrupadas(ax, categorias, series, valores, ancho=0.24):
    n = len(series)
    for i, motor in enumerate(series):
        posiciones = [c + (i - (n - 1) / 2) * (ancho + 0.03) for c in range(len(categorias))]
        ax.bar(posiciones, valores[motor], width=ancho, color=COLOR[motor], label=NOMBRE[motor],
               edgecolor=FONDO, linewidth=1)
    ax.set_xticks(range(len(categorias)), categorias)
    ax.grid(axis="x", visible=False)


def figura_e2():
    d = pd.read_csv(RESULTADOS / "e2_isocronas_l.csv")
    d = d[d.motor.isin(["pgrouting", "neo4j_dijkstra"])].replace({"motor": {"neo4j_dijkstra": "neo4j_gds"}})
    tabla = d.pivot_table(index="umbral_min", columns="motor", values="total_ms", aggfunc="median") / 1000
    fig, ax = plt.subplots(figsize=(7, 4))
    barras_agrupadas(ax, [f"{u:g} min" for u in tabla.index], ["pgrouting", "neo4j_gds"],
                     {m: tabla[m].values for m in ["pgrouting", "neo4j_gds"]}, ancho=0.32)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: numero(v, 1)))
    ax.set_xlabel("Umbral de la isócrona")
    ax.set_ylabel("Tiempo hasta el polígono, mediana (s)")
    ax.set_title("Isócronas, red Bogotá + Cundinamarca", loc="left", fontsize=11)
    ax.legend(loc="upper left")
    guardar(fig, "e2_isocronas_l.png")


def figura_e3():
    d = pd.read_csv(RESULTADOS / "e3_pesos_dinamicos_l.csv")
    d = d[d.estrategia.isin(["pgrouting", "neo4j_apoc", "neo4j_gds"])]
    tabla = d.pivot_table(index="radio_km", columns="estrategia", values="total_ms", aggfunc="median")
    aristas = d.groupby("radio_km").aristas_afectadas.median()
    categorias = [f"Radio {numero(r, 1) if r % 1 else numero(r)} km\n≈{numero(aristas[r])} aristas"
                  for r in tabla.index]
    series = ["pgrouting", "neo4j_apoc", "neo4j_gds"]
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    barras_agrupadas(ax, categorias, series, {m: tabla[m].values for m in series})
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: numero(v)))
    ax.set_ylabel("Actualización + preparación + consulta,\nmediana (ms)")
    ax.set_title("Tiempo hasta una ruta correcta tras congestión o cierre de vías", loc="left", fontsize=11)
    ax.legend(loc="upper left")
    guardar(fig, "e3_pesos_dinamicos_l.png")


def figura_e6(escala="l", region="red Bogotá + Cundinamarca"):
    caliente = pd.read_csv(RESULTADOS / f"e6_recursos_{escala}_caliente.csv").set_index("estrategia")
    frio = pd.read_csv(RESULTADOS / f"e6_recursos_{escala}_frio.csv").set_index("estrategia")
    motores = ["pgrouting", "neo4j_gds", "neo4j_apoc"]
    etiquetas = ["pgRouting", "Neo4j\nGDS", "Neo4j\nAPOC"]
    # En frío, GDS lee la mayor parte al proyectar el grafo: se suma a la carga
    disco_frio = frio["disco_leido_mb"].copy()
    disco_frio["neo4j_gds"] += frio.loc["neo4j_gds", "proyeccion_disco_leido_mb"]
    paneles = [
        ("CPU por consulta (ms)", caliente["cpu_ms_por_consulta"]),
        # docker stats entrega la memoria en MiB; se pasa a MB (1 MiB = 1,048576 MB)
        ("Memoria del contenedor (MB)", caliente["memoria_media_mib"] * 1.048576),
        ("Disco leído en frío (MB)", disco_frio),
    ]
    fig, ejes = plt.subplots(1, 3, figsize=(9, 3.6))
    for ax, (titulo, serie) in zip(ejes, paneles):
        ax.bar(range(3), [serie[m] for m in motores], width=0.6,
               color=[COLOR[m] for m in motores], edgecolor=FONDO, linewidth=1)
        ax.set_xticks(range(3), etiquetas)
        ax.set_title(titulo, loc="left", fontsize=10)
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: numero(v)))
        ax.grid(axis="x", visible=False)
    fig.suptitle(f"Recursos por motor durante la misma carga de rutas, {region}",
                 x=0.01, ha="left", fontsize=11, color=TEXTO)
    fig.tight_layout()
    guardar(fig, f"e6_recursos_{escala}.png")


def main():
    print("Generando figuras:")
    figura_e1_escalas()
    figura_e1_distancia()
    figura_e2()
    figura_e3()
    figura_e6()
    figura_e6("alto_suarez", "red del Alto Suárez")


if __name__ == "__main__":
    main()
