import os
import json
import random
import re
import html
import asyncio
import logging
from datetime import datetime
from uuid import uuid4
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, ContextTypes, filters

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("789club_bot")

TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN = int(os.getenv("ADMIN_ID", "0") or 0)
SUPPORT = "https://t.me/hotrotx789clubx"
USER_FILE = "users.json"
CODE_FILE = "codes.json"
QR_FILE = "QR_VietQR.png"
BANNER_FILE = "789club_banner.png"
WITHDRAW_FILE = "withdrawals.json"
DEPOSIT_FILE = "deposits.json"
REFERRAL_REWARD = 10000
REFERRAL_MIN_DEPOSIT = 20000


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


def reward_referrer_if_qualified(invitee_uid):
    """Pay the inviter once after the invitee's verified deposits reach 20,000đ."""
    invitee = users.get(str(invitee_uid), {})
    referrer_uid = str(invitee.get("referred_by", ""))
    if not referrer_uid or referrer_uid == str(invitee_uid):
        return None
    if invitee.get("referral_rewarded", False):
        return None
    if int(invitee.get("deposited_total", 0)) < REFERRAL_MIN_DEPOSIT:
        return None
    referrer = users.get(referrer_uid)
    if not referrer:
        return None
    referrer["points"] = int(referrer.get("points", 0)) + REFERRAL_REWARD
    referrer["referral_earned"] = int(referrer.get("referral_earned", 0)) + REFERRAL_REWARD
    referrer["referral_success"] = int(referrer.get("referral_success", 0)) + 1
    invitee["referral_rewarded"] = True
    save(USER_FILE, users)
    return referrer_uid


async def send_referral_page(message, tg_user, bot):
    uid = str(tg_user.id)
    me = await bot.get_me()
    referral_link = f"https://t.me/{me.username}?start=ref_{uid}"
    invited = sum(1 for value in users.values() if str(value.get("referred_by", "")) == uid)
    user_data = users.get(uid, {})
    earned = int(user_data.get("referral_earned", 0))
    await message.reply_text(
        "🎁 GIỚI THIỆU BẠN BÈ\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Mời bạn bè tham gia bằng link riêng của bạn.\n\n"
        f"🔗 Link giới thiệu:\n{referral_link}\n\n"
        f"👥 Bạn bè đã tham gia: {invited}\n"
        f"✅ Lượt giới thiệu nhận thưởng: {int(user_data.get('referral_success', 0))}\n"
        f"💰 Tổng thưởng đã nhận: {fmt(earned)}đ\n\n"
        f"🎁 Mức thưởng: {fmt(REFERRAL_REWARD)}đ/người\n"
        f"💳 Điều kiện: Bạn bè cần nạp đã được Admin xác nhận đủ {fmt(REFERRAL_MIN_DEPOSIT)}đ.\n"
        "⚠️ Mỗi tài khoản chỉ được tính thưởng một lần; tự giới thiệu không hợp lệ."
    )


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
        "🔒 ĐÃ KHÓA CHƠI" if locked else "🎮 Chơi Game",
        callback_data="game_locked" if locked else "play",
    )
    return InlineKeyboardMarkup([
        [play_button],
        [InlineKeyboardButton("🎁 Nhập code", callback_data="enter")],
        [InlineKeyboardButton("💎 Nạp Tiền ", callback_data="topup"), InlineKeyboardButton("💰 Rút Tiền", callback_data="withdraw_info")],
        [InlineKeyboardButton("👤 Tài khoản", callback_data="account"), InlineKeyboardButton("📜 Lịch sử", callback_data="history")],
        [InlineKeyboardButton("🎁 Giới thiệu bạn bè", callback_data="referral")],
        [InlineKeyboardButton(
            "📣 KÊNH THÔNG BÁO RÚT TIỀN",
            url="https://t.me/khuyenmai100knha",
            api_kwargs={"icon_custom_emoji_id": "5213391561999526028"},
        )],
        [InlineKeyboardButton("💬 CSKH", url=SUPPORT)],
    ])


def customer_reply_keyboard(uid=None):
    locked = bool(users.get(str(uid), {}).get("game_locked", False)) if uid is not None else False
    play_label = "🔒 ĐÃ KHÓA CHƠI" if locked else "🎲 Chơi Game"
    return ReplyKeyboardMarkup(
        [[play_label, "💰 Nạp tiền"],
         ["💸 Rút tiền", "👤 Tài khoản"],
         ["🎁 Nhập code", "💬 Hỗ trợ"],
         ["🎁 Giới thiệu bạn bè"],
         ["📣 KÊNH THÔNG BÁO RÚT TIỀN"],
         ["🏠 Menu"]],
        resize_keyboard=True,
        is_persistent=True,
    )


def admin_reply_keyboard():
    return ReplyKeyboardMarkup(
        [["👥 /users", "📥 Duyệt nạp"],
         ["📤 Duyệt rút", "➕ Cộng tiền"],
         ["➖ Trừ tiền", "📢 Thông báo"],
         ["👑 Bảng ADMIN", "🏠 Menu "]],
        resize_keyboard=True,
        is_persistent=True,
    )


def admin_panel_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("👥 Danh sách /users", callback_data="adm_users")],
        [InlineKeyboardButton("📥 Yêu cầu nạp", callback_data="adm_deposits"), InlineKeyboardButton("📤 Yêu cầu rút", callback_data="adm_withdrawals")],
        [InlineKeyboardButton("➕ Cộng tiền", callback_data="adm_add"), InlineKeyboardButton("➖ Trừ tiền", callback_data="adm_sub")],
        [InlineKeyboardButton("📢 Hướng dẫn thông báo", callback_data="adm_broadcast")],
    ])


def roll_dice():
    return [random.randint(1, 6) for _ in range(3)]


def roll_for_choice(choice):
    # Luôn tung ngẫu nhiên; không ép kết quả theo cửa đã chọn.
    # Giữ tên hàm để tương thích với các phần code đang gọi nó.
    return roll_dice()


async def start(update, context):
    uid = str(update.effective_user.id)
    is_new_user = uid not in users
    x = get_user(update.effective_user)
    if is_new_user and context.args:
        referral_arg = context.args[0]
        if referral_arg.startswith("ref_"):
            referrer_uid = referral_arg[4:]
            if referrer_uid.isdigit() and referrer_uid != uid and referrer_uid in users:
                x["referred_by"] = referrer_uid
                save(USER_FILE, users)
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

    # Nội dung chào mừng được in đậm để hợp với banner xanh điện/chữ vàng.
    # Số dư vẫn lấy trực tiếp từ tài khoản, không ghi cố định trong ảnh.
    welcome_text = (
        "🎲 <b>TÀI XỈU THẦN TỐC 789CLUB</b>\n"
        "🎲 Chào mừng bạn đến với <b>789CLUB</b>!\n"
        f"💰 <b>Số dư tài khoản: {fmt(x['points'])}đ</b>\n"
        "\n💸 Rút tiền: nạp tối thiểu <b>20.000đ</b>, cược tối thiểu <b>3 vòng</b>."
    )
    customer_or_admin_keyboard = (
        admin_reply_keyboard() if update.effective_user.id == ADMIN
        else customer_reply_keyboard(update.effective_user.id)
    )
    if os.path.isfile(BANNER_FILE):
        with open(BANNER_FILE, "rb") as banner:
            await update.effective_message.reply_photo(
                photo=banner, caption=welcome_text, parse_mode="HTML",
                reply_markup=customer_or_admin_keyboard,
            )
    else:
        await update.effective_message.reply_text(
            welcome_text, parse_mode="HTML",
            reply_markup=customer_or_admin_keyboard,
        )
    if not already_claimed:
        confirmation = (
            "✅ ĐÃ NHẬP THÀNH CÔNG CODE TÂN THỦ: TANTHU789CLUB\n"
            "🎁 Bạn được cộng: 50.000 VND 🎉"
        )
    else:
        confirmation = "ℹ️ CODE TÂN THỦ TANTHU789CLUB ĐÃ ĐƯỢC NHẬN TRƯỚC ĐÓ."
    await update.effective_message.reply_text(confirmation)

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


async def admin_cmd(update, context):
    if update.effective_user.id != ADMIN:
        return
    await update.effective_message.reply_text(
        "👑 BẢNG ĐIỀU KHIỂN ADMIN\nChọn chức năng bên dưới:",
        reply_markup=admin_panel_keyboard(),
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


async def trutien(update, context):
    """Admin trừ tiền user và gửi thông báo kèm lý do."""
    if update.effective_user.id != ADMIN:
        return
    raw = update.effective_message.text.partition(" ")[2].strip()
    try:
        left, reason = raw.split("|", 1)
        args = left.split()
        if len(args) != 2:
            raise ValueError
        target = str(int(args[0]))
        amount = int(args[1].replace(".", "").replace(",", ""))
        reason = reason.strip()
        if not reason:
            raise ValueError
    except ValueError:
        await update.effective_message.reply_text(
            "Cú pháp: /trutien USER_ID SO_TIEN | LY_DO\n"
            "Ví dụ: /trutien 123456789 50000 | Điều chỉnh số dư theo yêu cầu."
        )
        return
    if target not in users or amount <= 0:
        await update.effective_message.reply_text("Không tìm thấy user hoặc số tiền phải lớn hơn 0.")
        return
    balance = int(users[target].get("points", 0))
    if amount > balance:
        await update.effective_message.reply_text(f"Số dư không đủ. Hiện tại user có {fmt(balance)}đ.")
        return
    users[target]["points"] = balance - amount
    save(USER_FILE, users)
    new_balance = users[target]["points"]
    await context.bot.send_message(
        chat_id=int(target),
        text=("⚠️ THÔNG BÁO ĐIỀU CHỈNH SỐ DƯ\n"
              f"💸 Số tiền bị trừ: {fmt(amount)}đ\n"
              f"📝 Lý do: {reason}\n"
              f"💎 Số dư hiện tại: {fmt(new_balance)}đ")
    )
    await update.effective_message.reply_text(
        f"✅ Đã trừ {fmt(amount)}đ của user {target}.\nLý do: {reason}\nSố dư mới: {fmt(new_balance)}đ."
    )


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
            "Liên hệ: @hotrotx789clubx"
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


async def ask_withdraw_amount(message, context):
    context.user_data["waiting_withdraw_amount"] = True
    await message.reply_text("💸 Nhập số tiền bạn muốn rút (tối thiểu 100.000đ):")


async def validate_withdraw_amount(message, user, amount):
    x = get_user(user)
    if amount < 100000:
        await message.reply_text("❌ Số tiền rút tối thiểu là 100.000đ.")
        return False
    if int(x.get("deposited_total", 0)) < 20000:
        await message.reply_text("⚠️ Bạn cần nạp tối thiểu 20.000đ để rút tiền.")
        return False
    if int(x.get("bet_rounds", 0)) < 3:
        await message.reply_text("❌ Bạn cần cược tối thiểu 3 vòng.")
        return False
    if int(x.get("valid_turnover", 0)) < 150000:
        await message.reply_text("❌ Tổng cược hợp lệ cần đạt tối thiểu 150.000đ.")
        return False
    if int(x.get("points", 0)) < amount:
        await message.reply_text(f"❌ Số dư không đủ. Số dư hiện tại: {fmt(x['points'])} VND.")
        return False
    return True


async def create_confirmed_withdrawal(query, context, uid, x):
    amount = int(context.user_data.get("withdraw_amount", 0))
    bank = str(x.get("bank_name", "")).strip()
    account = str(x.get("bank_account", "")).strip()
    owner = str(x.get("bank_owner", "")).strip()
    if not bank or not account or not owner or amount < 100000:
        await query.edit_message_text("⚠️ Thông tin rút tiền chưa đầy đủ. Vui lòng bấm Rút tiền và thực hiện lại.", reply_markup=menu(uid))
        return
    if not await validate_withdraw_amount(query.message, query.from_user, amount):
        return
    request_id = str(int(datetime.now().timestamp() * 1000))
    x["points"] = int(x.get("points", 0)) - amount
    withdrawals[request_id] = {
        "user_id": uid, "amount": amount, "bank": bank,
        "account": account, "owner": owner,
        "status": "pending", "created": datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    }
    save(USER_FILE, users)
    save(WITHDRAW_FILE, withdrawals)
    context.user_data.pop("withdraw_amount", None)
    await query.edit_message_text(
        "✅ ĐƠN RÚT CỦA BẠN ĐÃ ĐƯỢC GỬI ĐI\n"
        f"🆔 Mã GD: #{request_id}\n"
        f"💸 Số tiền: {fmt(amount)}VND\n"
        f"🏦STK: {bank} - {account} ({owner})\n\n"
        "🕐 Các đơn rút tiền trên 1.000.000 sẽ được xử lý từ 8:00 – 22:00 hằng ngày."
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
    referrer_uid = reward_referrer_if_qualified(target)
    save(USER_FILE, users)
    if referrer_uid:
        try:
            await context.bot.send_message(
                chat_id=int(referrer_uid),
                text=f"🎉 BẠN NHẬN ĐƯỢC THƯỞNG GIỚI THIỆU!\n🎁 Tiền thưởng: {fmt(REFERRAL_REWARD)}đ\n💎 Số dư mới: {fmt(users[referrer_uid]['points'])}đ"
            )
        except Exception:
            logger.exception("Không gửi được thông báo thưởng giới thiệu cho %s", referrer_uid)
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
    await context.bot.send_message(
        chat_id=int(req["user_id"]),
        text=("✅ Rút tiền thành công!\n\n"
              f"Mã GD: #{context.args[0]}\n"
              f"Số tiền: {fmt(req['amount'])}đ\n"
              f"STK: {req.get('bank', '')} - {req.get('account', '')} ({req.get('owner', '')})\n"
              "Tiền đã chuyển vào tài khoản của bạn.")
    )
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
    context.user_data["reject_withdraw_request_id"] = context.args[0]
    await update.effective_message.reply_text(
        f"Nhập lý do từ chối yêu cầu rút #{context.args[0]} ở tin nhắn tiếp theo:"
    )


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


async def create_deposit_request(message, context, uid, amount):
    request_id = uuid4().hex[:10].upper()
    transfer_code = "NAP" + str(random.randint(100000, 999999))
    while any(d.get("transfer_code") == transfer_code for d in deposits.values()):
        transfer_code = "NAP" + str(random.randint(100000, 999999))
    deposits[request_id] = {
        "user_id": uid, "amount": amount, "transfer_code": transfer_code,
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
        "Sau khi chuyển khoản thành công, bấm nút bên dưới. BOT TỰ ĐỘNG CỘNG."
    )
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Tôi đã chuyển khoản", callback_data="deposit_sent")],
        [InlineKeyboardButton("⬅️ Chọn mệnh giá", callback_data="topup")],
        [InlineKeyboardButton("🏠 Về menu", callback_data="home")],
    ])
    if os.path.isfile(QR_FILE):
        with open(QR_FILE, "rb") as photo:
            await message.reply_photo(photo=photo, caption=caption, reply_markup=keyboard)
    else:
        await message.reply_text(caption + f"\n⚠️ Chưa tìm thấy file {QR_FILE} trên hosting.", reply_markup=keyboard)


async def text_handler(update, context):
    if not update.effective_message or not update.effective_message.text:
        return

    text = update.effective_message.text.strip()
    uid_text = str(update.effective_user.id)

    # Nút Menu gửi lại banner và nội dung chào mừng như lệnh /start.
    if text == "🏠 Menu":
        await start(update, context)
        return

    # Các nút menu cố định của khách hàng.
    if text in {"🎲 Chơi Game", "🔒 ĐÃ KHÓA CHƠI", "💰 Nạp tiền", "💸 Rút tiền", "👤 Tài khoản", "🎁 Nhập code", "💬 Hỗ trợ", "🎁 Giới thiệu bạn bè", "📣 KÊNH THÔNG BÁO RÚT TIỀN"}:
        if text == "📣 KÊNH THÔNG BÁO RÚT TIỀN":
            await update.effective_message.reply_text(
                "📣 Bấm nút bên dưới để vào Kênh Thông Báo Rút Tiền:",
                reply_markup=InlineKeyboardMarkup([[
                    InlineKeyboardButton("📣 MỞ KÊNH THÔNG BÁO", url="https://t.me/khuyenmai100knha")
                ]]),
            )
        elif text in {"🎲 Chơi Game", "🔒 ĐÃ KHÓA CHƠI"}:
            user = get_user(update.effective_user)
            if user.get("game_locked", False):
                await update.effective_message.reply_text("🔒 ĐÃ KHÓA CHƠI. Vui lòng hoàn tất điều kiện mở khóa.", reply_markup=customer_reply_keyboard(update.effective_user.id))
                return
            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton("🔴 TÀI 11–18", callback_data="door_TÀI"), InlineKeyboardButton("🔵 XỈU 3–10", callback_data="door_XỈU")],
                [InlineKeyboardButton("⚪ CHẴN", callback_data="door_CHẴN"), InlineKeyboardButton("⚫ LẺ", callback_data="door_LẺ")],
            ])
            await update.effective_message.reply_text("🎲 CHỌN CỬA CHƠI:", reply_markup=keyboard)
        elif text == "💰 Nạp tiền":
            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton("10.000đ", callback_data="demoamt_10000"), InlineKeyboardButton("20.000đ", callback_data="demoamt_20000")],
                [InlineKeyboardButton("50.000đ", callback_data="demoamt_50000"), InlineKeyboardButton("100.000đ", callback_data="demoamt_100000")],
                [InlineKeyboardButton("200.000đ", callback_data="demoamt_200000"), InlineKeyboardButton("500.000đ", callback_data="demoamt_500000")],
                [InlineKeyboardButton("✏️ Nhập số tiền khác", callback_data="custom_deposit")],
            ])
            await update.effective_message.reply_text("💰 NẠP TIỀN\nChọn mệnh giá để tạo mã và xem QR:", reply_markup=keyboard)
        elif text == "💸 Rút tiền":
            user = get_user(update.effective_user)
            if user.get("bank_account") and user.get("bank_name") and user.get("bank_owner"):
                await update.effective_message.reply_text(
                    "🏦 TÀI KHOẢN NGÂN HÀNG ĐÃ LƯU\n"
                    f"STK: {user['bank_name']} - {user['bank_account']} ({user['bank_owner']})",
                    reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton("✅ Dùng tài khoản này", callback_data="withdraw_saved")],
                        [InlineKeyboardButton("✏️ Cập nhật tài khoản", callback_data="withdraw_edit")],
                    ])
                )
            else:
                context.user_data["waiting_bank_account"] = True
                await update.effective_message.reply_text("🏦 LIÊN KẾT NGÂN HÀNG\n1️⃣ Nhập số tài khoản:")
        elif text == "👤 Tài khoản":
            user = get_user(update.effective_user)
            await update.effective_message.reply_text(f"👤 TÀI KHOẢN\nID: {uid_text}\n💎 Số dư: {fmt(user['points'])} VND\n🎁 Code đã dùng: {len(user['used_codes'])}")
        elif text == "🎁 Nhập code":
            context.user_data["wait_code"] = True
            await update.effective_message.reply_text("🎁 Gửi mã code ở tin nhắn tiếp theo.")
        elif text == "🎁 Giới thiệu bạn bè":
            await send_referral_page(update.effective_message, update.effective_user, context.bot)
        else:
            await update.effective_message.reply_text("💬 CSKH: @hotrotx789clubx")
        return

    # Các nút mở bảng điều khiển admin.
    if update.effective_user.id == ADMIN:
        if text == "👑 Bảng ADMIN":
            await admin_cmd(update, context)
            return
        if text == "👥 /users":
            await users_cmd(update, context)
            return
        if text == "📥 Duyệt nạp":
            await update.effective_message.reply_text("👑 Chọn /admin để xem và xử lý yêu cầu nạp.", reply_markup=admin_panel_keyboard())
            return
        if text == "📤 Duyệt rút":
            await update.effective_message.reply_text("👑 Chọn /admin để xem và xử lý yêu cầu rút.", reply_markup=admin_panel_keyboard())
            return
        if text == "➕ Cộng tiền":
            context.user_data["admin_money_action"] = "add"
            await update.effective_message.reply_text("Nhập theo mẫu: USER_ID SO_TIEN\nVí dụ: 123456789 50000")
            return
        if text == "➖ Trừ tiền":
            context.user_data["admin_money_action"] = "sub"
            await update.effective_message.reply_text("Nhập theo mẫu: USER_ID SO_TIEN | LY_DO\nVí dụ: 123456789 50000 | Điều chỉnh số dư")
            return
        if text == "📢 Thông báo":
            await update.effective_message.reply_text("Dùng: /thongbao Nội dung thông báo")
            return
        if text == "🏠 Menu ":
            await update.effective_message.reply_text("Menu khách hàng đã bật.", reply_markup=customer_reply_keyboard(update.effective_user.id))
            return

    money_action = context.user_data.pop("admin_money_action", None) if update.effective_user.id == ADMIN else None
    if money_action:
        try:
            if money_action == "add":
                parts = text.split()
                if len(parts) != 2:
                    raise ValueError
                target, amount = str(int(parts[0])), int(parts[1].replace(".", "").replace(",", ""))
                if target not in users or amount <= 0:
                    raise ValueError
                users[target]["points"] = int(users[target].get("points", 0)) + amount
                save(USER_FILE, users)
                await context.bot.send_message(chat_id=int(target), text=f"🎉 ADMIN ĐÃ CỘNG {fmt(amount)}đ VÀO TÀI KHOẢN.\n💎 Số dư: {fmt(users[target]['points'])} VND")
                await update.effective_message.reply_text(f"✅ Đã cộng {fmt(amount)}đ cho {target}.")
            else:
                left, reason = text.split("|", 1)
                parts = left.split()
                if len(parts) != 2:
                    raise ValueError
                target, amount = str(int(parts[0])), int(parts[1].replace(".", "").replace(",", ""))
                reason = reason.strip()
                if target not in users or amount <= 0 or not reason:
                    raise ValueError
                balance = int(users[target].get("points", 0))
                if amount > balance:
                    await update.effective_message.reply_text(f"Số dư không đủ, hiện có {fmt(balance)}đ.")
                    return
                users[target]["points"] = balance - amount
                save(USER_FILE, users)
                await context.bot.send_message(chat_id=int(target), text=f"⚠️ THÔNG BÁO TRỪ TIỀN\n💸 Số tiền: {fmt(amount)}đ\n📝 Lý do: {reason}\n💎 Số dư: {fmt(users[target]['points'])} VND")
                await update.effective_message.reply_text(f"✅ Đã trừ {fmt(amount)}đ của {target}. Lý do: {reason}")
        except (ValueError, TypeError):
            await update.effective_message.reply_text("Sai định dạng hoặc không tìm thấy khách. Hãy bấm nút thao tác lại và nhập đúng mẫu.")
        return

    # Admin nhập lý do từ chối nạp/rút ở tin nhắn kế tiếp.
    if update.effective_user.id == ADMIN:
        reason = update.effective_message.text.strip()
        withdraw_id = context.user_data.pop("reject_withdraw_request_id", None)
        deposit_id = context.user_data.pop("reject_deposit_request_id", None)
        if withdraw_id or deposit_id:
            if len(reason) < 2:
                await update.effective_message.reply_text("Lý do quá ngắn. Vui lòng nhập lại lý do từ chối.")
                if withdraw_id:
                    context.user_data["reject_withdraw_request_id"] = withdraw_id
                if deposit_id:
                    context.user_data["reject_deposit_request_id"] = deposit_id
                return
            if withdraw_id:
                req = withdrawals.get(withdraw_id)
                if not req or req.get("status") != "pending":
                    await update.effective_message.reply_text("Yêu cầu rút không tồn tại hoặc đã được xử lý.")
                    return
                req["status"] = "rejected"
                req["reason"] = reason
                req["processed"] = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
                target = str(req["user_id"])
                if target in users:
                    users[target]["points"] = int(users[target].get("points", 0)) + int(req["amount"])
                    save(USER_FILE, users)
                    balance_text = f"\n💎 Số dư hiện tại: {fmt(users[target]['points'])}đ"
                else:
                    balance_text = ""
                save(WITHDRAW_FILE, withdrawals)
                await context.bot.send_message(
                    chat_id=int(target),
                    text=("❌ Rút tiền thất bại!\n\n"
                          f"Mã GD: #{withdraw_id}\n"
                          f"Số tiền: {fmt(req['amount'])}đ\n"
                          f"STK: {req.get('bank', '')} - {req.get('account', '')} ({req.get('owner', '')})\n"
                          f"Lý do: {reason}\n"
                          f"💰 Số tiền đã được hoàn lại.{balance_text}")
                )
                await update.effective_message.reply_text("Đã từ chối yêu cầu rút, hoàn tiền và gửi lý do cho khách.")
                return
            if deposit_id:
                req = deposits.get(deposit_id)
                if not req or req.get("status") != "pending":
                    await update.effective_message.reply_text("Yêu cầu nạp không tồn tại hoặc đã được xử lý.")
                    return
                req["status"] = "rejected"
                req["reason"] = reason
                req["processed"] = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
                req["processed_by"] = str(update.effective_user.id)
                save(DEPOSIT_FILE, deposits)
                target = str(req["user_id"])
                await context.bot.send_message(
                    chat_id=int(target),
                    text=("❌ YÊU CẦU NẠP TIỀN BỊ TỪ CHỐI\n"
                          f"📝 Mã nạp: {req.get('transfer_code', deposit_id)}\n"
                          f"💬 Lý do: {reason}\n"
                          "Vui lòng kiểm tra lại giao dịch hoặc liên hệ CSKH.")
                )
                await update.effective_message.reply_text("Đã từ chối yêu cầu nạp và gửi lý do cho khách.")
                return

    if context.user_data.get("waiting_bank_account"):
        account = text.strip()
        if not account.isdigit() or len(account) < 5 or len(account) > 30:
            await update.effective_message.reply_text("❌ Số tài khoản chưa hợp lệ. Vui lòng nhập lại:")
            return
        context.user_data["new_bank_account"] = account
        context.user_data["waiting_bank_account"] = False
        context.user_data["waiting_bank_name"] = True
        await update.effective_message.reply_text("2️⃣ Nhập tên ngân hàng:")
        return

    if context.user_data.get("waiting_bank_name"):
        bank = text.strip()
        if len(bank) < 2 or len(bank) > 60:
            await update.effective_message.reply_text("❌ Tên ngân hàng chưa hợp lệ. Vui lòng nhập lại:")
            return
        context.user_data["new_bank_name"] = bank
        context.user_data["waiting_bank_name"] = False
        context.user_data["waiting_bank_owner"] = True
        await update.effective_message.reply_text("3️⃣ Nhập họ và tên chủ tài khoản:")
        return

    if context.user_data.get("waiting_bank_owner"):
        owner = text.strip()
        if len(owner) < 3 or len(owner) > 80:
            await update.effective_message.reply_text("❌ Họ tên chưa hợp lệ. Vui lòng nhập lại:")
            return
        user = get_user(update.effective_user)
        user["bank_account"] = context.user_data.pop("new_bank_account")
        user["bank_name"] = context.user_data.pop("new_bank_name")
        user["bank_owner"] = owner
        save(USER_FILE, users)
        context.user_data["waiting_bank_owner"] = False
        await update.effective_message.reply_text(
            "✅ ĐÃ LƯU TÀI KHOẢN NGÂN HÀNG\n"
            f"🏦 {user['bank_name']} - {user['bank_account']} ({user['bank_owner']})"
        )
        await ask_withdraw_amount(update.effective_message, context)
        return

    if context.user_data.get("waiting_withdraw_amount"):
        raw_amount = re.sub(r"[.,\s]", "", text)
        if not raw_amount.isdigit():
            await update.effective_message.reply_text("❌ Vui lòng nhập số tiền bằng chữ số. Ví dụ: 200000")
            return
        amount = int(raw_amount)
        if not await validate_withdraw_amount(update.effective_message, update.effective_user, amount):
            return
        context.user_data["waiting_withdraw_amount"] = False
        context.user_data["withdraw_amount"] = amount
        user = get_user(update.effective_user)
        await update.effective_message.reply_text(
            "🔐 XÁC NHẬN RÚT TIỀN\n"
            f"💸 Số tiền: {fmt(amount)}VND PHÍ 0VND\n"
            f"🏦STK: {user['bank_name']} - {user['bank_account']} ({user['bank_owner']})\n\n"
            "👆 NẾU ĐÃ CHÍNH XÁC ẤN < ✅ XÁC NHẬN > BÊN DƯỚI",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("✅ XÁC NHẬN", callback_data="withdraw_confirm")], [InlineKeyboardButton("❌ HỦY", callback_data="withdraw_cancel")]])
        )
        return

    if context.user_data.get("waiting_custom_deposit"):
        raw_amount = re.sub(r"[.,\s]", "", text)
        if not raw_amount.isdigit():
            await update.effective_message.reply_text("❌ Vui lòng nhập số tiền bằng chữ số. Ví dụ: 75000")
            return
        amount = int(raw_amount)
        if amount < 20000:
            await update.effective_message.reply_text("❌ Số tiền nạp tối thiểu là 20.000đ. Vui lòng nhập lại:")
            return
        context.user_data["waiting_custom_deposit"] = False
        await create_deposit_request(update.effective_message, context, str(update.effective_user.id), amount)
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
    # Lệnh cũ được giữ để không làm hỏng menu/lệnh đã lưu,
    # nhưng không cho phép ép kết quả trong trò chơi có tiền.
    if update.effective_user.id != ADMIN:
        return
    await update.effective_message.reply_text(
        "⚠️ Chế độ ép kết quả đã được vô hiệu hóa. Mỗi lượt đều tung xúc xắc ngẫu nhiên."
    )


async def run_game_round(query, context, uid, x, choice, bet):
    """Xử lý ván chơi nền; lỗi trang trí không được chặn kết quả."""
    try:
        countdown = random.randint(10, 30)
        for remaining in range(countdown, 0, -1):
            try:
                await query.edit_message_text(
                    f"🎲  Bot Đang tung xúc xắc và tính kết quả...\n"
                    f"⏳ Vui lòng chờ: {remaining} giây"
                )
            except Exception:
                # Telegram báo message is not modified / timeout thì vẫn tiếp tục đếm.
                logger.debug("Không cập nhật được đồng hồ đếm ngược của user %s", uid, exc_info=True)
            await asyncio.sleep(1)

        # DEMO: xác suất thắng mục tiêu 95% cho lựa chọn của người chơi.
        # Chỉ thay cách chọn bộ xúc xắc; các phần xử lý khác giữ nguyên.
        all_dice = [
            (a, b, c)
            for a in range(1, 7)
            for b in range(1, 7)
            for c in range(1, 7)
        ]

        def matches_choice(d):
            t = sum(d)
            side_result = "TÀI" if t >= 11 else "XỈU"
            parity_result = "CHẴN" if t % 2 == 0 else "LẺ"
            return side_result == choice if choice in ("TÀI", "XỈU") else parity_result == choice

        winning_dice = [d for d in all_dice if matches_choice(d)]
        losing_dice = [d for d in all_dice if not matches_choice(d)]
        dice = list(random.choice(winning_dice if random.random() < 0.95 else losing_dice))

        # Gửi 3 sticker tương ứng với mặt xúc xắc (6 sticker đầu của botsproject_dice).
        # Nếu Telegram lỗi sticker, vẫn tiếp tục gửi kết quả bằng tin nhắn.
        try:
            sticker_ids = await get_dice_sticker_ids(context.bot)
            if len(sticker_ids) >= 6:
                for face in dice:
                    try:
                        await context.bot.send_sticker(
                            chat_id=query.message.chat_id,
                            sticker=sticker_ids[face - 1],
                            connect_timeout=8,
                            read_timeout=12,
                            write_timeout=12,
                            pool_timeout=8,
                        )
                    except Exception:
                        logger.exception("Không gửi được sticker xúc xắc mặt %s cho user %s", face, uid)
        except Exception:
            logger.exception("Không lấy được sticker set %s", DICE_STICKER_SET)

        total = sum(dice)
        parity = "CHẴN" if total % 2 == 0 else "LẺ"
        side = "TÀI" if total >= 11 else "XỈU"
        won = (choice == side) if choice in ("TÀI", "XỈU") else (choice == parity)

        x["points"] = int(x.get("points", 0)) - bet
        x["bet_rounds"] = int(x.get("bet_rounds", 0)) + 1
        x["valid_turnover"] = int(x.get("valid_turnover", 0)) + bet

        round_number = int(round_state.get("next_round", 500000))
        round_state["next_round"] = round_number + 1
        save(ROUND_FILE, round_state)

        returned = int(bet * 1.95) if won else 0
        net = returned - bet
        x["points"] += returned
        if won:
            x["wins"] = int(x.get("wins", 0)) + 1

        notify_500k = (
            int(x["points"]) > 500000
            and not x.get("notified_500k", False)
        )
        if notify_500k:
            x["notified_500k"] = True
            x["game_locked"] = True
            pending.pop(uid, None)

        symbols = {1: "⚀", 2: "⚁", 3: "⚂", 4: "⚃", 5: "⚄", 6: "⚅"}
        result_label = "THẮNG" if won else "THUA"
        signed_net = f"+{fmt(net)}" if net >= 0 else f"-{fmt(abs(net))}"
        x.setdefault("history", []).insert(0, {
            "time": datetime.now().strftime("%d/%m %H:%M"),
            "choice": choice,
            "bet": bet,
            "gain": net,
            "result": result_label,
        })
        x["history"] = x["history"][:20]
        save(USER_FILE, users)

        result_text = (
            "🎲 <b>TÀI XỈU THẦN TỐC 789CLUB</b>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "🏆 <b>KẾT QUẢ PHIÊN GAME</b>\n"
            f"🆔 MÃ PHIÊN: <b>#{round_number}</b>\n\n"
            "🎲 <b>KẾT QUẢ XÚC XẮC</b>\n"
            f"<b>{'   '.join(symbols[n] for n in dice)}</b>\n"
            f"🔢 TỔNG ĐIỂM: <b>{total}</b>\n"
            f"➡️ KẾT QUẢ: <b>{side} ({total}) · {parity}</b>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "📊 <b>THÔNG TIN CƯỢC</b>\n"
            f"🎯 CỬA ĐÃ CHỌN: <b>{choice}</b>\n"
            f"💵 TIỀN CƯỢC: <b>{fmt(bet)}đ</b>\n"
            f"{'✅' if won else '❌'} TRẠNG THÁI: <b>{result_label}</b>\n"
            f"{'💰 TIỀN THẮNG' if won else '💸 TIỀN LỜI/LỖ'}: <b>{signed_net}đ</b>\n"
            f"💎 SỐ DƯ HIỆN TẠI: <b>{fmt(x['points'])}đ</b>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "⏳ <b>VÁN ĐÃ KẾT THÚC</b>"
        )

        # Gửi kết quả trước; không chờ lấy/gửi sticker.
        try:
            await query.message.delete()
        except Exception:
            logger.info("Không xóa được tin nhắn trạng thái của user %s", uid)

        await context.bot.send_message(
            chat_id=query.message.chat_id,
            text=result_text,
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔒 ĐÃ KHÓA CHƠI" if x.get("game_locked", False) else "🔁 Ván Mới", callback_data="game_locked" if x.get("game_locked", False) else "play")],
                [InlineKeyboardButton("🏠 Menu", callback_data="home")],
            ]),
            connect_timeout=10,
            read_timeout=20,
            write_timeout=20,
            pool_timeout=10,
        )

        if notify_500k:
            try:
                await context.bot.send_message(
                    chat_id=query.message.chat_id,
                    text=(
                        "🎉 CHÚC MỪNG BẠN ĐỦ ĐIỀU KIỆN RÚT CODE TÂN THỦ!\n"
                        "💎 Số dư tài khoản đã đạt trên 500.000đ.\n"
                        "🔥 Tài khoản sẽ mở khóa chức năng chơi sau khi rút tiền. Vui lòng rút tiền."
                    ),
                    reply_markup=customer_reply_keyboard(uid),
                    connect_timeout=10,
                    read_timeout=20,
                    write_timeout=20,
                    pool_timeout=10,
                )
            except Exception:
                logger.exception("Không gửi được thông báo mốc số dư cho user %s", uid)

    except Exception:
        logger.exception("Lỗi khi xử lý lượt chơi của user %s", uid)
        try:
            await context.bot.send_message(
                chat_id=query.message.chat_id,
                text="⚠️ Lượt chơi gặp lỗi khi xử lý. Vui lòng liên hệ hỗ trợ để kiểm tra số dư trước khi chơi tiếp.",
                connect_timeout=10,
                read_timeout=20,
                write_timeout=20,
                pool_timeout=10,
            )
        except Exception:
            logger.exception("Không thể gửi thông báo lỗi cho user %s", uid)
    finally:
        processing.discard(uid)


async def error_handler(update, context):
    """Ghi lại lỗi handler để xem trong Railway Deploy Logs."""
    error = context.error
    if error is not None:
        logger.error(
            "Lỗi khi xử lý update: %s",
            error,
            exc_info=(type(error), error, error.__traceback__),
        )
    else:
        logger.error("Lỗi không xác định khi xử lý update.")


async def callback(update, context):
    query = update.callback_query
    await query.answer()
    x = get_user(query.from_user)
    uid = str(query.from_user.id)
    data = query.data

    if data.startswith("adm_") or data.startswith("wapprove_") or data.startswith("wreject_"):
        if query.from_user.id != ADMIN:
            await query.answer("Bạn không có quyền thực hiện.", show_alert=True)
            return
        if data == "adm_users":
            await users_cmd(update, context)
            return
        if data == "adm_deposits":
            rows = [(rid, req) for rid, req in deposits.items() if req.get("status") == "pending"]
            if not rows:
                await query.edit_message_text("📥 Không có yêu cầu nạp đang chờ.", reply_markup=admin_panel_keyboard())
                return
            buttons = []
            for rid, req in rows[:30]:
                buttons.append([InlineKeyboardButton(f"Duyệt nạp {fmt(req.get('amount', 0))}đ · {rid[:8]}", callback_data=f"depapprove_{rid}"), InlineKeyboardButton("Từ chối", callback_data=f"depreject_{rid}")])
            buttons.append([InlineKeyboardButton("⬅️ Bảng ADMIN", callback_data="adm_back")])
            await query.edit_message_text("📥 CÁC YÊU CẦU NẠP ĐANG CHỜ:", reply_markup=InlineKeyboardMarkup(buttons))
            return
        if data == "adm_withdrawals":
            rows = [(rid, req) for rid, req in withdrawals.items() if req.get("status") == "pending"]
            if not rows:
                await query.edit_message_text("📤 Không có yêu cầu rút đang chờ.", reply_markup=admin_panel_keyboard())
                return
            buttons = []
            for rid, req in rows[:30]:
                buttons.append([InlineKeyboardButton(f"Duyệt rút {fmt(req.get('amount', 0))}đ · {rid[-6:]}", callback_data=f"wapprove_{rid}"), InlineKeyboardButton("Từ chối", callback_data=f"wreject_{rid}")])
            buttons.append([InlineKeyboardButton("⬅️ Bảng ADMIN", callback_data="adm_back")])
            await query.edit_message_text("📤 CÁC YÊU CẦU RÚT ĐANG CHỜ:", reply_markup=InlineKeyboardMarkup(buttons))
            return
        if data == "adm_add":
            context.user_data["admin_money_action"] = "add"
            await query.message.reply_text("➕ Nhập: USER_ID SO_TIEN\nVí dụ: 123456789 50000")
            return
        if data == "adm_sub":
            context.user_data["admin_money_action"] = "sub"
            await query.message.reply_text("➖ Nhập: USER_ID SO_TIEN | LY_DO\nVí dụ: 123456789 50000 | Điều chỉnh số dư")
            return
        if data == "adm_broadcast":
            await query.message.reply_text("Dùng lệnh: /thongbao Nội dung thông báo")
            return
        if data == "adm_back":
            await query.edit_message_text("👑 BẢNG ĐIỀU KHIỂN ADMIN", reply_markup=admin_panel_keyboard())
            return
        if data.startswith("wapprove_"):
            rid = data[len("wapprove_"):]
            req = withdrawals.get(rid)
            if not req or req.get("status") != "pending":
                await query.answer("Yêu cầu không tồn tại hoặc đã xử lý.", show_alert=True)
                return
            req["status"] = "approved_paid"
            req["processed"] = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
            save(WITHDRAW_FILE, withdrawals)
            await context.bot.send_message(
                chat_id=int(req["user_id"]),
                text=("✅ Rút tiền thành công!\n\n"
                      f"Mã GD: #{rid}\n"
                      f"Số tiền: {fmt(req['amount'])}đ\n"
                      f"STK: {req.get('bank', '')} - {req.get('account', '')} ({req.get('owner', '')})\n"
                      "Tiền đã chuyển vào tài khoản của bạn.")
            )
            await query.edit_message_text("✅ Đã đánh dấu yêu cầu là đã thanh toán. Chỉ xác nhận sau khi chuyển khoản thực tế.", reply_markup=admin_panel_keyboard())
            return
        if data.startswith("wreject_"):
            rid = data[len("wreject_"):]
            req = withdrawals.get(rid)
            if not req or req.get("status") != "pending":
                await query.answer("Yêu cầu không tồn tại hoặc đã xử lý.", show_alert=True)
                return
            context.user_data["reject_withdraw_request_id"] = rid
            await query.message.reply_text(f"Nhập lý do từ chối yêu cầu rút #{rid} ở tin nhắn tiếp theo:")
            return

    if data == "game_locked":
        await query.answer("Đã đạt mốc 500.000đ. Vui lòng rút tiền.", show_alert=True)
        return

    if data == "play":
        if x.get("game_locked", False):
            await query.answer("Tài khoản đã đạt mốc 500.000đ. Vui lòng rút tiền.", show_alert=True)
            return
        pending.pop(uid, None)
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔴 TÀI 11–17", callback_data="door_TÀI"), InlineKeyboardButton("🔵 XỈU 4–10", callback_data="door_XỈU")],
            [InlineKeyboardButton("⚪ CHẴN", callback_data="door_CHẴN"), InlineKeyboardButton("⚫ LẺ", callback_data="door_LẺ")],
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
        await query.edit_message_text(f"🎯 Cửa: {pending[uid]}\n💎 Số dư: {fmt(x['points'])} VND\nChọn số tiền cược:", reply_markup=keyboard)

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
        # Đưa lượt chơi sang task nền; handler trả về ngay để bot tiếp tục nhận update.
        processing.add(uid)
        try:
            await query.edit_message_text("⏳ Đã nhận cược. Bot đang xử lý lượt chơi...")
        except Exception:
            pass
        context.application.create_task(
            run_game_round(query, context, uid, x, choice, bet),
            update=update,
        )

    elif data == "custom_deposit":
        context.user_data["waiting_custom_deposit"] = True
        await query.edit_message_text("✏️ NHẬP SỐ TIỀN MUỐN NẠP\nSố tiền tối thiểu 20.000đ. Ví dụ: 75000")

    elif data == "withdraw_edit":
        context.user_data["waiting_bank_account"] = True
        context.user_data["waiting_bank_name"] = False
        context.user_data["waiting_bank_owner"] = False
        await query.edit_message_text("🏦 LIÊN KẾT NGÂN HÀNG\n1️⃣ Nhập số tài khoản:")

    elif data == "withdraw_saved":
        await ask_withdraw_amount(query.message, context)
        await query.answer()

    elif data == "withdraw_cancel":
        context.user_data.pop("withdraw_amount", None)
        context.user_data["waiting_withdraw_amount"] = False
        await query.edit_message_text("Đã hủy yêu cầu rút tiền.", reply_markup=menu(uid))

    elif data == "withdraw_confirm":
        await create_confirmed_withdrawal(query, context, uid, x)

    elif data == "topup":
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("10.000đ ", callback_data="demoamt_10000"), InlineKeyboardButton("20.000đ", callback_data="demoamt_20000")],
            [InlineKeyboardButton("50.000đ ", callback_data="demoamt_50000"), InlineKeyboardButton("100.000đ", callback_data="demoamt_100000")],
            [InlineKeyboardButton("200.000đ ", callback_data="demoamt_200000"), InlineKeyboardButton("500.000đ", callback_data="demoamt_500000")],
            [InlineKeyboardButton("✏️ Nhập số tiền khác", callback_data="custom_deposit")],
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
        await create_deposit_request(query.message, context, uid, amount)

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
            referrer_uid = reward_referrer_if_qualified(target)
            users[target]["game_locked"] = False
            users[target]["notified_500k"] = False
            save(USER_FILE, users)
            req["status"] = "approved"
            result_text = (
                f"✅ NẠP TIỀN THÀNH CÔNG\n"
                f"💵 Số tiền: {fmt(amount)}đ đã được cộng vào tài khoản.\n"
                f"💎 Số dư hiện tại: {fmt(users[target]['points'])}đ"
            )
            admin_text = f"✅ Đã duyệt nạp {fmt(amount)}đ cho user {target}."
        else:
            context.user_data["reject_deposit_request_id"] = request_id
            await query.edit_message_text(
                f"Nhập lý do từ chối yêu cầu nạp #{request_id} ở tin nhắn tiếp theo:"
            )
            return
        req["processed"] = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        req["processed_by"] = str(query.from_user.id)
        save(DEPOSIT_FILE, deposits)
        await context.bot.send_message(chat_id=int(target), text=result_text, reply_markup=customer_reply_keyboard(target))
        if referrer_uid:
            try:
                await context.bot.send_message(
                    chat_id=int(referrer_uid),
                    text=f"🎉 BẠN NHẬN ĐƯỢC THƯỞNG GIỚI THIỆU!\n🎁 Tiền thưởng: {fmt(REFERRAL_REWARD)}đ\n💎 Số dư mới: {fmt(users[referrer_uid]['points'])}đ"
                )
            except Exception:
                logger.exception("Không gửi được thông báo thưởng giới thiệu cho %s", referrer_uid)
        await query.edit_message_text(admin_text)

    elif data == "withdraw_info":
        if x.get("bank_account") and x.get("bank_name") and x.get("bank_owner"):
            await query.edit_message_text(
                "🏦 TÀI KHOẢN NGÂN HÀNG ĐÃ LƯU\n"
                f"STK: {x['bank_name']} - {x['bank_account']} ({x['bank_owner']})",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("✅ Dùng tài khoản này", callback_data="withdraw_saved")],
                    [InlineKeyboardButton("✏️ Cập nhật tài khoản", callback_data="withdraw_edit")],
                ])
            )
        else:
            context.user_data["waiting_bank_account"] = True
            await query.edit_message_text("🏦 LIÊN KẾT NGÂN HÀNG\n1️⃣ Nhập số tài khoản:")

    elif data == "enter":
        context.user_data["wait_code"] = True
        await query.edit_message_text(
            "🎁 Gửi mã code ở tin nhắn tiếp theo. Mỗi tài khoản dùng mỗi mã một lần.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Menu", callback_data="home")]]),
        )

    elif data == "referral":
        me = await context.bot.get_me()
        referral_link = f"https://t.me/{me.username}?start=ref_{uid}"
        invited = sum(1 for value in users.values() if str(value.get("referred_by", "")) == uid)
        earned = int(x.get("referral_earned", 0))
        await query.edit_message_text(
            "🎁 GIỚI THIỆU BẠN BÈ\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "Mời bạn bè tham gia bằng link riêng của bạn.\n\n"
            f"🔗 Link giới thiệu:\n{referral_link}\n\n"
            f"👥 Bạn bè đã tham gia: {invited}\n"
            f"✅ Lượt giới thiệu nhận thưởng: {int(x.get('referral_success', 0))}\n"
            f"💰 Tổng thưởng đã nhận: {fmt(earned)}đ\n\n"
            f"🎁 Mức thưởng: {fmt(REFERRAL_REWARD)}đ/người\n"
            f"💳 Điều kiện: Bạn bè cần nạp đã được Admin xác nhận đủ {fmt(REFERRAL_MIN_DEPOSIT)}đ.\n"
            "⚠️ Mỗi tài khoản chỉ được tính thưởng một lần; tự giới thiệu không hợp lệ.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Menu", callback_data="home")]])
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
    app = (
        Application.builder()
        .token(TOKEN)
        .connect_timeout(15)
        .read_timeout(30)
        .write_timeout(30)
        .pool_timeout(15)
        .get_updates_connect_timeout(15)
        .get_updates_read_timeout(30)
        .get_updates_pool_timeout(15)
        .build()
    )
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CommandHandler("users", users_cmd))
    app.add_handler(CommandHandler("thongbao", thongbao))
    app.add_handler(CommandHandler("addpoints", addpoints))
    app.add_handler(CommandHandler("trutien", trutien))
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
    app.add_error_handler(error_handler)
    logger.info("Bot 789CLUB bắt đầu polling. Telegram updates đang được nhận.")
    app.run_polling(drop_pending_updates=False)


if __name__ == "__main__":
    main()
