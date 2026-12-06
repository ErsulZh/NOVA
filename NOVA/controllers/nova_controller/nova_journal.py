"""Event journal: every controller message gets a kind (task / decision / error / info) and simulation time,
is shown in the control panel (with a filter) and, outside tests, appended to NOVA/logs/journal_<date>.txt."""
from datetime import datetime
from pathlib import Path

KINDS = {'task': 'Задачи', 'decision': 'Решения', 'error': 'Ошибки', 'info': 'Прочее'}
ICONS = {'task': '▶', 'decision': '◆', 'error': '⚠', 'info': '·'}

# Start / end / cancel of a task.
_TASK = ('Еду', 'Приехала', 'Не могу доехать', 'Задача', 'Робот на станции', 'Зарядка завершена', 'Автопоездка', 'Обход дома',
         'Низкий заряд: еду', 'Низкий заряд: возвращаюсь', 'Точка обхода недоступна', 'Пауза', 'Продолжаю')
# Something went wrong or a command was refused.
_ERROR = ('Отказ', 'Ошибка', 'Некорректные', 'не обновляются', 'Застрял', 'Не удалось', 'запрещено', 'недоступ', 'Не знаю',
          'Сейчас не могу', 'Сначала', 'ТРЕВОГА', 'Аварийная остановка', 'Нет пути', 'Точка занята')
# Why the robot changed what it does.
_DECISION = ('путь', 'Препятствие', 'Объезжаю', 'Запомнила', 'Тесно', 'Манёвр', 'Снижаю', 'Восстановление', 'выбираю', 'Поиск')


def classify(message):
    """Kind of a journal message, by its wording (the controller may also pass the kind explicitly)."""
    if any(word in message for word in _ERROR):
        return 'error'
    if message.startswith(_TASK):
        return 'task'
    if any(word in message for word in _DECISION):
        return 'decision'
    return 'info'


class JournalFile:
    """Appends 'sim time | kind | message' lines; failures to write are ignored (the panel keeps working)."""
    def __init__(self, folder):
        self.path = None
        try:
            Path(folder).mkdir(parents=True, exist_ok=True)
            self.path = Path(folder) / ('journal_%s.txt' % datetime.now().strftime('%Y%m%d'))
            with self.path.open('a', encoding='utf-8') as fh:
                fh.write('--- запуск %s ---\n' % datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
        except OSError:
            self.path = None

    def write(self, sim_time, kind, message):
        if not self.path:
            return
        try:
            with self.path.open('a', encoding='utf-8') as fh:
                fh.write('%8.1f s | %-8s | %s\n' % (sim_time, kind, message))
        except OSError:
            self.path = None
