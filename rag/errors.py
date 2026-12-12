"""Понятные сообщения вместо вывода сетевых исключений с потенциальными секретами."""
def explain(exc):
    name = type(exc).__name__
    code = getattr(exc, 'status_code', None)
    if name == 'Timeout' and type(exc).__module__.startswith('filelock'):
        return 'Другой импорт ещё строит индекс. Дождитесь его завершения и повторите загрузку.'
    if name == 'AuthenticationError' or code == 401:
        return ('Сервер отклонил API-ключ (401). Проверьте провайдера и ключ в .env. '
                'Ключ Groq подходит к api.groq.com, DeepSeek — к api.deepseek.com. '
                'После изменения .env остановите сервер Ctrl+C и запустите заново.')
    if code == 402:
        return 'Недостаточно средств у API-провайдера (402). Выберите бесплатный тариф Groq или пополните баланс своего провайдера.'
    if code == 403:
        return 'Доступ запрещён (403). Проверьте доступность сервиса в своей стране и разрешения проекта/модели.'
    if name == 'RateLimitError' or code == 429:
        return ('Достигнут лимит API (429). Подождите минуту; при суточном лимите — до сброса квоты. '
                'Снизьте CONTEXT_CHARS и число повторов. Автоматического перехода на платный тариф нет.')
    if code == 404:
        return 'Модель или адрес API не найдены (404). Проверьте LLM_MODEL, LIGHT_MODEL и адрес провайдера в .env.'
    if name in ('APITimeoutError', 'APIConnectionError', 'ConnectionError', 'Timeout'):
        return 'Не удалось связаться с сервисом. Проверьте интернет и доступность API; повторите запрос позже.'
    if name == 'ValidationError':
        return 'Модель дважды вернула JSON неправильной структуры. Ответ не принят. Попробуйте другую LIGHT_MODEL или уточните вопрос.'
    if name == 'BadRequestError':
        return 'API отклонил параметры запроса (400). Проверьте поддержку JSON mode выбранной моделью и уменьшите размер контекста.'
    if isinstance(exc, (ValueError, FileNotFoundError)):
        return str(exc)
    if name == 'FileURLRetrievalError':
        return 'Google Drive не отдал файл: проверьте общий доступ или скачайте его вручную и выберите способ «Файл».'
    return f'Операция не завершена ({name}). Проверьте формат данных и настройки. Технический текст ошибки не публикуется.'
