import os
import sqlite3
import logging
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, MessageHandler,
    ContextTypes, filters
)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "8991047966"))
DB_PATH = os.getenv("DB_PATH", "dichvu_tudong.sqlite3")

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
log = logging.getLogger(__name__)

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS users(
            user_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT,
            created_at TEXT, balance INTEGER DEFAULT 0)""")
        c.execute("""CREATE TABLE IF NOT EXISTS orders(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
            description TEXT, status TEXT DEFAULT 'Mới',
            created_at TEXT)""")

def register_user(user):
    with db() as c:
        c.execute("""INSERT OR IGNORE INTO users
            (user_id, username, first_name, created_at)
            VALUES (?, ?, ?, ?)""",
            (user.id, user.username or "", user.first_name or "",
             datetime.now().isoformat(timespec="seconds")))
        c.execute("""UPDATE users SET username=?, first_name=? WHERE user_id=?""",
            (user.username or "", user.first_name or "", user.id))

def main_reply_keyboard(is_admin=False):
    rows = [
        [KeyboardButton("🛒 Dịch Vụ"), KeyboardButton("💳 Nạp tiền")],
        [KeyboardButton("👤 Cá nhân"), KeyboardButton("👥 Giới thiệu")],
        [KeyboardButton("⚙️ Dịch Vụ Khác"), KeyboardButton("🎧 CSKH")],
        [KeyboardButton("🕒 Lịch sử")],
    ]
    if is_admin:
        rows.append([KeyboardButton("👑 Admin")])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


def service_reply_keyboard():
    rows = [
        [KeyboardButton("📝 Đăng ký (REG)"), KeyboardButton("🎁 Xin Khuyến Mãi")],
        [KeyboardButton("🧧 Nhận lì xì")],
        [KeyboardButton("🔐 Đăng Nhập"), KeyboardButton("🌀 Kiểm Tra KM")],
        [KeyboardButton("📩 Thêm Email"), KeyboardButton("🏦 Danh Sách Bank")],
        [KeyboardButton("💬 Thuê OTP"), KeyboardButton("🌐 Mua Proxy")],
        [KeyboardButton("🌐 Kiểm Tra Proxy"), KeyboardButton("🔎 Tra cứu STK")],
        [KeyboardButton("💶 Chuyển Tiền"), KeyboardButton("🔗 Giới Thiệu")],
        [KeyboardButton("🏠 Menu chính")],
    ]
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


def back_keyboard():
    return InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Menu chính", callback_data="home")]])


# Danh mục hiển thị theo đúng lưới 3 cột trong ảnh.
# Chọn mục chỉ tạo phiếu tư vấn cho Admin; bot không tự đăng ký tài khoản,
# đăng nhập, nhận khuyến mãi, thuê OTP hoặc thực hiện giao dịch bên thứ ba.
CATALOG_SITES = [
    "KE789", "AK168", "KS168", "JIN88", "QQ88", "V79",
    "E39", "ON68", "RR88", "XX88", "MM88", "G099",
    "NOHU", "MMOO", "789P", "TT88", "S8", "HI88",
    "SHBET", "F8BET", "789BET", "NEW88", "MB66", "8KBET",
    "U888", "ABC88", "88CLB", "J88", "SV66", "KK8" ,"C168",
    "Cm88","Sc88","XX8","AD88","S8","LLwin","F168","Fly88",
]


def catalog_keyboard(selected):
    rows, row = [], []
    for site in CATALOG_SITES:
        mark = "✅ " if site in selected else "🟩 "
        row.append(InlineKeyboardButton(mark + site, callback_data="site:" + site))
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton("✅ Xác nhận", callback_data="catalog_confirm")])
    rows.append([InlineKeyboardButton("⬅️ Quay lại", callback_data="services"),
                 InlineKeyboardButton("🏠 Menu chính", callback_data="home")])
    return InlineKeyboardMarkup(rows)


async def show_catalog(q, context):
    selected = context.user_data.setdefault("catalog_selected", [])
    selected_text = ", ".join(selected) if selected else "Chưa chọn site nào"
    service = context.user_data.get("catalog_service", "Đăng ký / Khuyến mãi")
    await q.edit_message_text(
        f"⭐ Dịch vụ: {service}\n⭐ Đã chọn: {selected_text}\n\n"
        "✨ Bấm chọn site muốn được hỗ trợ, sau đó nhấn ✅ Xác nhận:",
        reply_markup=catalog_keyboard(selected)
    )


async def show_services(message):
    await message.reply_text(
        "🛒 *HỆ THỐNG DỊCH VỤ TỰ ĐỘNG*\n\n"
        "✨ Vui lòng chọn dịch vụ bạn muốn thao tác bên dưới:",
        reply_markup=service_reply_keyboard(), parse_mode="Markdown"
    )


async def notify_admin(context, order_id, user, description):
    try:
        await context.bot.send_message(
            ADMIN_ID,
            f"📥 YÊU CẦU MỚI #{order_id}\n"
            f"UID: {user.id} (@{user.username or 'không có'})\n"
            f"Nội dung: {description}"
        )
    except Exception:
        log.exception("Không gửi được thông báo cho Admin")


async def create_order(user, context, description):
    with db() as c:
        cur = c.execute(
            "INSERT INTO orders(user_id, description, created_at) VALUES(?,?,?)",
            (user.id, description[:2000], datetime.now().isoformat(timespec="seconds"))
        )
        order_id = cur.lastrowid
    await notify_admin(context, order_id, user, description)
    return order_id


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    register_user(user)
    text = (
        "🎊 *HỆ THỐNG DỊCH VỤ TỰ ĐỘNG*\n\n"
        f"🔥 Xin chào, {user.first_name or 'bạn'}!\n"
        "👥 Chúc bạn một ngày may mắn!\n\n"
        "✨ Vui lòng chọn chức năng bên dưới:"
    )
    await update.message.reply_text(
        text, reply_markup=main_reply_keyboard(user.id == ADMIN_ID), parse_mode="Markdown"
    )


async def callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    user = q.from_user
    uid = user.id
    register_user(user)
    data = q.data

    if data == "home":
        await q.message.reply_text(
            "🏠 *MENU CHÍNH*\n\nChọn chức năng bạn muốn sử dụng:",
            reply_markup=main_reply_keyboard(uid == ADMIN_ID), parse_mode="Markdown"
        )
        return

    if data == "services":
        await q.message.reply_text(
            "🛒 *HỆ THỐNG DỊCH VỤ*\n\nChọn dịch vụ bên dưới:",
            reply_markup=service_reply_keyboard(), parse_mode="Markdown"
        )
        return

    if data.startswith("site:"):
        site = data.split(":", 1)[1]
        selected = context.user_data.setdefault("catalog_selected", [])
        if site in selected:
            selected.remove(site)
        else:
            selected.append(site)
        return await show_catalog(q, context)

    if data == "catalog_confirm":
        selected = context.user_data.get("catalog_selected", [])
        if not selected:
            return await q.answer("Bạn chưa chọn site nào.", show_alert=True)
        service = context.user_data.get("catalog_service", "Đăng ký / Khuyến mãi")
        description = f"Yêu cầu hỗ trợ {service}: " + ", ".join(selected)
        order_id = await create_order(user, context, description)
        context.user_data["catalog_selected"] = []
        await q.message.reply_text(
            f"✅ Đã ghi nhận yêu cầu #{order_id}. Admin sẽ liên hệ hỗ trợ.\n"
            "⚠️ Không gửi mật khẩu, mã OTP hoặc thông tin đăng nhập."
        )
        return

    if data == "admin_users":
        if uid != ADMIN_ID:
            return await q.answer("Bạn không có quyền.", show_alert=True)
        with db() as c:
            count = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        return await q.message.reply_text(f"👥 Tổng thành viên: {count}")

    if data == "admin_orders":
        if uid != ADMIN_ID:
            return await q.answer("Bạn không có quyền.", show_alert=True)
        with db() as c:
            rows = c.execute(
                "SELECT id,user_id,description,status FROM orders ORDER BY id DESC LIMIT 10"
            ).fetchall()
        body = "\n\n".join(
            f"#{r['id']} | UID {r['user_id']} | {r['status']}\n{r['description'][:160]}"
            for r in rows
        ) or "Chưa có yêu cầu."
        return await q.message.reply_text(body)


async def text_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    register_user(user)
    message = (update.message.text or "").strip()

    if message == "🛒 Dịch Vụ":
        return await show_services(update.message)

    if message == "🏠 Menu chính":
        await update.message.reply_text(
            "🏠 *MENU CHÍNH*\n\nChọn chức năng bạn muốn sử dụng:",
            reply_markup=main_reply_keyboard(user.id == ADMIN_ID), parse_mode="Markdown"
        )
        return

    if message in ("📝 Đăng ký (REG)", "🎁 Xin Khuyến Mãi"):
        context.user_data["catalog_selected"] = []
        context.user_data["catalog_service"] = "Đăng ký (REG)" if message.startswith("📝") else "Xin Khuyến Mãi"
        selected = context.user_data["catalog_selected"]
        selected_text = "Chưa chọn site nào"
        await update.message.reply_text(
            f"⭐ Đã chọn: {selected_text}\n\n"
            "✨ Bấm chọn site muốn đăng ký/được tư vấn, sau đó nhấn ✅ Xác nhận:",
            reply_markup=catalog_keyboard(selected)
        )
        return

    service_map = {
        "🧧 Nhận lì xì": "Nhận lì xì",
        "🔐 Đăng Nhập": "Hỗ trợ đăng nhập",
        "🌀 Kiểm Tra KM": "Kiểm tra khuyến mãi",
        "📩 Thêm Email": "Thêm email",
        "🏦 Danh Sách Bank": "Danh sách ngân hàng",
        "💬 Thuê OTP": "Tư vấn dịch vụ OTP",
        "🌐 Mua Proxy": "Tư vấn proxy",
        "🌐 Kiểm Tra Proxy": "Kiểm tra proxy",
        "🔎 Tra cứu STK": "Tra cứu thông tin STK",
        "💶 Chuyển Tiền": "Hỗ trợ chuyển tiền",
        "🔗 Giới Thiệu": "Giới thiệu bạn bè",
        "⚙️ Dịch Vụ Khác": "Dịch vụ khác",
        "🎧 CSKH": "Chăm sóc khách hàng",
    }
    if message in service_map:
        description = service_map[message]
        order_id = await create_order(user, context, description)
        await update.message.reply_text(
            f"✅ Đã ghi nhận yêu cầu {description} #{order_id}. Admin sẽ hỗ trợ bạn.\n\n"
            "⚠️ Bot chỉ tiếp nhận yêu cầu; không tự đăng nhập, giao dịch hoặc xử lý mã OTP. "
            "Không gửi mật khẩu, mã OTP hay thông tin ngân hàng nhạy cảm."
        )
        return

    if message == "💳 Nạp tiền":
        await update.message.reply_text(
            "💳 *NẠP TIỀN*\n\nChức năng thanh toán tự động chưa được cấu hình. "
            "Vui lòng liên hệ Admin để được hướng dẫn. Không chuyển khoản khi chưa có xác nhận chính thức.",
            parse_mode="Markdown"
        )
        return

    if message == "👤 Cá nhân":
        with db() as c:
            row = c.execute(
                "SELECT balance, created_at FROM users WHERE user_id=?", (user.id,)
            ).fetchone()
        await update.message.reply_text(
            f"👤 TÀI KHOẢN CỦA BẠN\n🆔 ID: {user.id}\n"
            f"💰 Số dư: {row['balance'] if row else 0:,} VND\n"
            f"🗓 Ngày tham gia: {row['created_at'] if row else '—'}"
        )
        return

    if message in ("👥 Giới thiệu", "🔗 Giới Thiệu"):
        me = await context.bot.get_me()
        await update.message.reply_text(
            f"🎁 Link giới thiệu của bạn:\nhttps://t.me/{me.username}?start={user.id}\n"
            "Chương trình thưởng giới thiệu chưa được cấu hình."
        )
        return

    if message == "🕒 Lịch sử":
        with db() as c:
            rows = c.execute(
                "SELECT id, description, status, created_at FROM orders "
                "WHERE user_id=? ORDER BY id DESC LIMIT 10", (user.id,)
            ).fetchall()
        body = "\n\n".join(
            f"#{r['id']} — {r['status']}\n{r['description'][:160]}\n{r['created_at']}"
            for r in rows
        ) or "Bạn chưa có yêu cầu nào."
        await update.message.reply_text("📜 LỊCH SỬ YÊU CẦU\n\n" + body)
        return

    if message == "👑 Admin" and user.id == ADMIN_ID:
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("👥 Tổng thành viên", callback_data="admin_users"),
             InlineKeyboardButton("📦 Yêu cầu mới", callback_data="admin_orders")]
        ])
        await update.message.reply_text("👑 BẢNG QUẢN TRỊ ADMIN", reply_markup=kb)
        return

    await update.message.reply_text(
        "Mình chưa hiểu yêu cầu. Hãy chọn một chức năng trong menu nhé.",
        reply_markup=main_reply_keyboard(user.id == ADMIN_ID)
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Dùng /start để mở menu bot.")


def main():
    if not BOT_TOKEN:
        raise RuntimeError("Thiếu BOT_TOKEN. Hãy thêm biến BOT_TOKEN trong Railway Variables.")
    init_db()
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CallbackQueryHandler(callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_message))
    log.info("HỆ THỐNG DỊCH VỤ TỰ ĐỘNG đang chạy...")
    app.run_polling()


if __name__ == "__main__":
    main()
