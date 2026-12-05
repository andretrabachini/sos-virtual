#!/bin/sh
set -eu
: "${DATABASE_URL:?Configure DATABASE_URL before starting}"
python -c 'from app import app, db; from servicos.migracoes import aplicar_migracoes; ctx = app.app_context(); ctx.push(); db.create_all(); aplicar_migracoes(db); ctx.pop()'
exec gunicorn --bind "0.0.0.0:${PORT:-8080}" --workers 1 --threads 4 app:app
