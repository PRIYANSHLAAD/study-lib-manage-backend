#!/usr/bin/env bash
set -euo pipefail

python manage.py backfill_document_blobs
exec gunicorn config.wsgi:application
