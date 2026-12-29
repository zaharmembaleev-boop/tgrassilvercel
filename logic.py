import re
JOIN = 'согласен на рекламную рассылку'
FOOT = '\n\nДля отписки ответьте СТОП.'
def names(line):
    result = {}
    for item in re.split(r'[,;\s]+', line.strip()):
        if not item:
            continue
        if not re.fullmatch(r'@?[a-zA-Z][a-zA-Z0-9_]{0,31}', item):
            raise ValueError('Нужны только юзернеймы через пробел или запятую.')
        result[item.lstrip('@').lower()] = None
    if not result:
        raise ValueError('Пустой список.')
    return list(result)

def render(template, name, first):
    body = re.sub(r'\{(username|name)\}',lambda m: '@'+name if m[1]=='username' else first or '@'+name,template)
    msg = body + FOOT
    if len(msg.encode('utf-16-le')) > 8192:
        raise ValueError('Слишком длинное сообщение.')
    return msg

async def consent(client,user,require_chat_opt_in=True):
    async for m in client.iter_messages(user,limit=100):
        if m.out or m.fwd_from or m.sender_id != user.id:
            continue
        s = ' '.join((m.raw_text or '').lower().split())
        if re.search(r'\b(стоп|stop|отписка|отписаться|отпишите)\b',s):
            return False
        if s == JOIN and not m.edit_date:
            return True
    return not require_chat_opt_in
