"""
Detector de marcos — encuentra los "huecos" de un diseño de plantilla.

Un hueco es una zona donde va una foto:
  - PNG con transparencia → las zonas transparentes.
  - Imagen sin transparencia (JPG, PNG opaco) → las zonas blancas lisas.

Devuelve los slots de foto (bounding box de cada hueco, en px del canvas final)
y una imagen "overlay" RGBA: el diseño con los huecos transparentes, para pegarla
ENCIMA de las fotos (así los adornos que invaden el marco quedan por delante).
"""
import cv2
import numpy as np
from PIL import Image

# Umbrales
_BLANCO_MIN = 232        # canal mínimo para considerar "blanco"
_BLANCO_SAT_MAX = 18     # diferencia máx. entre canales (blanco, no color pastel)
_AREA_MIN_FRAC = 0.012   # hueco mínimo: 1.2% del área del canvas
_AREA_MAX_FRAC = 0.60    # más de 60% = es el fondo, no un marco
_RELLENO_MIN = 0.55      # área / bbox: descarta formas muy ralas
_DILATAR_PX = 2          # come el borde antialiasing entre hueco y marco


def _mascara_huecos(rgba: np.ndarray) -> tuple[np.ndarray, str]:
    alpha = rgba[..., 3]
    transparentes = alpha < 128
    if transparentes.mean() > 0.02:
        return transparentes.astype(np.uint8), "transparencia"
    rgb = rgba[..., :3].astype(np.int16)
    mn = rgb.min(axis=2)
    mx = rgb.max(axis=2)
    blancos = (mn >= _BLANCO_MIN) & ((mx - mn) <= _BLANCO_SAT_MAX)
    return blancos.astype(np.uint8), "blanco"


def _ordenar_lectura(slots: list[dict]) -> list[dict]:
    """Orden de lectura: filas de arriba a abajo, y dentro de cada fila de izquierda a derecha."""
    slots = sorted(slots, key=lambda s: s["y"])
    filas: list[list[dict]] = []
    for s in slots:
        cy = s["y"] + s["h"] / 2
        for fila in filas:
            ref = fila[0]
            if ref["y"] <= cy <= ref["y"] + ref["h"]:
                fila.append(s)
                break
        else:
            filas.append([s])
    ordenados = []
    for fila in filas:
        ordenados.extend(sorted(fila, key=lambda s: s["x"]))
    return ordenados


def detectar_marcos(ruta_imagen: str, W: int, H: int) -> dict:
    """
    Devuelve {"slots": [...], "overlay": PIL.Image RGBA (W×H), "modo": "transparencia"|"blanco"}.
    slots vacío si no encontró huecos.
    """
    img = Image.open(ruta_imagen).convert("RGBA").resize((W, H), Image.LANCZOS)
    rgba = np.array(img)
    mask, modo = _mascara_huecos(rgba)

    # Quitar ruido fino (brillos, letras blancas) sin deformar los huecos
    kernel = np.ones((3, 3), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)

    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=4)
    area_canvas = W * H
    huecos = np.zeros((H, W), np.uint8)
    slots = []
    dil_kernel = np.ones((_DILATAR_PX * 2 + 1, _DILATAR_PX * 2 + 1), np.uint8)

    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if area < area_canvas * _AREA_MIN_FRAC or area > area_canvas * _AREA_MAX_FRAC:
            continue
        if area / float(w * h) < _RELLENO_MIN:
            continue
        comp = (labels == i).astype(np.uint8)
        comp = cv2.dilate(comp, dil_kernel)
        huecos |= comp
        ys, xs = np.nonzero(comp)
        x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())
        slots.append({"type": "foto", "x": x0, "y": y0,
                      "w": x1 - x0 + 1, "h": y1 - y0 + 1})

    slots = _ordenar_lectura(slots)
    for i, s in enumerate(slots):
        s["orden"] = i + 1

    overlay = rgba.copy()
    overlay[..., 3] = np.where(huecos > 0, 0, overlay[..., 3])
    return {"slots": slots, "overlay": Image.fromarray(overlay, "RGBA"), "modo": modo}
