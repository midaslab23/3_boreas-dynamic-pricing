"""El cono de Bóreas, que se llena según qué tan bueno es el precio elegido.

Vive en su propio archivo para que el servidor publicado lo cargue siempre completo:
al actualizarse sin reiniciar, puede conservar en memoria la versión anterior de `diseno.py`.
"""

from __future__ import annotations

from html import escape

import streamlit as st

from ui.diseno import _HELADO, _imagen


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
