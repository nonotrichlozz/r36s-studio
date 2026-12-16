# Copyright (c) 2026 Arétro
# Licence : PolyForm Strict 1.0.0, voir LICENSE

"""Consoles qui existent en plusieurs versions qu'on ne peut pas confondre.

Le serveur ne trouve une fiche du catalogue que sur une correspondance
exacte (id, nom ou alias : `r36s-studio-cloud`, `findInIndex`) : taper
« R36SX » ne trouve donc pas la fiche « R36SX v2.7 ». Ajouter « R36SX »
comme alias de cette fiche serait dangereux : la sauvegarde et le réglage
TreeFrogUI qu'elle installe sont propres à la v2.7, une R36SX v2.6 les
recevrait aussi. L'écran pose donc la question avant d'interroger le
serveur, puis cherche le nom complet de la version choisie.

Un choix sans `reference` est une version sans fiche dans R36S Studio :
l'écran le dit, sans lancer de recherche (une fiche trouvée par IA pour un
modèle si proche pourrait proposer les fichiers de l'autre version)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Dict, Optional, Tuple


@dataclass(frozen=True)
class ChoixVersion:
    libelle: str  # texte du bouton, tel quel (nom de modèle, pas traduit)
    reference: Optional[str]  # recherche à lancer ; None = pas encore de fiche


@dataclass(frozen=True)
class Famille:
    nom: str
    choix: Tuple[ChoixVersion, ...]
    aide_cle: str  # clé de `strings.py` : où trouver la version sur la console


def _cle(reference: str) -> str:
    """Majuscules, accents, espaces, tirets et points ignorés : « R36SX »,
    « r36 sx » et « R36-SX » donnent la même clé."""
    sans_accents = "".join(
        c for c in unicodedata.normalize("NFD", reference) if unicodedata.category(c) != "Mn"
    )
    return re.sub(r"[^0-9a-z]", "", sans_accents.lower())


FAMILLES: Dict[str, Famille] = {
    "r36sx": Famille(
        nom="R36SX",
        choix=(
            ChoixVersion("R36SX v2.6", None),
            ChoixVersion("R36SX v2.7", "R36SX v2.7"),
        ),
        aide_cle="version_aide_r36sx",
    ),
}


def famille_a_preciser(reference: str) -> Optional[Famille]:
    """La famille dont `reference` est le nom seul (sans version), sinon
    None -- « R36SX v2.7 » part directement au serveur."""
    return FAMILLES.get(_cle(reference))
