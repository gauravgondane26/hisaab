import pytest

from hisaab_api.documents import detect_type


@pytest.mark.parametrize(
    ("head", "expected"),
    [
        (b"%PDF-1.7\n...", ("application/pdf", "pdf")),
        (b"\x89PNG\r\n\x1a\n\x00\x00", ("image/png", "png")),
        (b"\xff\xd8\xff\xe0JFIF", ("image/jpeg", "jpg")),
        (b"GIF89a", None),
        (b"# just markdown", None),
        (b"", None),
    ],
)
def test_detect_type_by_magic_bytes(head: bytes, expected) -> None:
    assert detect_type(head) == expected
