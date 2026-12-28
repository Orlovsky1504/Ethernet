"""Platform independent logic added in 1.34: a second start of the program,
the pace towards the daily limit and the list of news."""
import datetime
import os
import time

SHOW_REQUEST = "show.request"  # a second start leaves it for the first
ANSWER_WAIT = 4.0              # seconds; the window looks once a second

PACE_SAMPLES = 600             # the last ten minutes
PACE_LEAST = 60                # less than a minute says nothing
PACE_SLOW = 10 * 1024          # bytes a second; slower never matters today

QUICK_LIMITS = ((500, "500 МБ"), (1024, "1 ГБ"), (2048, "2 ГБ"),
                (5120, "5 ГБ"))

NEWS = (
    "Щелчок по заголовку столбца сортирует таблицы в окнах инструментов.",
    "«Расход по неделям»: сравнение недель и выгрузка в CSV.",
    "Лимит отдачи за день для всех программ вместе.",
    "Журнал загрузок: поиск по программе и итоги по программам.",
    "Поиск программы понимает неверную раскладку; окна с отчётами можно "
    "сохранить в файл; мини-окно ставится в угол экрана.",
    "Исправлено: повреждённый журнал загрузок или рекорды в файле данных "
    "останавливали учёт и журнал; выделение в журнале переходило на другую "
    "запись.",
)


def ask_to_show(folder, wait=ANSWER_WAIT, sleep=time.sleep):
    """Ask the running program to show its window. True if it did."""
    path = os.path.join(folder, SHOW_REQUEST)
    try:
        with open(path, "w"):
            pass
        for _ in range(int(wait / 0.1)):
            sleep(0.1)
            if not os.path.exists(path):
                return True
        os.remove(path)  # an older version, or another account
    except OSError:
        pass
    return False


def runs_out_at(left, samples, now):
    """"18:40" if the bytes left will be used before midnight at the pace of
    the last minutes, else None. samples: [(down, up)] bytes a second."""
    recent = list(samples)[-PACE_SAMPLES:]
    if left <= 0 or len(recent) < PACE_LEAST:
        return None
    pace = sum(down + up for down, up in recent) / len(recent)
    if pace < PACE_SLOW:
        return None
    midnight = datetime.datetime.combine(
        now.date() + datetime.timedelta(days=1), datetime.time())
    seconds = left / pace
    if seconds >= (midnight - now).total_seconds():
        return None
    return f"{now + datetime.timedelta(seconds=seconds):%H:%M}"
