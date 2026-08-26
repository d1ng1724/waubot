import pytest

from config import _parse_alert_times


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("09:00", [(9, 0)]),
        ("09:00,18:00", [(9, 0), (18, 0)]),
        (" 9:5 , 23:59 ", [(9, 5), (23, 59)]),   # 공백과 한 자리 표기 허용
        ("00:00", [(0, 0)]),
        ("09:00,,18:00", [(9, 0), (18, 0)]),     # 빈 항목은 건너뛴다
    ],
)
def test_유효한_값을_파싱한다(raw, expected):
    assert _parse_alert_times(raw) == expected


@pytest.mark.parametrize(
    "raw, 이유",
    [
        ("25:00", "범위"),
        ("09:60", "범위"),
        ("-1:00", "범위"),
        ("9시", "형식"),
        ("09:00:00", "형식"),
        ("0900", "형식"),
        ("", "비어"),
        (" , ", "비어"),
    ],
)
def test_잘못된_값은_이유를_밝히며_실패한다(raw, 이유):
    # 검증이 없으면 tasks.loop 생성 지점에서 맥락 없는 ValueError로 터진다
    with pytest.raises(ValueError, match=이유):
        _parse_alert_times(raw)
