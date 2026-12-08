"""Hoja de estilos y componentes HTML de la interfaz de Tortas Jaibo.

Todos los colores, tamaños, espacios y esquinas vienen de interfaz/tema.py como variables CSS (--c-*, --t-*, --e-*,
--r-*, --s-*). No escribas colores ni tamaños sueltos aquí: agrégalos al tema. Guía: docs/DISENO.md.
"""

from __future__ import annotations

import html
import re

from . import tema
from .iconos import icono, jaiba

# Alias para el código que ya los importaba
ROJO = tema.COLOR["rojo"]
ROJO_OSCURO = tema.COLOR["rojo_oscuro"]
CREMA = tema.COLOR["fondo"]
MANTEQUILLA = tema.COLOR["mantequilla"]
MANTEQUILLA_SUAVE = tema.COLOR["superficie_suave"]
CARBON = tema.COLOR["carbon"]
TEXTO_SUAVE = tema.COLOR["texto_suave"]
BORDE = tema.COLOR["borde"]
VERDE = tema.COLOR["verde"]

_REGLAS = """
  .block-container, [data-testid="stMainBlockContainer"] { padding-top: calc(var(--e-8) * 2); max-width: var(--ancho); }
  /* Celular: la barra superior de Streamlit (botón del menú) ocupa ~56 px y tapaba el saludo */
  @media (max-width: 640px) { .block-container, [data-testid="stMainBlockContainer"] { padding-top: calc(var(--e-8) * 2); } }
  h1, h2, h3, h4 { color:var(--c-carbon); letter-spacing:-.01em; }

  /* ---------- Barra lateral ---------- */
  .jb-marca { display:flex; align-items:center; gap:var(--e-3); margin:calc(-1 * var(--e-2)) 0 var(--e-3); }
  .jb-marca .nombre { font-weight:800; font-size:var(--t-lg); color:var(--c-carbon); letter-spacing:.06em; line-height:1.05; }
  .jb-marca .nombre span { color:var(--c-rojo); }
  .jb-marca .lema { font-size:var(--t-xs); color:var(--c-texto-suave); font-style:italic; margin-top:var(--e-1); }
  .jb-seccion { display:flex; align-items:center; gap:var(--e-2); margin:var(--e-5) 0 var(--e-2); font-size:var(--t-xs);
                font-weight:700; letter-spacing:.08em; text-transform:uppercase; color:var(--c-texto-seccion); }
  .jb-seccion svg { color:var(--c-rojo); }
  .jb-chip { display:flex; gap:var(--e-2); align-items:flex-start; padding:var(--e-2) var(--e-3); border-radius:var(--r-md);
             font-size:var(--t-sm); background:var(--c-superficie); border:1px solid var(--c-borde-fuerte);
             color:var(--c-carbon); line-height:1.4; }
  .jb-chip svg { flex:none; margin-top:2px; color:var(--c-rojo); }
  .jb-chip.demo { background:var(--c-aviso); border-style:dashed; }
  .jb-chip.error { background:var(--c-error-fondo); border-color:var(--c-error-borde); }
  .jb-nota { font-size:var(--t-xs) !important; color:var(--c-texto-suave); margin:var(--e-2) 0 2px; line-height:1.45; }

  /* ---------- Encabezado ---------- */
  .jb-hero { display:flex; justify-content:space-between; align-items:flex-end; gap:var(--e-4); flex-wrap:wrap;
             margin:0 0 var(--e-4); }
  .jb-hero .titulo { font-size:var(--t-xl); font-weight:700; margin:0; color:var(--c-carbon); line-height:1.25; }
  .jb-hero .titulo .rojo { color:var(--c-rojo); }
  .jb-hero p { margin:var(--e-1) 0 0; color:var(--c-texto-suave); font-size:var(--t-md); }
  .jb-fuente { display:inline-flex; gap:var(--e-2); align-items:center; padding:var(--e-2) var(--e-3);
               border-radius:var(--r-pastilla); background:var(--c-superficie); border:1px solid var(--c-borde);
               color:var(--c-carbon); font-size:var(--t-sm); white-space:nowrap; }
  .jb-fuente svg { color:var(--c-rojo); }
  .jb-fuente.demo { background:var(--c-aviso); border-style:dashed; }

  /* ---------- Indicadores ---------- */
  .jb-kpis { display:grid; grid-template-columns:repeat(4, minmax(0,1fr)); gap:var(--e-3); margin:0 0 var(--e-5); }
  @media (max-width: 900px) { .jb-kpis { grid-template-columns:repeat(2, minmax(0,1fr)); } }
  .jb-kpi { background:var(--c-superficie); border:1px solid var(--c-borde); border-radius:var(--r-lg);
            padding:var(--e-3) var(--e-4); box-shadow:var(--s-suave); }
  .jb-kpi .arriba { display:flex; align-items:center; gap:var(--e-2); }
  .jb-kpi .ico { width:36px; height:36px; border-radius:var(--r-sm); background:var(--c-superficie-suave); color:var(--c-rojo);
                 display:flex; align-items:center; justify-content:center; flex:none; }
  .jb-kpi .rotulo { font-size:var(--t-xs); color:var(--c-texto-suave); line-height:1.25; }
  .jb-kpi .valor { font-size:var(--t-lg); font-weight:700; color:var(--c-carbon); margin-top:var(--e-2); line-height:1.1;
                   font-variant-numeric:tabular-nums; }
  .jb-kpi .cambio { display:flex; flex-wrap:wrap; align-items:center; gap:2px var(--e-2); font-size:var(--t-xs);
                    margin-top:var(--e-1); color:var(--c-texto-suave); }
  .jb-kpi .cambio .num { display:inline-flex; align-items:center; gap:2px; font-weight:600; white-space:nowrap; }
  .jb-kpi .cambio .vs { color:var(--c-texto-suave); font-weight:400; }
  .jb-kpi .cambio.sube { color:var(--c-verde); } .jb-kpi .cambio.baja { color:var(--c-rojo-oscuro); }

  /* ---------- Acciones principales (bienvenida) ---------- */
  .jb-bienvenida h3 { margin:var(--e-2) 0 2px; font-size:var(--t-lg); }
  .jb-bienvenida p { margin:0 0 var(--e-3); color:var(--c-texto-suave); font-size:var(--t-md); }
  [class*="st-key-accion_"] { background:var(--c-superficie); border:1px solid var(--c-borde); border-radius:var(--r-lg);
                              padding:var(--e-4) var(--e-4) var(--e-3); box-shadow:var(--s-suave);
                              transition:box-shadow .15s, border-color .15s, transform .15s; }
  [class*="st-key-accion_"]:hover { border-color:var(--c-rojo); box-shadow:var(--s-elevada); }
  .jb-accion .ico { width:44px; height:44px; border-radius:var(--r-md); background:var(--c-rojo); color:#FFFFFF; display:flex;
                    align-items:center; justify-content:center; margin-bottom:var(--e-2); }
  .jb-accion .titulo { font-weight:700; font-size:var(--t-base); color:var(--c-carbon); line-height:1.25; }
  .jb-accion .desc { font-size:var(--t-sm); color:var(--c-texto-suave); margin-top:var(--e-1); line-height:1.4; min-height:4.2em; }
  /* En el celular las tarjetas van una debajo de otra: sin alto mínimo y con el ícono al lado del título */
  @media (max-width: 640px) {
    [class*="st-key-accion_"] { padding:var(--e-3); }
    .jb-accion { display:grid; grid-template-columns:36px 1fr; column-gap:var(--e-3); align-items:center; }
    .jb-accion .ico { width:36px; height:36px; margin:0; grid-row:span 2; }
    .jb-accion .desc { min-height:0; margin-top:0; }
  }
  [class*="st-key-chips"] button { background:var(--c-superficie-suave); border:1px solid var(--c-borde);
                                   border-radius:var(--r-pastilla); color:var(--c-carbon); font-size:var(--t-md);
                                   min-height:40px; padding:var(--e-1) var(--e-4);
                                   transition:transform .15s, background .15s, border-color .15s; }
  [class*="st-key-chips"] button:hover { border-color:var(--c-rojo); color:var(--c-rojo-oscuro); background:var(--c-superficie);
                                         transform:translateY(-2px); }
  [class*="st-key-chips"] button p { white-space:normal !important; line-height:1.3; }
  .jb-seguir { display:flex; align-items:center; gap:var(--e-2); font-size:var(--t-sm); color:var(--c-texto-suave);
               margin:var(--e-3) 0 2px; }
  .jb-seguir svg { color:var(--c-rojo); }

  /* ---------- Resumen de la semana (una sola línea, sin tarjetas) ---------- */
  .jb-resumen { display:flex; flex-wrap:wrap; align-items:center; gap:var(--e-2) var(--e-4); margin:2px 0 var(--e-5);
                font-size:var(--t-md); color:var(--c-texto-suave); }
  .jb-resumen .etq { background:var(--c-mantequilla); color:var(--c-carbon); border-radius:var(--r-pastilla);
                     padding:2px var(--e-3); font-size:var(--t-xs); font-weight:600; }
  .jb-resumen b { color:var(--c-carbon); }
  .jb-resumen .sube { color:var(--c-verde); font-weight:600; } .jb-resumen .baja { color:var(--c-rojo-oscuro); font-weight:600; }
  .jb-resumen .dato { display:inline-flex; align-items:center; gap:var(--e-1); white-space:nowrap; }

  /* ---------- Conversación ---------- */
  [data-testid="stChatMessage"] { background:var(--c-superficie); border:1px solid var(--c-borde); border-radius:var(--r-lg);
                                  padding:var(--e-3) var(--e-4); animation:jbEntrada .45s cubic-bezier(.2,.8,.2,1) both; }
  /* Tus mensajes: globo a la derecha, color mantequilla */
  [data-testid="stChatMessage"]:has(.jb-msg-usuario) { background:var(--c-mantequilla); border-color:var(--c-borde-fuerte);
      flex-direction:row-reverse; margin-left:auto; max-width:min(78%, 640px); width:fit-content;
      border-radius:var(--r-lg) var(--r-lg) var(--e-1) var(--r-lg); padding:var(--e-2) var(--e-4);
      animation-name:jbEntradaDerecha; }
  [data-testid="stChatMessage"]:has(.jb-msg-usuario) [data-testid="stChatMessageContent"] { text-align:right; }
  /* Respuestas del asistente: tarjeta blanca con la orilla roja de Jaibo */
  [data-testid="stChatMessage"]:has(.jb-msg-asistente) { border-left:4px solid var(--c-rojo);
      border-radius:var(--r-sm) var(--r-lg) var(--r-lg) var(--r-lg); box-shadow:var(--s-suave); }
  .jb-msg-asistente .quien, .jb-msg-usuario .quien { font-size:var(--t-xs); font-weight:700; letter-spacing:.06em;
      text-transform:uppercase; }
  .jb-msg-asistente .quien { color:var(--c-rojo); } .jb-msg-usuario .quien { color:var(--c-texto-seccion); }
  @keyframes jbEntrada { from { opacity:0; transform:translateY(12px); } to { opacity:1; transform:none; } }
  @keyframes jbEntradaDerecha { from { opacity:0; transform:translateX(18px); } to { opacity:1; transform:none; } }
  @keyframes jbBrillo { 0% { box-shadow:0 0 0 0 rgba(200,16,46,.35); } 100% { box-shadow:0 0 0 12px rgba(200,16,46,0); } }
  @keyframes jbLatido { 0%,100% { transform:scale(1); } 50% { transform:scale(1.12); } }
  @keyframes jbAparece { from { opacity:0; transform:translateY(8px) scale(.98); } to { opacity:1; transform:none; } }
  .jb-reco { animation:jbAparece .5s .15s both, jbBrillo 1.2s .5s 1; }
  [class*="st-key-accion_"] { animation:jbAparece .5s both; }
  .st-key-accion_1 { animation-delay:.06s; } .st-key-accion_2 { animation-delay:.12s; } .st-key-accion_3 { animation-delay:.18s; }
  .st-key-accion_4 { animation-delay:.24s; } .st-key-accion_5 { animation-delay:.30s; }
  [class*="st-key-accion_"]:hover { transform:translateY(-3px); }
  [class*="st-key-accion_"] .jb-accion .ico { transition:transform .2s; }
  [class*="st-key-accion_"]:hover .jb-accion .ico { transform:rotate(-6deg) scale(1.08); }
  .jb-kpi, .jb-resumen { animation:jbAparece .45s both; }
  [data-testid="stStatusWidget"], [data-testid="stExpander"] details summary svg { transition:transform .2s; }
  .jb-marca svg { animation:jbLatido 2.4s ease-in-out 1; }
  [data-testid="stExpander"]:has(.jb-pensando) summary { color:var(--c-rojo); }
  @media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation:none !important; transition:none !important; } }
  .jb-reco { display:flex; gap:var(--e-2); align-items:flex-start; background:var(--c-aviso); border:1px solid var(--c-borde-fuerte);
             border-left:4px solid var(--c-rojo); border-radius:var(--r-md); padding:var(--e-2) var(--e-4); margin:var(--e-2) 0 var(--e-1);
             color:var(--c-carbon); font-size:var(--t-base); line-height:1.45; }
  .jb-reco svg { flex:none; color:var(--c-rojo); margin-top:2px; }
  .jb-reco b { color:var(--c-rojo-oscuro); }
  .jb-reco ol { margin:var(--e-1) 0 0; padding-left:var(--e-4); } .jb-reco li { margin:var(--e-1) 0 0; }
  .jb-verif { display:inline-flex; gap:var(--e-2); align-items:center; font-size:var(--t-sm); color:var(--c-texto-suave);
              margin-top:var(--e-1); }
  .jb-verif.ok svg { color:var(--c-verde); } .jb-verif.no svg { color:var(--c-rojo); }
  .jb-paso { display:flex; gap:var(--e-2); align-items:center; padding:var(--e-2) 0; border-bottom:1px solid var(--c-borde);
             font-size:var(--t-md); }
  .jb-paso .agente { font-weight:600; color:var(--c-carbon); min-width:130px; }
  .jb-paso .accion { color:var(--c-texto-suave); flex:1; }
  .jb-paso .tiempo { color:var(--c-carbon); font-variant-numeric:tabular-nums; }
  .jb-paso svg { color:var(--c-rojo); flex:none; }
  .jb-tarjeta-titulo { display:flex; gap:var(--e-2); align-items:center; font-weight:600; color:var(--c-carbon); }
  .jb-tarjeta-titulo svg { color:var(--c-rojo); }
  [data-testid="stChatInput"] textarea { font-size:var(--t-base); }
  /* Caja: el campo de texto y la grabadora alineados abajo, a la misma altura */
  .st-key-caja_entrada [data-testid="stHorizontalBlock"] { align-items:flex-end; }
"""

CSS = f"<style>\n  {tema.variables_css()}\n{_REGLAS}</style>\n"


def marca() -> str:
    return (f'<div class="jb-marca">{jaiba(46)}<div><div class="nombre">TORTAS <span>JAIBO</span></div>'
            f'<div class="lema">Un pedacito de Tampico en Carmen</div></div></div>')


def seccion(nombre_icono: str, texto: str) -> str:
    return f'<div class="jb-seccion">{icono(nombre_icono, 14)}<span>{html.escape(texto)}</span></div>'


def chip(nombre_icono: str, texto: str, error: bool = False, demo: bool = False) -> str:
    clase = " error" if error else (" demo" if demo else "")
    return f'<div class="jb-chip{clase}">{icono(nombre_icono, 15)}<span>{texto}</span></div>'


def encabezado(titulo_html: str, subtitulo: str, fuente: str, demo: bool = False) -> str:
    return (f'<div class="jb-hero"><div><div class="titulo">{titulo_html}</div><p>{html.escape(subtitulo)}</p></div>'
            f'<div class="jb-fuente{" demo" if demo else ""}">{icono("datos", 15)}<span>{html.escape(fuente)}</span></div></div>')


def kpis(items: list[tuple[str, str, str, float | None]]) -> str:
    """(icono, rótulo, valor, cambio % contra la semana anterior o None)."""
    tarjetas = []
    for ico, rot, val, cambio in items:
        linea = ""
        if cambio is not None:
            clase, flecha = ("sube", "sube") if cambio >= 0 else ("baja", "bajo")
            linea = (f'<div class="cambio {clase}"><span class="num">{icono(flecha, 13, 2.2)}{abs(cambio):.0f}&nbsp;%</span>'
                     f'<span class="vs">vs. semana anterior</span></div>')
        tarjetas.append(f'<div class="jb-kpi"><div class="arriba"><div class="ico">{icono(ico, 19)}</div>'
                        f'<div class="rotulo">{html.escape(rot)}</div></div><div class="valor">{html.escape(val)}</div>'
                        f'{linea}</div>')
    return f'<div class="jb-kpis">{"".join(tarjetas)}</div>'


def resumen_semana(items: list[tuple[str, str, float | None]]) -> str:
    """Una línea discreta: «Últimos 7 días · $12,768 en ventas ▲2 % · 89 órdenes ▲9 % · …»."""
    partes = []
    for valor, rotulo, cambio in items:
        flecha = ""
        if cambio is not None:
            clase, nombre = ("sube", "sube") if cambio >= 0 else ("baja", "bajo")
            flecha = f'<span class="{clase}">{icono(nombre, 12, 2.4)}{abs(cambio):.0f}&nbsp;%</span>'
        partes.append(f'<span class="dato"><b>{html.escape(valor)}</b>&nbsp;{html.escape(rotulo)} {flecha}</span>')
    return f'<div class="jb-resumen"><span class="etq">Últimos 7 días</span>{"".join(partes)}</div>'


def marca_mensaje(rol: str) -> str:
    """Marca invisible + rótulo que permite dar estilo distinto a tus mensajes y a los del asistente."""
    if rol == "user":
        return '<div class="jb-msg-usuario"><span class="quien">Tú</span></div>'
    return '<div class="jb-msg-asistente"><span class="quien">Asistente Jaibo</span></div>'


def seguir() -> str:
    return f'<div class="jb-seguir">{icono("chat", 14)}<span>Puedes seguir con:</span></div>'


def accion(nombre_icono: str, titulo: str, descripcion: str) -> str:
    return (f'<div class="jb-accion"><div class="ico">{icono(nombre_icono, 24, 2)}</div>'
            f'<div class="titulo">{html.escape(titulo)}</div><div class="desc">{html.escape(descripcion)}</div></div>')


def _negritas(texto: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html.escape(texto))


def recomendacion(texto: str) -> str:
    """Recomendación destacada; si trae varios pasos («1. …», «- …») se muestran como lista numerada."""
    intro, pasos = [], []
    for linea in (texto or "").splitlines():
        linea = linea.strip()
        if not linea:
            continue
        m = re.match(r"(\d+[.)]|[-*•])\s+", linea)
        if m:
            pasos.append(linea[m.end():])
        elif pasos:
            pasos[-1] += " " + linea
        else:
            intro.append(linea)
    if len(pasos) < 2:
        junto = " ".join(x.strip() for x in (texto or "").splitlines() if x.strip())
        intro, pasos = [re.sub(r"^[-*•]\s+", "", junto)], []
        marcas = list(re.finditer(r"(?:^|\s)(\d)[.)]\s+", junto))  # «1) … 2) …» en un solo renglón
        if len(marcas) >= 2 and [int(m.group(1)) for m in marcas] == list(range(1, len(marcas) + 1)):
            intro = [junto[:marcas[0].start()].strip()]
            pasos = [junto[m.end():(marcas[i + 1].start() if i + 1 < len(marcas) else len(junto))].strip()
                     for i, m in enumerate(marcas)]
    cuerpo = _negritas(" ".join(x for x in intro if x))
    if pasos:
        cuerpo += "<ol>" + "".join(f"<li>{_negritas(x)}</li>" for x in pasos) + "</ol>"
    return f'<div class="jb-reco">{icono("foco", 18, 2)}<div><b>Recomendación:</b> {cuerpo}</div></div>'


def verificacion(ok: bool, texto: str) -> str:
    return f'<span class="jb-verif {"ok" if ok else "no"}">{icono("verificado" if ok else "aviso", 15)}{html.escape(texto)}</span>'


def paso(agente: str, accion_txt: str, tiempo: str, nombre_icono: str = "agentes") -> str:
    return (f'<div class="jb-paso">{icono(nombre_icono, 16)}<span class="agente">{html.escape(agente)}</span>'
            f'<span class="accion">{html.escape(accion_txt)}</span><span class="tiempo">{html.escape(tiempo)}</span></div>')


def titulo_tarjeta(nombre_icono: str, texto: str) -> str:
    return f'<div class="jb-tarjeta-titulo">{icono(nombre_icono, 17)}<span>{html.escape(texto)}</span></div>'
