from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "sqlite+aiosqlite:////data/fontsync.db"
    storage_backend: str = "filesystem"
    font_storage_path: str = "/data/fonts"
    # Cache des aperçus légers (cf. `backend.services.preview_light`). Vide :
    # dossier `preview-cache` à côté de la base SQLite. Entièrement dérivé des
    # polices, il peut être effacé sans rien perdre.
    preview_cache_path: str = ""

    # ---------- Comptes ----------

    # Maintenance (restauration d'une sauvegarde) : les Mac sont refusés (503)
    # tant qu'elle est active, l'interface web reste ouverte aux comptes pour
    # l'audit. Posée par `scripts/restore-from-backup.sh`, retirée à la fin.
    fontsync_maintenance: bool = False

    # Création du premier admin sans passer par l'interface (installation
    # scriptée). Lus au démarrage, seulement si aucun compte n'existe ; ignorés
    # ensuite (changer le mot de passe se fait dans l'interface ou en CLI).
    fontsync_admin_email: str = ""
    fontsync_admin_password: str = ""
    # Durée d'une session navigateur sans activité. Elle glisse à l'usage.
    web_session_days: int = Field(default=30, ge=1)
    # Durée de validité d'un lien d'invitation.
    invitation_days: int = Field(default=7, ge=1)

    # Noms d'hôte acceptés dans l'en-tête `Host` en plus des défauts (IP
    # littérales, `localhost`, `*.local`, `*.ts.net`) : liste séparée par des
    # virgules, motifs `*.suffixe` admis ; `*` désactive la garde anti DNS
    # rebinding (cf. `backend.host_guard`). Lu à chaque requête.
    allowed_hosts: str = ""

    # Origines admises au handshake du WebSocket navigateur, en plus du serveur
    # lui-même et des hôtes listés dans ALLOWED_HOSTS : `scheme://hôte[:port]`
    # séparés par des virgules (cas d'un proxy qui réécrit Host). Cf.
    # `backend.host_guard.origin_is_allowed`.
    allowed_origins: str = ""

    # Documentation interactive de l'API (/docs, /redoc, /openapi.json) :
    # coupée par défaut, elle décrit toute la surface d'attaque sans token.
    # `FONTSYNC_API_DOCS=true` pour le développement (cf. DEVELOPMENT.md).
    api_docs_enabled: bool = Field(default=False, validation_alias="FONTSYNC_API_DOCS")

    # ---------- Corbeille et suppression propagée ----------

    # Purge automatique des polices supprimées depuis plus de N jours.
    # **0 = désactivée** (défaut) : la corbeille ne se vide qu'à la main. Vider
    # retire le fichier du stockage mais garde la ligne — l'empreinte survit au
    # fichier, sinon la police reviendrait au push suivant.
    trash_retention_days: int = 0

    # Garde-fous de la propagation des suppressions. Une machine qui déclare
    # avoir perdu des polices doit rester crédible : au-delà de ces seuils, la
    # disparition est mise en quarantaine (récupérable) mais **non propagée**
    # tant que l'utilisateur n'a pas confirmé.
    #
    # Le 10 août 2026, 625 fichiers ont disparu d'un coup de `~/Library/Fonts`
    # (nettoyage manuel de doublons) : sans seuil, une autre machine en aurait
    # perdu 225 automatiquement.
    #
    # Les deux seuils s'appliquent ensemble — c'est le plus contraignant qui
    # décide. Un seuil absolu réglé pour une bibliothèque de 4000 polices est
    # trop permissif pour une machine qui en a 200 ; un pourcentage seul laisse
    # passer 200 suppressions d'un coup sur une grosse bibliothèque.
    deletion_propagation_max_fonts: int = 25
    deletion_propagation_max_ratio: float = 0.05
    # Plancher : en deçà, la propagation passe toujours. Sans lui, supprimer une
    # seule police sur une machine qui en a trente serait bloqué par le
    # pourcentage, et la fonctionnalité paraîtrait cassée.
    deletion_propagation_min_fonts: int = 3

    # ---------- Appareils ----------

    # Un appareil est « en retard » quand son agent n'est pas passé depuis plus
    # de N minutes, même connecté : `listen` peut survivre à un job `sync` qui
    # ne démarre plus (cas du Mac mini, M-39). 30 = 3 × le StartInterval de 600 s.
    device_overdue_minutes: int = Field(default=30, ge=1)

    # ---------- Récolte des pierres tombales (`docs/PLAN-ETATS-FONTS.md` §3.4) ----------

    # **Défaut `False` = fail-safe.** Tant que le flag est éteint, `harvest_tombstones`
    # reste l'aperçu INERTE livré en L1 (compte et journalise, ne supprime jamais
    # rien). L'activer est le seul geste destructeur et irréversible du chantier
    # (§5.3) — G9 : le flag protège d'une erreur de raisonnement (livrer inerte,
    # lire les chiffres, puis autoriser), distincte des erreurs d'ordonnancement
    # (G7/G8) et de mesure que les autres garde-fous couvrent.
    tombstone_harvest_enabled: bool = False

    # Délai de grâce (G8) entre l'ouverture de candidature d'une pierre tombale et
    # sa récolte effective : le temps qu'un appareil qui aurait omis une
    # déclaration (fichier temporairement illisible, dossier démonté) la reprenne
    # sans qu'aucune tombe n'ait été perdue entre-temps.
    tombstone_harvest_grace_hours: int = 24

    # Plafond par passe (G9). Démarre à 5 au premier cycle réel après activation —
    # le temps de vérifier à la main qu'aucun des fichiers correspondants n'est
    # encore dans un dossier ingestible sur l'une des machines — puis remonté à
    # 200 une fois la confiance établie.
    tombstone_harvest_max_per_pass: int = 5

    # ---------- Sauvegarde automatique ----------

    # Répertoire de sauvegarde, monté en volume par l'hôte. Vide (défaut) =
    # sauvegarde désactivée : un instantané écrit dans la couche éphémère du
    # conteneur, sans volume monté, disparaîtrait au prochain redémarrage sans
    # que personne ne le remarque — mieux vaut l'absence visible d'un filet.
    # Reprend la mécanique de `scripts/backup-prod.sh` (même méthode de copie,
    # même politique write-once sur les polices) depuis le process qui sert
    # déjà la base, sans `docker exec` ni tâche planifiée externe — portable
    # sur n'importe quel hôte Docker, pas seulement un NAS Synology.
    backup_dir: str = ""

    # ---------- Version et mise à jour ----------

    # Version de l'image, injectée au build (cf. Dockerfile `ARG`). Vide en
    # développement — l'interface affiche alors « dev », ce qui est la vérité.
    fontsync_version: str = ""

    # Mise à jour à la demande depuis l'interface. FontSync ne touche **jamais**
    # au socket Docker : il délègue à un conteneur Watchtower voisin, qui seul
    # détient ce privilège. Sans ces deux valeurs, le bouton est simplement
    # absent de l'interface (l'endpoint répond 503).
    watchtower_url: str = ""
    watchtower_token: str = ""

    # S3 settings (utilisés si storage_backend == "s3")
    s3_endpoint: str = ""
    s3_bucket: str = ""
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_region: str = ""

    model_config = {"env_prefix": ""}


settings = Settings()
