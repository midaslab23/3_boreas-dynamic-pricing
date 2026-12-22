# src/viz.py
"""
Gráficas de Bóreas en Altair (ya viene con Streamlit).

Cada función recibe los datos ya calculados y regresa una gráfica. Aquí no se
calcula ningún precio. Cada zona y cada producto conserva siempre su color, y
lo que hay que mirar primero lleva brillo.
"""
from __future__ import annotations

import altair as alt
import numpy as np
import pandas as pd

from ui.diseno import nombre

TONO, CLARO = "#FF6AC6", "#FFB0E0"
TEXTO, TEXTO_2, LINEA, PISTA, TARJETA = "#F6F3EC", "#B4BACB", "#30374B", "#262C3D", "#181C29"
SERIES = ["#FF6AC6", "#5CC8FF", "#FFD84A", "#4EE0C9", "#A98BFF", "#FF9A5A"]
ZONAS = {"Centro": "#5CC8FF", "Norte": "#FFD84A", "Sur": "#FF6AC6"}
PRODUCTOS = dict(zip(
    ["hel_choc", "hel_vain", "malt_vain", "pal_fruta", "past_alm", "tarro_500"],
    ["#FF9A5A", "#FFD84A", "#A98BFF", "#FF6AC6", "#4EE0C9", "#5CC8FF"],
))
MESES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
DIAS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]

# Fechas en español sin depender del idioma del navegador.
_FECHA = f"{MESES}[month(datum.value)] + ' ' + date(datum.value)"
_FECHA_LARGA = f"{MESES}[month(datum.value)] + ' ' + year(datum.value)"


# ── Piezas comunes ───────────────────────────────────────────────────────────
def _escala(claves) -> alt.Scale:
    """Color fijo por zona, producto o tienda: no cambia al filtrar."""
    claves = list(claves)
    fijos = {**ZONAS, **PRODUCTOS, **{nombre(k): v for k, v in PRODUCTOS.items()}}
    return alt.Scale(domain=claves, range=[fijos.get(c, SERIES[i % len(SERIES)]) for i, c in enumerate(claves)])


def colores(grupos) -> dict[str, str]:
    """Nombre y color de cada serie, para escribir la leyenda fuera de la gráfica."""
    escala = _escala(grupos).to_dict()
    return dict(zip(escala["domain"], escala["range"]))


def _terminar(g: alt.TopLevelMixin, alto: int | None = 300, ancho_y: int = 62, columnas: int = 3):
    if alto:
        g = g.properties(height=alto)
    return (
        g.configure(background="transparent")
        .configure_view(stroke=None)
        .configure_axis(
            gridColor=LINEA, gridOpacity=0.55, domain=False, ticks=False,
            labelColor=TEXTO_2, titleColor=TEXTO_2, labelFontSize=14, titleFontSize=14,
            titleFontWeight=400, labelPadding=8, titlePadding=12,
        )
        .configure_axisX(grid=False)
        # Reserva el ancho de las etiquetas: Vega las mide antes de que cargue Lexend.
        .configure_axisY(minExtent=ancho_y, labelLimit=0)
        .configure_legend(
            orient="top", title=None, labelColor=TEXTO, labelFontSize=14,
            symbolStrokeWidth=4, symbolSize=140, columnPadding=28, rowPadding=6, labelLimit=240, columns=columnas,
        )
        .configure_title(color=TEXTO, fontSize=16, fontWeight=600, anchor="start", offset=12)
    )


def _neon(base: alt.Chart, color: str, ancho: float = 3.5) -> alt.LayerChart:
    """Línea con halo: tres trazos anchos y tenues debajo del principal."""
    halos = [base.mark_line(color=color, strokeWidth=w, opacity=o, strokeJoin="round", tooltip=None)
             for w, o in ((18, 0.07), (11, 0.12), (6, 0.22))]
    return alt.layer(*halos, base.mark_line(color=color, strokeWidth=ancho, strokeJoin="round"))


def _dinero(titulo: str, **kw) -> alt.Axis:
    return alt.Axis(title=titulo, format="$,.0f", **kw)


# ── 1. Curvas del optimizador ────────────────────────────────────────────────
def _curva(p_grid, valores, p_opt, v_opt, titulo, eje_y, color, actual, formato, alto):
    df = pd.DataFrame({"precio": p_grid, "valor": valores})
    y = alt.Y("valor:Q", axis=eje_y, scale=alt.Scale(zero=False, nice=True))
    base = alt.Chart(df).encode(
        x=alt.X("precio:Q", axis=_dinero("Precio", tickCount=5), scale=alt.Scale(nice=False, zero=False)),
        y=y,
        tooltip=[alt.Tooltip("precio:Q", title="Precio", format="$,.2f"),
                 alt.Tooltip("valor:Q", title=titulo, format=formato)],
    )
    capas = [_neon(base, color)]
    if actual:
        capas.append(alt.Chart(pd.DataFrame({"precio": [actual]})).mark_rule(
            color=TEXTO_2, strokeDash=[6, 5], strokeWidth=1.5).encode(
            x="precio:Q", tooltip=[alt.Tooltip("precio:Q", title="Precio actual", format="$,.2f")]))
    punto = alt.Chart(pd.DataFrame({"precio": [p_opt], "valor": [v_opt]})).encode(
        x="precio:Q", y="valor:Q",
        tooltip=[alt.Tooltip("precio:Q", title="Precio óptimo", format="$,.2f"),
                 alt.Tooltip("valor:Q", title=titulo, format=formato)])
    capas += [punto.mark_circle(size=620, color=color, opacity=0.25),
              punto.mark_circle(size=150, color=TEXTO, opacity=1)]
    return alt.layer(*capas).properties(height=alto)


def plot_objective(p_grid, objective, optimal_idx, obj_label, prices_seen, p_test, v_test,
                   current_price=None):
    """Ganancia (o ingreso) según el precio, con el precio que se está probando."""
    g = _curva(p_grid, objective, p_grid[optimal_idx], objective[optimal_idx], obj_label,
               _dinero(None, tickCount=5), TONO, current_price, "$,.0f", 300)
    banda = alt.Chart(pd.DataFrame({
        "a": [max(prices_seen[0], p_grid[0])], "b": [min(prices_seen[1], p_grid[-1])],
    })).mark_rect(color=PISTA, opacity=0.6).encode(
        x=alt.X("a:Q", scale=alt.Scale(nice=False, zero=False)), x2="b:Q")
    prueba = alt.Chart(pd.DataFrame({"precio": [p_test], "valor": [v_test]})).encode(
        x="precio:Q", y="valor:Q",
        tooltip=[alt.Tooltip("precio:Q", title="Tu precio", format="$,.2f"),
                 alt.Tooltip("valor:Q", title=obj_label, format="$,.0f")])
    return _terminar(alt.layer(banda, g, prueba.mark_circle(size=230, color=CLARO, opacity=1),
                               prueba.mark_circle(size=60, color="#2A0419", opacity=1)), None)


def plot_demand(p_grid, q_pred, optimal_idx, current_price=None):
    return _terminar(_curva(
        p_grid, q_pred, p_grid[optimal_idx], q_pred[optimal_idx], "Cantidad estimada",
        alt.Axis(title=None, format=",.0f", tickCount=5), "#5CC8FF", current_price, ",.0f", 260), None)


def plot_elasticity(p_grid, elasticity, optimal_idx):
    g = _curva(p_grid, elasticity, p_grid[optimal_idx], elasticity[optimal_idx], "Elasticidad",
               alt.Axis(title=None, format=".1f", tickCount=5), "#A98BFF", None, ".2f", 260)
    unitaria = alt.Chart(pd.DataFrame({"y": [-1]})).mark_rule(
        color=TEXTO_2, strokeDash=[6, 5], strokeWidth=1.5).encode(y="y:Q")
    return _terminar(alt.layer(unitaria, g), None)


# ── 2. Comparación de modelos ────────────────────────────────────────────────
def plot_model_comparison(summary_df: pd.DataFrame, product: str):
    """Error de prueba de un producto; el modelo ganador va en rosa.

    Todos los productos comparten escala para poder compararlos entre sí.
    """
    df = summary_df[summary_df["product"] == product]
    base = alt.Chart(df).encode(
        y=alt.Y("model:N", title=None, sort=["LightGBM", "LinearRegression"],
                axis=alt.Axis(labelExpr="datum.label == 'LinearRegression' ? 'Regresión lineal' : datum.label"), scale=alt.Scale(paddingInner=0.3)),
        x=alt.X("test_RMSE:Q", axis=None, scale=alt.Scale(domain=[0, float(summary_df["test_RMSE"].max()) * 1.95])))
    barras = base.mark_bar(cornerRadius=8).encode(
        color=alt.condition("datum.is_best", alt.value(TONO), alt.value("#5E6886")),
        tooltip=[alt.Tooltip("model:N", title="Modelo"), alt.Tooltip("test_RMSE:Q", title="RMSE", format=".1f"),
                 alt.Tooltip("test_R2:Q", title="R²", format=".3f")])
    texto = base.transform_calculate(
        t="format(datum.test_RMSE, '.0f') + '  (R² ' + format(datum.test_R2, '.2f') + ')'"
    ).mark_text(align="left", dx=8, color=TEXTO, fontSize=14).encode(text="t:N")
    return _terminar(barras + texto, 84, ancho_y=122)


# ── 3 y 4. Mapas producto × zona ─────────────────────────────────────────────
def _mapa(df, valor, formato, escala, tooltip):
    """Productos en renglones y zonas en columnas, para que quepa en el celular."""
    df = df.assign(producto=df["product"].map(nombre))
    base = alt.Chart(df).encode(
        x=alt.X("zone:N", title=None, axis=alt.Axis(labelAngle=0, orient="top", labelOverlap=False, labelFlush=False)),
        y=alt.Y("producto:N", title=None),
        tooltip=[alt.Tooltip("producto:N", title="Producto"), alt.Tooltip("zone:N", title="Zona"),
                 alt.Tooltip(f"{valor}:Q", title=tooltip, format=formato)],
    )
    celdas = base.mark_rect(cornerRadius=8, stroke=TARJETA, strokeWidth=4).encode(
        color=alt.Color(f"{valor}:Q", scale=escala, legend=None))
    numeros = base.mark_text(fontSize=15, fontWeight=600, color=TEXTO).encode(
        text=alt.Text(f"{valor}:Q", format=formato))
    return _terminar(celdas + numeros, 46 * df["producto"].nunique() + 30, ancho_y=150)


def plot_elasticity_heatmap(opt_df: pd.DataFrame):
    escala = alt.Scale(domain=[-2.5, -1, 0], range=["#A3246F", "#4A2A48", "#262C3D"], clamp=True, interpolate="rgb")
    return _mapa(opt_df, "elasticity", ".2f", escala, "Elasticidad")


def plot_price_delta_heatmap(opt_df: pd.DataFrame):
    if "price_delta_pct" not in opt_df.columns:
        return None
    tope = max(1.0, float(opt_df["price_delta_pct"].abs().max()))
    escala = alt.Scale(domain=[-tope, 0, tope], range=["#A8264A", "#262C3D", "#2F7A3C"], interpolate="rgb")
    return _mapa(opt_df, "price_delta_pct", "+.1f", escala, "% de cambio")


def plot_weekday(hm_data: pd.DataFrame):
    """Promedio de unidades por día de la semana, una línea por producto."""
    df = hm_data.rename_axis(index="dia").reset_index().melt("dia", var_name="codigo", value_name="unidades")
    df["producto"] = df["codigo"].map(nombre)
    return _terminar(alt.Chart(df).mark_line(point=True, strokeWidth=2.4).encode(
        x=alt.X("dia:N", sort=DIAS, title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y("unidades:Q", axis=alt.Axis(title=None, format=",.0f", tickCount=5)),
        color=alt.Color("producto:N", scale=_escala(sorted(df["producto"].unique())), legend=None),
        tooltip=["producto:N", "dia:N", alt.Tooltip("unidades:Q", format=",.0f")]))


# ── 5. Barras y series ───────────────────────────────────────────────────────
def plot_units_by_zone(agg: pd.DataFrame):
    """Unidades por producto y zona. Espera product_code, zone y units."""
    df = agg.assign(producto=agg["product_code"].map(nombre))
    zonas = sorted(df["zone"].unique())
    return _terminar(alt.Chart(df).mark_bar(cornerRadiusTopRight=5, cornerRadiusBottomRight=5).encode(
        y=alt.Y("producto:N", title=None, sort=alt.EncodingSortField("units", op="sum", order="descending"),
                scale=alt.Scale(paddingInner=0.28)),
        yOffset=alt.YOffset("zone:N", scale=alt.Scale(paddingInner=0.12)),
        x=alt.X("units:Q", axis=alt.Axis(title=None, format="~s", tickCount=4, grid=True)),
        color=alt.Color("zone:N", scale=_escala(zonas), legend=None),
        tooltip=[alt.Tooltip("producto:N", title="Producto"), alt.Tooltip("zone:N", title="Zona"),
                 alt.Tooltip("units:Q", title="Unidades", format=",.0f")],
    ), 64 * df["producto"].nunique() + 50, ancho_y=150)


def plot_store_revenue(rev_store: pd.Series):
    df = rev_store.rename("ingreso").rename_axis("tienda").reset_index()
    base = alt.Chart(df).encode(
        y=alt.Y("tienda:N", sort="-x", title=None),
        x=alt.X("ingreso:Q", axis=None, scale=alt.Scale(domainMax=float(df["ingreso"].max()) * 1.75)))
    return _terminar(
        base.mark_bar(cornerRadius=8, color=TONO).encode(
            tooltip=[alt.Tooltip("tienda:N", title="Tienda"), alt.Tooltip("ingreso:Q", title="Ingreso", format="$,.0f")])
        + base.mark_text(align="left", dx=8, color=TEXTO, fontSize=14).encode(text=alt.Text("ingreso:Q", format="$,.0f")),
        ancho_y=118)


def plot_series(df: pd.DataFrame, valor: str, titulo: str, formato: str = ",.0f", alto: int = 320,
                orden: list[str] | None = None):
    """Series semanales. Espera date, grupo y la columna `valor`.

    La leyenda va fuera, con ui.leyenda(colores(...)), para que se acomode en el celular.
    """
    grupos = orden or sorted(df["grupo"].unique())
    return _terminar(alt.Chart(df).mark_line(strokeWidth=2.4, strokeJoin="round").encode(
        x=alt.X("date:T", title=None, axis=alt.Axis(labelExpr=_FECHA_LARGA, tickCount=4, labelOverlap=True, labelSeparation=24)),
        y=alt.Y(f"{valor}:Q", axis=alt.Axis(title=None, format=formato, tickCount=5), scale=alt.Scale(zero=False)),
        color=alt.Color("grupo:N", scale=_escala(grupos), sort=grupos, legend=None),
        tooltip=[alt.Tooltip("date:T", title="Semana", format="%d/%m/%Y"), alt.Tooltip("grupo:N", title="Serie"),
                 alt.Tooltip(f"{valor}:Q", title=titulo, format=formato)],
    ), alto)


def overview_data(df_ml: pd.DataFrame, top_n: int = 6) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Unidades por producto y zona, y tendencia semanal de los tres primeros."""
    top_prods = (
        df_ml.groupby("product_code")["units"]
        .sum().sort_values(ascending=False)
        .head(top_n).index.tolist()
    )
    sub = df_ml[df_ml["product_code"].isin(top_prods)]
    agg = sub.groupby(["product_code", "zone"])["units"].sum().reset_index()
    partes = []
    for prod in top_prods[:3]:
        ts = (
            df_ml[df_ml["product_code"] == prod]
            .set_index("date")["units"]
            .resample("W").sum()
            .rolling(4, center=True).mean()
        )
        partes.append(ts.rename("units").reset_index().assign(grupo=nombre(prod)))
    return agg, pd.concat(partes).dropna(subset=["units"])


# ── 6. Modelos por dentro ────────────────────────────────────────────────────
PAPELES = {"Precio": TONO, "La que más pesa": "#FFD84A", "Las demás": "#5E6886"}


def plot_importance(imp_df: pd.DataFrame):
    """Importancia por variable: el precio en rosa y la más importante en amarillo."""
    tope = imp_df["importance"].max()
    df = imp_df.assign(papel=np.select(
        [imp_df["feature"] == "unit_price_mean", imp_df["importance"] == tope],
        ["Precio", "La que más pesa"], "Las demás"))
    base = alt.Chart(df).encode(y=alt.Y("feature:N", sort=df["feature"].tolist()[::-1], title=None),
                                x=alt.X("importance:Q", axis=None, scale=alt.Scale(domainMax=float(tope) * 1.18)))
    return _terminar(
        base.mark_bar(cornerRadius=6).encode(
            color=alt.Color("papel:N", legend=None, scale=alt.Scale(domain=list(PAPELES), range=list(PAPELES.values()))),
            tooltip=[alt.Tooltip("feature:N", title="Variable"), alt.Tooltip("importance:Q", title="Divisiones", format=",.0f")])
        + base.mark_text(align="left", dx=6, color=TEXTO, fontSize=14).encode(text=alt.Text("importance:Q", format=",.0f")),
        max(240, 34 * len(df)), ancho_y=176)


def plot_partial(df: pd.DataFrame):
    """Demanda según el precio, una línea por zona. Espera precio, unidades y zona."""
    return _terminar(alt.Chart(df).mark_line(strokeWidth=3, strokeJoin="round").encode(
        x=alt.X("precio:Q", axis=_dinero("Precio", tickCount=6), scale=alt.Scale(nice=False, zero=False)),
        y=alt.Y("unidades:Q", axis=alt.Axis(title=None, format=",.0f", tickCount=5), scale=alt.Scale(zero=False)),
        color=alt.Color("zona:N", scale=_escala(sorted(df["zona"].unique()))),
        tooltip=[alt.Tooltip("zona:N", title="Zona"), alt.Tooltip("precio:Q", title="Precio", format="$,.2f"),
                 alt.Tooltip("unidades:Q", title="Unidades por semana", format=",.0f")],
    ))


def plot_fit(fechas, real, estimado, etiqueta: str, color: str):
    """Ventas reales contra lo que estimó un modelo."""
    df = pd.DataFrame({"fecha": pd.to_datetime(fechas), "Real": real, etiqueta: estimado}).reset_index()
    largo = df.melt(["index", "fecha"], var_name="serie", value_name="unidades")
    return _terminar(alt.Chart(largo).mark_line(strokeWidth=2.2, strokeJoin="round").encode(
        x=alt.X("fecha:T", title=None, axis=alt.Axis(labelExpr=_FECHA, tickCount=4, labelOverlap=True, labelSeparation=24)),
        y=alt.Y("unidades:Q", axis=alt.Axis(title=None, format=",.0f", tickCount=5)),
        color=alt.Color("serie:N", sort=["Real", etiqueta],
                        scale=alt.Scale(domain=["Real", etiqueta], range=["#8F9AB8", color])),
        order="index:Q",
        tooltip=[alt.Tooltip("fecha:T", title="Semana", format="%d/%m/%Y"), alt.Tooltip("serie:N", title="Serie"),
                 alt.Tooltip("unidades:Q", title="Unidades", format=",.0f")],
    ), 260)


def plot_residuals(series: dict[str, np.ndarray], colores: list[str]):
    df = pd.concat([pd.DataFrame({"n": range(len(v)), "error": v, "serie": k}) for k, v in series.items()])
    return _terminar(alt.Chart(df).mark_area(opacity=0.45, line=True).encode(
        x=alt.X("n:Q", title="Observaciones de la prueba, en orden", axis=alt.Axis(tickCount=6)),
        y=alt.Y("error:Q", stack=None, axis=alt.Axis(title=None, format=",.0f", tickCount=5)),
        color=alt.Color("serie:N", scale=alt.Scale(domain=list(series), range=colores)),
        tooltip=[alt.Tooltip("serie:N", title="Modelo"), alt.Tooltip("error:Q", title="Error", format=",.0f")],
    ), 240)


# ── 7. Temperatura ───────────────────────────────────────────────────────────
def plot_temp_scatter(df: pd.DataFrame):
    zonas = sorted(df["zone"].dropna().unique())
    return _terminar(alt.Chart(df[["temperatura", "units", "zone"]]).mark_circle(size=55, opacity=0.6).encode(
        x=alt.X("temperatura:Q", title="Temperatura (°C)", scale=alt.Scale(zero=False), axis=alt.Axis(tickCount=6)),
        y=alt.Y("units:Q", axis=alt.Axis(title=None, format=",.0f", tickCount=5)),
        color=alt.Color("zone:N", scale=_escala(zonas)),
        tooltip=[alt.Tooltip("zone:N", title="Zona"), alt.Tooltip("temperatura:Q", title="°C", format=".1f"),
                 alt.Tooltip("units:Q", title="Unidades", format=",.0f")],
    ))


def plot_seasonality(monthly: pd.DataFrame, columna: str, formato: str, color: str, alto: int = 190):
    """Una medida por mes. Temperatura y ventas van en gráficas separadas, no en doble eje."""
    df = monthly.assign(mes=[MESES[int(m) - 1] for m in monthly["month"]])
    base = alt.Chart(df).encode(
        x=alt.X("mes:N", sort=MESES, title=None, axis=alt.Axis(labelAngle=-90, labelOverlap=False)),
        y=alt.Y(f"{columna}:Q", axis=None, scale=alt.Scale(domainMax=float(df[columna].max()) * 1.15)),
        tooltip=[alt.Tooltip("mes:N", title="Mes"), alt.Tooltip(f"{columna}:Q", title="Promedio", format=formato)])
    return _terminar(
        base.mark_bar(cornerRadiusTopLeft=6, cornerRadiusTopRight=6, color=color)
        + base.mark_text(dy=-10, color=TEXTO, fontSize=14).encode(text=alt.Text(f"{columna}:Q", format=formato)), alto, ancho_y=0)
