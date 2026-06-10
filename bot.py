import os
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)
from products import CATEGORIES

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

SHOP_NAME = "Aksessuarlar Do'koni"
ADMIN_CONTACT = "@ZZZZ777Zu"
ADMIN_USERNAME = "ZZZZ777Zu"
CONFIG_FILE = Path(__file__).parent / "config.json"
ORDERS_FILE = Path(__file__).parent / "orders.json"
PRICES_FILE = Path(__file__).parent / "prices.json"


# ── Config persistence ────────────────────────────────────────────────────────


def load_config() -> dict:
    if CONFIG_FILE.exists():
        try:
            return json.loads(CONFIG_FILE.read_text())
        except Exception:
            pass
    return {}


def save_config(data: dict) -> None:
    CONFIG_FILE.write_text(json.dumps(data, indent=2))


def get_admin_chat_id() -> int | None:
    return load_config().get("admin_chat_id")


def set_admin_chat_id(chat_id: int) -> None:
    config = load_config()
    config["admin_chat_id"] = chat_id
    save_config(config)


# ── Order persistence ─────────────────────────────────────────────────────────


def load_orders() -> list:
    if ORDERS_FILE.exists():
        try:
            return json.loads(ORDERS_FILE.read_text())
        except Exception:
            pass
    return []


def save_order(
    user_id: int, username: str, full_name: str, cart: list, total: int
) -> int:
    orders = load_orders()
    order_id = len(orders) + 1
    orders.append(
        {
            "id": order_id,
            "time": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "user_id": user_id,
            "username": username,
            "full_name": full_name,
            "items": [
                {
                    "name": i["name"],
                    "price": i["price"],
                    "price_from": i.get("price_from", False),
                }
                for i in cart
            ],
            "total": total,
        }
    )
    ORDERS_FILE.write_text(json.dumps(orders, ensure_ascii=False, indent=2))
    return order_id


# ── Price overrides ───────────────────────────────────────────────────────────


def load_prices() -> dict:
    if PRICES_FILE.exists():
        try:
            return json.loads(PRICES_FILE.read_text())
        except Exception:
            pass
    return {}


def save_price(name: str, price: int) -> None:
    prices = load_prices()
    prices[name] = price
    PRICES_FILE.write_text(json.dumps(prices, ensure_ascii=False, indent=2))


def get_effective_price(item: dict) -> int:
    return load_prices().get(item["name"], item["price"])


def all_products() -> list[tuple[str, int, dict]]:
    """Flat list of (cat_key, idx, item) for all products."""
    result = []
    for cat_key, cat in CATEGORIES.items():
        for idx, item in enumerate(cat["items"]):
            result.append((cat_key, idx, item))
    return result


# ── Helpers ───────────────────────────────────────────────────────────────────


def fmt_price(price: int, price_from: bool = False) -> str:
    formatted = f"{price:,}".replace(",", " ")
    return f"{formatted} so'mdan" if price_from else f"{formatted} so'm"


def get_cart(context: ContextTypes.DEFAULT_TYPE) -> list:
    if "cart" not in context.user_data:
        context.user_data["cart"] = []
    return context.user_data["cart"]


# ── Keyboards ─────────────────────────────────────────────────────────────────


def main_menu_keyboard() -> InlineKeyboardMarkup:
    buttons = []
    for key, cat in CATEGORIES.items():
        buttons.append(
            [
                InlineKeyboardButton(
                    f"{cat['emoji']} {cat['label']}", callback_data=f"cat_{key}"
                )
            ]
        )
    buttons.append(
        [
            InlineKeyboardButton("🛒 Savatcha", callback_data="cart"),
            InlineKeyboardButton("ℹ️ Biz haqimizda", callback_data="about"),
        ]
    )
    return InlineKeyboardMarkup(buttons)


def category_keyboard(cat_key: str) -> InlineKeyboardMarkup:
    cat = CATEGORIES[cat_key]
    buttons = []
    for i, item in enumerate(cat["items"]):
        price_from = item.get("price_from", False)
        buttons.append(
            [
                InlineKeyboardButton(
                    f"{item['name']} — {fmt_price(get_effective_price(item), price_from)}",
                    callback_data=f"prod_{cat_key}_{i}",
                )
            ]
        )
    buttons.append([InlineKeyboardButton("⬅️ Orqaga", callback_data="main_menu")])
    return InlineKeyboardMarkup(buttons)


def product_keyboard(cat_key: str, prod_idx: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "🛍️ Savatga qo'shish", callback_data=f"add_{cat_key}_{prod_idx}"
                )
            ],
            [
                InlineKeyboardButton("⬅️ Orqaga", callback_data=f"cat_{cat_key}"),
                InlineKeyboardButton("🛒 Savatcha", callback_data="cart"),
            ],
        ]
    )


def cart_keyboard(cart: list) -> InlineKeyboardMarkup:
    buttons = []
    for i, item in enumerate(cart):
        buttons.append(
            [
                InlineKeyboardButton(
                    f"❌ O'chirish: {item['name']}",
                    callback_data=f"remove_{i}",
                )
            ]
        )
    row = []
    if cart:
        row.append(InlineKeyboardButton("✅ Buyurtma berish", callback_data="checkout"))
        row.append(InlineKeyboardButton("🗑️ Tozalash", callback_data="clear_cart"))
    if row:
        buttons.append(row)
    buttons.append(
        [
            InlineKeyboardButton(
                "🛍️ Xarid qilishda davom etish", callback_data="main_menu"
            )
        ]
    )
    return InlineKeyboardMarkup(buttons)


def format_cart(cart: list) -> str:
    if not cart:
        return "🛒 Savatchaingiz bo'sh."
    lines = ["<b>🛒 Savatchaingiz:</b>\n"]
    total = 0
    for i, item in enumerate(cart, 1):
        price_from = item.get("price_from", False)
        lines.append(
            f"{i}. {item['name']} — <b>{fmt_price(item['price'], price_from)}</b>"
        )
        total += item["price"]
    lines.append(f"\n<b>Jami (taxminiy): {fmt_price(total)}</b>")
    return "\n".join(lines)


async def notify_admin(context: ContextTypes.DEFAULT_TYPE, order_text: str) -> None:
    admin_chat_id = get_admin_chat_id()
    if admin_chat_id:
        try:
            await context.bot.send_message(
                chat_id=admin_chat_id,
                text=order_text,
                parse_mode="HTML",
            )
        except Exception as e:
            logger.error(f"Admin notification failed: {e}")
    else:
        logger.warning(
            "Admin chat_id not set — order not forwarded. Send /admin to the bot first."
        )


# ── Command handlers ──────────────────────────────────────────────────────────


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    text = (
        f"👋 Assalomu alaykum, <b>{user.first_name}</b>!\n\n"
        f"<b>{SHOP_NAME}</b>ga xush kelibsiz! 🎉\n\n"
        "Naushniklar, zaryadlovchilar, telefon qopqoqlari va smart soatlar — "
        "hammasi bir joyda.\n\n"
        "👇 Kategoriyani tanlang:"
    )
    await update.message.reply_text(
        text, reply_markup=main_menu_keyboard(), parse_mode="HTML"
    )


async def admin_register(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if user.username and user.username.lower() == ADMIN_USERNAME.lower():
        set_admin_chat_id(update.effective_chat.id)
        await update.message.reply_text(
            "✅ Admin sifatida ro'yxatdan o'tdingiz!\n\n"
            "Endi har bir yangi buyurtma sizga avtomatik yuboriladi.\n"
            "Barcha buyurtmalarni ko'rish uchun /orders buyrug'ini yuboring."
        )
        logger.info(
            f"Admin registered: {user.username} (chat_id={update.effective_chat.id})"
        )
    else:
        await update.message.reply_text("❌ Bu buyruq faqat admin uchun.")


async def orders_list(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not (user.username and user.username.lower() == ADMIN_USERNAME.lower()):
        await update.message.reply_text("❌ Bu buyruq faqat admin uchun.")
        return

    orders = load_orders()
    if not orders:
        await update.message.reply_text("📭 Hali hech qanday buyurtma yo'q.")
        return

    # Show last 20 orders, newest first
    recent = list(reversed(orders[-20:]))
    total_orders = len(orders)
    total_revenue = sum(o["total"] for o in orders)

    lines = [
        f"📋 <b>Buyurtmalar ({total_orders} ta jami)</b>",
        f"💰 Umumiy tushum: <b>{fmt_price(total_revenue)}</b>\n",
    ]

    for o in recent:
        username_part = (
            f"@{o['username']}" if o.get("username") else f"ID:{o['user_id']}"
        )
        item_names = ", ".join(i["name"] for i in o["items"])
        lines.append(
            f"<b>#{o['id']}</b> · {o['time']}\n"
            f"👤 {o['full_name']} {username_part}\n"
            f"🛍 {item_names}\n"
            f"💵 {fmt_price(o['total'])}"
        )
        lines.append("─" * 20)

    # Telegram messages have a 4096 char limit — split if needed
    message = "\n".join(lines)
    if len(message) > 4000:
        chunks = []
        current = []
        for line in lines:
            current.append(line)
            if len("\n".join(current)) > 3800:
                chunks.append("\n".join(current[:-1]))
                current = [line]
        if current:
            chunks.append("\n".join(current))
        for chunk in chunks:
            await update.message.reply_text(chunk, parse_mode="HTML")
    else:
        await update.message.reply_text(message, parse_mode="HTML")


async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not (user.username and user.username.lower() == ADMIN_USERNAME.lower()):
        await update.message.reply_text("❌ Bu buyruq faqat admin uchun.")
        return

    orders = load_orders()
    if not orders:
        await update.message.reply_text("📭 Hali hech qanday buyurtma yo'q.")
        return

    now = datetime.now(timezone.utc)

    # Parse order timestamps
    def parse_time(t: str) -> datetime:
        try:
            return datetime.strptime(t, "%Y-%m-%d %H:%M UTC").replace(
                tzinfo=timezone.utc
            )
        except Exception:
            return now

    today_orders = [o for o in orders if (now - parse_time(o["time"])).days < 1]
    week_orders = [o for o in orders if (now - parse_time(o["time"])).days < 7]
    month_orders = [o for o in orders if (now - parse_time(o["time"])).days < 30]

    today_rev = sum(o["total"] for o in today_orders)
    week_rev = sum(o["total"] for o in week_orders)
    month_rev = sum(o["total"] for o in month_orders)
    total_rev = sum(o["total"] for o in orders)

    # Most popular products (by units)
    product_count: dict[str, int] = {}
    product_revenue: dict[str, int] = {}
    for o in orders:
        for item in o["items"]:
            product_count[item["name"]] = product_count.get(item["name"], 0) + 1
            product_revenue[item["name"]] = (
                product_revenue.get(item["name"], 0) + item["price"]
            )

    top_products = sorted(product_count.items(), key=lambda x: x[1], reverse=True)[:5]

    # Busiest hours (UTC)
    hour_count: dict[int, int] = {}
    for o in orders:
        h = parse_time(o["time"]).hour
        hour_count[h] = hour_count.get(h, 0) + 1

    top_hours = sorted(hour_count.items(), key=lambda x: x[1], reverse=True)[:3]

    # Daily breakdown for last 7 days
    daily: dict[str, dict] = {}
    for o in week_orders:
        day = parse_time(o["time"]).strftime("%d.%m")
        if day not in daily:
            daily[day] = {"count": 0, "revenue": 0}
        daily[day]["count"] += 1
        daily[day]["revenue"] += o["total"]

    lines = [
        "📊 <b>Statistika</b>\n",
        "🗓 <b>Davrlar bo'yicha:</b>",
        f"  Bugun:   {len(today_orders)} buyurtma · {fmt_price(today_rev)}",
        f"  7 kun:   {len(week_orders)} buyurtma · {fmt_price(week_rev)}",
        f"  30 kun:  {len(month_orders)} buyurtma · {fmt_price(month_rev)}",
        f"  Jami:    {len(orders)} buyurtma · {fmt_price(total_rev)}",
    ]

    if daily:
        lines.append("\n📅 <b>Oxirgi 7 kunlik taqsimot:</b>")
        for day in sorted(daily.keys()):
            d = daily[day]
            bar = "█" * min(d["count"], 10)
            lines.append(f"  {day}: {bar} {d['count']} ta · {fmt_price(d['revenue'])}")

    if top_products:
        lines.append("\n🏆 <b>Eng ko'p sotilganlar:</b>")
        medals = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣"]
        for i, (name, count) in enumerate(top_products):
            rev = product_revenue[name]
            lines.append(f"  {medals[i]} {name} — {count} ta · {fmt_price(rev)}")

    if top_hours:
        lines.append("\n⏰ <b>Eng faol soatlar (UTC):</b>")
        for hour, count in top_hours:
            lines.append(f"  {hour:02d}:00–{hour:02d}:59 → {count} ta buyurtma")

    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


async def price_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not (user.username and user.username.lower() == ADMIN_USERNAME.lower()):
        await update.message.reply_text("❌ Bu buyruq faqat admin uchun.")
        return

    products = all_products()
    prices = load_prices()
    lines = ["💲 <b>Narxlarni boshqarish</b>\n"]
    for i, (cat_key, idx, item) in enumerate(products, 1):
        cat = CATEGORIES[cat_key]
        current = prices.get(item["name"], item["price"])
        price_from = item.get("price_from", False)
        marker = " ✏️" if item["name"] in prices else ""
        lines.append(
            f"{i}. {cat['emoji']} {item['name']}{marker}\n   {fmt_price(current, price_from)}"
        )

    lines.append("\n✏️ = o'zgartirilgan narx")
    lines.append("\nYangilash uchun: <code>&lt;raqam&gt; &lt;yangi narx&gt;</code>")
    lines.append("Masalan: <code>1 259000</code>")
    lines.append("\nBekor qilish: /cancel")

    context.user_data["awaiting_price"] = True
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


async def price_update(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not (user.username and user.username.lower() == ADMIN_USERNAME.lower()):
        return
    if not context.user_data.get("awaiting_price"):
        return

    parts = update.message.text.strip().split()
    if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
        await update.message.reply_text(
            "❌ Noto'g'ri format.\nMasalan: <code>1 259000</code>", parse_mode="HTML"
        )
        return

    num = int(parts[0])
    new_price = int(parts[1])
    products = all_products()

    if num < 1 or num > len(products):
        await update.message.reply_text(
            f"❌ Raqam 1 dan {len(products)} gacha bo'lishi kerak."
        )
        return

    _, _, item = products[num - 1]
    old_price = get_effective_price(item)
    save_price(item["name"], new_price)
    context.user_data.pop("awaiting_price", None)

    price_from = item.get("price_from", False)
    await update.message.reply_text(
        f"✅ <b>{item['name']}</b> narxi yangilandi:\n\n"
        f"   {fmt_price(old_price, price_from)} → <b>{fmt_price(new_price, price_from)}</b>",
        parse_mode="HTML",
    )


async def broadcast_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not (user.username and user.username.lower() == ADMIN_USERNAME.lower()):
        await update.message.reply_text("❌ Bu buyruq faqat admin uchun.")
        return

    orders = load_orders()
    unique_users = {o["user_id"] for o in orders}
    if not unique_users:
        await update.message.reply_text("📭 Hali hech qanday mijoz yo'q.")
        return

    context.user_data["awaiting_broadcast"] = True
    await update.message.reply_text(
        f"📢 <b>Xabar yuborish</b>\n\n"
        f"Qabul qiluvchilar: <b>{len(unique_users)} ta mijoz</b>\n\n"
        f"Yubormoqchi bo'lgan xabaringizni yozing.\n"
        f"Bekor qilish uchun /cancel yuboring.",
        parse_mode="HTML",
    )


async def broadcast_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not (user.username and user.username.lower() == ADMIN_USERNAME.lower()):
        return
    context.user_data.pop("awaiting_broadcast", None)
    context.user_data.pop("awaiting_price", None)
    await update.message.reply_text("✅ Bekor qilindi.")


async def admin_text_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Routes free-text replies from the admin to the right pending action."""
    user = update.effective_user
    if not (user.username and user.username.lower() == ADMIN_USERNAME.lower()):
        return

    if context.user_data.get("awaiting_price"):
        await price_update(update, context)
    elif context.user_data.get("awaiting_broadcast"):
        await _do_broadcast(update, context)


async def _do_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.pop("awaiting_broadcast", None)
    orders = load_orders()
    unique_users = list({o["user_id"] for o in orders})
    message_text = f"📢 <b>{SHOP_NAME}</b>\n\n{update.message.text}"
    sent = 0
    failed = 0
    for uid in unique_users:
        try:
            await context.bot.send_message(
                chat_id=uid, text=message_text, parse_mode="HTML"
            )
            sent += 1
        except Exception:
            failed += 1
    summary = f"✅ Xabar yuborildi: <b>{sent} ta</b> mijozga."
    if failed:
        summary += f"\n⚠️ Yetkazilmadi: {failed} ta (bot bloklangan yoki faol emas)."
    await update.message.reply_text(summary, parse_mode="HTML")


# ── Callback handler ──────────────────────────────────────────────────────────


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    data = query.data

    if data == "main_menu":
        await query.edit_message_text(
            f"🏪 <b>{SHOP_NAME}</b>\n\nKategoriyani tanlang:",
            reply_markup=main_menu_keyboard(),
            parse_mode="HTML",
        )

    elif data.startswith("cat_"):
        cat_key = data[4:]
        cat = CATEGORIES.get(cat_key)
        if not cat:
            return
        await query.edit_message_text(
            f"{cat['emoji']} <b>{cat['label']}</b>\n\nMahsulotni tanlang:",
            reply_markup=category_keyboard(cat_key),
            parse_mode="HTML",
        )

    elif data.startswith("prod_"):
        _, cat_key, idx_str = data.split("_", 2)
        item = CATEGORIES[cat_key]["items"][int(idx_str)]
        price_from = item.get("price_from", False)
        text = (
            f"<b>{item['name']}</b>\n\n"
            f"💰 <b>Narxi:</b> {fmt_price(get_effective_price(item), price_from)}\n\n"
            f"{item['desc']}"
        )
        await query.edit_message_text(
            text,
            reply_markup=product_keyboard(cat_key, int(idx_str)),
            parse_mode="HTML",
        )

    elif data.startswith("add_"):
        _, cat_key, idx_str = data.split("_", 2)
        idx = int(idx_str)
        item = CATEGORIES[cat_key]["items"][idx]
        price_from = item.get("price_from", False)
        effective_price = get_effective_price(item)
        cart = get_cart(context)
        cart.append(
            {"name": item["name"], "price": effective_price, "price_from": price_from}
        )
        count = len(cart)
        text = (
            f"<b>{item['name']}</b>\n\n"
            f"💰 <b>Narxi:</b> {fmt_price(effective_price, price_from)}\n\n"
            f"{item['desc']}\n\n"
            f"✅ <i>Savatga qo'shildi! ({count} ta mahsulot)</i>"
        )
        await query.edit_message_text(
            text, reply_markup=product_keyboard(cat_key, idx), parse_mode="HTML"
        )

    elif data == "cart":
        cart = get_cart(context)
        await query.edit_message_text(
            format_cart(cart), reply_markup=cart_keyboard(cart), parse_mode="HTML"
        )

    elif data.startswith("remove_"):
        idx = int(data[7:])
        cart = get_cart(context)
        if 0 <= idx < len(cart):
            cart.pop(idx)
        await query.edit_message_text(
            format_cart(cart), reply_markup=cart_keyboard(cart), parse_mode="HTML"
        )

    elif data == "clear_cart":
        context.user_data["cart"] = []
        await query.edit_message_text(
            "🗑️ Savatchaingiz tozalandi.\n\nXarid qilishni davom ettiring 👇",
            reply_markup=cart_keyboard([]),
            parse_mode="HTML",
        )

    elif data == "checkout":
        cart = get_cart(context)
        if not cart:
            await query.answer("Savatchaingiz bo'sh!", show_alert=True)
            return

        user = query.from_user
        total = sum(item["price"] for item in cart)
        has_price_from = any(item.get("price_from") for item in cart)
        items_text = "\n".join(
            f"  • {item['name']} — {fmt_price(item['price'], item.get('price_from', False))}"
            for item in cart
        )
        total_note = " (taxminiy)" if has_price_from else ""

        # Message shown to the customer
        customer_text = (
            f"🎉 <b>Buyurtma xulosasi</b>\n\n"
            f"{items_text}\n\n"
            f"<b>Jami{total_note}: {fmt_price(total)}</b>\n\n"
            f"Buyurtmangizni rasmiylashtirish uchun adminimizga murojaat qiling:\n"
            f"👤 {ADMIN_CONTACT}\n\n"
            f"Quyidagilarni yuboring:\n"
            f"• Ism-familiyangiz\n"
            f"• Yetkazib berish manzili\n"
            f"• Telefon raqamingiz\n"
            f"• To'lov usuli (naqd / karta / Click / Payme)\n\n"
            f"Buyurtmangiz 24 soat ichida tasdiqlanadi. Rahmat! 💛"
        )

        # Save order to file
        order_id = save_order(
            user_id=user.id,
            username=user.username or "",
            full_name=user.full_name,
            cart=cart,
            total=total,
        )

        # Notification forwarded to admin
        username_part = f"@{user.username}" if user.username else f"(ID: {user.id})"
        admin_text = (
            f"🛒 <b>Yangi buyurtma! #{order_id}</b>\n\n"
            f"👤 Mijoz: <b>{user.full_name}</b> {username_part}\n"
            f"🆔 Telegram ID: <code>{user.id}</code>\n\n"
            f"<b>Buyurtma:</b>\n{items_text}\n\n"
            f"<b>Jami{total_note}: {fmt_price(total)}</b>"
        )

        context.user_data["cart"] = []

        await query.edit_message_text(
            customer_text,
            reply_markup=InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(
                            "🛍️ Yana xarid qilish", callback_data="main_menu"
                        )
                    ]
                ]
            ),
            parse_mode="HTML",
        )
        await notify_admin(context, admin_text)

    elif data == "about":
        text = (
            f"✨ <b>{SHOP_NAME} haqida</b>\n\n"
            "Biz sifatli aksessuarlar — naushniklar, zaryadlovchilar, "
            "telefon qopqoqlari va smart soatlar sotamiz.\n\n"
            "🚚 <b>Yetkazib berish:</b> Butun O'zbekiston bo'ylab, 1–3 kun\n"
            "💳 <b>To'lov:</b> Naqd, karta (Humo, UzCard), Click, Payme\n"
            "🔄 <b>Qaytarish:</b> 14 kun ichida muammo bo'lsa qaytaramiz\n"
            "📞 <b>Ish vaqti:</b> Du–Sha, 09:00–21:00\n\n"
            f"Savol va takliflar uchun: {ADMIN_CONTACT}"
        )
        await query.edit_message_text(
            text,
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("⬅️ Orqaga", callback_data="main_menu")]]
            ),
            parse_mode="HTML",
        )


def main() -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN environment variable is not set.")

    app = Application.builder().token(token).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_register))
    app.add_handler(CommandHandler("orders", orders_list))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CommandHandler("price", price_command))
    app.add_handler(CommandHandler("broadcast", broadcast_start))
    app.add_handler(CommandHandler("cancel", broadcast_cancel))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, admin_text_handler))
    app.add_handler(CallbackQueryHandler(button_handler))

    logger.info(f"Starting {SHOP_NAME} bot...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
