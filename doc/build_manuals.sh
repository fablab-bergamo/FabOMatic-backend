#!/usr/bin/env bash
# Build the PDF and Word versions of the user manuals from the Markdown sources.
#
#   doc/UI.md    -> doc/UI.pdf,    doc/UI.docx     (English)
#   doc/UI.it.md -> doc/UI.it.pdf, doc/UI.it.docx  (Italian)
#
# Requires pandoc and, for the PDF files, a LaTeX distribution with xelatex
# (TeX Live: texlive-xetex, or MiKTeX). Usage: bash doc/build_manuals.sh
set -euo pipefail
cd "$(dirname "$0")"

build() {
    local source="$1" output="$2" lang="$3"
    # The first heading is the document title: pass it as metadata instead of a chapter
    local title
    title="$(head -n 1 "$source" | sed 's/^# //')"
    for format in pdf docx; do
        tail -n +2 "$source" | pandoc --from gfm --standalone \
            --metadata title="$title" --metadata lang="$lang" \
            --pdf-engine=xelatex \
            -V geometry:margin=2cm -V colorlinks=true -V linkcolor=blue -V urlcolor=blue \
            --resource-path=. \
            --output "$output.$format"
        echo "Built doc/$output.$format"
    done
}

build UI.md UI en
build UI.it.md UI.it it
