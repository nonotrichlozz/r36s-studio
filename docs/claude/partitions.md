# `partitions/` — accès aux fichiers de la SD

À lire quand tu touches à `partitions/` (localisation/montage des partitions, copie de fichiers, archives, éjection) ou à `safety/card_fingerprint.py::compute_boot_fingerprint`.

> Les renvois « §N » de ce texte désignent les sections de l'ancien `CLAUDE.md` monolithique (commit `930f3c9`) : §3 → `elevation-macos.md`, §4.1/§4.2 → `devices-safety.md`, §4.3 → `imaging.md`/`reset-card.md`, §4.4 → `partitions.md`, §4.5 → `detect.md`, §4.6 → `firmwares-flash.md`, §5 → `interface.md`/`assisted-wizard.md`, §6 → `packaging.md`, §8 → `testing.md` ; §1/§2/§9 restent dans `CLAUDE.md`.

> 📚 Historique détaillé (bugs corrigés, investigations) : `docs/bugs-devices-partitions.md`

Après flash, la carte R36S expose trois partitions : `BOOT`, `root`, `EASYROMS`.
`BOOT` est en FAT — montable et inscriptible nativement par les trois OS.
`root` est en ext4 et n'est pas nécessaire aux fonctions prévues.

⚠️ **Confirmé sur du vrai matériel** : `EASYROMS` est en **NTFS**, pas en FAT32
comme le supposait le brief initial. Windows et Linux y écrivent nativement.
**macOS ne peut pas y écrire** : son pilote NTFS intégré ne monte les volumes
NTFS qu'en lecture seule (pas de rapport avec la limitation TCC du §3 — un
pilote NTFS en écriture tiers, ex. Tuxera/Paragon, contournerait celle-ci). Le
module `partitions/` doit détecter ce cas précis (OS macOS + partition NTFS
détectée) *avant* toute tentative d'écriture, et afficher un message explicite
plutôt que de laisser la copie échouer avec une erreur obscure (règle §1 :
jamais de terminal, jamais de jargon pour l'utilisateur final).

**Détection NTFS sur macOS** : `_macos_filesystem` normalise toute variante contenant `ntfs` (`FilesystemType` et `Content`, insensible à la casse, ex. `Windows_NTFS`) vers `"ntfs"` ; `partitions/copy.py` vérifie en plus l'inscriptibilité réelle du point de montage (fichier sonde) avant toute copie, quel que soit l'OS. Récit du bug (`[Errno 30] Read-only file system`) dans `docs/bugs-devices-partitions.md`.

⚠️ **Confirmé sur du vrai matériel : `EASYROMS` peut aussi être en exFAT,
pas seulement en NTFS.** Rapporté sur une carte R36S branchée à un
ThinkPad Windows : `Get-Volume` y montre bien l'étiquette `EASYROMS`,
mais son `FileSystem` vaut `exFAT`, pas `NTFS` — le système de fichiers
d'EASYROMS varie donc selon le vendeur de la carte, comme `BOOT` (§4.4
ci-dessus, FAT16 ou FAT32 selon les cartes). Traiter ce champ comme un
critère d'exclusion plutôt qu'une simple info cassait deux chemins qui le
comparaient à un ensemble figé de systèmes de fichiers plausibles :
1. `imaging/system_backup.py::GAMES_PARTITION_FALLBACK_FILESYSTEMS`
   (sauvegarde « système sans les jeux », §4.3) et `partitions/
   locate.py::EASYROMS_FALLBACK_FILESYSTEMS` (repli sans étiquette,
   ci-dessus) ne listaient que FAT/NTFS — une carte dont EASYROMS
   retombe sur ce repli (étiquette absente ou non lue) et se trouve en
   exFAT y échouait avec `GamesPartitionNotFound`/`PartitionNotFound`.
   Les deux ensembles incluent désormais `"exfat"`.
2. `detect/__init__.py::detect_workflow_status` marquait `copy_games`
   `StepStatus.PLATFORM_LIMITED` sur macOS *inconditionnellement* (badge
   « PC ou Linux »), en supposant EASYROMS toujours en NTFS — alors que
   macOS écrit l'exFAT nativement, contrairement au NTFS (pilote intégré
   en lecture seule). Corrigé : `selected_easyroms_partition` (nouvelle
   fonction publique de `locate.py`, réutilise `_select_easyroms` sans
   dupliquer sa logique d'identification) donne le système de fichiers
   réel d'EASYROMS sur la carte *actuellement* branchée ; la limitation
   n'est levée que si celui-ci est *positivement* confirmé différent de
   NTFS — par défaut (aucune carte, ou EASYROMS non identifiable sur
   celle-ci), le badge reste affiché comme avant, pour garder
   l'avertissement précoce même sans carte insérée.

Ni `jobs.py::_reject_macos_ntfs_write` (compare l'exact `== "ntfs"`) ni
`_macos_filesystem` (normalise vers `"ntfs"` ou tombe sur la valeur brute
du système, `"exfat"` déjà telle quelle chez `diskutil`) n'avaient besoin
de changer : une EASYROMS exFAT sur macOS n'a jamais déclenché
`MacosNtfsWriteUnsupported` à tort, seul le badge informatif était trop
pessimiste.

⚠️ **Confirmé sur du vrai matériel** : sur une vraie carte ArkOS R36S, la
partition `BOOT` (la première du disque) **n'a aucune étiquette** — `diskutil`
l'affiche « NO NAME », type DOS_FAT_16, ~117,4 Mo. L'identifier par étiquette
seule est fragile (variable selon les versions d'ArkOS et les vendeurs) et
ratait systématiquement cette partition. `BOOT` est donc identifiée par sa
**position** (première partition du disque) et son **système de fichiers**
(FAT16 ou FAT32) ; l'étiquette « BOOT », quand elle existe, ne sert que de
repli. `EASYROMS` étant bien nommée en pratique, elle reste identifiée par
étiquette en priorité, avec un repli sur la position (troisième partition,
NTFS ou FAT32) si l'étiquette est absente.

⚠️ **Confirmé sur du vrai matériel** : sur certaines cartes R36S d'origine,
la partition de démarrage est dans un schéma **GPT** dont la première
partition est de **type EFI** (System Partition), avec malgré tout un
**FAT16 tout à fait valide** à l'intérieur — `Image`, `uInitrd`,
`extlinux/`, les `.bmp` de batterie et les `.dtb` (relevé exact :
`disk2s1` type EFI « NO NAME » 536,9 Mo FAT16, puis `disk2s2` Linux, puis
`disk2s3` Microsoft Basic Data « EASYROMS »). **macOS refuse de monter
cette partition automatiquement à cause de ce type** — `diskutil mount`
échoue — et son sondage de système de fichiers pour ce cas précis n'est
pas toujours fiable non plus (`_macos_filesystem` peut renvoyer une
chaîne vide, contrairement au cas NTFS ci-dessus où `FilesystemType` finit
toujours par contenir une variante exploitable). Un montage forcé, lui,
fonctionne : `sudo mount -t msdos /dev/diskNs1 /Volumes/POINT` donne accès
à tous les fichiers, .dtb compris.

**Corrigé en deux temps**, tous deux dans `locate.py` :
1. `PartitionInfo` porte désormais un champ `partition_type` (type de
   partition GPT/MBR, ex. `"efi"` — distinct du système de fichiers),
   renseigné sur macOS depuis `Content` (`_macos_partition_type`).
   `_select_boot` accepte la première partition dès que ce type vaut EFI
   et que le système de fichiers, quand il est connu, n'est pas
   explicitement autre chose qu'un FAT (`_looks_like_efi_boot`) — couvre
   aussi bien le cas où `_macos_filesystem` échoue à identifier le FAT
   (chaîne vide) que le cas où il y parvient malgré tout.
2. `_mount_macos` retente, quand `diskutil mount` échoue, un montage
   forcé (`_force_mount_macos` : `mount -t msdos` sur un point de montage
   temporaire, `tempfile.mkdtemp`) — seulement si le système de fichiers,
   quand il est connu, est un FAT (jamais pour une NTFS/ext4 dont l'échec
   aurait une autre cause). `unmount_forced` démonte proprement ce
   montage temporaire et supprime son dossier une fois la partition
   exploitée — ne fait rien pour un montage `diskutil`/`udisksctl`
   normal, qui reste géré par le système jusqu'à l'éjection finale comme
   avant ce correctif. Appelé après chaque usage : `extract_boot`,
   `extract_easyroms`, `inject_boot`, `copy_games` (`jobs.py`) et le
   calcul d'empreinte des étapes 1/3 du parcours de clonage (§5,
   `compute_boot_fingerprint`, `safety/card_fingerprint.py`).

⚠️ **Confirmé sur du vrai matériel : le montage forcé lui-même demande
les droits administrateur.** L'appel non élevé ci-dessus échoue en
pratique pour la même raison qu'un utilisateur normal ne peut pas monter
un périphérique brut sans passer par DiskArbitration (§3) — le test
manuel réussi utilisait `sudo mount -t msdos ...`. `partitions/` reste
volontairement sans dépendance vers `gui/` (utilisable depuis le CLI,
testable sans Qt) : `locate.py` expose donc `set_privileged_mount_hook`,
un point d'extension optionnel (`Callable[[device_path, mountpoint],
bool]`, `None` par défaut) plutôt qu'un import direct de `gui/elevate.py`.

`gui/main_window.py` l'installe au constructeur, **macOS uniquement**
(`platform.system() == "Darwin"`, jamais Linux/Windows — `pkexec`/`sudo`
et UAC n'ont pas cet équivalent léger dans ce squelette, `locate.py`
retombe sur son comportement non élevé sur ces deux OS comme avant ce
correctif), avec `MainWindow._mount_boot_privileged` : réutilise
`_get_or_create_macos_auth_session()` (§3, la même session partagée
qu'un `WorkerRunner` de backup/flash — jamais une invite mot de passe
séparée pour ce cas précis) puis délègue à `gui/elevate.py::
run_privileged_mount`, un nouveau point d'entrée synchrone (contrairement
à `launch_elevated_worker`, asynchrone et pensé pour la relance du worker
complet avec son protocole JSON Lines/fichier de progression — une
commande aussi courte qu'un montage n'en a pas besoin). Réutilise le même
chemin bas niveau que le worker (`MacosAuthorizedProcess`/
`AuthorizationExecuteWithPrivileges` si `sys.frozen` et l'API historique
disponible, `osascript … with administrator privileges` sinon) ; ni l'un
ni l'autre ne remonte de façon fiable le code de sortie de la commande
élevée elle-même, donc le succès est vérifié après coup via
`os.path.ismount(mountpoint)`, jamais supposé du simple fait qu'aucune
exception n'a été levée. `_force_mount_macos` n'appelle ce repli qu'en
tout dernier recours, après l'échec du montage forcé non élevé — jamais
d'invite avant d'en avoir réellement besoin (§5).

⚠️ **Même cas sous Windows, bug corrigé (confirmé sur du vrai matériel,
carte ArkOS 256 Go GPT, 2026-10-07)** : Windows attribue une lettre à la
partition EFI (`I:`) mais **`Get-Volume` ne renvoie aucun volume** pour
elle. `_list_windows` ne gardait que les partitions avec volume : la BOOT
disparaissait de la liste, la carte s'affichait « Carte non préparée »
(A et D « non pertinentes », flash non marqué fait) et les positions
étaient décalées d'un cran. Corrigé : une partition sans volume est gardée
**seulement si son `GptType` est EFI** (`_EFI_SYSTEM_PARTITION_GPT_TYPE`),
avec `partition_type="efi"` (comme `_macos_partition_type`) --
`_looks_like_efi_boot` l'accepte alors comme BOOT. Jamais les autres
partitions sans volume : une partition réservée Microsoft (MSR, type
`{e3c9e316-…}`) n'en a pas non plus et fausserait la détection par
position. **Lecture** : sans élévation, Windows refuse l'accès à cette
partition (`I:\` comme son chemin GUID : « accès refusé ») ; **en
administrateur, elle se lit normalement** (vérifié : `Image`, `extlinux/`,
`.bmp`, `.dtb`) -- les étapes A/D, qui passent par le worker élevé, en
ont l'usage. **« Identifier ma console »** (sans élévation) : corrigé
aussi, voir `elevation-macos.md` (« Identification élevée sous Windows ») --
l'accès refusé n'est plus confondu avec « aucun `.dtb` » (`IdentifyFailure
Reason.ACCESS_DENIED`) et la lecture repasse par le worker élevé.

**Vérifié séparément** : la reconnaissance d'EASYROMS fonctionne aussi
sur ce schéma GPT, où son type de partition est « Microsoft Basic Data »
(confirmé sur du vrai matériel) plutôt que « Windows_NTFS » comme sur les
cartes MBR (bug déjà corrigé plus haut) — sans changement de code
nécessaire : `_select_easyroms` la retrouve par étiquette, indépendamment
de `partition_type`, et `FilesystemType` reste `"ntfs"` pour ce type de
partition ordinaire (contrairement au cas EFI ci-dessus, `diskutil` le
probe normalement).

Montage : attendre l'apparition automatique du volume (Windows/macOS le font seuls),
avec une temporisation et un contrôle. Sur Linux, `udisksctl mount` évite d'avoir
besoin des droits root pour cette étape.

Sous Windows, `_list_windows` ré-associe explicitement chaque volume à son
`PartitionNumber` d'origine dans la boucle PowerShell (`Get-Volume` ne préserve
pas l'ordre de son entrée) puis retrie côté Python sur ce champ — sans ça,
l'ordre des partitions rapporté peut varier d'un appel à l'autre. Une taille de
volume à `0` (partition dont Windows ne reconnaît pas le système de fichiers,
ex. la partition Linux ext4) est traitée comme inconnue (`None`), jamais comme
une vraie partition vide, pour ne pas fausser les estimations de taille.

**Partition sans lettre de lecteur sous Windows** (récit du faux « carte défaillante » dans `docs/bugs-devices-partitions.md`) :

**Corrigé en deux temps**, tous les deux dans `locate.py`/`gui/main_
window.py` :
1. **Monter sans lettre de lecteur, sans élévation.** Chaque volume a
   aussi un chemin GUID stable (`\\?\Volume{...}\`, propriété
   `AccessPaths` de `Get-Partition`, distincte de `Get-Volume`) —
   confirmé lisible sur du vrai matériel (`os.listdir`/`open`, sans
   élévation, sans lettre de lecteur assignée) : une identification
   complète (lecture des `.dtb`, reconnaissance du modèle) a réussi en
   passant directement par ce chemin. `_list_windows` (dans la même
   boucle PowerShell qui ré-associe déjà `PartitionNumber`, voir plus
   haut) récupère désormais aussi ce chemin (`VolumeGuidPath`) et
   l'utilise comme `mountpoint` quand aucune lettre n'est disponible —
   `locate_mounted` n'a alors même plus besoin d'attendre : le montage
   est déjà là dès le premier appel. Respecte §4.4 (l'identification
   doit rester non privilégiée) : aucune élévation n'est nécessaire,
   c'est un simple chemin de fichier alternatif vers le même volume.

Bénéfice au passage : ce repli sert `_list_windows` pour *toute*
opération sur une partition sans lettre de lecteur, pas seulement
l'identification — extraction du BOOT (étape A) comprise, qui aurait
échoué de la même façon sur une carte avec cette même particularité.

**Lettre de lecteur pour l'espace de jeux (Windows, 2026-10-17,
`partitions/drive_letter.py`).** Constaté sur du vrai matériel : après
l'agrandissement d'EASYROMS par dArkOSen au premier démarrage (19,62 Go sur
32 Go), Windows ne lui donne plus de lettre -- invisible dans l'Explorateur,
lettre posée à la main avec `Set-Partition -NewDriveLetter` (élevé). Chaque
liste de cartes (`MainWindow._list_devices_with_diagnostics`, point commun
des deux modes) appelle `_check_games_drive_letters` : détection sans
élévation sur un thread (`GamesDriveLetterRunner`, EASYROMS dont le
`mountpoint` est le chemin GUID), au plus une fois toutes les 20 s par carte
et jamais pendant une opération ; s'il manque une lettre, worker élevé
`assign-letter` (`Add-PartitionAccessPath -AssignDriveLetter`, même
mécanisme qu'après un formatage, rien n'est écrit sur la carte donc pas de
`ConfirmDialog`). Une seule invite UAC par carte branchée (oubliée quand une
liste la voit débranchée) ; refusée : message « Relance R36S Studio pour
réessayer ». Journal : « L'espace de jeux de ta carte est disponible sous
K: dans l'Explorateur. » + `[diagnostic] espace de jeux : système de
fichiers exFAT, NoDefaultDriveLetter=…` (système de fichiers réel lu par
`Get-Volume`). STORAGE (ext4) n'est jamais concernée. Les tests stubent la
détection (`conftest.py`, marqueur `real_drive_letter_check`).

Copie de fichiers : parcours récursif avec cumul d'octets pour la progression, puis
`fsync` et démontage propre à la fin. `partitions/copy.py::_walk_files`
(`os.scandir()` récursif) énumère et récupère taille/type de fichier en un seul
passage — un aller-retour séparé par fichier (`Path.rglob` + `Path.stat()`)
dégraderait en O(n²) sur un dossier à dizaines de milliers de fichiers, un
système de fichiers FAT/exFAT parcourant sa table de répertoire linéairement à
chaque recherche par nom.

⚠️ **Correction de conception** : la première version de ce brief ne décrivait que
l'*injection* (BOOT/EASYROMS sauvegardés → carte neuve), en supposant à tort que
l'utilisateur disposait déjà de ces fichiers. Le vrai parcours enchaîne **deux
cartes** (l'ancienne, déjà en usage, puis la neuve) et nécessite donc aussi
l'**extraction** : copier le BOOT et l'EASYROMS de l'ancienne carte vers
l'ordinateur, avant de pouvoir les réinjecter sur la neuve. `partitions/jobs.py`
fournit donc `extract_easyroms`, symétrique de `copy_games` (même montage de la partition source, mais copie dans le sens
partition → dossier de l'ordinateur plutôt que l'inverse). L'extraction
d'EASYROMS ne lève jamais `MacosNtfsWriteUnsupported` : elle ne fait que lire la
partition, et macOS monte nativement le NTFS en lecture seule — la limitation
d'écriture ne concerne que l'injection (étape E, sur la carte neuve).
`extract_boot`/`inject_boot` (ex-étapes A/D) ont été retirées le 2026-10-14 :
doublon de la sauvegarde système (`firmwares-flash.md`).

**Dossiers d'archive horodatés** (`partitions/archives.py`) : chaque extraction
crée un dossier nommé `{BOOT,EASYROMS}_{AAAA-MM-JJ}_{HH-MM}` (ex.
`BOOT_2026-07-06_00-21`) dans `~/Documents/R36S Studio/` par défaut — jamais
dans `~/.config` (§6). L'injection sur la carte neuve propose de choisir parmi
les archives existantes plutôt que de redemander un dossier à chaque fois,
avec un repli « Parcourir… » pour une source manuelle.

⚠️ **Régression corrigée** : une version intermédiaire a généré le chemin de
destination des étapes A/B entièrement automatiquement, sans écran de choix —
ce qui empêchait l'utilisateur de décider où son archive est enregistrée.
Rétabli : l'écran Choix du fichier reste toujours affiché pour A/B, avec
`~/Documents/R36S Studio/` pré-rempli comme *proposition*, acceptable tel
quel ou remplaçable par n'importe quel autre emplacement (y compris un
disque externe) — seul le nom horodaté à l'intérieur du dossier choisi reste
généré automatiquement, jamais laissé au clavier de l'utilisateur.

**Écran Résultat après une extraction (A/B)** : affiche le chemin complet de
l'archive créée, sa taille (comptée depuis le dernier événement de
progression — `copy_range`/`copy_tree` en émettent toujours un avec le
compte final exact, §2 n°5), et un bouton pour la révéler dans le
gestionnaire de fichiers de l'OS (`gui/reveal.py` : `open -R` sur macOS,
`xdg-open` sur Linux, `explorer /select,` sous Windows — GUI uniquement, le
CLI n'en a pas besoin). Après une injection (D/E), la même zone indique
plutôt quelle archive a servi de source, avec le même bouton de révélation.

**Éjection** (`partitions/eject.py`, déplacé depuis la GUI) : démonte toutes
les partitions de la carte puis l'éjecte (`diskutil eject` / `udisksctl
power-off -b`, qui font déjà les deux à la fois). La confirmation explicite
que la carte peut être retirée physiquement est à la charge de l'appelant
(CLI : message `emit_log` ; GUI : journal de bord permanent, §5, ou boîte de
dialogue) — jamais un succès silencieux.

Sur les trois OS, `eject()` n'est jamais appelée directement dans le
processus GUI : les quatre points d'appel (bouton du journal, mode expert,
étapes 3 et 5 du parcours de clonage) passent par un worker élevé dédié
(`gui/main_window.py::_start_eject`, même mécanisme que `backup`/`flash`,
`cmd_eject --worker`) — l'accès au disque physique pour l'éjection matérielle
exige les mêmes privilèges que l'écriture. Sur Windows, ce worker verrouille/
démonte chaque volume monté du disque puis envoie l'éjection matérielle
(`IOCTL_STORAGE_EJECT_MEDIA`) ; avant chaque tentative, la carte est
re-détectée (`_list_safe_devices()`, jamais un `Device` capturé une fois pour
toutes) pour éviter de cibler un chemin `\\.\PhysicalDriveN` périmé après un
premier échec. L'éjection de la carte source à l'étape 3 du parcours de
clonage est chaînée dans le worker de sauvegarde déjà élevé (`backup
--eject-after`, résultat rapporté séparément via l'événement `eject_result`
plutôt que mélangé au résultat de la sauvegarde) pour éviter une seconde
invite d'élévation — l'étape 5 (carte cible) reste un worker d'éjection
dédié, non chaînée dans le flash.

⚠️ **Point non vérifié à ce jour** : seule la branche Windows d'`eject()`
est confirmée sur du vrai matériel ; les commandes macOS (`diskutil eject`)
et Linux (`udisksctl power-off -b`) n'ont jamais été testées sur un vrai
périphérique dans ce projet. Un signalement isolé sur Windows (l'éjection
automatique de la carte source à l'étape 3 ne se déclenchant pas dans au
moins un cas observé) reste non reproduit et non confirmé — un diagnostic
renforcé (journalisation en tout premier, avant toute autre action) a été
ajouté en attendant, mais n'a pas encore été retesté sur le matériel en cause.

**Retiré, ne pas réintroduire** : `AppConfig.archive_records`/`get_archive_record`/`set_archive_record` et `ArchiveReuseDialog` (propres à l'ancien parcours guidé à sept étapes). Les étapes A/B, `_EXTRACTION_MODES`, `archives.default_archives_dir()`/`list_archives` restent en place pour le mode expert. Détail dans `docs/claude/archive-obsolete.md`.

## Jeux de fichiers de rechange du BOOT (`partitions/boot_sets.py`, 2026-10-11)

Brique commune aux réglages faits à la main sur le BOOT pour qu'une console
démarre (choix de l'écran surtout). **Ne dit jamais quel jeu est le bon** :
seul un démarrage réel le dit.
- **Jeux reconnus** : sous `Panels/` à la racine (casse ignorée), **tout
  dossier, à n'importe quelle profondeur, qui contient directement des
  fichiers** ; ces fichiers vont à la racine du BOOT. Aucun nom supposé :
  relevé R36Droid = `Panel0` à `Panel8` + « Clone type 3 panel 1 », deux
  `.dtb` chacun ; **ArkOS-K36 supposé identique, non vérifié** (pas d'image
  sous la main le 2026-10-11). Et les fichiers
  `overlays/panels/mipi-panel.dtbo.*` de ROCKNIX (-> `overlays/mipi-panel.dtbo`,
  posés par `identify/rocknix_r36s.py`). dArkOSRE (relevé sur
  `dArkOSRE_R36_trixie_03082026.img`, 2026-10-14) : `dtb/<clone|r36s|
  soysauce>/<chaîne matérielle>/`, affichés « clone / G80CA-MB V1.2-20250422
  Panel 8 » ; à l'application, les `.dtb` de la racine absents du jeu sont
  sauvegardés puis retirés, comme le fait son `select_device.ps1` (les jeux
  clone ont `rg351v-uboot.dtb`, les R36S `rg351mp-uboot.dtb`). Seulement si
  le dossier de premier niveau contient `r36_devices.ini` ; `Panels/` &co
  inchangés. Constaté par l'utilisateur : le jeu `clone` fait démarrer son
  clone.
- **Retour en arrière, sur le BOOT lui-même** (`r36s-studio/`) :
  `origine/` garde chaque fichier avant sa première modification (jamais
  écrasé par un essai suivant) et `manifest.json` (le fichier existait-il ?),
  écrit **avant** toute modification ; copies par fichier temporaire puis
  `os.replace`. `restore_original` refuse tout si une copie manque, retire
  les fichiers ajoutés, puis supprime `origine/`.
- **Historique des essais** : `config.json::boot_set_trials`, clé =
  identifiant aléatoire de `r36s-studio/carte.json` (créé au premier
  essai). Pas `compute_boot_fingerprint` : il hache les fichiers du BOOT,
  donc change à chaque essai. Un reflash efface l'identifiant (nouvel
  historique) en même temps qu'il remet l'origine. Statuts : `tried`
  (daté) à l'essai, `failed`/`booted` seulement sur la réponse de
  l'utilisateur. Écrit par la GUI, jamais par le worker.
- **CLI / worker** : `boot-sets --device X [--apply ID | --restore]`,
  événement `boot_sets_result`. Confirmation avant écriture côté GUI (comme
  `inject-boot`). Sous Windows, un BOOT EFI ne se lit qu'en administrateur :
  passer par le worker élevé, comme « Identifier ma console ».
- **Pas encore d'interface** : prévue dans le parcours assisté « Ma console
  ne démarre plus » (`assisted-wizard.md`).

## Écran d'origine mis de côté avant un flash (`screen_backup.py`, 2026-10-14)

- **Avant tout flash** (`MainWindow._on_confirmed` → `OriginalScreenSaveRunner`,
  sans élévation) : `.dtb` + `boot.ini` de la racine du BOOT copiés dans
  `~/Documents/R36S Studio/Ecrans d'origine/<date>_<empreinte[:12]>/`, avec
  `origine.json` (empreinte complète `card_fingerprint.fingerprint_of_boot_dir`).
  Même empreinte déjà sauvegardée : rien n'est recopié ni écrasé. Doublons
  macOS `._*` et `.dtb.V1` ignorés. Carte illisible, vierge ou sans `.dtb` :
  journalisé, **le flash part quand même**. Côté GUI et pas dans le worker :
  élevé, il créerait des fichiers appartenant à root dans les Documents.
- **Après le flash vérifié** (worker, `--original-screen DIR`) : les `.dtb`
  sont posés dans `BOOT/ecran-d-origine/`, renommés comme le `.dtb` de même
  rôle à la racine du firmware écrit (`rg351*` lu par u-boot, `rk3326*` lu
  par le noyau ; s'il n'y en a pas exactement un de chaque côté, nom
  d'origine gardé). Le `boot.ini` d'origine n'est jamais posé (il désigne le
  noyau d'usine). ROCKNIX, ou aucun `.dtb` à la racine : rien n'est posé,
  journalisé. Échec : avertissement, jamais un échec du flash.
- `boot_sets.list_sets` met `ecran-d-origine` en premier ; « Choisir l'écran
  de la console » l'affiche « Écran d'origine de cette console ».
- Vérifié sur le BOOT réel d'une R36S d'usine (`rg351mp-kernel.dtb`,
  `rk3326-r35s-linux.dtb` → noms dArkOSen). Racine d'une vraie carte
  dArkOSen relevée le 2026-10-14 : `rg351mp-uboot.dtb` (R36S) **et**
  `rg351v-uboot.dtb` (clones) pour u-boot, `rk3326-r36s-linux.dtb` pour le
  noyau (`boot.ini`) -- à plusieurs candidats, on départage par le modèle
  (`rg351mp`), bug de la 0.1.5 corrigé. **Vérifié le 2026-10-14** : une
  R36S noire (`R36S-V12 2023-08-18`) qu'aucun autre système ne lançait a
  démarré sous dArkOSen avec ce jeu, appliqué depuis « Choisir l'écran ».
- Flash d'une carte *neuve* (rien à sauvegarder dessus) : aucune sauvegarde
  d'une autre carte n'est proposée automatiquement, faute de savoir de quelle
  console elle vient -- d'où l'import ci-dessous.
- **« Utiliser des fichiers d'écran de mon ordinateur… »** (2026-10-14, bouton
  de « Choisir l'écran de la console ») : l'utilisateur choisit un dossier
  (copie d'un ancien BOOT...), mêmes `.dtb` posés et renommés que ci-dessus
  (`boot-sets --import DOSSIER`, direct ou worker élevé sous Windows comme
  `--apply`). `ecran-d-origine/` est vidé avant chaque pose (aucun reste
  d'un import précédent). Refus avant écriture : dossier sans `.dtb` à sa
  racine (`IMPORT_NO_DTB`, vérifié avant le BOOT, donc jamais d'élévation
  pour rien) ; BOOT sans `.dtb` à la racine, ex. ROCKNIX
  (`IMPORT_UNSUPPORTED`). Un import n'est pas un essai : rien dans
  `boot_set_trials` tant que le jeu n'est pas appliqué. Limite connue : un
  essai déjà noté sur `ecran-d-origine` reste attaché à ce nom si un autre
  dossier est importé ensuite.
- **Compléments du 2026-12-15** (demande « Récupérer l'écran d'origine ») :
  - **`.dtb` abîmés jamais posés** : seuls les `.dtb` lisibles avec un
    `compatible` racine (`dtb_graft.root_compatible`) sont posés ou choisis
    (`_usable_screen_files` : `install_original_screen`, `knulli_donor`,
    `has_screen_files`). Tous abîmés : `IMPORT_NO_DTB` (« aucun fichier
    d'écran utilisable »). La sauvegarde avant flash, elle, garde tout tel
    quel. Les 9 `.dtb` réels de `Ecrans d'origine/` passent.
  - **Départage par le `boot.ini` de la carte flashée** (`target_names`,
    3e critère après le rôle et le modèle) : un BOOT ArkOS a deux `.dtb`
    noyau `rk3326-*`, seul celui écrit en toutes lettres dans son
    `boot.ini` (hors `#`, `load … ${dtb_loadaddr}`/`${fdt_addr_r}` ou
    `setenv`) est retenu. Nom construit (`${model}`) ou `boot.ini` absent :
    rien n'est deviné, nom d'origine gardé (pas de refus : dArkOSen, vérifié
    sur console, se passe du `boot.ini`). Le `.dtb` d'u-boot n'est jamais
    dans le `boot.ini` : rôle et modèle seulement.
  - **Copie relue** : `boot_sets._copy_atomic` compare le SHA-256 du
    fichier écrit à la source avant `os.replace` ; écart = `OSError`
    (`IO_ERROR`), fichier de la carte intact. Aussi pour la pose dans
    `ecran-d-origine/` (avant : `shutil.copyfile` sans `fsync`). Relecture
    probablement servie par le cache du système, pas par la carte.
  - **Journal** : `screen_backup.placement_lines` (chemin source,
    `compatible` lu, nom posé), émis par le worker et renvoyé dans
    `boot_sets_result["placed"]` (le journal de la fenêtre ne voit pas les
    lignes d'un worker élevé).
  - **Avertissement** avant d'essayer l'écran d'origine
    (`boot_sets_original_screen_warning`, page de confirmation) : écran et
    boutons devraient marcher, certaines fonctions du nouveau système
    (« R36S Control » de dArkOSRE) peut-être plus ; seulement si la console
    n'est pas dans la liste des modèles du système.
  - Pas de `.bak` à côté du fichier : le retour en arrière reste
    `r36s-studio/origine/` + « Revenir à l'écran d'origine » (jamais écrasé).


## Carte KNULLI R36S (`boot_sets.knulli_kernel_dtb`, 2026-10-19)

Reconnue à `boot/knulli.board` = « r36s » (casse ignorée : `BOOT/` sur la
carte). u-boot lit `rk3326-odroidgo2-linux.dtb` à la racine, le noyau
`boot/rk3326-rg351mp-linux.dtb`. **Bug corrigé** : `install_original_screen`
renommait le .dtb noyau d'usine comme le seul `rk3326*` de la racine, donc
`rk3326-odroidgo2-linux.dtb`, et « Choisir l'écran » l'aurait posé à la
place du .dtb d'u-boot (le dossier `boot/` du système passait aussi pour un
jeu, `knulli` de 1,9 Go compris). Désormais, sur cette carte :
- écran d'origine (et import depuis l'ordinateur) : seul le .dtb noyau
  (`rk3326-*-linux.dtb`, jamais `rk3326-odroidgo2-linux.dtb`), exactement un,
  posé en `ecran-d-origine/rk3326-rg351mp-linux.dtb` ; sinon rien (`None`) ;
- `list_sets` : `boot/` n'est jamais un jeu ; un jeu = exactement un .dtb
  noyau, seule destination `boot/rk3326-rg351mp-linux.dtb` ; pas de jeu ROCKNIX
  ni de nettoyage dArkOSRE ;
- `apply_set` refuse toute autre destination (`ValueError`), même pour un jeu
  forgé. Retour en arrière inchangé (`r36s-studio/origine/`).
Testé sur l'arborescence réelle de l'image (`tests/test_knulli_r36s_screen.py`).

**Greffe de l'écran (`partitions/dtb_graft.py`, 2026-10-20, vérifié sur la
console).** R36S noire d'origine, KNULLI Scarab 20260510 : écran noir avec
la musique (le .dtb de KNULLI décrit une autre dalle, `panel-init-sequence`
de 773 octets). Le .dtb noyau d'usine posé **tel quel** (issue #64) :
plus rien, ni image ni musique -- le noyau de KNULLI ne démarre pas avec.
Ce qui a marché : le .dtb de KNULLI, dont seules les propriétés du nœud de
l'écran (`/dsi@ff450000/panel@0` et `display-timings/*` : séquence
d'initialisation, délais, fréquences, marges) sont remplacées par celles du
.dtb d'usine (22 propriétés) -- démarrage avec l'image.
- `apply_set` sur une carte KNULLI ne copie plus le fichier : il greffe
  (`_apply_knulli_screen`), toujours à partir du .dtb de KNULLI d'origine
  (`r36s-studio/origine/`), jamais d'un essai précédent. Seules les
  propriétés présentes des deux côtés au même chemin relatif sont
  remplacées ; aucun nœud ni propriété ajouté ; `phandle` et `native-mode`
  (référence à un phandle) gardent les valeurs de KNULLI. Repli : copie du
  fichier entier si l'un des deux .dtb n'a pas d'écran reconnaissable
  (nœud `panel@…` portant `panel-init-sequence`, exactement un).
- Résultat vérifié octet pour octet contre le fichier qui a démarré
  (`tests/test_dtb_graft.py` reconstruit la même structure).
- `screen_backup.knulli_donor` choisit le fichier dont l'écran est greffé :
  les .dtb noyau ; à défaut (clone : autres noms), le seul .dtb qui décrit
  un écran, sauf celui d'u-boot de KNULLI ; à plusieurs, celui que charge
  le `boot.ini` du dossier. **Bug corrigé** : un BOOT ArkOS d'usine a
  `rk3326-r35s-linux.dtb` **et** `rk3326-rg351mp-linux.dtb` ; l'import le
  refusait (« ne choisit pas son écran avec ces fichiers »), son `boot.ini`
  charge le premier.
- **Automatique après le flash (2026-11-14)** : quand le worker repose
  l'écran d'origine sur une carte KNULLI R36S, il l'applique aussitôt
  (`screen_backup.apply_knulli_screen_if_safe`) -- seulement si la greffe
  est possible, jamais la copie du fichier entier.
- **Carte déjà KNULLI avant le flash** (cas réel 2026-11-14 : KNULLI
  réinstallé, rien de mis de côté, écran noir) : `save_original_screen`
  ignorait l'écran (seul le .dtb d'u-boot de la racine était vu). Il garde
  maintenant le .dtb de `ecran-d-origine/`, sinon le .dtb noyau s'il diffère
  de la copie de KNULLI dans `r36s-studio/origine/`. KNULLI tel
  qu'installé : rien à garder (son écran ne dit rien de la console).
- **Limite** : sans carte d'origine (carte neuve, déjà reflashée ailleurs),
  aucun écran n'est connu -- écran noir possible, « Choisir l'écran de la
  console » avec un fichier importé reste la seule issue.
- **Non vérifié** : la greffe sur un clone (carte mère différente, autre
  manette ou autres régulateurs que l'écran : la greffe ne les touche pas).

## Carte ZyperOS (`screen_backup.install_zyperos_screen`, 2026-12-19)

Reconnue à `r36s-boot.txt` à la racine du BOOT (lecteur `R36SBOOT`).
ZyperOS (noyau ROCKNIX) ne lit pas l'écran dans un .dtb de la racine : son
`boot.scr` pose un overlay `rocknix,generic-dsi` -- `overlays/panel-<zy_panel>.dtbo`
si `r36s-boot.txt` nomme un `zy_panel`, sinon `overlays/mipi-panel.dtbo`
s'il existe, sinon le panneau 4. Demande d'Arétro : ne jamais faire éditer
`r36s-boot.txt` à l'utilisateur.
- `install_original_screen` (après le flash et import depuis l'ordinateur)
  écrit `overlays/mipi-panel.dtbo`, construit à partir du .dtb d'origine
  choisi comme pour KNULLI (`knulli_donor`) : `dtb_graft.panel_description`
  (lignes G/M/I : séquence d'initialisation, mode le plus proche de 60 Hz,
  délais et drapeau 0x400 de tous les overlays R36S de ZyperOS) puis
  `zyperos_panel_overlay` (FDT écrit sans `dtc`). Format seulement relevé
  dans leur `plastron/scripts/r36s-panel.py` (GPL : rien de recopié).
  `r36s-boot.txt` jamais touché ; un `zy_panel` décommenté par
  l'utilisateur garde la priorité.
- **Vérifié** : depuis le `rk3326-r36s-linux.dtb` d'une carte dArkOSen
  (mis de côté le 2026-10-15), fichier identique octet pour octet à
  `overlays/panel-0.dtbo` de l'image ZyperOS 1.1.2. La carte d'usine de la
  R36S noire (2026-10-14) donne un panneau 0 aux réglages légèrement
  différents (VCOM `b6`, `c1`, attente de `29`) : aucun `panel-*.dtbo` de
  ZyperOS ne lui correspond exactement.
- **Sans carte d'origine** (carte neuve, originale déjà effacée) : « Choisir
  l'écran de la console » (mode assisté, « Ma console ne démarre plus » →
  « l'écran reste noir ou figé ») propose les écrans de vraie R36S fournis
  par ZyperOS, **par carte mère** (`boot_sets.ZYPEROS_PANELS`, ordre
  d'essai de `r36s-boot.txt` : 4, 0, 4v22, 2, 3, 1). Un jeu copie
  `overlays/panel-N.dtbo` en `overlays/mipi-panel.dtbo` ; essais barrés,
  « Revenir à l'écran d'origine » et sauvegarde `r36s-studio/origine/` comme
  pour ROCKNIX. Le dossier `a/` (les .dtb de ZyperOS) n'est jamais un jeu.
  Clones (`zy_clone`, autre .dtb) non proposés.
- **Limites** : ZyperOS reflashé sur une carte déjà ZyperOS -- rien n'est mis
  de côté (aucun .dtb à la racine), l'overlay n'est pas recopié ; pas de
  cas particulier pour les panneaux 4v22 (attente d'activation nulle chez
  ZyperOS) ni pour les tailles corrigées de la R36S Plus/R46H. Jamais vu
  démarrer sur la console.

**Bug corrigé, sauvegarde de l'écran restée en `.partiel` (Windows).**
Trois sauvegardes sur quatre dans `Ecrans d'origine/` (14-17/10) : le
renommage final du dossier échouait (`PermissionError`, fichier encore ouvert
par l'indexeur ou l'antivirus), la sauvegarde n'était donc jamais proposée
après le flash. `_rename_with_retry` réessaie 20 fois toutes les 0,25 s.
