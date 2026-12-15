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
            "Usa /pruebaprincipal cuando quieras reactivarlas y lanzar una nueva prueba."
        )


# --- COMANDOS PÚBLICOS (USUARIOS, PROPIETARIA Y ADMINS) ---
async def cmd_ranking(update: Update, context: ContextTypes.DEFAULT_TYPE):
    datos = cargar_datos()
    user = update.effective_user
    if user:
        registrar_miembro(user, datos)
        guardar_datos(datos)
    await update.effective_message.reply_html(
        texto_ranking(datos),
        reply_markup=teclado_ranking(datos, user.id if user else 0),
    )


async def cmd_comandos(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_html(texto_comandos())


async def cmd_reglas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    datos = cargar_datos()
    await update.effective_message.reply_html(datos["texto_reglas"])


async def cmd_pareja(update: Update, context: ContextTypes.DEFAULT_TYPE):
    datos = cargar_datos()
    await update.effective_message.reply_html(
        texto_parejas(datos),
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏆 Ver Ranking", callback_data="menu_ranking")]]),
    )


async def cmd_tentacion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    datos = cargar_datos()
    await update.effective_message.reply_html(texto_tentaciones(datos))


# --- COMANDOS RESTRINGIDOS (SOLO PROPIETARIA DEL GRUPO Y ADMINISTRADORAS) ---
async def cmd_hoguera(update: Update, context: ContextTypes.DEFAULT_TYPE):
    datos = cargar_datos()
    if not await es_autorizada_grupo(context, datos, update.effective_user, chat=update.effective_chat, message=update.effective_message):
        await update.effective_message.reply_text("⛔ Solo la propietaria del grupo o las administradoras pueden abrir las hogueras.")
        return

    await update.effective_message.reply_html(
        "🔥 <b>Hogueras de La Isla</b>\n\nSelecciona qué hoguera quieres abrir:",
        reply_markup=teclado_hogueras(),
    )


async def cmd_imagenes(update: Update, context: ContextTypes.DEFAULT_TYPE):
    datos = cargar_datos()
    if update.effective_user:
        registrar_miembro(update.effective_user, datos)

    if not await es_autorizada_grupo(context, datos, update.effective_user, chat=update.effective_chat, message=update.effective_message):
        await update.effective_message.reply_text("⛔ Solo la propietaria del grupo o las administradoras pueden sacar imágenes.")
        return

    guardar_datos(datos)
    concursantes = obtener_concursantes(datos)
    if not concursantes:
        await update.effective_message.reply_text("Aún no hay concursantes. Crea primero una pareja con /crearpareja.")
        return

    await update.effective_message.reply_html(
        "📱 <b>Imágenes para... :</b>\n\nPulsa sobre el concursante para ver todo lo que ha hecho hasta ahora:",
        reply_markup=teclado_imagenes(datos),
    )


async def cmd_pruebas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    datos = cargar_datos()
    if not await es_autorizada_grupo(context, datos, update.effective_user, chat=update.effective_chat, message=update.effective_message):
        await update.effective_message.reply_text("⛔ Solo la propietaria del grupo o las administradoras pueden gestionar las pruebas.")
        return

    await update.effective_message.reply_html(
        "🎯 <b>Pruebas y Juegos de La Isla</b>\n\n"
        f"• <b>Prueba Principal:</b> <code>+{PUNTOS_PRINCIPAL} pts</code> (Auto Lunes, Miércoles y Viernes a las 11:00)\n"
        f"• <b>Pruebas Rápidas y Tentaciones:</b> <code>+{PUNTOS_SECUNDARIA} pts</code>\n\n"
        "Elige qué prueba quieres lanzar:",
        reply_markup=teclado_menu_pruebas(datos),
    )


async def cmd_cita(update: Update, context: ContextTypes.DEFAULT_TYPE):
    datos = cargar_datos()
    if update.effective_user:
        registrar_miembro(update.effective_user, datos)

    if not await es_autorizada_grupo(context, datos, update.effective_user, chat=update.effective_chat, message=update.effective_message):
        await update.effective_message.reply_text("⛔ Solo la propietaria del grupo o las administradoras pueden iniciar citas.")
        return

    guardar_datos(datos)
    concursantes = obtener_concursantes(datos)
    if not concursantes or not datos["tentaciones"]:
        await update.effective_message.reply_text(
            "Para abrir una cita necesitas tener al menos una pareja (/crearpareja) y una tentación (/creartentacion)."
        )
        return

    botones = []
    for idx, nombre in enumerate(concursantes):
        botones.append([InlineKeyboardButton(f"👤 {nombre}", callback_data=f"cita1_{idx}")])
    botones.append([InlineKeyboardButton("🔙 Volver al menú", callback_data="menu_principal")])

    await update.effective_message.reply_html(
        "💘 <b>Cita Privada en La Isla</b>\n\nPaso 1: Elige el concursante que va a tener la cita:",
        reply_markup=InlineKeyboardMarkup(botones),
    )


async def cerrar_sala_activa(bot, datos: dict, motivo: str = ""):
    sala = datos.get("sala_privada")
    if not sala:
        return None

    resumen = (
        f"🔚 <b>{html.escape(sala['tipo'])} finalizada</b>{motivo}\n"
        f"Participantes: <b>{html.escape(sala['p1_nombre'])}</b> y <b>{html.escape(sala['p2_nombre'])}</b>\n"
        f"Mensajes registrados: <b>{len(sala['mensajes'])}</b>\n\n"
        "<i>Sandra ha guardado todo lo ocurrido para las próximas imágenes y hogueras.</i>"
    )
    datos["sala_privada"] = None
    guardar_datos(datos)

    for uid in {sala.get("p1_id"), sala.get("p2_id"), datos.get("owner_id")}:
        if uid:
            try:
                await bot.send_message(chat_id=uid, text=resumen, parse_mode="HTML")
            except Exception:
                pass
    return resumen


async def temporizador_cita(bot, cita_id: str, minutos: int, grupo_chat_id: int):
    await asyncio.sleep(minutos * 60)
    datos = cargar_datos()
    sala = datos.get("sala_privada")
    if sala and sala.get("cita_id") == cita_id:
        resumen = await cerrar_sala_activa(bot, datos, f" (tiempo cumplido: {minutos} min)")
        if resumen and grupo_chat_id:
            try:
                await bot.send_message(chat_id=grupo_chat_id, text=resumen, parse_mode="HTML")
            except Exception:
                pass


async def cmd_fincita(update: Update, context: ContextTypes.DEFAULT_TYPE):
    datos = cargar_datos()
    if not await es_autorizada_grupo(context, datos, update.effective_user, chat=update.effective_chat, message=update.effective_message):
        await update.effective_message.reply_text("⛔ Solo la propietaria del grupo o las administradoras pueden usar /fincita.")
        return

    sala = datos.get("sala_privada")
    if not sala:
        await update.effective_message.reply_text("No hay ninguna cita o sala privada activa ahora mismo.")
        return

    resumen = await cerrar_sala_activa(context.bot, datos, " (cerrada por la administración)")
    if resumen:
        await update.effective_message.reply_html(resumen)


async def cmd_salaprivada(update: Update, context: ContextTypes.DEFAULT_TYPE):
    datos = cargar_datos()
    chat = update.effective_chat
    if not await es_autorizada_grupo(context, datos, update.effective_user, chat=chat, message=update.effective_message):
        await update.effective_message.reply_text("⛔ Solo la propietaria del grupo o las administradoras pueden vincular un grupo privado.")
        return
    if chat.type not in ("group", "supergroup"):
        await update.effective_message.reply_text("Usa este comando dentro del grupo privado que quieras usar para las citas.")
        return

    datos["grupo_privado_id"] = chat.id
    guardar_datos(datos)
    await update.effective_message.reply_text(
        "✅ Este grupo privado queda vinculado como Sala Privada de Sandra para citas y hogueras de confrontación."
    )


# --- CREAR PAREJA ---
def procesar_pareja(texto, datos):
    partes = re.split(r"\s+y\s+|\s*[-,/]\s*", texto.strip(), maxsplit=1, flags=re.IGNORECASE)
    if len(partes) != 2 or not partes[0].strip() or not partes[1].strip():
        return None
    p1 = partes[0].strip()
    p2 = partes[1].strip()
    datos["parejas"].append({"p1": p1, "p2": p2, "estado": "💚 Van bien", "puntos": 0})
    registrar_evento_concursante(p1, f"Entró a La Isla en pareja con {p2}.", datos)
    registrar_evento_concursante(p2, f"Entró a La Isla en pareja con {p1}.", datos)
    guardar_datos(datos)
    return p1, p2


async def cmd_crearpareja(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.effective_message
    user = update.effective_user
    datos = cargar_datos()
    if user:
        registrar_miembro(user, datos)

    if not await es_autorizada_grupo(context, datos, user, chat=update.effective_chat, message=mensaje):
        await mensaje.reply_text("⛔ Solo la propietaria del grupo o las administradoras pueden crear parejas.")
        return

    guardar_datos(datos)
    argumento = " ".join(context.args).strip()
    if argumento:
        resultado = procesar_pareja(argumento, datos)
        if not resultado:
            await mensaje.reply_html("Formato no válido. Escríbelo así:\n<code>/crearpareja @Ana y @Juan</code>")
            return
        p1, p2 = resultado
        await mensaje.reply_html(
            f"💑 <b>¡Nueva pareja en La Isla!</b>\n"
            f"<b>{html.escape(p1)}</b> y <b>{html.escape(p2)}</b> entran juntos a poner a prueba su amor.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("💑 Ver parejas", callback_data="menu_parejas")]]),
        )
    else:
        context.user_data["esperando_pareja"] = True
        await mensaje.reply_html(
            "💑 Escribe ahora los @usuarios o nombres de la pareja separados por <b>y</b>:\n"
            "<i>Ejemplo: @Ana y @Juan</i>"
        )


# --- CREAR TENTACIÓN ---
async def cmd_creartentacion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.effective_message
    user = update.effective_user
    datos = cargar_datos()
    if user:
        registrar_miembro(user, datos)

    if not await es_autorizada_grupo(context, datos, user, chat=update.effective_chat, message=mensaje):
        await mensaje.reply_text("⛔ Solo la propietaria del grupo o las administradoras pueden asignar tentaciones.")
        return

    guardar_datos(datos)
    concursantes = obtener_concursantes(datos)
    if not concursantes:
        await mensaje.reply_text("Primero tiene que haber alguna pareja creada con /crearpareja.")
        return

    tentador = " ".join(context.args).strip()
    if not tentador:
        context.user_data["esperando_tentador"] = True
        await mensaje.reply_html(
            "🍎 Escribe primero el <b>@usuario o nombre de la tentación</b> (ej: <code>@Carlos</code>):"
        )
        return

    context.user_data["tentador_actual"] = tentador
    botones = []
    fila = []
    for idx, nombre in enumerate(concursantes):
        fila.append(InlineKeyboardButton(f"💘 {nombre}", callback_data=f"tent_{idx}"))
        if len(fila) == 2:
            botones.append(fila)
            fila = []
    if fila:
        botones.append(fila)

    await mensaje.reply_html(
        f"🍎 Elige a qué concursante va a tentar <b>{html.escape(tentador)}</b>:",
        reply_markup=InlineKeyboardMarkup(botones),
    )


# --- AÑADIR ADMIN ---
async def cmd_addadmin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.effective_message
    user = update.effective_user
    datos = cargar_datos()
    if user:
        registrar_miembro(user, datos)

    if not await es_propietaria_grupo(context, datos, user, chat=update.effective_chat, message=mensaje):
        await mensaje.reply_html(
            "⛔ Solo la <b>propietaria del grupo</b> puede añadir administradoras en Sandra."
        )
        return

    nuevo_id = None
    nuevo_nombre = ""

    if mensaje.reply_to_message and mensaje.reply_to_message.from_user:
        objetivo = mensaje.reply_to_message.from_user
        registrar_miembro(objetivo, datos)
        nuevo_id = objetivo.id
        nuevo_nombre = nombre_usuario(objetivo)
    elif context.args:
        arg = context.args[0].strip()
        if arg.isdigit():
            nuevo_id = int(arg)
            nuevo_nombre = str(nuevo_id)
        else:
            nuevo_id = buscar_id_por_nombre(arg, datos)
            nuevo_nombre = arg

    if not nuevo_id:
        await mensaje.reply_html(
            "Para añadir una admin, <b>responde a un mensaje suyo</b> con <code>/addadmin</code> "
            "o selecciónala desde <b>⚙️ Configuración -> 👑 Gestionar Admins</b>."
        )
        return

    if nuevo_id not in datos["admins"]:
        datos["admins"].append(nuevo_id)
    guardar_datos(datos)
    await mensaje.reply_html(f"✅ <b>{html.escape(nuevo_nombre)}</b> ahora es administradora de Sandra.")


# --- ABRIR SALA PRIVADA ---
async def iniciar_sala_privada(query, context, datos, tipo: str, p1_nombre: str, p2_nombre: str, minutos: int = 0):
    p1_id = buscar_id_por_nombre(p1_nombre, datos)
    p2_id = buscar_id_por_nombre(p2_nombre, datos)
    owner_id = datos.get("owner_id")
    cita_id = str(ahora_es().timestamp())
    grupo_chat_id = query.message.chat_id if query.message else None

    datos["sala_privada"] = {
        "cita_id": cita_id,
        "tipo": tipo,
        "p1_id": p1_id,
        "p1_nombre": p1_nombre,
        "p2_id": p2_id,
        "p2_nombre": p2_nombre,
        "grupo_chat_id": grupo_chat_id,
        "minutos": minutos,
        "mensajes": [],
    }

    txt_duracion = f"{minutos} minutos" if minutos > 0 else "sin límite (hasta /fincita)"
    registrar_evento_concursante(p1_nombre, f"Entró en {tipo} con {p2_nombre} ({txt_duracion}).", datos)
    registrar_evento_concursante(p2_nombre, f"Entró en {tipo} con {p1_nombre} ({txt_duracion}).", datos)
    guardar_datos(datos)

    if minutos > 0:
        asyncio.create_task(temporizador_cita(context.bot, cita_id, minutos, grupo_chat_id))

    bot_username = (await context.bot.get_me()).username
    enlace_grupo = ""
    if datos.get("grupo_privado_id"):
        try:
            inv = await context.bot.create_chat_invite_link(datos["grupo_privado_id"], member_limit=3)
            enlace_grupo = f"\n🔗 <b>Enlace al grupo privado:</b> {inv.invite_link}"
        except Exception:
            pass

    aviso_grupo = (
        f"🔐 <b>¡{html.escape(tipo)} abierta!</b>\n\n"
        f"Participantes: <b>{html.escape(p1_nombre)}</b> y <b>{html.escape(p2_nombre)}</b>\n"
        f"⏱️ <b>Duración:</b> {txt_duracion}\n"
        f"👀 Supervisado en directo por <b>Sandra</b> y la <b>Propietaria</b>.\n\n"
        f"👉 Escribid por privado a @{bot_username}: todo lo que digáis se os pasará entre vosotros y a la propietaria, "
        f"y quedará guardado en el archivo de La Isla.{enlace_grupo}"
    )

    await query.edit_message_text(
        aviso_grupo,
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("💬 Entrar al privado con Sandra", url=f"https://t.me/{bot_username}")],
            [InlineKeyboardButton("🔚 Finalizar Cita (/fincita)", callback_data="cerrar_sala")],
            [InlineKeyboardButton("🏠 Menú principal", callback_data="menu_principal")],
        ]),
    )

    texto_dm = (
        f"🔐 <b>Sala Privada abierta: {html.escape(tipo)}</b>\n"
        f"Están dentro: <b>{html.escape(p1_nombre)}</b>, <b>{html.escape(p2_nombre)}</b>, <b>Sandra</b> y la <b>Propietaria</b>.\n"
        f"⏱️ <b>Duración:</b> {txt_duracion}\n\n"
        "Escribe aquí tus mensajes y Sandra los transmitirá en la sala guardando todo lo que pase."
    )
    for destino_id in {p1_id, p2_id, owner_id}:
        if destino_id:
            try:
                await context.bot.send_message(chat_id=destino_id, text=texto_dm, parse_mode="HTML")
            except Exception:
                pass


# --- ESCUCHA ACTIVA DE MENSAJES ---
async def escuchar_mensajes(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.effective_message
    user = update.effective_user
    chat = update.effective_chat
    if not mensaje or not mensaje.text:
        return

    es_anon_grupo = bool(chat and chat.type in ("group", "supergroup") and mensaje.sender_chat and mensaje.sender_chat.id == chat.id)
    if not es_anon_grupo and (not user or user.is_bot):
        return

    datos = cargar_datos()
    if user and not user.is_bot:
        registrar_miembro(user, datos)
    await verificar_propietaria_auto(update, context, datos)

    editando = context.user_data.get("editando_texto")
    if editando and await es_autorizada_grupo(context, datos, user, chat=chat, message=mensaje):
        context.user_data["editando_texto"] = None
        if editando == "bienvenida":
            datos["texto_bienvenida"] = mensaje.text
            etiqueta = "Bienvenida"
        elif editando == "despedida":
            datos["texto_despedida"] = mensaje.text
            etiqueta = "Despedida"
        else:
            datos["texto_reglas"] = mensaje.text
            etiqueta = "Reglas"
        guardar_datos(datos)
        await mensaje.reply_html(
            f"✅ <b>{etiqueta}</b> actualizada correctamente.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Menú principal", callback_data="menu_principal")]]),
        )
        return

    if context.user_data.get("esperando_pareja") and await es_autorizada_grupo(context, datos, user, chat=chat, message=mensaje):
        context.user_data["esperando_pareja"] = False
        resultado = procesar_pareja(mensaje.text, datos)
        if not resultado:
            await mensaje.reply_html(
                "No pude separar los dos nombres. Pulsa /crearpareja y escríbelo así: <code>@Ana y @Juan</code>"
            )
            return
        p1, p2 = resultado
        await mensaje.reply_html(
            f"💑 <b>¡Nueva pareja en La Isla!</b>\n"
            f"<b>{html.escape(p1)}</b> y <b>{html.escape(p2)}</b> entran juntos a poner a prueba su amor.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("💑 Ver parejas", callback_data="menu_parejas")]]),
        )
        return

    if context.user_data.get("esperando_tentador") and await es_autorizada_grupo(context, datos, user, chat=chat, message=mensaje):
        context.user_data["esperando_tentador"] = False
        tentador = mensaje.text.strip()
        concursantes = obtener_concursantes(datos)
        context.user_data["tentador_actual"] = tentador
        botones = []
        fila = []
        for idx, nombre in enumerate(concursantes):
            fila.append(InlineKeyboardButton(f"💘 {nombre}", callback_data=f"tent_{idx}"))
            if len(fila) == 2:
                botones.append(fila)
                fila = []
        if fila:
            botones.append(fila)
        await mensaje.reply_html(
            f"🍎 Elige a qué concursante va a tentar <b>{html.escape(tentador)}</b>:",
            reply_markup=InlineKeyboardMarkup(botones),
        )
        return

    # Aviso @admin en el grupo
    if chat.type in ("group", "supergroup") and re.search(r"(?i)(?:^|\s)@admin\b", mensaje.text):
        owner_id = datos.get("owner_id")
        if not owner_id:
            creadora_id, creadora_user = await obtener_id_creadora_grupo(context, chat.id)
            if creadora_id:
                owner_id = creadora_id
                datos["owner_id"] = creadora_id
                if creadora_user:
                    datos["owner_name"] = nombre_usuario(creadora_user)
                guardar_datos(datos)

        if owner_id:
            mencion_owner = f'<a href="tg://user?id={owner_id}">👑 Propietaria ({html.escape(datos.get("owner_name", "Admin"))})</a>'
            menciones_extra = ""
            for adm_id in datos.get("admins", []):
                if adm_id != owner_id:
                    menciones_extra += f' • <a href="tg://user?id={adm_id}">🛡️ Admin</a>'
            quien_pide = user.mention_html() if (user and not user.is_bot) else "Un participante"
            await mensaje.reply_html(
                f"🚨 <b>¡Aviso de ayuda en La Isla!</b>\n"
                f"👤 {quien_pide} necesita atención:\n"
                f"👉 {mencion_owner}{menciones_extra}"
            )
        else:
            await mensaje.reply_text("🚨 Aviso recibido, pero aún no se ha podido identificar a la propietaria del grupo.")

    # Sala privada
    sala = datos.get("sala_privada")
    if chat.type == "private" and user and sala:
        p1_id = sala.get("p1_id")
        p2_id = sala.get("p2_id")
        owner_id = datos.get("owner_id")

        if user.id in {p1_id, p2_id, owner_id}:
            remitente = nombre_usuario(user)
            if user.id == p1_id:
                remitente = sala["p1_nombre"]
            elif user.id == p2_id:
                remitente = sala["p2_nombre"]
            elif user.id == owner_id:
                remitente = "👑 Propietaria"

            linea_registro = f"{remitente}: {mensaje.text[:140]}"
            sala["mensajes"].append(linea_registro)
            registrar_evento_concursante(sala["p1_nombre"], f"[{sala['tipo']}] {linea_registro}", datos)
            registrar_evento_concursante(sala["p2_nombre"], f"[{sala['tipo']}] {linea_registro}", datos)
            guardar_datos(datos)

            reenvio = f"🔐 <b>[{html.escape(sala['tipo'])}] {html.escape(remitente)}:</b>\n{html.escape(mensaje.text)}"
            for destino_id in {p1_id, p2_id, owner_id}:
                if destino_id and destino_id != user.id:
                    try:
                        await context.bot.send_message(chat_id=destino_id, text=reenvio, parse_mode="HTML")
                    except Exception:
                        pass
            return

    # Seguimiento de actividad en el grupo
    if chat.type in ("group", "supergroup") and user and not user.is_bot:
        concursantes = obtener_concursantes(datos)
        tentadores = [t["tentador"] for t in datos["tentaciones"]]
        u_nombre = nombre_usuario(user)
        u_full = user.full_name or u_nombre

        concursante_emisor = None
        for c in concursantes:
            if c.lower() in (u_nombre.lower(), u_full.lower()):
                concursante_emisor = c
                break

        objetivo_reply = ""
        if mensaje.reply_to_message and mensaje.reply_to_message.from_user:
            r_user = mensaje.reply_to_message.from_user
            objetivo_reply = nombre_usuario(r_user)

        if concursante_emisor:
            es_con_tentacion = any(
                t.lower() in objetivo_reply.lower() or t.lower() in mensaje.text.lower()
                for t in tentadores
            )
            if es_con_tentacion:
                registrar_evento_concursante(
                    concursante_emisor,
                    f"Tonteó/habló con tentación ({objetivo_reply or 'en chat'}): \"{mensaje.text[:70]}\"",
                    datos,
                    sumar_msg=True,
                )
            else:
                registrar_evento_concursante(
                    concursante_emisor,
                    f"Dijo en el grupo: \"{mensaje.text[:70]}\"" if len(mensaje.text) > 12 else "",
                    datos,
                    sumar_msg=True,
                )
        else:
            for c in concursantes:
                if c.lower() in objetivo_reply.lower() or c.lower() in mensaje.text.lower():
                    registrar_evento_concursante(
                        c,
                        f"Recibió acercamiento de {u_nombre}: \"{mensaje.text[:70]}\"",
                        datos,
                        sumar_msg=False,
                    )
                    break

        guardar_datos(datos)


# --- GESTIÓN DE BOTONES ---
async def manejar_botones(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user = query.from_user
    data = query.data
    datos = cargar_datos()
    registrar_miembro(user, datos)
    chat_actual = query.message.chat if query.message else None
    await es_propietaria_grupo(context, datos, user, chat=chat_actual)

    # --- BOTONES ABIERTOS A TODOS LOS MIEMBROS (USUARIOS, PROPIETARIA Y ADMINS) ---
    # 1) Ver Ranking
    if data == "menu_ranking":
        await query.answer()
        guardar_datos(datos)
        await query.message.reply_html(
            texto_ranking(datos),
            reply_markup=teclado_ranking(datos, user.id),
        )
        return

    # 2) Decisión en 4ª Hoguera Final
    if data.startswith("hfinal_"):
        await query.answer("¡Decisión registrada!")
        eleccion = data.split("_")[1]
        quien = nombre_usuario(user)
        quien_full = user.full_name or quien

        map_resp = {
            "solo": ("💔 SOLO/A", "💔 Decidió irse solo/a en la Hoguera Final"),
            "pareja": ("💑 CON SU PAREJA", "💍 Decidió irse con su pareja en la Hoguera Final"),
            "nuevo": ("🍎 CON UN NUEVO AMOR", "🍎 Dejó a su pareja por un nuevo amor"),
        }
        etiqueta, nuevo_estado = map_resp[eleccion]

        for p in datos["parejas"]:
            if p["p1"].lower() in (quien.lower(), quien_full.lower()) or p["p2"].lower() in (quien.lower(), quien_full.lower()):
                p["estado"] = nuevo_estado
                registrar_evento_concursante(p["p1"], f"Hoguera Final: {quien} eligió {etiqueta}", datos)
                registrar_evento_concursante(p["p2"], f"Hoguera Final: {quien} eligió {etiqueta}", datos)
                break

        guardar_datos(datos)
        await query.message.reply_html(
            f"👑 <b>DECISIÓN EN LA HOGUERA FINAL</b>\n\n"
            f"<b>{html.escape(quien)}</b> ha respondido a Sandra:\n"
            f"👉 <b>¡Abandono La Isla {etiqueta}!</b> 🔥"
        )
        return

    # 3) Dilema participativo "¿Tu pareja o tu tentación?"
    if data in ("dilema_pareja", "dilema_tentacion"):
        await query.answer("¡Elección registrada!")
        quien = nombre_usuario(user)
        quien_full = user.full_name or quien
        eligio_pareja = data == "dilema_pareja"
        texto_eleccion = "💑 A SU PAREJA" if eligio_pareja else "🍎 A SU TENTACIÓN"

        for p in datos["parejas"]:
            if p["p1"].lower() in (quien.lower(), quien_full.lower()) or p["p2"].lower() in (quien.lower(), quien_full.lower()):
                registrar_evento_concursante(p["p1"], f"Dilema en villa: {quien} eligió {texto_eleccion}.", datos)
                registrar_evento_concursante(p["p2"], f"Dilema en villa: {quien} eligió {texto_eleccion}.", datos)
                break

        guardar_datos(datos)
        await query.message.reply_html(
            f"⚖️ <b>{html.escape(quien)}</b> se ha mojado ante toda la villa:\n"
            f"👉 Elige: <b>{texto_eleccion}</b> 🔥"
        )
        return

    # Verificación estricta de propietaria del grupo
    if data == "claim_owner":
        if not await es_propietaria_grupo(context, datos, user, chat=chat_actual):
            await query.answer("⛔ Solo la propietaria del grupo puede ejercer este rol.", show_alert=True)
            return
        await query.answer("👑 Verificada como propietaria del grupo.")
        data = "menu_config"

    # --- RESTO DE BOTONES: EXCLUSIVOS DE PROPIETARIA DEL GRUPO Y ADMINISTRADORAS ---
    if not await es_autorizada_grupo(context, datos, user, chat=chat_actual):
        await query.answer("⛔ Solo la propietaria del grupo o las administradoras pueden usar este botón.", show_alert=True)
        return

    if data == "menu_principal":
        await query.answer()
        await query.edit_message_text(TEXTO_START, reply_markup=teclado_principal())
        return

    if data == "menu_comandos":
        await query.answer()
        await query.edit_message_text(
            texto_comandos(),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver al menú", callback_data="menu_principal")]]),
        )
        return

    # --- BIENVENIDA, DESPEDIDA Y REGLAS ---
    if data == "menu_bienvenida":
        await query.answer()
        await query.edit_message_text(
            f"👋 <b>Mensaje de Bienvenida actual:</b>\n\n{datos['texto_bienvenida']}\n\n"
            "<i>(Usa <code>{usuario}</code> donde quieras que aparezca la mención del nuevo miembro)</i>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("✏️ Editar Bienvenida", callback_data="edit_bienvenida")],
                [InlineKeyboardButton("🔙 Volver al menú", callback_data="menu_principal")],
            ]),
        )
        return

    if data == "menu_despedida":
        await query.answer()
        await query.edit_message_text(
            f"🚪 <b>Mensaje de Despedida actual:</b>\n\n{datos['texto_despedida']}\n\n"
            "<i>(Usa <code>{usuario}</code> donde quieras que salga el nombre de quien sale)</i>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("✏️ Editar Despedida", callback_data="edit_despedida")],
                [InlineKeyboardButton("🔙 Volver al menú", callback_data="menu_principal")],
            ]),
        )
        return

    if data == "menu_reglas":
        await query.answer()
        await query.edit_message_text(
            f"{datos['texto_reglas']}",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("✏️ Editar Reglas", callback_data="edit_reglas")],
                [InlineKeyboardButton("📢 Publicar Reglas en el chat", callback_data="pub_reglas")],
                [InlineKeyboardButton("🔙 Volver al menú", callback_data="menu_principal")],
            ]),
        )
        return

    if data == "pub_reglas":
        await query.answer("Reglas publicadas.")
        await query.message.reply_html(datos["texto_reglas"])
        return

    if data in ("edit_bienvenida", "edit_despedida", "edit_reglas"):
        await query.answer()
        campo = data.split("_")[1]
        context.user_data["editando_texto"] = campo
        nombres = {"bienvenida": "Bienvenida", "despedida": "Despedida", "reglas": "Reglas"}
        await query.edit_message_text(
            f"✏️ Escribe ahora el nuevo texto para <b>{nombres[campo]}</b>:\n\n"
            "<i>Puedes incluir <code>{usuario}</code> si quieres que Sandra mencione a la persona.</i>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancelar", callback_data=f"menu_{campo}")]]),
        )
        return

    # --- PRUEBAS PRINCIPALES, SECUNDARIAS Y PUNTOS ---
    if data == "menu_pruebas":
        await query.answer()
        await query.edit_message_text(
            "🎯 <b>Pruebas y Juegos de La Isla</b>\n\n"
            f"• <b>Prueba Principal:</b> <code>+{PUNTOS_PRINCIPAL} pts</code> (Auto Lunes, Miércoles y Viernes a las 11:00)\n"
            f"• <b>Pruebas Rápidas y Tentaciones:</b> <code>+{PUNTOS_SECUNDARIA} pts</code>\n\n"
            "Elige qué prueba quieres lanzar:",
            parse_mode="HTML",
            reply_markup=teclado_menu_pruebas(datos),
        )
        return

    if data == "toggle_autopruebas":
        datos["auto_pruebas"] = not datos.get("auto_pruebas", True)
        if query.message and query.message.chat.type in ("group", "supergroup"):
            datos["grupo_principal_id"] = query.message.chat_id
        guardar_datos(datos)
        estado_txt = "activadas (L-X-V 11:00)" if datos["auto_pruebas"] else "pausadas"
        await query.answer(f"Pruebas automáticas {estado_txt}.")
        await query.edit_message_reply_markup(reply_markup=teclado_menu_pruebas(datos))
        return

    if data == "lanzar_principal":
        await query.answer("Lanzando Prueba Principal...")
        if query.message and query.message.chat.type in ("group", "supergroup"):
            datos["grupo_principal_id"] = query.message.chat_id
        datos["auto_pruebas"] = True
        texto, teclado = construir_mensaje_prueba_principal(datos, origen="manual")
        await query.message.reply_html(texto, reply_markup=teclado)
        return

    if data == "fin_principal":
        await query.answer("Prueba Principal finalizada.")
        activa = datos.get("prueba_principal_activa")
        datos["prueba_principal_activa"] = None
        datos["auto_pruebas"] = False
        guardar_datos(datos)
        titulo_fin = html.escape(activa["titulo"]) if activa else "Prueba Principal"
        await query.edit_message_text(
            f"🛑 <b>{titulo_fin} finalizada.</b>\n"
            "⏸️ El envío automático (L-X-V 11:00) queda pausado hasta que pulses /pruebaprincipal.",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Menú principal", callback_data="menu_principal")]]),
        )
        return

    if data.startswith("sec_"):
        await query.answer()
        clave = data.split("_")[1]
        titulo_cat, lista_preguntas = PRUEBAS_SECUNDARIAS.get(clave, PRUEBAS_SECUNDARIAS["preguntas"])
        consigna = random.choice(lista_preguntas)

        filas_botones = []
        if clave == "dilema":
            filas_botones.append([
                InlineKeyboardButton("💑 Elijo a mi Pareja", callback_data="dilema_pareja"),
                InlineKeyboardButton("🍎 Elijo a mi Tentación", callback_data="dilema_tentacion"),
            ])
        filas_botones.append([
            InlineKeyboardButton(f"🏅 Dar +{PUNTOS_SECUNDARIA} pts (Admin)", callback_data=f"darpuntos_{PUNTOS_SECUNDARIA}")
        ])
        filas_botones.append([InlineKeyboardButton("🔄 Otra de este tipo", callback_data=f"sec_{clave}")])

        await query.message.reply_html(
            f"🎲 <b>PRUEBA RÁPIDA: {html.escape(titulo_cat)}</b>\n\n"
            f"{html.escape(consigna)}\n\n"
            f"⭐ <b>Recompensa:</b> <code>+{PUNTOS_SECUNDARIA} puntos</code> para las parejas participantes.",
            reply_markup=InlineKeyboardMarkup(filas_botones),
        )
        return

    if data.startswith("darpuntos_"):
        await query.answer()
        cantidad = int(data.split("_")[1])
        if not datos["parejas"]:
            await query.message.reply_text("Aún no hay parejas creadas con /crearpareja.")
            return

        botones = []
        for idx, p in enumerate(datos["parejas"]):
            botones.append([
                InlineKeyboardButton(
                    f"➕ {cantidad} pts → {p['p1']} y {p['p2']} ({p.get('puntos', 0)} pts)",
                    callback_data=f"pts_{cantidad}_{idx}",
                )
            ])
        botones.append([InlineKeyboardButton("🏆 Ver Ranking", callback_data="menu_ranking")])

        await query.message.reply_html(
            f"🏅 <b>Asignar +{cantidad} puntos</b>\n\nPulsa sobre la pareja (o parejas) que han superado la prueba:",
            reply_markup=InlineKeyboardMarkup(botones),
        )
        return

    if data.startswith("pts_"):
        _, cant_str, idx_str = data.split("_")
        cantidad = int(cant_str)
        idx = int(idx_str)
        if idx >= len(datos["parejas"]):
            await query.answer("Pareja no encontrada.", show_alert=True)
            return

        p = datos["parejas"][idx]
        p["puntos"] = p.get("puntos", 0) + cantidad
        tipo_p = "Prueba Principal" if cantidad >= PUNTOS_PRINCIPAL else "Prueba Rápida"
        registrar_evento_concursante(p["p1"], f"Ganó +{cantidad} pts en {tipo_p} (Total: {p['puntos']} pts).", datos)
        registrar_evento_concursante(p["p2"], f"Ganó +{cantidad} pts en {tipo_p} (Total: {p['puntos']} pts).", datos)
        guardar_datos(datos)

        await query.answer(f"¡+{cantidad} pts sumados!")
        await query.message.reply_html(
            f"🎉 <b>¡Puntos sumados en La Isla!</b>\n\n"
            f"💑 Pareja: <b>{html.escape(p['p1'])} y {html.escape(p['p2'])}</b>\n"
            f"➕ Ganan: <b>+{cantidad} puntos</b> ({tipo_p})\n"
            f"🏆 Total acumulado: <b>{p['puntos']} puntos</b>",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("📊 Ver Ranking completo", callback_data="menu_ranking")]]),
        )
        return

    # --- HOGUERAS ---
    if data == "menu_hoguera":
        await query.answer()
        await query.edit_message_text(
            "🔥 <b>Hogueras de La Isla</b>\n\nSelecciona qué hoguera quieres abrir:",
            parse_mode="HTML",
            reply_markup=teclado_hogueras(),
        )
        return

    if data in ("hog_1", "hog_2"):
        await query.answer()
        titulo = "🔥 <b>1ª Hoguera de chicas</b>" if data == "hog_1" else "🔥 <b>2ª Hoguera de chicos</b>"
        cuerpo = (
            "Bienvenidos a la hoguera. Esta noche descubriréis si vuestras parejas os están respetando... "
            "o si la tentación ya ha cruzado todos los límites. ¿Queréis ver imágenes?"
        )
        await query.edit_message_text(
            f"{titulo}\n\n{cuerpo}",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("📱 Ver imágenes de un concursante", callback_data="menu_imagenes")],
                [InlineKeyboardButton("🔙 Volver a Hogueras", callback_data="menu_hoguera")],
                [InlineKeyboardButton("🏠 Menú principal", callback_data="menu_principal")],
            ]),
        )
        return

    if data == "hog_3":
        await query.answer()
        concursantes = obtener_concursantes(datos)
        if len(concursantes) < 2:
            await query.edit_message_text(
                "⚡ <b>3ª Hoguera de confrontación</b>\n\nNecesitas al menos una pareja creada con /crearpareja.",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver", callback_data="menu_hoguera")]]),
            )
            return

        botones = []
        for idx, nombre in enumerate(concursantes):
            botones.append([InlineKeyboardButton(f"👤 {nombre}", callback_data=f"conf1_{idx}")])
        botones.append([InlineKeyboardButton("🔙 Volver", callback_data="menu_hoguera")])

        await query.edit_message_text(
            "⚡ <b>3ª Hoguera de confrontación</b>\n\nElige a la <b>primera persona</b> que entrará en el privado de confrontación:",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(botones),
        )
        return

    if data.startswith("conf1_"):
        await query.answer()
        idx1 = int(data.split("_")[1])
        concursantes = obtener_concursantes(datos)
        botones = []
        for idx2, nombre in enumerate(concursantes):
            if idx2 != idx1:
                botones.append([InlineKeyboardButton(f"👤 {nombre}", callback_data=f"conf2_{idx1}_{idx2}")])
        botones.append([InlineKeyboardButton("🔙 Volver", callback_data="hog_3")])

        await query.edit_message_text(
            f"⚡ Confrontación para <b>{html.escape(concursantes[idx1])}</b>.\n\nElige ahora a la <b>segunda persona</b>:",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(botones),
        )
        return

    if data.startswith("conf2_"):
        await query.answer()
        _, i1, i2 = data.split("_")
        concursantes = obtener_concursantes(datos)
        p1 = concursantes[int(i1)]
        p2 = concursantes[int(i2)]
        await iniciar_sala_privada(query, context, datos, "⚡ Hoguera de Confrontación", p1, p2, minutos=0)
        return

    if data == "hog_4":
        await query.answer()
        await query.edit_message_text(
            "👑 <b>4ª Hoguera final</b>\n\n"
            "Ha llegado el momento decisivo de La Isla. Esta noche debéis responder a la gran pregunta:\n"
            "<b>¿Cómo queréis abandonar La Isla?</b>\n\n"
            "<i>Pulsa abajo sobre tu decisión final:</i>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("💔 Abandonar La Isla SOLO/A", callback_data="hfinal_solo")],
                [InlineKeyboardButton("💑 Abandonar La Isla CON MI PAREJA", callback_data="hfinal_pareja")],
                [InlineKeyboardButton("🍎 Abandonar La Isla CON UN NUEVO AMOR", callback_data="hfinal_nuevo")],
                [InlineKeyboardButton("🔙 Volver a Hogueras", callback_data="menu_hoguera")],
            ]),
        )
        return

    # --- CITAS ---
    if data == "menu_citas":
        await query.answer()
        sala = datos.get("sala_privada")
        botones = [[InlineKeyboardButton("💘 Iniciar nueva Cita Privada", callback_data="cita_nueva")]]
        texto = "💘 <b>Citas de La Isla</b>\n\nOrganiza una cita privada entre un concursante y una tentación."
        if sala:
            texto += f"\n\n🔐 <b>Sala abierta ahora:</b> {html.escape(sala['tipo'])} ({html.escape(sala['p1_nombre'])} y {html.escape(sala['p2_nombre'])})"
            botones.append([InlineKeyboardButton("🔚 Finalizar Cita actual (/fincita)", callback_data="cerrar_sala")])
        botones.append([InlineKeyboardButton("🔙 Volver al menú", callback_data="menu_principal")])

        await query.edit_message_text(texto, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(botones))
        return

    if data == "cita_nueva":
        await query.answer()
        concursantes = obtener_concursantes(datos)
        if not concursantes or not datos["tentaciones"]:
            await query.edit_message_text(
                "Necesitas tener al menos una pareja (/crearpareja) y una tentación (/creartentacion).",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver", callback_data="menu_citas")]]),
            )
            return

        botones = []
        for idx, nombre in enumerate(concursantes):
            botones.append([InlineKeyboardButton(f"👤 {nombre}", callback_data=f"cita1_{idx}")])
        botones.append([InlineKeyboardButton("🔙 Volver", callback_data="menu_citas")])

        await query.edit_message_text(
            "💘 <b>Nueva Cita Privada</b>\n\nPaso 1: Elige al <b>concursante</b> que tendrá la cita:",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(botones),
        )
        return

    if data.startswith("cita1_"):
        await query.answer()
        idx1 = int(data.split("_")[1])
        concursantes = obtener_concursantes(datos)
        botones = []
        for idx2, t in enumerate(datos["tentaciones"]):
            botones.append([InlineKeyboardButton(f"🍎 {t['tentador']}", callback_data=f"cita2_{idx1}_{idx2}")])
        botones.append([InlineKeyboardButton("🔙 Volver", callback_data="cita_nueva")])

        await query.edit_message_text(
            f"💘 Cita para <b>{html.escape(concursantes[idx1])}</b>.\n\nPaso 2: Elige con qué <b>tentación</b> tendrá la cita:",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(botones),
        )
        return

    if data.startswith("cita2_"):
        await query.answer()
        _, i1, i2 = data.split("_")
        concursantes = obtener_concursantes(datos)
        p1 = concursantes[int(i1)]
        p2 = datos["tentaciones"][int(i2)]["tentador"]
        await query.edit_message_text(
            f"⏱️ <b>Duración de la cita</b> entre <b>{html.escape(p1)}</b> y <b>{html.escape(p2)}</b>:\n\n"
            "Elige cuánto tiempo durará la cita o si quieres cerrarla tú manualmente con <code>/fincita</code>:",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("⏱️ 5 min", callback_data=f"citatime_{i1}_{i2}_5"),
                    InlineKeyboardButton("⏱️ 10 min", callback_data=f"citatime_{i1}_{i2}_10"),
                ],
                [
                    InlineKeyboardButton("⏱️ 15 min", callback_data=f"citatime_{i1}_{i2}_15"),
                    InlineKeyboardButton("⏱️ 30 min", callback_data=f"citatime_{i1}_{i2}_30"),
                ],
                [InlineKeyboardButton("♾️ Sin límite (cerrar con /fincita)", callback_data=f"citatime_{i1}_{i2}_0")],
                [InlineKeyboardButton("🔙 Volver", callback_data=f"cita1_{i1}")],
            ]),
        )
        return

    if data.startswith("citatime_"):
        await query.answer()
        _, i1, i2, mins_str = data.split("_")
        concursantes = obtener_concursantes(datos)
        p1 = concursantes[int(i1)]
        p2 = datos["tentaciones"][int(i2)]["tentador"]
        minutos = int(mins_str)
        await iniciar_sala_privada(query, context, datos, "💘 Cita Privada", p1, p2, minutos=minutos)
        return

    if data == "cerrar_sala":
        sala = datos.get("sala_privada")
        if not sala:
            await query.answer("No hay sala abierta.", show_alert=True)
            return
        await query.answer("Cita finalizada.")
        resumen = await cerrar_sala_activa(context.bot, datos, " (cerrada por la administración)")
        await query.edit_message_text(
            resumen or "✅ Sala cerrada.",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Menú principal", callback_data="menu_principal")]]),
        )
        return

    # --- IMÁGENES ---
    if data == "menu_imagenes":
        await query.answer()
        concursantes = obtener_concursantes(datos)
        if not concursantes:
            await query.edit_message_text(
                "📱 <b>Imágenes para... :</b>\n\nAún no hay concursantes creados. Usa /crearpareja primero.",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver al menú", callback_data="menu_principal")]]),
            )
            return

        await query.edit_message_text(
            "📱 <b>Imágenes para... :</b>\n\nPulsa sobre el concursante para generar sus imágenes con todo lo ocurrido:",
            parse_mode="HTML",
            reply_markup=teclado_imagenes(datos),
        )
        return

    if data.startswith("img_"):
        await query.answer("Generando imágenes de la tablet...")
        idx = int(data.split("_")[1])
        concursantes = obtener_concursantes(datos)
        if idx >= len(concursantes):
            await query.edit_message_text("Ese concursante ya no está en la lista.")
            return

        nombre = concursantes[idx]
        pareja_info = "Sin pareja"
        for p in datos["parejas"]:
            if p["p1"].lower() == nombre.lower():
                pareja_info = f"Con {p['p2']} ({p.get('estado', '💚 Van bien')} - {p.get('puntos', 0)} pts)"
                break
            if p["p2"].lower() == nombre.lower():
                pareja_info = f"Con {p['p1']} ({p.get('estado', '💚 Van bien')} - {p.get('puntos', 0)} pts)"
                break

        tentadores = [t["tentador"] for t in datos["tentaciones"] if t["objetivo"].lower() == nombre.lower()]
        info_act = datos["actividad"].get(nombre.lower(), {"mensajes": 0, "eventos": []})
        eventos = info_act.get("eventos", [])

        resumen_eventos = "\n".join(f"• {html.escape(e)}" for e in eventos[-6:]) if eventos else "• Sin movimientos comprometedores todavía."
        caption = (
            f"📱 <i>Sandra enciende la tablet...</i>\n\n"
            f"<b>¡{html.escape(nombre)}, hay más imágenes para ti!</b> 🔥\n\n"
            f"💑 <b>Pareja:</b> {html.escape(pareja_info)}\n"
            f"🍎 <b>Tentación:</b> {html.escape(', '.join(tentadores)) if tentadores else 'Ninguna aún'}\n\n"
            f"🎬 <b>Lo que ha pasado hasta ahora:</b>\n{resumen_eventos}"
        )

        imagen_png = generar_imagen_tablet(nombre, pareja_info, tentadores, info_act)
        if imagen_png:
            await query.message.reply_photo(
                photo=imagen_png,
                caption=caption,
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("📱 Elegir otro concursante", callback_data="menu_imagenes")],
                    [InlineKeyboardButton("🏠 Menú principal", callback_data="menu_principal")],
                ]),
            )
        else:
            await query.edit_message_text(
                caption,
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("📱 Elegir otro concursante", callback_data="menu_imagenes")],
                    [InlineKeyboardButton("🏠 Menú principal", callback_data="menu_principal")],
                ]),
            )
        return

    # --- PAREJAS Y TENTACIONES ---
    if data == "menu_parejas":
        await query.answer()
        botones = []
        if datos["parejas"]:
            botones.append([InlineKeyboardButton("✏️ Cambiar estado de una pareja", callback_data="cfg_estados")])
            botones.append([InlineKeyboardButton("🏆 Ver Ranking de Puntos", callback_data="menu_ranking")])
        botones.append([InlineKeyboardButton("🔙 Volver al menú", callback_data="menu_principal")])

        await query.edit_message_text(
            texto_parejas(datos),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(botones),
        )
        return

    if data == "menu_tentaciones":
        await query.answer()
        await query.edit_message_text(
            texto_tentaciones(datos),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver al menú", callback_data="menu_principal")]]),
        )
        return

    if data.startswith("tent_"):
        await query.answer()
        idx = int(data.split("_")[1])
        concursantes = obtener_concursantes(datos)
        if idx >= len(concursantes):
            await query.edit_message_text("Ese concursante ya no está disponible.")
            return

        objetivo = concursantes[idx]
        tentador = context.user_data.get("tentador_actual") or nombre_usuario(user)

        encontrado = False
        for t in datos["tentaciones"]:
            if t["tentador"].lower() == tentador.lower():
                t["objetivo"] = objetivo
                encontrado = True
                break
        if not encontrado:
            datos["tentaciones"].append({"tentador": tentador, "objetivo": objetivo})

        registrar_evento_concursante(objetivo, f"🍎 {tentador} declaró que va a por {objetivo}.", datos)
        guardar_datos(datos)

        await query.edit_message_text(
            f"🍎 <b>¡Tentación confirmada!</b>\n\n"
            f"<b>{html.escape(tentador)}</b> va a por <b>{html.escape(objetivo)}</b>. 🔥",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🍎 Ver todas las tentaciones", callback_data="menu_tentaciones")],
                [InlineKeyboardButton("🏠 Menú principal", callback_data="menu_principal")],
            ]),
        )
        return

    # --- CONFIGURACIÓN ---
    if data == "menu_config":
        await query.answer()
        es_prop = await es_propietaria_grupo(context, datos, user, chat=chat_actual)
        botones = [
            [InlineKeyboardButton("💔 Cambiar estado de pareja", callback_data="cfg_estados")],
            [InlineKeyboardButton("🗑️ Borrar pareja o tentación", callback_data="cfg_borrar")],
        ]
        if es_prop:
            botones.append([InlineKeyboardButton("👑 Gestionar Admins del bot", callback_data="cfg_admins")])
        botones.append([InlineKeyboardButton("🔙 Volver al menú", callback_data="menu_principal")])

        await query.edit_message_text(
            f"⚙️ <b>Configuración de Sandra</b>\n\n"
            f"👑 Propietaria del grupo: <b>{html.escape(datos['owner_name'])}</b>\n"
            f"🛡️ Admins autorizadas: <b>{len(datos['admins'])}</b>\n\n"
            "<i>Solo la propietaria del grupo puede añadir o quitar administradoras.</i>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(botones),
        )
        return

    if data == "cfg_admins":
        if not await es_propietaria_grupo(context, datos, user, chat=chat_actual):
            await query.answer("⛔ Solo la propietaria del grupo puede gestionar admins.", show_alert=True)
            return
        await query.answer()
        botones = []

        for adm_id in datos["admins"]:
            info = datos["miembros"].get(str(adm_id), {})
            etiqueta = info.get("user") or str(adm_id)
            botones.append([InlineKeyboardButton(f"❌ Quitar admin: {etiqueta}", callback_data=f"rmadm_{adm_id}")])

        for uid_str, info in list(datos["miembros"].items())[:12]:
            uid_int = info["id"]
            if uid_int != datos["owner_id"] and uid_int not in datos["admins"]:
                botones.append([InlineKeyboardButton(f"➕ Hacer admin: {info['user']}", callback_data=f"addadm_{uid_int}")])

        botones.append([InlineKeyboardButton("🔙 Volver a Configuración", callback_data="menu_config")])

        await query.edit_message_text(
            "👑 <b>Gestionar Admins de Sandra</b>\n\n"
            "Pulsa sobre cualquier miembro de abajo para darle o quitarle permiso de admin (o responde a un mensaje suyo con <code>/addadmin</code>):",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(botones),
        )
        return

    if data.startswith("addadm_"):
        if not await es_propietaria_grupo(context, datos, user, chat=chat_actual):
            await query.answer("⛔ Solo la propietaria del grupo puede añadir admins.", show_alert=True)
            return
        nuevo_id = int(data.split("_")[1])
        if nuevo_id not in datos["admins"]:
            datos["admins"].append(nuevo_id)
            guardar_datos(datos)
        await query.answer("✅ Admin añadida.")
        await query.edit_message_text(
            "✅ Permiso de admin concedido.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver a Admins", callback_data="cfg_admins")]]),
        )
        return

    if data.startswith("rmadm_"):
        if not await es_propietaria_grupo(context, datos, user, chat=chat_actual):
            await query.answer("⛔ Solo la propietaria del grupo puede quitar admins.", show_alert=True)
            return
        adm_id = int(data.split("_")[1])
        if adm_id in datos["admins"]:
            datos["admins"].remove(adm_id)
            guardar_datos(datos)
        await query.answer("Admin eliminada.")
        await query.edit_message_text(
            "✅ Admin eliminada correctamente.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver a Admins", callback_data="cfg_admins")]]),
        )
        return

    if data == "cfg_estados":
        await query.answer()
        if not datos["parejas"]:
            await query.edit_message_text(
                "No hay parejas creadas todavía.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver", callback_data="menu_config")]]),
            )
            return

        botones = []
        for idx, p in enumerate(datos["parejas"]):
            botones.append([
                InlineKeyboardButton(f"{p['p1']} y {p['p2']} ({p.get('estado', '💚 Van bien')})", callback_data=f"estsel_{idx}")
            ])
        botones.append([InlineKeyboardButton("🔙 Volver a Configuración", callback_data="menu_config")])

        await query.edit_message_text(
            "💔 <b>Cambiar estado de pareja</b>\n\nElige la pareja que quieres actualizar:",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(botones),
        )
        return

    if data.startswith("estsel_"):
        await query.answer()
        idx = int(data.split("_")[1])
        p = datos["parejas"][idx]
        await query.edit_message_text(
            f"Elige el nuevo estado para <b>{html.escape(p['p1'])} y {html.escape(p['p2'])}</b>:",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("💚 Van bien", callback_data=f"estset_{idx}_0")],
                [InlineKeyboardButton("💛 Hay dudas", callback_data=f"estset_{idx}_1")],
                [InlineKeyboardButton("❤️‍🔥 En crisis", callback_data=f"estset_{idx}_2")],
                [InlineKeyboardButton("💔 Rotos", callback_data=f"estset_{idx}_3")],
                [InlineKeyboardButton("🔙 Volver", callback_data="cfg_estados")],
            ]),
        )
        return

    if data.startswith("estset_"):
        _, idx_str, cod = data.split("_")
        idx = int(idx_str)
        estados_mapa = {
            "0": "💚 Van bien",
            "1": "💛 Hay dudas",
            "2": "❤️‍🔥 En crisis",
            "3": "💔 Rotos",
        }
        nuevo = estados_mapa[cod]
        p = datos["parejas"][idx]
        p["estado"] = nuevo
        registrar_evento_concursante(p["p1"], f"Estado de pareja actualizado a: {nuevo}", datos)
        registrar_evento_concursante(p["p2"], f"Estado de pareja actualizado a: {nuevo}", datos)
        guardar_datos(datos)
        await query.answer("Estado actualizado.")
        await query.edit_message_text(
            texto_parejas(datos),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver al menú", callback_data="menu_principal")]]),
        )
        return

    if data == "cfg_borrar":
        await query.answer()
        botones = []
        for idx, p in enumerate(datos["parejas"]):
            botones.append([InlineKeyboardButton(f"🗑️ Pareja: {p['p1']} y {p['p2']}", callback_data=f"delp_{idx}")])
        for idx, t in enumerate(datos["tentaciones"]):
            botones.append([InlineKeyboardButton(f"🗑️ Tentación: {t['tentador']} -> {t['objetivo']}", callback_data=f"delt_{idx}")])
        botones.append([InlineKeyboardButton("🔙 Volver a Configuración", callback_data="menu_config")])

        await query.edit_message_text(
            "🗑️ <b>Borrar pareja o tentación</b>\n\nPulsa sobre lo que quieras eliminar:",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(botones),
        )
        return

    if data.startswith("delp_"):
        idx = int(data.split("_")[1])
        if idx < len(datos["parejas"]):
            datos["parejas"].pop(idx)
            guardar_datos(datos)
        await query.answer("Pareja eliminada.")
        await query.edit_message_text(
            "✅ Pareja eliminada.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver a Configuración", callback_data="menu_config")]]),
        )
        return

    if data.startswith("delt_"):
        idx = int(data.split("_")[1])
        if idx < len(datos["tentaciones"]):
            datos["tentaciones"].pop(idx)
            guardar_datos(datos)
        await query.answer("Tentación eliminada.")
        await query.edit_message_text(
            "✅ Tentación eliminada.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver a Configuración", callback_data="menu_config")]]),
        )
        return


def main():
    app = ApplicationBuilder().token(TOKEN).post_init(post_init_app).build()

    app.add_handler(CommandHandler("rules", cmd_reglas))
    app.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, bienvenida))
    app.add_handler(MessageHandler(filters.StatusUpdate.LEFT_CHAT_MEMBER, despedida))
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("ranking", cmd_ranking))
    app.add_handler(CommandHandler("ranquing", cmd_ranking))
    app.add_handler(CommandHandler("comandos", cmd_comandos))
    app.add_handler(CommandHandler("reglas", cmd_reglas))
    app.add_handler(CommandHandler("hoguera", cmd_hoguera))
    app.add_handler(CommandHandler("imagenes", cmd_imagenes))
    app.add_handler(CommandHandler("pareja", cmd_pareja))
    app.add_handler(CommandHandler("parejas", cmd_pareja))
    app.add_handler(CommandHandler("tentacion", cmd_tentacion))
    app.add_handler(CommandHandler("tentaciones", cmd_tentacion))
    app.add_handler(CommandHandler("pruebas", cmd_pruebas))
    app.add_handler(CommandHandler("pruebaprincipal", cmd_pruebaprincipal))
    app.add_handler(CommandHandler("finpruebaprincipal", cmd_finpruebaprincipal))
    app.add_handler(CommandHandler("cita", cmd_cita))
    app.add_handler(CommandHandler("fincita", cmd_fincita))
    app.add_handler(CommandHandler("salaprivada", cmd_salaprivada))
    app.add_handler(CommandHandler("crearpareja", cmd_crearpareja))
    app.add_handler(CommandHandler("creartentacion", cmd_creartentacion))
    app.add_handler(CommandHandler("addadmin", cmd_addadmin))
    app.add_handler(CallbackQueryHandler(manejar_botones))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, escuchar_mensajes))

    app.run_polling()


if __name__ == "__main__":
    main()
