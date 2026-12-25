import os
import json
import random
import re
import asyncio
from datetime import datetime
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, ContextTypes, filters

TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN = int(os.getenv("ADMIN_ID", "0") or 0)
SUPPORT = "https://t.me/mavcna88"
USER_FILE = "users.json"
CODE_FILE = "codes.json"
QR_FILE = "QR_VietQR.png"


def load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


def save(path, data):
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(temp, path)


users = load(USER_FILE)
codes = load(CODE_FILE)
pending = {}
processing = set()
AUTO_WIN = False  # Demo-only; controlled by /autowin


def fmt(value):
    return f"{int(value):,}".replace(",", ".")


def get_user(tg_user):
    uid = str(tg_user.id)
    if uid not in users:
        # New accounts start with zero points; no automatic 100,000-point bonus.
        users[uid] = {
            "name": tg_user.full_name,
            "username": tg_user.username or "",
            "points": 0,
            "wins": 0,
            "history": [],
            "used_codes": [],
        }
    x = users[uid]
    x.setdefault("points", 0)
    x.setdefault("wins", 0)
    x.setdefault("history", [])
    x.setdefault("used_codes", [])
    x["name"] = tg_user.full_name
    x["username"] = tg_user.username or ""
    save(USER_FILE, users)
    return x


def menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🎮 Chơi Game", callback_data="play")],
        [InlineKeyboardButton("🎁 Nhập code", callback_data="enter")],
        [InlineKeyboardButton("💎 Nạp Tiền ", callback_data="topup")],
        [InlineKeyboardButton("👤 Tài khoản", callback_data="account"), InlineKeyboardButton("📜 Lịch sử", callback_data="history")],
        [InlineKeyboardButton("💬 CSKH", url=SUPPORT)],
    ])


def roll_dice():
    return [random.randint(1, 6) for _ in range(3)]


def roll_for_choice(choice):
    # Forced matching result for clearly disclosed demo mode.
    while True:
        dice = roll_dice()
        total = sum(dice)
        side = "TAI" if total >= 11 else "XIU"
        parity = "CHAN" if total % 2 == 0 else "LE"
        if (choice in ("TAI", "XIU") and choice == side) or (
            choice in ("CHAN", "LE") and choice == parity
        ):
            return dice


async def start(update, context):
    x = get_user(update.effective_user)
    await update.effective_message.reply_text(
        "🎲 TÀI XỈU CHẴN LẺ\n"
        "Chào mừng bạn đến với tài xỉu 789CLUB!\n"
        "CODE TÂN THỦ 50K : TANTHU789CLUB.\n"
        "🎁 Tặng Code tân thủ: 50.000đ — cược được ngay, thắng cược tiếp được.\n"
        " 💸 Rút tiền: nạp tối thiểu 20.000đ, cược tối thiểu 3 vòng.\n"
        f"Chọn mục bên dưới 👇\n💎 Số dư: {fmt(x['points'])} vnd",
        reply_markup=menu(),
    )


async def users_cmd(update, context):
    if update.effective_user.id != ADMIN:
        return
    lines = [f"👥 TỔNG NGƯỜI DÙNG: {len(users)}"]
    for uid, value in list(users.items())[:50]:
        lines.append(f"{value.get('name', 'User')} | @{value.get('username', '')} | {uid} | {fmt(value.get('points', 0))} điểm")
    await update.effective_message.reply_text("\n".join(lines))


async def addpoints(update, context):
    if update.effective_user.id != ADMIN:
        return
    if len(context.args) != 2:
        await update.effective_message.reply_text("Cú pháp: /addpoints USER_ID DIEM\nVí dụ: /addpoints 123456789 5000")
        return
    try:
        target = str(int(context.args[0]))
        amount = int(context.args[1])
    except ValueError:
        await update.effective_message.reply_text("USER_ID và điểm phải là số.")
        return
    if amount <= 0 or target not in users:
        await update.effective_message.reply_text("Điểm phải > 0 và USER_ID phải là người đã từng mở bot.")
        return
    users[target]["points"] = int(users[target].get("points", 0)) + amount
    save(USER_FILE, users)
    await update.effective_message.reply_text(f"✅ Đã cộng {fmt(amount)} Tiền cho ID {target}.")


async def addcode(update, context):
    if update.effective_user.id != ADMIN:
        return
    if len(context.args) != 3:
        await update.effective_message.reply_text("Cú pháp: /addcode TENCODE DIEM SO_LUOT\nVí dụ: /addcode WIN789 5000 100")
        return
    code = context.args[0].upper()
    try:
        points, limit = int(context.args[1]), int(context.args[2])
    except ValueError:
        await update.effective_message.reply_text("Điểm và số lượt phải là số.")
        return
    if not re.fullmatch(r"[A-Z0-9_-]{3,32}", code) or points <= 0 or limit <= 0:
        await update.effective_message.reply_text("Code 3–32 ký tự (chữ/số/_/-); điểm và lượt phải > 0.")
        return
    if code in codes:
        await update.effective_message.reply_text("Code đã tồn tại.")
        return
    codes[code] = {"points": points, "limit": limit, "used": []}
    save(CODE_FILE, codes)
    await update.effective_message.reply_text(f"✅ Đã tạo {code}\n🎁 +{fmt(points)} Vnd\n👥 Tối đa {limit} lượt.")


async def delcode(update, context):
    if update.effective_user.id != ADMIN:
        return
    if len(context.args) != 1 or context.args[0].upper() not in codes:
        await update.effective_message.reply_text("Cú pháp: /delcode TENCODE")
        return
    code = context.args[0].upper()
    del codes[code]
    save(CODE_FILE, codes)
    await update.effective_message.reply_text("🗑 Đã xóa " + code)


async def listcode(update, context):
    if update.effective_user.id != ADMIN:
        return
    if not codes:
        await update.effective_message.reply_text("Chưa có code.")
        return
    lines = [f"{code}: +{fmt(value['points'])} VND| {len(value.get('used', []))}/{value['limit']} lượt" for code, value in codes.items()]
    await update.effective_message.reply_text("🎁 DANH SÁCH CODE\n" + "\n".join(lines))


async def redeem(message, tg_user, raw_code):
    x = get_user(tg_user)
    uid = str(tg_user.id)
    code = raw_code.strip().upper()
    value = codes.get(code)
    if not value:
        await message.reply_text("❌ Code không tồn tại.")
        return
    value.setdefault("used", [])
    if uid in value["used"] or code in x["used_codes"]:
        await message.reply_text("⚠️ Bạn đã sử dụng code này rồi.")
        return
    if len(value["used"]) >= int(value["limit"]):
        await message.reply_text("⛔ Code đã hết lượt.")
        return
    points = int(value["points"])
    x["points"] += points
    x["used_codes"].append(code)
    value["used"].append(uid)
    save(USER_FILE, users)
    save(CODE_FILE, codes)
    await message.reply_text(f"🎉 Nhập code thành công!\n🎁 +{fmt(points)} VND\n💎 Số dư: {fmt(x['points'])} VND")


async def usecode(update, context):
    if not context.args:
        await update.effective_message.reply_text("Cú pháp: /usecode TENCODE")
        return
    await redeem(update.effective_message, update.effective_user, context.args[0])


async def text_handler(update, context):
    if context.user_data.get("wait_code") and update.effective_message and update.effective_message.text:
        context.user_data["wait_code"] = False
        await redeem(update.effective_message, update.effective_user, update.effective_message.text)


async def autowin(update, context):
    global AUTO_WIN
    if update.effective_user.id != ADMIN:
        return

    if not context.args:
        status = "BẬT" if AUTO_WIN else "TẮT"
        await update.effective_message.reply_text(
            f"Auto-win demo: {status}\\nDùng /autowin on hoặc /autowin off."
        )
        return

    mode = context.args[0].lower()
    if mode == "on":
        AUTO_WIN = True
    elif mode == "off":
        AUTO_WIN = False
    else:
        await update.effective_message.reply_text(
            "Cú pháp: /autowin on hoặc /autowin off"
        )
        return

    status = "BẬT" if AUTO_WIN else "TẮT"
    await update.effective_message.reply_text(
        f"Đã {status} auto-win . Kết quả ở chế độ này ."
    )


async def callback(update, context):
    query = update.callback_query
    await query.answer()
    x = get_user(query.from_user)
    uid = str(query.from_user.id)
    data = query.data

    if data == "play":
        pending.pop(uid, None)
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔴 TÀI 11–17", callback_data="door_TAI"), InlineKeyboardButton("🔵 XỈU 4–10", callback_data="door_XIU")],
            [InlineKeyboardButton("⚪ CHẴN", callback_data="door_CHAN"), InlineKeyboardButton("⚫ LẺ", callback_data="door_LE")],
            [InlineKeyboardButton("🏠 Menu", callback_data="home")],
        ])
        await query.edit_message_text(f"🎲 TÀI XỈU ·CHẴN LẺ\nChọn cửa bên dưới 👇\n💎 Số dư: {fmt(x['points'])} VND", reply_markup=keyboard)

    elif data.startswith("door_"):
        pending[uid] = data[5:]
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("10.000 VND", callback_data="bet_10000"), InlineKeyboardButton("20.000 VND", callback_data="bet_20000")],
            [InlineKeyboardButton("50.000 VND", callback_data="bet_50000")],
            [InlineKeyboardButton("⬅️ Chọn cửa", callback_data="play")],
        ])
        await query.edit_message_text(f"🎯 Cửa: {pending[uid]}\n💎 Số dư: {fmt(x['points'])} điểm\nChọn mức cược:", reply_markup=keyboard)

    elif data.startswith("bet_"):
        if uid in processing:
            await query.answer("Lượt chơi đang xử lý, vui lòng chờ.", show_alert=True)
            return
        if uid not in pending:
            await query.edit_message_text("Phiên đã hết hạn.", reply_markup=menu())
            return
        bet = int(data[4:])
        if bet not in (10000, 20000, 50000) or x["points"] < bet:
            await query.answer("Không đủ Tiền. Hãy nạp tiền .", show_alert=True)
            return
        choice = pending.pop(uid)
        processing.add(uid)
        try:
            await query.edit_message_text("⏳ Vui lòng chờ 30 giây...🎲 Bot đang chờ phiên chơi.")
            await asyncio.sleep(30)
            x["points"] -= bet
            dice = roll_for_choice(choice) if AUTO_WIN else roll_dice()
            total = sum(dice)
            parity = "CHAN" if total % 2 == 0 else "LE"
            side = "TAI" if total >= 11 else "XIU"
            won = (choice == side) if choice in ("TAI", "XIU") else (choice == parity)
            returned = int(bet * 1.95) if won else 0
            net = returned - bet
            x["points"] += returned
            if won:
                x["wins"] += 1
            symbols = {1: "⚀", 2: "⚁", 3: "⚂", 4: "⚃", 5: "⚄", 6: "⚅"}
            result_label = "THẮNG" if won else "THUA"
            signed_net = f"+{fmt(net)}" if net >= 0 else f"-{fmt(abs(net))}"
            x["history"].insert(0, {
                "time": datetime.now().strftime("%d/%m %H:%M"),
                "choice": choice,
                "bet": bet,
                "gain": net,
                "result": result_label,
            })
            x["history"] = x["history"][:20]
            save(USER_FILE, users)
            await query.edit_message_text(
                f"🎲 VÁN {' '.join(symbols[n] for n in dice)} = {total}\n"
                f"➡️ {('TÀI' if side == 'TAI' else 'XỈU')} ({total}) · {('CHẴN' if parity == 'CHAN' else 'LẺ')}\n"
                f"{'✅' if won else '❌'} {result_label} {signed_net} Tiền\n"
                f"{'VUI LÒNG CHỜ CHƠI VÁN MỚI\n' if AUTO_WIN else ''}"
                f"💎 Số dư: {fmt(x['points'])} VND\n"
                "⏳ Ván đã kết thúc.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔁 Ván mới", callback_data="play")],
                    [InlineKeyboardButton("🏠 Menu", callback_data="home")],
                ]),
            )
        finally:
            processing.discard(uid)

    elif data == "topup":
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("10.000đ ", callback_data="demoamt_10000"), InlineKeyboardButton("20.000đ", callback_data="demoamt_20000")],
            [InlineKeyboardButton("50.000đ ", callback_data="demoamt_50000"), InlineKeyboardButton("100.000đ", callback_data="demoamt_100000")],
            [InlineKeyboardButton("200.000đ ", callback_data="demoamt_200000"), InlineKeyboardButton("500.000đ", callback_data="demoamt_500000")],
            [InlineKeyboardButton("⬅️ Về menu", callback_data="home")],
        ])
        await query.edit_message_text(
            "💎 NẠP TIỀN .\n"
            "Chọn mệnh giá để xem ảnh QR mẫu.\n"
            "⚠️ Đây là cổng thanh toán: tự động cộng tiền sau khi chuyển.",
            reply_markup=keyboard,
        )

    elif data.startswith("demoamt_"):
        amount = int(data.split("_", 1)[1])
        caption = (
            "💎 THÔNG TIN NẠP TIỀN QR \n"
            "🏦 Ngân hàng: TPBank \n"
            " 💳Số tài khoản: [39790028888]\n"
            f"Số tiền hiển thị: {fmt(amount)}đ\n"
            "📝 Nội dung: naptien83786\n"
            "⚠️ Quét QR ,  chuyển tiền tự động cộng tiền."
        )
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("⬅️ Chọn mệnh giá", callback_data="topup")],
            [InlineKeyboardButton("🏠 Về menu", callback_data="home")],
        ])
        if os.path.isfile(QR_FILE):
            with open(QR_FILE, "rb") as photo:
                await query.message.reply_photo(photo=photo, caption=caption, reply_markup=keyboard)
        else:
            await query.message.reply_text(caption + f"\n\n⚠️ Chưa tìm thấy file {QR_FILE} trên hosting.", reply_markup=keyboard)

    elif data == "enter":
        context.user_data["wait_code"] = True
        await query.edit_message_text(
            "🎁 Gửi mã code ở tin nhắn tiếp theo. Mỗi tài khoản dùng mỗi mã một lần.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Menu", callback_data="home")]]),
        )

    elif data == "account":
        await query.edit_message_text(
            f"👤 TÀI KHOẢN\nID: {uid}\n💎 Tiền: {fmt(x['points'])}\n🎁 Code đã dùng: {len(x['used_codes'])}",
            reply_markup=menu(),
        )

    elif data == "history":
        rows = x["history"]
        lines = [f"{r['time']} | {r['choice']} | {r.get('result', '')} | {fmt(r['gain'])}" for r in rows]
        await query.edit_message_text("📜 LỊCH SỬ \n" + ("\n".join(lines) if lines else "Chưa có lượt chơi."), reply_markup=menu())

    elif data == "home":
        pending.pop(uid, None)
        await query.edit_message_text(f"🎲 WIN789 · VND\n💎 Số dư: {fmt(x['points'])} VND", reply_markup=menu())


def main():
    if not TOKEN:
        raise RuntimeError("Thiếu BOT_TOKEN")
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("users", users_cmd))
    app.add_handler(CommandHandler("addpoints", addpoints))
    app.add_handler(CommandHandler("addcode", addcode))
    app.add_handler(CommandHandler("delcode", delcode))
    app.add_handler(CommandHandler("listcode", listcode))
    app.add_handler(CommandHandler("usecode", usecode))
    app.add_handler(CommandHandler("autowin", autowin))
    app.add_handler(CallbackQueryHandler(callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    app.run_polling()


if __name__ == "__main__":
    main()
