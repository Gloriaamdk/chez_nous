# Application de gestion locative

## Objectif
Créer une application en français pour une propriétaire qui gère plusieurs
logements dans plusieurs villes et pays. Le studio et le chambre-salon sont
ses deux premiers logements. Elle peut en ajouter d’autres depuis son téléphone.
Elle loue à la nuitée et au mois. Ses réservations proviennent d’Airbnb, de
WhatsApp et du téléphone.

## Organisation du projet
- backend/ contient l’API en Python avec Django et Django REST Framework.
- frontend/ contient l’interface en React avec Vite.
- Django gère la base de données, les disponibilités et les calculs financiers.
- React affiche les données de l’API et les formulaires de saisie.
- Garder AGENTS.md à la racine du projet, à côté de backend/ et frontend/.

## Expérience utilisateur
- Concevoir les écrans en priorité pour le téléphone, en français et en FCFA.
- Faire du tableau de bord l’écran d’accueil.
- Pendant un appel, la propriétaire doit pouvoir choisir deux dates, voir quel
  logement est libre, confirmer le séjour et enregistrer l’acompte.
- Conserver les dates et le logement choisis quand elle passe du calendrier
  au formulaire de réservation.

## Fonctionnalités prévues
- Tableau de bord : ajouter et modifier les logements (nom, type, ville et pays),
  filtrer les cartes par pays, puis voir le statut de chaque logement, les
  prochaines arrivées et départs, les encaissements, les dépenses et les sommes
  restant à recevoir.
- Calendrier : afficher les logements et empêcher les doubles réservations.
  Un départ et une arrivée le même jour sont possibles pour un même logement.
- Réservations : gérer les séjours à la nuitée et au mois, le contact du client,
  le canal de réservation, les acomptes et les échéances mensuelles.
- Finances : distinguer le montant prévu du montant réellement encaissé.
 Rattacher chaque paiement à sa réservation et chaque dépense au logement concerné.
 Catégories de dépenses, import et export Excel, bénéfice net recalculé par Django.
- Rapports : générer automatiquement un bilan hebdomadaire et mensuel avec
  l’occupation, les encaissements et les dépenses, par logement et au total.
  Permettre de comparer les résultats à la période précédente.
- Airbnb : les calendriers passent par les liens iCal des hôtes. L’appli
 importe les séjours et les blocages, et publie un lien pour bloquer sur
 Airbnb les nuits prises par WhatsApp ou par téléphone. Les e-mails de
 confirmation complètent le nom, les voyageurs, le versement prévu et le code.
 Afficher la date et le résultat de la dernière synchronisation, et ceux de
 la dernière lecture des e-mails.

## Méthode de travail
Avancer étape par étape. Après chaque étape, expliquer en français ce qui a été
créé, comment le vérifier sur Windows et quelle est la prochaine étape.
Mettre à jour la section Avancement après chaque vérification.

## Avancement
- Terminé : version de Python vérifiée sur le PC (Python 3.14.0).
- Terminé : backend Django initialisé et vérifié.
  - Environnement virtuel : `backend/.venv/`.
  - Django 5.2.19 et Django REST Framework 3.18.3, enregistrés dans `backend/requirements.txt`.
  - Projet : `backend/manage.py` et `backend/config/settings.py`.
  - `rest_framework` et `chez_nous` activés dans `INSTALLED_APPS`.
  - Base locale SQLite : `backend/db.sqlite3`.
  - Migrations appliquées : admin, auth, contenttypes, sessions.
- Terminé : structure de travail créée et vérifiée.
  - Application métier `backend/chez_nous/` : `apps.py`, `models.py`, `views.py`, `serializers.py`, `urls.py`, `admin.py`, `migrations/`.
  - `GET /api/status/` renvoie `{"status": "ok"}`.
  - Frontend React + Vite (Node.js 26.1.0, npm 12.0.2) dans `frontend/`.
  - Cinq pages en français, tableau de bord en premier, navigation en bas d’écran.
  - Le tableau de bord affiche la connexion : `Connexion établie : {"status":"ok"}`.
  - `manage.py check` : aucun problème (0 silenced).
  - `npm run build` : compilation réussie.
- Terminé : logements gérés depuis le téléphone, vérifié.
  - Modèle `Logement` : identifiant stable, nom, type, pays et ville.
  - Types : Studio, Chambre-salon, Appartement, Maison, Autre.
  - Pays proposés avec leurs libellés français.
  - API : lister, ajouter et modifier. Un logement incomplet affiche « Localisation à compléter ».
  - Tableau de bord : bouton « Ajouter un logement », cartes, modification et filtre « Tous les pays ».
  - Exemples de deux studios (France et Cameroun) créés seulement dans une base de test.
  - La base de travail `backend/db.sqlite3` ne contient aucun logement inventé.
- Terminé : réservations, paiements et dépenses, vérifiés.
  - Séjour à la nuitée ou au mois, avec client, téléphone et canal (Airbnb, WhatsApp, téléphone).
  - Un départ et une arrivée le même jour sont possibles ; un chevauchement est refusé.
  - Le calendrier garde les dates et le logement choisis pour le formulaire de réservation.
  - L’acompte est un encaissement. Le prévu, l’encaissé et le reste sont calculés par Django, en FCFA.
  - Une location au mois crée une échéance par mois. Une dépense est rattachée à un logement.
  - Essai dans le navigateur, puis effacé : la base de travail ne contient pas cet exemple.
- Terminé : rapports hebdomadaires et mensuels, vérifiés.
  - Bilan d’occupation, d’encaissements et de dépenses, par logement et au total.
  - Chaque bilan est comparé à la semaine ou au mois précédent.
  - Les exemples chiffrés restent dans la base de test.
- Terminé : configuration du backend sécurisée, vérifiée.
  - `SECRET_KEY`, `DEBUG` et `ALLOWED_HOSTS` sont lus avec `django-environ` (épinglé dans `backend/requirements.txt`).
  - Aucune clé n’est versionnée. Le modèle sans secret est `backend/.env.example`.
  - `DEBUG` est faux tant qu’il n’est pas défini. En local, l’exemple active `DEBUG` et autorise localhost.
  - Le `.gitignore` ignore `.env`, les environnements virtuels à la racine, `media/` et `staticfiles/`.
  - Langue `fr-fr`, fuseau `Africa/Lome`, `USE_TZ` reste activé.
  - L’ancienne clé publiée est compromise : en générer une nouvelle dans `backend/.env`.
  - `manage.py check` et `manage.py test` passent. L’API locale répond toujours sur `/api/status/`.
- Terminé : accès réservé à la propriétaire, vérifié.
  - Session Django et jeton CSRF, via le proxy Vite. Le cookie de session est HttpOnly.
  - `IsAuthenticated` par défaut. `GET /api/status/` reste public.
  - `POST /api/auth/connexion/`, `POST /api/auth/deconnexion/`, `GET /api/auth/moi/`, `GET /api/auth/csrf/`.
  - Écran de connexion en français, bouton « Se déconnecter », retour à cet écran si la session expire.
  - `src/api.js` envoie le cookie (`credentials: 'include'`) et l’en-tête `X-CSRFToken`.
  - Le compte se crée avec `python manage.py createsuperuser`. Les autres comptes se créent dans l’admin Django.
  - `manage.py check` : aucun problème. `manage.py test` : 19 tests, OK. `npm run build` : compilation réussie.
  - Parcours navigateur : mot de passe refusé, connexion, pages, déconnexion, session expirée.
- Terminé : statut du jour, modification et annulation des réservations, anti-chevauchement, vérifiés.
  - Le tableau de bord n’affiche plus le JSON de `/api/status/`. Django calcule le résumé du jour et le statut de chaque logement : libre, occupé (client et date de départ), arrivée, départ, ou les deux le même jour.
  - Une réservation se modifie (dates, client, montant). Les échéances sont recréées seulement si le calendrier ou le montant change. Les paiements restent : ils sont liés à la réservation, pas aux échéances.
  - Une réservation annulée reste dans l’historique, libère les dates et sort du prévu. L’argent déjà encaissé n’est pas effacé : il est isolé dans « Encaissé sur un séjour annulé », pour un remboursement éventuel. Il ne réduit pas le reste à recevoir des autres séjours.
  - Chaque nuit occupée est unique par logement (le jour du départ n’est pas occupé). SQLite prend le verrou d’écriture au début de la transaction ; PostgreSQL utilisera le verrou de ligne. La même contrainte d’unicité sert aux deux.
  - Sur Windows, dans `backend`, environnement virtuel activé : `python manage.py migrate`, puis `python manage.py test`.
  - `manage.py check` : aucun problème. `manage.py test` : 30 tests, OK. `npm run build` : compilation réussie.
  - Parcours navigateur : statuts du jour, modification sans perdre l’acompte, annulation, dates libérées, encaissement conservé.
- Terminé : synchronisation Airbnb par iCal, dans les deux sens, et lecture des e-mails, vérifiées.
 - Bibliothèque `icalendar` 7.3.2, dans `backend/requirements.txt`, avec `python-dateutil` et `typing-extensions`.
 - Chaque logement a l’adresse d’export Airbnb, le nom de l’annonce, un jeton secret pour le lien public, la date et le résultat de la dernière synchro.
 - `python manage.py synchro_airbnb` et le bouton « Synchroniser maintenant » créent, mettent à jour ou annulent les séjours selon l’UID iCal. Le jour du départ n’est pas occupé. Un blocage « Not available » occupe les nuits sans montant. Un conflit avec un séjour déjà saisi est signalé, sans plantage et sans effacer les paiements.
 - Le lien `/api/logements/<id>/calendrier/<jeton>.ics` est public. Sans le bon jeton, il répond 404. Il ne contient que « Réservé », pour les séjours WhatsApp et téléphone non annulés.
 - `python manage.py synchro_airbnb --boucle --intervalle 20` relance calendriers et e-mails toutes les 20 minutes (15 à 30). La même commande, une fois, sert à la tâche planifiée Windows ou à cron.
 - `python manage.py lire_emails_airbnb` lit la boîte en IMAP, sans rien supprimer. Réglages dans `backend/.env` : hôte, port, utilisateur, mot de passe d’application, dossier, expéditeurs. Les messages déjà lus sont reconnus par leur Message-ID. Le corps du message n’est pas enregistré.
 - Un e-mail avant le calendrier crée le séjour ; le calendrier le retrouve par le code ou par les dates, sans doublon. Une annulation garde l’historique et les encaissements. Le versement de l’e-mail devient le montant prévu, pas un encaissement.
 - Sur Windows, dans `backend`, environnement virtuel activé : `python -m pip install -r requirements.txt`, puis `python manage.py migrate`, puis `python manage.py test`.
 - `manage.py check` : aucun problème. `manage.py test` : 53 tests, OK. `npm run build` : compilation réussie.
 - Parcours navigateur : fiche du logement (lien Airbnb, lien à copier, résultat, bouton), réservation à compléter, blocage, dernière lecture des e-mails.
- Terminé : refonte de l’interface, vérifiée sur téléphone et sur ordinateur.
  - Identité du logo : vert sapin `#1F3D33`, caramel `#C08A55`, crème `#F8F0E4`. Le logo est un SVG (maison, « Chez », « nous », filet, « FEEL AT HOME ») et un PNG, dans `frontend/public/`.
  - Titres en Playfair Display, texte en Inter. Les deux polices sont dans `frontend/src/fonts/`, sans paquet supplémentaire.
  - Écran de connexion avec le logo en grand et « Feel at home ».
  - Accueil : « Bonjour », résumé du jour, prochaines arrivées et départs, actions rapides.
  - Navigation : Accueil, Réservations, Logements, Argent, Plus. Le calendrier et les rapports sont dans Plus. Le logo est dans l’en-tête. « Se déconnecter » reste en haut.
  - Application installable : `frontend/public/manifest.webmanifest`, icônes 192 et 512, apple-touch-icon, favicon, `theme-color`. Pas de service worker.
  - Aucun changement de backend. `manage.py test` : 53 tests, OK. `npm run build` : compilation réussie.
  - Parcours navigateur : mot de passe refusé, connexion, accueil, réservation préremplie depuis le calendrier, fiche logement, déconnexion. Sur grand écran, le menu est à gauche.
- Terminé : import et export Excel des dépenses, et bénéfice net recalculé, vérifiés.
  - Catégorie sur chaque dépense (Ménage, Entretien/Réparations, Électricité/Eau, Internet, Fournitures, Commission Airbnb, Taxes, Autre). Migration `0005_depense_categorie`.
  - `openpyxl` 3.1.5 dans `backend/requirements.txt`. Modèle `.xlsx` : colonnes Date, Logement, Catégorie, Montant (FCFA), Note, mode d’emploi, listes déroulantes des logements et des catégories, ligne d’exemple.
  - Import `.xlsx` et `.csv` (séparateur `;` ou `,`, UTF-8 avec BOM). Aperçu avec le numéro de ligne, puis confirmation : seules les lignes valides cochées sont enregistrées, dans une transaction. Doublon probable (même date, logement, montant, note) non repris, sauf si on le coche.
  - Export `.xlsx` filtrable par période et par logement, avec une feuille Synthèse (revenus, dépenses, bénéfice, par logement et par mois).
  - `GET /api/synthese/` calcule le bénéfice net (encaissé − dépenses), par logement et par mois. Argent et l’accueil affichent ces totaux et les rechargent après un ajout, une modification, une suppression ou un import.
  - Sur Windows, dans `backend`, environnement virtuel activé : `python -m pip install -r requirements.txt`, puis `python manage.py migrate`, puis `python manage.py test`.
  - `manage.py check` : aucun problème. `manage.py test` : 64 tests, OK. `npm run build` : compilation réussie.
  - Parcours navigateur : Argent (totaux, bénéfice, boutons Excel), aperçu d’import sur téléphone, accueil à jour après une dépense.
- Prochaine étape : publier l’application sur une adresse internet, pour qu’Airbnb puisse lire le lien d’export. Tant que le site n’est que sur le PC, l’import (Airbnb vers l’appli) fonctionne ; l’export (l’appli vers Airbnb) attend que ce lien soit joignable.