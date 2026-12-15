# Copyright (c) 2026 Arétro
# Licence : PolyForm Strict 1.0.0, voir LICENSE

"""Feuille de style Qt centralisée (§5) : habillage « Atelier » (refonte
totale du 2026-12-15) -- thème clair façon papier, titres à empattements,
accent rouille, et les couleurs des boutons X/Y/A/B de la console pour les
étapes. Toute
la palette vit ici, sous forme de constantes nommées — un seul fichier à
modifier pour l'ajuster, plutôt que des couleurs éparpillées dans chaque
écran. `gui/app.py` applique `STYLESHEET` une fois, globalement
(`QApplication.setStyleSheet`).

Contraintes délibérées (demandées explicitement) : aucune lueur, ombre
portée ni dégradé — Qt les rend mal (aliasing grossier, artefacts sur les
bords arrondis) et ça nuit à la lisibilité sur une palette déjà sombre.
Des surfaces plates, des bordures fines, une couleur d'accent (la rouille)
pour les bordures actives, les barres de progression et les icônes ; les
quatre couleurs des boutons de la console ne servent qu'à repérer les
étapes du mode expert et les tuiles de l'accueil assisté.

Les écrans (`screens.py`) ne posent jamais de couleur en dur : ils fixent
un rôle (`role`) ou un statut (`badgeKind`) via `setProperty`, et cette
feuille de style décide de l'apparence à partir de là. `repolish()` est
nécessaire après un `setProperty` sur un widget déjà affiché — Qt
n'applique les sélecteurs `[propriété="valeur"]` qu'au moment où le style
est recalculé, pas à chaque changement de propriété."""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

# --- Palette « Atelier » (refonte totale, 2026-12-15) --------------------
#
# Thème clair façon papier : fond crème, cartes blanches, encre presque
# noire, un seul accent rouille pour l'action principale et ce qui est
# « en cours ». Les quatre couleurs des boutons de la console repèrent les
# étapes du mode expert. Toujours des aplats et des coins arrondis : rien
# que Qt rende mal (voir la docstring du module).
#
# `BG_DARK` garde son nom historique (beaucoup de règles le citent) mais
# désigne désormais simplement le fond général, clair.

BG_DARK = "#F5F0E6"  # fond général (papier)
SURFACE = "#FFFFFF"  # cartes, lignes d'étape, champs
SURFACE_RAISED = "#EFE8DB"  # survol/pression d'une ligne cliquable
RAIL_BG = "#EDE5D6"  # colonne « parcours » de l'accueil
BORDER = "#E3DACB"  # bordures neutres
BORDER_ACTIVE = "#C2410C"  # bordures actives (survol, focus) -- accent
TEXT_PRIMARY = "#1F1A14"  # encre
TEXT_SECONDARY = "#6B6256"  # encre atténuée (contraste > 5:1 sur le papier)
ACCENT = "#C2410C"  # rouille : action principale, étape en cours, progression
ACCENT_SOFT = "#9A3412"  # rouille foncée : survol, texte d'accent
ON_ACCENT = "#FFF8F0"  # texte posé sur l'accent
TEXT_BODY = "#4A4339"  # paragraphes d'explication (accueil)

# Boutons de la console : une couleur par étape du mode expert, et le
# texte assorti posé dessus (contraste vérifié > 4.5:1).
BUTTON_X = "#2F62D0"  # bleu -- installer un système
BUTTON_X_FG = "#FFFFFF"
BUTTON_Y = "#1F8A5B"  # vert -- copier les jeux sur l'ordinateur
BUTTON_Y_FG = "#FFFFFF"
BUTTON_A = "#C8303D"  # rouge -- éjecter
BUTTON_A_FG = "#FFFFFF"
BUTTON_B = "#F0B429"  # jaune -- copier des jeux sur la carte
BUTTON_B_FG = "#2B1D00"

# Console dessinée (`screens.paint_r36s`) : boîtier encre sur le papier.
CONSOLE_BODY = "#2B251E"
CONSOLE_DARK = "#14110D"  # croix, sticks, petits boutons
CONSOLE_EDGE = "#4A4238"  # contour des sticks, grille du haut-parleur

# Badges de statut (écran d'accueil, §5) : fond et texte assortis.
STATUS_AVAILABLE_BG = "#E1F1E6"
STATUS_AVAILABLE_FG = "#1E6B3A"  # vert
STATUS_DONE_BG = "#ECE6DA"
STATUS_DONE_FG = "#5F574B"
STATUS_PLATFORM_LIMITED_BG = "#FCEBD2"
STATUS_PLATFORM_LIMITED_FG = "#8A4B00"  # ambre
STATUS_NOT_RELEVANT_BG = "#F0EBE1"
STATUS_NOT_RELEVANT_FG = "#7A7064"
# Distinct de PLATFORM_LIMITED (limite de l'OS) : ici la raison est la
# carte elle-même -- violet pour ne pas laisser croire que changer d'OS
# résoudrait quoi que ce soit.
STATUS_SYSTEM_INCOMPATIBLE_BG = "#EFE6F8"
STATUS_SYSTEM_INCOMPATIBLE_FG = "#5B3A8C"

DANGER_BG = "#FBE9E7"  # écran de confirmation (§5 point 4)
DANGER_BORDER = "#E8A29A"
DANGER_FG = "#B42318"

# Encadré de prudence (fiche "Consoles diverses", bloc "À savoir").
WARNING_BG = STATUS_PLATFORM_LIMITED_BG
WARNING_BORDER = "#E0A458"

LOG_BG = "#1F1A14"  # journal de bord : un carnet à l'encre, seul bloc sombre
LOG_TEXT = "#EDE5D6"
CONSOLE_SCREEN_TEXT = "#F2B48A"  # terminal d'activité sur l'écran de la console

# Police des titres embarquée (`assets/Fraunces-Bold.ttf`, OFL, chargée par
# `app.py::load_bundled_fonts`) ; repli sur une police à empattements.
DISPLAY_FONT_FAMILY = "Fraunces, Georgia, 'Times New Roman', serif"
FONT_FAMILY = "'Segoe UI', -apple-system, 'Helvetica Neue', Arial, sans-serif"
MONO_FONT_FAMILY = "Consolas, 'SF Mono', Menlo, 'Courier New', monospace"


def repolish(widget: QWidget) -> None:
    """À appeler après `setProperty(...)` sur un widget déjà affiché, pour
    que la feuille de style réévalue ses sélecteurs `[propriété="valeur"]`
    -- un `setProperty` seul ne suffit pas une fois le widget déjà rendu
    (ex. badge de statut qui change au rafraîchissement de l'accueil)."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)


STYLESHEET = f"""
/* Un `QWidget` nu n'honore `background-color` en feuille de style que
   si l'attribut WA_StyledBackground est posé (piège Qt classique) --
   `screens.Screen`, la classe de base commune à tous les écrans, le pose
   une fois pour toutes, pour que chaque écran peigne son propre fond
   quel que soit son contexte d'affichage (fenêtre principale ou rendu
   isolé, ex. tests visuels). */
QMainWindow, QWidget {{
    background-color: {BG_DARK};
    color: {TEXT_PRIMARY};
    font-family: {FONT_FAMILY};
    font-size: 13px;
}}

QLabel {{
    background: transparent;
}}

QLabel[role="title"] {{
    font-family: {DISPLAY_FONT_FAMILY};
    font-size: 22px;
    font-weight: 700;
    color: {TEXT_PRIMARY};
}}

QLabel[role="secondary"] {{
    color: {TEXT_SECONDARY};
}}

QLabel[role="rowTitle"] {{
    font-size: 13px;
    font-weight: 600;
    color: {TEXT_PRIMARY};
}}

QLabel[role="rowDesc"] {{
    font-size: 12px;
    color: {TEXT_SECONDARY};
}}

QPushButton {{
    background-color: {SURFACE};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 8px 16px;
}}
QPushButton:hover {{
    border-color: {BORDER_ACTIVE};
}}
QPushButton:pressed {{
    background-color: {SURFACE_RAISED};
}}
QPushButton:disabled {{
    color: {TEXT_SECONDARY};
    border-color: {BORDER};
}}
QPushButton[role="primary"] {{
    background-color: {ACCENT};
    border: 1px solid {ACCENT};
    color: {ON_ACCENT};
    font-weight: 600;
}}
QPushButton[role="primary"]:hover {{
    background-color: {ACCENT_SOFT};
    border-color: {ACCENT_SOFT};
}}
QPushButton[role="flat"] {{
    border: none;
    padding: 2px 4px;
    color: {TEXT_SECONDARY};
}}
QPushButton[role="flat"]:hover {{
    color: {ACCENT_SOFT};
}}
QPushButton[role="cta"] {{
    background-color: {ACCENT};
    color: {ON_ACCENT};
    border: none;
    border-radius: 12px;
    padding: 14px 32px;
    font-weight: bold;
}}
QPushButton[role="cta"]:hover {{
    background-color: {TEXT_PRIMARY};
}}
QPushButton[role="cta"]:pressed {{
    background-color: {BORDER_ACTIVE};
}}

/* Lien externe (fiche "Consoles diverses", carte d'option et section
   Sources) : un vrai bouton visible -- bordure, fond légèrement
   contrasté, coins arrondis -- jamais confondu avec du texte simple
   comme le `role="flat"` utilisé ailleurs (signalé : « Ouvrir la page »
   ressemblait à du texte). Trois teintes croissantes au repos/survol/
   pression, même principe que le `QPushButton` générique ci-dessus. */
QPushButton[role="link"] {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 5px 12px;
    color: {ACCENT_SOFT};
    text-align: left;
}}
QPushButton[role="link"]:hover {{
    background-color: {SURFACE_RAISED};
    border-color: {BORDER_ACTIVE};
}}
QPushButton[role="link"]:pressed {{
    background-color: {BORDER};
    border-color: {BORDER_ACTIVE};
}}

/* Cadre du bandeau carte (accueil) et des lignes d'étape -- même surface,
   coins arrondis, bordure neutre au repos, orange au survol d'une ligne
   cliquable. */
QFrame[role="banner"] {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 16px;
}}
QFrame[role="row"] {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 16px;
}}
QFrame[role="row"]:hover {{
    border-color: {BORDER_ACTIVE};
}}
/* Pendant une opération (§5, refonte navigation) : les six étapes (et la
   sauvegarde) sont désactivées plutôt que masquées -- une ligne plus
   sombre que la surface habituelle, pour se distinguer d'une ligne au
   repos normale (dont la bordure ne change qu'au survol, pas assez
   visible seule pour signaler "indisponible"). */
QFrame[role="row"]:disabled {{
    background-color: {BG_DARK};
}}
QLabel:disabled {{
    color: {TEXT_SECONDARY};
}}

/* Tuiles de l'accueil assisté (§5, refonte menu de tuiles) : même
   famille que QFrame[role="row"] ci-dessus (surface/bordure/hover),
   déclinée en trois rôles -- normale, mise en avant (l'action
   principale, tuile 1), destructive (la seule qui efface, tuile 9). */
QFrame[role="tile"] {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 18px;
}}
QFrame[role="tile"]:hover {{
    border-color: {BORDER_ACTIVE};
}}
QFrame[role="tile"]:disabled {{
    background-color: {BG_DARK};
}}
QFrame[role="tileEmphasized"] {{
    background-color: {ACCENT};
    border: none;
    border-radius: 18px;
}}
QFrame[role="tileEmphasized"]:hover {{
    background-color: {ACCENT_SOFT};
}}
QFrame[role="tileEmphasized"]:disabled {{
    background-color: {SURFACE};
}}
QFrame[role="tileDestructive"] {{
    background-color: {DANGER_BG};
    border: 1px solid {DANGER_BORDER};
    border-radius: 18px;
}}
QFrame[role="tileDestructive"]:hover {{
    border-color: {DANGER_FG};
}}
QFrame[role="tileDestructive"]:disabled {{
    background-color: {BG_DARK};
}}
/* Libellé bas-gauche d'une tuile -- couleur par défaut surchargée sur
   fond plein (tuile 1) et sur fond danger (tuile 9), pour rester lisible
   sur ces deux fonds non neutres. */
QLabel[role="tileLabel"] {{
    font-size: 14px;
    font-weight: 600;
    color: {TEXT_PRIMARY};
}}
QFrame[role="tileEmphasized"] QLabel[role="tileLabel"] {{
    color: {ON_ACCENT};
}}
QFrame[role="tileDestructive"] QLabel[role="tileLabel"] {{
    color: {DANGER_FG};
}}
/* Tuile 1 (« Préparer ma carte ») uniquement -- seule tuile qui porte une
   description sous son libellé, l'un comme l'autre plus grands que le
   reste de la grille (§5, correctif visuel : « c'est l'icône qui doit
   porter la tuile », mais la tuile mise en avant reste un cran au-dessus
   du reste). */
QLabel[role="tileLabelLarge"] {{
    font-family: {DISPLAY_FONT_FAMILY};
    font-size: 16px;
    font-weight: 700;
    color: {ON_ACCENT};
}}
/* Description de la tuile 1 uniquement -- `BG_DARK` comme le libellé
   ci-dessus, jamais `role="rowDesc"` (TEXT_SECONDARY, illisible sur le
   fond orange plein de cette tuile -- correctif visuel demandé). */
QLabel[role="tileDescLarge"] {{
    font-size: 11px;
    color: {ON_ACCENT};
}}

/* En-tête de l'accueil assisté (§5, refonte menu de tuiles) : nom de
   l'application, espacement des lettres géré en Python
   (`QFont.setLetterSpacing` -- non supporté par Qt Style Sheets,
   contrairement à CSS). */
QLabel[role="brandTitle"] {{
    font-family: {DISPLAY_FONT_FAMILY};
    font-size: 22px;
    font-weight: 700;
    color: {TEXT_PRIMARY};
}}
/* Étiquette de section au-dessus de la grille de tuiles (« POUR
   COMMENCER », maquette de référence) -- lettres espacées (Python,
   `QFont.setLetterSpacing`, même raison que `brandTitle`), petite et
   discrète. */
QLabel[role="sectionLabel"] {{
    font-size: 11px;
    font-weight: 600;
    color: {TEXT_SECONDARY};
}}

/* Repère d'une ligne du mode expert : pastille ronde (32 px, rayon 16).
   Les quatre étapes portent la lettre et la couleur d'un bouton de la
   console (`consoleButton`, `screens._STEP_SPECS`) ; les autres lignes
   (« Par sécurité », outils) gardent un losange orange sur fond neutre. */
QLabel[role="stepIcon"] {{
    background-color: {SURFACE_RAISED};
    border: none;
    border-radius: 16px;
    color: {ACCENT_SOFT};
    font-family: {DISPLAY_FONT_FAMILY};
    font-weight: 700;
    font-size: 15px;
    qproperty-alignment: AlignCenter;
}}
QLabel[role="stepIcon"][consoleButton="x"] {{ background-color: {BUTTON_X}; color: {BUTTON_X_FG}; }}
QLabel[role="stepIcon"][consoleButton="y"] {{ background-color: {BUTTON_Y}; color: {BUTTON_Y_FG}; }}
QLabel[role="stepIcon"][consoleButton="a"] {{ background-color: {BUTTON_A}; color: {BUTTON_A_FG}; }}
QLabel[role="stepIcon"][consoleButton="b"] {{ background-color: {BUTTON_B}; color: {BUTTON_B_FG}; }}

/* Pastilles de statut (§5) : forme de capsule (rayon >= moitié de la
   hauteur) plutôt qu'un simple rectangle arrondi. */
QLabel[role="badge"] {{
    border-radius: 9px;
    min-height: 16px;
    padding: 2px 12px;
    font-size: 11px;
    font-weight: 600;
    qproperty-alignment: AlignCenter;
}}
QLabel[badgeKind="available"] {{ background-color: {STATUS_AVAILABLE_BG}; color: {STATUS_AVAILABLE_FG}; }}
QLabel[badgeKind="done"] {{ background-color: {STATUS_DONE_BG}; color: {STATUS_DONE_FG}; }}
QLabel[badgeKind="platform_limited"] {{ background-color: {STATUS_PLATFORM_LIMITED_BG}; color: {STATUS_PLATFORM_LIMITED_FG}; }}
QLabel[badgeKind="not_relevant"] {{ background-color: {STATUS_NOT_RELEVANT_BG}; color: {STATUS_NOT_RELEVANT_FG}; }}
QLabel[badgeKind="system_incompatible"] {{ background-color: {STATUS_SYSTEM_INCOMPATIBLE_BG}; color: {STATUS_SYSTEM_INCOMPATIBLE_FG}; }}
/* Statut des firmwares (§4.6, catalogue) : mêmes tons que les pastilles
   d'étape ci-dessus -- même signal bon/neutre/prudence, pas de nouvelle
   couleur pour la même signification (une seule couleur d'accent, §5). */
QLabel[badgeKind="maintained"] {{ background-color: {STATUS_AVAILABLE_BG}; color: {STATUS_AVAILABLE_FG}; }}
QLabel[badgeKind="archived"] {{ background-color: {STATUS_DONE_BG}; color: {STATUS_DONE_FG}; }}
QLabel[badgeKind="experimental"] {{ background-color: {STATUS_PLATFORM_LIMITED_BG}; color: {STATUS_PLATFORM_LIMITED_FG}; }}
/* Pastilles de carte d'option (fiche "Consoles diverses") : licence (ton
   neutre, même surface que le survol d'une ligne) et restriction "non
   commerciale" (rouge, même paire que `role="danger"` ci-dessous). */
QLabel[badgeKind="neutral"] {{ background-color: {SURFACE_RAISED}; color: {TEXT_SECONDARY}; }}
QLabel[badgeKind="danger"] {{ background-color: {DANGER_BG}; color: {DANGER_FG}; }}

QProgressBar {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 6px;
    text-align: center;
    color: {TEXT_PRIMARY};
    min-height: 18px;
}}
QProgressBar::chunk {{
    background-color: {ACCENT};
    border-radius: 5px;
}}

QListWidget, QLineEdit {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 8px;
    color: {TEXT_PRIMARY};
}}
QListWidget::item {{
    padding: 4px;
}}
QListWidget::item:selected {{
    background-color: {SURFACE_RAISED};
    border: 1px solid {BORDER_ACTIVE};
    color: {TEXT_PRIMARY};
}}

QCheckBox {{
    color: {TEXT_PRIMARY};
    background: transparent;
}}
QCheckBox::indicator {{
    width: 15px;
    height: 15px;
    border: 1px solid {BORDER_ACTIVE};
    border-radius: 4px;
    background-color: {SURFACE};
}}
QCheckBox::indicator:checked {{
    background-color: {ACCENT};
}}

/* Journal de bord, colonne droite (§5, refonte navigation) : cadre à
   bordure neutre (le panneau) contenant la zone de texte -- celle-ci n'a
   pas sa propre bordure (`border: none`), pour ne pas doubler celle du
   panneau qui l'entoure. Seul endroit en police monospace de toute
   l'interface : une console dans la console. */
QFrame[role="logPanel"] {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 16px;
}}
QLabel[role="logHeader"] {{
    font-family: {DISPLAY_FONT_FAMILY};
    font-weight: 700;
    font-size: 14px;
    color: {TEXT_PRIMARY};
}}
QPlainTextEdit[role="log"] {{
    background-color: {LOG_BG};
    color: {LOG_TEXT};
    border: none;
    border-radius: 10px;
    font-family: {MONO_FONT_FAMILY};
    font-size: 11px;
    padding: 6px;
}}

QFrame[role="danger"], QWidget[role="danger"] {{
    background-color: {DANGER_BG};
    border: 1px solid {DANGER_BORDER};
}}

/* Encadré orange -- même rôle que `role="danger"` mais pour un signal de
   prudence plutôt que de danger (fiche "Consoles diverses", bloc « À
   savoir », §docs/consoles-diverses-design.md). */
QFrame[role="warning"], QWidget[role="warning"] {{
    background-color: {WARNING_BG};
    border: 1px solid {WARNING_BORDER};
}}

QLabel[role="dangerTitle"] {{
    font-family: {DISPLAY_FONT_FAMILY};
    font-size: 22px;
    font-weight: 700;
    color: {TEXT_PRIMARY};
}}
QLabel[role="dangerMessage"] {{
    font-size: 15px;
    color: {TEXT_PRIMARY};
}}

QLabel[role="details"] {{
    color: {TEXT_SECONDARY};
    font-family: {MONO_FONT_FAMILY};
    font-size: 11px;
}}

QScrollBar:vertical {{
    background: {BG_DARK};
    width: 10px;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background: {SURFACE_RAISED};
    border-radius: 4px;
    min-height: 24px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}

/* --- Accueil « Atelier » (screens.AssistedLandingScreen) ------------- */
QFrame[role="rail"] {{
    background-color: {RAIL_BG};
    border: none;
    border-right: 1px solid {BORDER};
}}
QFrame[role="rail"] QLabel, QFrame[role="rail"] QWidget {{
    background: transparent;
}}
QLabel[role="railBrand"] {{
    font-family: {DISPLAY_FONT_FAMILY};
    font-size: 24px;
    font-weight: 700;
    color: {TEXT_PRIMARY};
}}
QLabel[role="display"] {{
    font-family: {DISPLAY_FONT_FAMILY};
    font-size: 40px;
    font-weight: 700;
    color: {TEXT_PRIMARY};
}}
QLabel[role="kicker"] {{
    font-size: 12px;
    font-weight: 600;
    color: {ACCENT};
}}
QLabel[role="lead"] {{
    font-size: 15px;
    color: {TEXT_BODY};
}}
QLabel[role="journeyDot"] {{
    border: 2px solid {BORDER};
    border-radius: 15px;
    background-color: transparent;
    color: {TEXT_SECONDARY};
    font-weight: 600;
    font-size: 13px;
}}
QLabel[role="journeyDot"][journeyState="current"] {{
    border: none;
    background-color: {TEXT_PRIMARY};
    color: {BG_DARK};
}}
QLabel[role="journeyDot"][journeyState="done"] {{
    border: none;
    background-color: {ACCENT};
    color: {ON_ACCENT};
}}
QFrame[role="journeyLine"] {{
    background-color: {BORDER};
    border: none;
}}
QLabel[role="journeyTitle"] {{
    font-size: 14px;
    color: {TEXT_SECONDARY};
}}
QLabel[role="journeyTitle"][journeyState="current"] {{
    font-weight: 600;
    color: {TEXT_PRIMARY};
}}
QLabel[role="journeyNote"] {{
    font-size: 12px;
    font-weight: 600;
    color: {ACCENT};
}}
QPushButton[role="railLink"] {{
    background: transparent;
    border: none;
    padding: 0;
    color: {ACCENT};
    font-weight: 600;
    text-align: left;
}}
QPushButton[role="railLink"]:hover {{
    color: {ACCENT_SOFT};
}}
QPushButton[role="ghost"] {{
    background: transparent;
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 8px 14px;
    font-weight: 600;
}}
QPushButton[role="ghost"]:hover {{
    border-color: {BORDER_ACTIVE};
}}
QFrame[role="statusPill"] {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 14px;
}}
QLabel[role="statusDot"] {{
    border-radius: 5px;
    background-color: {WARNING_BORDER};
}}
QLabel[role="statusDot"][deviceState="present"] {{
    background-color: {STATUS_AVAILABLE_FG};
}}
QFrame[role="choiceCard"] {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 18px;
}}
QFrame[role="choiceCard"]:hover {{
    border-color: {BORDER_ACTIVE};
}}
QFrame[role="choiceCardPrimary"] {{
    background-color: {ACCENT};
    border: none;
    border-radius: 18px;
}}
QFrame[role="choiceCardPrimary"]:hover {{
    background-color: {ACCENT_SOFT};
}}
QLabel[role="choiceTitle"] {{
    font-family: {DISPLAY_FONT_FAMILY};
    font-size: 21px;
    font-weight: 700;
    color: {TEXT_PRIMARY};
}}
QLabel[role="choiceDesc"] {{
    font-size: 13px;
    color: {TEXT_SECONDARY};
}}
QFrame[role="choiceCardPrimary"] QLabel[role="choiceTitle"],
QFrame[role="choiceCardPrimary"] QLabel[role="choiceDesc"] {{
    color: {ON_ACCENT};
}}

/* --- Mode expert « Atelier » (screens.HomeScreen) --------------------- */
QPushButton[role="navItem"] {{
    background: transparent;
    border: none;
    border-radius: 10px;
    padding: 9px 12px;
    text-align: left;
    font-weight: 600;
    color: {TEXT_PRIMARY};
}}
QPushButton[role="navItem"]:hover {{
    background-color: {SURFACE};
    color: {ACCENT_SOFT};
}}
QPushButton[role="navItem"]:disabled {{
    color: {TEXT_SECONDARY};
}}
QLabel[role="navSection"] {{
    font-size: 11px;
    font-weight: 600;
    color: {TEXT_SECONDARY};
    padding: 4px 12px;
}}
QFrame[role="heroCard"] {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 20px;
}}
QLabel[role="heroTitle"] {{
    font-family: {DISPLAY_FONT_FAMILY};
    font-size: 22px;
    font-weight: 700;
    color: {TEXT_PRIMARY};
}}
QLabel[role="sectionTitle"] {{
    font-family: {DISPLAY_FONT_FAMILY};
    font-size: 17px;
    font-weight: 700;
    color: {TEXT_PRIMARY};
}}
"""
