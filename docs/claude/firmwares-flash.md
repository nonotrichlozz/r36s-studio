# `jobs` et firmwares — les opérations du mode expert et le choix du firmware

À lire quand tu touches aux opérations du mode expert, au catalogue de firmwares (`identify/firmware_catalog.py`), au téléchargement ROCKNIX, à la détection des consoles clones ou aux avertissements après flash.

> Les renvois « §N » de ce texte désignent les sections de l'ancien `CLAUDE.md` monolithique (commit `930f3c9`) : §3 → `elevation-macos.md`, §4.1/§4.2 → `devices-safety.md`, §4.3 → `imaging.md`/`reset-card.md`, §4.4 → `partitions.md`, §4.5 → `detect.md`, §4.6 → `firmwares-flash.md`, §5 → `interface.md`/`assisted-wizard.md`, §6 → `packaging.md`, §8 → `testing.md` ; §1/§2/§9 restent dans `CLAUDE.md`.

> 📚 Historique détaillé (bugs corrigés, investigations) : `docs/bugs-jobs.md`

⚠️ **Correction de conception** : cette table ne listait à l'origine que quatre
opérations, en supposant que l'utilisateur disposait déjà des fichiers BOOT et
EASYROMS à injecter. Le parcours à deux cartes en a compté six (A→F) ;
depuis le 2026-10-14 il en reste quatre, sans lettres :

| Job | Entrée | Sortie |
|-----|--------|--------|
| `extract_easyroms` | carte source | dossier horodaté `EASYROMS_AAAA-MM-JJ_HH-MM` sur l'ordinateur |
| `flash` | fichier image + carte | carte écrite + vérifiée (SHA-256) |
| `copy_games` | archive EASYROMS + carte | fichiers copiés sur `EASYROMS` |
| `eject` | carte | partitions démontées, carte éjectée |

**Retirés le 2026-10-14 : `extract_boot`/`inject_boot` (ex-étapes A/D).**
Doublon de la sauvegarde système sans les jeux, qui contient tout le BOOT
plus la partition système et le chargeur de démarrage hors partition (A ne
copiait que les fichiers de BOOT, et ne trouvait pas la partition sur les
clones où elle ne s'appelle pas `BOOT`). D copiait tout le BOOT, noyau
compris, par-dessus un firmware neuf : risque de non-démarrage si les
noyaux diffèrent ; le bon écran passe par « Choisir l'écran de la
console » (`boot-sets`). Seul cas perdu : sauvegarder le BOOT d'une carte
sans partition de jeux (la sauvegarde système s'y arrête sur
`GAMES_PARTITION_NOT_FOUND` ; la sauvegarde complète reste possible).
B/E restent : seul chemin intégré pour déplacer ses jeux entre deux cartes
de taille ou de firmware différents.

En dehors de ce parcours, `backup` (périphérique source → fichier `.img`/`.img.xz`)
reste disponible comme opération de sécurité indépendante (§5) : une sauvegarde
complète de l'image disque, pas une étape du parcours.

Après un flash, proposer une **vérification** : relire la carte et comparer le hash
SHA-256 avec celui de l'image source. Facultatif mais c'est ce qui distingue un outil
sérieux d'un script.

**Choix du firmware (phase 8, catalogue élargi en phase 10), étape C du
mode expert uniquement** — le parcours de clonage du mode assisté n'a
pas de choix de firmware, il restaure la propre sauvegarde de
l'utilisateur (§5). L'étape de flash construit ses boutons radio
dynamiquement depuis un catalogue centralisé,
`identify/firmware_catalog.py::FIRMWARE_CATALOG` (`FirmwareEntry` : id,
clés de titre/description, statut, `is_clone_safe`, `releases_url`
optionnel), plutôt que des branches à trois choix codées en dur
(`gui/screens.py::FileDialog`) — nécessaire dès qu'on dépasse trois
entrées, chaque branchement en dur devenant un endroit de plus où un
nouveau firmware peut être oublié en silence (cas réel trouvé en lisant
ce code avant l'élargissement : le bouton « Voir les versions
disponibles » retombait déjà silencieusement sur l'URL ArkOS pour tout
firmware non reconnu — corrigé au passage, `main_window.py::
_on_releases_requested` n'ouvre plus rien pour un id absent du
catalogue). Sept entrées : **ArkOS / dArkOS** (maintenu), **ROCKNIX**
(maintenu), **EmuELEC** (expérimental, consoles clones), **AmberELEC**,
**MinUI**, **R36Droid** et **andr36oid** (ces quatre derniers
expérimentaux — voir plus bas). Chaque entrée affiche une pastille de
statut *maintenu*/*archivé*/*expérimental* (`gui/theme.py`, réutilise
les couleurs vert/gris-bleu/orange déjà en place pour les pastilles
d'étape — une seule couleur d'accent, §5). Le choix est mémorisé d'un
lancement à l'autre (`config.py::AppConfig.firmware`, `_VALID_FIRMWARES`
dérivé du catalogue plutôt qu'un second ensemble à resynchroniser à la
main). Défaut : **ROCKNIX** (`DEFAULT_FIRMWARE`), pas ArkOS — seul firmware
téléchargeable automatiquement (dArkOS n'attache aucune image à ses
releases, ci-dessous).

**dArkOS maintenu, ArkOS d'origine archivé** : seul le projet ArkOS
officiel est figé en lecture seule depuis décembre 2025. L'entrée
pointe vers la version communautaire (dArkOS, `southoz/dArkOSRE-R36`),
vérifiée sur l'API GitHub le 2026-09-25 : non archivée, ~640 étoiles,
dernière release `dArkOSRE-R36(03082026)` publiée le 2026-03-10 (tag au
format **MMJJAAAA** : 8 mars, pas 3 août), dernier commit le 2026-05-01,
R36S et clones (G80CA, R36 Max/Ultra/Plus, V20) en cours d'ajout —
statut « maintenu » (ancien statut « archivé » : erreur, il décrivait
le projet d'origine, pas celui vers lequel pointe l'entrée).

**Nouvelles entrées (phase 10), toutes en lien manuel comme ArkOS —
aucune n'a de téléchargement automatique.** Vérifié individuellement
sur les pages de releases GitHub réelles avant l'ajout (même discipline
« confirmé » que le reste de ce document) : ni AmberELEC ni EmuELEC
n'ont d'assets RK3326/R36S attachés à leurs releases officielles
(AmberELEC : uniquement des images taguées RG351/RG552 ; EmuELEC :
uniquement des images Amlogic) — ni l'une ni l'autre n'a donc la
structure « une image par SoC » qui rend le téléchargement automatique
de ROCKNIX possible (ci-dessous). Conséquence directe : **pas de
nouveau module de téléchargement automatique pour AmberELEC** malgré
une hypothèse initiale en sens contraire — corrigée avant
implémentation plutôt qu'après coup. MinUI : le dépôt officiel
(`shauninman/MinUI`) ne prend pas en charge la R36S ; le portage actif
vit dans un fork communautaire (`Turro75/MyMinUI`) — utilisé à la place
comme URL de releases. R36Droid/andr36oid : deux portages Android
(LineageOS) indépendants pour R36S/RK3326, communautaires,
compatibilité non officiellement confirmée par leurs projets
respectifs — descriptions honnêtes sur cette incertitude plutôt qu'une
promesse non vérifiée.

**dArkOSen** (`djparentx/dArkOSen-R36S`, ajouté le 2026-09-29) : entrée
distincte de dArkOS (`southoz/dArkOSRE-R36`), « maintenu » (MIT, release
environ toutes les deux semaines). Consoles d'origine seulement (README :
incompatible avec tout clone), donc jamais `is_clone_safe`. L'image est
attachée à la release, mais en 7-Zip découpé (`.7z.001` + `.7z.002`,
~2,9 Go pour un `.img` de ~8,2 Gio). GitHub donne un SHA-256 par partie,
l'auteur ne publie aucun fichier de sommes. **Lien manuel, volontairement** :
un téléchargement automatique demanderait de décompresser le 7-Zip, et
`py7zr` est écarté pour ce projet (dépendances C sur trois OS, pas de
décompression en flux, donc espace disque doublé). Après un flash réussi
en mode expert, le journal rappelle de lancer « SELECT MODEL.bat » pour
choisir le modèle de la console -- décidé sur la carte écrite, jamais sur
le firmware choisi dans la liste (incident 2026-10-17 : affiché après un
flash de Knulli, dArkOSen restant sélectionné) : `cmd_flash` cherche « SELECT
MODEL.bat » sur les partitions FAT32/exFAT (`card_probe.py::
is_darkosen_card`) et émet `post_flash_note`, que `MainWindow.
_on_worker_finished` traduit (`_POST_FLASH_NOTE_KEYS`) après
l'avertissement de formatage.
**En tête du catalogue depuis le 2026-10-14** (seul firmware actif aux images sur GitHub, sélecteur de `.dtb` intégré, a fait redémarrer une R36S d'origine avec l'écran d'origine reposé) ; conseillé aussi par le parcours assisté pour une console d'origine et pour une référence ambiguë, ArkOS-K36 (archivé depuis le 2026-03-24) restant conseillé pour les clones (`console_profile.recommended_releases_url`). **Revérifié le 2026-10-14** (API GitHub) : toujours du 7-Zip découpé pour
les 5 releases qui ont des fichiers (`07312026` → `09302026`) ; `07202026`
et `07272026` n'ont **aucun** fichier attaché, et aucune n'est une
pré-release. Lien manuel maintenu. README : le sélecteur de `.dtb` vient
de dArkOSRE (southoz) ; sans modèle dans le sélecteur, copier les `.dtb`
d'origine en les renommant `rg351mp-uboot.dtb` et `rk3326-r36s-linux.dtb`
-- c'est ce que fait l'écran d'origine reposé après le flash
(`partitions/screen_backup.py`, `partitions.md`).
Les 6 dossiers de modèles de `boot/dtb/r36s` (dépôt `dArkOSen-updates`)
ne contiennent pas `rk3326-evb-lp3-v12-linux.dtb` : `identify` les traite
comme des consoles standard, ce qui est cohérent avec dArkOSen.
**Release `dArkOSen_R36_10152026` (2026-10-14)**, nouveautés qui nous
concernent : « R36S-V12 2023-08-18 Panel 4 » corrigé dans le sélecteur
(le `boot.ini` appelait le mauvais `.dtb`) ; ajout de « R36s-V21
2024-12-18 2537 » ; « HL-R50S-V30 2025-12-18 » corrigé ; tous les `.dtb`
repatchés en 60 Hz. Croisé avec `identify/hardware_table.py` : Panel 4 y
était déjà (R36S), 2537 et HL-R50S-V30 ajoutés en famille R36S (dArkOSen
ne vise que les consoles d'origine).

**ZyperOS** (`tarikbc/ZyperOS`, ajouté le 2026-12-19, v0.1.41) : firmware libre
(GPL-3.0), fork de TortOS, 45 systèmes émulés. Image R36S attachée aux
releases GitHub en `.img.xz` (`ZyperOS-v1.1.2-r36s.img.xz`, 383 381 564 octets,
1104 Mio décompressée, flux xz valide ; partitions dont `R36SBOOT` en FAT16),
`SHA256SUMS` publié dans la release (SHA-256 de l'image R36S relevée et
recalculée sur le fichier téléchargé : `e6916c12…`, voir
`identify/firmware_catalog.py::ZYPEROS_R36S_FILE`). Téléchargement automatique
(`auto_download`), motif limité au `-r36s.img.xz` (les autres consoles et les
`.zpk` de mise à jour sont ignorés). **Vraie R36S seulement** (`r36s_only`) :
le guide officiel (zyperos.com/blog/install-custom-firmware-r36s/) liste
comme cartes mères prises en charge R36S-V12 (panneau 0/4), V21, V22, V30,
Y02, R36XX-V21, HL-R36H, RK3326-D3 et dit que les clones (G80CA-MB, K36…) et
la R36S Plus ne le sont pas ; la page d'accueil de ZyperOS annonce au
contraire des clones depuis la 1.1.2 : contradiction non tranchée, on suit le
guide, plus prudent. L'écran est choisi dans l'installateur officiel
(étape « Board ») ; avec l'image brute, R36S Studio le règle lui-même
(2026-12-19) : l'écran d'origine mis de côté avant le flash est converti en
`overlays/mipi-panel.dtbo` ; sans carte d'origine, « Choisir l'écran de la
console » propose ses écrans par carte mère (`partitions.md`, « Carte ZyperOS ») ;
`r36s-boot.txt` n'est jamais modifié ni à modifier.
Partition de jeux : lecteur `ZYPEROS`, **non reconnu** par R36S Studio pour
« Copier des jeux » (dossiers de ROMs propres à ZyperOS, aucun test) : les
jeux se copient à la main pour l'instant. Jamais flashé sur une vraie R36S
depuis l'app.

Les deux dépôts ne se prêtent pas au même traitement, ce qui explique la
dissymétrie entre les deux options :
- **dArkOS** (`identify/releases.py`) : les images ne sont pas hébergées
  sur GitHub (elles renvoient vers Mega, Google Drive, OneDrive, un
  torrent) — revérifié le 2026-09-25 sur les six dernières releases :
  aucun asset attaché, seul le `.torrent` est dans le dépôt. Comportement inchangé, le bouton se contente d'ouvrir
  `https://github.com/southoz/dArkOSRE-R36/releases` dans le navigateur,
  l'utilisateur télécharge et choisit le fichier lui-même.
- **ROCKNIX** (`identify/rocknix.py`) : le dépôt
  (`https://github.com/ROCKNIX/distribution/releases`) attache ses
  images directement à chaque release GitHub — le téléchargement
  automatique est donc possible. Le module interroge l'API GitHub
  (`/releases/latest`), sélectionne les assets dont le nom contient
  `rk3326` (le SoC de la R36S — ROCKNIX publie une image par SoC,
  partagée par toutes les consoles qui l'utilisent, pas une image par
  modèle de console), et cherche la somme de contrôle propre à chacun.
  Le téléchargement lui-même se fait par blocs avec progression réelle
  et annulation coopérative (même principe que `imaging/copy.py`), sur
  un thread séparé (`gui/partition_runner.py::RocknixDownloadRunner`) —
  un appel réseau bloquant sur le thread Qt principal se lirait comme un
  gel de l'interface, même piège que le montage d'une partition (§4.4).
  Enregistré dans `~/Documents/R36S Studio/Firmwares/`
  (`identify/rocknix.default_firmware_downloads_dir`, même convention
  que `partitions/archives.py`, jamais `~/.config`, §6). Un
  téléchargement réussi enchaîne directement sur la fenêtre Confirmation
  (§5), exactement comme un fichier choisi manuellement — le pipeline de
  flash existant n'a pas besoin de distinguer les deux origines.

✅ **Nommage des assets vérifié contre une vraie release ROCKNIX**
(2026-08-01), après une hypothèse initiale non confirmée (précédente
version de cette note). Pour le RK3326, trois fichiers : deux images
(`ROCKNIX-RK3326.aarch64-20260801-a.img.gz` et `...-b.img.gz`) et une
archive du système de fichiers plutôt qu'une image disque
(`ROCKNIX-RK3326.aarch64-20260801.tar`) — chaque image a son propre
`.sha256` du même nom (`{image}.sha256`), pas un fichier de sommes
partagé par la release comme envisagé initialement. **Corrigé en
conséquence** :
- `select_r36s_assets` (pluriel — remplace `select_r36s_asset`) ne
  retient que les `.img.gz` contenant `rk3326`, et exclut explicitement
  `.tar` et `.sha256`/`.sha256sum` même quand leur nom matche aussi —
  les extensions génériques `.img.xz`/`.img.zip`/`.img` de la première
  version n'ont jamais été observées sur une vraie release ROCKNIX et
  ont été retirées plutôt que laissées comme hypothèse invérifiée.
- Les deux variantes `-a`/`-b` sont **toutes les deux** remontées à la
  GUI — leur différence n'est pas connue, et rien n'indique laquelle
  serait la bonne par défaut. `select_r36s_assets` ne tranche donc
  jamais tout seul : `gui/partition_runner.py::RocknixListRunner`
  interroge l'API (thread séparé, même principe que les autres runners
  de ce module) puis `screens.py::RocknixVariantDialog`
  affiche le nom de fichier complet de chaque variante trouvée pour que
  l'utilisateur choisisse en connaissance de cause — `MainWindow`
  enchaîne alors sur `RocknixDownloadRunner` avec l'asset et la somme
  de contrôle correspondants à ce choix précis.

**Différence `-a` / `-b`, vérifiée le 2026-10-09** sur la page des
releases ROCKNIX : le tableau des consoles de chaque version associe
« Gameconsole R36s » à la variante **`-a`** ; la **`-b`** vise Powkiddy
RGB10X/RGB20S, Magicx XU Mini M, Gameconsole Eeclone, Batlexp G350 et
GKD Pixel2. Répartition constante depuis mai 2025. Pour une R36S, c'est
donc `-a` (la R36S d'origine du 2026-10-11 a démarré avec `-a`).
**Exploité** : `identify/rocknix.py::consoles_by_asset` relit
ce tableau dans le texte de chaque release (ligne « | **consoles** |
[fichier](lien) | ») -> `RocknixAsset.consoles`/`is_for_r36s` ;
`RocknixVariantDialog` affiche les consoles de chaque variante et marque
« ★ Conseillée pour une R36S ». Jamais de sélection automatique (la même
image sert à d'autres consoles). Tableau absent ou changé : noms bruts,
comme avant.

**Consoles clones et EmuELEC (phase 9), critère validé par l'outil
officiel ArkOS.** Certaines cartes vendues comme R36S sont en réalité
des clones (matériel RK3326 différent) sur lesquels les images prévues
pour la R36S standard peuvent ne pas démarrer. dArkOS et EmuELEC
annoncent prendre en charge ces consoles ; **seul EmuELEC est vérifié**
sur un clone réel (dArkOS jamais testé sur clone, messages GUI/CLI
volontairement neutres depuis le 2026-09-25 — ils recommandaient
EmuELEC seul en affirmant qu'ArkOS ne démarrait pas) (structure
relevée sur du vrai matériel : partition de démarrage FAT32 étiquetée
EMUELEC de 1,1 Go contenant `KERNEL`/`SYSTEM`/`boot.ini`/`extlinux/`,
partition Linux de 5,4 Go, partition de jeux en FAT32 de 25,5 Go — donc
inscriptible depuis macOS, contrairement au NTFS d'ArkOS/§4.4).

Le critère de détection est le **nom** du fichier `.dtb` présent sur le
BOOT, pas son contenu : `rk3326-evb-lp3-v12-linux.dtb` désigne un clone,
tandis que `rk3326-r35s-linux.dtb`/`gameconsole-r36s.dtb` désignent une
R36S/R35S standard — confirmé y compris pour une carte relevée avec deux
`.dtb` au contenu strictement identique (un seul portant le nom du
clone, §4.4 « BOOT en GPT/EFI » ci-dessus, la même carte). `identify/
__init__.py::CLONE_DTB_FILENAMES` (ensemble, pas une chaîne unique, pour
accueillir d'autres clones sans changer la forme du module) est comparé
à tous les `.dtb` trouvés par `identify_from_boot_directory` —
indépendamment du `.dtb` retenu pour l'identification normale (`info`,
premier `.dtb` valide en tri alphabétique, qui peut très bien ne pas
être celui qui nomme le clone) et indépendamment de la validité de
parsing (un `.dtb` illisible dont le nom correspond est quand même
détecté comme clone). `IdentifyResult.is_clone` porte ce signal.

**EmuELEC comme entrée du catalogue** (`identify/firmware_catalog.py`,
`is_clone_safe=True` — seule entrée à porter ce signal) : même
comportement que les autres entrées en lien manuel (bouton ouvrant
`identify/releases.py::EMUELEC_R36S_RELEASES_URL` dans le navigateur —
aucune correspondance d'assets par SoC vérifiée à ce jour pour EmuELEC,
contrairement à ROCKNIX, donc pas de téléchargement automatique).
Choisissable à tout moment, indépendamment d'une détection de clone.

**Retiré, ne pas réintroduire** : l'orientation automatique vers EmuELEC à l'étape 2 de l'ancien parcours guidé. `IdentifyResult.is_clone`/`CLONE_DTB_FILENAMES` restent fonctionnels et exposés par la commande CLI `identify`.

⚠️ **Signalé, corrigé : après un flash Android (R36Droid/andr36oid),
Windows affiche une boîte « Vous devez formater le disque » par
partition Android illisible (quatre observées) -- un débutant risque
d'accepter et de détruire ce qui vient d'être écrit.** Cause : ces
firmwares utilisent des partitions (boot/system/vendor/userdata...)
qu'aucun pilote Windows ne sait lire, et Windows propose de les
formater dès qu'il les découvre -- ce qui arrive dès que `prepared_
write_target` relâche le disque en fin d'écriture (§4.3,
`IOCTL_DISK_UPDATE_PROPERTIES`, qui force justement Windows à
redécouvrir les partitions).

**Corrigé en deux temps, complémentaires plutôt qu'exclusifs (les deux
options envisagées ont été retenues) :**
1. **Éjection automatique**, dans le worker élevé lui-même
   (`__main__.py::cmd_flash`, nouveau `--eject-after`) -- appelée juste
   après l'écriture et la vérification, dans le même processus déjà
   élevé (aucune invite supplémentaire), pour réduire la fenêtre
   pendant laquelle Windows peut proposer de formater. Best-effort : un
   échec d'éjection ne remet jamais en cause le flash déjà réussi
   (seulement journalisé). `gui/main_window.py::_start_worker` l'ajoute
   à l'argv du flash uniquement quand `_is_flashing_android_firmware()`
   est vrai (mode expert, jamais le parcours de clonage du mode
   assisté, qui n'a pas de choix de firmware) ; `_on_worker_finished`
   masque alors le bouton Éjecter du succès (déjà fait, redondant).
   **Non garanti de gagner la course contre Windows** (non vérifié sur
   du vrai matériel, aucune image Android disponible ici) -- l'éjection
   a lieu dès que possible côté application, mais rien ne garantit
   qu'elle précède la notification système.
2. **Message explicite dans le journal**, systématique, que l'éjection
   automatique ait réussi ou non -- le vrai filet de sécurité, puisque
   l'éjection automatique ne protège que la session en cours : la même
   carte rebranchée plus tard, sur n'importe quelle machine Windows,
   déclenchera exactement les mêmes propositions de formatage (les
   partitions restent tout aussi illisibles). Contrairement au reste de
   l'interface (§5, jamais de jargon), ce message nomme volontairement
   le vrai texte de la fenêtre Windows (« Vous devez formater le
   disque… ») -- même principe que `HelpDialog` pour les réglages macOS,
   §3 : une vraie fenêtre système à laquelle réagir correctement, pas
   la description d'une action de l'app. `identify/firmware_catalog.py::
   FirmwareEntry.is_android` (nouveau champ, `True` pour `r36droid`/
   `andr36oid` seulement) porte ce signal.

⚠️ **Signalé, corrigé : le correctif ci-dessus était trop étroit --
Windows propose aussi de formater la carte après un flash "Linux"
(ArkOS/ROCKNIX/EmuELEC/AmberELEC/MinUI), pas seulement Android, jusqu'à
cinq boîtes observées au total selon le firmware.** Cause : ces
firmwares aussi utilisent au moins une partition (le système ext4
"root", §4.4) qu'aucun pilote Windows ne sait lire -- une seule boîte
pour eux contre plusieurs pour Android (boot/system/vendor/userdata...),
mais le même risque exact : un débutant qui accepte de formater détruit
la carte qu'il vient de préparer. Aucune entrée du catalogue
(`identify/firmware_catalog.py::FIRMWARE_CATALOG`) n'est donc à l'abri
de ce problème -- filtrer sur `is_android` comme le faisait le premier
correctif laissait tout le reste du catalogue sans aucune protection.

**Corrigé** en généralisant le mécanisme existant plutôt qu'en le
dupliquant pour "Linux" séparément : `gui/main_window.py::MainWindow.
_flash_may_trigger_windows_format_prompt` (nouvelle méthode, même
emplacement et même forme que `_is_flashing_android_firmware`) renvoie
vrai pour **tout** flash mode expert, quel que soit le firmware --
puisqu'aucune entrée du catalogue n'est jamais entièrement lisible par
Windows, pas besoin d'y filtrer par identifiant comme pour Android.
`_is_flashing_android_firmware` reste utilisée séparément, mais
uniquement pour choisir *quel message* afficher (détaillé pour Android,
ci-dessus, générique sinon) -- plus pour décider *si* le mécanisme
s'applique.
- `_start_worker` ajoute désormais `--eject-after` dès que `_flash_may_
  trigger_windows_format_prompt()` est vrai (auparavant : seulement
  `_is_flashing_android_firmware()`) -- couvre donc aussi ROCKNIX/ArkOS/
  EmuELEC/AmberELEC/MinUI, en plus de R36Droid/andr36oid.
- `_on_worker_finished` masque le bouton Éjecter du succès dans les
  mêmes conditions élargies (`allow_eject = ... and not format_prompt_
  flash`), et journalise un nouveau message générique,
  `gui/strings.py::flash_format_prompt_warning_generic` (« Windows va
  peut-être proposer de formater la carte — refuse, c'est normal. »),
  pour tout flash non-Android concerné -- le message Android détaillé
  (mécanisme des écrans de rechange compris, ci-dessous) reste propre à
  Android, `elif format_prompt_flash` évitant les deux messages à la
  fois pour un même flash.

Toujours sans effet sur le parcours de clonage du mode assisté
(`_flash_may_trigger_windows_format_prompt` renvoie faux dès que
`_wizard_active` est vrai, comme `_is_flashing_android_firmware`) --
celui-ci éjecte déjà automatiquement la carte neuve à l'étape 5
(`_run_wizard_eject`), immédiatement après la restauration, quel que
soit le contenu de l'image clonée : un second mécanisme y ferait double
emploi. **Non vérifié sur du vrai matériel au moment d'écrire cette
note** pour le cas "Linux" précisément (le cas Android l'était déjà,
ci-dessus, avec la même réserve sur la course contre Windows) -- couvert
par des tests qui vérifient l'argv du worker et le contenu du journal,
pas une vraie élévation Windows.

⚠️ **Constaté en usage réel : une image Android flashée démarre parfois
sur un écran figé si l'écran choisi ne correspond pas à celui de la
console -- le mécanisme de rechange existe déjà côté firmware, mais rien
ne l'indiquait dans l'app avant ce correctif.** Ces portages (R36Droid/
andr36oid) embarquent un dossier `Panels/` sur le BOOT, un sous-dossier
par type d'écran, chacun contenant les `.dtb` à copier à la racine du
BOOT pour changer d'écran -- exactement le même genre de fichier que
celui déjà lu par `identify/dtb.py` pour reconnaître le modèle de
console (§4.5), mais ici c'est l'utilisateur qui doit le copier à la
main, l'app n'automatise rien de ce mécanisme. Sans explication, un
débutant qui obtient un écran figé au premier démarrage conclut que le
logiciel ne marche pas, alors que le flash a en réalité réussi -- il
manque juste le bon écran.

**Corrigé** : un second message, `gui/strings.py::
flash_android_panel_mismatch_warning`, s'ajoute désormais dans le
journal juste après l'avertissement sur les boîtes de formatage
ci-dessus (`_on_worker_finished`, même bloc `if android_flash`) --
explique le dossier `Panels/` et le fait de copier les `.dtb` à la
racine du BOOT, précise qu'il faut parfois plusieurs essais, et ne
promet jamais que ça marchera : **sur la console de test, les trois
écrans compatibles annoncés pour cette carte
(`rockchip,rk3326-rg351mp-linux` -- Panel1, Panel2/3, Panel4) ont tous
échoué**, aucun n'a produit d'affichage. Message volontairement prudent
en conséquence -- une piste à essayer, jamais une garantie.

**Idée future, pas implémentée** : ROCKNIX fournit un script
`importpanel.py` qui génère un `mipi-panel.dtbo` à partir d'un `.dtb`
d'origine (le même type de fichier que celui déjà lu par
`identify/dtb.py` pour reconnaître le modèle de console, §4.5/§5 étape
2). Une fois la console identifiée par notre module `identify`, on
pourrait imaginer une fonction ultérieure qui invoque `importpanel.py`
sur le `.dtb` extrait à l'étape A pour produire automatiquement l'overlay
d'écran ROCKNIX correspondant — mais ceci reste une piste, à explorer
seulement si l'utilisateur en a besoin.

⚠️ **Investigation close, à ne pas rouvrir sur la seule base d'un écran figé** :
sur la console de test utilisée pour ce projet, le build R36Droid/andr36oid
testé ne démarre pas du tout, quel que soit l'écran choisi parmi les huit
variantes de `Panels/` compatibles — le blocage survient avant même
l'initialisation USB du noyau (confirmé : aucun périphérique `adb`, ni même
en échec, pendant le freeze). Ce n'est donc pas un problème de sélection
d'écran pour ce firmware sur ce matériel précis ; ne pas présenter une future
automatisation du choix de panneau comme la réponse à un simple écran figé
sans d'abord exclure ce cas.

**ROCKNIX sur R36S : préparation automatique après le flash (2026-10-11,
`identify/rocknix_r36s.py`).** Vécu sur une R36S d'origine (carte mère
« R36S V12 2023-08 », ROCKNIX 20261001 `-a`) : la console n'a démarré
qu'après deux réglages à la main sur la partition ROCKNIX (FAT32) --
`extlinux/extlinux.conf` remplacé par `extlinux.conf.r36s` (sinon
`boot.scr` choisit le .dtb d'après une tension ADC où la R36S ne figure
pas, et retombe sur l'Odroid Go 2), et `overlays/mipi-panel.dtbo` = le
fichier d'écran adapté (seul `r36s_clone` affichait le logo sur cette
R36S *d'origine* : le nom du fichier ne dit pas quelle console l'utilise).
Contenu de l'image vérifié en lecture seule : `extlinux.conf.r36s` (ligne
`FDT /rk3326-gameconsole-r36s.dtb`) et `overlays/README.TXT` présents.
- **Question avant la confirmation** (`RocknixConsoleDialog`, mode expert,
  firmware ROCKNIX, fichier téléchargé ou choisi à la main) : « Pour quelle
  console est cette carte ? ». L'image RK3326 sert aussi aux RG351, Odroid
  Go… où ces réglages empêcheraient le démarrage : seulement sur « Oui, une
  R36S », aucun bouton par défaut. « Je ne sais pas » = non, avec une
  consigne au journal. Jamais dans le parcours de clonage ni « Préparer une
  carte avec cette sauvegarde » (carte déjà réglée).
- **Fichiers d'écran** : release `panel_overlays` de `stolen/rnix` (ex-
  `r.nix-distribution`, fork de ROCKNIX/distribution). Aucune licence
  explicite sur ces fichiers (GPL au mieux) : **jamais embarqués**,
  téléchargés à la demande (`RocknixPanelDownloadRunner`, avant la
  confirmation et toute élévation) dans `~/Documents/R36S Studio/
  Firmwares/panels/`. Le dépôt ne publie aucune somme : empreintes SHA-256
  fixées dans le code (`PANELS`, relevées le 2026-10-11), tout fichier
  différent est refusé. Ordre d'essai : `r36s_clone`, `r36s-panel4`, 3, 2, 1.
- **Worker** (`cmd_flash --rocknix-r36s-panels <cache> [--rocknix-panel]`),
  après la vérification, avant l'éjection : partition localisée par
  `locate_mounted(device, "ROCKNIX")` (jamais de lettre en dur) ;
  `extlinux.conf` -> `extlinux.conf.orig` (une seule fois, jamais écrasé),
  `extlinux.conf.r36s` -> `extlinux.conf`, tous les fichiers d'écran
  vérifiés dans `overlays/panels/`, le premier disponible en
  `overlays/mipi-panel.dtbo`. Best-effort comme l'éjection : un échec est un
  avertissement clair (« Réglage R36S non fait… »), jamais un échec du flash.
- **À confirmer sur du vrai matériel** : tout ce paragraphe (montage de la
  partition ROCKNIX par le worker élevé juste après le flash sous Windows,
  copie, démarrage de la console).

**KNULLI sur R36S (2026-10-19 ; flashé sur une R36S noire d'origine le 2026-10-20 : démarrage avec l'image après greffe de l'écran d'usine, `partitions.md`).**
Depuis la release Scarab 20260511, KNULLI publie une image dédiée « Game
Console R36S » (`knulli-cfw/knulli-linux`). Entrée `knulli` du catalogue,
juste après ROCKNIX, `auto_download` (`identify/firmware_catalog.py::
KNULLI_R36S_DOWNLOAD`) :
- **Téléchargement** : bouton « Télécharger la dernière version » (le même
  que ROCKNIX), mais par `consoles_diverses/telechargement.py::resoudre`
  (même chemin que les fiches du catalogue en ligne), motif
  `^knulli-rk3326-r36s-.*\.img\.gz$` (exclut G350, Mini M, Pixel2). SHA-256 :
  `digest` de l'API GitHub ; en repli `url_directe` (release 20260511), la
  SHA-256 recalculée sur le fichier téléchargé (`068f405b…a466`, identique au
  digest), par nom exact (`sha256_connus`). `exiger_sha256` : un fichier sans
  somme connue (autre nom en repli, nouvelle version sans digest) est refusé,
  jamais d'image non vérifiée. Le tableau des notes de version (« Game Console
  R36S » -> fichier) n'est croisé que pour le journal
  (`telechargement.appareil_dans_notes`). Fenêtre « Usage personnel
  uniquement » avant (`non_commercial`), mention « Licence non commerciale »
  dans la description, comme « Consoles diverses ».
- **Image relevée** (lecture seule, 2026-10-19) : MBR, partition 1 FAT32
  « KNULLI » 3 Gio (début 16 Mio), partition 2 ext4 « SHARE » 512 Mio, fin
  réelle 3 774 873 600 octets ; idbloader/u-boot/trust de KNULLI hors
  partitions (32 Kio, 8 Mio, 12 Mio). Racine : `boot.ini`, `knulli-boot.conf`
  (`sharedevice=INTERNAL`, `autoresize=true`), `rk3326-odroidgo2-linux.dtb`
  (lu par u-boot). `boot/` : `linux`, `uInitrd`, `knulli`, `knulli.board`
  (« r36s »), `firmware.sig`, `rk3326-rg351mp-linux.dtb` -- seul .dtb du
  noyau (`boot.ini`), modèle « Game Console R35S/R36S fix by lxc ».
- **Écran** : aucun sélecteur ni fichier de rechange, aucun menu. Issue #64
  (écran noir, R36S V21 écran P4) : remplacer `boot/rk3326-rg351mp-linux.dtb`
  par le .dtb noyau d'origine -- **faux sur notre R36S** (plus de démarrage
  du tout) : l'app greffe seulement les réglages d'écran (`dtb_graft.py`).
  L'app ne change rien automatiquement : l'écran
  d'origine mis de côté est posé dans `ecran-d-origine/` et « Choisir l'écran
  de la console » ne peut remplacer que ce fichier (`partitions.md`).
  `firmware.sig` (MD5 des fichiers de démarrage) ne sert qu'aux mises à jour
  en ligne (`knulli-upgrade`) : non modifié. **Non vérifié** : une mise à jour
  en ligne de KNULLI peut remettre l'écran par défaut.
- **Clones** : image pour la vraie R36S seulement (`r36s_only`). Avant la
  Confirmation, la carte est lue (`IdentifyRunner`, sans élévation) ;
  `console_profile.profile_from_identify` = CLONE -> fenêtre « Écrire quand
  même » (annuler par défaut), **puis** la Confirmation rouge, jamais à sa
  place ; UNKNOWN/AMBIGUOUS/illisible : une ligne au journal. Limite : une
  carte déjà sous dArkOS ne dit pas si la console est un clone.
- **Consigne de premier démarrage** (`first_boot_note_key`) : secteur même
  chargée, ne pas éteindre, retirer la TF2, « Choisir l'écran de la console »
  si l'écran reste noir. Confirmation et après le flash. Décidée sur le nom
  du fichier (motif), pas seulement sur KNULLI coché
  (`MainWindow._auto_download_flash_entry`) -- même leçon que dArkOSen.
- **Aucun réglage ROCKNIX** (`_is_flashing_rocknix` ne regarde que
  `firmware == "rocknix"`, `is_rocknix_card` faux sur cette image) ; SHARE
  reconnue (`card_probe.GAMES_LABELS`), aucune EASYROMS créée (vérifié sur
  l'image réelle : `own_games_partition_bytes` = 536 870 912).

**Arch R (2026-11-05, expérimental, jamais flashé avec R36S Studio).**
Arch R 3.0 annoncée sur r/R36S le jour même. Deux entrées du catalogue,
comme les deux images publiées sur `archr-linux/Arch-R` : `archr` (vraie
R36S, `-original`, `r36s_only` → même contrôle de clone que KNULLI avant la
Confirmation) et `archr_clone` (`-clone`, `is_clone_safe`). Téléchargement
par `auto_download` (`ARCHR_R36S_DOWNLOAD`/`ARCHR_CLONE_DOWNLOAD`), motif
`ArchR-R36S.aarch64-AAAAMMJJ-{original,clone}.img.gz` (stable depuis la 2.0
RC-2), SHA-256 depuis le `digest` GitHub ; repli `url_directe` sur la 2.1.1
dont les sommes sont publiées dans ses notes de version. Nommage des assets
3.0 non vérifié au moment de l'ajout (page de releases encore servie sans
la 3.0) : si le motif ne trouve rien, le repli 2.1.1 est téléchargé -- à
contrôler au premier essai.
- Structure (arch-r.io/docs/roms) : `ARCHR` FAT32 (démarrage), `ARCHR_ROOT`
  ext4, `STORAGE` ext4, puis **au premier démarrage** `ARCHR_ROMS` exFAT
  (un dossier par système à sa racine). `detect.CardSystem.ARCHR` par
  l'étiquette `ARCHR` ; `ARCHR_ROMS` est reconnue comme partition de jeux
  (`partitions/locate.py::EASYROMS_ALT_LABELS`) : sauvegarde et copie des
  jeux comme sur ArkOS, y compris sur macOS (exFAT). Carte tout juste
  flashée (pas encore de `ARCHR_ROMS`) : refus avant élévation avec la
  consigne « démarre d'abord la console une fois »
  (`archr_games_partition_missing`) -- jamais `STORAGE` (ext4, 3e partition)
  prise pour la partition de jeux.
- Écran : Arch R utilise un overlay de dalle (`mipi-panel.dtbo`) généré
  sur arch-r.io/overlay-generator (ou par leur Flasher). R36S Studio ne le
  pose pas : la consigne de premier démarrage renvoie vers le générateur si
  l'écran reste noir. Piste : le générer depuis le .dtb d'origine sauvegardé.

**dArkOSen : téléchargement automatique et archives 7-Zip (2026-12-08).**
dArkOSen publie son image en archive 7-Zip découpée sur ses releases
GitHub (`dArkOSen_R36_11112026.7z.001` + `.002`, 2,7 Go, noms relevés sur
les fichiers téléchargés par Arétro). L'entrée `darkosen` passe de lien
manuel à `auto_download` (`DARKOSEN_R36S_DOWNLOAD`, `archive_morceaux`) et
`r36s_only` (son README exclut tout clone : même contrôle de la carte que
KNULLI avant la Confirmation).
- `telechargement.resoudre_morceaux` : `/releases?per_page=10`, la plus
  récente release (ni brouillon ni préversion) qui a **tous** les morceaux
  d'une seule archive (`.001` à `.00N` sans trou, ou un `.7z` entier), chacun
  avec son `digest` SHA-256 -- la dernière release peut n'être qu'un
  script (« debloat »). Sinon `FIRMWARE_NOT_FOUND`.
- `MainWindow` télécharge les morceaux un par un (`RocknixDownloadRunner`,
  `reuse_existing` : un morceau déjà dans `Firmwares/`, de la bonne taille
  et à la bonne SHA-256, n'est pas repris), puis décompresse.
- `imaging/archive_7z.py` : morceaux lus bout à bout (`_ConcatReader`),
  py7zr sur un seul thread (objet fichier), CRC32 contrôlée par py7zr,
  plus gros `.img` de l'archive écrit en `.part` puis renommé, place libre
  vérifiée avant (taille + 256 Mo), annulation coopérative. Codes
  `ARCHIVE_PART_MISSING`/`NO_IMAGE`/`NO_SPACE`/`CORRUPT`/`CANCELLED`.
- **Parcourir** accepte aussi `*.7z` et `*.7z.001` (mode expert et
  parcours « Ma console ne démarre plus ») : `_proceed_to_flash_confirmation`
  décompresse d'abord toute archive 7-Zip (nom ou en-tête), puis reprend
  avec le `.img`. Firmware reconnu par le nom de l'archive d'origine
  (`_extracted_image`).
- **Premier vrai essai (2026-12-08, Windows, 0.1.28)** : morceaux trouvés
  et vérifiés (noms et `digest` confirmés), décompression en ~5 min 30, puis
  `[WinError 5] Accès refusé` au renommage `.part` -> `.img` (fichier de 8 Go
  tout juste écrit, très probablement encore ouvert par l'antivirus), pris à
  tort pour une archive abîmée. 0.1.29 : renommage réessayé pendant 60 s --
  toujours refusé au bout de la minute (2e essai, 01:45). 0.1.30 : **plus de
  renommage** : image écrite directement sous son nom final, témoin
  `<image>.incomplet` présent pendant l'écriture et retiré seulement
  après la CRC ; une image sans témoin, de la bonne taille et à la CRC32
  annoncée par l'archive est réutilisée (relecture ~1 min au lieu de
  5 min 30). Image ouverte ailleurs : `ARCHIVE_LOCKED`. Flash de l'image
  obtenue pas encore vu.


## andr36oid : outil officiel téléchargé et ouvert (2026-12-28)

andr36oid ne s'installe plus par un simple flash d'image (mise en page
« Project Treble » : la carte doit être partagée entre Android et EASYROMS,
l'écran choisi par profil ou par le `.dtb` d'origine). Son outil officiel
(`andr36oid/andr36oid_sdflasher`, GPL-3.0) le fait et relit ce qu'il écrit.

- `FirmwareEntry.flasher_tool` (seule entrée : `andr36oid`). Sous Windows,
  la fenêtre Choix du fichier montre « Télécharger et ouvrir l'outil
  officiel d'andr36oid » à la place du lien manuel ; macOS/Linux gardent
  `releases_url` (`andr36oid_flasher.asset_pattern` renvoie None).
- `MainWindow._on_flasher_tool_requested` : `FirmwareResolveRunner`
  (dernière release, `digest` SHA-256 exigé, aucune somme de repli),
  `RocknixDownloadRunner` (`reuse_existing`), puis
  `gui/flasher_tool_runner.py` : décompression sûre (aucun chemin absolu
  ni `..`, dossier `.incomplet` renommé à la fin) dans
  `~/Documents/R36S Studio/Outils/andr36oid SD Flasher/<nom du zip>/`,
  ouverture détachée, à privilèges normaux (l'outil demande l'UAC).
- R36S Studio n'écrit rien sur la carte dans ce parcours : pas de
  Confirmation rouge, l'outil a les siennes. Consigne `andr36oid_tool_note`
  dans le journal (profil « R36S », ou `.dtb` d'origine gardé dans
  `Ecrans d'origine`, carte en TF1).
- Rien n'est embarqué dans le paquet (licence GPL-3.0 de l'outil).
- `.zip` accepté seulement par `Telechargement.outil_zip` (construit par
  `andr36oid_flasher.telechargement()`, jamais lu depuis une fiche JSON) :
  le filtre `nom_fichier_sur` (images flashables) écartait l'archive au
  premier essai sous Windows (2026-12-28, « Aucun fichier correspondant »).
- Fichier relevé sur la vraie release v1.1.1 (API GitHub) :
  `andr36oid-sdflasher-v<version>-windows-<amd64|arm64>-portable.zip`
  (`x64` dans le `build.yml` de la v1.0.4, accepté aussi -- c'est ce nom
  seul qui faisait échouer le deuxième essai).
  Jamais lancé depuis l'app ; premier essai prévu sur la R36S noire
  d'origine (V12).

### Premier essai réel (2026-12-28, R36S noire d'origine V12, Windows)

- Android démarre avec le `.dtb` d'origine converti par l'outil (« Use my
  console's own DTB file », fichier mis de côté par
  `partitions/screen_backup.py` dans `Ecrans d'origine`, `model`
  « R36S-V12 2023-08-18 Panel 0 ») ; le profil livré « R36S – Panel 0 »
  restait bloqué sur les deux lignes d'U-Boot (plus de 40 min). La
  consigne `andr36oid_tool_note` conseille donc d'abord le `.dtb` d'origine.
- L'outil range ses téléchargements à côté de son exe : dans
  `Documents\R36S Studio\outils`, deux renommages refusés (« Accès
  refusé », antivirus Avast présent) -- `tools_dir()` pointe désormais
  vers `%LOCALAPPDATA%\R36S Studio\Outils` sous Windows.
- Le système de jeux optionnel « dArkOS » (coché par défaut dans l'outil,
  2,1 Go) a échoué à la décompression ; décoché, l'écriture a réussi.
- Le lecteur de carte interne Realtek PCIe n'est pas vu comme carte
  amovible par l'outil (« Show all drives (advanced) » nécessaire) ; un
  disque USB de 2 To est listé en premier (« not a card ») : la consigne
  ne doit jamais faire choisir une ligne sans vérifier taille et nom.

**muOS / MustardOS pour R36S** (`laurorual/MustardOS-R36S-port`, portage non
officiel, 2026-12-27 ; v2.0.0 « 2612 Supernova » contrôlée le 2026-12-31) :
la dernière release GitHub est prise automatiquement ; repli fixe et SHA-256
de la v2.0.0 si l'API ne répond pas. Image v2.0.0 : 441 827 364 octets
compressés, 2,1 Gio décompressés, MBR à trois partitions (`MUOSDIAG` FAT32
100 Mio, `ROOTFS`, `MUOSDATA`) ; stockage agrandi et formaté par la console
au premier démarrage. Modèle : `select-model.bat` sur `MUOSDIAG`. Non pris
en charge d'après son auteur : R36S-V20 2025-05-18, Y3506, R50S, RK3326-S
(PX30S), écrans 720p et 1024x768. Mise à jour sans effacer : depuis la
console (« Check for Online Update ») ; R36S Studio ne fait que
l'installation complète.
