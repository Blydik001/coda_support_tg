import asyncio
import logging
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

BOT_TOKEN = "9113525582:AAGAIEVP49Khd89Wqgo19Hq1ccLEgRBZ9BY
SUPPORT_GROUP_ID = -1005744920508

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

user_to_topic = {}
topic_to_user = {}


class SupportStates(StatesGroup):
    waiting_for_issue = State()
    in_chat = State()


def get_start_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Проблема с оплатой", callback_data="cat_payment")],
        [InlineKeyboardButton(text="Другой вопрос", callback_data="cat_other")]
    ])


def get_payment_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Связаться с оператором", callback_data="call_operator")]
    ])


def get_close_ticket_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Закрыть обращение", callback_data="close_ticket")]
    ])


@dp.message(CommandStart())
async def cmd_start(message: types.Message, state: FSMContext):
    if message.chat.id == SUPPORT_GROUP_ID:
        return

    if message.from_user.id in user_to_topic:
        await message.answer("У вас уже есть активное обращение. Напишите ваше сообщение, и оно отправится оператору.")
        return

    await state.clear()
    await message.answer(
        "Здравствуйте! Пожалуйста, выберите категорию вопроса, с которой связано ваше обращение.",
        reply_markup=get_start_kb()
    )


@dp.callback_query(F.data == "cat_payment")
async def process_payment_category(callback: types.CallbackQuery):
    text = (
        "Инструкция по оплате:\n"
        "Пожалуйста, убедитесь, что у вас подключен интернет, и баланс карты достаточен. "
        "Попробуйте использовать другой браузер или платежную систему.\n"
        "Если это не помогло, нажмите кнопку ниже:"
    )
    await callback.message.edit_text(text, reply_markup=get_payment_kb())
    await callback.answer()


@dp.callback_query(F.data.in_(["cat_other", "call_operator"]))
async def process_call_operator(callback: types.CallbackQuery, state: FSMContext):
    category_name = "Проблема с оплатой" if callback.data == "call_operator" else "Другой вопрос"
    await state.update_data(category=category_name)
    await state.set_state(SupportStates.waiting_for_issue)

    await callback.message.edit_text(
        "Переключаю вас на оператора. Пожалуйста, ожидайте ответа специалиста.\n\n"
        "Опишите вашу проблему одним или несколькими сообщениями (вы можете прикрепить фото или видео):"
    )
    await callback.answer()


@dp.message(F.chat.type == "private")
async def handle_user_message(message: types.Message, state: FSMContext):
    user_id = message.from_user.id
    current_state = await state.get_state()

    if user_id not in user_to_topic and current_state != SupportStates.waiting_for_issue:
        await message.answer(
            "Пожалуйста, сначала выберите категорию обращения, нажав /start",
            reply_markup=get_start_kb()
        )
        return

    if user_id not in user_to_topic:
        data = await state.get_data()
        category = data.get("category", "Обращение")
        username = f"@{message.from_user.username}" if message.from_user.username else f"ID: {user_id}"
        topic_title = f"{username} | {category}"

        try:
            forum_topic = await bot.create_forum_topic(
                chat_id=SUPPORT_GROUP_ID,
                name=topic_title[:128]
            )
            topic_id = forum_topic.message_thread_id

            user_to_topic[user_id] = topic_id
            topic_to_user[topic_id] = user_id
            await state.set_state(SupportStates.in_chat)

            info_text = (
                f"**Новое обращение**\n"
                f"Пользователь: {username} (`{user_id}`)\n"
                f"Категория: {category}"
            )
            await bot.send_message(
                chat_id=SUPPORT_GROUP_ID,
                message_thread_id=topic_id,
                text=info_text,
                parse_mode="Markdown",
                reply_markup=get_close_ticket_kb()
            )
        except Exception as e:
            logging.error(f"Ошибка при создании темы: {e}")
            await message.answer("Произошла техническая ошибка при соединении с оператором. Попробуйте позже.")
            return

    topic_id = user_to_topic[user_id]
    try:
        await message.copy_to(
            chat_id=SUPPORT_GROUP_ID,
            message_thread_id=topic_id
        )
    except Exception as e:
        logging.error(f"Ошибка пересылки сообщения от пользователя: {e}")


@dp.message(F.chat.id == SUPPORT_GROUP_ID, F.message_thread_id)
async def handle_operator_reply(message: types.Message):
    if message.from_user.is_bot or message.forum_topic_closed or message.forum_topic_created:
        return

    topic_id = message.message_thread_id
    user_id = topic_to_user.get(topic_id)

    if not user_id:
        return

    try:
        await message.copy_to(chat_id=user_id)
    except Exception as e:
        logging.error(f"Не удалось отправить ответ пользователю {user_id}: {e}")
        await message.reply("Не удалось доставить сообщение (возможно, пользователь заблокировал бота).")


@dp.callback_query(F.data == "close_ticket")
async def close_ticket(callback: types.CallbackQuery):
    topic_id = callback.message.message_thread_id
    user_id = topic_to_user.get(topic_id)

    if not user_id:
        await callback.answer("Это обращение уже закрыто.", show_alert=True)
        return

    del topic_to_user[topic_id]
    if user_id in user_to_topic:
        del user_to_topic[user_id]

    user_state = dp.fsm.get_context(bot=bot, chat_id=user_id, user_id=user_id)
    await user_state.clear()

    try:
        await bot.send_message(
            chat_id=user_id,
            text=(
                "Ваше обращение было закрыто. Если у вас остались вопросы или проблема не решена, "
                "пожалуйста, создайте новое обращение - мы обязательно поможем."
            )
        )
    except Exception as e:
        logging.error(f"Не удалось уведомить пользователя о закрытии: {e}")

    await callback.message.edit_text(
        callback.message.text + "\n\n**Обращение закрыто.**",
        parse_mode="Markdown"
    )
    try:
        await bot.close_forum_topic(chat_id=SUPPORT_GROUP_ID, message_thread_id=topic_id)
    except Exception as e:
        logging.error(f"Ошибка при закрытии темы в группе: {e}")

    await callback.answer("Обращение закрыто")


async def main():
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
