from datetime import datetime, timedelta, timezone
from typing import Optional, Union


CHINA_TZ = timezone(timedelta(hours=8))
CHINA_TIME_ZONE = "Asia/Shanghai"
CHINA_TIME_LABEL = "中国大陆时间/北京时间"


def china_now():
    # type: () -> datetime
    return datetime.now(CHINA_TZ)


def china_now_iso():
    # type: () -> str
    return china_now().isoformat(timespec="seconds")


def china_now_text():
    # type: () -> str
    return china_now().strftime("%Y-%m-%d %H:%M:%S")


def china_now_hms():
    # type: () -> str
    return china_now().strftime("%H:%M:%S")


def china_today():
    # type: () -> str
    return china_now().strftime("%Y-%m-%d")


def china_iso_from_datetime(value):
    # type: (datetime) -> str
    if value.tzinfo is None:
        value = value.replace(tzinfo=CHINA_TZ)
    else:
        value = value.astimezone(CHINA_TZ)
    return value.isoformat(timespec="seconds")


def china_datetime_from_timestamp(value):
    # type: (Union[int, float]) -> Optional[datetime]
    number = float(value)
    if number <= 0:
        return None
    if number > 10000000000:
        number = number / 1000
    return datetime.fromtimestamp(number, CHINA_TZ)


def china_iso_from_timestamp(value):
    # type: (Union[int, float]) -> Optional[str]
    converted = china_datetime_from_timestamp(value)
    if converted is None:
        return None
    return converted.isoformat(timespec="seconds")


def china_date_from_timestamp(value):
    # type: (Union[int, float]) -> Optional[str]
    converted = china_datetime_from_timestamp(value)
    if converted is None:
        return None
    return converted.strftime("%Y%m%d")
