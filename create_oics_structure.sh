#!/usr/bin/env bash

set -e

echo "Creating OICS project structure..."



# ---- Files ----
touch \
oics/config/__init__.py \
oics/config/urls.py \
oics/config/asgi.py \
oics/config/wsgi.py

touch \
oics/config/settings/base.py \
oics/config/settings/development.py \
oics/config/settings/production.py


# ---- Permissions ----
chmod +x oics/scripts/*.sh

echo "OICS project structure created successfully ✅"
