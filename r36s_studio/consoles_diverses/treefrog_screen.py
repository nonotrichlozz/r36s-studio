# Copyright (c) 2026 Arétro
# Licence : PolyForm Strict 1.0.0, voir LICENSE

"""Écran « Installer TreeFrogUI » (option d'une fiche vérifiée,
`treefrog.py`) : choix de la carte, état de la carte et options, travail,
résultat. Liste des cartes, formatage et éjection viennent de `MainWindow`
(`set_services`) : ce paquet n'appelle jamais lui-même l'élévation."""

from __future__ import annotations

import time
from typing import Callable, List, Optional

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from r36s_studio.gui.screens import ConfirmDialog, Screen, _format_size
from r36s_studio.gui.strings import tr as tr_gui
from r36s_studio.identify.rocknix import default_firmware_downloads_dir

from . import treefrog
from .procedure_runner import AppelRunner
from .procedure_screen import _build_restriction_banner_texte, _journaliser_fichier
from .screen import _link_widget, _plain_label
from .strings import tr

_INTERVALLE_PROGRESSION = 0.2  # secondes : py7zr écrit par petits blocs


class TreeFrogRunner(QThread):
    progression = Signal(str, "qint64", "qint64")  # étape, fait, total (0 : inconnu)
    journal = Signal(str)
    echec = Signal(str, str)  # code TreeFrogErreur, détail
    termine = Signal(object)  # treefrog.Resultat

    def __init__(self, plan: treefrog.Plan, services: treefrog.Services, parent=None):
        super().__init__(parent)
        self._plan, self._services = plan, services
        self._annule = False
        self._derniere = (None, 0.0)

    def annuler(self) -> None:
        self._annule = True

    def _progression(self, etape: str, fait: int, total: int) -> None:
        maintenant = time.monotonic()
        if etape != self._derniere[0] or fait >= total or maintenant - self._derniere[1] >= _INTERVALLE_PROGRESSION:
            self._derniere = (etape, maintenant)
            self.progression.emit(etape, fait, total)

    def run(self) -> None:
        try:
            resultat = treefrog.executer(
                self._plan, self._services, self._progression, self.journal.emit, lambda: self._annule
            )
        except treefrog.TreeFrogErreur as exc:
            self.echec.emit(exc.code, exc.detail)
        except Exception as exc:  # jamais une exception qui traverse le thread
            self.echec.emit("inattendu", f"{type(exc).__name__}: {exc}")
        else:
            self.termine.emit(resultat)


class TreeFrogScreen(Screen):
    back_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._modele: Optional[treefrog.Modele] = None
        self._cartes: List[treefrog.Carte] = []
        self._carte: Optional[treefrog.Carte] = None
        self._plan: Optional[treefrog.Plan] = None
        self._runner = None
        self._lister: Callable[[], List[treefrog.Carte]] = list
        self._formater: Callable[[str], tuple] = lambda chemin: (False, "indisponible")
        self._ejecter: Callable[[str], tuple] = lambda chemin: (False, "indisponible")
        self._confirmation = ConfirmDialog(self)
        self._confirmation.confirmed.connect(self._restauration_confirmee)

        racine = QVBoxLayout(self)
        haut = QHBoxLayout()
        self._back = QPushButton(tr("proc_back"))
        self._back.setProperty("role", "flat")
        self._back.clicked.connect(self.back_requested.emit)
        haut.addWidget(self._back)
        haut.addStretch()
        self._titre = _plain_label("", role="title")
        haut.addWidget(self._titre)
        haut.addStretch()
        racine.addLayout(haut)
        self._pages = QStackedWidget()
        racine.addWidget(self._pages, 1)
        self._journal = QPlainTextEdit()
        self._journal.setReadOnly(True)
        self._journal.setProperty("role", "log")
        self._journal.setMaximumHeight(120)
        racine.addWidget(self._journal)

        self._page_carte = self._page()
        self._page_options = self._page()
        self._page_travail = self._page()
        self._page_fin = self._page()
        self._construire_carte()
        self._construire_travail()

    # --- outillage (même principe que ProcedureScreen) -----------------------

    def _page(self) -> QVBoxLayout:
        defile = QScrollArea()
        defile.setWidgetResizable(True)
        contenu = QWidget()
        disposition = QVBoxLayout(contenu)
        defile.setWidget(contenu)
        self._pages.addWidget(defile)
        disposition.setProperty("defile", defile)
        return disposition

    def _montrer(self, disposition: QVBoxLayout) -> None:
        self._pages.setCurrentWidget(disposition.property("defile"))

    @staticmethod
    def _vider(disposition: QVBoxLayout) -> None:
        while disposition.count():
            element = disposition.takeAt(0)
            if element.widget() is not None:
                element.widget().deleteLater()
            elif element.layout() is not None:
                TreeFrogScreen._vider(element.layout())

    def _log(self, texte: str) -> None:
        self._journal.appendPlainText(texte)
        _journaliser_fichier(f"[TreeFrogUI] {texte}")

    def set_services(self, lister: Callable, formater: Callable, ejecter: Callable) -> None:
        """Fournis par `MainWindow` : `lister() -> [treefrog.Carte]`,
        `formater(chemin) -> (ok, code)`, `ejecter(chemin) -> (ok, code)`,
        appelés hors du thread Qt."""
        self._lister, self._formater, self._ejecter = lister, formater, ejecter

    # --- 1. choix de la carte ----------------------------------------------

    def start(self, modele_id: str) -> None:
        self._modele = treefrog.modele_actif(modele_id)
        self._journal.clear()
        if self._modele is None:
            return
        self._titre.setText(tr("treefrog_title", modele=self._modele.nom))
        self._log(f"Ouverture : TreeFrogUI pour {self._modele.nom}")
        self._montrer(self._page_carte)
        self._rafraichir()

    def _construire_carte(self) -> None:
        page = self._page_carte
        page.addWidget(_plain_label(tr("treefrog_intro"), wrap=True))
        page.addWidget(_link_widget(treefrog.PAGE_INSTALLATION, tr("treefrog_page_button")), alignment=Qt.AlignLeft)
        page.addWidget(_plain_label(tr("treefrog_card_title"), role="rowTitle"))
        self._liste = QListWidget()
        self._liste.itemSelectionChanged.connect(lambda: self._continuer.setEnabled(bool(self._liste.selectedItems())))
        page.addWidget(self._liste)
        self._statut_cartes = _plain_label("", role="secondary", wrap=True)
        page.addWidget(self._statut_cartes)
        boutons = QHBoxLayout()
        self._rafraichir_bouton = QPushButton(tr("treefrog_refresh"))
        self._rafraichir_bouton.clicked.connect(self._rafraichir)
        self._continuer = QPushButton(tr("proc_continue"))
        self._continuer.setProperty("role", "primary")
        self._continuer.clicked.connect(self._analyser)
        boutons.addWidget(self._rafraichir_bouton)
        boutons.addStretch()
        boutons.addWidget(self._continuer)
        page.addLayout(boutons)
        page.addStretch()

    def _rafraichir(self) -> None:
        self._liste.clear()
        self._continuer.setEnabled(False)
        self._rafraichir_bouton.setEnabled(False)
        self._statut_cartes.setText(tr("treefrog_cards_searching"))
        self._runner = AppelRunner(self._lister, self)
        self._runner.termine.connect(self._cartes_listees)
        self._runner.start()

    def _cartes_listees(self, cartes) -> None:
        self._rafraichir_bouton.setEnabled(True)
        self._cartes = list(cartes or [])
        for carte in self._cartes:
            item = QListWidgetItem(_ligne_carte(carte))
            item.setData(Qt.UserRole, carte)
            self._liste.addItem(item)
        self._statut_cartes.setText("" if self._cartes else tr("treefrog_cards_none"))
        self._log(f"Cartes proposées : {len(self._cartes)}")

    # --- 2. état de la carte et options --------------------------------------

    def _analyser(self) -> None:
        items = self._liste.selectedItems()
        if not items:
            return
        self._carte = items[0].data(Qt.UserRole)
        carte, modele = self._carte, self._modele
        self._log(f"Carte choisie : {carte.nom} ({carte.chemin}), racine {carte.racine or '-'}")
        self._runner = AppelRunner(
            lambda: (treefrog.etat_carte(carte.racine, modele), treefrog.plan_jeux(carte.racine) if carte.racine else []),
            self,
        )
        self._runner.termine.connect(self._afficher_options)
        self._runner.start()

    def _afficher_options(self, analyse) -> None:
        etat, plan_jeux = analyse if analyse else ("illisible", [])
        self._log(f"État de la carte : {etat}")
        modele, carte = self._modele, self._carte
        page = self._page_options
        self._vider(page)
        page.addWidget(_plain_label(tr("treefrog_chosen_card", carte=_ligne_carte(carte)), role="rowTitle", wrap=True))
        page.addWidget(_plain_label(tr(f"treefrog_state_{etat}", modele=modele.nom), wrap=True))

        actions = {"treefrog": ("maj", "complete", "restaurer"), "sauvegarde": ("complete",)}.get(etat, ("restaurer",))
        self._groupe_actions = QButtonGroup(self)
        for action in actions:
            bouton = QRadioButton(tr(f"treefrog_action_{action}"))
            bouton.setProperty("action", action)
            bouton.setChecked(action == actions[0])
            self._groupe_actions.addButton(bouton)
            page.addWidget(bouton)
            page.addWidget(_plain_label(tr(f"treefrog_action_{action}_desc", modele=modele.nom), role="rowDesc", wrap=True))
        if "restaurer" in actions:
            page.addWidget(_build_restriction_banner_texte(tr("treefrog_restore_warning", modele=modele.nom)))

        self._case_jeux = QCheckBox(tr("treefrog_move_games"))
        self._case_jeux.setChecked(False)
        if plan_jeux and actions != ("restaurer",):
            page.addWidget(self._case_jeux)
            apercu = QPlainTextEdit("\n".join(
                tr("treefrog_move_line", source=d.source, destination=d.destination, nombre=len(d.fichiers))
                for d in plan_jeux
            ))
            apercu.setReadOnly(True)
            apercu.setMaximumHeight(110)
            page.addWidget(apercu)
            page.addWidget(_plain_label(tr("treefrog_move_games_desc"), role="rowDesc", wrap=True))
        self._case_log = QCheckBox(tr("treefrog_log_txt"))
        self._case_log.setChecked(False)
        page.addWidget(self._case_log)
        page.addWidget(_plain_label(tr("treefrog_log_txt_desc"), role="rowDesc", wrap=True))

        installer = QPushButton(tr("treefrog_install"))
        installer.setProperty("role", "primary")
        installer.clicked.connect(self._installer)
        retour = QPushButton(tr("treefrog_other_card"))
        retour.clicked.connect(lambda: self._montrer(self._page_carte))
        boutons = QHBoxLayout()
        boutons.addWidget(retour)
        boutons.addStretch()
        boutons.addWidget(installer)
        page.addLayout(boutons)
        page.addStretch()
        self._montrer(page)

    def _installer(self) -> None:
        bouton = self._groupe_actions.checkedButton()
        action = bouton.property("action") if bouton is not None else "restaurer"
        self._plan = treefrog.Plan(
            self._modele,
            self._carte,
            action,
            deplacer_jeux=self._case_jeux.isChecked() and action != "restaurer",
            creer_log=self._case_log.isChecked(),
        )
        self._log(f"Choix : {action}, déplacer les jeux={self._plan.deplacer_jeux}, log.txt={self._plan.creer_log}")
        if action == "restaurer":
            # Écriture sur le périphérique brut (formatage) : fenêtre rouge,
            # case jamais pré-cochée et mot à taper (CLAUDE.md §5).
            self._confirmation.set_card(self._carte.nom, self._carte.taille, typed_word=tr_gui("confirm_typed_word"))
            self._confirmation.open()
            return
        self._lancer()

    def _restauration_confirmee(self) -> None:
        self._confirmation.close()
        self._log("Effacement de la carte confirmé.")
        self._lancer()

    # --- 3. travail -----------------------------------------------------------

    def _construire_travail(self) -> None:
        page = self._page_travail
        self._travail_titre = _plain_label(tr("treefrog_working_title"), role="title")
        self._travail_statut = _plain_label("", wrap=True)
        self._barre = QProgressBar()
        self._annuler = QPushButton(tr("proc_cancel"))
        self._annuler.clicked.connect(lambda: self._runner.annuler() if hasattr(self._runner, "annuler") else None)
        for widget in (self._travail_titre, self._travail_statut, self._barre, self._annuler):
            page.addWidget(widget)
        page.addWidget(_plain_label(tr("treefrog_keep_card"), role="secondary", wrap=True))
        page.addStretch()

    def _lancer(self) -> None:
        services = treefrog.Services(
            lister_cartes=self._lister,
            formater=self._formater,
            ejecter=self._ejecter,
            dossier_cache=default_firmware_downloads_dir(),
        )
        self._back.setEnabled(False)
        self._annuler.setEnabled(True)
        self._barre.setRange(0, 0)
        self._travail_statut.setText(tr("treefrog_step_release"))
        self._montrer(self._page_travail)
        runner = TreeFrogRunner(self._plan, services, self)
        runner.progression.connect(self._progression)
        runner.journal.connect(self._log)
        runner.echec.connect(self._echec)
        runner.termine.connect(self._termine)
        self._runner = runner
        runner.start()

    def _progression(self, etape: str, fait: int, total: int) -> None:
        # Formatage puis éjection : plus d'annulation possible sans abîmer la carte.
        self._annuler.setEnabled(etape in ("telechargement", "sauvegarde", "copie"))
        texte = tr(f"treefrog_step_{etape}")
        if total:
            self._barre.setRange(0, 1000)
            self._barre.setValue(int(fait * 1000 / total))
            texte += f" ({_format_size(fait)} / {_format_size(total)})"
        else:
            self._barre.setRange(0, 0)
        self._travail_statut.setText(texte)

    # --- 4. résultat --------------------------------------------------------

    def _fin(self, titre: str, lignes: List[str], reessayer: bool, lien: bool = False) -> None:
        self._back.setEnabled(True)
        page = self._page_fin
        self._vider(page)
        page.addWidget(_plain_label(titre, role="title", wrap=True))
        for ligne in lignes:
            page.addWidget(_plain_label(ligne, wrap=True))
        if lien:
            page.addWidget(_link_widget(treefrog.PAGE_INSTALLATION, tr("treefrog_page_button")), alignment=Qt.AlignLeft)
        boutons = QHBoxLayout()
        if reessayer:
            bouton = QPushButton(tr("proc_retry"))
            bouton.setProperty("role", "primary")
            bouton.clicked.connect(lambda: self._montrer(self._page_carte) or self._rafraichir())
            boutons.addWidget(bouton)
        terminer = QPushButton(tr("proc_done_back"))
        terminer.clicked.connect(self.back_requested.emit)
        boutons.addWidget(terminer)
        boutons.addStretch()
        page.addLayout(boutons)
        page.addStretch()
        self._montrer(page)

    def _echec(self, code: str, detail: str) -> None:
        self._log(f"Problème ({code}) : {detail}")
        cle = f"treefrog_error_{code}"
        if code == "format" and detail in ("ELEVATION_REFUSED", "refus"):
            cle = "treefrog_error_format_refus"
        message = tr(cle if cle in _cles_erreur() else "treefrog_error_inattendu")
        source = code in ("empreinte", "release", "archive")
        lignes = [message, tr("treefrog_error_page_hint")] if source else [message]
        self._fin(tr("proc_error_title"), lignes, reessayer=True, lien=source)

    def _termine(self, resultat: treefrog.Resultat) -> None:
        plan = self._plan
        lignes = [tr("treefrog_done_maj" if plan.action == "maj" else "treefrog_done_complete", version=resultat.version)]
        if plan.deplacer_jeux:
            lignes.append(tr("treefrog_done_games", nombre=resultat.jeux_deplaces, laisses=len(resultat.jeux_laisses)))
        if plan.creer_log:
            lignes.append(tr("treefrog_done_log", dossier=plan.modele.install_first))
        lignes.append(tr("treefrog_done_next") if resultat.ejectee else tr("treefrog_done_next_not_ejected"))
        self._fin(tr("treefrog_done_title"), lignes, reessayer=False)


def _ligne_carte(carte: treefrog.Carte) -> str:
    taille = _format_size(carte.taille)
    if not carte.racine:
        return tr("treefrog_card_unreadable", nom=carte.nom, taille=taille)
    libre = _format_size(carte.libre) if carte.libre is not None else "?"
    return tr("treefrog_card_line", racine=carte.racine, nom=carte.nom, taille=taille, libre=libre)


def _cles_erreur() -> set:
    from .strings import STRINGS

    return {cle for cle in STRINGS if cle.startswith("treefrog_error_")}


__all__ = ["TreeFrogRunner", "TreeFrogScreen"]
