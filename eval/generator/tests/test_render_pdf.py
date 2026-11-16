import random

import pytest

from eval.generator.invoice import build_invoice
from eval.generator.render import LAYOUTS, render_pdf

try:
    import weasyprint  # noqa: F401
except OSError:  # Pango missing (e.g. native Windows); runs in CI and the generator image
    pytest.skip("WeasyPrint system libraries not available", allow_module_level=True)


@pytest.mark.parametrize("layout", LAYOUTS)
def test_renders_a_pdf(layout: str) -> None:
    pdf = render_pdf(build_invoice(random.Random(1)), layout)
    assert pdf.startswith(b"%PDF-")
