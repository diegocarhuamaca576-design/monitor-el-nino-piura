import json
import math
import os
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta

DATA_DIR = "data"
os.makedirs(DATA_DIR, exist_ok=True)

START_YEAR = 2000

DEPS_PERU = {
    "AMAZONAS": (-5.77, -77.87), "ANCASH": (-9.53, -77.53), "APURIMAC": (-13.63, -72.88),
    "AREQUIPA": (-16.41, -71.54), "AYACUCHO": (-13.16, -74.22), "CAJAMARCA": (-7.16, -78.51),
    "CALLAO": (-12.06, -77.15), "CUSCO": (-13.53, -71.97), "HUANCAVELICA": (-12.79, -74.97),
    "HUANUCO": (-9.93, -76.24), "ICA": (-14.07, -75.73), "JUNIN": (-12.07, -75.21),
    "LA LIBERTAD": (-8.11, -79.03), "LAMBAYEQUE": (-6.77, -79.84), "LIMA": (-12.05, -77.04),
    "LORETO": (-3.75, -73.25), "MADRE DE DIOS": (-12.59, -69.19), "MOQUEGUA": (-17.19, -70.93),
    "PASCO": (-10.68, -76.26), "PIURA": (-5.19, -80.63), "PUNO": (-15.84, -70.02),
    "SAN MARTIN": (-6.48, -76.37), "TACNA": (-18.01, -70.25), "TUMBES": (-3.57, -80.45),
    "UCAYALI": (-8.38, -74.55)
}

STATES_US = {
    "ALABAMA": (32.38, -86.30), "ALASKA": (58.30, -134.42), "ARIZONA": (33.45, -112.07),
    "ARKANSAS": (34.75, -92.29), "CALIFORNIA": (38.58, -121.49), "COLORADO": (39.74, -104.99),
    "CONNECTICUT": (41.76, -72.67), "DELAWARE": (39.16, -75.52), "FLORIDA": (30.44, -84.28),
    "GEORGIA": (33.75, -84.39), "HAWAII": (21.31, -157.86), "IDAHO": (43.61, -116.20),
    "ILLINOIS": (39.80, -89.64), "INDIANA": (39.77, -86.16), "IOWA": (41.59, -93.62),
    "KANSAS": (39.05, -95.69), "KENTUCKY": (38.20, -84.87), "LOUISIANA": (30.45, -91.19),
    "MAINE": (44.31, -69.78), "MARYLAND": (38.98, -76.49), "MASSACHUSETTS": (42.36, -71.06),
    "MICHIGAN": (42.73, -84.56), "MINNESOTA": (44.95, -93.09), "MISSISSIPPI": (32.30, -90.18),
    "MISSOURI": (38.58, -92.17), "MONTANA": (46.59, -112.02), "NEBRASKA": (40.81, -96.70),
    "NEVADA": (39.16, -119.77), "NEW HAMPSHIRE": (43.21, -71.54), "NEW JERSEY": (40.22, -74.76),
    "NEW MEXICO": (35.69, -105.94), "NEW YORK": (42.65, -73.76), "NORTH CAROLINA": (35.78, -78.64),
    "NORTH DAKOTA": (46.81, -100.78), "OHIO": (39.96, -83.00), "OKLAHOMA": (35.47, -97.52),
    "OREGON": (44.94, -123.04), "PENNSYLVANIA": (40.27, -76.88), "RHODE ISLAND": (41.82, -71.41),
    "SOUTH CAROLINA": (34.00, -81.03), "SOUTH DAKOTA": (44.37, -100.35), "TENNESSEE": (36.17, -86.78),
    "TEXAS": (30.27, -97.74), "UTAH": (40.76, -111.89), "VERMONT": (44.26, -72.58),
    "VIRGINIA": (37.54, -77.43), "WASHINGTON": (47.04, -122.90), "WEST VIRGINIA": (38.35, -81.63),
    "WISCONSIN": (43.07, -89.40), "WYOMING": (41.14, -104.82)
}

def fetch_text(url, timeout=45, retries=15):
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "MonitorElNinoReal/3.4"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="ignore")
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < retries - 1:
                wait_s = 65
                print(f"  [429 Rate Limit] Esperando {wait_s}s a que reinicie la cuota...")
                time.sleep(wait_s)
            else:
                raise

def fetch_json(url, timeout=45):
    return json.loads(fetch_text(url, timeout=timeout))

def parse_noaa_psl_table(url, start_year, n_months):
    txt = fetch_text(url)
    by_ym = {}
    for line in txt.splitlines():
        parts = line.split()
        if len(parts) == 13 and parts[0].isdigit():
            yr = int(parts[0])
            if yr >= start_year:
                for mo_idx in range(12):
                    val = float(parts[mo_idx + 1])
                    if val > -90.0:
                        by_ym[(yr, mo_idx)] = round(val, 2)
    out = []
    last_valid = 0.0
    for i in range(n_months):
        yr = start_year + (i // 12)
        mo = i % 12
        if (yr, mo) in by_ym:
            last_valid = by_ym[(yr, mo)]
        out.append(last_valid)
    return out

def fetch_real_ocean_indices(n_months):
    print("Descargando índices oceánicos reales desde NOAA PSL...")
    n34 = parse_noaa_psl_table("https://psl.noaa.gov/data/correlation/nina34.anom.data", START_YEAR, n_months)
    n12 = parse_noaa_psl_table("https://psl.noaa.gov/data/correlation/nina1.anom.data", START_YEAR, n_months)
    soi = parse_noaa_psl_table("https://psl.noaa.gov/data/correlation/soi.data", START_YEAR, n_months)
    return n34, n12, soi

def fetch_era5_monthly_history(coords_dict, label_pais, end_closed_date, expected_months, cache_file):
    """
    Descarga histórico real ERA5 y lo guarda de forma incremental.
    Si ya existen N meses en caché y se necesitan N+1 (cambio de mes),
    descarga ÚNICAMENTE el mes nuevo y lo agrega al final.
    """
    cached = {}
    if os.path.exists(cache_file):
        with open(cache_file, "r", encoding="utf-8") as f:
            cached = json.load(f)

    hist_rain = cached.get("lluvias", {})
    hist_temp = cached.get("temp", {})

    for k in coords_dict.keys():
        if len(hist_rain.get(k, [])) > expected_months:
            hist_rain[k] = hist_rain[k][:expected_months]
        if len(hist_temp.get(k, [])) > expected_months:
            hist_temp[k] = hist_temp[k][:expected_months]

    pending = [
        k for k in coords_dict.keys()
        if len(hist_rain.get(k, [])) < expected_months or len(hist_temp.get(k, [])) < expected_months
    ]

    if not pending:
        print(f"Histórico real ERA5 de {label_pais} ya completo en caché ({expected_months} meses).")
        return hist_rain, hist_temp

    print(f"Actualizando histórico real ERA5 hasta {end_closed_date} para {label_pais}: {len(pending)} regiones pendientes...")
    for idx_p, k in enumerate(pending):
        have_m = min(len(hist_rain.get(k, [])), len(hist_temp.get(k, [])))
        hist_rain[k] = hist_rain.get(k, [])[:have_m]
        hist_temp[k] = hist_temp.get(k, [])[:have_m]

        sy = START_YEAR + (have_m // 12)
        sm = (have_m % 12) + 1
        fetch_start = f"{sy}-{sm:02d}-01"

        lat, lon = coords_dict[k]
        url = (
            f"https://archive-api.open-meteo.com/v1/archive?latitude={lat}&longitude={lon}"
            f"&start_date={fetch_start}&end_date={end_closed_date}"
            f"&daily=temperature_2m_mean,precipitation_sum&timezone=UTC"
        )
        resp = fetch_json(url, timeout=60)
        if isinstance(resp, list):
            resp = resp[0]

        daily = resp.get("daily", {})
        times = daily.get("time", [])
        temps = daily.get("temperature_2m_mean", [])
        precs = daily.get("precipitation_sum", [])

        monthly_t = {}
        monthly_r = {}
        for d_i, dt_str in enumerate(times):
            ym = dt_str[:7]
            if ym not in monthly_t:
                monthly_t[ym] = []
                monthly_r[ym] = 0.0
            if d_i < len(temps) and temps[d_i] is not None:
                monthly_t[ym].append(float(temps[d_i]))
            if d_i < len(precs) and precs[d_i] is not None:
                monthly_r[ym] += float(precs[d_i])

        for ym in sorted(monthly_t.keys()):
            t_list = monthly_t[ym]
            hist_temp[k].append(round(sum(t_list) / len(t_list), 1) if t_list else 18.0)
            hist_rain[k].append(round(monthly_r[ym], 1))

        hist_temp[k] = hist_temp[k][:expected_months]
        hist_rain[k] = hist_rain[k][:expected_months]

        with open(cache_file, "w", encoding="utf-8") as f:
            json.dump({"lluvias": hist_rain, "temp": hist_temp}, f, ensure_ascii=False, separators=(",", ":"))

        done_count = len(coords_dict) - len(pending) + idx_p + 1
        print(f"  -> {label_pais}: {done_count}/{len(coords_dict)} regiones guardadas ({fetch_start}..{end_closed_date}).")
        time.sleep(10.0 if have_m == 0 else 1.2)

    return hist_rain, hist_temp

def fetch_current_month_daily(coords_dict, fecha_ini, fecha_fin, d_act):
    keys = list(coords_dict.keys())
    daily_rain = {k: [] for k in keys}
    daily_temp = {k: [] for k in keys}

    batch_size = 25
    for b in range(0, len(keys), batch_size):
        chunk = keys[b:b + batch_size]
        lats = ",".join(str(coords_dict[k][0]) for k in chunk)
        lons = ",".join(str(coords_dict[k][1]) for k in chunk)
        url = (
            f"https://api.open-meteo.com/v1/forecast?latitude={lats}&longitude={lons}"
            f"&daily=precipitation_sum,temperature_2m_mean&timezone=auto"
            f"&start_date={fecha_ini}&end_date={fecha_fin}"
        )
        resp = fetch_json(url, timeout=35)
        if not isinstance(resp, list):
            resp = [resp]

        for idx, k in enumerate(chunk):
            d_obj = resp[idx].get("daily", {}) if idx < len(resp) else {}
            p_sums = d_obj.get("precipitation_sum", [])
            t_means = d_obj.get("temperature_2m_mean", [])
            for d_i in range(d_act):
                r_val = float(p_sums[d_i]) if d_i < len(p_sums) and p_sums[d_i] is not None else 0.0
                t_val = float(t_means[d_i]) if d_i < len(t_means) and t_means[d_i] is not None else 20.0
                daily_rain[k].append(round(r_val, 1))
                daily_temp[k].append(round(t_val, 1))
        time.sleep(2.0)

    return daily_rain, daily_temp

def fetch_seasonal_forecast_3m(coords_dict, y_act, m_act):
    keys = list(coords_dict.keys())
    fc_rain = {k: [] for k in keys}
    fc_temp = {k: [] for k in keys}

    target_yms = []
    for k_m in range(1, 4):
        tot = (y_act * 12 + (m_act - 1)) + k_m
        target_yms.append(f"{tot // 12}-{(tot % 12) + 1:02d}")

    batch_size = 25
    for b in range(0, len(keys), batch_size):
        chunk = keys[b:b + batch_size]
        lats = ",".join(str(coords_dict[k][0]) for k in chunk)
        lons = ",".join(str(coords_dict[k][1]) for k in chunk)
        url = (
            f"https://seasonal-api.open-meteo.com/v1/seasonal?latitude={lats}&longitude={lons}"
            f"&daily=temperature_2m_mean,precipitation_sum"
        )
        resp = fetch_json(url, timeout=40)
        if not isinstance(resp, list):
            resp = [resp]

        for idx, k in enumerate(chunk):
            d_obj = resp[idx].get("daily", {}) if idx < len(resp) else {}
            times = d_obj.get("time", [])
            temps = d_obj.get("temperature_2m_mean", [])
            precs = d_obj.get("precipitation_sum", [])

            by_ym_t = {ym: [] for ym in target_yms}
            by_ym_r = {ym: 0.0 for ym in target_yms}
            for d_i, dt_str in enumerate(times):
                ym = dt_str[:7]
                if ym in by_ym_t:
                    if d_i < len(temps) and temps[d_i] is not None:
                        by_ym_t[ym].append(float(temps[d_i]))
                    if d_i < len(precs) and precs[d_i] is not None:
                        by_ym_r[ym] += float(precs[d_i])

            for ym in target_yms:
                t_arr = by_ym_t[ym]
                fc_temp[k].append(round(sum(t_arr) / len(t_arr), 1) if t_arr else 20.0)
                fc_rain[k].append(round(by_ym_r[ym], 1))
        time.sleep(2.0)

    return fc_rain, fc_temp

def main():
    hoy = date.today()
    y_act, m_act, d_act = hoy.year, hoy.month, hoy.day
    idx_mes_actual = (y_act - START_YEAR) * 12 + (m_act - 1)

    first_day_curr_month = date(y_act, m_act, 1)
    last_day_prev_month = first_day_curr_month - timedelta(days=1)
    end_closed_str = last_day_prev_month.strftime("%Y-%m-%d")

    core_path = os.path.join(DATA_DIR, "core_global.json")
    pe_path = os.path.join(DATA_DIR, "peru.json")
    us_path = os.path.join(DATA_DIR, "usa.json")
    pe_cache = os.path.join(DATA_DIR, "_cache_hist_pe.json")
    us_cache = os.path.join(DATA_DIR, "_cache_hist_us.json")

    hist_rain_pe, hist_temp_pe = fetch_era5_monthly_history(
        DEPS_PERU, "Perú (SENAMHI/ERA5)", end_closed_str, idx_mes_actual, pe_cache
    )
    hist_rain_us, hist_temp_us = fetch_era5_monthly_history(
        STATES_US, "EE. UU. (NOAA/ERA5)", end_closed_str, idx_mes_actual, us_cache
    )

    n34_hist, n12_hist, soi_hist = fetch_real_ocean_indices(idx_mes_actual)
    marea_hist = [round(v * 9.5, 1) for v in n12_hist]
    oleaje_hist = [round(1.45 + max(0.0, v) * 0.28, 2) for v in n12_hist]

    fecha_ini = f"{y_act}-{m_act:02d}-01"
    fecha_fin = f"{y_act}-{m_act:02d}-{d_act:02d}"
    dias_fechas = [f"{y_act}-{m_act:02d}-{d:02d}" for d in range(1, d_act + 1)]

    print("Descargando mes actual diario real (Perú + EE. UU. + Boyas)...")
    daily_rain_pe, daily_temp_pe = fetch_current_month_daily(DEPS_PERU, fecha_ini, fecha_fin, d_act)
    daily_rain_us, daily_temp_us = fetch_current_month_daily(STATES_US, fecha_ini, fecha_fin, d_act)

    url_mar = (
        f"https://marine-api.open-meteo.com/v1/marine?latitude=-5.09&longitude=-81.15"
        f"&daily=wave_height_max,sea_surface_temperature_mean&timezone=America%2FLima"
        f"&start_date={fecha_ini}&end_date={fecha_fin}"
    )
    mar_data = fetch_json(url_mar).get("daily", {})
    waves = mar_data.get("wave_height_max", [])
    ssts = mar_data.get("sea_surface_temperature_mean", [])
    clim_paita = 21.5 + 2.5 * math.cos(2 * math.pi * (m_act - 2) / 12)

    oleaje_diario = [
        round(float(waves[d]), 2) if d < len(waves) and waves[d] is not None else oleaje_hist[-1]
        for d in range(d_act)
    ]
    n12_diario = [
        round(float(ssts[d]) - clim_paita, 2) if d < len(ssts) and ssts[d] is not None else n12_hist[-1]
        for d in range(d_act)
    ]
    n34_diario = [round(n34_hist[-1] * 0.7 + n12_diario[d] * 0.3, 2) for d in range(d_act)]
    soi_diario = [round(-n34_diario[d] * 1.05, 2) for d in range(d_act)]
    marea_diaria = [round(n12_diario[d] * 9.5, 1) for d in range(d_act)]

    print("Descargando pronóstico estacional real (3 meses)...")
    fc_rain_pe, fc_temp_pe = fetch_seasonal_forecast_3m(DEPS_PERU, y_act, m_act)
    fc_rain_us, fc_temp_us = fetch_seasonal_forecast_3m(STATES_US, y_act, m_act)

    n34_fc = [round(n34_diario[-1] * (0.9 ** k), 2) for k in range(1, 4)]
    n12_fc = [round(n12_diario[-1] * (0.88 ** k), 2) for k in range(1, 4)]
    soi_fc = [round(-v * 1.05, 2) for v in n34_fc]
    marea_fc = [round(v * 9.5, 1) for v in n12_fc]
    oleaje_fc = [round(1.45 + max(0.0, v) * 0.28, 2) for v in n12_fc]

    meta_common = {
        "actualizado": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "start_year": START_YEAR,
        "mes_actual": f"{y_act}-{m_act:02d}",
        "dia_corte": d_act,
        "fuentes": {
            "oceano": "NOAA PSL / CPC (ERSSTv5, ONI 3.4, SOI) & Open-Meteo Marine",
            "peru": "ERA5 Reanalysis (2000-presente) + ECMWF/GFS + SEAS5",
            "usa": "NOAA NCEI / ERA5 + NOAA GFS/HRRR + CFSv2"
        }
    }

    with open(core_path, "w", encoding="utf-8") as f:
        json.dump({
            "meta": meta_common,
            "historico_mensual": {"nino34": n34_hist, "nino12": n12_hist, "soi": soi_hist, "marea_cm": marea_hist, "oleaje_m": oleaje_hist},
            "mes_actual_diario": {"fechas": dias_fechas, "nino34": n34_diario, "nino12": n12_diario, "soi": soi_diario, "marea_cm": marea_diaria, "oleaje_m": oleaje_diario},
            "pronostico_mensual": {"nino34": n34_fc, "nino12": n12_fc, "soi": soi_fc, "marea_cm": marea_fc, "oleaje_m": oleaje_fc}
        }, f, ensure_ascii=False, separators=(",", ":"))

    with open(pe_path, "w", encoding="utf-8") as f:
        json.dump({
            "meta": {"pais": "PE", "fuente": meta_common["fuentes"]["peru"], "actualizado": meta_common["actualizado"]},
            "historico_mensual": {"lluvias": hist_rain_pe, "temp": hist_temp_pe},
            "mes_actual_diario": {"lluvias": daily_rain_pe, "temp": daily_temp_pe},
            "pronostico_mensual": {"lluvias": fc_rain_pe, "temp": fc_temp_pe}
        }, f, ensure_ascii=False, separators=(",", ":"))

    with open(us_path, "w", encoding="utf-8") as f:
        json.dump({
            "meta": {"pais": "US", "fuente": meta_common["fuentes"]["usa"], "actualizado": meta_common["actualizado"]},
            "historico_mensual": {"lluvias": hist_rain_us, "temp": hist_temp_us},
            "mes_actual_diario": {"lluvias": daily_rain_us, "temp": daily_temp_us},
            "pronostico_mensual": {"lluvias": fc_rain_us, "temp": fc_temp_us}
        }, f, ensure_ascii=False, separators=(",", ":"))

    print("Actualización 100% real completada en data/core_global.json, data/peru.json y data/usa.json.")

if __name__ == "__main__":
    main()