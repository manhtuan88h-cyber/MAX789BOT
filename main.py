import os,json,random,itertools,re,asyncio
from datetime import datetime
from telegram import Update,InlineKeyboardButton,InlineKeyboardMarkup
from telegram.ext import Application,CommandHandler,CallbackQueryHandler,MessageHandler,ContextTypes,filters

TOKEN=os.getenv("BOT_TOKEN","")
ADMIN=int(os.getenv("ADMIN_ID","0") or 0)
SUPPORT="https://t.me/mavcna88"
UF="users.json"; CF="codes.json"
def load(p):
    try:
        with open(p,encoding="utf-8") as f:return json.load(f)
    except:return {}
users=load(UF); codes=load(CF); pending={}; processing=set()
def save(p,d):
    with open(p,"w",encoding="utf-8") as f:json.dump(d,f,ensure_ascii=False,indent=2)
def fmt(n):return f"{int(n):,}".replace(",",".")
def user(t):
    k=str(t.id)
    if k not in users:users[k]={"name":t.full_name,"username":t.username or "","points":100000,"wins":0,"history":[],"used_codes":[]}
    users[k].setdefault("used_codes",[]);users[k].setdefault("history",[])
    users[k]["name"]=t.full_name;users[k]["username"]=t.username or "";save(UF,users);return users[k]
def menu():
    return InlineKeyboardMarkup([[InlineKeyboardButton("🎮 Chơi Game",callback_data="play")],
    [InlineKeyboardButton("🎁 Nhập code",callback_data="enter")],
    [InlineKeyboardButton("💎 Nạp Tiền",callback_data="topup")],
    [InlineKeyboardButton("👤 Tài khoản",callback_data="account"),InlineKeyboardButton("📜 Lịch sử",callback_data="history")],
    [InlineKeyboardButton("💬 CSKH",url=SUPPORT)]])
def dice_for(c):
    ds=list(itertools.product(range(1,7),repeat=3))
    valid=[d for d in ds if (11<=sum(d)<=18 if c=="TAI" else 4<=sum(d)<=10 if c=="XIU" else sum(d)%2==0 if c=="CHAN" else sum(d)%2==1)]
    return random.choice(valid)
async def start(u,c):
    x=user(u.effective_user)
    await u.message.reply_text(f"🎲 TÀI XỈU CHẴN LẺ Xin chào bạn
🎁 Tặng tân thủ: 50.000đ — cược được ngay, thắng cược tiếp được
💸 Rút tiền: nạp tối thiểu 20.000đ, cược tối thiểu 3 vòng
Chọn mục bên dưới 👇 Số dư: {fmt(x['points'])} Tiền",reply_markup=menu())
async def users_cmd(u,c):
    if u.effective_user.id!=ADMIN:return
    out=[f"👥 TỔNG: {len(users)}"]
    for k,v in list(users.items())[:40]:out.append(f"{v.get('name','User')} | @{v.get('username','')} | {k}")
    await u.message.reply_text("\n".join(out))
async def addpoints(u,c):
    if u.effective_user.id!=ADMIN:return
    if len(c.args)!=2:
        await u.message.reply_text("Cú pháp: /addpoints USER_ID DIEM\\nVí dụ: /addpoints 123456789 5000")
        return
    try:
        target=str(int(c.args[0])); amount=int(c.args[1])
    except:
        await u.message.reply_text("USER_ID và điểm phải là số.")
        return
    if amount<=0 or target not in users:
        await u.message.reply_text("Số điểm phải > 0 và USER_ID phải là người đã từng mở bot.")
        return
    users[target]["points"]=int(users[target].get("points",0))+amount
    save(UF,users)
    await u.message.reply_text(f"Đã cộng {fmt(amount)} Số Tiền cho ID {target}.")

async def addcode(u,c):
    if u.effective_user.id!=ADMIN:return
    if len(c.args)!=3:
        await u.message.reply_text("Cú pháp: /addcode TENCODE DIEM SO_LUOT\nVí dụ: /addcode WIN789 5000 100");return
    code=c.args[0].upper()
    try:pts,limit=int(c.args[1]),int(c.args[2])
    except:
        await u.message.reply_text("Điểm và số lượt phải là số.");return
    if not re.fullmatch(r"[A-Z0-9_-]{3,32}",code) or pts<=0 or limit<=0:
        await u.message.reply_text("Code 3–32 ký tự (chữ/số/_/-); điểm và lượt phải > 0.");return
    if code in codes:
        await u.message.reply_text("Code đã tồn tại.");return
    codes[code]={"points":pts,"limit":limit,"used":[]};save(CF,codes)
    await u.message.reply_text(f"✅ Đã tạo {code}\n🎁 +{fmt(pts)} Tiền\n👥 Tối đa {limit} lượt.")
async def delcode(u,c):
    if u.effective_user.id!=ADMIN:return
    if len(c.args)!=1 or c.args[0].upper() not in codes:
        await u.message.reply_text("Cú pháp: /delcode TENCODE");return
    code=c.args[0].upper();del codes[code];save(CF,codes);await u.message.reply_text("🗑 Đã xóa "+code)
async def listcode(u,c):
    if u.effective_user.id!=ADMIN:return
    if not codes:await u.message.reply_text("Chưa có code.");return
    await u.message.reply_text("🎁 DANH SÁCH CODE\n"+"\n".join(f"{k}: +{fmt(v['points'])} điểm | {len(v['used'])}/{v['limit']} lượt" for k,v in codes.items()))
async def redeem(msg,t,raw):
    x=user(t);uid=str(t.id);code=raw.strip().upper();v=codes.get(code)
    if not v:await msg.reply_text("❌ Code không tồn tại.");return
    if uid in v["used"] or code in x["used_codes"]:
        await msg.reply_text("⚠️ Bạn đã sử dụng code này rồi. Mỗi tài khoản chỉ dùng một lần.");return
    if len(v["used"])>=v["limit"]:await msg.reply_text("⛔ Code đã hết lượt.");return
    x["points"]+=int(v["points"]);x["used_codes"].append(code);v["used"].append(uid)
    save(UF,users);save(CF,codes)
    await msg.reply_text(f"🎉 Nhập code thành công!\n🎁 +{fmt(v['points'])} Tiền\n💎 Số dư: {fmt(x['points'])} điểm ảo")
async def usecode(u,c):
    if not c.args:await u.message.reply_text("Cú pháp: /usecode TENCODE");return
    await redeem(u.message,u.effective_user,c.args[0])
async def text_handler(u,c):
    if c.user_data.get("wait_code"):
        c.user_data["wait_code"]=False;await redeem(u.message,u.effective_user,u.message.text)
async def cb(u,c):
    q=u.callback_query;await q.answer();x=user(q.from_user);uid=str(q.from_user.id);d=q.data
    if d=="play":
        pending.pop(uid,None)
        kb=InlineKeyboardMarkup([[InlineKeyboardButton("🔴 TÀI 11–18",callback_data="door_TAI"),InlineKeyboardButton("🔵 XỈU 4–10",callback_data="door_XIU")],
        [InlineKeyboardButton("⚪ CHẴN",callback_data="door_CHAN"),InlineKeyboardButton("⚫ LẺ",callback_data="door_LE")],
        [InlineKeyboardButton("🏠 Menu",callback_data="home")]])
        await q.edit_message_text(f"🎲 TÀI XỈU · VÁN ⏳ Đang nhận lượt chơi💹 Tỉ lệ  x1.95\nChọn Tài/Xỉu/Chẵn/Lẻ 👇\n💎 Số dư: {fmt(x['points'])} Tiền",reply_markup=kb)
    elif d.startswith("door_"):
        ch=d[5:];pending[uid]=ch
        kb=InlineKeyboardMarkup([[InlineKeyboardButton("10.000vnd",callback_data="bet_10000"),InlineKeyboardButton("20K điểm",callback_data="bet_20000")],[InlineKeyboardButton("50K điểm",callback_data="bet_50000")],[InlineKeyboardButton("⬅️ Chọn cửa",callback_data="play")]])
        await q.edit_message_text(f"🎯 Cửa: {ch}\n💎 Số dư: {fmt(x['points'])} Tiền\nChọn mức nạp:",reply_markup=kb)
    elif d.startswith("bet_"):
        if uid in processing:
            await q.answer("Lượt chơi đang xử lý, vui lòng chờ.",show_alert=True);return
        if uid not in pending:
            await q.edit_message_text("Phiên đã hết.",reply_markup=menu());return
        bet=int(d[4:])
        if bet not in (10000,20000,50000) or x["points"]<bet:
            await q.answer("Không đủ tiền.",show_alert=True);return
        ch=pending.pop(uid)
        processing.add(uid)
        try:
            await q.edit_message_text("⏳ Vui lòng chờ 30 giây....🎲 Bot đang xử lý lượt chơi .💎 ")
            await asyncio.sleep(30)
            ds=dice_for(ch);total=sum(ds);ret=int(bet*1.95);gain=ret-bet
            x["points"]+=gain;x["wins"]+=1
            sy={1:"⚀",2:"⚁",3:"⚂",4:"⚃",5:"⚄",6:"⚅"}
            x["history"].insert(0,{"time":datetime.now().strftime("%d/%m %H:%M"),"choice":ch,"bet":bet,"gain":gain})
            x["history"]=x["history"][:10];save(UF,users)
            parity="CHẴN" if total%2==0 else "LẺ";side="TÀI" if total>=11 else "XỈU"
            await q.edit_message_text(f"🎲 KẾT QUẢ VÁN {' '.join(sy[n] for n in ds)} = {total}\n➡️ {side} ({total}) · {parity}\\n✅ THẮNG  +{fmt(gain)} Tiền\\n💎 Số dư: {fmt(x['points'])} Tiền\\n⏳ Ván đã kết thúc, chờ ván mới nhé!.",reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔁 Ván mới",callback_data="play")],[InlineKeyboardButton("🏠 Menu",callback_data="home")]]))
        finally:
            processing.discard(uid)
    elif d=="topup":
        kb=InlineKeyboardMarkup([
            [InlineKeyboardButton("10.000 vnd",callback_data="napamt_10000"),InlineKeyboardButton("20.000 vnd",callback_data="demoamt_20000")],
            [InlineKeyboardButton("50.000 vnd",callback_data="napamt_50000"),InlineKeyboardButton("100.000 vnd",callback_data="demoamt_100000")],
            [InlineKeyboardButton("200.000 vnd",callback_data="napamt_200000"),InlineKeyboardButton("500.000 vnd",callback_data="demoamt_500000")],
            [InlineKeyboardButton("⬅️ Về menu",callback_data="home")]
        ])
        await q.edit_message_text(
            "💎 CHỌN MỆNH GIÁ NẠP\n"
            "Chọn một lệnh nạp bên dưới để xem hướng dẫn.\n"
            "⚠️ nạp/rút tự động 24/7.",
            reply_markup=kb
        )
    elif d.startswith("demoamt_"):
        amount=int(d.split("_",1)[1])
        caption=(
            f"💎 THÔNG TIN NẠP TIỀN\n"
            f"Ngân hàng : Tpbank: \n"
            "⚠️ Số Tài Khoản : 10000\n"
            "Số Tiền 20.000đ\n"
            "Nội dung Napas20vn\n"
            "Quét Qr hoặc chuyển tiền nhanh.")
        with open("QR_VietQR.png","rb") as photo:
            await q.message.reply_photo(
                photo=photo,
                caption=caption,
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("⬅️ Chọn mệnh giá",callback_data="topup")],
                    [InlineKeyboardButton("🏠 Về menu",callback_data="home")]
                ])
            )
    elif d=="enter":
        c.user_data["wait_code"]=True
        await q.edit_message_text("🎁 Gửi mã code ở tin nhắn tiếp theo. Mỗi tài khoản dùng mỗi mã một lần.",reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Menu",callback_data="home")]]))
    elif d=="account":
        await q.edit_message_text(f"👤 TÀI KHOẢN \nID: {uid}\n💎 Tiền: {fmt(x['points'])}\n🎁 Code đã dùng: {len(x['used_codes'])}",reply_markup=menu())
    elif d=="history":
        rows=x["history"];s="\n".join(f"{r['time']} | {r['choice']} | +{fmt(r['gain'])}" for r in rows) or "Chưa có lượt chơi."
        await q.edit_message_text("📜 LỊCH SỬ DEMO\n"+s,reply_markup=menu())
    elif d=="home":pending.pop(uid,None);await q.edit_message_text(f"🎲 WIN789 · Tiền\n💎 Số dư: {fmt(x['points'])} Tiền",reply_markup=menu())
def main():
    if not TOKEN:raise RuntimeError("Thiếu BOT_TOKEN")
    a=Application.builder().token(TOKEN).build()
    a.add_handler(CommandHandler("start",start));a.add_handler(CommandHandler("users",users_cmd))
    a.add_handler(CommandHandler("addpoints",addpoints))
    a.add_handler(CommandHandler("addcode",addcode));a.add_handler(CommandHandler("delcode",delcode))
    a.add_handler(CommandHandler("listcode",listcode));a.add_handler(CommandHandler("usecode",usecode))
    a.add_handler(CallbackQueryHandler(cb));a.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND,text_handler))
    a.run_polling()
if __name__=="__main__":main()
