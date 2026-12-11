# syntax=docker/dockerfile:1
# rMObsidian Server: rmapi (ddvk fork) + rmc, both built from their latest source.

# 1. rmapi, the client that talks to rmfakecloud, and rmpatch, our small tool built on
#    rmapi's own sync code that updates files inside an existing notebook
FROM golang:alpine AS rmapi
ADD https://github.com/ddvk/rmapi.git#master /src
COPY rmpatch/main.go /src/cmd/rmpatch/main.go
WORKDIR /src
RUN CGO_ENABLED=0 go build -ldflags="-s -w" -o /out/rmapi . \
 && CGO_ENABLED=0 go build -ldflags="-s -w" -o /out/rmpatch ./cmd/rmpatch

# 2. The server, with rmc for converting v6 pages
FROM python:3-slim
ADD https://github.com/ricklupton/rmc.git#main /tmp/rmc
RUN pip install --no-cache-dir --root-user-action=ignore /tmp/rmc && rm -rf /tmp/rmc
RUN pip install --no-cache-dir --root-user-action=ignore fonttools
# Flow 2: notes to PDF (WeasyPrint) and PDF pages back to images (pypdfium2, for ink).
# WeasyPrint needs Pango and HarfBuzz from Debian
# (doc.courtbouillon.org/weasyprint/stable/first_steps.html). The emoji font is found by
# Pango on its own when a note uses emoji. Pygments colours code blocks; ziamath typesets
# LaTeX maths as SVG without needing a TeX installation.
RUN apt-get update && apt-get install -y --no-install-recommends \
      libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-noto-color-emoji \
 && rm -rf /var/lib/apt/lists/* \
 && pip install --no-cache-dir --root-user-action=ignore weasyprint markdown-it-py mdit-py-plugins pypdfium2 \
      pygments ziamath
# Open fonts with the same widths as the reMarkable's typed text (SIL Open Font License).
RUN python - <<'PY'
import pathlib, urllib.parse, urllib.request
base = "https://github.com/google/fonts/raw/main/ofl/"
out = pathlib.Path("/app/fonts"); out.mkdir(parents=True, exist_ok=True)
for path in ("notosans/NotoSans%5Bwdth,wght%5D.ttf", "notosans/NotoSans-Italic%5Bwdth,wght%5D.ttf",
             "ebgaramond/EBGaramond%5Bwght%5D.ttf", "ebgaramond/EBGaramond-Italic%5Bwght%5D.ttf",
             "notosans/OFL.txt"):
    name = urllib.parse.unquote(path.split("/")[-1])
    urllib.request.urlretrieve(base + path, out / name)
PY
COPY --from=rmapi /out/rmapi /out/rmpatch /usr/local/bin/
COPY rmobsidian_server.py rm_templates.py rm_writeback.py rm_text.py rm_ink.py md_pdf.py rm_convert.py /app/
COPY tools/gate_edit.py tools/gate_convert.py /app/tools/
RUN groupadd -g 1993 rmobsidian && useradd -u 1993 -g 1993 -M -d /config rmobsidian
USER 1993:1993
ENV HOME=/config \
    RMAPI_CONFIG=/config/rmapi.conf \
    PYTHONUNBUFFERED=1
ENTRYPOINT ["python", "/app/rmobsidian_server.py"]
