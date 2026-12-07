import argparse
import hashlib
from pathlib import Path
import time
import duckdb

from pasos.paso02_calidad_pre import ejecutar_calidad_pre
from pasos.paso03_fe import construir_features
from pasos.paso05_score import ejecutar_score
from pasos.paso06_target_lag import actualizar_ganancia_realizada
from pasos.paso07_dashboard import generar_dashboard

COL_PERIODO = "foto_mes"
VARS_FE = [
    "mcaja_ahorro",
    "Visa_mpagospesos",
    "ctrx_quarter",
    "mtarjeta_visa_consumo",
    "mrentabilidad",
    "mpasivos_margen",
]

def calcular_hash_archivo(ruta: Path) -> str:
    h = hashlib.sha256()
    with ruta.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()[:16]

def procesar_mes(periodo: str, top_k_envios: int = 4500) -> None:
    t0 = time.perf_counter()
    parquet_path = Path("datos/historia") / f"{periodo}.parquet"
    if not parquet_path.exists():
        raise FileNotFoundError(f"No existe el archivo {parquet_path}")

    con = duckdb.connect("db/pipeline.duckdb")

    # Mes anterior esperado en YYYYMM
    mes_prev = con.execute(
        "SELECT CAST(strftime(strptime(? || '01', '%Y%m%d') - INTERVAL 1 MONTH, '%Y%m') AS VARCHAR)",
        [periodo],
    ).fetchone()[0]
    tiene_prev = con.execute(
        f"SELECT COUNT(*) FROM historia WHERE CAST({COL_PERIODO} AS VARCHAR) = ?",
        [mes_prev],
    ).fetchone()[0] > 0

    df_mes = con.execute(
        f"SELECT * FROM historia WHERE CAST({COL_PERIODO} AS VARCHAR) = ?",
        [periodo],
    ).df()

    # Paso 02: Calidad PRE
    t_paso = time.perf_counter()
    df_limpio = ejecutar_calidad_pre(
        con=con,
        df_mes=df_mes,
        periodo=periodo,
        mes_anterior_esperado=mes_prev if tiene_prev else None,
        col_periodo=COL_PERIODO,
    )
    con.execute("INSERT INTO tiempos VALUES (?, 'paso02_calidad_pre', ?)", [periodo, time.perf_counter() - t_paso])

    # Paso 03: Feature Engineering
    t_paso = time.perf_counter()
    df_fe = construir_features(
        con=con,
        df_mes=df_limpio,
        periodo=periodo,
        vars_numericas=VARS_FE,
        lags=[1, 2],
        col_periodo=COL_PERIODO,
    )
    con.execute("INSERT INTO tiempos VALUES (?, 'paso03_fe', ?)", [periodo, time.perf_counter() - t_paso])

    # Paso 05: Score
    t_paso = time.perf_counter()
    ejecutar_score(
        con=con,
        df_mes=df_fe,
        periodo=periodo,
        ruta_modelo="modelos/modelo_e1.txt",
        estrategia="E1_estatico",
        top_k_envios=top_k_envios,
        es_campeona=True,
    )
    con.execute("INSERT INTO tiempos VALUES (?, 'paso05_score', ?)", [periodo, time.perf_counter() - t_paso])

    # Paso 06: Ganancia realizada con lag
    t_paso = time.perf_counter()
    res_gan = actualizar_ganancia_realizada(
        con=con,
        periodo=periodo,
        estrategia="E1_estatico",
    )
    con.execute("INSERT INTO tiempos VALUES (?, 'paso06_target_lag', ?)", [periodo, time.perf_counter() - t_paso])

    tiempo_total = time.perf_counter() - t0
    file_hash = calcular_hash_archivo(parquet_path)

    con.execute(
        """
        INSERT OR REPLACE INTO meses_procesados (periodo, estado, tiempo_total_seg, hash_archivo)
        VALUES (?, 'ok', ?, ?)
        """,
        [periodo, tiempo_total, file_hash],
    )
    generar_dashboard(con)
    print(
        f"[{periodo}] Completado en {tiempo_total:.2f}s | Estado ganancia: {res_gan['estado']} "
        f"| Ganancia realizada: {res_gan['ganancia_realizada']}"
    )

def main():
    parser = argparse.ArgumentParser(description="Orquestador mensual del pipeline de churn")
    parser.add_argument("periodo", help="Período en formato YYYYMM, ej. 202001")
    parser.add_argument("--top-k", type=int, default=4500, help="Cantidad de envíos de corte")
    args = parser.parse_args()
    procesar_mes(args.periodo, top_k_envios=args.top_k)

if __name__ == "__main__":
    main()
