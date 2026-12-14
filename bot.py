import html
import json
import os
import re
import threading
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

TOKEN = os.environ.get("TOKEN")
ARCHIVO_DATOS = "datos_isla.json"


class _Ping(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")

    def log_message(self, *args):
        pass


threading.Thread(
    target=lambda: HTTPServer(("0.0.0.0", int(os.environ.get("PORT", 10000))), _Ping).serve_forever(),
    daemon=True,
).start()


# --- GESTIÓN DE DATOS ---
def cargar_datos():
    if os.path.exists(ARCHIVO_DATOS):
        try:
            with open(ARCHIVO_DATOS, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {
        "owner_id": None,
        "owner_name": "",
        "admins": [],
        "parejas": [],
        "tentaciones": [],
    }


def guardar_datos(datos):
    with open(ARCHIVO_DATOS, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)


def obtener_concursantes(datos):
    lista = []
    for p in datos["parejas"]:
        for persona in (p["p1"], p["p2"]):
            if persona not in lista:
                lista.append(persona)
    return lista


def es_propietaria(user_id, datos):
    return datos.get("owner_id") == user_id


def es_autorizada(user_id, datos):
    return user_id == datos.get("owner_id") or user_id in datos.get("admins", [])


def nombre_usuario(user):
    if user.username:
        return f"@{user.username}"
    return user.full_name or "Usuario"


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
    ])


TEXTO_START = (
    "Bienvenidos a La Isla. Soy Sandra.\n"
    "Pulsa sobre el botón que desees para ver lo que puedes hacer aquí."
)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.effective_message
    if not mensaje:
        return
    await mensaje.reply_text(TEXTO_START, reply_markup=teclado_principal())


# --- BIENVENIDA AUTOMÁTICA ---
async def bienvenida(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.effective_message
    if not mensaje or not mensaje.new_chat_members:
        return

    for miembro in mensaje.new_chat_members:
        if miembro.is_bot:
            continue
        await mensaje.reply_html(
            f"Bienvenido/a a <b>La Isla</b>, {miembro.mention_html()}.\n"
            "Aquí vienes a poner a prueba tu relación... "
            "Prepárate, porque pronto habrá imágenes para ti."
        )


# --- TEXTOS Y VISTAS DE SECCIONES ---
def texto_comandos():
    return (
        "📜 <b>Comandos de La Isla:</b>\n\n"
        "• /start - Abrir menú principal de Sandra\n"
        "• /crearpareja - Crear una pareja (ej: <code>/crearpareja Ana y Juan</code>)\n"
        "• /creartentacion - Elegir a qué concursante quieres tentar\n"
        "• /hoguera - Elegir tipo de hoguera\n"
        "• /imagenes - Pedir imágenes para un concursante\n"
        "• /pareja - Ver estado de las parejas y sus tentaciones\n"
        "• /tentacion - Ver tentadores y a por quién van\n"
        "• /pruebas - Pruebas de la villa\n"
        "• /addadmin - (Solo propietaria) Dar permiso de admin en el bot"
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

        tent_p1 = [t["tentador"] for t in datos["tentaciones"] if t["objetivo"].lower() == p1.lower()]
        tent_p2 = [t["tentador"] for t in datos["tentaciones"] if t["objetivo"].lower() == p2.lower()]

        txt_t1 = ", ".join(html.escape(x) for x in tent_p1) if tent_p1 else "Ninguna aún"
        txt_t2 = ", ".join(html.escape(x) for x in tent_p2) if tent_p2 else "Ninguna aún"

        lineas.append(
            f"<b>{i}. {html.escape(p1)} y {html.escape(p2)}</b>\n"
            f"   • Estado: {estado}\n"
            f"   • Tentación de {html.escape(p1)}: {txt_t1}\n"
            f"   • Tentación de {html.escape(p2)}: {txt_t2}\n"
        )
    return "\n".join(lineas)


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
        [InlineKeyboardButton("3ª Hoguera de confrontación", callback_data="hog_3")],
        [InlineKeyboardButton("4ª Hoguera final", callback_data="hog_4")],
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


# --- COMANDOS DIRECTOS ---
async def cmd_comandos(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_html(
        texto_comandos(),
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver al menú", callback_data="menu_principal")]]),
    )


async def cmd_hoguera(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_html(
        "🔥 <b>Hogueras de La Isla</b>\n\nSelecciona qué hoguera quieres abrir:",
        reply_markup=teclado_hogueras(),
    )


async def cmd_imagenes(update: Update, context: ContextTypes.DEFAULT_TYPE):
    datos = cargar_datos()
    user = update.effective_user
    if not es_autorizada(user.id, datos):
        await update.effective_message.reply_text("⛔ Solo la propietaria o las admins autorizadas pueden elegir imágenes.")
        return

    concursantes = obtener_concursantes(datos)
    if not concursantes:
        await update.effective_message.reply_text("Aún no hay concursantes. Crea primero una pareja con /crearpareja.")
        return

    await update.effective_message.reply_html(
        "📱 <b>Imágenes para... :</b>\n\nPulsa sobre el concursante que tiene imágenes:",
        reply_markup=teclado_imagenes(datos),
    )


async def cmd_pareja(update: Update, context: ContextTypes.DEFAULT_TYPE):
    datos = cargar_datos()
    await update.effective_message.reply_html(
        texto_parejas(datos),
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver al menú", callback_data="menu_principal")]]),
    )


async def cmd_tentacion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    datos = cargar_datos()
    await update.effective_message.reply_html(
        texto_tentaciones(datos),
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver al menú", callback_data="menu_principal")]]),
    )


async def cmd_pruebas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text("🎯 Aquí saldrán las pruebas de La Isla (función en preparación).")


# --- CREAR PAREJA ---
def procesar_pareja(texto, datos):
    partes = re.split(r"\s+y\s+|\s*[-,/]\s*", texto.strip(), maxsplit=1, flags=re.IGNORECASE)
    if len(partes) != 2 or not partes[0].strip() or not partes[1].strip():
        return None
    p1 = partes[0].strip()
    p2 = partes[1].strip()
    datos["parejas"].append({"p1": p1, "p2": p2, "estado": "💚 Van bien"})
    guardar_datos(datos)
    return p1, p2


async def cmd_crearpareja(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.effective_message
    datos = cargar_datos()
    argumento = " ".join(context.args).strip()

    if argumento:
        resultado = procesar_pareja(argumento, datos)
        if not resultado:
            await mensaje.reply_html(
                "Formato no válido. Escríbelo así:\n<code>/crearpareja Ana y Juan</code>"
            )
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
            "💑 Escribe ahora los nombres o @usuarios de la pareja separados por <b>y</b>:\n"
            "<i>Ejemplo: Ana y Juan</i>"
        )


async def recibir_texto_pareja(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get("esperando_pareja"):
        return
    mensaje = update.effective_message
    if not mensaje or not mensaje.text:
        return

    context.user_data["esperando_pareja"] = False
    datos = cargar_datos()
    resultado = procesar_pareja(mensaje.text, datos)
    if not resultado:
        await mensaje.reply_html(
            "No pude separar los dos nombres. Vuelve a pulsar /crearpareja y escríbelo así: <code>Ana y Juan</code>"
        )
        return

    p1, p2 = resultado
    await mensaje.reply_html(
        f"💑 <b>¡Nueva pareja en La Isla!</b>\n"
        f"<b>{html.escape(p1)}</b> y <b>{html.escape(p2)}</b> entran juntos a poner a prueba su amor.",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("💑 Ver parejas", callback_data="menu_parejas")]]),
    )


# --- CREAR TENTACIÓN ---
async def cmd_creartentacion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.effective_message
    user = update.effective_user
    datos = cargar_datos()
    concursantes = obtener_concursantes(datos)

    if not concursantes:
        await mensaje.reply_text("Primero tiene que haber alguna pareja creada con /crearpareja.")
        return

    tentador = " ".join(context.args).strip() or nombre_usuario(user)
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
        f"🍎 <b>{html.escape(tentador)}</b>, elige el concursante a por quien vas:",
        reply_markup=InlineKeyboardMarkup(botones),
    )


# --- AÑADIR ADMIN DESDE PROPIETARIA ---
async def cmd_addadmin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.effective_message
    user = update.effective_user
    datos = cargar_datos()

    if not es_propietaria(user.id, datos):
        await mensaje.reply_text("⛔ Solo la propietaria del bot puede añadir administradoras.")
        return

    nuevo_id = None
    nuevo_nombre = ""

    if mensaje.reply_to_message and mensaje.reply_to_message.from_user:
        objetivo = mensaje.reply_to_message.from_user
        nuevo_id = objetivo.id
        nuevo_nombre = nombre_usuario(objetivo)
    elif context.args and context.args[0].isdigit():
        nuevo_id = int(context.args[0])
        nuevo_nombre = str(nuevo_id)

    if not nuevo_id:
        await mensaje.reply_html(
            "Para dar permiso de admin en Sandra, <b>responde a un mensaje</b> de esa persona con <code>/addadmin</code> "
            "(o escribe <code>/addadmin ID_DEL_USUARIO</code>)."
        )
        return

    if nuevo_id not in datos["admins"]:
        datos["admins"].append(nuevo_id)
        guardar_datos(datos)

    await mensaje.reply_html(f"✅ <b>{html.escape(nuevo_nombre)}</b> ahora puede configurar Sandra.")


# --- GESTIÓN DE TODOS LOS BOTONES ---
async def manejar_botones(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user = query.from_user
    data = query.data
    datos = cargar_datos()

    # Volver al inicio
    if data == "menu_principal":
        await query.answer()
        await query.edit_message_text(TEXTO_START, reply_markup=teclado_principal())
        return

    # Comandos
    if data == "menu_comandos":
        await query.answer()
        await query.edit_message_text(
            texto_comandos(),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver al menú", callback_data="menu_principal")]]),
        )
        return

    # Hoguera y sub-botones
    if data == "menu_hoguera":
        await query.answer()
        await query.edit_message_text(
            "🔥 <b>Hogueras de La Isla</b>\n\nSelecciona qué hoguera quieres abrir:",
            parse_mode="HTML",
            reply_markup=teclado_hogueras(),
        )
        return

    if data.startswith("hog_"):
        await query.answer()
        textos_hoguera = {
            "hog_1": (
                "🔥 <b>1ª Hoguera de chicas</b>\n\n"
                "Chicas, bienvenidas a vuestra primera hoguera. Esta noche descubriréis si vuestras parejas "
                "os están respetando... o si la tentación ya ha entrado en la villa. ¿Preparadas?"
            ),
            "hog_2": (
                "🔥 <b>2ª Hoguera de chicos</b>\n\n"
                "Chicos, bienvenidos a vuestra hoguera. Ha llegado el momento de enfrentaros a lo que ocurre "
                "en la otra villa. ¿Queréis ver imágenes?"
            ),
            "hog_3": (
                "⚡ <b>3ª Hoguera de confrontación</b>\n\n"
                "Esta noche no hay tablet. Esta noche os vais a mirar a los ojos y a daros todas las "
                "explicaciones que tenéis pendientes..."
            ),
            "hog_4": (
                "👑 <b>4ª Hoguera final</b>\n\n"
                "Ha llegado el momento decisivo de La Isla. Esta noche debéis responder a la gran pregunta: "
                "¿cómo queréis abandonar La Isla? ¿Solos, con vuestra pareja o con un nuevo amor?"
            ),
        }
        await query.edit_message_text(
            textos_hoguera.get(data, "🔥 Hoguera iniciada."),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔙 Volver a Hogueras", callback_data="menu_hoguera")],
                [InlineKeyboardButton("🏠 Menú principal", callback_data="menu_principal")],
            ]),
        )
        return

    # Imágenes (solo propietaria / admins)
    if data == "menu_imagenes":
        if not es_autorizada(user.id, datos):
            await query.answer("⛔ Solo la propietaria o admins autorizadas pueden entrar en Imágenes.", show_alert=True)
            return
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
            "📱 <b>Imágenes para... :</b>\n\nPulsa sobre el concursante que tiene imágenes:",
            parse_mode="HTML",
            reply_markup=teclado_imagenes(datos),
        )
        return

    if data.startswith("img_"):
        if not es_autorizada(user.id, datos):
            await query.answer("⛔ Solo la propietaria puede elegir para quién hay imágenes.", show_alert=True)
            return
        await query.answer()
        idx = int(data.split("_")[1])
        concursantes = obtener_concursantes(datos)
        if idx >= len(concursantes):
            await query.edit_message_text("Ese concursante ya no está en la lista.")
            return

        elegido = html.escape(concursantes[idx])
        await query.edit_message_text(
            f"📱 <i>Sandra enciende la tablet...</i>\n\n"
            f"<b>¡{elegido}, hay más imágenes para ti!</b> 🔥",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("📱 Elegir otro concursante", callback_data="menu_imagenes")],
                [InlineKeyboardButton("🏠 Menú principal", callback_data="menu_principal")],
            ]),
        )
        return

    # Parejas
    if data == "menu_parejas":
        await query.answer()
        botones = []
        if es_autorizada(user.id, datos) and datos["parejas"]:
            botones.append([InlineKeyboardButton("✏️ Cambiar estado de una pareja", callback_data="cfg_estados")])
        botones.append([InlineKeyboardButton("🔙 Volver al menú", callback_data="menu_principal")])

        await query.edit_message_text(
            texto_parejas(datos),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(botones),
        )
        return

    # Tentaciones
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

        # Actualizar si ese tentador ya existía o añadirlo nuevo
        encontrado = False
        for t in datos["tentaciones"]:
            if t["tentador"].lower() == tentador.lower():
                t["objetivo"] = objetivo
                encontrado = True
                break
        if not encontrado:
            datos["tentaciones"].append({"tentador": tentador, "objetivo": objetivo})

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

    # --- CONFIGURACIÓN (SOLO PROPIETARIA O ADMINS AUTORIZADAS) ---
    if data == "claim_owner":
        if datos["owner_id"] is not None:
            await query.answer("Ya hay una propietaria registrada.", show_alert=True)
            return
        datos["owner_id"] = user.id
        datos["owner_name"] = nombre_usuario(user)
        guardar_datos(datos)
        await query.answer("👑 ¡Registrada como propietaria!")
        data = "menu_config"

    if data == "menu_config":
        if datos["owner_id"] is None:
            await query.answer()
            await query.edit_message_text(
                "⚙️ <b>Configuración de Sandra</b>\n\n"
                "Todavía no hay una propietaria registrada para controlar el bot.\n"
                "Si eres la dueña del grupo, pulsa el botón de abajo para activarlo:",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("👑 Registrarme como Propietaria", callback_data="claim_owner")],
                    [InlineKeyboardButton("🔙 Volver al menú", callback_data="menu_principal")],
                ]),
            )
            return

        if not es_autorizada(user.id, datos):
            await query.answer("⛔ Solo la propietaria o admins autorizadas pueden entrar en Configuración.", show_alert=True)
            return

        await query.answer()
        botones = [
            [InlineKeyboardButton("💔 Cambiar estado de pareja", callback_data="cfg_estados")],
            [InlineKeyboardButton("🗑️ Borrar pareja o tentación", callback_data="cfg_borrar")],
        ]
        if es_propietaria(user.id, datos):
            botones.append([InlineKeyboardButton("👑 Gestionar Admins del bot", callback_data="cfg_admins")])
        botones.append([InlineKeyboardButton("🔙 Volver al menú", callback_data="menu_principal")])

        await query.edit_message_text(
            f"⚙️ <b>Configuración de Sandra</b>\n\n"
            f"👑 Propietaria: <b>{html.escape(datos['owner_name'])}</b>\n"
            f"🛡️ Admins autorizadas: <b>{len(datos['admins'])}</b>\n\n"
            "Elige qué quieres configurar:",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(botones),
        )
        return

    if data == "cfg_admins":
        if not es_propietaria(user.id, datos):
            await query.answer("⛔ Solo la propietaria puede gestionar admins.", show_alert=True)
            return
        await query.answer()
        botones = []
        for adm_id in datos["admins"]:
            botones.append([InlineKeyboardButton(f"❌ Quitar admin {adm_id}", callback_data=f"rmadm_{adm_id}")])
        botones.append([InlineKeyboardButton("🔙 Volver a Configuración", callback_data="menu_config")])

        await query.edit_message_text(
            "👑 <b>Admins autorizadas de Sandra</b>\n\n"
            "Para añadir una admin nueva, ve al chat y <b>responde a un mensaje suyo</b> escribiendo:\n"
            "<code>/addadmin</code>\n\n"
            "Si quieres quitar alguna de las actuales, púlsala abajo:",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(botones),
        )
        return

    if data.startswith("rmadm_"):
        if not es_propietaria(user.id, datos):
            await query.answer("⛔ Solo la propietaria puede quitar admins.", show_alert=True)
            return
        adm_id = int(data.split("_")[1])
        if adm_id in datos["admins"]:
            datos["admins"].remove(adm_id)
            guardar_datos(datos)
        await query.answer("Admin eliminada.")
        await query.edit_message_text(
            "✅ Admin eliminada correctamente.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver a Configuración", callback_data="menu_config")]]),
        )
        return

    if data == "cfg_estados":
        if not es_autorizada(user.id, datos):
            await query.answer("⛔ Sin permiso.", show_alert=True)
            return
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
        if not es_autorizada(user.id, datos):
            await query.answer("⛔ Sin permiso.", show_alert=True)
            return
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
        if not es_autorizada(user.id, datos):
            await query.answer("⛔ Sin permiso.", show_alert=True)
            return
        _, idx_str, cod = data.split("_")
        idx = int(idx_str)
        estados_mapa = {
            "0": "💚 Van bien",
            "1": "💛 Hay dudas",
            "2": "❤️‍🔥 En crisis",
            "3": "💔 Rotos",
        }
        datos["parejas"][idx]["estado"] = estados_mapa[cod]
        guardar_datos(datos)
        await query.answer("Estado actualizado.")
        await query.edit_message_text(
            texto_parejas(datos),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver al menú", callback_data="menu_principal")]]),
        )
        return

    if data == "cfg_borrar":
        if not es_autorizada(user.id, datos):
            await query.answer("⛔ Sin permiso.", show_alert=True)
            return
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
        if not es_autorizada(user.id, datos):
            await query.answer("⛔ Sin permiso.", show_alert=True)
            return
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
        if not es_autorizada(user.id, datos):
            await query.answer("⛔ Sin permiso.", show_alert=True)
            return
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
    app = ApplicationBuilder().token(TOKEN).build()

    app.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, bienvenida))
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("comandos", cmd_comandos))
    app.add_handler(CommandHandler("hoguera", cmd_hoguera))
    app.add_handler(CommandHandler("imagenes", cmd_imagenes))
    app.add_handler(CommandHandler("pareja", cmd_pareja))
    app.add_handler(CommandHandler("parejas", cmd_pareja))
    app.add_handler(CommandHandler("tentacion", cmd_tentacion))
    app.add_handler(CommandHandler("tentaciones", cmd_tentacion))
    app.add_handler(CommandHandler("pruebas", cmd_pruebas))
    app.add_handler(CommandHandler("crearpareja", cmd_crearpareja))
    app.add_handler(CommandHandler("creartentacion", cmd_creartentacion))
    app.add_handler(CommandHandler("addadmin", cmd_addadmin))
    app.add_handler(CallbackQueryHandler(manejar_botones))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, recibir_texto_pareja))

    app.run_polling()


if __name__ == "__main__":
    main()
