import numpy as np
from PIL import Image, ImageDraw

from hisaab_worker.preprocess import remove_table_lines


def page_with_grid() -> Image.Image:
    """A 2480x3508 white page: a bordered 2x2 table plus short 'glyph' strokes inside cells."""
    img = Image.new("L", (2480, 3508), 255)
    d = ImageDraw.Draw(img)
    for y in (500, 800, 1100):
        d.line([(200, y), (2200, y)], fill=0, width=4)  # horizontal rules
    for x in (200, 1200, 2200):
        d.line([(x, 500), (x, 1100)], fill=0, width=4)  # vertical rules
    d.rectangle([300, 600, 340, 650], fill=0)  # glyph-sized blob in a cell
    d.line([(400, 620), (430, 620)], fill=0, width=4)  # a short dash, like a minus sign
    return img


def test_long_rules_removed_and_short_strokes_kept() -> None:
    out = np.array(remove_table_lines(page_with_grid()))
    assert out.shape == (3508, 2480)
    assert out[500, 700] == 255 and out[800, 1700] == 255  # horizontal rule gone
    assert out[650, 1200] == 255 and out[950, 200] == 255  # vertical rule gone
    assert out[625, 320] == 0  # glyph blob survives
    assert out[620, 415] == 0  # short dash survives


def test_page_without_lines_is_unchanged() -> None:
    img = Image.new("L", (1000, 1400), 255)
    ImageDraw.Draw(img).rectangle([100, 100, 140, 150], fill=0)
    assert np.array_equal(np.array(remove_table_lines(img)), np.array(img))


def test_thick_strokes_of_a_large_heading_survive() -> None:
    """A 40 pt bold 'I' at 300 DPI: ~25 px wide, ~150 px tall, longer than the line threshold."""
    img = Image.new("L", (2480, 3508), 255)
    ImageDraw.Draw(img).rectangle([300, 200, 325, 350], fill=0)
    out = np.array(remove_table_lines(img))
    assert out[275, 312] == 0


def test_right_aligned_digit_column_survives() -> None:
    """'1'-like strokes stacked in table rows (30 px glyphs, 10 px row gaps) aren't a line."""
    img = Image.new("L", (2480, 3508), 255)
    d = ImageDraw.Draw(img)
    for y in range(500, 1500, 40):
        d.rectangle([2000, y, 2004, y + 29], fill=0)
    out = np.array(remove_table_lines(img))
    assert out[515, 2002] == 0 and out[1425, 2002] == 0
