"""Piezas visuales de Bóreas. Solo presentación: aquí no se calcula ningún precio.

Todo texto se escapa antes de entrar al HTML, para que un dato nunca se
interprete como código.
"""
from __future__ import annotations

from base64 import b64encode
from html import escape
from pathlib import Path

import streamlit as st

RAIZ = Path(__file__).resolve().parents[1]
ICONOS = RAIZ / "assets" / "iconos"

NOMBRES = {
    "hel_choc":  "Helado de chocolate",
    "hel_vain":  "Helado de vainilla",
    "malt_vain": "Malteada de vainilla",
    "pal_fruta": "Paleta de fruta",
    "past_alm":  "Pasta de almendra",
    "tarro_500": "Tarro 500",
}
OBJETIVOS = {"Profit": "Ganancia", "Revenue (no cost data)": "Ingreso"}

_HELADO = (
    "M46 190C30 190 26 164 48 158C36 118 64 96 84 96C78 58 104 34 130 34"
    "C156 34 182 58 176 96C196 96 224 118 212 158C234 164 230 190 214 190Z"
)


def nombre(codigo: str) -> str:
    """Nombre legible de un producto; si no está en la lista, su código."""
    return NOMBRES.get(codigo, codigo)


def con_articulo(codigo: str) -> str:
    """El producto dentro de una frase: "el helado de vainilla"."""
    texto = nombre(codigo)
    if codigo not in NOMBRES:
        return texto
    return ("el " if texto.startswith(("Helado", "Tarro")) else "la ") + texto[0].lower() + texto[1:]


def objetivo(etiqueta: str) -> str:
    """Nombre en español de lo que se maximiza."""
    return OBJETIVOS.get(etiqueta, etiqueta)


def cargar_estilo() -> None:
    """Aplica assets/style.css y el logo. Llamar una vez, tras set_page_config."""
    st.html(RAIZ / "assets" / "style.css")
    st.logo(str(ICONOS / "logo_boreas.svg"), size="large")


def _imagen(svg: str) -> str:
    # st.html elimina los <svg> en línea; como imagen incrustada sí se conservan.
    return "data:image/svg+xml;base64," + b64encode(svg.encode()).decode("ascii")


def titulo(icono: str, texto: str) -> None:
    """Título de tarjeta con su pictograma neón (nombre del SVG sin extensión)."""
    datos = _imagen((ICONOS / f"{icono}.svg").read_text(encoding="utf-8"))
    st.html(
        f'<div class="b-titulo"><img src="{datos}" alt="">'
        f'<span role="heading" aria-level="2">{escape(texto)}</span></div>'
    )


def cono(proporcion: float, pie: str, desde: float = 0.0, ayuda: str = "") -> None:
    """Cono que se llena según `proporcion` (0 a 1), animado a partir de `desde`."""
    lleno = min(1.0, max(0.0, proporcion))
    # El recorrido pasa de los bordes para que la onda no deje huecos: 0 es vacío y 1, a tope.
    alto, inicio = 176 * lleno, 176 * min(1.0, max(0.0, desde))
    y = 200 - alto
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 10 260 350" width="260" height="350" fill="none" stroke-linecap="round" stroke-linejoin="round">
<style>.n{{animation:s .9s cubic-bezier(.2,.8,.3,1) both}}@keyframes s{{from{{transform:translateY({alto - inicio:.1f}px)}}}}@media (prefers-reduced-motion:reduce){{.n{{animation:none}}}}</style>
<defs><clipPath id="h"><path d="{_HELADO}"/></clipPath><linearGradient id="g" gradientUnits="userSpaceOnUse" x1="0" y1="34" x2="0" y2="190"><stop offset="0" stop-color="#FFB0E0"/><stop offset="1" stop-color="#FF6AC6"/></linearGradient>
<filter id="b" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="7"/></filter></defs>
<g clip-path="url(#h)"><rect width="260" height="200" fill="#361A2E"/><g class="n"><path d="M0 {y:.1f}C60 {y - 14:.1f} 100 {y + 14:.1f} 150 {y:.1f}S230 {y - 10:.1f} 260 {y:.1f}V400H0Z" fill="url(#g)"/></g></g>
<g stroke="#FF6AC6" stroke-width="9" opacity=".55" filter="url(#b)"><path d="{_HELADO}"/><path d="M58 190L130 344L202 190"/></g>
<g stroke="#FF6AC6" stroke-width="4.5"><path d="{_HELADO}"/><path d="M58 190L130 344L202 190 M84 190L148 304 M130 190L166 266 M176 190L112 304 M130 190L94 266"/></g></svg>"""
    st.html(
        f'<div class="b-cono"><img src="{_imagen(svg)}" alt="{escape(pie)}">'
        f'<div class="b-nota" style="margin: 6px auto 0">{escape(pie)}</div>'
        + (f'<div class="b-nota" style="margin: 4px auto 0; font-size: 14px">{escape(ayuda)}</div>' if ayuda else "") + "</div>"
    )


def cifra(etiqueta: str, valor: str) -> None:
    """La cifra principal de la página."""
    st.html(f'<div class="b-nota">{escape(etiqueta)}</div><div class="b-cifra">{escape(valor)}</div>')


def datos(pares: list[tuple[str, str]]) -> None:
    """Cifras secundarias en fila: (valor, etiqueta)."""
    st.html('<div class="b-datos">' + "".join(
        f"<div><b>{escape(v)}</b><span>{escape(e)}</span></div>" for v, e in pares
    ) + "</div>")


def nota(texto: str, alerta: bool = False) -> None:
    """Explicación breve. `alerta` la pinta en rojo: solo para avisos reales."""
    st.html(f'<div class="b-nota{" alerta" if alerta else ""}">{escape(texto)}</div>')


def leyenda(colores: dict[str, str]) -> None:
    """Nombres con su color; se acomodan solos en pantallas angostas."""
    st.html('<div class="b-leyenda">' + "".join(
        f'<span><i style="background: {escape(c)}"></i>{escape(n)}</span>' for n, c in colores.items()
    ) + "</div>")


def veredicto(producto: str, modelo: str, detalle: str, destacado: bool) -> None:
    """Renglón con el modelo ganador de un producto."""
    st.html(
        f'<div class="b-ganador"><b>{escape(producto)}</b>'
        f'<span class="{"gb" if destacado else ""}">{escape(modelo)}</span>'
        f'<span class="detalle">{escape(detalle)}</span></div>'
    )


def pie() -> None:
    """Crédito y aviso, al final de todas las páginas."""
    st.html(
        '<div class="b-pie">Datos sintéticos: el proyecto muestra el método y sus precios no son '
        "recomendaciones para un negocio real.<br>Elaborado por Diego Eduardo Enríquez Hernández · "
        '<a href="https://www.linkedin.com/in/diegoeduardoenriquezhernandez/" target="_blank" rel="noopener">'
        "LinkedIn</a> · Economics · ML/Data Science · Finance</div>"
    )
