// Copyright (c) 2026 Arnaud
// Licence : PolyForm Strict 1.0.0, voir LICENSE

package io.github.nonotrichlozz.r36sstudio

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class FirmwaresTest {
    @Test
    fun muosTargetsOnlyTheFullCardImage() {
        // Noms relevés dans `docs/release-notes.md` du portage (v1.3.4).
        val names = listOf(
            "MustardOS-R36S-port-v1.3.4.img.xz",
            "MustardOS-R36S-port-v1.3.4.img.xz.sha256",
            "MustardOS-R36S-port-v1.3.4.p2.img.gz",
            "MustardOS-R36S-port-v1.3.4.p2.img.sha256",
            "MustardOS-R36S-port-v1.3.4-source-1.zip",
        )
        assertEquals(names.take(1), names.filter { Firmwares.MUOS_PATTERN.matches(it) })
        assertTrue(Firmwares.MUOS_PATTERN.matches("MustardOS-R36S-port-v1.3.2.1.img.xz"))
    }

    @Test
    fun muosHasADownloadButNoUncheckedFallback() {
        val muos = Firmwares.ALL.single { it.id == "muos" }
        assertNotNull(muos.download)
        val download = muos.download!!
        assertEquals("laurorual/MustardOS-R36S-port", download.repo)
        assertNull(download.fallbackSha256)
        assertEquals(FirmwareStatus.EXPERIMENTAL, muos.status)
    }

    @Test
    fun everyOtherFallbackStillHasAChecksum() {
        for (firmware in Firmwares.ALL) {
            val download = firmware.download ?: continue
            if (download.fallbackUrl != null) assertTrue(firmware.id, !download.fallbackSha256.isNullOrBlank())
        }
    }
}
