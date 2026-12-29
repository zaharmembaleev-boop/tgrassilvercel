import getpass,secrets,asyncio
from telethon import TelegramClient
from telethon.sessions import StringSession
async def main():
    c=TelegramClient(StringSession(),int(input('API ID: ')),getpass.getpass('API HASH: ').strip())
    await c.start(phone=lambda:input('Телефон (+...): '),code_callback=lambda:getpass.getpass('Код: '),password=lambda:getpass.getpass('Пароль: '))
    print('TG_SESSION='+c.session.save())
    print('ADMIN_KEY='+secrets.token_hex(24))
    print('CRON_SECRET='+secrets.token_hex(24))
    await c.disconnect()
asyncio.run(main())
