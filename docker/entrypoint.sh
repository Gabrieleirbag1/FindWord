#!/bin/sh
set -e

# Applique les migrations à chaque démarrage (sans effet si la base est à jour)
python manage.py migrate --noinput

# --proxy-headers : récupère l'IP réelle du client transmise par Apache
exec daphne -b 0.0.0.0 -p 8000 --proxy-headers findword.asgi:application
