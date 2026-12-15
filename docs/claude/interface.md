# Interface — mode expert, thème, journal, messages d'erreur

À lire quand tu touches à `gui/screens.py`, `gui/theme.py`, `gui/strings.py`, au `LogPanel` ou à la présentation du mode expert. Le mode assisté a son propre fichier : `assisted-wizard.md`.

> Les renvois « §N » de ce texte désignent les sections de l'ancien `CLAUDE.md` monolithique (commit `930f3c9`) : §3 → `elevation-macos.md`, §4.1/§4.2 → `devices-safety.md`, §4.3 → `imaging.md`/`reset-card.md`, §4.4 → `partitions.md`, §4.5 → `detect.md`, §4.6 → `firmwares-flash.md`, §5 → `interface.md`/`assisted-wizard.md`, §6 → `packaging.md`, §8 → `testing.md` ; §1/§2/§9 restent dans `CLAUDE.md`.

> 📚 Historique détaillé (bugs corrigés, investigations) : `docs/bugs-interface.md`

1. **Colonne gauche (bandeau + étapes + sauvegarde)** — *depuis le 2026-10-14 : quatre étapes sans lettres, repère « ◆ » comme « Par sécurité » ; les lettres A→F ci-dessous sont historiques* — un bandeau en
   haut (bordure cyan, coins arrondis) résume la carte détectée : icône de
   console dessinée au `QPainter` (`_ConsoleIcon`, pas une image), modèle et
   taille, bouton « Rafraîchir » aligné à droite, tous sur une seule ligne ;
   une seconde ligne en dessous précise l'état reconnu (« Carte ArkOS
   reconnue », « Carte non préparée », ou « Aucune carte détectée » sans
   carte branchée). En dessous, les six étapes du parcours à deux cartes
   (§4.5/§4.6), **toujours toutes visibles**, dans leur ordre chronologique
   fixe A→F, une ligne par étape (icône lettrée à gauche, titre +
   description au centre, badge de statut à droite, cadre arrondi). Statuts
   (pastilles en forme de capsule) : faisable (vert), déjà faite (gris), non
   pertinente pour la carte branchée (texte seulement, sans badge visible
   dans les faits), ou limitée par la plateforme (orange, « PC ou Linux » —
   §4.5, `StepStatus.PLATFORM_LIMITED`, ex. copier l'EASYROMS sur macOS). Ce
   statut guide sans jamais rien masquer. Sous un titre « Par sécurité », en dehors
   de cette liste, trois lignes : sauvegarde complète, sauvegarde système
   sans les jeux, remise à zéro de la carte — pas des étapes du parcours.
   **Cliquables sauf pendant une opération** : `HomeScreen.set_busy(True)`
   désactive alors les six lignes et la sauvegarde (`setEnabled(False)`,
   qui empêche Qt de délivrer les clics — pas seulement l'apparence) et les
   assombrit visiblement (`QGraphicsOpacityEffect`, ~45 % — une simple
   différence de fond QSS via `:disabled` s'est révélée trop proche de la
   surface habituelle pour se voir clairement sur une palette déjà sombre,
   vérifié en comparant des captures avant/après).
2. **Fenêtre Choix de la carte** (`DeviceDialog`) — liste des cartes
   détectées : modèle, taille, bus. Bouton « Rafraîchir ». Aucune sélection
   par défaut — même quand une seule carte est branchée, et même pour
   l'étape F qui n'ouvre pas de fenêtre Fichier ensuite. « Retour » ferme
   simplement la fenêtre (`close()`), sans rien changer à la vue principale
   derrière.
3. **Fenêtre Choix du fichier** (`FileDialog`) — image source pour le
   flash, fichier de sortie pour la sauvegarde ; pour les étapes A/B
   (extraction), un dossier de destination avec `~/Documents/R36S Studio/`
   proposé par défaut mais toujours remplaçable (y compris par un disque
   externe) — le nom horodaté à l'intérieur reste automatique ; pour les
   étapes D/E (injection sur la carte neuve), une sauvegarde à choisir
   parmi les archives déjà extraites (§4.4), avec un repli « Parcourir… »
   pour une source manuelle. Seule l'étape F (éjection) saute cette
   fenêtre : elle ne demande rien d'autre que la carte.
4. **Fenêtre Confirmation** (`ConfirmDialog`) — fond rouge, récapitulatif
   explicite : *« Toutes les données de SanDisk Ultra 128 Go seront
   effacées. »* + case à cocher obligatoire. Seul le flash (étape C) écrit
   sur le périphérique brut et déclenche cette fenêtre. Annuler ferme la
   fenêtre sans démarrer l'opération, sans rien changer derrière.
5. **Journal de bord permanent** (`LogPanel`, bas de la colonne droite) —
   remplace les anciens écrans Exécution et Résultat, tous deux supprimés :
   tout se passe dans ce panneau, toujours visible, jamais un écran séparé.
   Cadre à bordure cyan, fond très sombre, texte vert clair en police
   monospace pour les lignes du journal (seul endroit de toute l'interface
   en dehors des libellés généraux). En-tête « OPÉRATION ACTIVE » suivi du
   nom de l'étape en cours pendant une opération, ou « En attente » au
   repos. Barre de progression réelle (débit en Mo/s, temps restant estimé)
   sous l'en-tête pendant une opération, bouton Annuler actif à côté du
   titre. En dessous, les lignes horodatées défilent automatiquement au
   format `21:44:02 - Montage des partitions: OK` et s'accumulent pour la
   durée de l'opération en cours — vidées seulement au démarrage de la
   suivante (`start_operation`), jamais entre-temps. Les résultats de fin
   d'opération (succès ou erreur, jamais de jargon — voir Vocabulaire)
   s'affichent comme une ligne de plus dans le journal, avec les actions
   qui suivaient auparavant sur l'écran Résultat réapparaissant dans
   l'en-tête : bouton Éjecter après une opération qui a écrit sur la carte,
   bouton Afficher dans le Finder/l'Explorateur après une extraction ou une
   injection. Pour l'étape F (éjection, immédiate — aucune progression),
   confirme explicitement dans le journal que la carte peut être retirée
   physiquement, jamais un succès silencieux.

**Vocabulaire :** aucun terme technique dans l'interface. Pas de « périphérique bloc »,
pas de `/dev/sdb`, pas de « partition ». On dit « ta carte SD », « les jeux », « le
système de la console ». Le chemin technique — ou tout message brut du backend
(chemin, nom de système de fichiers...) — n'est jamais dans le message principal :
il suit comme ligne supplémentaire dans le journal de bord (`LogPanel.finish_error`)
— plus de panneau « Détails » séparé à déplier depuis la refonte de navigation
ci-dessus, un journal étant par nature un endroit où tout finit par être visible.

**Langues : français (référence) et anglais.** `r36s_studio/i18n.py` tient
la langue courante, fixée une seule fois au démarrage (`gui/app.py::run`,
depuis `config.json::language`, avant le premier widget). `tr()` lit
`gui/strings.py` (`STRINGS`, français) ou `gui/strings_en.py`
(`STRINGS_EN`) ; `consoles_diverses/` a sa propre paire, même mécanique
(règle d'isolation). Clé absente d'une traduction → français, jamais vide.

- **Sélecteur** (`screens.LanguageSelector`) sur les deux accueils : sous
  « Mode expert » (assisté), sur sa propre ligne sous l'en-tête (expert,
  déjà trois boutons dans 480 px). Noms de langue écrits dans leur langue,
  infobulle bilingue « Langue / Language ». Le choix est mémorisé et
  s'applique **au prochain démarrage** : les écrans lisent `tr()` à leur
  construction, et reconstruire la fenêtre risquerait d'orpheliner un job
  ou la session macOS. Le message qui l'annonce parle la langue choisie
  (`strings.tr_in`).
- **Variables** : chaque traduction garde exactement les mêmes `{…}` et
  formats (`{size_go:.1f}`) que le français, clés identiques (vérifié par
  `tests/test_i18n.py`). Unités (`unit_*`), dates (`datetime_label`,
  `month_NN`) et libellés d'OS (`reveal_*`) passent aussi par `tr()`.
- **Nouvelle langue** : un code dans `i18n.LANGUAGE_NAMES`, un
  `strings_<code>.py` dans `gui/` et `consoles_diverses/` — seulement
  quand quelqu'un peut la relire. Un avertissement faux avant une écriture
  destructive (CLAUDE.md §2 n°6) est pire qu'aucune traduction.
- **Reste en français** : le CLI et le worker (lignes brutes du journal,
  jamais le message principal) et `consoles_diverses/models.py` (journal).
- **Mise en page** : vérifiée par rendu réel dans les deux langues. Les
  tests de largeur (`test_header_buttons_never_overlap…`) sont ignorés
  sans police installée (offscreen nu : chaque lettre est une boîte) —
  les lancer avec `QT_QPA_FONTDIR=C:/Windows/Fonts` sous Windows. Bug
  trouvé au passage : la tuile 1 réservait la hauteur de son titre avec la
  police par défaut de Qt au lieu de celle du thème (18 px pour 21) — bas
  de « Préparer ma carte » / « Prepare my card » coupé ;
  `_tile_label_reserved_height` mesure désormais avec `theme.FONT_FAMILY`.

**Affichage des tailles, une seule base partout :** toute capacité affichée
(carte entière ou octets copiés) utilise la base 1024 (`size_bytes / 1024**3`,
`gui/screens.py::_capacity_go`/`_format_size`, dupliqué côté CLI dans
`__main__.py` pour ne pas faire dépendre le CLI de PySide6) — jamais la base
1000. Se rapproche de l'Explorateur Windows (la plateforme la plus testée dans
ce projet) au prix d'un désaccord avec le Finder macOS/Nautilus, qui utilisent
la base 1000 : une carte annoncée « 128 Go » par son fabricant s'affiche ici
autour de 119 Go. Délibérément un seul nombre partout, jamais un double
affichage Go/Gio — resterait plus simple qu'introduire un terme technique
inconnu d'un néophyte pour un écart que l'utilisateur ne remarque que s'il
compare activement deux écrans.

**Habillage visuel (phase 8) : `gui/theme.py`.** Palette « poste de commande »
sombre et technique, inspirée des interfaces de console de jeu rétro — fond très
sombre, surfaces légèrement plus claires, bordures cyan fines, une seule couleur
d'accent (le cyan, réutilisée pour les bordures actives, les barres de
progression et les icônes). Aucune lueur, ombre portée ni dégradé — Qt les rend
mal (aliasing grossier) et ça nuit à la lisibilité sur une palette déjà sombre.
Toute la palette vit dans ce seul fichier, sous forme de constantes nommées ;
`gui/app.py` applique la feuille de style QSS qui en résulte une fois,
globalement (`QApplication.setStyleSheet`). Les écrans (`gui/screens.py`) ne
posent jamais de couleur en dur : ils fixent un rôle (`role`, ex. `"title"`,
`"secondary"`, `"row"`, `"log"`, `"danger"`) ou un statut de badge
(`badgeKind`) via `setProperty`, et la feuille de style décide de l'apparence à
partir de là — `theme.repolish(widget)` doit être appelé après tout
`setProperty` sur un widget déjà affiché (Qt ne réévalue les sélecteurs
`[propriété="valeur"]` qu'au moment où le style est recalculé). `screens.Screen`
(classe de base commune à tous les écrans) pose systématiquement l'attribut Qt
`WA_StyledBackground` — sans lui, un `QWidget` nu n'honore `background-color`
en QSS que par accident, quand un parent le peint à sa place.

**Corrigé** en ajoutant ces six codes à `_ERROR_MESSAGE_KEYS`, avec un
message convivial dédié chacun. En complément, `gui/strings.py::
error_log_detail(code, msg)` (nouvelle fonction) garantit qu'un futur
code encore non mappé n'est plus jamais un trou total : quand
`friendly_error_message` retombe sur `error_generic`, le code brut du
protocole précède désormais le message dans le détail journalisé (ex.
`CODE_INCONNU : message brut`) plutôt que de disparaître silencieusement
-- un code déjà traduit n'a pas besoin de cette répétition, le message
brut seul suffit comme avant (§5 vocabulaire : le détail brut suit
toujours le message principal comme ligne supplémentaire du journal).
Les six points d'appel de `gui/main_window.py` qui construisaient
`details=self._last_error_msg or ""` en dur passent désormais par cette
fonction. Un test dédié (`tests/test_gui_strings.py::test_every_cli_
emitted_error_code_is_mapped_to_a_friendly_message`) relit littéralement
tous les `emit_error("CODE", ...)` de `__main__.py` et vérifie qu'aucun
ne retombe sur le message générique -- filet de sécurité pour qu'un
futur code ajouté côté CLI ne reproduise pas ce même trou en silence.

**Second passage, sur maquette de référence.** Coins arrondis sur le bandeau de
détection et les lignes d'étape (`border-radius: 10px`, contre 4px avant) et
badges en forme de capsule plutôt que de simple rectangle arrondi. Le bandeau
de détection regroupe désormais, sur une seule ligne : une icône de console
dessinée au `QPainter` (`screens._ConsoleIcon` — pas une image, pour rester
sans dépendance externe), le modèle et la taille de la carte, et le bouton
Rafraîchir aligné à droite ; le bouton Aide (macOS uniquement, §3) est
descendu sur sa propre ligne, en dessous.

**Habillage « Atelier » (refonte totale du 2026-12-15, remplace la palette
cyan).** Thème clair façon papier (`BG_DARK` garde son nom mais vaut
#F5F0E6), cartes blanches, encre #1F1A14, un seul accent rouille (`ACCENT`,
texte posé dessus : `ON_ACCENT`). Titres à empattements : Fraunces Bold
(`assets/Fraunces-Bold.ttf`, OFL, instance statique extraite de la police
variable avec `fontTools` -- Qt ne charge qu'une instance d'une police
variable ; chargée par `app.py::load_bundled_fonts`, repli Georgia). Le
journal reste un bloc sombre (« carnet à l'encre »). Les quatre étapes du
mode expert portent la lettre et la couleur d'un bouton de la console
(`_STEP_SPECS` + propriété `consoleButton` sur `stepIcon`,
`theme.BUTTON_*`) : Y vert copier les jeux sur l'ordinateur, X bleu
installer, B jaune copier des jeux, A rouge éjecter.

**Accueil assisté « Atelier »** (`AssistedLandingScreen`, remplace la
grille de tuiles) : colonne parcours à gauche (`role="rail"`, 280 px,
quatre étapes `_JOURNEY_STEP_KEYS`, lien Mode expert, langue, mises à
jour en bas) ; à droite une seule question à la fois -- « Branche ta
carte » sans carte (étape 1), « Qu'est-ce qu'on fait avec ta carte ? »
dès qu'une carte est là (étape 2) --, pastille d'état de la carte,
illustration `_SdCardArt` (la carte descend dans le lecteur quand elle
est branchée), puis les trois situations en grandes cartes `ChoiceCard`
(`_ASSISTED_CHOICES`), toujours cliquables. Taille minimale de fenêtre :
`ASSISTED_MIN_WIDTH`/`ASSISTED_MIN_HEIGHT` (1120 x 640).

**Mode expert « Atelier »** (`HomeScreen`, refonte du 2026-12-15) : barre
latérale (`role="rail"`, `_EXPERT_SIDEBAR_WIDTH` = 248 px) avec le nom de
l'app, une navigation par rubrique (`navItem` : « Ma carte », « Par
sécurité », « Outils » font défiler `_rows_scroll` jusqu'au titre de la
rubrique, `_scroll_to_section`), Consoles diverses / Console Android, puis
en bas retour au mode assisté, langue, mises à jour, version. Zone
centrale qui défile : titre, carte SD en vedette (`role="heroCard"`,
`_SdCardArt`), les quatre étapes en grille 2 x 2 de cartes
(`_build_row` construit désormais une carte verticale : repère, badge,
titre, description), « Par sécurité » et « Outils » en grilles de 3.
`MainView._apply_layout` : en mode expert l'accueil s'étire et la colonne
console + journal est fixe (360 px) ; pendant un parcours assisté le
panneau gauche revient à 480 px et la colonne droite prend le reste.

**Console dessinée, plus de photo** : `screens.paint_r36s` peint une R36S
de face (écran, croix, haut-parleur + FN, X/Y/A/B colorés, deux sticks,
Select/Start) dans un repère 190 x 300 ; `render_r36s_pixmap` la rend en
4x, `ConsoleArt` la réduit (opacité pleine). `_SCREEN_RECT_FRACTIONS`
découle des constantes du dessin, le terminal couvre donc exactement le
verre. `console.png` et `circuit.png` (et `WindowBackdrop`) ont été
supprimés : fond uni partout. Ne pas redessiner un autre modèle de console
(demande explicite : une R36S, pas une RG406V).

**Retiré, ne pas réintroduire** : les animations de la console (`ConsoleHalo`, `ConsoleBasePlate`, `floatOffset`, minuteur de repeint à 30 im/s, réglage « Animations de la console ») — coût de 7-9 % d'un cœur au repos pour un agrément jamais utilisé. `ConsoleArt` est immobile, à opacité fixe (70 %).

**Terminal d'activité disque sur l'écran de la console** (`ConsoleTerminalOverlay`, alimenté par `MainWindow._on_progress`) : une ligne par événement de progression réel. Retiré à tort puis rétabli (récit dans `docs/bugs-interface.md` : le ralentissement venait d'une carte SD bas de gamme, pas du terminal).

**Rétabli entièrement** : `ConsoleTerminalOverlay`, `ConsoleStage.
append_line`/`start_activity`/`stop_activity`, `_SCREEN_RECT_FRACTIONS`,
`_fit_within_aspect_ratio` et `ConsoleArt.source_size` sont de retour
dans `gui/screens.py`, avec le correctif de repeint cadencé/police mise
en cache conservé (sans coût, toujours une bonne pratique, mais plus
présenté comme correctif d'un problème qu'il n'a jamais résolu) ; les
points d'appel `start_activity`/`stop_activity` et le bloc `append_line`
de `_on_progress` (`gui/main_window.py`) aussi. `LogPanel` (bas de la
colonne droite) reste inchangé, le terminal reste un affichage distinct
et complémentaire, jamais un remplacement.

## Accueil assisté allégé, outils avancés en mode expert

Public visé : le néophyte total (§1). L'accueil assisté ne garde que ce
qui sert à préparer une première carte : « Préparer ma carte » (mise en
avant), « Identifier ma console », « Sauvegarder ma carte », « Éjecter la
carte », « Aide » (`screens.py::_ASSISTED_TILE_SPECS`). Le bouton « Mode
expert » reste en haut à droite.

Déplacés vers le mode expert (`HomeScreen`) : « Installer un système »
(étape C), « Copier mes jeux » (étape E), « Remettre la carte à zéro »
(« Par sécurité »), « Console Android » (bouton d'en-tête), et une
section « Outils » : « Chercher les doublons », « Ranger des jeux
mélangés », « Filtrer par région et par langue », « Web ». Aucun de ces signaux n'existe plus sur `AssistedLandingScreen`
(vérifié par `test_assisted_landing_screen_has_no_advanced_tool`).

Retour à la ligne automatique dans les deux modes :
- assisté : nombre de rangées dérivé du nombre de tuiles
  (`_ASSISTED_GRID_ROWS`, la tuile 1 occupe deux cellules), panneau
  « Carte détectée » à la même hauteur ;
- expert : titre, titres et descriptions des lignes passent à la ligne
  (ils étaient tronqués et tassés avant, constaté au rendu), et la liste
  des lignes défile (`HomeScreen._rows_scroll`) au lieu d'agrandir la
  fenêtre au-delà de 690 px de haut.

Les tâches ad hoc « flash », « copy_games », « reset_card » de
`main_window.py::_start_assisted_ad_hoc_job` ne sont plus déclenchées
par aucune tuile ; le mécanisme reste en place (toujours utilisé par
« backup », « backup_system », « eject »).

**Fenêtres modales bornées à l'écran (`screens.py::Dialog`, 2026-10-21).**
Signalé sur un portable 1366×768 : « Choisis le fichier image » (neuf
firmwares) dépassait l'écran, boutons « Parcourir… »/« Suivant » hors cadre ;
au redimensionnement, la fenêtre disparaissait et l'application restait
bloquée derrière cette fenêtre modale (Gestionnaire des tâches). Reproduit
hors écran : à 150 %, 485 px utilisables pour une hauteur minimale de 497 px
(`Dialog.event` calculait le minimum sans borne) ; Windows ramène la fenêtre
à l'écran, Qt lui réimpose son minimum, en boucle (la boucle elle-même n'est
pas reproductible hors du vrai gestionnaire de fenêtres). Corrigé : minimum
**et** maximum bornés à `Dialog.available_height()` (écran disponible moins
le cadre), fenêtre ramenée dans l'écran à l'affichage ; liste des firmwares
réductible jusqu'à 120 px (elle défile) ; description affichée seulement
pour le firmware choisi, les autres en info-bulle. Vérifié hors écran
(polices absentes, mise en page seule) en 1024/1280/1366/1920 de large à
100/125/150 % ; `tests/test_gui_dialog_fits_screen.py`. **À confirmer sur le
portable** (vrai Windows, vraie mise à l'échelle).
