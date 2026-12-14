import os
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

TOKEN = os.environ.get("TOKEN")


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


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.effective_message
    if not mensaje:
        return
    await mensaje.reply_text(
        "Bienvenidos a La Isla. Soy Sandra.\n"
        "Usa /comandos para ver lo que puedes hacer aquí."
    )


async def cmd_comandos(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.effective_message
    if not mensaje:
        return
    await mensaje.reply_text(
        "Comandos de La Isla:\n"
        "• /hoguera - Ir a la hoguera\n"
        "• /imagenes - Ver si hay imágenes para ti\n"
        "• /pareja - Estado de tu pareja\n"
        "• /tentacion - Caer o resistir la tentación\n"
        "• /pruebas - Pruebas de la villa"
    )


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


async def cmd_hoguera(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.effective_message
    if not mensaje:
        return
    await mensaje.reply_text("🔥 La hoguera se está encendiendo... (función en preparación).")


async def cmd_imagenes(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.effective_message
    if not mensaje:
        return
    await mensaje.reply_text("tablet en mano... Hay más imágenes para ti (función en preparación).")


async def cmd_pareja(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.effective_message
    if not mensaje:
        return
    await mensaje.reply_text("💑 Aquí se gestionará tu pareja en La Isla (función en preparación).")


async def cmd_tentacion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.effective_message
    if not mensaje:
        return
    await mensaje.reply_text("🍎 La tentación acecha en la villa... (función en preparación).")


async def cmd_pruebas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.effective_message
    if not mensaje:
        return
    await mensaje.reply_text("🎯 Aquí saldrán las pruebas de La Isla (función en preparación).")


def main():
    app = ApplicationBuilder().token(TOKEN).build()

    app.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, bienvenida))
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("comandos", cmd_comandos))
    app.add_handler(CommandHandler("hoguera", cmd_hoguera))
    app.add_handler(CommandHandler("imagenes", cmd_imagenes))
    app.add_handler(CommandHandler("pareja", cmd_pareja))
    app.add_handler(CommandHandler("tentacion", cmd_tentacion))
    app.add_handler(CommandHandler("pruebas", cmd_pruebas))

    app.run_polling()


if __name__ == "__main__":
    main()
