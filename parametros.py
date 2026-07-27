"""
colorear_carpeta.py
--------------------
Cambia el color del icono de una carpeta de Windows, usando la MISMA forma
de carpeta que usa el Explorador (no un dibujo genérico aparte).

Uso por parámetros:
    python colorear_carpeta.py "<ruta_carpeta>" <color>

    <color> puede ser:
        - Un nombre de color: rojo, verde, azul, naranja, amarillo, morado,
          violeta, rosa, cian, turquesa, marron, gris, negro, blanco,
          dorado, plata, indigo, lima.
        - "Personalizar": abre el selector de color de Windows.
        - "Cancelar": quita el icono personalizado y deja la carpeta con
          el icono por defecto de Windows.

    Ejemplos:
        python colorear_carpeta.py "C:\\Users\\yo\\Documents\\Fotos" azul
        python colorear_carpeta.py "C:\\Users\\yo\\Documents\\Fotos" Personalizar
        python colorear_carpeta.py "C:\\Users\\yo\\Documents\\Fotos" Cancelar

Uso sin parámetros:
    Si se ejecuta sin argumentos, pide la carpeta y el color con ventanas
    (como antes): selector de carpeta y selector de color.

Qué hace, en cualquiera de los dos modos:
    1. Le pide a Windows el icono que usa actualmente para las carpetas y lo
       recolorea conservando su sombreado y brillo originales (solo cambia
       el tono, no la forma ni la iluminación).
       Si por lo que sea no se puede leer ese icono (por ejemplo, en otro
       sistema operativo), dibuja uno genérico como alternativa.
    2. Configura la carpeta (mediante desktop.ini) para que use ese icono.

Requisitos:
    pip install Pillow

Nota: el mecanismo de "icono de carpeta" (desktop.ini + atributos) y la
lectura del icono nativo son propios de Windows. En macOS/Linux este script
genera igualmente el archivo .ico (con un dibujo genérico), pero no lo
aplica automáticamente a la carpeta.
"""

import os
import sys
import time
import uuid
import ctypes
import colorsys
import unicodedata
import subprocess
from ctypes import wintypes
import tkinter as tk
from tkinter import filedialog, colorchooser, messagebox

try:
    from PIL import Image, ImageDraw, ImageFilter
except ImportError:
    print("Falta la librería Pillow. Instálala con:\n    pip install Pillow")
    sys.exit(1)


# ---------------------------------------------------------------------------
# Colores con nombre, para el modo por parámetros
# ---------------------------------------------------------------------------

COLORES_NOMBRADOS = {
    "rojo": (231, 76, 60),
    "verde": (46, 204, 113),
    "azul": (52, 152, 219),
    "naranja": (230, 126, 34),
    "amarillo": (241, 196, 15),
    "morado": (155, 89, 182),
    "violeta": (155, 89, 182),
    "rosa": (233, 30, 99),
    "cian": (26, 188, 156),
    "turquesa": (26, 188, 156),
    "marron": (121, 85, 72),
    "gris": (149, 165, 166),
    "negro": (44, 62, 80),
    "blanco": (236, 240, 241),
    "dorado": (212, 175, 55),
    "plata": (189, 195, 199),
    "indigo": (63, 81, 181),
    "lima": (205, 220, 57),
}


def _normalizar_texto(texto):
    """Pasa a minúsculas y quita acentos, para que 'Azul', 'AZUL' o 'azúl'
    (por ejemplo) se reconozcan igual al comparar."""
    texto = texto.strip().lower()
    texto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in texto if not unicodedata.combining(c))


# ---------------------------------------------------------------------------
# Utilidades de color
# ---------------------------------------------------------------------------

def _sombrear(color, factor):
    """Aclara (factor > 1) u oscurece (factor < 1) un color RGB."""
    return tuple(max(0, min(255, int(c * factor))) for c in color)


def colorear_conservando_sombreado(img_rgba, color_rgb):
    """
    Recolorea una imagen conservando su sombreado/brillo original: sustituye
    el tono (H) y la saturación (S) por los del color elegido, dejando el
    valor (V, la luminosidad de cada píxel) intacto. Así el degradado, los
    bordes y los brillos de la imagen original se mantienen, solo cambia
    el color de base.
    """
    r, g, b = [c / 255.0 for c in color_rgb]
    h_obj, s_obj, _ = colorsys.rgb_to_hsv(r, g, b)

    img_rgba = img_rgba.convert("RGBA")
    r_ch, g_ch, b_ch, a_ch = img_rgba.split()

    rgb_img = Image.merge("RGB", (r_ch, g_ch, b_ch))
    _, _, v_ch = rgb_img.convert("HSV").split()

    nuevo_h = Image.new("L", img_rgba.size, int(h_obj * 255))
    nuevo_s = Image.new("L", img_rgba.size, int(s_obj * 255))

    nueva_rgb = Image.merge("HSV", (nuevo_h, nuevo_s, v_ch)).convert("RGB")
    nueva_rgb.putalpha(a_ch)
    return nueva_rgb


# ---------------------------------------------------------------------------
# Lectura del icono nativo de carpeta de Windows (solo Windows)
# ---------------------------------------------------------------------------

class _ICONINFO(ctypes.Structure):
    _fields_ = [
        ("fIcon", wintypes.BOOL),
        ("xHotspot", wintypes.DWORD),
        ("yHotspot", wintypes.DWORD),
        ("hbmMask", wintypes.HBITMAP),
        ("hbmColor", wintypes.HBITMAP),
    ]


class _BITMAP(ctypes.Structure):
    _fields_ = [
        ("bmType", ctypes.c_long),
        ("bmWidth", ctypes.c_long),
        ("bmHeight", ctypes.c_long),
        ("bmWidthBytes", ctypes.c_long),
        ("bmPlanes", ctypes.c_ushort),
        ("bmBitsPixel", ctypes.c_ushort),
        ("bmBits", ctypes.c_void_p),
    ]


class _RGBQUAD(ctypes.Structure):
    _fields_ = [
        ("rgbBlue", ctypes.c_byte),
        ("rgbGreen", ctypes.c_byte),
        ("rgbRed", ctypes.c_byte),
        ("rgbReserved", ctypes.c_byte),
    ]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class _BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", _BITMAPINFOHEADER), ("bmiColors", _RGBQUAD * 1)]


class _SHFILEINFO(ctypes.Structure):
    _fields_ = [
        ("hIcon", wintypes.HICON),
        ("iIcon", ctypes.c_int),
        ("dwAttributes", wintypes.DWORD),
        ("szDisplayName", ctypes.c_wchar * 260),
        ("szTypeName", ctypes.c_wchar * 80),
    ]


_SHGFI_ICON = 0x100
_SHGFI_LARGEICON = 0x0
_SHGFI_USEFILEATTRIBUTES = 0x10
_SHGFI_SYSICONINDEX = 0x4000
_FILE_ATTRIBUTE_DIRECTORY = 0x10
_BI_RGB = 0
_DIB_RGB_COLORS = 0
_SHIL_JUMBO = 0x4
_ILD_TRANSPARENT = 0x1


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_ulong),
        ("Data2", ctypes.c_ushort),
        ("Data3", ctypes.c_ushort),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def _iid_iimagelist():
    # GUID de la interfaz IImageList: {46EB5926-582E-4017-9FDF-E8998DAA0950}
    return _GUID(0x46EB5926, 0x582E, 0x4017,
                 (ctypes.c_ubyte * 8)(0x9F, 0xDF, 0xE8, 0x99, 0x8D, 0xAA, 0x09, 0x50))


def _preparar_prototipos(shell32, user32, gdi32):
    """Declara los tipos de argumento/retorno de las funciones de la API de
    Windows que se usan para leer un icono. Esto es importante en 64 bits:
    sin esto, ctypes podría truncar los handles (HICON, HBITMAP, HDC, que
    ocupan 8 bytes) a 4 bytes y corromper los datos."""
    shell32.SHGetFileInfoW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(_SHFILEINFO),
        ctypes.c_uint, ctypes.c_uint,
    ]
    shell32.SHGetFileInfoW.restype = ctypes.c_void_p

    user32.GetIconInfo.argtypes = [wintypes.HICON, ctypes.POINTER(_ICONINFO)]
    user32.GetIconInfo.restype = wintypes.BOOL
    user32.DestroyIcon.argtypes = [wintypes.HICON]
    user32.DestroyIcon.restype = wintypes.BOOL

    gdi32.GetObjectW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
    gdi32.GetObjectW.restype = ctypes.c_int
    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    gdi32.DeleteDC.restype = wintypes.BOOL
    gdi32.GetDIBits.argtypes = [
        wintypes.HDC, wintypes.HBITMAP, ctypes.c_uint, ctypes.c_uint,
        ctypes.c_void_p, ctypes.POINTER(_BITMAPINFO), ctypes.c_uint,
    ]
    gdi32.GetDIBits.restype = ctypes.c_int
    gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
    gdi32.DeleteObject.restype = wintypes.BOOL


def _hicon_a_imagen(user32, gdi32, hicon):
    """Convierte un HICON de Windows (ya abierto) en una imagen PIL RGBA.
    No destruye el HICON: de eso se encarga quien lo obtuvo."""
    icon_info = _ICONINFO()
    if not user32.GetIconInfo(hicon, ctypes.byref(icon_info)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        bm = _BITMAP()
        gdi32.GetObjectW(icon_info.hbmColor, ctypes.sizeof(_BITMAP), ctypes.byref(bm))
        w, h = bm.bmWidth, bm.bmHeight
        if w <= 0 or h <= 0:
            raise OSError("No se pudo determinar el tamaño del icono")

        dc = gdi32.CreateCompatibleDC(None)
        if not dc:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            bmi = _BITMAPINFO()
            ctypes.memset(ctypes.byref(bmi), 0, ctypes.sizeof(bmi))
            bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
            bmi.bmiHeader.biWidth = w
            bmi.bmiHeader.biHeight = -h  # top-down: evita voltear filas a mano
            bmi.bmiHeader.biPlanes = 1
            bmi.bmiHeader.biBitCount = 32
            bmi.bmiHeader.biCompression = _BI_RGB

            buffer = ctypes.create_string_buffer(w * h * 4)
            copiadas = gdi32.GetDIBits(
                dc, icon_info.hbmColor, 0, h, buffer, ctypes.byref(bmi), _DIB_RGB_COLORS
            )
            if copiadas == 0:
                raise ctypes.WinError(ctypes.get_last_error())

            return Image.frombytes("RGBA", (w, h), buffer.raw, "raw", "BGRA")
        finally:
            gdi32.DeleteDC(dc)
    finally:
        if icon_info.hbmColor:
            gdi32.DeleteObject(icon_info.hbmColor)
        if icon_info.hbmMask:
            gdi32.DeleteObject(icon_info.hbmMask)


def obtener_icono_carpeta_windows_jumbo():
    """
    Intenta obtener el icono de carpeta en 256x256 nativos: la misma
    resolución que usa el Explorador en la vista de iconos grandes. Usa
    IImageList, una interfaz interna del shell que no tiene un envoltorio
    oficial en Python, así que cualquier fallo aquí se captura y quien
    llame a esta función debe tener un plan B (ver obtener_icono_carpeta_windows).
    """
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    _preparar_prototipos(shell32, user32, gdi32)

    shell32.SHGetImageList.argtypes = [
        ctypes.c_int, ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)
    ]
    shell32.SHGetImageList.restype = ctypes.c_long

    sfi = _SHFILEINFO()
    flags = _SHGFI_SYSICONINDEX | _SHGFI_USEFILEATTRIBUTES
    shell32.SHGetFileInfoW("carpeta", _FILE_ATTRIBUTE_DIRECTORY, ctypes.byref(sfi), ctypes.sizeof(sfi), flags)
    indice = sfi.iIcon

    iid = _iid_iimagelist()
    lista = ctypes.c_void_p()
    hr = shell32.SHGetImageList(_SHIL_JUMBO, ctypes.byref(iid), ctypes.byref(lista))
    if hr != 0 or not lista:
        raise OSError(f"SHGetImageList falló (HRESULT={hr:#x})")

    tam_puntero = ctypes.sizeof(ctypes.c_void_p)
    vtable = ctypes.cast(lista, ctypes.POINTER(ctypes.c_void_p)).contents.value

    def _metodo(indice_vtable, tipo_func):
        direccion = ctypes.cast(
            vtable + indice_vtable * tam_puntero, ctypes.POINTER(ctypes.c_void_p)
        ).contents.value
        return tipo_func(direccion)

    try:
        get_icon = _metodo(10, ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, ctypes.c_int, ctypes.c_uint, ctypes.POINTER(wintypes.HICON)
        ))
        hicon = wintypes.HICON()
        hr2 = get_icon(lista, indice, _ILD_TRANSPARENT, ctypes.byref(hicon))
        if hr2 != 0 or not hicon:
            raise OSError(f"IImageList::GetIcon falló (HRESULT={hr2:#x})")
        try:
            return _hicon_a_imagen(user32, gdi32, hicon)
        finally:
            user32.DestroyIcon(hicon)
    finally:
        release = _metodo(2, ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p))
        release(lista)


def obtener_icono_carpeta_windows():
    """
    Le pide a Windows el icono que usa actualmente para una carpeta genérica
    (el mismo que se ve en el Explorador) y lo devuelve como imagen PIL RGBA.
    Suele salir en una resolución más baja que la variante 'jumbo' (por eso
    esa se intenta primero), pero usa una API mucho más simple y estable.
    Lanza una excepción si algo falla; quien llame a esta función debe
    capturarla y usar un plan B.
    """
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    _preparar_prototipos(shell32, user32, gdi32)

    sfi = _SHFILEINFO()
    flags = _SHGFI_ICON | _SHGFI_LARGEICON | _SHGFI_USEFILEATTRIBUTES
    resultado = shell32.SHGetFileInfoW(
        "carpeta", _FILE_ATTRIBUTE_DIRECTORY, ctypes.byref(sfi), ctypes.sizeof(sfi), flags
    )
    if not resultado or not sfi.hIcon:
        raise OSError("SHGetFileInfo no devolvió un icono de carpeta")

    hicon = sfi.hIcon
    try:
        return _hicon_a_imagen(user32, gdi32, hicon)
    finally:
        user32.DestroyIcon(hicon)


# ---------------------------------------------------------------------------
# Alternativa: icono de carpeta dibujado a mano (si falla lo anterior)
# ---------------------------------------------------------------------------

def dibujar_icono_carpeta_generico(color_rgb, tamano=256):
    """
    Dibuja un icono de carpeta genérico directamente en el color elegido.
    Se usa solo si no se pudo leer el icono real de Windows (por ejemplo,
    en otro sistema operativo). Se dibuja en alta resolución y se reduce
    después, para que los bordes salgan suavizados.
    """
    ss = 4  # supersampling, para antialiasing
    t = tamano * ss

    color_cuerpo = color_rgb
    color_tapa = _sombrear(color_cuerpo, 0.88)
    color_borde = _sombrear(color_cuerpo, 0.55)

    img = Image.new("RGBA", (t, t), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    m = int(t * 0.08)
    grosor = max(2, int(t * 0.01))
    cuerpo_top = int(t * 0.30)

    tapa_ancho = int(t * 0.42)
    tapa_puntos = [
        (m, cuerpo_top),
        (m, m),
        (m + int(tapa_ancho * 0.72), m),
        (m + tapa_ancho, cuerpo_top),
    ]
    draw.polygon(tapa_puntos, fill=color_tapa, outline=color_borde, width=grosor)

    draw.rounded_rectangle(
        [m, cuerpo_top, t - m, t - m],
        radius=int(t * 0.05),
        fill=color_cuerpo,
        outline=color_borde,
        width=grosor,
    )

    brillo = Image.new("RGBA", (t, t), (0, 0, 0, 0))
    ImageDraw.Draw(brillo).rounded_rectangle(
        [m + grosor, cuerpo_top + grosor, t - m - grosor, cuerpo_top + int(t * 0.14)],
        radius=int(t * 0.04),
        fill=(255, 255, 255, 40),
    )
    img = Image.alpha_composite(img, brillo)

    return img.resize((tamano, tamano), Image.LANCZOS)


# ---------------------------------------------------------------------------
# Generación del .ico final
# ---------------------------------------------------------------------------

def _preparar_para_ico(imagen, tamano_final=256):
    """Escala la imagen a tamano_final y, si hubo que ampliarla, aplica un
    ligero enfoque para compensar el desenfoque del escalado."""
    imagen = imagen.convert("RGBA")
    necesita_ampliar = imagen.width < tamano_final
    if imagen.size != (tamano_final, tamano_final):
        imagen = imagen.resize((tamano_final, tamano_final), Image.LANCZOS)
    if necesita_ampliar:
        imagen = imagen.filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=2))
    return imagen


def generar_ico_final(color_rgb, ruta_ico, tamano=256):
    """
    Genera el .ico final. Primero intenta recolorear el icono real de
    carpeta de Windows, en la resolución más alta posible (256px nativos);
    si eso no se puede, lo intenta en una resolución más baja; si tampoco,
    dibuja uno genérico.
    Devuelve True si se usó el icono nativo de Windows, False si se usó
    el dibujo genérico.
    """
    base = None
    icono_nativo = False

    if os.name == "nt":
        for obtener, etiqueta in (
            (obtener_icono_carpeta_windows_jumbo, "jumbo (256px)"),
            (obtener_icono_carpeta_windows, "estándar"),
        ):
            try:
                icono_win = obtener()
                base = colorear_conservando_sombreado(icono_win, color_rgb)
                icono_nativo = True
                break
            except Exception as e:
                print(f"Aviso: no se pudo leer el icono nativo de Windows ({etiqueta}: {e}).")
                base = None

    if base is None:
        base = dibujar_icono_carpeta_generico(color_rgb, tamano=tamano)

    base = _preparar_para_ico(base, tamano)
    base.save(
        ruta_ico,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    return icono_nativo


# ---------------------------------------------------------------------------
# Aplicar el icono a la carpeta (desktop.ini) - solo Windows
# ---------------------------------------------------------------------------

def _attrib(args, descripcion):
    """Ejecuta 'attrib' capturando la salida, y lanza un error legible
    (con el texto real que dio Windows) si falla, en vez de fallar en
    silencio o con un error críptico."""
    r = subprocess.run(["attrib"] + args, capture_output=True, text=True)
    if r.returncode != 0:
        detalle = (r.stderr or r.stdout or "sin más detalles").strip()
        raise RuntimeError(f"Fallo al {descripcion}:\n{detalle}")


def nombre_icono_unico():
    """
    Genera un nombre de archivo distinto en cada ejecución (en vez de
    reutilizar siempre 'carpeta_color.ico'). Esto evita el típico error
    'Permission denied' que da Windows al intentar sobrescribir el icono
    anterior mientras el Explorador todavía lo tiene abierto para mostrarlo.
    """
    return f"carpeta_color_{uuid.uuid4().hex[:8]}.ico"


def limpiar_iconos_antiguos(ruta_carpeta, excepto):
    """
    Intenta borrar los .ico de colores de ejecuciones anteriores en esa
    carpeta. Si alguno todavía está bloqueado por el Explorador, simplemente
    se deja (no se considera un error); se limpiará solo más adelante.
    """
    try:
        nombres = os.listdir(ruta_carpeta)
    except OSError:
        return
    for nombre in nombres:
        if nombre == excepto:
            continue
        if nombre.lower().startswith("carpeta_color") and nombre.lower().endswith(".ico"):
            ruta = os.path.join(ruta_carpeta, nombre)
            try:
                subprocess.run(["attrib", "-h", "-s", ruta], check=False)
                os.remove(ruta)
            except OSError:
                pass  # sigue en uso; no pasa nada


def _escribir_con_reintentos(ruta, contenido, intentos=6, espera=0.3):
    """
    Escribe texto en 'ruta', reintentando unas cuantas veces si el archivo
    está momentáneamente bloqueado (por ejemplo, por el Explorador de
    Windows), en vez de fallar a la primera.
    """
    ultimo_error = None
    for _ in range(intentos):
        try:
            with open(ruta, "w", encoding="utf-8") as f:
                f.write(contenido)
            return
        except OSError as e:
            ultimo_error = e
            time.sleep(espera)
    raise RuntimeError(f"Fallo al escribir {ruta} (parece seguir en uso):\n{ultimo_error}") from ultimo_error


def _quitar_marca_web(ruta):
    """
    Quita la 'Marca de la Web' (el stream Zone.Identifier) de un archivo, si
    la tuviera. Desde las actualizaciones de Windows de junio de 2026, el
    Explorador ignora por completo los desktop.ini que llevan esa marca (es
    la misma marca que se pone a los archivos descargados de internet), así
    que conviene asegurarse de que los archivos que crea este script nunca
    la lleven. Si no la tiene (el caso normal), esto no hace nada.
    """
    try:
        os.remove(f"{ruta}:Zone.Identifier")
    except OSError:
        pass


def aplicar_icono_windows(ruta_carpeta, nombre_icono):
    """Crea/actualiza desktop.ini para que Windows use el icono generado."""
    desktop_ini = os.path.join(ruta_carpeta, "desktop.ini")

    if os.path.exists(desktop_ini):
        subprocess.run(["attrib", "-h", "-s", desktop_ini], check=False)

    contenido = "[.ShellClassInfo]\n" f"IconResource={nombre_icono},0\n"
    _escribir_con_reintentos(desktop_ini, contenido)
    _quitar_marca_web(desktop_ini)

    # Quitamos el atributo de "carpeta personalizada" ANTES de volver a
    # ponerlo. Si ya estaba puesto desde una vez anterior, el Explorador
    # a veces no nota que el CONTENIDO de desktop.ini cambió, porque para
    # él el atributo "ya estaba puesto" y no hay una transición real.
    # Quitándolo y volviéndolo a poner forzamos esa transición.
    subprocess.run(["attrib", "-r", ruta_carpeta], check=False)

    _attrib(["+h", "+s", desktop_ini], "ocultar desktop.ini")
    _attrib(["+r", ruta_carpeta], "marcar la carpeta como personalizada")


def revertir_carpeta(ruta_carpeta):
    """
    Deshace la personalización: borra el desktop.ini y los .ico que haya
    creado este script, y quita el atributo de "carpeta personalizada".
    La carpeta se queda con el icono por defecto de Windows.
    """
    desktop_ini = os.path.join(ruta_carpeta, "desktop.ini")

    if os.path.exists(desktop_ini):
        if os.name == "nt":
            subprocess.run(["attrib", "-h", "-s", desktop_ini], check=False)
        try:
            os.remove(desktop_ini)
        except OSError as e:
            raise RuntimeError(f"No se pudo borrar desktop.ini:\n{e}") from e

    if os.name == "nt":
        subprocess.run(["attrib", "-r", ruta_carpeta], check=False)

    limpiar_iconos_antiguos(ruta_carpeta, excepto=None)

    if os.name == "nt":
        notificar_cambio_icono(ruta_carpeta)


def notificar_cambio_icono(ruta_carpeta):
    """
    Avisa al Explorador de que el icono de esta carpeta cambió, para que la
    repinte sola sin tener que reiniciarlo ni pulsar F5. Usa varias señales
    (SHChangeNotify) porque cada una invalida una caché distinta:
      - UPDATEITEM/ATTRIBUTES: "esta carpeta cambió" (basta para la 1ª vez).
      - UPDATEIMAGE: invalida la imagen ya cacheada para esta carpeta en la
        lista de iconos del sistema (lo que falta para que los cambios
        SIGUIENTES también se vean sin reiniciar).
      - UPDATEDIR en la carpeta padre + ASSOCCHANGED: un empujón más amplio.
    Si por lo que sea falla, no pasa nada grave: como mucho, hará falta un
    F5 manual, así que el error se ignora en vez de interrumpir el script.
    """
    try:
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        shell32.SHChangeNotify.argtypes = [
            ctypes.c_long, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p
        ]
        shell32.SHChangeNotify.restype = None
        shell32.SHGetFileInfoW.argtypes = [
            wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(_SHFILEINFO),
            ctypes.c_uint, ctypes.c_uint,
        ]
        shell32.SHGetFileInfoW.restype = ctypes.c_void_p

        SHCNE_UPDATEDIR = 0x00001000
        SHCNE_UPDATEITEM = 0x00002000
        SHCNE_ATTRIBUTES = 0x00000800
        SHCNE_UPDATEIMAGE = 0x00008000
        SHCNE_ASSOCCHANGED = 0x08000000
        SHCNF_PATHW = 0x0005
        SHCNF_DWORD = 0x0003
        SHCNF_IDLIST = 0x0000
        SHCNF_FLUSH = 0x1000

        ruta_abs = os.path.abspath(ruta_carpeta)
        ruta_w = ctypes.c_wchar_p(ruta_abs)

        shell32.SHChangeNotify(SHCNE_UPDATEITEM, SHCNF_PATHW | SHCNF_FLUSH, ruta_w, None)
        shell32.SHChangeNotify(SHCNE_ATTRIBUTES, SHCNF_PATHW | SHCNF_FLUSH, ruta_w, None)

        # Índice que tiene ahora mismo esta carpeta en la lista de iconos del
        # sistema, para poder invalidar justo esa imagen cacheada.
        sfi = _SHFILEINFO()
        ok = shell32.SHGetFileInfoW(
            ruta_abs, 0, ctypes.byref(sfi), ctypes.sizeof(sfi), _SHGFI_SYSICONINDEX
        )
        if ok and sfi.iIcon:
            shell32.SHChangeNotify(SHCNE_UPDATEIMAGE, SHCNF_DWORD, ctypes.c_void_p(sfi.iIcon), None)

        carpeta_padre = os.path.dirname(ruta_abs)
        if carpeta_padre:
            shell32.SHChangeNotify(
                SHCNE_UPDATEDIR, SHCNF_PATHW | SHCNF_FLUSH, ctypes.c_wchar_p(carpeta_padre), None
            )

        shell32.SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, None, None)
    except Exception as e:
        print(f"Aviso: no se pudo refrescar el icono automáticamente ({e}); "
              f"puede que haga falta pulsar F5.")


# ---------------------------------------------------------------------------
# Programa principal
# ---------------------------------------------------------------------------

def _aplicar_color_a_carpeta(carpeta, rgb):
    """
    Genera el icono para 'rgb', lo aplica a 'carpeta' y refresca el
    Explorador. Se usa tanto en modo interactivo como por parámetros.
    Devuelve True si se usó el icono nativo de Windows, False si se usó
    el dibujo genérico.
    """
    nombre_icono = nombre_icono_unico()
    ruta_ico = os.path.join(carpeta, nombre_icono)

    icono_nativo = generar_ico_final(rgb, ruta_ico)

    if os.name != "nt":
        print(f"Icono generado en: {ruta_ico}")
        print("Este script aplica el icono a la carpeta automáticamente solo en Windows.")
        return icono_nativo

    _attrib(["+h", ruta_ico], "ocultar el archivo .ico")
    aplicar_icono_windows(carpeta, nombre_icono)
    limpiar_iconos_antiguos(carpeta, excepto=nombre_icono)
    notificar_cambio_icono(carpeta)
    return icono_nativo


def _main_por_parametros(carpeta_arg, color_arg):
    carpeta = os.path.normpath(carpeta_arg)
    if not os.path.isdir(carpeta):
        messagebox.showerror("Error", f"La carpeta no existe:\n{carpeta}")
        sys.exit(1)

    clave = _normalizar_texto(color_arg)

    if clave == "cancelar":
        revertir_carpeta(carpeta)
        messagebox.showinfo("Listo", f"Se quitó el icono personalizado de:\n{carpeta}")
        return

    if clave == "personalizar":
        color = colorchooser.askcolor(title="Elige el color del icono")
        if not color or color[0] is None:
            print("No se seleccionó ningún color.")
            return
        rgb = tuple(int(round(c)) for c in color[0])
    elif clave in COLORES_NOMBRADOS:
        rgb = COLORES_NOMBRADOS[clave]
    else:
        disponibles = ", ".join(sorted(COLORES_NOMBRADOS))
        messagebox.showerror(
            "Color no reconocido",
            f"No se reconoce el color \"{color_arg}\".\n\n"
            f"Colores disponibles:\n{disponibles}\n\n"
            "...o \"Personalizar\" / \"Cancelar\"."
        )
        sys.exit(1)

    icono_nativo = _aplicar_color_a_carpeta(carpeta, rgb)



def _main_interactivo():
    carpeta = filedialog.askdirectory(title="Selecciona la carpeta")
    if not carpeta:
        print("No se seleccionó ninguna carpeta.")
        return
    carpeta = os.path.normpath(carpeta)

    color = colorchooser.askcolor(title="Elige el color del icono")
    if not color or color[0] is None:
        print("No se seleccionó ningún color.")
        return
    rgb = tuple(int(round(c)) for c in color[0])

    icono_nativo = _aplicar_color_a_carpeta(carpeta, rgb)


def _main():
    root = tk.Tk()
    root.withdraw()

    argumentos = sys.argv[1:]

    if len(argumentos) >= 2:
        _main_por_parametros(argumentos[0], argumentos[1])
    elif len(argumentos) == 1:
        disponibles = ", ".join(sorted(COLORES_NOMBRADOS))
        uso = (
            "Hacen falta dos parámetros: la carpeta y el color.\n\n"
            "python colorear_carpeta.py \"<carpeta>\" <color>\n\n"
            f"Colores disponibles:\n{disponibles}\n\n"
            "...o \"Personalizar\" / \"Cancelar\"."
        )
        print(uso)
        messagebox.showerror("Faltan parámetros", uso)
        sys.exit(1)
    else:
        _main_interactivo()


def main():
    """Envoltorio de _main() que garantiza que CUALQUIER error se muestre
    en una ventana en vez de cerrar el programa en silencio."""
    try:
        _main()
    except Exception as e:
        mensaje = f"{type(e).__name__}: {e}"
        print("Error:", mensaje)
        try:
            messagebox.showerror("Error inesperado", mensaje)
        except Exception:
            pass  # si ni siquiera se puede mostrar el mensaje, ya se imprimió arriba


if __name__ == "__main__":
    main()
