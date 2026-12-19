"""Installation de TreeFrogUI (`consoles_diverses/treefrog.py`,
`treefrog_screen.py`) : dernière release stable, état de la carte, copie en
fusion du payload puis d'install_first, update.zip copié sans être extrait,
sauvegarde restaurée sans son dossier d'enveloppe, jeux déplacés sans rien
supprimer, vérification, enchaînement complet (services factices : aucun
réseau, aucun disque réel, aucune élévation)."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import py7zr
import pytest
from PySide6.QtWidgets import QCheckBox, QLabel, QRadioButton

from r36s_studio.consoles_diverses import treefrog as tf
from r36s_studio.consoles_diverses import treefrog_screen as ts
from r36s_studio.consoles_diverses.models import fiche_depuis_json
from r36s_studio.consoles_diverses.procedures.telechargement import TelechargementErreur
from r36s_studio.consoles_diverses.strings import tr
from r36s_studio.gui.screens import ConfirmDialog, _format_size

MODELE = tf.MODELES["r36sx-v2.7"]
LOGO_SAUVEGARDE = MODELE.sauvegarde.taille_logo
SHA = "a" * 64


# --- fabriques ------------------------------------------------------------------


def _release_json(**surcharge):
    donnees = {
        "tag_name": "v2.0.0_f",
        "prerelease": False,
        "draft": False,
        "assets": [
            {
                "name": "TreeFrogUI_v2.0.0_f.zip",
                "browser_download_url": "https://github.com/tzubertowski/TreeFrogUI/releases/download/v2.0.0_f/TreeFrogUI_v2.0.0_f.zip",
                "size": 209483442,
                "digest": "sha256:" + SHA,
            },
            {
                "name": "update.zip",
                "browser_download_url": "https://github.com/tzubertowski/TreeFrogUI/releases/download/v2.0.0_f/update.zip",
                "size": 131366525,
                "digest": "sha256:" + "b" * 64,
            },
        ],
    }
    donnees.update(surcharge)
    return donnees


def _opener(donnees):
    def ouvrir(url, data=None):
        assert url == "https://api.github.com/repos/tzubertowski/TreeFrogUI/releases/latest"
        return io.BytesIO(json.dumps(donnees).encode())

    return ouvrir


def _zip_release(chemin: Path, membres=None) -> Path:
    membres = membres or {
        "release/cubegm/setting.xml": b"commun",
        "release/cubegm/cores/libemu_gba.so": b"gba",
        "release/frogui/frogui": b"ui",
        "release/roms/gba/": b"",
        "release/MD/dummy.md": b"1\n",
        "release/MD/filelist.csv": b"dummy.md,TreeFrogUI,MD\n",
        "release/ARCHIVE/theme.muxthm": b"theme",
        "release/docs/a.md": b"pas copie",
        "release/README.md": b"pas copie",
        "release/rootfs/etc/mdev/mount-helper.sh": b"pas copie",
        "release/install_first/r36sx/cubegm/setting.xml": b"r36sx",
        "release/install_first/r36sx/cubegm/zhijack.sh": b"hook",
        "release/install_first/sf3000/cubegm/setting.xml": b"sf3000",
    }
    with zipfile.ZipFile(chemin, "w") as archive:
        for nom, contenu in membres.items():
            archive.writestr(nom, contenu)
    return chemin


def _sauvegarde_7z(chemin: Path, tmp_path: Path) -> Path:
    source = tmp_path / "source_7z"
    fichiers = {
        "R36SX V2.7 Minimal Backup/cubegm/xgame-logo.bmp": b"L" * 32,
        "R36SX V2.7 Minimal Backup/cubegm/rkgame": b"menu",
        "R36SX V2.7 Minimal Backup/rootfs/etc/inittab": b"init",
        "R36SX V2.7 Minimal Backup/GBA/filelist.csv": b"",
        "R36SX V2.7 Minimal Backup/System Volume Information/IndexerVolumeGuid": b"x",
    }
    for nom, contenu in fichiers.items():
        (source / nom).parent.mkdir(parents=True, exist_ok=True)
        (source / nom).write_bytes(contenu)
    (source / "R36SX V2.7 Minimal Backup/roms").mkdir()
    with py7zr.SevenZipFile(chemin, "w") as archive:
        archive.writeall(source / "R36SX V2.7 Minimal Backup", "R36SX V2.7 Minimal Backup")
    return chemin


def _carte_sauvegarde(racine: Path, logo: int = LOGO_SAUVEGARDE) -> Path:
    (racine / "cubegm").mkdir(parents=True)
    (racine / "rootfs").mkdir()
    (racine / "cubegm" / "xgame-logo.bmp").write_bytes(b"L" * logo)
    return racine


# --- release ----------------------------------------------------------------------


def test_derniere_release_prend_le_zip_complet_et_update_zip_avec_leurs_empreintes():
    release = tf.derniere_release(_opener(_release_json()))
    assert release.version == "v2.0.0_f"
    assert release.complet.nom == "TreeFrogUI_v2.0.0_f.zip" and release.complet.sha256 == SHA
    assert release.maj.nom == "update.zip" and release.maj.sha256 == "b" * 64


@pytest.mark.parametrize(
    "surcharge",
    [
        {"prerelease": True},  # jamais une pré-version, même si GitHub la renvoyait
        {"assets": [{**_release_json()["assets"][0], "digest": None}]},  # pas d'empreinte : refusé
        {"assets": [{**_release_json()["assets"][0], "browser_download_url": "https://example.com/x.zip"}]},
    ],
)
def test_derniere_release_refuse_une_version_inutilisable(surcharge):
    with pytest.raises(tf.TreeFrogErreur) as erreur:
        tf.derniere_release(_opener(_release_json(**surcharge)))
    assert erreur.value.code == "release"


def test_github_injoignable_est_une_erreur_reseau():
    def ouvrir(url, data=None):
        raise OSError("hors ligne")

    with pytest.raises(tf.TreeFrogErreur) as erreur:
        tf.derniere_release(ouvrir)
    assert erreur.value.code == "reseau"


# --- état de la carte -------------------------------------------------------------


def test_etat_carte(tmp_path):
    assert tf.etat_carte(None, MODELE) == "illisible"
    assert tf.etat_carte(str(tmp_path), MODELE) == "autre"
    sauvegarde = _carte_sauvegarde(tmp_path / "s")
    assert tf.etat_carte(str(sauvegarde), MODELE) == "sauvegarde"
    # Carte d'usine : même dossiers, logo de 1 228 854 octets.
    assert tf.etat_carte(str(_carte_sauvegarde(tmp_path / "u", logo=LOGO_SAUVEGARDE - 2)), MODELE) == "usine"
    (sauvegarde / "frogui").mkdir()
    assert tf.etat_carte(str(sauvegarde), MODELE) == "treefrog"
    maj = tmp_path / "m"
    (maj / ".treefrog-update").mkdir(parents=True)
    assert tf.etat_carte(str(maj), MODELE) == "treefrog"


def test_seule_la_r36sx_v27_est_active():
    assert tf.modele_actif("r36sx-v2.7") is MODELE
    assert {m.install_first for m in tf.MODELES.values()} >= {
        "r36sx", "r36hd", "gb350", "sf3000", "sf3000hd", "sf3000hd_nohdmi", "sf3100", "sf3500"
    }
    assert [m.id for m in tf.MODELES.values() if m.actif] == ["r36sx-v2.7"]
    assert tf.modele_actif("gb350") is None and tf.modele_actif(None) is None


# --- copie --------------------------------------------------------------------------


def test_payload_fusionne_puis_install_first_ecrase(tmp_path):
    carte = _carte_sauvegarde(tmp_path / "carte")
    (carte / "cubegm" / "a_moi.txt").write_bytes(b"garde")
    (carte / "cubegm" / "cores").mkdir()
    (carte / "cubegm" / "cores" / "libemu_gba.so").write_bytes(b"ancien coeur, plus long")
    attendus = tf.ecrire_payload(_zip_release(tmp_path / "r.zip"), str(carte), "r36sx", lambda f, t: None, lambda: False)

    assert (carte / "cubegm" / "setting.xml").read_bytes() == b"r36sx"  # install_first écrase le payload
    assert (carte / "cubegm" / "zhijack.sh").read_bytes() == b"hook"
    assert (carte / "cubegm" / "cores" / "libemu_gba.so").read_bytes() == b"gba"
    assert (carte / "cubegm" / "a_moi.txt").read_bytes() == b"garde"  # rien d'autre supprimé
    assert (carte / "MD" / "dummy.md").is_file() and (carte / "ARCHIVE" / "theme.muxthm").is_file()
    assert (carte / "roms" / "gba").is_dir()
    for absent in ("release", "docs", "README.md", "install_first", "rootfs/etc"):
        assert not (carte / absent).exists()
    assert attendus["cubegm/setting.xml"] == ("cubegm/setting.xml", len(b"r36sx"))
    assert tf.verifier(str(carte), attendus) == []
    (carte / "frogui" / "frogui").write_bytes(b"u")
    assert tf.verifier(str(carte), attendus) == ["taille 1 au lieu de 2 : frogui/frogui"]


def test_release_sans_install_first_du_modele_refusee(tmp_path):
    archive = _zip_release(tmp_path / "r.zip", {"release/cubegm/a": b"a", "release/install_first/sf3000/x": b"x"})
    with pytest.raises(tf.TreeFrogErreur) as erreur:
        tf.ecrire_payload(archive, str(tmp_path), "r36sx", lambda f, t: None, lambda: False)
    assert erreur.value.code == "archive"
    assert not (tmp_path / "cubegm").exists()


def test_chemin_qui_sort_de_la_carte_refuse(tmp_path):
    archive = _zip_release(
        tmp_path / "r.zip", {"release/cubegm/../../hors.txt": b"x", "release/install_first/r36sx/a": b"a"}
    )
    with pytest.raises(tf.TreeFrogErreur) as erreur:
        tf.ecrire_payload(archive, str(tmp_path / "carte"), "r36sx", lambda f, t: None, lambda: False)
    assert erreur.value.code == "archive"


def test_place_insuffisante_rien_n_est_ecrit(tmp_path, monkeypatch):
    carte = tmp_path / "carte"
    carte.mkdir()
    monkeypatch.setattr(tf.shutil, "disk_usage", lambda chemin: type("U", (), {"free": 3})())
    with pytest.raises(tf.TreeFrogErreur) as erreur:
        tf.ecrire_payload(_zip_release(tmp_path / "r.zip"), str(carte), "r36sx", lambda f, t: None, lambda: False)
    assert erreur.value.code == "place"
    assert list(carte.iterdir()) == []


def test_update_zip_copie_tel_quel(tmp_path):
    carte = tmp_path / "carte"
    carte.mkdir()
    update = _zip_release(tmp_path / "update.zip")
    attendus = tf.copier_maj(update, str(carte), lambda: False)
    assert (carte / "update.zip").read_bytes() == update.read_bytes()
    assert sorted(p.name for p in carte.iterdir()) == ["update.zip"]  # jamais extrait
    assert tf.verifier(str(carte), attendus) == []


def test_sauvegarde_restauree_sans_son_dossier_d_enveloppe(tmp_path):
    carte = tmp_path / "carte"
    carte.mkdir()
    attendus = tf.restaurer_sauvegarde(_sauvegarde_7z(tmp_path / "s.7z", tmp_path), str(carte), lambda f, t: None, lambda: False)
    assert sorted(p.name for p in carte.iterdir()) == ["GBA", "cubegm", "roms", "rootfs"]
    assert (carte / "cubegm" / "rkgame").read_bytes() == b"menu"
    assert (carte / "GBA" / "filelist.csv").read_bytes() == b""  # fichier vide recréé
    assert tf.verifier(str(carte), attendus) == []
    assert "system volume information/indexervolumeguid" not in attendus


# --- jeux du menu d'origine -------------------------------------------------------


def test_jeux_deplaces_vers_roms_sans_rien_supprimer(tmp_path):
    carte = tmp_path
    for chemin, contenu in {
        "GBA/filelist.csv": b"",
        "GBA/zelda.gba": b"z",
        "GBA/Imgs/zelda.png": b"p",
        "GBA/mario.gba": b"nouveau",
        "MD/dummy.md": b"1",
        "MD/filelist.csv": b"dummy.md,TreeFrogUI,MD\n",
        "MD/sonic.md": b"s",
        "ATARI/pong.a26": b"a",
        "roms/GBA/mario.gba": b"deja la",
    }.items():
        (carte / chemin).parent.mkdir(parents=True, exist_ok=True)
        (carte / chemin).write_bytes(contenu)

    plan = tf.plan_jeux(str(carte))
    assert [(d.source, d.destination, d.fichiers) for d in plan] == [
        ("GBA", "roms/GBA", ("Imgs/zelda.png", "mario.gba", "zelda.gba")),
        ("MD", "roms/MD", ("sonic.md",)),
    ]
    deplaces, laisses = tf.deplacer_jeux(str(carte), plan)
    assert (deplaces, laisses) == (3, ["GBA/mario.gba"])
    assert (carte / "roms/GBA/zelda.gba").read_bytes() == b"z"
    assert (carte / "roms/GBA/Imgs/zelda.png").is_file()
    assert (carte / "roms/GBA/mario.gba").read_bytes() == b"deja la"
    assert (carte / "GBA/mario.gba").read_bytes() == b"nouveau"  # laissé en place
    # Le faux jeu qui lance TreeFrogUI et les index du menu d'origine restent.
    assert sorted(p.name for p in (carte / "MD").iterdir()) == ["dummy.md", "filelist.csv"]
    assert (carte / "GBA/filelist.csv").is_file() and (carte / "ATARI/pong.a26").is_file()


# --- enchaînement complet -----------------------------------------------------------


class _Faux:
    """Services factices : téléchargements servis depuis des fichiers
    préparés, formatage et éjection enregistrés."""

    def __init__(self, tmp_path: Path, carte: Path, racine_initiale):
        self.tmp_path, self.carte = tmp_path, carte
        self.appels = []
        self.formatee = False
        self.erreur_telechargement = None
        self.formatage = (True, "")
        self.fichiers = {
            "TreeFrogUI_v2.0.0_f.zip": _zip_release(tmp_path / "src.zip"),
            "update.zip": _zip_release(tmp_path / "src_update.zip", {"release/x": b"maj"}),
            MODELE.sauvegarde.nom: _sauvegarde_7z(tmp_path / "src.7z", tmp_path),
        }
        self.racine_initiale = racine_initiale

    def lister(self):
        racine = str(self.carte) if self.formatee else self.racine_initiale
        return [tf.Carte("/dev/fake-disk-test-7", "Carte factice", 32 * 1024**3, racine, 10**9)]

    def formater(self, chemin):
        self.appels.append(("formater", chemin))
        self.formatee = self.formatage[0]
        return self.formatage

    def ejecter(self, chemin):
        self.appels.append(("ejecter", chemin))
        return True, ""

    def telecharger(self, url, destination, sha256, progression, annule):
        self.appels.append(("telecharger", destination.name, sha256))
        if self.erreur_telechargement:
            raise TelechargementErreur(self.erreur_telechargement, destination.name)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(self.fichiers[destination.name].read_bytes())
        return destination

    def services(self):
        return tf.Services(
            lister_cartes=self.lister,
            formater=self.formater,
            ejecter=self.ejecter,
            dossier_cache=self.tmp_path / "cache",
            opener=_opener(_release_json()),
            telecharger=self.telecharger,
            attendre=lambda secondes: None,
        )


def _plan(carte_racine, action, **options):
    return tf.Plan(MODELE, tf.Carte("/dev/fake-disk-test-7", "Carte factice", 32 * 1024**3, carte_racine, 10**9), action, **options)


def test_repartir_de_zero_formate_restaure_installe_verifie_ejecte(tmp_path):
    carte = tmp_path / "carte"
    carte.mkdir()
    faux = _Faux(tmp_path, carte, racine_initiale=None)
    journal = []
    resultat = tf.executer(_plan(None, "restaurer"), faux.services(), lambda e, f, t: None, journal.append)

    assert [a[0] for a in faux.appels] == ["telecharger", "telecharger", "formater", "ejecter"]
    assert faux.appels[0] == ("telecharger", MODELE.sauvegarde.nom, MODELE.sauvegarde.sha256)
    assert (carte / "cubegm" / "rkgame").read_bytes() == b"menu"  # sauvegarde
    assert (carte / "cubegm" / "setting.xml").read_bytes() == b"r36sx"  # puis TreeFrogUI
    assert tf.etat_carte(str(carte), MODELE) == "treefrog"
    assert resultat.version == "v2.0.0_f" and resultat.ejectee and resultat.fichiers_verifies > 5
    assert any("FAT32" in ligne for ligne in journal)


def test_rien_n_est_ecrit_si_un_telechargement_ne_correspond_pas(tmp_path):
    carte = tmp_path / "carte"
    carte.mkdir()
    faux = _Faux(tmp_path, carte, racine_initiale=None)
    faux.erreur_telechargement = "empreinte"
    with pytest.raises(tf.TreeFrogErreur) as erreur:
        tf.executer(_plan(None, "restaurer"), faux.services(), lambda e, f, t: None, lambda l: None)
    assert erreur.value.code == "empreinte"
    assert ("formater", "/dev/fake-disk-test-7") not in faux.appels
    assert list(carte.iterdir()) == []


def test_formatage_refuse_la_carte_n_est_pas_touchee(tmp_path):
    carte = tmp_path / "carte"
    carte.mkdir()
    faux = _Faux(tmp_path, carte, racine_initiale=None)
    faux.formatage = (False, "ELEVATION_REFUSED")
    with pytest.raises(tf.TreeFrogErreur) as erreur:
        tf.executer(_plan(None, "restaurer"), faux.services(), lambda e, f, t: None, lambda l: None)
    assert (erreur.value.code, erreur.value.detail) == ("format", "ELEVATION_REFUSED")
    assert list(carte.iterdir()) == []


def test_mise_a_jour_copie_update_zip_sans_formater(tmp_path):
    carte = _carte_sauvegarde(tmp_path / "carte")
    (carte / "frogui").mkdir()
    faux = _Faux(tmp_path, carte, racine_initiale=str(carte))
    tf.executer(_plan(str(carte), "maj"), faux.services(), lambda e, f, t: None, lambda l: None)
    assert (carte / "update.zip").read_bytes() == faux.fichiers["update.zip"].read_bytes()
    assert [a[0] for a in faux.appels] == ["telecharger", "ejecter"]
    assert faux.appels[0][1:] == ("update.zip", "b" * 64)


def test_installation_complete_avec_jeux_et_log_txt(tmp_path):
    carte = _carte_sauvegarde(tmp_path / "carte")
    (carte / "SFC").mkdir()
    (carte / "SFC" / "mario.sfc").write_bytes(b"m")
    faux = _Faux(tmp_path, carte, racine_initiale=str(carte))
    resultat = tf.executer(
        _plan(str(carte), "complete", deplacer_jeux=True, creer_log=True), faux.services(), lambda e, f, t: None, lambda l: None
    )
    assert (carte / "roms" / "SFC" / "mario.sfc").is_file()
    assert (carte / "log.txt").read_bytes() == b""
    assert resultat.jeux_deplaces == 1
    assert "formater" not in [a[0] for a in faux.appels]


# --- fiche et écran -----------------------------------------------------------------


def _fiche(modele="r36sx-v2.7"):
    return {
        "id": "r36sx-v27",
        "identite": {"nom": "R36SX v2.7", "fabricant": "?", "alias": []},
        "options": {
            "frontend": [
                {
                    "nom": "TreeFrogUI",
                    "description": "d",
                    "source_url": "https://github.com/tzubertowski/TreeFrogUI",
                    "installation": {"source": "treefrogui", "modele": modele},
                }
            ]
        },
        "statut": "verifie",
    }


def test_option_de_fiche_lue_seulement_pour_un_modele_actif():
    option = fiche_depuis_json(_fiche()).options.frontend[0]
    assert option.treefrog_modele == "r36sx-v2.7" and option.telechargement is None
    assert fiche_depuis_json(_fiche("gb350")).options.frontend[0].treefrog_modele is None


def test_confirmation_exige_la_case_et_le_mot_tape(qapp):
    dialogue = ConfirmDialog()
    dialogue.set_card("Carte factice", 32 * 1024**3, typed_word="EFFACER")
    dialogue._checkbox.setChecked(True)
    assert not dialogue._go_button.isEnabled()
    dialogue._typed.setText("effacer ")
    assert dialogue._go_button.isEnabled()
    dialogue.set_card("Carte factice", 32 * 1024**3)  # autres flux : la case suffit
    assert not dialogue._typed.isVisibleTo(dialogue)


def test_ecran_carte_d_usine_ne_propose_que_repartir_de_zero_avec_confirmation(qapp, tmp_path):
    carte = tf.Carte("/dev/fake-disk-test-7", "Carte factice", 32 * 1024**3, "E:\\", 5 * 1024**3)
    ecran = ts.TreeFrogScreen()
    ecran.set_services(lambda: [carte], lambda c: (True, ""), lambda c: (True, ""))
    ecran._modele = MODELE
    ecran._cartes_listees([carte])
    assert ecran._liste.item(0).text() == tr("treefrog_card_line", racine="E:\\", nom="Carte factice", taille=_format_size(32 * 1024**3), libre=_format_size(5 * 1024**3))
    ecran._carte = carte
    ecran._afficher_options(("usine", []))
    boutons = ecran.findChildren(QRadioButton)
    assert [b.property("action") for b in boutons] == ["restaurer"]
    assert not any(c.text() == tr("treefrog_move_games") and c.isVisibleTo(ecran) for c in ecran.findChildren(QCheckBox))
    ecran._installer()
    assert ecran._runner is None or not isinstance(ecran._runner, ts.TreeFrogRunner)  # rien lancé avant la confirmation
    assert ecran._confirmation.isVisible()
    ecran._confirmation.close()


def test_ecran_fin_rappelle_le_diagnostic_et_les_etapes_suivantes(qapp):
    ecran = ts.TreeFrogScreen()
    ecran._plan = _plan("E:\\", "complete", creer_log=True)
    ecran._termine(tf.Resultat("v2.0.0_f", "E:\\", 12, ejectee=True))
    textes = [label.text() for label in ecran.findChildren(QLabel)]
    assert tr("treefrog_done_log", dossier="r36sx") in textes
    assert tr("treefrog_done_next") in textes
    assert "=== zhijack boot [r36sx]" in tr("treefrog_done_log", dossier="r36sx")
