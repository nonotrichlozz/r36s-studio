// Copyright (c) 2026 Aretro
// Licence : PolyForm Strict 1.0.0, voir LICENSE

package io.github.nonotrichlozz.r36sstudio

import io.github.nonotrichlozz.r36sstudio.core.FsEntry

/**
 * R36S ROM STORE (appli communautaire de JammesPark, GPL-3.0, BETA) : boutique
 * qui s'ouvre dans « Ports » sur la console et installe jeux, BIOS et thèmes en
 * Wi-Fi. R36S Studio ne fait que déposer son installateur officiel
 * (`INSTALAR_R36S_ROM_STORE.sh`) dans le dossier `ports` de l'espace de jeux ;
 * c'est la console qui télécharge et installe le reste au premier lancement.
 *
 * Fichier épinglé sur l'étiquette de la version, avec sa SHA-256 : jamais de
 * téléchargement sans empreinte (même règle que les firmwares). Pour suivre une
 * nouvelle version : changer VERSION, l'adresse et l'empreinte ensemble.
 * Tuto : `docs/tutos/r36s-rom-store.md` (branche main).
 */
object RomStore {
    const val VERSION = "0.7.3-beta"
    const val FILE_NAME = "INSTALAR_R36S_ROM_STORE.sh"
    const val PROJECT_URL = "https://github.com/JammesPark/R36S-ROM-STORE"

    val ASSET = ResolvedAsset(
        name = FILE_NAME,
        url = "https://raw.githubusercontent.com/JammesPark/R36S-ROM-STORE/store-v$VERSION/$FILE_NAME",
        sha256 = "55ee2b80753676436bae4069326136368815893fc45163586fb3739c7aac4652",
        sizeBytes = 52008,
    )

    /** Emplacement du dossier des ports dans l'espace de jeux : son chemin depuis la racine, et son entrée. */
    class PortsLocation(val path: List<String>, val entry: FsEntry)

    /**
     * Dossier des ports de l'espace de jeux, quelle que soit sa casse :
     * `ports` à la racine (ArkOS, dArkOS, Arch R…), sinon `Roms/Ports`
     * (ZyperOS : la racine de sa carte contient Roms, Bios, Saves et ZyperOS,
     * relevé sur une vraie carte le 2026-12-19). `list` lit un sous-dossier.
     */
    fun findPortsFolder(root: List<FsEntry>, list: (FsEntry) -> List<FsEntry>): PortsLocation? {
        root.firstOrNull { it.isDirectory && it.name.equals("ports", ignoreCase = true) }
            ?.let { return PortsLocation(listOf(it.name), it) }
        val roms = root.firstOrNull { it.isDirectory && it.name.equals("roms", ignoreCase = true) } ?: return null
        val ports = list(roms).firstOrNull { it.isDirectory && it.name.equals("ports", ignoreCase = true) } ?: return null
        return PortsLocation(listOf(roms.name, ports.name), ports)
    }
}
