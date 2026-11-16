# 002: Synthetic invoice PDFs render in a Docker image

**Context.** PLAN.md section 10 suggests WeasyPrint for rendering invoices from HTML templates, and W1D2 requires that a seed regenerates identical files. WeasyPrint needs Pango/HarfBuzz system libraries, which aren't available natively on the Windows dev machine, and PDF bytes depend on the installed fonts.

**Choice.** Keep WeasyPrint and Jinja2 templates. Rendering runs in `deploy/docker/generator.Dockerfile` (python:3.12-slim-bookworm + Pango + `fonts-dejavu-core`), invoked by `make seed-data`. `render_pdf` passes a fixed `pdf_identifier`, and no creation date is written, so the same input gives the same bytes. CI installs the same libraries on Ubuntu to run the PDF tests.

**Why.** Pinning the OS and fonts in one image is the simplest way to make "regenerates identically" true on every machine. Ground-truth JSON doesn't depend on rendering, so a test checks the committed JSON against seed 42 everywhere, including native Windows. PDFs rendered on a different OS or font version may differ in bytes but not in content; the committed dataset is the one from the generator image.
