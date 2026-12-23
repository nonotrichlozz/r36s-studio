// Copyright (c) 2026 Arnaud
// Licence : PolyForm Strict 1.0.0, voir LICENSE

package io.github.nonotrichlozz.r36sstudio.core

import java.io.InputStream
import java.io.OutputStream
import java.util.zip.ZipInputStream

/**
 * « Trier mes téléchargements » : reconnaître un jeu et trouver son dossier.
 * Mêmes règles que `r36s_studio/tri/identify.py` (tables `tri/data/`, dossiers
 * dArkOS) : un fichier non reconnu avec certitude n'est jamais copié.
 */
object Downloads {

    const val HEADER_BYTES = 0x200
    private val COMPANIONS = setOf("txt", "nfo", "diz")

    private val FOLDERS = mapOf(
        "nes" to "nes", "sfc" to "snes", "smc" to "snes", "gb" to "gb", "gbc" to "gbc", "gba" to "gba",
        "n64" to "n64", "z64" to "n64", "v64" to "n64", "md" to "megadrive", "gen" to "megadrive",
        "smd" to "megadrive", "sms" to "mastersystem", "gg" to "gamegear", "32x" to "sega32x",
        "pce" to "pcengine", "ngp" to "ngp", "ngc" to "ngpc", "ws" to "wonderswan",
        "wsc" to "wonderswancolor", "a26" to "atari2600", "a78" to "atari7800", "lnx" to "atarilynx",
        "vb" to "virtualboy", "col" to "coleco",
    )

    private val KNOWN_FOLDERS = FOLDERS.values.toSet()

    fun extensionOf(name: String): String = name.substringAfterLast('.', "").lowercase()

    /** Dossier de la console, ou `null` si le fichier n'est pas un jeu reconnu. */
    fun folderFor(name: String, header: ByteArray): String? {
        val extension = extensionOf(name)
        val folder = FOLDERS[extension] ?: return null
        fun at(offset: Int, text: String) =
            header.size >= offset + text.length && String(header, offset, text.length, Charsets.ISO_8859_1) == text
        fun byte(i: Int) = if (i < header.size) header[i].toInt() and 0xFF else -1
        val sega = header.size >= 0x110 && String(header, 0x100, 16, Charsets.ISO_8859_1).contains("SEGA")
        val ok = when (extension) {
            "nes" -> at(0, "NES\u001A")
            "gb", "gbc" -> byte(0x104) == 0xCE && byte(0x105) == 0xED && byte(0x106) == 0x66 && byte(0x107) == 0x66
            "gba" -> byte(4) == 0x24 && byte(5) == 0xFF && byte(6) == 0xAE && byte(7) == 0x51 && byte(0xB2) == 0x96
            "n64", "z64", "v64" -> header.take(4).joinToString("") { "%02x".format(it) } in
                setOf("80371240", "37804012", "40123780")
            "md", "gen", "32x" -> sega
            "smd" -> (byte(8) == 0xAA && byte(9) == 0xBB) || sega
            "ngp", "ngc" -> at(0, "COPYRIGHT BY SNK CORPORATION") || at(0, " LICENSED BY SNK CORPORATION")
            "a78" -> at(1, "ATARI7800")
            "lnx" -> at(0, "LYNX")
            "col" -> (byte(0) == 0xAA && byte(1) == 0x55) || (byte(0) == 0x55 && byte(1) == 0xAA)
            else -> true
        }
        return if (ok) folder else null
    }

    /** L'unique jeu d'un `.zip` (nom sans chemin, taille) ; `null` s'il y en a zéro ou plusieurs. */
    class ZippedGame(val entryName: String, val name: String, val sizeBytes: Long, val header: ByteArray)

    fun zippedGame(open: () -> InputStream): ZippedGame? {
        var found: ZippedGame? = null
        ZipInputStream(open()).use { zip ->
            val buffer = ByteArray(65536)
            while (true) {
                val entry = zip.nextEntry ?: break
                if (entry.isDirectory || extensionOf(entry.name) in COMPANIONS) continue
                if (found != null) return null
                val header = ByteArray(HEADER_BYTES)
                var filled = 0
                var size = 0L
                while (true) {
                    val read = zip.read(buffer)
                    if (read < 0) break
                    if (filled < HEADER_BYTES) {
                        val n = minOf(read, HEADER_BYTES - filled)
                        buffer.copyInto(header, filled, 0, n)
                        filled += n
                    }
                    size += read
                }
                found = ZippedGame(entry.name, entry.name.substringAfterLast('/'), size, header.copyOf(filled))
            }
        }
        return found
    }

    /** Écrit l'entrée demandée dans `out` (le CRC est vérifié à la lecture). */
    fun extract(open: () -> InputStream, entryName: String, out: OutputStream): Boolean {
        ZipInputStream(open()).use { zip ->
            while (true) {
                val entry = zip.nextEntry ?: return false
                if (entry.name == entryName) {
                    zip.copyTo(out)
                    return true
                }
            }
        }
    }

    /** Dossiers de consoles d'un espace de jeux : à la racine, ou dans `Roms` (ZyperOS). */
    class GameRoot(val path: List<String>, private val folders: List<FsEntry>) {
        /** Nom réel du dossier de la console, `null` s'il n'existe pas (jamais créé). */
        fun folder(wanted: String): String? = folders.firstOrNull { it.name.equals(wanted, ignoreCase = true) }?.name
    }

    fun findGameRoot(root: List<FsEntry>, list: (FsEntry) -> List<FsEntry>): GameRoot? {
        fun consoles(entries: List<FsEntry>) =
            entries.filter { it.isDirectory && it.name.lowercase() in KNOWN_FOLDERS }
        val top = consoles(root)
        if (top.size >= 3) return GameRoot(emptyList(), top)
        val roms = root.firstOrNull { it.isDirectory && it.name.equals("roms", ignoreCase = true) } ?: return null
        val inside = consoles(list(roms))
        return if (inside.size >= 3) GameRoot(listOf(roms.name), inside) else null
    }
}
