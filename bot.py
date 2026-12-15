import asyncio
import html
import io
import json
import logging
import os
import random
import re
import textwrap
import threading
from datetime import datetime, timezone, timedelta
from http.server import HTTPServer, BaseHTTPRequestHandler
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

try:
    from zoneinfo import ZoneInfo
    ZONA_HORARIA = ZoneInfo("Europe/Madrid")
except Exception:
    ZONA_HORARIA = timezone(timedelta(hours=1))

try:
    from PIL import Image, ImageDraw, ImageFont
    TIENE_PIL = True
except ImportError:
    TIENE_PIL = False

TOKEN = os.environ.get("TOKEN")
ENV_OWNER_ID = os.environ.get("OWNER_ID")
ARCHIVO_DATOS = "datos_isla.json"

PUNTOS_PRINCIPAL = 25
PUNTOS_SECUNDARIA = 10


class _Ping(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")

    def log_message(self, *args):
        pass


def _iniciar_ping():
    try:
        HTTPServer(("0.0.0.0", int(os.environ.get("PORT", 10000))), _Ping).serve_forever()
    except Exception:
        pass


threading.Thread(target=_iniciar_ping, daemon=True).start()


# --- BANCOS DE PRUEBAS DE LA ISLA ---
PRUEBAS_PRINCIPALES = [
    (
        "📿 El Collar del Veto",
        "Cada pareja debe decidir en consenso a qué tentación le pone hoy el Collar del Veto "
        "(no podrá tener citas ni acercamientos durante 24 horas). Explicad vuestro motivo en el chat."
    ),
    (
        "🪞 La Hoguera de los Espejos",
        "Por parejas, tendréis 3 minutos para deciros solo con emojis o una frase corta lo que sentís "
        "ahora mismo sin dar explicaciones. Quien rompa el silencio pierde."
    ),
    (
        "🚨 La Prueba de la Alarma",
        "Sandra pone a prueba vuestra confianza: cada miembro de la pareja debe confesar cuál es el límite "
        "que jamás perdonaría en La Isla. Si coincidís en vuestros valores, sumáis puntos."
    ),
    (
        "💌 La Carta antes de la Hoguera",
        "Escribid un mensaje sincero dirigido a vuestra pareja como si esta noche fuera vuestra última hoguera juntos. "
        "Las parejas más auténticas se llevan la puntuación máxima."
    ),
    (
        "🗝️ La Caja de las Tentaciones",
        "Tenéis que responder con total honestidad: si pudierais borrar una conversación o momento vivido en la villa, "
        "¿cuál sería y por qué?"
    ),
    (
        "🔥 El Detector de Confianza Ciega",
        "Cada concursante debe responder qué cree que está haciendo su pareja ahora mismo en la otra villa. "
        "Si ambos aciertan o demuestran confianza real, ganan la prueba."
    ),
]

PRUEBAS_SECUNDARIAS = {
    "preguntas": (
        "❓ Pregunta Incómoda",
        [
            "¿Qué es lo que más te atrae de una tentación que sientes que le falta a tu pareja?",
            "Si tu pareja viera ahora mismo tus últimos mensajes en el grupo, ¿qué explicación tendrías que darle?",
            "¿Quién de la villa crees que va a caer primero en la tentación y por qué?",
            "¿Alguna vez has sentido celos reales desde que entraste en La Isla? Di de quién.",
            "Si pudieras cambiar de pareja dentro de La Isla por un día, ¿a quién elegirías?",
        ],
    ),
    "ojo": (
        "👀 ¿A quién echas el ojo?",
        [
            "Tanto concursantes como tentaciones: mencionad con @ a la persona de la villa a la que más ojo le tenéis echado ahora mismo.",
            "Confesión rápida: si esta noche hubiera fiesta en la villa, ¿con quién te quedarías hablando hasta las tantas?",
            "Tentaciones al frente: decid a qué concursante veis más receptivo/a para caer hoy mismo.",
            "Concursantes: ¿qué tentación os ha sorprendido más desde que empezó La Isla?",
        ],
    ),
    "dosbandas": (
        "🎭 ¿Quién juega a dos bandas?",
        [
            "Señalad sin miedo: ¿quién creéis que está quedando bien con su pareja delante de todos pero tonteando por detrás?",
            "¿Qué tentación está intentando conquistar a más de una persona a la vez en la villa?",
            "¿Quién está poniendo excusas para justificar que está jugando a dos bandas? Dad nombres.",
            "Si tuvierais que apostar quién será el/la protagonista de la próxima alarma, ¿a quién señalaríais?",
        ],
    ),
    "dilema": (
        "⚖️ ¿Tu pareja o tu tentación?",
        [
            "Momento de mojarse: si tuvieras que elegir hoy mismo con quién pasar una cita a solas sin cámaras, ¿eliges tu pareja o tu tentación?",
            "Si solo pudieras salvar a una persona de la expulsión en La Isla, ¿salvarías a tu pareja o a tu tentación?",
            "¿Quién te entiende mejor ahora mismo dentro de La Isla: tu pareja o tu tentación?",
        ],
    ),
    "reto": (
        "💋 Reto Picante con Tentación",
        [
            "Elige a tu tentación favorita y dedícale una frase que haría sonar la alarma al instante.",
            "Juego del Hielo: menciona a una tentación y decid qué haríais en una cita de 10 minutos sin cámaras.",
            "Mirada de 15 segundos: concursante y tentación deben escribirse 3 palabras que describan la química que tienen.",
            "Verdad o Reto: confiesa qué es lo más atrevido que harías con tu tentación si supieras que no hay imágenes.",
        ],
    ),
}


# --- GESTIÓN DE DATOS ---
DEFAULT_BIENVENIDA = (
    "🌴 Bienvenido/a a <b>La Isla</b>, {usuario}.\n"
    "Aquí vienes a poner a prueba tu relación... "
    "Prepárate, porque pronto habrá imágenes para ti."
)

DEFAULT_DESPEDIDA = (
    "🚪 <b>{usuario}</b> ha abandonado La Isla.\n"
    "La hoguera sigue encendida para los que se quedan..."
)

DEFAULT_REGLAS = (
    "📋 <b>Reglas de La Isla:</b>\n"
    "1. Respeto entre todos los participantes y tentaciones.\n"
    "2. Prohibido el spam o contenido fuera de lugar.\n"
    "3. Lo que pasa en las citas privadas queda registrado por Sandra.\n"
    "4. Si necesitas ayuda, escribe <code>@admin</code> en el chat."
)


def ahora_es():
    return datetime.now(ZONA_HORARIA)


def cargar_datos():
    base = {
        "owner_id": int(ENV_OWNER_ID) if (ENV_OWNER_ID and ENV_OWNER_ID.isdigit()) else None,
        "owner_name": "Propietaria del Grupo",
        "admins": [],
        "parejas": [],
        "tentaciones": [],
        "miembros": {},
        "actividad": {},
        "sala_privada": None,
        "grupo_privado_id": None,
        "grupo_principal_id": None,
        "auto_pruebas": True,
        "ultima_prueba_auto": "",
        "ultima_prueba_titulo": "",
        "prueba_principal_activa": None,
        "texto_bienvenida": DEFAULT_BIENVENIDA,
        "texto_despedida": DEFAULT_DESPEDIDA,
        "texto_reglas": DEFAULT_REGLAS,
    }
    if os.path.exists(ARCHIVO_DATOS):
        try:
            with open(ARCHIVO_DATOS, "r", encoding="utf-8") as f:
                cargado = json.load(f)
                base.update(cargado)
        except Exception:
            pass
    for p in base["parejas"]:
        if "puntos" not in p:
            p["puntos"] = 0
    return base


def guardar_datos(datos):
    with open(ARCHIVO_DATOS, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)


def nombre_usuario(user):
    if not user:
        return "Usuario"
    if user.username:
        return f"@{user.username}"
    return user.full_name or "Usuario"


def registrar_miembro(user, datos):
    if not user or user.is_bot:
        return
    uid = str(user.id)
    datos["miembros"][uid] = {
        "id": user.id,
        "nombre": user.full_name or nombre_usuario(user),
        "user": nombre_usuario(user),
    }


async def obtener_id_creadora_grupo(context: ContextTypes.DEFAULT_TYPE, chat_id: int):
    try:
        admins = await context.bot.get_chat_administrators(chat_id)
        for admin in admins:
            if admin.status == "creator":
                return admin.user.id, admin.user
    except Exception as e:
        logging.warning(f"No se pudo obtener la propietaria del grupo {chat_id}: {e}")
    return None, None


async def es_propietaria_grupo(
    context: ContextTypes.DEFAULT_TYPE,
    datos: dict,
    user,
    chat=None,
    message=None,
) -> bool:
    es_grupo = bool(chat and chat.type in ("group", "supergroup"))
    if es_grupo and chat.id != datos.get("grupo_privado_id"):
        grupo_id = chat.id
    else:
        grupo_id = datos.get("grupo_principal_id")

    if not grupo_id:
        return False

    # Si la propietaria del grupo envía un mensaje o comando en modo administradora anónima
    if es_grupo and message and message.sender_chat and message.sender_chat.id == grupo_id:
        creadora_id, creadora_user = await obtener_id_creadora_grupo(context, grupo_id)
        cambio = False
        if creadora_id and datos.get("owner_id") != creadora_id:
            datos["owner_id"] = creadora_id
            if creadora_user:
                datos["owner_name"] = nombre_usuario(creadora_user)
            cambio = True
        if datos.get("grupo_principal_id") != grupo_id:
            datos["grupo_principal_id"] = grupo_id
            cambio = True
        if cambio:
            guardar_datos(datos)
        return True

    if not user or user.is_bot:
        return False

    # Verificación directa en Telegram del rango "creator" (Propietaria del grupo)
    try:
        miembro = await context.bot.get_chat_member(grupo_id, user.id)
        if miembro.status == "creator":
            cambio = False
            if datos.get("owner_id") != user.id:
                datos["owner_id"] = user.id
                datos["owner_name"] = nombre_usuario(user)
                cambio = True
            if es_grupo and chat.id != datos.get("grupo_privado_id") and datos.get("grupo_principal_id") != grupo_id:
                datos["grupo_principal_id"] = grupo_id
                cambio = True
            if cambio:
                guardar_datos(datos)
            return True
        return False
    except Exception as e:
        logging.warning(f"Error verificando propietaria del grupo: {e}")
        return datos.get("owner_id") is not None and user.id == datos.get("owner_id")


async def es_autorizada_grupo(
    context: ContextTypes.DEFAULT_TYPE,
    datos: dict,
    user,
    chat=None,
    message=None,
) -> bool:
    if await es_propietaria_grupo(context, datos, user, chat=chat, message=message):
        return True
    if user and not user.is_bot and user.id in datos.get("admins", []):
        return True
    return False


async def verificar_propietaria_auto(update: Update, context: ContextTypes.DEFAULT_TYPE, datos: dict):
    user = update.effective_user
    chat = update.effective_chat
    msg = update.effective_message
    await es_propietaria_grupo(context, datos, user, chat=chat, message=msg)


def es_autorizada_sync(user_id, datos):
    return (datos.get("owner_id") is not None and user_id == datos.get("owner_id")) or user_id in datos.get("admins", [])


def obtener_concursantes(datos):
    lista = []
    for p in datos["parejas"]:
        for persona in (p["p1"], p["p2"]):
            if persona not in lista:
                lista.append(persona)
    return lista


def registrar_evento_concursante(nombre_concursante: str, texto_evento: str, datos: dict, sumar_msg: bool = False):
    clave = nombre_concursante.strip().lower()
    if clave not in datos["actividad"]:
        datos["actividad"][clave] = {
            "nombre": nombre_concursante.strip(),
            "mensajes": 0,
            "eventos": [],
        }
    if sumar_msg:
        datos["actividad"][clave]["mensajes"] += 1
    if texto_evento:
        hora = ahora_es().strftime("%d/%m %H:%M")
        datos["actividad"][clave]["eventos"].append(f"[{hora}] {texto_evento}")
        datos["actividad"][clave]["eventos"] = datos["actividad"][clave]["eventos"][-15:]


def buscar_id_por_nombre(nombre_buscado: str, datos: dict):
    objetivo = nombre_buscado.strip().lower()
    for uid, info in datos["miembros"].items():
        if info["user"].lower() == objetivo or info["nombre"].lower() == objetivo:
            return info["id"]
    return None


def formatear_texto_usuario(plantilla: str, mencion_html: str) -> str:
    if "{usuario}" in plantilla:
        return plantilla.replace("{usuario}", mencion_html)
    return f"{plantilla}\n\n👤 {mencion_html}"


# --- GENERADOR DE IMAGEN VISUAL "TABLET DE LA ISLA" ---
def generar_imagen_tablet(nombre: str, pareja_info: str, tentadores: list, info_act: dict):
    if not TIENE_PIL:
        return None

    ancho, alto = 900, 1120
    img = Image.new("RGB", (ancho, alto), color=(18, 12, 24))
    draw = ImageDraw.Draw(img)

    draw.rectangle([20, 20, ancho - 20, alto - 20], outline=(235, 168, 52), width=5)
    draw.rectangle([34, 34, ancho - 34, alto - 34], outline=(180, 50, 50), width=2)

    draw.rectangle([36, 36, ancho - 36, 175], fill=(42, 18, 32))
    font_titulo = ImageFont.load_default()

    draw.text((65, 62), "TABLET OFICIAL DE LA ISLA  |  ARCHIVO CONFIDENCIAL", fill=(235, 168, 52), font=font_titulo)
    draw.text((65, 102), f"HAY MAS IMAGENES PARA: {nombre.upper()}", fill=(255, 255, 255), font=font_titulo)
    draw.text((65, 138), f"Informe generado por Sandra  •  {ahora_es().strftime('%d/%m/%Y %H:%M')}", fill=(200, 180, 190), font=font_titulo)

    draw.rectangle([55, 200, ancho - 55, 345], fill=(30, 22, 40), outline=(95, 65, 110), width=2)
    draw.text((75, 218), f"CONCURSANTE: {nombre}", fill=(255, 220, 130), font=font_titulo)
    draw.text((75, 250), f"PAREJA Y ESTADO: {pareja_info}", fill=(230, 230, 240), font=font_titulo)
    tent_txt = ", ".join(tentadores) if tentadores else "Ninguna tentacion asignada aun"
    draw.text((75, 282), f"TENTACION EN VILLA: {tent_txt}", fill=(255, 130, 130), font=font_titulo)
    msgs = info_act.get("mensajes", 0)
    draw.text((75, 314), f"ACTIVIDAD REGISTRADA EN LA ISLA: {msgs} intervenciones", fill=(150, 230, 180), font=font_titulo)

    draw.rectangle([55, 370, ancho - 55, alto - 95], fill=(24, 18, 32), outline=(235, 168, 52), width=2)
    draw.text((75, 390), "ESCENAS Y MOMENTOS CAPTADOS EN LA VILLA:", fill=(235, 168, 52), font=font_titulo)
    draw.line([(75, 415), (ancho - 75, 415)], fill=(120, 85, 40), width=2)

    eventos = info_act.get("eventos", [])
    if not eventos:
        eventos = [
            f"• {nombre} mantiene la calma en la villa por ahora.",
            "• Sandra sigue vigilando cada mensaje, cita y acercamiento.",
        ]

    y = 435
    for ev in eventos[-10:]:
        lineas_envueltas = textwrap.wrap(ev, width=92)
        for linea in lineas_envueltas:
            if y > alto - 130:
                break
            draw.text((75, y), linea, fill=(240, 240, 245), font=font_titulo)
            y += 24
        y += 10

    draw.text((65, alto - 68), "La Isla de las Tentaciones  •  Todo queda grabado por Sandra", fill=(180, 160, 175), font=font_titulo)

    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    buffer.seek(0)
    return buffer


# --- MENÚ PRINCIPAL ---
def teclado_principal():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("⚙️ Configuración", callback_data="menu_config"),
            InlineKeyboardButton("📜 Comandos", callback_data="menu_comandos"),
        ],
        [
            InlineKeyboardButton("🔥 Hoguera", callback_data="menu_hoguera"),
            InlineKeyboardButton("📱 Imágenes", callback_data="menu_imagenes"),
        ],
        [
            InlineKeyboardButton("💑 Parejas", callback_data="menu_parejas"),
            InlineKeyboardButton("🍎 Tentaciones", callback_data="menu_tentaciones"),
        ],
        [
            InlineKeyboardButton("💘 Citas (Privado)", callback_data="menu_citas"),
            InlineKeyboardButton("🎯 Pruebas", callback_data="menu_pruebas"),
        ],
        [
            InlineKeyboardButton("🏆 Ranking", callback_data="menu_ranking"),
            InlineKeyboardButton("📋 Reglas", callback_data="menu_reglas"),
        ],
        [
            InlineKeyboardButton("👋 Bienvenida", callback_data="menu_bienvenida"),
            InlineKeyboardButton("🚪 Despedida", callback_data="menu_despedida"),
        ],
    ])


TEXTO_START = (
    "Bienvenidos a La Isla. Soy Sandra.\n"
    "Pulsa sobre el botón que desees para ver lo que puedes hacer aquí."
)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.effective_message
    user = update.effective_user
    chat = update.effective_chat
    if not mensaje:
        return

    datos = cargar_datos()
    if user:
        registrar_miembro(user, datos)

    if chat and chat.type == "private" and not datos.get("grupo_principal_id"):
        await mensaje.reply_html(
            "⛔ Para activar Sandra, la <b>propietaria del grupo</b> debe añadir este bot como administrador en el grupo y escribir <code>/start</code> dentro del grupo."
        )
        return

    if not await es_autorizada_grupo(context, datos, user, chat=chat, message=mensaje):
        await mensaje.reply_text("⛔ Solo la propietaria del grupo o las administradoras pueden usar /start y el panel de Sandra.")
        return

    guardar_datos(datos)
    await mensaje.reply_text(TEXTO_START, reply_markup=teclado_principal())


# --- BIENVENIDA Y DESPEDIDA AUTOMÁTICAS ---
async def bienvenida(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.effective_message
    if not mensaje or not mensaje.new_chat_members:
        return

    datos = cargar_datos()
    for miembro in mensaje.new_chat_members:
        if miembro.is_bot:
            continue
        registrar_miembro(miembro, datos)
        texto_b = formatear_texto_usuario(datos["texto_bienvenida"], miembro.mention_html())
        texto_final = f"{texto_b}\n\n{datos['texto_reglas']}"
        await mensaje.reply_html(texto_final)
    guardar_datos(datos)


async def despedida(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.effective_message
    if not mensaje or not mensaje.left_chat_member:
        return

    miembro = mensaje.left_chat_member
    if miembro.is_bot:
        return

    datos = cargar_datos()
    nombre_html = html.escape(miembro.full_name or nombre_usuario(miembro))
    texto_final = formatear_texto_usuario(datos["texto_despedida"], nombre_html)
    await mensaje.reply_html(texto_final)


# --- TEXTOS Y TECLADOS ---
def texto_comandos():
    return (
        "📜 <b>Comandos de La Isla:</b>\n\n"
        "<b>👑 Solo Propietaria del Grupo / Administradoras:</b>\n"
        "• /start - Abrir panel principal de Sandra\n"
        "• /crearpareja - Crear una pareja (ej: <code>/crearpareja @Ana y @Juan</code>)\n"
        "• /creartentacion - Asignar tentación a un concursante\n"
        "• /pruebaprincipal - Activar y lanzar Prueba Principal (+25 pts)\n"
        "• /finpruebaprincipal - Finalizar Prueba Principal y pausar auto\n"
        "• /pruebas - Menú de pruebas, tentaciones y puntos\n"
        "• /cita - Abrir cita privada con tiempo o manual\n"
        "• /fincita - Cerrar la cita o sala privada actual\n"
        "• /hoguera - Abrir hogueras de La Isla\n"
        "• /imagenes - Generar imágenes acumuladas de un concursante\n"
        "• /addadmin - Dar permiso de administradora en Sandra\n\n"
        "<b>👥 Para todos en el grupo:</b>\n"
        "• /ranking - Ver la clasificación de puntos de La Isla\n"
        "• /pareja - Ver estado y puntos de las parejas\n"
        "• /tentacion - Ver tentadores y a por quién van\n"
        "• /reglas o /rules - Ver las reglas del grupo\n"
        "• <code>@admin</code> - Avisar y mencionar a la propietaria"
    )


def texto_parejas(datos):
    if not datos["parejas"]:
        return (
            "💑 <b>Parejas de La Isla</b>\n\n"
            "Todavía no hay parejas creadas.\n"
            "Usa /crearpareja para añadir la primera."
        )

    lineas = ["💑 <b>Parejas de La Isla</b>\n"]
    for i, p in enumerate(datos["parejas"], start=1):
        p1 = p["p1"]
        p2 = p["p2"]
        estado = p.get("estado", "💚 Van bien")
        puntos = p.get("puntos", 0)

        tent_p1 = [t["tentador"] for t in datos["tentaciones"] if t["objetivo"].lower() == p1.lower()]
        tent_p2 = [t["tentador"] for t in datos["tentaciones"] if t["objetivo"].lower() == p2.lower()]

        txt_t1 = ", ".join(html.escape(x) for x in tent_p1) if tent_p1 else "Ninguna aún"
        txt_t2 = ", ".join(html.escape(x) for x in tent_p2) if tent_p2 else "Ninguna aún"

        lineas.append(
            f"<b>{i}. {html.escape(p1)} y {html.escape(p2)}</b> — 🏆 <b>{puntos} pts</b>\n"
            f"   • Estado: {estado}\n"
            f"   • Tentación de {html.escape(p1)}: {txt_t1}\n"
            f"   • Tentación de {html.escape(p2)}: {txt_t2}\n"
        )
    return "\n".join(lineas)


def texto_ranking(datos):
    if not datos["parejas"]:
        return "🏆 <b>Ranking de Puntos de La Isla</b>\n\nTodavía no hay parejas registradas en la clasificación."
    ordenadas = sorted(datos["parejas"], key=lambda x: x.get("puntos", 0), reverse=True)
    medallas = ["🥇", "🥈", "🥉"]
    lineas = ["🏆 <b>Ranking de Puntos de La Isla</b>\n"]
    for idx, p in enumerate(ordenadas):
        icono = medallas[idx] if idx < 3 else f"{idx + 1}."
        lineas.append(
            f"{icono} <b>{html.escape(p['p1'])} y {html.escape(p['p2'])}</b>: "
            f"<b>{p.get('puntos', 0)} pts</b> ({p.get('estado', '💚 Van bien')})"
        )
    return "\n".join(lineas)


def teclado_ranking(datos, user_id: int):
    botones = []
    if es_autorizada_sync(user_id, datos):
        if datos["parejas"]:
            botones.append([
                InlineKeyboardButton(f"🏆 Dar +{PUNTOS_PRINCIPAL} pts", callback_data=f"darpuntos_{PUNTOS_PRINCIPAL}"),
                InlineKeyboardButton(f"⭐ Dar +{PUNTOS_SECUNDARIA} pts", callback_data=f"darpuntos_{PUNTOS_SECUNDARIA}"),
            ])
        botones.append([InlineKeyboardButton("🎯 Ir a Pruebas", callback_data="menu_pruebas")])
        botones.append([InlineKeyboardButton("🏠 Menú principal", callback_data="menu_principal")])
    else:
        botones.append([InlineKeyboardButton("🔄 Actualizar Ranking", callback_data="menu_ranking")])
    return InlineKeyboardMarkup(botones)


def texto_tentaciones(datos):
    if not datos["tentaciones"]:
        return (
            "🍎 <b>Tentaciones de La Isla</b>\n\n"
            "Todavía no hay tentaciones registradas.\n"
            "Usa /creartentacion para elegir a quién quieres tentar."
        )

    lineas = ["🍎 <b>Tentaciones de La Isla</b>\n"]
    for i, t in enumerate(datos["tentaciones"], start=1):
        tentador = html.escape(t["tentador"])
        objetivo = html.escape(t["objetivo"])
        lineas.append(f"{i}. 🍎 <b>{tentador}</b> va a por <b>{objetivo}</b>")
    return "\n".join(lineas)


def teclado_hogueras():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("1ª Hoguera de chicas", callback_data="hog_1")],
        [InlineKeyboardButton("2ª Hoguera de chicos", callback_data="hog_2")],
        [InlineKeyboardButton("3ª Hoguera de confrontación (Privado)", callback_data="hog_3")],
        [InlineKeyboardButton("4ª Hoguera final (Decisión)", callback_data="hog_4")],
        [InlineKeyboardButton("🔙 Volver al menú", callback_data="menu_principal")],
    ])


def teclado_imagenes(datos):
    concursantes = obtener_concursantes(datos)
    botones = []
    fila = []
    for idx, nombre in enumerate(concursantes):
        fila.append(InlineKeyboardButton(f"👤 {nombre}", callback_data=f"img_{idx}"))
        if len(fila) == 2:
            botones.append(fila)
            fila = []
    if fila:
        botones.append(fila)
    botones.append([InlineKeyboardButton("🔙 Volver al menú", callback_data="menu_principal")])
    return InlineKeyboardMarkup(botones)


def teclado_menu_pruebas(datos):
    auto_activo = datos.get("auto_pruebas", True)
    estado_auto = "🟢 Auto L-X-V 11:00: ACTIVADO" if auto_activo else "🔴 Auto L-X-V 11:00: PAUSADO"
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(f"🔥 Lanzar Prueba Principal (+{PUNTOS_PRINCIPAL} pts)", callback_data="lanzar_principal")],
        [InlineKeyboardButton(estado_auto, callback_data="toggle_autopruebas")],
        [
            InlineKeyboardButton("❓ Preguntas (+10)", callback_data="sec_preguntas"),
            InlineKeyboardButton("👀 ¿A quién echas el ojo?", callback_data="sec_ojo"),
        ],
        [
            InlineKeyboardButton("🎭 Dos bandas (+10)", callback_data="sec_dosbandas"),
            InlineKeyboardButton("⚖️ ¿Pareja o tentación?", callback_data="sec_dilema"),
        ],
        [
            InlineKeyboardButton("💋 Reto con Tentación (+10)", callback_data="sec_reto"),
            InlineKeyboardButton("🏆 Ranking Puntos", callback_data="menu_ranking"),
        ],
        [InlineKeyboardButton("🔙 Volver al menú", callback_data="menu_principal")],
    ])


# --- PRUEBAS PRINCIPALES (PROGRAMADAS L-X-V 11:00 Y MANUALES - SOLO ADMINS) ---
def construir_mensaje_prueba_principal(datos: dict, origen: str = "manual"):
    candidatas = [p for p in PRUEBAS_PRINCIPALES if p[0] != datos.get("ultima_prueba_titulo")]
    titulo, descripcion = random.choice(candidatas or PRUEBAS_PRINCIPALES)
    datos["ultima_prueba_titulo"] = titulo
    datos["prueba_principal_activa"] = {
        "titulo": titulo,
        "inicio": ahora_es().strftime("%d/%m %H:%M"),
    }
    guardar_datos(datos)

    cabecera = (
        "⏰ <b>PRUEBA PRINCIPAL SEMANAL DE LA ISLA</b>"
        if origen == "auto"
        else "🔥 <b>PRUEBA PRINCIPAL DE LA ISLA</b>"
    )
    texto = (
        f"{cabecera}\n\n"
        f"<b>{html.escape(titulo)}</b>\n\n"
        f"{html.escape(descripcion)}\n\n"
        f"🏆 <b>Recompensa:</b> <code>+{PUNTOS_PRINCIPAL} puntos</code> para las parejas que superen la prueba.\n"
        f"<i>Participad en el chat y Sandra sumará los puntos a quienes lo hagan bien.</i>"
    )
    teclado = InlineKeyboardMarkup([
        [InlineKeyboardButton(f"🏆 Dar +{PUNTOS_PRINCIPAL} pts (Admin)", callback_data=f"darpuntos_{PUNTOS_PRINCIPAL}")],
        [InlineKeyboardButton("🛑 Finalizar Prueba (Admin)", callback_data="fin_principal")],
        [InlineKeyboardButton("📊 Ver Ranking", callback_data="menu_ranking")],
    ])
    return texto, teclado


async def bucle_pruebas_automaticas(bot):
    """Comprueba cada 30s si es Lunes (0), Miércoles (2) o Viernes (4) a las 11:00 en España."""
    while True:
        try:
            await asyncio.sleep(30)
            ahora = ahora_es()
            if ahora.weekday() in (0, 2, 4) and ahora.hour == 11 and ahora.minute in (0, 1):
                datos = cargar_datos()
                hoy_str = ahora.strftime("%Y-%m-%d")
                grupo_id = datos.get("grupo_principal_id")
                if datos.get("auto_pruebas", True) and grupo_id and datos.get("ultima_prueba_auto") != hoy_str:
                    datos["ultima_prueba_auto"] = hoy_str
                    texto, teclado = construir_mensaje_prueba_principal(datos, origen="auto")
                    await bot.send_message(
                        chat_id=grupo_id,
                        text=texto,
                        parse_mode="HTML",
                        reply_markup=teclado,
                    )
        except Exception:
            pass


async def post_init_app(app):
    asyncio.create_task(bucle_pruebas_automaticas(app.bot))


async def cmd_pruebaprincipal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.effective_message
    user = update.effective_user
    chat = update.effective_chat
    datos = cargar_datos()
    if user:
        registrar_miembro(user, datos)

    if not await es_autorizada_grupo(context, datos, user, chat=chat, message=mensaje):
        await mensaje.reply_text("⛔ Solo la propietaria del grupo o las administradoras pueden iniciar los juegos principales.")
        return

    if chat and chat.type in ("group", "supergroup"):
        datos["grupo_principal_id"] = chat.id

    datos["auto_pruebas"] = True
    texto, teclado = construir_mensaje_prueba_principal(datos, origen="manual")
    await mensaje.reply_html(
        f"✅ <i>Pruebas automáticas (Lunes, Miércoles y Viernes a las 11:00) activadas.</i>\n\n{texto}",
        reply_markup=teclado,
    )


async def cmd_finpruebaprincipal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.effective_message
    user = update.effective_user
    chat = update.effective_chat
    datos = cargar_datos()

    if not await es_autorizada_grupo(context, datos, user, chat=chat, message=mensaje):
        await mensaje.reply_text("⛔ Solo la propietaria del grupo o las administradoras pueden detener los juegos principales.")
        return

    activa = datos.get("prueba_principal_activa")
    datos["prueba_principal_activa"] = None
    datos["auto_pruebas"] = False
    guardar_datos(datos)

    if activa:
        await mensaje.reply_html(
            f"🛑 <b>Prueba Principal finalizada:</b> {html.escape(activa['titulo'])}\n"
            "⏸️ Las pruebas automáticas (L-X-V 11:00) han quedado pausadas. Usa /pruebaprincipal cuando quieras volver a activarlas."
        )
    else:
        await mensaje.reply_html(
            "⏸️ <b>Pruebas Principales automáticas pausadas.</b>\n"
            "Usa /prueb
