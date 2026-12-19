// Copyright (c) 2026 Aretro
// Licence : PolyForm Strict 1.0.0, voir LICENSE

package io.github.nonotrichlozz.r36sstudio

import io.github.nonotrichlozz.r36sstudio.core.FsEntry
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test

class RomStoreTest {
    private fun dir(name: String) = FsEntry(name, true, 0, null, false, 0, false, 0)
    private fun file(name: String) = FsEntry(name, false, 0, null, false, 0, false, 0)

    @Test
    fun portsAtTheRootKeepsItsOwnCase() {
        val found = RomStore.findPortsFolder(listOf(dir("Bios"), dir("PORTS"), dir("roms"))) { error("pas de sous-dossier à lire") }
        assertEquals(listOf("PORTS"), found?.path)
    }

    @Test
    fun zyperosKeepsItsPortsFolderInsideRoms() {
        // Racine relevée sur une vraie carte ZyperOS (2026-12-19) : Roms/Ports.
        val root = listOf(dir("Bios"), dir("Roms"), dir("Saves"), dir("ZyperOS"))
        val found = RomStore.findPortsFolder(root) { parent ->
            assertEquals("Roms", parent.name)
            listOf(dir("NES"), dir("Ports"), file("notes.txt"))
        }
        assertNotNull(found)
        assertEquals(listOf("Roms", "Ports"), found?.path)
    }

    @Test
    fun rootPortsWinsOverRomsPorts() {
        val found = RomStore.findPortsFolder(listOf(dir("roms"), dir("ports"))) { listOf(dir("Ports")) }
        assertEquals(listOf("ports"), found?.path)
    }

    @Test
    fun nothingFoundWithoutAPortsFolder() {
        assertNull(RomStore.findPortsFolder(listOf(dir("Roms"), dir("Bios"))) { listOf(dir("NES")) })
        assertNull(RomStore.findPortsFolder(listOf(file("ports"))) { emptyList() })
        assertNull(RomStore.findPortsFolder(emptyList()) { emptyList() })
    }
}
