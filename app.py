# app.py
"""
Bóreas · Precio óptimo por zona
Ejecutar: streamlit run app.py
"""
import sys
import warnings
warnings.filterwarnings("ignore")
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

import numpy as np
import pandas as pd
import streamlit as st

from src import viz
from src.etl       import load_sales, load_masters, build_canonical
from src.features  import build_weekly_ml, get_feature_lists
from src.models    import load_pipeline, load_summary
from src.optimizer import load_optimization, build_price_grid_X, find_optimal_price
from ui import diseno as ui
from ui.cono import cono

# ── Page config ──────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Bóreas | Precio óptimo",
    page_icon="assets/iconos/helado.svg",
    layout="wide",
)

ARTIFACTS = Path("artifacts")
DATA_PATH = Path("data")


def grafica(g) -> None:
    st.altair_chart(g, width="stretch")


# ── Cached data loaders ───────────────────────────────────────────────────────
@st.cache_data(show_spinner="Cargando datos de ventas…")
def get_df_ml() -> pd.DataFrame | None:
    parquet_path = ARTIFACTS / "df_ml.parquet"

    # Load from parquet only if it exists AND has unit_cost (not stale)
    if parquet_path.exists():
        df = pd.read_parquet(parquet_path)
        if "unit_cost" in df.columns and df["unit_cost"].notna().any():
            return df
        # parquet is stale — fall through to rebuild

    # Try to rebuild from raw data
    candidates = ["source", "data", "ventas", "sales"]
    raw_path = None
    for name in candidates:
        p = Path(name)
        if p.exists() and list(p.glob("sales_*.xlsx")):
            raw_path = p
            break

    if raw_path is None:
        # Return stale parquet anyway if nothing else available
        if parquet_path.exists():
            return pd.read_parquet(parquet_path)
        return None

    sales = load_sales(str(raw_path))
    df_products, df_stores = load_masters(str(raw_path))
    df_canonical = build_canonical(sales, df_products, df_stores)
    df_ml = build_weekly_ml(df_canonical)
    ARTIFACTS.mkdir(exist_ok=True)
    df_ml.to_parquet(parquet_path, index=False)
    return df_ml


@st.cache_data(show_spinner="Cargando artefactos de modelos…")
def get_summary() -> pd.DataFrame | None:
    return load_summary(ARTIFACTS)


@st.cache_data(show_spinner="Cargando tabla de precios óptimos…")
def get_opt_df() -> pd.DataFrame | None:
    return load_optimization(ARTIFACTS)


# ════════════════════════════════════════════════════════════════════════════
#  PRECIO: optimizador interactivo
# ════════════════════════════════════════════════════════════════════════════
def page_optimizer(df_ml: pd.DataFrame) -> None:
    num_features, cat_features = get_feature_lists(df_ml)
    products = sorted(df_ml["product_code"].dropna().unique())
    zones    = sorted(df_ml["zone"].dropna().unique())

    # ── Producto y zona ───────────────────────────────────────────
    encabezado = st.container()
    col_prod, col_zona = st.columns([3, 1])
    with col_prod:
        product = st.pills("Producto", products, format_func=ui.nombre, required=True, wrap=True, key="precio_prod",
                           default="hel_vain" if "hel_vain" in products else products[0])
    with col_zona:
        zone = st.pills("Zona", zones, default=zones[-1], required=True, wrap=True, key="precio_zona")
    encabezado.title(f"¿A cuánto vendo {ui.con_articulo(product)}?")

    pipe = load_pipeline(product, ARTIFACTS)
    if pipe is None:
        st.warning("No hay modelo entrenado para este producto. Ejecuta el pipeline primero.")
        return

    principal = st.container()

    # ── Rango y costo ─────────────────────────────────────────────
    prod_prices = df_ml.loc[df_ml["product_code"] == product, "unit_price_mean"].dropna()
    pmin  = float(prod_prices.min() * 0.85)
    pmax  = float(prod_prices.max() * 1.25)
    default_cost = None
    if "unit_cost" in df_ml.columns:
        uc = df_ml.loc[df_ml["product_code"] == product, "unit_cost"].dropna()
        default_cost = float(uc.mean()) if not uc.empty else None
    with st.expander("Cambiar el costo o el rango de precios", icon=":material/tune:"):
        c1, c2 = st.columns(2, gap="large")
        with c1:
            unit_cost = st.number_input(
                "Costo unitario ($)",
                min_value=0.0, max_value=500.0,
                value=float(round(default_cost, 2)) if default_cost else 0.0,
                step=0.5,
                help="Opcional. Si lo dejas en 0, se maximiza el ingreso en lugar de la ganancia.",
            )
        with c2:
            p_range = st.slider(
                "Rango de precios a explorar ($)",
                min_value=float(round(pmin, 1)),
                max_value=float(round(pmax, 1)),
                value=(float(round(pmin, 1)), float(round(pmax, 1))),
                step=0.5,
            )
    if unit_cost == 0.0:
        unit_cost = None

    # ── Compute ───────────────────────────────────────────────────
    p_grid = np.linspace(p_range[0], p_range[1], 200)
    try:
        Xgrid  = build_price_grid_X(df_ml, product, zone, p_grid, num_features, cat_features)
        q_pred = pipe.predict(Xgrid)
        q_pred = np.clip(q_pred, 0, None)
        opt    = find_optimal_price(p_grid, q_pred, unit_cost)
    except Exception as e:
        st.error(f"Error al predecir: {e}")
        return

    current_mean = float(
        df_ml.loc[(df_ml["product_code"] == product) & (df_ml["zone"] == zone), "unit_price_mean"].mean()
    )
    e_val = opt["elasticity_at_optimum"]
    objetivo = ui.objetivo(opt["objective_label"])
    # Curva plana y óptimo en la orilla: el modelo no distingue entre precios.
    sin_respuesta = e_val is not None and abs(e_val) < 0.01 and opt["optimal_idx"] == len(p_grid) - 1

    # ── Prueba un precio (solo lee la curva ya calculada) ─────────
    lo, hi = float(p_grid[0]), float(p_grid[-1])
    clave = f"prueba_{product}_{zone}"
    en_rango = lambda p: float(min(hi, max(lo, p)))
    st.session_state[clave] = en_rango(st.session_state.get(clave, current_mean))

    def usar(precio: float) -> None:
        st.session_state[clave] = en_rango(precio)

    with principal, st.container(key="tarjeta_precio"):
        col_cono, col_datos = st.columns([1, 2], gap="large", vertical_alignment="center")
        with col_datos:
            zona_cifra = st.container()
            precio = st.slider("Prueba un precio", min_value=lo, max_value=hi, step=0.01, format="$%.2f",
                               key=clave, label_visibility="collapsed")
            cantidad = float(np.interp(precio, p_grid, q_pred))
            valor    = float(np.interp(precio, p_grid, opt["objective_curve"]))
            with zona_cifra:
                ui.cifra("Prueba un precio", f"${precio:,.2f}")
            ui.datos([(f"${valor:,.0f}", f"{objetivo} por tienda a la semana"), (f"{cantidad:,.0f}", "Piezas vendidas")])
            with st.container(horizontal=True):
                st.button(f"{'Tope explorado' if sin_respuesta else 'Precio óptimo'}: ${opt['optimal_price']:.2f}",
                          type="primary", on_click=usar, args=(opt["optimal_price"],))
                st.button(f"Precio actual: ${current_mean:.2f}", on_click=usar, args=(current_mean,))
        with col_cono:
            # Vacío es el peor precio del rango y lleno el mejor; el texto dice cuánto se pierde de verdad.
            parte = valor / opt["max_objective"] if opt["max_objective"] > 0 else 0.0
            peor  = float(np.nanmin(opt["objective_curve"]))
            tramo = opt["max_objective"] - peor
            lleno = (valor - peor) / tramo if tramo > 0 else 1.0
            antes = st.session_state.get("cono_antes", 0.0)
            falta = max(0.0, 1 - parte) * 100
            pie = ("Estás en el mejor precio" if falta < 0.5 else
                   f"Dejas de ganar {falta:.0f}% frente al mejor precio" if parte > 0 else "Con este precio pierdes dinero")
            cono(lleno, pie, antes, "Lleno es el mejor precio del rango, no el más alto. Vacío, el peor.")
            st.session_state["cono_antes"] = lleno

        # ── Interpretation ────────────────────────────────────────
        if sin_respuesta:
            ui.nota("Fuera de los precios que ya se han cobrado, el modelo deja las ventas fijas aunque suba el precio, "
                    "así que siempre empuja al tope del rango. Aquí conviene probar precios reales antes de decidir.", alerta=True)
        elif e_val is not None:
            if e_val < -1:
                ui.nota(f"Elasticidad = {e_val:.2f}: la demanda en esta zona es elástica. Un aumento de 1% en precio "
                        f"reduce las ventas en {abs(e_val):.1f}%. Podría considerarse bajar el precio para crecer en volumen.")
            elif e_val > -1:
                ui.nota(f"Elasticidad = {e_val:.2f}: la demanda es inelástica. Los clientes en {zone} son poco sensibles "
                        "al precio. Existe margen para subir sin perder mucho volumen.")

    # ── Result metrics ────────────────────────────────────────────
    with st.container(key="tarjeta_resultado"):
        ui.titulo("precio", f"{objetivo} según el precio")
        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("Precio actual promedio", f"${current_mean:.2f}")
        m2.metric("Precio óptimo",          f"${opt['optimal_price']:.2f}",
                  delta=f"{(opt['optimal_price']/current_mean - 1)*100:+.1f}%", delta_color="off")
        m3.metric("Cantidad estimada",      f"{opt['optimal_qty']:.0f}")
        m4.metric(f"{objetivo} máxim{'a' if objetivo == 'Ganancia' else 'o'}", f"${opt['max_objective']:,.0f}")
        e_label = (
            "Elástico (sensible)" if e_val is not None and e_val < -1
            else "Inelástico" if e_val is not None
            else "—"
        )
        m5.metric("Elasticidad en óptimo", f"{e_val:.3f}" if e_val else "—", delta=e_label,
                  delta_color="off", delta_arrow="off")

        visto = df_ml.loc[(df_ml["product_code"] == product) & (df_ml["zone"] == zone), "unit_price_mean"]
        grafica(viz.plot_objective(
            p_grid, opt["objective_curve"], opt["optimal_idx"], objetivo,
            (float(visto.min()), float(visto.max())), precio, valor, current_mean,
        ))
        ui.nota(f"El punto blanco es el óptimo y el rosa, tu precio. La línea punteada marca el precio actual y la franja, "
                f"los precios que sí se han cobrado (${visto.min():.2f} a ${visto.max():.2f}); fuera de ella, el modelo extrapola.")

    c1, c2 = st.columns(2)
    with c1, st.container(key="tarjeta_demanda"):
        st.subheader("Demanda estimada")
        grafica(viz.plot_demand(p_grid, q_pred, opt["optimal_idx"], current_mean))
        ui.nota("Piezas por tienda a la semana.")
    with c2, st.container(key="tarjeta_elasticidad"):
        st.subheader("Elasticidad del precio")
        grafica(viz.plot_elasticity(p_grid, opt["elasticity_curve"], opt["optimal_idx"]))
        ui.nota("Debajo de la línea punteada (−1), la demanda es sensible al precio.")

    # ── Raw data table ────────────────────────────────────────────
    with st.expander("Ver tabla de datos (precio, demanda y objetivo)", icon=":material/table:"):
        step = max(1, len(p_grid) // 40)
        tbl = pd.DataFrame({
            "Precio ($)":        p_grid[::step].round(2),
            "Cantidad estimada": q_pred[::step].round(1),
            objetivo:            opt["objective_curve"][::step].round(2),
            "Elasticidad":       opt["elasticity_curve"][::step].round(3),
        })
        st.dataframe(tbl)


# ════════════════════════════════════════════════════════════════════════════
#  RESUMEN
# ════════════════════════════════════════════════════════════════════════════
def page_dashboard(df_ml: pd.DataFrame, opt_df: pd.DataFrame | None) -> None:
    st.title("Así va la heladería")

    # ── Compute financials ────────────────────────────────────────
    total_rev   = df_ml["revenue"].sum()
    total_units = int(df_ml["units"].sum())
    n_products  = df_ml["product_code"].nunique()
    n_stores    = df_ml["store_code"].nunique()

    # cost & profit — only if unit_cost is available
    has_cost = "unit_cost" in df_ml.columns and df_ml["unit_cost"].notna().any()
    if has_cost:
        df_ml = df_ml.copy()
        df_ml["cost_total"]  = df_ml["unit_cost"] * df_ml["units"]
        df_ml["profit"]      = df_ml["revenue"] - df_ml["cost_total"]
        total_cost   = df_ml["cost_total"].sum()
        total_profit = df_ml["profit"].sum()
        margin_pct   = total_profit / total_rev * 100 if total_rev > 0 else 0
    else:
        total_cost = total_profit = margin_pct = None

    with st.container(key="tarjeta_kpi"):
        # ── KPI row 1: financials ─────────────────────────────────
        if has_cost:
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Ingreso total",   f"${total_rev:,.0f}")
            c2.metric("Costo total",     f"${total_cost:,.0f}")
            c3.metric("Ganancia total",  f"${total_profit:,.0f}")
            c4.metric("Margen bruto",    f"{margin_pct:.1f}%")
        else:
            c1, c2 = st.columns(2)
            c1.metric("Ingreso total",    f"${total_rev:,.0f}")
            c2.metric("Unidades totales", f"{total_units:,}")
            st.caption("Agrega `unit_cost` en `products.xlsx` para ver ganancia y margen.")

        # ── KPI row 2: operacionales ──────────────────────────────
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Unidades totales",  f"{total_units:,}")
        c2.metric("Precio promedio",   f"${df_ml['unit_price_mean'].mean():.2f}")
        c3.metric("Productos",         n_products)
        c4.metric("Tiendas",           n_stores)

    # ── Sales overview ────────────────────────────────────────────
    agg, tendencia = viz.overview_data(df_ml)
    with st.container(key="tarjeta_zonas"):
        ui.titulo("ventas", "Unidades por producto y zona")
        ui.leyenda(viz.colores(sorted(agg["zone"].unique())))
        grafica(viz.plot_units_by_zone(agg))
    with st.container(key="tarjeta_tendencia"):
        ui.titulo("helado", "Tendencia de los tres más vendidos")
        orden = list(tendencia["grupo"].unique())
        ui.leyenda(viz.colores(orden))
        grafica(viz.plot_series(tendencia, "units", "Unidades", orden=orden))
        ui.nota("Unidades por semana, media móvil de cuatro semanas.")

    # ── Optimization summary table ────────────────────────────────
    if opt_df is not None:
        with st.container(key="tarjeta_optimos"):
            ui.titulo("precio", "Precios óptimos por producto y zona")

            def _color_delta(val):
                if pd.isna(val):
                    return ""
                color = "#B7F542" if val > 0 else "#FF7A8F"
                return f"color: {color}; font-weight: bold"

            display_cols = [
                "product", "zone", "current_price_mean", "optimal_price",
                "price_delta_pct", "elasticity", "objective_label",
            ]
            present = [c for c in display_cols if c in opt_df.columns]
            tabla = opt_df[present].assign(
                product=opt_df["product"].map(ui.nombre),
                objective_label=opt_df["objective_label"].map(ui.objetivo),
            )
            styled = (
                tabla
                .style
                .map(_color_delta, subset=["price_delta_pct"] if "price_delta_pct" in present else [])
                .format({
                    "current_price_mean": "${:.2f}",
                    "optimal_price":      "${:.2f}",
                    "price_delta_pct":    "{:+.1f}%",
                    "elasticity":         "{:.3f}",
                }, na_rep="—")
            )
            st.dataframe(styled, height=320, hide_index=True, column_config={
                "product": "Producto", "zone": "Zona", "current_price_mean": "Precio actual",
                "optimal_price": "Precio óptimo", "price_delta_pct": "Cambio",
                "elasticity": "Elasticidad", "objective_label": "Se maximiza",
            })

        with st.container(key="tarjeta_mapa_elasticidad"):
            ui.titulo("mapa", "Mapa de elasticidad")
            grafica(viz.plot_elasticity_heatmap(opt_df))
            ui.nota("Más rosa es más sensible al precio. Menor que −1 es elástico; mayor que −1, inelástico.")
        ajuste = viz.plot_price_delta_heatmap(opt_df)
        if ajuste is not None:
            with st.container(key="tarjeta_mapa_ajuste"):
                ui.titulo("mapa", "Ajuste recomendado de precio (%)")
                grafica(ajuste)
                ui.nota("Verde es subir y rojo es bajar.")


# ════════════════════════════════════════════════════════════════════════════
#  VENTAS: explorador de datos
# ════════════════════════════════════════════════════════════════════════════
def page_explorer(df_ml: pd.DataFrame) -> None:
    st.title("¿Qué se vende, dónde y cuándo?")

    # ── Filtros ───────────────────────────────────────────────────
    all_zones    = sorted(df_ml["zone"].dropna().unique())
    all_stores   = sorted(df_ml["store_code"].dropna().unique())
    all_products = sorted(df_ml["product_code"].dropna().unique())
    min_date = df_ml["date"].min().date()
    max_date = df_ml["date"].max().date()
    with st.expander("Filtrar por producto, zona, tienda o período", icon=":material/filter_list:"):
        c1, c2 = st.columns(2)
        with c1:
            sel_products = st.multiselect("Producto", all_products, default=all_products, format_func=ui.nombre)
            sel_zones    = st.multiselect("Zona",     all_zones,    default=all_zones)
        with c2:
            sel_stores   = st.multiselect("Tienda",   all_stores,   default=all_stores)
            date_range = st.date_input("Período", value=(min_date, max_date),
                                       min_value=min_date, max_value=max_date, format="DD/MM/YYYY")

    # ── Apply filters ─────────────────────────────────────────────
    df = df_ml.copy()
    if sel_zones:
        df = df[df["zone"].isin(sel_zones)]
    if sel_stores:
        df = df[df["store_code"].isin(sel_stores)]
    if sel_products:
        df = df[df["product_code"].isin(sel_products)]
    if isinstance(date_range, (list, tuple)) and len(date_range) == 2:
        df = df[(df["date"] >= pd.Timestamp(date_range[0])) &
                (df["date"] <= pd.Timestamp(date_range[1]))]

    if df.empty:
        st.warning("No hay datos con los filtros seleccionados.")
        return

    # ── KPIs filtrados ────────────────────────────────────────────
    with st.container(key="tarjeta_filtrado"):
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Ingreso",         f"${df['revenue'].sum():,.0f}")
        c2.metric("Unidades",        f"{int(df['units'].sum()):,}")
        c3.metric("Precio promedio", f"${df['unit_price_mean'].mean():.2f}")
        c4.metric("Semanas",         f"{df['date'].nunique()}")

    tab1, tab2, tab3, tab4 = st.tabs(["Series de tiempo", "Comparativas", "Temperatura", "Datos crudos"])

    # ── TAB 1: Time series ────────────────────────────────────────
    with tab1:
        ts_group = st.segmented_control("Agrupar por", ["producto", "tienda", "zona"], key="ts_group",
                                        default="producto", required=True, format_func=str.capitalize)
        group_col = {"producto": "product_code", "tienda": "store_code", "zona": "zone"}[ts_group]

        ts_data = df.groupby(["date", group_col])["units"].sum().reset_index()
        series = viz.colores(sorted(ts_data[group_col].map(ui.nombre).unique()))
        with st.container(key="tarjeta_semanal"):
            ui.titulo("ventas", "Unidades vendidas por semana")
            ui.leyenda(series)
            grafica(viz.plot_series(ts_data.assign(grupo=ts_data[group_col].map(ui.nombre)), "units", "Unidades"))

        # precio promedio semanal
        price_data = df.groupby(["date", group_col])["unit_price_mean"].mean().reset_index()
        with st.container(key="tarjeta_precio_semanal"):
            ui.titulo("precio", "Precio promedio semanal")
            ui.leyenda(series)
            grafica(viz.plot_series(price_data.assign(grupo=price_data[group_col].map(ui.nombre)),
                                    "unit_price_mean", "Precio", "$,.0f", 280))

    # ── TAB 2: Comparativas ───────────────────────────────────────
    with tab2:
        with st.container(key="tarjeta_prod_zona"):
            ui.titulo("helado", "Unidades por producto y zona")
            ui.leyenda(viz.colores(sorted(df["zone"].unique())))
            grafica(viz.plot_units_by_zone(df.groupby(["product_code", "zone"])["units"].sum().reset_index()))

        with st.container(key="tarjeta_tiendas"):
            ui.titulo("ventas", "Ingreso por tienda")
            grafica(viz.plot_store_revenue(df.groupby("store_code")["revenue"].sum().sort_values(ascending=True)))

        day_names = viz.DIAS
        df2 = df.copy()
        df2["dow"] = pd.to_datetime(df2["date"]).dt.weekday
        hm_data = (
            df2.groupby(["dow", "product_code"])["units"]
            .mean().unstack(fill_value=0)
            .reindex(range(7))
        )
        hm_data.index = day_names
        with st.container(key="tarjeta_dias"):
            ui.titulo("mapa", "Promedio de unidades por día de la semana")
            if df2["dow"].nunique() > 1:
                ui.leyenda(viz.colores(sorted(ui.nombre(c) for c in hm_data.columns)))
                grafica(viz.plot_weekday(hm_data))
            else:
                ui.nota("Los registros están agrupados por semana y todos caen en lunes, así que todavía no se puede "
                        "comparar entre días. Haría falta conservar el dato diario.")

    # ── TAB 3: Temperatura ────────────────────────────────────────
    with tab3:
        if "temperatura" not in df.columns:
            st.info("No hay columna de temperatura en los datos.")
        else:
            prod_t = st.selectbox("Producto", sel_products or all_products, key="prod_temp", format_func=ui.nombre)
            sub_t  = df[df["product_code"] == prod_t]

            with st.container(key="tarjeta_temperatura"):
                ui.titulo("temperatura", "Unidades vendidas según la temperatura")
                grafica(viz.plot_temp_scatter(sub_t))

            # temperatura media mensual
            sub_t2 = sub_t.copy()
            sub_t2["month"] = pd.to_datetime(sub_t2["date"]).dt.month
            monthly = sub_t2.groupby("month").agg(
                temp=("temperatura", "mean"), units=("units", "mean")
            ).reset_index()
            c1, c2 = st.columns(2)
            with c1, st.container(key="tarjeta_mes_unidades"):
                st.subheader("Unidades promedio por mes")
                grafica(viz.plot_seasonality(monthly, "units", ".2~s", viz.TONO))
            with c2, st.container(key="tarjeta_mes_temp"):
                st.subheader("Temperatura promedio por mes (°C)")
                grafica(viz.plot_seasonality(monthly, "temp", ".0f", "#FF9A5A"))

            # correlación por zona
            corr_rows = []
            for z in sub_t["zone"].dropna().unique():
                zd = sub_t[sub_t["zone"] == z]
                if len(zd) > 5:
                    r = zd[["temperatura", "units"]].corr().iloc[0, 1]
                    corr_rows.append({"Zona": z, "Correlación (r)": round(r, 3),
                                      "Interpretación": "Alta" if abs(r) > 0.5 else "Moderada" if abs(r) > 0.3 else "Baja"})
            if corr_rows:
                st.subheader("Correlación entre temperatura y ventas, por zona")
                st.dataframe(pd.DataFrame(corr_rows), hide_index=True)

    # ── TAB 4: Raw data ───────────────────────────────────────────
    with tab4:
        st.subheader(f"{len(df):,} registros semanales con estos filtros")
        st.dataframe(
            df.sort_values("date", ascending=False).reset_index(drop=True),
            height=400,
        )
        csv = df.to_csv(index=False).encode("utf-8")
        st.download_button("Descargar CSV", csv, "datos_filtrados.csv", "text/csv", icon=":material/download:")


# ════════════════════════════════════════════════════════════════════════════
#  MODELOS: comparación y cómo deciden
# ════════════════════════════════════════════════════════════════════════════
def page_model_comparison(summary: pd.DataFrame, df_ml: pd.DataFrame | None = None) -> None:
    st.title("¿Qué modelo acierta más?")
    ui.nota("Regresión lineal contra LightGBM. Si el modelo complejo no le gana al lineal, no sirve de extra.")

    tab1, tab2, tab3 = st.tabs(["Comparación de métricas", "Cómo decide LightGBM", "Regresión lineal vs ML"])

    # ── TAB 1: Metrics comparison ─────────────────────────────────
    with tab1:
        with st.container(key="tarjeta_error"):
            ui.titulo("modelos", "Error de cada modelo por producto")
            ui.nota("RMSE en la prueba: menos es mejor. El ganador va en rosa.")
            for i, prod in enumerate(sorted(summary["product"].unique())):
                if i % 2 == 0:
                    columnas = st.columns(2, gap="large")
                with columnas[i % 2]:
                    st.markdown(f"**{ui.nombre(prod)}**")
                    grafica(viz.plot_model_comparison(summary, prod))

        with st.container(key="tarjeta_veredicto"):
            ui.titulo("helado", "Veredicto por producto")
            best_rows = (
                summary[summary["is_best"]] if "is_best" in summary.columns
                else summary.loc[summary.groupby("product")["test_RMSE"].idxmin()]
            )
            lgbm_wins = (best_rows["model"] == "LightGBM").sum()
            lr_wins   = (best_rows["model"] == "LinearRegression").sum()

            c1, c2 = st.columns(2)
            c1.metric("Victorias LightGBM",        lgbm_wins)
            c2.metric("Victorias Regresión Lineal", lr_wins)

            if lr_wins > 0:
                ui.nota(f"La regresión lineal ganó en {lr_wins} producto(s). Considera agregar más features o más datos históricos para que LightGBM pueda aprender mejor.")

            for _, row in best_rows.iterrows():
                is_lgbm = row["model"] == "LightGBM"
                ui.veredicto(
                    ui.nombre(row["product"]), row["model"],
                    f'RMSE={row["test_RMSE"]:.2f} | MAE={row["test_MAE"]:.2f} | R²={row["test_R2"]:.3f}',
                    destacado=is_lgbm,
                )

        with st.expander("Ver tabla de métricas", icon=":material/table:"):
            st.dataframe(
                summary.drop(columns=["is_best"], errors="ignore"),
                height=320, hide_index=True,
            )

    # ── TAB 2: Feature importance & what LightGBM learned ────────
    with tab2:
        st.markdown("""
        ### ¿Cómo decide LightGBM la demanda estimada?

        LightGBM construye ~400 árboles de decisión en secuencia.
        Cada árbol aprende a corregir los errores del anterior (*boosting*).
        La **importancia de features** mide cuántas veces cada variable
        fue usada para hacer una división en todos los árboles.
        """)

        if df_ml is None:
            st.info("Carga los datos para ver importancia de features.")
        else:
            # Load LightGBM pipelines and extract feature importances
            from src.features import get_feature_lists
            from src.models   import load_pipeline

            num_features, cat_features = get_feature_lists(df_ml)
            products = sorted(summary["product"].unique())

            sel_prod = st.selectbox("Producto para análisis", products, key="fi_prod", format_func=ui.nombre)
            pipe = load_pipeline(sel_prod, ARTIFACTS)

            if pipe is None:
                st.warning("No se encontró pipeline para este producto. Corre el pipeline primero.")
            else:
                # Check if it's LightGBM
                estimator = pipe.named_steps.get("est")
                is_lgbm   = hasattr(estimator, "feature_importances_")

                if is_lgbm:
                    # Get feature names after OHE
                    pre = pipe.named_steps["pre"]
                    try:
                        ohe_names = list(pre.named_transformers_["ohe"].get_feature_names_out(cat_features))
                    except Exception:
                        ohe_names = []
                    feat_names = ohe_names + num_features
                    importances = estimator.feature_importances_

                    # Trim to matching length
                    n = min(len(feat_names), len(importances))
                    feat_names   = feat_names[:n]
                    importances  = importances[:n]

                    # Aggregate OHE dummies back to their source feature
                    agg_imp: dict[str, float] = {}
                    for name, imp in zip(feat_names, importances):
                        # OHE features look like "zone__Norte", "store_code__NLE-ALL-01"
                        base = name.split("__")[0] if "__" in name else name
                        agg_imp[base] = agg_imp.get(base, 0) + imp

                    imp_df = (
                        pd.DataFrame({"feature": list(agg_imp), "importance": list(agg_imp.values())})
                        .sort_values("importance", ascending=True)
                    )

                    with st.container(key="tarjeta_importancia"):
                        ui.titulo("modelos", f"Qué pesa más en {ui.nombre(sel_prod).lower()}")
                        price_row = imp_df[imp_df["feature"] == "unit_price_mean"]
                        if not price_row.empty:
                            pct = price_row["importance"].iloc[0] / imp_df["importance"].sum() * 100
                            ui.nota(f"El precio explica el {pct:.0f}% de las decisiones del modelo.")
                        ui.leyenda(viz.PAPELES)
                        grafica(viz.plot_importance(imp_df))

                    st.markdown("""
                    **Cómo leer este gráfico:**
                    - **`unit_price_mean`** (rosa): cuánto pesa el precio en las predicciones
                    - **La que más pesa** (amarillo): el mayor driver de demanda
                    - Si el precio NO está entre los top 3, el modelo encontró que otros factores
                      (temperatura, quincena, historial) importan más que el precio mismo
                    """)

                else:
                    st.info(f"El mejor modelo para {ui.nombre(sel_prod).lower()} es Regresión Lineal: no hay importancia de features de árbol. Ve a la pestaña de comparación para ver por qué.")

                # Partial dependence: price effect holding others constant
                parciales = []

                from src.optimizer import build_price_grid_X
                zones = sorted(df_ml["zone"].dropna().unique())

                for z in zones:
                    prod_prices = df_ml.loc[df_ml["product_code"] == sel_prod, "unit_price_mean"].dropna()
                    if prod_prices.empty:
                        continue
                    p_grid = np.linspace(float(prod_prices.min()*0.85), float(prod_prices.max()*1.15), 150)
                    try:
                        Xg     = build_price_grid_X(df_ml, sel_prod, z, p_grid, num_features, cat_features)
                        q_pred = np.clip(pipe.predict(Xg), 0, None)
                        parciales.append(pd.DataFrame({"precio": p_grid, "unidades": q_pred, "zona": z}))
                    except Exception:
                        pass
                if parciales:
                    with st.container(key="tarjeta_parcial"):
                        ui.titulo("precio", "Demanda por semana según el precio")
                        ui.nota("Cómo cambia la demanda predicha al variar solo el precio, manteniendo todo lo demás constante en su mediana.")
                        grafica(viz.plot_partial(pd.concat(parciales)))
                        ui.nota("Las curvas distintas por zona muestran que el modelo aprendió niveles de demanda diferentes para cada mercado.")

    # ── TAB 3: Linear vs LightGBM visual comparison ───────────────
    with tab3:
        st.markdown("""
        ### Regresión lineal vs LightGBM: ¿qué diferencia hay en la práctica?

        La regresión lineal asume que la demanda cae (o sube) siempre a la misma tasa con el precio,
        independientemente del contexto. LightGBM puede aprender que la pendiente cambia según
        la temporada, la zona o el historial reciente.
        """)

        if df_ml is None:
            st.info("Carga los datos para ver la comparación visual.")
        else:
            from src.features import get_feature_lists
            from src.models   import load_pipeline, _get_models
            from sklearn.linear_model import LinearRegression as LR

            num_features, cat_features = get_feature_lists(df_ml)
            products = sorted(summary["product"].unique())
            sel_prod2 = st.selectbox("Producto", products, key="lr_prod", format_func=ui.nombre)

            sub = df_ml[df_ml["product_code"] == sel_prod2].sort_values("date").reset_index(drop=True)
            if len(sub) < 20:
                st.warning("Pocos datos para este producto.")
            else:
                X = sub[num_features + cat_features].copy()
                for c in cat_features:
                    X[c] = X[c].fillna("__NA__").astype(str)
                y = sub["units"].values.astype(float)
                split = int(0.8 * len(sub))

                # Load best pipeline (LightGBM or LR)
                pipe_best = load_pipeline(sel_prod2, ARTIFACTS)

                # Build a fresh LR pipeline for comparison
                from sklearn.pipeline import Pipeline
                from sklearn.preprocessing import OneHotEncoder, StandardScaler
                from sklearn.compose import ColumnTransformer
                pre_lr = ColumnTransformer([
                    ("ohe", OneHotEncoder(sparse_output=False, handle_unknown="ignore"), cat_features),
                    ("num", "passthrough", num_features),
                ], remainder="drop")
                pipe_lr = Pipeline([("pre", pre_lr), ("scaler", StandardScaler()), ("est", LR())])
                pipe_lr.fit(X.iloc[:split], y[:split])

                dates_test = sub["date"].iloc[split:].values
                y_test     = y[split:]
                y_pred_best = np.clip(pipe_best.predict(X.iloc[split:]), 0, None) if pipe_best else y_test
                y_pred_lr   = np.clip(pipe_lr.predict(X.iloc[split:]), 0, None)

                from sklearn.metrics import mean_absolute_error, r2_score
                rmse_best = float(np.sqrt(np.mean((y_test - y_pred_best)**2)))
                rmse_lr   = float(np.sqrt(np.mean((y_test - y_pred_lr)**2)))
                r2_best   = r2_score(y_test, y_pred_best)
                r2_lr     = r2_score(y_test, y_pred_lr)

                # Metric comparison
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("RMSE — LightGBM",  f"{rmse_best:.1f}")
                c2.metric("RMSE — Lineal",    f"{rmse_lr:.1f}",
                          delta=f"{rmse_lr - rmse_best:+.1f} vs LightGBM", delta_color="inverse")
                c3.metric("R² — LightGBM",    f"{r2_best:.3f}")
                c4.metric("R² — Lineal",      f"{r2_lr:.3f}",
                          delta=f"{r2_lr - r2_best:+.3f} vs LightGBM", delta_color="inverse")

                # Prediction vs actual plot
                with st.container(key="tarjeta_ajuste_ml"):
                    ui.titulo("ventas", "LightGBM contra las ventas reales")
                    grafica(viz.plot_fit(dates_test, y_test, y_pred_best, "LightGBM", viz.TONO))
                with st.container(key="tarjeta_ajuste_lr"):
                    ui.titulo("ventas", "Regresión lineal: ¿captura los picos?")
                    grafica(viz.plot_fit(dates_test, y_test, y_pred_lr, "Lineal", "#5CC8FF"))

                # Residuals
                with st.container(key="tarjeta_residuales"):
                    ui.titulo("modelos", "Residuales (error = real − predicho)")
                    grafica(viz.plot_residuals({
                        f"LightGBM (RMSE={rmse_best:.1f})": y_test - y_pred_best,
                        f"Lineal (RMSE={rmse_lr:.1f})":     y_test - y_pred_lr,
                    }, [viz.TONO, "#5CC8FF"]))
                    ui.nota("Residuales menores y más centrados en 0 = mejor modelo. Si los patrones del error son sistemáticos (siempre positivos en verano, por ejemplo), el modelo no capturó esa señal.")


# ════════════════════════════════════════════════════════════════════════════
#  PAGE 4: Run Pipeline
# ════════════════════════════════════════════════════════════════════════════
# ════════════════════════════════════════════════════════════════════════════
#  PAGE: Metodología (reemplaza "Ejecutar Pipeline" en producción)
# ════════════════════════════════════════════════════════════════════════════
def page_metodologia() -> None:
    st.title("⚙️ Metodología del Proyecto")

    st.info(
        "**Nota para visitantes:** el pipeline se ejecuta localmente antes de publicar. "
        "Los modelos y datos procesados ya están incluidos en la app.",
        icon="ℹ️",
    )

    st.markdown("---")

    # ── Arquitectura ──────────────────────────────────────────────
    st.subheader("🏗️ Arquitectura del pipeline")
    st.code("""
pricing/
├── generate_data.py   ← Genera datos sintéticos realistas (o conecta a fuente real)
├── run_pipeline.py    ← Orquesta los 4 pasos; se corre localmente
├── src/
│   ├── etl.py         ← Carga y normaliza sales_*.xlsx + masters
│   ├── features.py    ← Feature engineering (calendario MX, temperatura, lags)
│   ├── models.py      ← LinearRegression (baseline) vs LightGBM
│   ├── optimizer.py   ← Curvas de demanda, elasticidad, precio óptimo
│   └── viz.py         ← Gráficas reutilizables (notebooks + Streamlit)
├── artifacts/         ← Modelos .joblib + CSVs de resultados (output del pipeline)
└── app.py             ← Esta app
    """, language="text")

    st.markdown("---")
    st.subheader("🤖 ¿Cómo se usa el Machine Learning aquí?")

    col1, col2 = st.columns(2)
    with col1:
        st.markdown("#### Problema")
        st.markdown("""
Queremos saber: si cambiamos el precio de un producto en una zona específica,
¿cuántas unidades se venderán? Esta es una función de demanda, pero no asumimos
ninguna forma (lineal, log-lineal, etc.) — dejamos que los datos la definan.
        """)
        st.markdown("#### Datos de entrada por observación (semana × producto × tienda)")
        st.markdown("""
| Feature | Descripción |
|---|---|
| `unit_price_mean` | Precio promedio ← variable de decisión |
| `units_lag1/2/4` | Demanda histórica (memoria del sistema) |
| `temperatura` | Temperatura semanal por zona |
| `es_quincena` | Efecto quincena (MX) |
| `es_vacaciones` | Vacaciones escolares |
| `es_semana_santa` | Semana Santa |
| `promo_days` | Días con promoción |
| `zone`, `store_code` | Identidad del mercado |
        """)

    with col2:
        st.markdown("#### Modelos comparados")
        st.markdown("""
**LinearRegression (baseline)**
- Ajusta `Q = β₀ + β₁·precio + β₂·temp + ...`
- Elasticidad constante en toda la curva
- Rápido, interpretable, pero no captura interacciones

**LightGBM (challenger)**
- Ensemble de ~400 árboles de decisión (boosting)
- Cada árbol corrige los errores del anterior
- Captura: *"en Norte + verano + quincena, el precio importa más"*
- Validación: **TimeSeriesSplit** (no data leakage del futuro)

**Regla de oro:** si LightGBM no supera a la regresión lineal en RMSE de test,
el modelo complejo no sirve de nada.
        """)
        st.markdown("#### Cómo se obtiene la elasticidad")
        st.markdown(r"""
La elasticidad no es un parámetro del modelo — es una *consecuencia* de la curva.

**Paso 1:** fijar todos los features en sus medianas (condición típica)

**Paso 2:** variar solo el precio en 200 puntos de min a max

**Paso 3:** predecir $\hat{Q}(P)$ → curva de demanda

**Paso 4:** calcular numéricamente:
$$E(P) = \frac{dQ}{dP} \cdot \frac{P}{Q}$$

**Paso 5:** evaluar $E$ en el precio óptimo → el número que aparece en la app

Como la curva puede ser no lineal (con LightGBM), la elasticidad **cambia en cada punto de precio**.
        """)

    st.markdown("---")
    st.subheader("💡 ¿Por qué ML y no solo elasticidad clásica?")
    st.markdown("""
La elasticidad clásica (OLS de log-precio vs log-cantidad) asume una sola pendiente
para todos los contextos. El ML permite que la respuesta al precio sea distinta según:

- **Zona:** Norte puede ser más sensible que Sur
- **Temporada:** en verano la demanda del helado es menos elástica (compran de todos modos)
- **Quincena:** los clientes tienen más dinero y son menos sensibles al precio
- **Historial:** si la semana pasada hubo promo y compraron mucho, esta semana compran menos

El precio óptimo que calcula la app incorpora todo eso — no es solo la intersección
de una línea de demanda con el costo marginal.
    """)

    st.markdown("---")
    st.subheader("🔄 Para actualizar los datos")
    st.code("""
# 1. Agrega o actualiza tus archivos sales_*.xlsx en la carpeta source/
# 2. Corre el pipeline localmente:
python run_pipeline.py

# 3. Commit y push de los artefactos actualizados:
git add artifacts/
git commit -m "update models and price optimization"
git push
    """, language="bash")



# ════════════════════════════════════════════════════════════════════════════
#  Main router
# ════════════════════════════════════════════════════════════════════════════
def precio() -> None:
    df_ml = get_df_ml()
    if df_ml is None:
        st.warning("No hay datos cargados. Ejecuta el pipeline primero.")
    else:
        page_optimizer(df_ml)


def resumen() -> None:
    df_ml = get_df_ml()
    if df_ml is None:
        st.warning("No se encontraron datos. Coloca tus archivos `sales_*.xlsx` en la carpeta `data/` y ejecuta el pipeline.")
    else:
        page_dashboard(df_ml, get_opt_df())


def ventas() -> None:
    df_ml = get_df_ml()
    if df_ml is None:
        st.warning("No hay datos cargados. Ejecuta el pipeline primero.")
    else:
        page_explorer(df_ml)


def modelos() -> None:
    summary = get_summary()
    if summary is None:
        st.warning("No hay resultados de modelos. Ejecuta el pipeline primero.")
    else:
        page_model_comparison(summary, get_df_ml())


def main() -> None:
    ui.cargar_estilo()
    paginas = [
        st.Page(precio,  title="Precio",  icon=":material/sell:", default=True),
        st.Page(resumen, title="Resumen", icon=":material/dashboard:"),
        st.Page(ventas,  title="Ventas",  icon=":material/show_chart:"),
        st.Page(modelos, title="Modelos", icon=":material/account_tree:"),
    ]
    pagina = st.navigation(paginas, position="top")
    with st.container(key="menu_movil", horizontal=True, gap="xxsmall"):
        for p in paginas:
            st.page_link(p, icon=None, width="content")
    pagina.run()
    ui.pie()


if __name__ == "__main__":
    main()
