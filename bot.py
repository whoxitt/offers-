"""
Простой бот для inline-офферов через @mention
Без базы данных, только проверка доступа по списку ID
"""
import asyncio
import logging
import uuid
import os
from datetime import datetime, timezone, timedelta
from typing import Optional

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.types import (
    Message, InlineQuery, InlineQueryResultArticle, 
    InputTextMessageContent, InlineKeyboardMarkup, 
    InlineKeyboardButton, CallbackQuery, LinkPreviewOptions
)

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
log = logging.getLogger("inline_offers_bot")

# ======================
# КОНФИГУРАЦИЯ
# ======================

# Получаем из переменных окружения
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
OWNER_ID = int(os.getenv("OWNER_ID", "0"))  # Твой Telegram ID

if not BOT_TOKEN or not OWNER_ID:
    raise ValueError("❌ Установите BOT_TOKEN и OWNER_ID в переменных окружения!")

# Список пользователей с доступом (можно редактировать прямо в коде)
ALLOWED_USERS = {
    OWNER_ID,  # Владелец всегда имеет доступ
    # Добавь сюда ID пользователей с доступом:
    # 123456789,
    # 987654321,
}

# Эмодзи ID для кнопок (премиум эмодзи Telegram)
DECLINE_EMOJI_ID = "5778527486270770928"
ACCEPT_EMOJI_ID = "5776375003280838798"
TRANSFER_EMOJI_ID = "5879770735999717115"
STARS_EMOJI_ID = "6005661956931850799"

# Время жизни офера в часах
OFFER_EXPIRE_HOURS = 24

# ======================
# ИНИЦИАЛИЗАЦИЯ БОТА
# ======================

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

# Временное хранилище офферов (в памяти)
offers_storage = {}  # {inline_message_id: offer_data}


# ======================
# УТИЛИТЫ
# ======================

def parse_nft_url(url: str) -> Optional[dict]:
    """Парсинг NFT ссылки"""
    import re
    match = re.search(r"t\.me/nft/([^/?#\s]+)-(\d+)", url, re.I)
    if not match:
        return None
    
    name, number = match.group(1), int(match.group(2))
    return {
        "name": name,
        "number": number,
        "url": f"https://t.me/nft/{name}-{number}"
    }


def parse_amount(text: str) -> Optional[dict]:
    """Парсинг суммы и валюты"""
    import re
    match = re.search(r"(\d+(?:[.,]\d+)?)\s*(зв|stars?|грам|gram)", text, re.I)
    if not match:
        return None
    
    amount = float(match.group(1).replace(",", "."))
    currency_raw = match.group(2).lower()
    
    if currency_raw.startswith(("грам", "gram")):
        currency = "gram"
    else:
        currency = "stars"
    
    return {"amount": amount, "currency": currency}


def gift_title(name: str, number: int) -> str:
    """Форматирование названия подарка"""
    import re
    formatted = re.sub(r"(?<![a-z])(?=[A-Z])", " ", name).strip()
    return f"{formatted} #{number}"


def display_amount(amount: float, currency: str) -> str:
    """Отображение суммы"""
    value = f"{amount:g}"
    if currency == "gram":
        return f"{value} Gram"
    return f'{value}<tg-emoji emoji-id="{STARS_EMOJI_ID}">⭐</tg-emoji>'


def has_access(user_id: int) -> bool:
    """Проверка доступа пользователя"""
    return user_id in ALLOWED_USERS


def add_access(user_id: int):
    """Добавить доступ пользователю"""
    ALLOWED_USERS.add(user_id)
    log.info(f"✅ Доступ выдан: user_id={user_id}")


def remove_access(user_id: int):
    """Удалить доступ у пользователя"""
    if user_id != OWNER_ID:
        ALLOWED_USERS.discard(user_id)
        log.info(f"❌ Доступ удалён: user_id={user_id}")


# ======================
# КОМАНДЫ
# ======================

@dp.message(Command("start"))
async def cmd_start(message: Message):
    """Команда /start"""
    user_id = message.from_user.id
    username = message.from_user.username or "без username"
    name = message.from_user.first_name or "Пользователь"
    
    if has_access(user_id):
        text = (
            f"✅ <b>Доступ активен</b>\n\n"
            f"Привет, {name}!\n"
            f"У тебя есть доступ к inline-офферам.\n\n"
            f"<b>Как использовать:</b>\n"
            f"В любом чате напиши:\n"
            f"<code>@{(await bot.get_me()).username} https://t.me/nft/Name-123 500 зв</code>\n\n"
            f"Офер будет отправлен получателю с кнопками Принять/Отклонить."
        )
    else:
        text = (
            f"❌ <b>Доступ закрыт</b>\n\n"
            f"Привет, {name}!\n"
            f"У тебя нет доступа к inline-офферам.\n\n"
            f"Твой ID: <code>{user_id}</code>\n"
            f"Username: @{username}"
        )
    
    await message.answer(text)


@dp.message(Command("grant"))
async def cmd_grant(message: Message):
    """Команда /grant <user_id> - выдать доступ (только для владельца)"""
    if message.from_user.id != OWNER_ID:
        await message.answer("❌ Эта команда доступна только владельцу.")
        return
    
    args = message.text.split()
    if len(args) < 2 or not args[1].isdigit():
        await message.answer("❌ Использование: /grant <user_id>")
        return
    
    target_id = int(args[1])
    add_access(target_id)
    await message.answer(f"✅ Доступ выдан пользователю {target_id}")


@dp.message(Command("revoke"))
async def cmd_revoke(message: Message):
    """Команда /revoke <user_id> - забрать доступ (только для владельца)"""
    if message.from_user.id != OWNER_ID:
        await message.answer("❌ Эта команда доступна только владельцу.")
        return
    
    args = message.text.split()
    if len(args) < 2 or not args[1].isdigit():
        await message.answer("❌ Использование: /revoke <user_id>")
        return
    
    target_id = int(args[1])
    if target_id == OWNER_ID:
        await message.answer("❌ Нельзя забрать доступ у владельца.")
        return
    
    remove_access(target_id)
    await message.answer(f"❌ Доступ удалён у пользователя {target_id}")


@dp.message(Command("list"))
async def cmd_list(message: Message):
    """Команда /list - список пользователей с доступом (только для владельца)"""
    if message.from_user.id != OWNER_ID:
        await message.answer("❌ Эта команда доступна только владельцу.")
        return
    
    if not ALLOWED_USERS:
        await message.answer("📋 Список доступа пуст.")
        return
    
    text = "📋 <b>Пользователи с доступом:</b>\n\n"
    for user_id in sorted(ALLOWED_USERS):
        is_owner = " (владелец)" if user_id == OWNER_ID else ""
        text += f"• <code>{user_id}</code>{is_owner}\n"
    
    await message.answer(text)


# ======================
# INLINE РЕЖИМ
# ======================

@dp.inline_query()
async def inline_query_handler(inline_query: InlineQuery):
    """Обработчик inline-запросов"""
    query = inline_query.query.strip()
    user_id = inline_query.from_user.id
    username = inline_query.from_user.username or ""
    name = inline_query.from_user.first_name or "Пользователь"
    
    log.info(f"[INLINE] user_id={user_id} query={query}")
    
    # Проверка доступа
    if not has_access(user_id):
        await inline_query.answer(
            results=[],
            cache_time=1,
            is_personal=True,
            switch_pm_text="❌ Доступ закрыт",
            switch_pm_parameter="access"
        )
        return
    
    if not query:
        await inline_query.answer(
            results=[],
            cache_time=1,
            is_personal=True,
            switch_pm_text="💡 Формат: NFT ссылка + сумма + валюта",
            switch_pm_parameter="help"
        )
        return
    
    # Парсинг NFT
    nft = parse_nft_url(query)
    if not nft:
        await inline_query.answer(
            results=[],
            cache_time=1,
            is_personal=True,
            switch_pm_text="❌ NFT ссылка не найдена",
            switch_pm_parameter="help"
        )
        return
    
    # Парсинг суммы
    amount_data = parse_amount(query)
    if not amount_data:
        await inline_query.answer(
            results=[],
            cache_time=1,
            is_personal=True,
            switch_pm_text="❌ Сумма не найдена",
            switch_pm_parameter="help"
        )
        return
    
    # Формируем офер
    title = gift_title(nft["name"], nft["number"])
    amount_text = display_amount(amount_data["amount"], amount_data["currency"])
    
    # Вычисляем время истечения
    expires = datetime.now(timezone.utc) + timedelta(hours=OFFER_EXPIRE_HOURS)
    total_seconds = int((expires - datetime.now(timezone.utc)).total_seconds()) - 60
    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    time_text = f"{hours}ч {minutes}м."
    
    # Текст офера
    message_text = (
        f"<b>{name}</b> хочет приобрести Ваш подарок {title} "
        f"за <b>{amount_text}</b>.\n\n"
        f"Сделка активна в течение <b>{time_text}</b>"
    )
    
    # Уникальный ID для этого офера
    offer_id = str(uuid.uuid4())
    
    # Сохраняем данные офера
    offer_data = {
        "seller_id": user_id,
        "seller_username": username,
        "seller_name": name,
        "nft": nft,
        "amount": amount_data["amount"],
        "currency": amount_data["currency"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "expires_at": expires.isoformat()
    }
    
    # Кнопки
    keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text="Отклонить",
            icon_custom_emoji_id=DECLINE_EMOJI_ID,
            callback_data=f"offer:decline:{offer_id}"
        ),
        InlineKeyboardButton(
            text="Принять",
            icon_custom_emoji_id=ACCEPT_EMOJI_ID,
            callback_data=f"offer:accept:{offer_id}"
        )
    ]])
    
    # Результат
    result = InlineQueryResultArticle(
        id=offer_id,
        title=f"📦 Офер: {title}",
        description=f"{amount_text} за {title}",
        thumbnail_url="https://i.imgur.com/5Qn7XJP.png",
        input_message_content=InputTextMessageContent(
            message_text=message_text,
            parse_mode="HTML",
            link_preview_options=LinkPreviewOptions(
                url=nft["url"],
                show_above_text=True
            )
        ),
        reply_markup=keyboard
    )
    
    # Сохраняем во временное хранилище
    offers_storage[offer_id] = offer_data
    
    await inline_query.answer([result], cache_time=1, is_personal=True)
    log.info(f"[OFFER CREATED] offer_id={offer_id} seller_id={user_id}")


# ======================
# ОБРАБОТКА КНОПОК
# ======================

@dp.callback_query(F.data.startswith("offer:"))
async def offer_callback(callback: CallbackQuery):
    """Обработка кнопок принять/отклонить"""
    parts = callback.data.split(":")
    if len(parts) < 3:
        await callback.answer("❌ Некорректные данные", show_alert=True)
        return
    
    action = parts[1]  # accept или decline
    offer_id = parts[2]
    
    buyer_id = callback.from_user.id
    buyer_name = callback.from_user.first_name or "Пользователь"
    inline_message_id = callback.inline_message_id
    
    if not inline_message_id:
        await callback.answer("❌ Не удалось определить сообщение", show_alert=True)
        return
    
    # Получаем данные офера
    offer_data = offers_storage.get(offer_id)
    if not offer_data:
        await callback.answer("❌ Офер не найден или истёк", show_alert=True)
        return
    
    seller_id = offer_data["seller_id"]
    seller_name = offer_data["seller_name"]
    nft = offer_data["nft"]
    amount = offer_data["amount"]
    currency = offer_data["currency"]
    
    # Проверка что покупатель не продавец
    if buyer_id == seller_id:
        await callback.answer("❌ Нельзя принять свой офер", show_alert=True)
        return
    
    title = gift_title(nft["name"], nft["number"])
    amount_text = display_amount(amount, currency)
    
    # Alert для модального окна
    if currency == "gram":
        alert_amount = f"{amount:g} Gram"
    else:
        alert_amount = f'{amount:g}<tg-emoji emoji-id="{STARS_EMOJI_ID}">⭐</tg-emoji>'
    
    if action == "accept":
        # ПРИНЯТИЕ ОФЕРА
        final_text = (
            f"Подарок {title} успешно продан!\n\n"
            f"• Передайте данный подарок покупателю, "
            f"для зачисления {amount_text} на ваш баланс."
        )
        
        # Кнопка "Передать"
        keyboard = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(
                text="Передать ",
                icon_custom_emoji_id=TRANSFER_EMOJI_ID,
                url=f"tg://user?id={seller_id}"
            )
        ]])
        
        try:
            # Редактируем сообщение
            await bot.edit_message_text(
                inline_message_id=inline_message_id,
                text=final_text,
                parse_mode="HTML",
                reply_markup=keyboard,
                link_preview_options=LinkPreviewOptions(
                    url=nft["url"],
                    show_above_text=True
                )
            )
            
            # Уведомляем продавца
            try:
                await bot.send_message(
                    seller_id,
                    f"✅ <b>Ваш офер принят!</b>\n\n"
                    f"Покупатель: {buyer_name}\n"
                    f"Подарок: {title}\n"
                    f"Сумма: {amount_text}"
                )
            except Exception as e:
                log.warning(f"Could not notify seller: {e}")
            
            # Alert для покупателя
            alert_message = (
                f"Ваш подарок {title} успешно продан.\n\n"
                f"Передайте подарок покупателю для зачисления {alert_amount}."
            )
            await callback.answer(alert_message, show_alert=True)
            
            # Удаляем из хранилища
            offers_storage.pop(offer_id, None)
            
            log.info(f"[OFFER ACCEPTED] offer_id={offer_id} seller={seller_id} buyer={buyer_id}")
            
        except Exception as e:
            log.exception(f"Error accepting offer: {e}")
            await callback.answer("❌ Произошла ошибка", show_alert=True)
    
    elif action == "decline":
        # ОТКЛОНЕНИЕ ОФЕРА
        final_text = "❌ <b>Предложение отклонено.</b>"
        
        try:
            # Редактируем сообщение
            await bot.edit_message_text(
                inline_message_id=inline_message_id,
                text=final_text,
                parse_mode="HTML"
            )
            
            # Уведомляем продавца
            try:
                await bot.send_message(
                    seller_id,
                    f"❌ <b>Ваш офер отклонён</b>\n\n"
                    f"Подарок: {title}"
                )
            except Exception as e:
                log.warning(f"Could not notify seller: {e}")
            
            await callback.answer("Предложение отклонено.")
            
            # Удаляем из хранилища
            offers_storage.pop(offer_id, None)
            
            log.info(f"[OFFER DECLINED] offer_id={offer_id}")
            
        except Exception as e:
            log.exception(f"Error declining offer: {e}")
            await callback.answer("❌ Произошла ошибка", show_alert=True)


# ======================
# ЗАПУСК БОТА
# ======================

async def main():
    log.info("=" * 50)
    log.info("🤖 Inline Offers Bot запущен!")
    log.info(f"👤 Владелец: {OWNER_ID}")
    log.info(f"👥 Пользователей с доступом: {len(ALLOWED_USERS)}")
    log.info("=" * 50)
    
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
