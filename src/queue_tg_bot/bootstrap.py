from __future__ import annotations

import asyncio
import json

from telegram import Bot

from queue_tg_bot.config import load_config


async def main() -> None:
    config = load_config()
    bot = Bot(token=config.bot_token)

    me = await bot.get_me()
    print("Bot info:")
    print(f"  id: {me.id}")
    print(f"  username: @{me.username}")
    print(f"  first_name: {me.first_name}")
    print()

    updates = await bot.get_updates(timeout=5)
    if not updates:
        print("No updates found.")
        print("Write to the bot in private chat and send a test message in the group chat, then run this command again.")
        return

    print("Recent updates:")
    for update in updates:
        print("=" * 60)
        print(f"update_id: {update.update_id}")

        if update.message:
            message = update.message
            chat = message.chat
            user = message.from_user

            print("message:")
            print(f"  chat_id: {chat.id}")
            print(f"  chat_type: {chat.type}")
            print(f"  chat_title: {chat.title}")
            print(f"  message_thread_id: {message.message_thread_id}")
            print(f"  from_user_id: {user.id if user else 'unknown'}")
            print(f"  from_username: @{user.username}" if user and user.username else "  from_username: None")
            print(f"  text: {message.text}")
            continue

        if update.poll_answer:
            answer = update.poll_answer
            print("poll_answer:")
            print(f"  user_id: {answer.user.id}")
            print(f"  poll_id: {answer.poll_id}")
            print(f"  option_ids: {answer.option_ids}")
            continue

        print(json.dumps(update.to_dict(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
