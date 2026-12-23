package io.github.nonotrichlozz.r36sstudio.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

class DownloadsTest {

    private val nes = "NES\u001A".toByteArray(Charsets.ISO_8859_1) + ByteArray(600)

    private fun zip(vararg files: Pair<String, ByteArray>): ByteArray {
        val bytes = ByteArrayOutputStream()
        ZipOutputStream(bytes).use { out ->
            for ((name, data) in files) {
                out.putNextEntry(ZipEntry(name))
                out.write(data)
                out.closeEntry()
            }
        }
        return bytes.toByteArray()
    }

    @Test
    fun onlyRecognisedGamesGetAFolder() {
        assertEquals("nes", Downloads.folderFor("Mario.NES", nes))
        assertEquals("snes", Downloads.folderFor("a.sfc", ByteArray(10)))
        assertNull(Downloads.folderFor("faux.nes", ByteArray(600)))
        assertNull(Downloads.folderFor("facture.pdf", nes))
    }

    @Test
    fun zipWithOneGameIsExtracted() {
        val data = zip("dossier/mario.nes" to nes, "lisezmoi.txt" to ByteArray(3))
        val game = Downloads.zippedGame { data.inputStream() }!!
        assertEquals("mario.nes", game.name)
        assertEquals(nes.size.toLong(), game.sizeBytes)
        val out = ByteArrayOutputStream()
        Downloads.extract({ data.inputStream() }, game.entryName, out)
        assertEquals(nes.size, out.size())
    }

    @Test
    fun zipWithSeveralFilesIsIgnored() {
        val data = zip("a.bin" to ByteArray(4), "b.bin" to ByteArray(4))
        assertNull(Downloads.zippedGame { data.inputStream() })
    }
}
