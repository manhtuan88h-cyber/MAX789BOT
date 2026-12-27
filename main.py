import os
import json
import random
import re
import html
import asyncio
from datetime import datetime
from uuid import uuid4
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, ContextTypes, filters

TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN = int(os.getenv("ADMIN_ID", "0") or 0)
SUPPORT = "https://t.me/mavcna88"
USER_FILE = "users.json"
CODE_FILE = "codes.json"
QR_FILE = "QR_VietQR.png"
WITHDRAW_FILE = "withdrawals.json"
DEPOSIT_FILE = "deposits.json"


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
withdrawals = load(WITHDRAW_FILE)
deposits = load(DEPOSIT_FILE)
pending = {}
processing = set()
AUTO_WIN = False  # Demo-only; controlled by /autowin

# Persistent game-round numbering: starts at 500000 and keeps increasing.
ROUND_FILE = "round_state.json"
round_state = load(ROUND_FILE)
round_state.setdefault("next_round", 500000)

# First six stickers in the public botsproject_dice sticker set map to dice 1-6.
DICE_STICKER_SET = "botsproject_dice"
DICE_STICKER_IDS = None


async def get_dice_sticker_ids(bot):
    global DICE_STICKER_IDS
    if DICE_STICKER_IDS is not None:
        return DICE_STICKER_IDS
    try:
        sticker_set = await bot.get_sticker_set(DICE_STICKER_SET)
        DICE_STICKER_IDS = [sticker.file_id for sticker in sticker_set.stickers[:6]]
    except Exception:
        DICE_STICKER_IDS = []
    return DICE_STICKER_IDS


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
            "deposited_total": 0,
            "bet_rounds": 0,
            "valid_turnover": 0,
        }
    x = users[uid]
    x.setdefault("points", 0)
    x.setdefault("wins", 0)
    x.setdefault("history", [])
    x.setdefault("used_codes", [])
    x.setdefault("deposited_total", 0)
    x.setdefault("bet_rounds", 0)
    x.setdefault("valid_turnover", 0)
    x["name"] = tg_user.full_name
    x["username"] = tg_user.username or ""
    save(USER_FILE, users)
    return x


def menu(uid=None):
    locked = bool(users.get(str(uid), {}).get("game_locked", False)) if uid is not None else False
    play_button = InlineKeyboardButton(
        "🔒 Chơi Game (đã giới hạn)" if locked else "🎮 Chơi Game",
        callback_data="game_locked" if locked else "play",
    )
    return InlineKeyboardMarkup([
        [play_button],
        [InlineKeyboardButton("🎁 Nhập code", callback_data="enter")],
        [InlineKeyboardButton("💎 Nạp Tiền ", callback_data="topup"), InlineKeyboardButton("💰 Rút Tiền", callback_data="withdraw_info")],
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
    welcome_code = "TANTHU789CLUB"
    welcome_points = 50000

    # Tự động cấp code tân thủ một lần cho mỗi tài khoản.
    x.setdefault("used_codes", [])
    already_claimed = (
        x.get("welcome_code_claimed", False)
        or welcome_code in x["used_codes"]
    )
    if not already_claimed:
        x["points"] = int(x.get("points", 0)) + welcome_points
        x["used_codes"].append(welcome_code)
        x["welcome_code_claimed"] = True
        save(USER_FILE, users)
    elif not x.get("welcome_code_claimed", False):
        # Đã dùng code trước đây thì không cộng lại.
        x["welcome_code_claimed"] = True
        save(USER_FILE, users)

    confirmation = (
        "✅ ĐÃ NHẬP THÀNH CÔNG CODE TÂN THỦ: TANTHU789CLUB\\n"
        + ("🎁 Bạn được cộng: 50.000 VND\\n" if not already_claimed
           else "ℹ️ Code tân thủ đã được nhận trước đó.\\n")
    )
    await update.effective_message.reply_text(
        "🎲 TÀI XỈU CHẴN LẺ\\n"
        "Chào mừng bạn đến với tài xỉu 789CLUB!\\n"
        + confirmation
        + " 💸 Rút tiền: nạp tối thiểu 20.000đ, cược tối thiểu 3 vòng.\\n"
        + f"Chọn mục bên dưới 👇\\n💎 Số dư: {fmt(x['points'])} vnd",
        reply_markup=menu(str(update.effective_user.id)),
    )

async def users_cmd(update, context):
    if update.effective_user.id != ADMIN:
        return

    # Hiển thị toàn bộ người dùng; chia tin nhắn nếu bảng quá dài.
    title = f"👥 DANH SÁCH NGƯỜI DÙNG — TỔNG: {len(users)}"
    headers = ("STT", "TÊN", "USERNAME", "USER ID", "SỐ DƯ")
    widths = (4, 18, 16, 15, 14)

    def table_header():
        head = (
            f"{headers[0]:>{widths[0]}} | "
            f"{headers[1]:<{widths[1]}} | "
            f"{headers[2]:<{widths[2]}} | "
            f"{headers[3]:<{widths[3]}} | "
            f"{headers[4]:>{widths[4]}}"
        )
        return head + "\n" + "-" * len(head)

    header = table_header()
    chunks = []
    current_rows = []

    for index, (uid, value) in enumerate(users.items(), start=1):
        name = str(value.get("name") or "User").replace("\n", " ")[:widths[1]]
        username = str(value.get("username") or "-").replace("\n", " ")
        if username != "-" and not username.startswith("@"):
            username = "@" + username
        username = username[:widths[2]]
        user_id = str(uid)[:widths[3]]
        balance = fmt(value.get("points", 0))
        row = (
            f"{index:>{widths[0]}} | "
            f"{name:<{widths[1]}} | "
            f"{username:<{widths[2]}} | "
            f"{user_id:<{widths[3]}} | "
            f"{balance:>{widths[4]}}"
        )
        candidate = "\n".join([header] + current_rows + [row])
        if current_rows and len(candidate) > 3300:
            chunks.append("\n".join([header] + current_rows))
            current_rows = [row]
        else:
            current_rows.append(row)

    if current_rows:
        chunks.append("\n".join([header] + current_rows))
    if not chunks:
        chunks = [header + "\nChưa có người dùng."]

    for part, table in enumerate(chunks, start=1):
        caption = title if len(chunks) == 1 else f"{title} (phần {part}/{len(chunks)})"
        await update.effective_message.reply_text(
            f"<b>{html.escape(caption)}</b>\n<pre>{html.escape(table)}</pre>",
            parse_mode="HTML",
        )


async def thongbao(update, context):
    if update.effective_user.id != ADMIN:
        return

    message = update.effective_message
    announcement = message.text.partition(" ")[2].strip() if message.text else ""
    if not announcement:
        await message.reply_text(
            "📢 CÚ PHÁP THÔNG BÁO\n"
            "/thongbao Nội dung thông báo\n"
            "Ví dụ: /thongbao 🎉 Bot có chương trình mới!"
        )
        return

    sent = 0
    failed = 0
    for uid in list(users.keys()):
        try:
            await context.bot.send_message(chat_id=int(uid), text=announcement)
            sent += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.05)

    await message.reply_text(
        "📢 ĐÃ GỬI THÔNG BÁO\n"
        f"✅ Thành công: {sent} người\n"
        f"⚠️ Thất bại: {failed} người"
    )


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


async def rut(update, context):
    """Nhận lệnh /rut số_tiền | ngân_hàng | STK | tên_chủ_tài_khoản."""
    uid = str(update.effective_user.id)
    x = get_user(update.effective_user)
    raw = update.effective_message.text.partition(" ")[2].strip()
    parts = [part.strip() for part in raw.split("|")]
    if len(parts) != 4:
        await update.effective_message.reply_text(
            "💰 RÚT TIỀN\n"
            "🏦 Cú pháp:\n/rut số_tiền | ngân_hàng | số_tài_khoản | tên_chủ_tài_khoản\n"
            "Ví dụ:\n/rut 200000 | MB Bank | 0123456789 | NGUYEN VAN A\n"
            "⚠️ Điều kiện rút:\n"
            "• Nạp tối thiểu: 20.000đ\n"
            "• Rút tối thiểu: 100.000đ\n"
            "• Cược tối thiểu: 3 vòng\n"
            "• Tổng cược hợp lệ tối thiểu: 150.000đ\n"
            "Liên hệ: @mavcna88"
        )
        return
    try:
        amount = int(parts[0].replace(".", "").replace(",", ""))
    except ValueError:
        await update.effective_message.reply_text("❌ Số tiền rút không hợp lệ.")
        return
    bank, account, owner = parts[1], parts[2], parts[3]
    if amount < 100000:
        await update.effective_message.reply_text("❌ Số tiền rút tối thiểu là 100.000đ.")
        return
    if not bank or not account or not owner or len(account) < 5:
        await update.effective_message.reply_text("❌ Vui lòng kiểm tra ngân hàng, số tài khoản và tên chủ tài khoản.")
        return
    deposited = int(x.get("deposited_total", 0))
    if deposited < 20000:
        await update.effective_message.reply_text(
            "⚠️ Bạn cần nạp tối thiểu 20.000đ để rút tiền.\n"
            f"💳 Đã nạp: {fmt(deposited)}đ"
        )
        return
    if int(x.get("bet_rounds", 0)) < 3:
        await update.effective_message.reply_text("❌ Bạn cần cược tối thiểu 3 vòng.")
        return
    if int(x.get("valid_turnover", 0)) < 150000:
        await update.effective_message.reply_text("❌ Tổng cược hợp lệ cần đạt tối thiểu 150.000đ.")
        return
    if int(x.get("points", 0)) < amount:
        await update.effective_message.reply_text(f"❌ Số dư không đủ. Số dư hiện tại: {fmt(x['points'])}đ.")
        return
    request_id = str(int(datetime.now().timestamp() * 1000))
    x["points"] -= amount  # Giữ số dư trong lúc chờ Admin duyệt.
    withdrawals[request_id] = {
        "user_id": uid, "amount": amount, "bank": bank,
        "account": account, "owner": owner,
        "status": "pending", "created": datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    }
    save(USER_FILE, users)
    save(WITHDRAW_FILE, withdrawals)
    await update.effective_message.reply_text(
        f"✅ Đã gửi yêu cầu rút {fmt(amount)}đ.\nMã yêu cầu: {request_id}\nTrạng thái: Chờ Admin duyệt."
    )
    if ADMIN:
        await context.bot.send_message(
            chat_id=ADMIN,
            text=(f"💰 YÊU CẦU RÚT TIỀN #{request_id}\n"
                  f"User: {x.get('name', 'User')} (@{x.get('username', '')})\nID: {uid}\n"
                  f"Số tiền: {fmt(amount)}đ\nNgân hàng: {bank}\nSTK: {account}\n"
                  f"Chủ TK: {owner}\n\nDuyệt: /duyetrut {request_id}\nTừ chối: /tuchoirut {request_id}")
        )


async def congnap(update, context):
    """Admin xác nhận khoản nạp thực nhận để xét điều kiện rút."""
    if update.effective_user.id != ADMIN:
        return
    if len(context.args) != 2:
        await update.effective_message.reply_text("Cú pháp: /congnap USER_ID SO_TIEN (chỉ dùng sau khi đã xác minh tiền vào tài khoản).")
        return
    try:
        target, amount = str(int(context.args[0])), int(context.args[1])
    except ValueError:
        await update.effective_message.reply_text("USER_ID và số tiền phải là số.")
        return
    if target not in users or amount <= 0:
        await update.effective_message.reply_text("Không tìm thấy user hoặc số tiền không hợp lệ.")
        return
    users[target]["deposited_total"] = int(users[target].get("deposited_total", 0)) + amount
    save(USER_FILE, users)
    await update.effective_message.reply_text(f"✅ Đã ghi nhận {fmt(amount)}đ nạp đã xác minh cho {target}.")


async def duyetrut(update, context):
    if update.effective_user.id != ADMIN:
        return
    if len(context.args) != 1 or context.args[0] not in withdrawals:
        await update.effective_message.reply_text("Cú pháp: /duyetrut MA_YEU_CAU")
        return
    req = withdrawals[context.args[0]]
    if req.get("status") != "pending":
        await update.effective_message.reply_text("Yêu cầu này đã được xử lý.")
        return
    req["status"] = "approved_paid"
    req["processed"] = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    save(WITHDRAW_FILE, withdrawals)
    await context.bot.send_message(chat_id=int(req["user_id"]), text=f"✅ Yêu cầu rút {fmt(req['amount'])}đ đã được Admin xác nhận đã thanh toán.")
    await update.effective_message.reply_text("Đã đánh dấu yêu cầu là đã thanh toán. Chỉ duyệt sau khi chuyển khoản thực tế.")


async def tuchoirut(update, context):
    if update.effective_user.id != ADMIN:
        return
    if len(context.args) != 1 or context.args[0] not in withdrawals:
        await update.effective_message.reply_text("Cú pháp: /tuchoirut MA_YEU_CAU")
        return
    req = withdrawals[context.args[0]]
    if req.get("status") != "pending":
        await update.effective_message.reply_text("Yêu cầu này đã được xử lý.")
        return
    req["status"] = "rejected"
    req["processed"] = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    target = req["user_id"]
    if target in users:
        users[target]["points"] = int(users[target].get("points", 0)) + int(req["amount"])
        save(USER_FILE, users)
    save(WITHDRAW_FILE, withdrawals)
    await context.bot.send_message(chat_id=int(target), text=f"❌ Yêu cầu rút {fmt(req['amount'])}đ bị từ chối. Số dư đã được hoàn lại.")
    await update.effective_message.reply_text("Đã từ chối và hoàn số dư cho khách.")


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
    if not update.effective_message or not update.effective_message.text:
        return

    if context.user_data.get("waiting_custom_bet"):
        uid = str(update.effective_user.id)
        if users.get(uid, {}).get("game_locked", False):
            context.user_data["waiting_custom_bet"] = False
            await update.effective_message.reply_text("🔒 Tài khoản đã đạt mốc 500.000đ. Vui lòng rút tiền.")
            return
        raw_amount = re.sub(r"[.,\s]", "", update.effective_message.text.strip())
        if not raw_amount.isdigit():
            await update.effective_message.reply_text("❌ Vui lòng nhập số tiền bằng chữ số. Ví dụ: 150000")
            return
        bet = int(raw_amount)
        if bet < 10000:
            await update.effective_message.reply_text("❌ Số tiền cược tối thiểu là 10.000đ.")
            return
        uid = str(update.effective_user.id)
        x = get_user(update.effective_user)
        if uid not in pending:
            context.user_data["waiting_custom_bet"] = False
            await update.effective_message.reply_text("⚠️ Phiên chơi đã hết hạn. Vui lòng chọn cửa lại.")
            return
        if bet > int(x.get("points", 0)):
            await update.effective_message.reply_text(f"❌ Số dư không đủ. Số dư hiện tại: {fmt(x['points'])}đ. Hãy nhập lại số tiền.")
            return
        context.user_data["waiting_custom_bet"] = False
        context.user_data["custom_bet"] = bet
        await update.effective_message.reply_text(
            f"✅ Số tiền cược: {fmt(bet)}đ\nXác nhận để bắt đầu:",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🎲 Xác nhận cược", callback_data="bet_custom")],
                [InlineKeyboardButton("⬅️ Chọn cửa khác", callback_data="play")],
            ]),
        )
        return

    if context.user_data.get("wait_code"):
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

    if data == "game_locked":
        await query.answer("Đã đạt mốc 500.000đ. Vui lòng rút tiền.", show_alert=True)
        return

    if data == "play":
        if x.get("game_locked", False):
            await query.answer("Tài khoản đã đạt mốc 500.000đ. Vui lòng rút tiền.", show_alert=True)
            return
        pending.pop(uid, None)
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔴 TÀI 11–17", callback_data="door_TAI"), InlineKeyboardButton("🔵 XỈU 4–10", callback_data="door_XIU")],
            [InlineKeyboardButton("⚪ CHẴN", callback_data="door_CHAN"), InlineKeyboardButton("⚫ LẺ", callback_data="door_LE")],
            [InlineKeyboardButton("🏠 Menu", callback_data="home")],
        ])
        await query.edit_message_text(f"🎲 TÀI XỈU ·CHẴN LẺ\nChọn cửa bên dưới 👇\n💎 Số dư: {fmt(x['points'])} VND", reply_markup=keyboard)

    elif data.startswith("door_"):
        if x.get("game_locked", False):
            await query.answer("Tài khoản đã đạt mốc 500.000đ. Vui lòng rút tiền.", show_alert=True)
            return
        pending[uid] = data[5:]
        context.user_data["waiting_custom_bet"] = False
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("10.000đ", callback_data="bet_10000"), InlineKeyboardButton("20.000đ", callback_data="bet_20000")],
            [InlineKeyboardButton("50.000đ", callback_data="bet_50000"), InlineKeyboardButton("100.000đ", callback_data="bet_100000")],
            [InlineKeyboardButton("200.000đ", callback_data="bet_200000"), InlineKeyboardButton("500.000đ", callback_data="bet_500000")],
            [InlineKeyboardButton("✏️ Nhập số tiền khác", callback_data="custom_bet")],
            [InlineKeyboardButton("⬅️ Chọn cửa khác", callback_data="play")],
        ])
        await query.edit_message_text(f"🎯 Cửa: {pending[uid]}\n💎 Số dư: {fmt(x['points'])} điểm\nChọn số tiền cược:", reply_markup=keyboard)

    elif data == "custom_bet":
        if x.get("game_locked", False):
            await query.answer("Tài khoản đã đạt mốc 500.000đ. Vui lòng rút tiền.", show_alert=True)
            return
        if uid not in pending:
            await query.edit_message_text("Phiên chơi đã hết hạn.", reply_markup=menu(uid))
            return
        context.user_data["waiting_custom_bet"] = True
        await query.edit_message_text("✏️ Nhập số tiền cược khác (tối thiểu 10.000đ).\nVí dụ: 150000")

    elif data == "bet_custom" or data.startswith("bet_"):
        if x.get("game_locked", False):
            pending.pop(uid, None)
            await query.answer("Tài khoản đã đạt mốc 500.000đ. Vui lòng rút tiền.", show_alert=True)
            return
        if uid in processing:
            await query.answer("Lượt chơi đang xử lý, vui lòng chờ.", show_alert=True)
            return
        if uid not in pending:
            await query.edit_message_text("Phiên đã hết hạn.", reply_markup=menu(uid))
            return
        if data == "bet_custom":
            bet = int(context.user_data.get("custom_bet", 0))
            context.user_data.pop("custom_bet", None)
        else:
            bet = int(data[4:])
        if bet < 10000:
            await query.answer("Số tiền cược tối thiểu là 10.000đ.", show_alert=True)
            return
        if x["points"] < bet:
            await query.answer("Số dư không đủ. Hãy nạp tiền.", show_alert=True)
            return
        choice = pending.pop(uid)
        processing.add(uid)
        try:
            wait_seconds = random.randint(10, 30)
            for remaining in range(wait_seconds, 0, -1):
                await query.edit_message_text(
                    f"⏳ Vui lòng chờ {remaining} giây...🎲 Bot đang chờ phiên chơi."
                )
                await asyncio.sleep(1)

            await query.edit_message_text(
                "⏳ Vui lòng chờ 0 giây...🎲 Bắt đầu tung xúc xắc!"
            )

            x["points"] -= bet
            x["bet_rounds"] = int(x.get("bet_rounds", 0)) + 1
            x["valid_turnover"] = int(x.get("valid_turnover", 0)) + bet
            # Allocate and persist a unique round number before showing the result.
            round_number = int(round_state.get("next_round", 500000))
            round_state["next_round"] = round_number + 1
            save(ROUND_FILE, round_state)

            dice = roll_for_choice(choice) if AUTO_WIN else roll_dice()
            sticker_ids = await get_dice_sticker_ids(context.bot)
            if len(sticker_ids) >= 6:
                for face in dice:
                    await context.bot.send_sticker(
                        chat_id=query.message.chat_id,
                        sticker=sticker_ids[face - 1],
                    )
            total = sum(dice)
            parity = "CHAN" if total % 2 == 0 else "LE"
            side = "TAI" if total >= 11 else "XIU"
            won = (choice == side) if choice in ("TAI", "XIU") else (choice == parity)
            returned = int(bet * 1.95) if won else 0
            net = returned - bet
            x["points"] += returned
            if won:
                x["wins"] += 1

            # Gửi thông báo một lần khi số dư khách lần đầu đạt từ 500.000đ.
            notify_500k = (
                int(x["points"]) >= 500000
                and not x.get("notified_500k", False)
            )
            if notify_500k:
                x["notified_500k"] = True
                x["game_locked"] = True
                pending.pop(uid, None)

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
            if notify_500k:
                await context.bot.send_message(
                    chat_id=query.message.chat_id,
                    text=(
                        "🎉 CHÚC MỪNG BẠN!\n"
                        "💎 Số dư tài khoản đã đạt 500.000đ.\n"
                        "🔥 ĐÃ GIỚI HẠN RÚT TIỀN CODE TÂN THỦ \n"
                        "VUI LÒNG RÚT TIỀN!"
                    ),
                )
            result_text = (
                f"🎲 VÁN GAME #{round_number}\n"
                f"{' '.join(symbols[n] for n in dice)} = {total}\n"
                f"➡️ {('TÀI' if side == 'TAI' else 'XỈU')} ({total}) · {('CHẴN' if parity == 'CHAN' else 'LẺ')}\n"
                f"{'✅' if won else '❌'} {result_label} {signed_net} Tiền\n"
                f"{'ĐÃ CHIẾN THẮNG\n' if AUTO_WIN else ''}"
                f"💎 Số dư: {fmt(x['points'])} VND\n"
                "⏳ Ván đã kết thúc."
            )
            # Xóa tin nhắn đếm ngược để phần kết quả xuất hiện cuối cùng,
            # sau ba sticker xúc xắc.
            try:
                await query.message.delete()
            except Exception:
                pass
            await context.bot.send_message(
                chat_id=query.message.chat_id,
                text=result_text,
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔁 Ván Mới", callback_data="play")],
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
            "Chọn mệnh giá để xem ảnh QR .\n"
            "⚠️ Đây là cổng thanh toán: tự động cộng tiền sau khi chuyển.",
            reply_markup=keyboard,
        )

    elif data.startswith("demoamt_"):
        amount = int(data.split("_", 1)[1])
        # Tạo mã nạp trước khi khách chuyển khoản để khách ghi đúng nội dung.
        request_id = uuid4().hex[:10].upper()
        transfer_code = "NAP" + str(random.randint(100000, 999999))
        while any(d.get("transfer_code") == transfer_code for d in deposits.values()):
            transfer_code = "NAP" + str(random.randint(100000, 999999))
        deposits[request_id] = {
            "user_id": uid,
            "amount": amount,
            "transfer_code": transfer_code,
            "status": "waiting_transfer",
            "created": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
        }
        save(DEPOSIT_FILE, deposits)
        context.user_data["deposit_request_id"] = request_id
        caption = (
            "💎 THÔNG TIN NẠP TIỀN QR\n"
            "🏦 Ngân hàng: TPBank\n"
            "💳 Số tài khoản: 39790028888\n"
            f"💵 Số tiền: {fmt(amount)}đ\n"
            f"📝 Nội dung chuyển khoản: {transfer_code}\n"
            "Nếu QR tự điền nội dung cũ, hãy sửa nội dung chuyển khoản thành mã NAP ở trên. "
            "Sau khi chuyển khoản thành công, bấm nút bên dưới. "
            "Admin sẽ kiểm tra giao dịch trước khi cộng tiền."
        )
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("✅ Tôi đã chuyển khoản", callback_data="deposit_sent")],
            [InlineKeyboardButton("⬅️ Chọn mệnh giá", callback_data="topup")],
            [InlineKeyboardButton("🏠 Về menu", callback_data="home")],
        ])
        if os.path.isfile(QR_FILE):
            with open(QR_FILE, "rb") as photo:
                await query.message.reply_photo(photo=photo, caption=caption, reply_markup=keyboard)
        else:
            await query.message.reply_text(caption + f"\n⚠️ Chưa tìm thấy file {QR_FILE} trên hosting.", reply_markup=keyboard)

    elif data == "deposit_sent":
        request_id = context.user_data.get("deposit_request_id")
        req = deposits.get(request_id) if request_id else None
        if not req or req.get("status") != "waiting_transfer":
            await query.edit_message_text(
                "⚠️ Không tìm thấy yêu cầu nạp đang chờ. Vui lòng chọn mệnh giá và tạo yêu cầu mới.",
                reply_markup=menu(uid),
            )
            return
        req["status"] = "pending"
        req["submitted"] = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        save(DEPOSIT_FILE, deposits)
        amount = int(req["amount"])
        transfer_code = req["transfer_code"]
        confirmation_text = (
            "⏳ ĐÃ GHI NHẬN CHUYỂN KHOẢN\n"
            f"📝 Nội dung: {transfer_code}\n"
            f"💵 Số tiền: {fmt(amount)}đ\n"
            "Admin sẽ kiểm tra và duyệt tiền trong ít phút.\n"
            f"Sau 5–10 phút chưa thấy cộng tiền thì nhắn CSKH kèm mã {transfer_code} nhé."
        )
        confirmation_keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("💬 CSKH", url=SUPPORT)],
            [InlineKeyboardButton("🏠 Menu", callback_data="home")],
        ])
        # QR được gửi dưới dạng ảnh nên phải sửa caption, không phải text.
        if query.message.photo:
            await query.edit_message_caption(
                caption=confirmation_text,
                reply_markup=confirmation_keyboard,
            )
        else:
            await query.edit_message_text(
                text=confirmation_text,
                reply_markup=confirmation_keyboard,
            )
        if ADMIN:
            admin_keyboard = InlineKeyboardMarkup([[
                InlineKeyboardButton("✅ Duyệt cộng tiền", callback_data=f"depapprove_{request_id}"),
                InlineKeyboardButton("❌ Từ chối", callback_data=f"depreject_{request_id}"),
            ]])
            await context.bot.send_message(
                chat_id=ADMIN,
                text=(
                    f"💳 YÊU CẦU NẠP TIỀN #{request_id}\n"
                    f"👤 User: {x.get('name', 'User')} (@{x.get('username', '')})\n"
                    f"🆔 ID: {uid}\n"
                    f"💵 Số tiền: {fmt(amount)}đ\n"
                    f"📝 Nội dung CK: {transfer_code}\n"
                    "⚠️ Kiểm tra giao dịch ngân hàng trước khi duyệt."
                ),
                reply_markup=admin_keyboard,
            )

    elif data.startswith("depapprove_") or data.startswith("depreject_"):
        if query.from_user.id != ADMIN:
            await query.answer("Bạn không có quyền thực hiện.", show_alert=True)
            return
        approve = data.startswith("depapprove_")
        request_id = data.split("_", 1)[1]
        req = deposits.get(request_id)
        if not req or req.get("status") != "pending":
            await query.answer("Yêu cầu không tồn tại hoặc đã được xử lý.", show_alert=True)
            return
        target = str(req["user_id"])
        amount = int(req["amount"])
        if approve:
            if target not in users:
                await query.answer("Không tìm thấy tài khoản người dùng.", show_alert=True)
                return
            users[target]["points"] = int(users[target].get("points", 0)) + amount
            users[target]["deposited_total"] = int(users[target].get("deposited_total", 0)) + amount
            save(USER_FILE, users)
            req["status"] = "approved"
            result_text = (
                f"✅ NẠP TIỀN THÀNH CÔNG\n"
                f"💵 Số tiền: {fmt(amount)}đ đã được cộng vào tài khoản.\n"
                f"💎 Số dư hiện tại: {fmt(users[target]['points'])}đ"
            )
            admin_text = f"✅ Đã duyệt nạp {fmt(amount)}đ cho user {target}."
        else:
            req["status"] = "rejected"
            result_text = (
                f"❌ YÊU CẦU NẠP TIỀN BỊ TỪ CHỐI\n"
                f"📝 Mã nạp: {req.get('transfer_code', request_id)}\n"
                "Vui lòng kiểm tra lại giao dịch hoặc liên hệ CSKH."
            )
            admin_text = f"❌ Đã từ chối yêu cầu nạp của user {target}."
        req["processed"] = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        req["processed_by"] = str(query.from_user.id)
        save(DEPOSIT_FILE, deposits)
        await context.bot.send_message(chat_id=int(target), text=result_text)
        await query.edit_message_text(admin_text)

    elif data == "withdraw_info":
        await query.edit_message_text(
            "💰 RÚT TIỀN\n"
            "🏦 Rút tiền bằng lệnh:\n/rut số_tiền | ngân_hàng | số_tài_khoản | tên_chủ_tài_khoản\n"
            "Ví dụ:\n/rut 200000 | MB Bank | 0123456789 | NGUYEN VAN A\n"
            "⚠️ Điều kiện rút:\n"
            "• Nạp tối thiểu: 20.000đ\n"
            "• Rút tối thiểu: 100.000đ\n"
            "• Cược tối thiểu: 3 vòng\n"
            "• Tổng cược hợp lệ tối thiểu: 150.000đ\n"
            "Liên hệ: @mavcna88",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Menu", callback_data="home")]])
        )

    elif data == "enter":
        context.user_data["wait_code"] = True
        await query.edit_message_text(
            "🎁 Gửi mã code ở tin nhắn tiếp theo. Mỗi tài khoản dùng mỗi mã một lần.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Menu", callback_data="home")]]),
        )

    elif data == "account":
        await query.edit_message_text(
            f"👤 TÀI KHOẢN\nID: {uid}\n💎 Tiền: {fmt(x['points'])}\n🎁 Code đã dùng: {len(x['used_codes'])}",
            reply_markup=menu(uid),
        )

    elif data == "history":
        rows = x["history"]
        lines = [f"{r['time']} | {r['choice']} | {r.get('result', '')} | {fmt(r['gain'])}" for r in rows]
        await query.edit_message_text("📜 LỊCH SỬ \n" + ("\n".join(lines) if lines else "Chưa có lượt chơi."), reply_markup=menu(uid))

    elif data == "home":
        pending.pop(uid, None)
        context.user_data["waiting_custom_bet"] = False
        context.user_data.pop("custom_bet", None)
        await query.edit_message_text(f"🎲 TÀI XỈU THẦN TỐC 789CLUB · VND\n💎 Số dư: {fmt(x['points'])} VND", reply_markup=menu(uid))


def main():
    if not TOKEN:
        raise RuntimeError("Thiếu BOT_TOKEN")
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("users", users_cmd))
    app.add_handler(CommandHandler("thongbao", thongbao))
    app.add_handler(CommandHandler("addpoints", addpoints))
    app.add_handler(CommandHandler("addcode", addcode))
    app.add_handler(CommandHandler("delcode", delcode))
    app.add_handler(CommandHandler("listcode", listcode))
    app.add_handler(CommandHandler("usecode", usecode))
    app.add_handler(CommandHandler("autowin", autowin))
    app.add_handler(CommandHandler("rut", rut))
    app.add_handler(CommandHandler("congnap", congnap))
    app.add_handler(CommandHandler("duyetrut", duyetrut))
    app.add_handler(CommandHandler("tuchoirut", tuchoirut))
    app.add_handler(CallbackQueryHandler(callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    app.run_polling()


if __name__ == "__main__":
    main()
