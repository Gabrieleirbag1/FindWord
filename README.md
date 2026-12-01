
# FindWord 📝  
Découvrez [FindWord](https://findword.missclick.net), le mini-jeu en ligne où vous cherchez à avoir la même intuition que vos amis !

*Disponible uniquement en français 🇫🇷*

## Développement

```bash
python3 manage.py runserver 8005      # serveur ASGI (daphne) : HTTP + WebSocket
python3 manage.py test findapp        # tests (SQLite + channels en mémoire)
```

Ajouter `DJANGO_DEBUG=1` devant `runserver` pour servir les fichiers statiques en local.

## Déploiement (Docker)

Tout le site tourne dans Docker : `web` (Django/daphne), `static` (nginx), `db` (MySQL), `redis`.
Apache ne fait que le HTTPS et le proxy vers les conteneurs (`deploy/apache/findword.conf`).

### Mise à jour du site

```bash
docker compose up -d --build
```

### Première installation

Aucun fichier de configuration à préparer : au premier démarrage, le service `secrets`
génère la clé Django et les mots de passe MySQL/Redis dans le volume `secrets`.
Les données MySQL sont dans le volume `db_data`. Les deux volumes sont conservés
d'un rebuild à l'autre (seul `docker compose down -v` les supprime).

1. Démarrer la base seule et y importer les données de l'ancienne base MySQL de l'hôte :
   ```bash
   mysqldump -u admin --single-transaction findword > findword.sql
   docker compose up -d --wait db
   docker compose exec -T db sh -c 'mysql -uroot -p"$(cat /secrets/db_root_password)" findword' < findword.sql
   ```
2. Démarrer le reste : `docker compose up -d --build`
3. Installer la configuration Apache puis recharger :
   ```bash
   sudo cp deploy/apache/findword.conf /etc/apache2/sites-available/findword.conf
   sudo apache2ctl configtest && sudo systemctl reload apache2
   ```
4. Arrêter l'ancien daphne lancé à la main (port 8001), devenu inutile.

Ports et sous-réseau modifiables au besoin via les variables `WEB_PORT` (8010),
`STATIC_PORT` (8011) et `DOCKER_SUBNET` (172.31.240.0/24).
