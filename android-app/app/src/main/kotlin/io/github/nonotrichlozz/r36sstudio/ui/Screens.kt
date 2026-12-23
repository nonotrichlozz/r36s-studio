// Copyright (c) 2026 Arnaud
// Licence : PolyForm Strict 1.0.0, voir LICENSE

package io.github.nonotrichlozz.r36sstudio.ui

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.text.input.KeyboardType
import io.github.nonotrichlozz.r36sstudio.WebShortcut
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import io.github.nonotrichlozz.r36sstudio.CardState
import io.github.nonotrichlozz.r36sstudio.DialogState
import io.github.nonotrichlozz.r36sstudio.Firmwares
import io.github.nonotrichlozz.r36sstudio.LogKind
import io.github.nonotrichlozz.r36sstudio.LogLine
import io.github.nonotrichlozz.r36sstudio.MainViewModel
import io.github.nonotrichlozz.r36sstudio.OpState
import io.github.nonotrichlozz.r36sstudio.Strings

internal val PanelShape = RoundedCornerShape(10.dp)
internal val CapsuleShape = RoundedCornerShape(50)

private val AppColors = darkColorScheme(
    primary = Palette.Cyan,
    onPrimary = Palette.BgDark,
    background = Palette.BgDark,
    onBackground = Palette.TextPrimary,
    surface = Palette.Surface,
    onSurface = Palette.TextPrimary,
    error = Palette.DangerFg,
)

@Composable
fun MainScreen(viewModel: MainViewModel, keepScreenOn: (Boolean) -> Unit) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    val busy = state.op != null
    val cardReady = state.card is CardState.Ready

    LaunchedEffect(busy) { keepScreenOn(busy) }

    val pickImage = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) viewModel.onImagePicked(uri)
    }
    val createBackup = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/gzip")) { uri ->
        if (uri != null) viewModel.startBackup(uri)
    }

    val pickRoms = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        if (uris.isNotEmpty()) viewModel.onRomsPicked(uris)
    }

    val pickDownloads = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        if (uris.isNotEmpty()) viewModel.onDownloadsPicked(uris)
    }

    val uriHandler = LocalUriHandler.current

    MaterialTheme(colorScheme = AppColors) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .background(Palette.BgDark)
                .windowInsetsPadding(WindowInsets.safeDrawing)
                .padding(horizontal = 16.dp, vertical = 12.dp),
        ) {
            Column(
                modifier = Modifier
                    .weight(1f)
                    .verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Text(Strings.APP_TITLE, color = Palette.TextPrimary, fontSize = 24.sp, fontWeight = FontWeight.Bold)
                Text(Strings.APP_SUBTITLE, color = Palette.TextSecondary, fontSize = 13.sp)
                // Appui long (discret, rien ne l'annonce chez un client) : réglage des pages web personnelles.
                Text(
                    Strings.VERSION_LINE,
                    color = Palette.NotRelevantFg,
                    fontSize = 11.sp,
                    modifier = Modifier.pointerInput(Unit) { detectTapGestures(onLongPress = { viewModel.openWebEditor() }) },
                )

                CardBanner(
                    card = state.card,
                    busy = busy,
                    onRefresh = { viewModel.refreshCards(force = true) },
                    onAllow = viewModel::requestPermission,
                )

                Tile(
                    title = Strings.TILE_INSTALL,
                    description = Strings.TILE_INSTALL_DESC,
                    ready = cardReady,
                    enabled = !busy,
                    onClick = { if (viewModel.canStartCardAction()) viewModel.openFirmwarePicker() },
                )

                Text(
                    Strings.SECTION_CARD,
                    color = Palette.TextSecondary,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Bold,
                    modifier = Modifier.padding(top = 6.dp),
                )
                Tile(
                    title = Strings.TILE_BROWSE,
                    description = Strings.TILE_BROWSE_DESC,
                    ready = cardReady,
                    enabled = !busy,
                    onClick = viewModel::openBrowser,
                )
                Tile(
                    title = Strings.TILE_DOWNLOADS,
                    description = Strings.TILE_DOWNLOADS_DESC,
                    ready = cardReady,
                    enabled = !busy,
                    onClick = { if (viewModel.canStartCardAction()) pickDownloads.launch(arrayOf("*/*")) },
                )
                Tile(
                    title = Strings.TILE_ROM_STORE,
                    description = Strings.TILE_ROM_STORE_DESC,
                    ready = cardReady,
                    enabled = !busy,
                    onClick = viewModel::askRomStore,
                )

                if (state.webShortcuts.isNotEmpty()) {
                    Text(
                        Strings.SECTION_WEB,
                        color = Palette.TextSecondary,
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Bold,
                        modifier = Modifier.padding(top = 6.dp),
                    )
                    for (shortcut in state.webShortcuts) {
                        WebTile(shortcut) {
                            try {
                                uriHandler.openUri(shortcut.url)
                            } catch (e: Exception) {
                                viewModel.webOpenFailed()
                            }
                        }
                    }
                }

                Text(
                    Strings.SECTION_SAFETY,
                    color = Palette.TextSecondary,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Bold,
                    modifier = Modifier.padding(top = 6.dp),
                )
                Tile(
                    title = Strings.TILE_BACKUP,
                    description = Strings.TILE_BACKUP_DESC,
                    ready = cardReady,
                    enabled = !busy,
                    onClick = { if (viewModel.canStartCardAction()) createBackup.launch(viewModel.suggestedBackupName()) },
                )
                Tile(
                    title = Strings.TILE_RESTORE,
                    description = Strings.TILE_RESTORE_DESC,
                    ready = cardReady,
                    enabled = !busy,
                    onClick = { if (viewModel.canStartCardAction()) pickImage.launch(arrayOf("*/*")) },
                )
                Tile(
                    title = Strings.TILE_ERASE,
                    description = Strings.TILE_ERASE_DESC,
                    ready = cardReady,
                    enabled = !busy,
                    onClick = viewModel::askErase,
                )
            }

            Spacer(Modifier.height(10.dp))
            LogPanel(op = state.op, log = state.log, onCancel = viewModel::cancel)
        }

        if (state.webEditorOpen) {
            WebEditorDialog(
                shortcuts = state.webShortcuts,
                error = state.webEditorError,
                onAdd = viewModel::addWebShortcut,
                onRemove = viewModel::removeWebShortcut,
                onClose = viewModel::closeWebEditor,
            )
        }

        state.browser?.let { browser ->
            BrowserDialog(
                state = browser,
                onOpenSpace = viewModel::browseOpenSpace,
                onOpenFolder = viewModel::browseOpenFolder,
                onCopyHere = { pickRoms.launch(arrayOf("*/*")) },
                onDelete = viewModel::askDelete,
                onBack = viewModel::browseBack,
            )
        }

        when (val dialog = state.dialog) {
            DialogState.None -> Unit
            DialogState.FirmwarePicker -> FirmwarePickerDialog(
                onDismiss = viewModel::dismissDialog,
                onDownload = viewModel::downloadFirmware,
                onPickFile = {
                    viewModel.dismissDialog()
                    pickImage.launch(arrayOf("*/*"))
                },
            )
            is DialogState.ConfirmFlash -> ConfirmDestructiveDialog(
                key = dialog,
                cardDisplay = dialog.cardDisplay,
                cardBytes = dialog.cardBytes,
                note = Strings.confirmSource(dialog.source.label),
                goLabel = Strings.CONFIRM_GO,
                onCancel = viewModel::dismissDialog,
                onConfirm = { viewModel.confirmFlash(dialog) },
            )
            is DialogState.ConfirmErase -> ConfirmDestructiveDialog(
                key = dialog,
                cardDisplay = dialog.cardDisplay,
                cardBytes = dialog.cardBytes,
                note = Strings.CONFIRM_ERASE_NOTE,
                goLabel = Strings.CONFIRM_GO_ERASE,
                onCancel = viewModel::dismissDialog,
                onConfirm = { viewModel.confirmErase(dialog) },
            )
            is DialogState.ConfirmCopy -> ConfirmCopyDialog(
                dialog = dialog,
                onCancel = viewModel::dismissDialog,
                onConfirm = { replace -> viewModel.confirmCopy(dialog, replace) },
            )
            is DialogState.ConfirmDelete -> ConfirmDeleteDialog(
                dialog = dialog,
                onCancel = viewModel::dismissDialog,
                onConfirm = { viewModel.confirmDelete(dialog) },
            )
            DialogState.ConfirmRomStore -> ConfirmRomStoreDialog(
                onCancel = viewModel::dismissDialog,
                onConfirm = viewModel::confirmRomStore,
            )
            is DialogState.ConfirmDownloads -> ConfirmDownloadsDialog(
                dialog = dialog,
                onCancel = viewModel::dismissDialog,
                onConfirm = { viewModel.confirmDownloads(dialog) },
            )
            is DialogState.Message -> MessageDialog(text = dialog.text, onDismiss = viewModel::dismissDialog)
        }
    }
}

// ----------------------------------------------------------------------
// Bandeau « carte détectée »
// ----------------------------------------------------------------------

@Composable
private fun CardBanner(card: CardState, busy: Boolean, onRefresh: () -> Unit, onAllow: () -> Unit) {
    val title: String
    val hint: String
    val detail = when (card) {
        is CardState.Problem -> card.detail
        is CardState.Ready -> card.detail
        else -> ""
    }
    when (card) {
        CardState.None -> {
            title = Strings.CARD_NONE
            hint = Strings.CARD_NONE_HINT
        }
        CardState.Several -> {
            title = Strings.CARD_SEVERAL
            hint = Strings.CARD_SEVERAL_HINT
        }
        is CardState.NeedsPermission -> {
            title = Strings.CARD_NEEDS_PERMISSION
            hint = Strings.CARD_NEEDS_PERMISSION_HINT
        }
        is CardState.Probing -> {
            title = Strings.CARD_PROBING
            hint = ""
        }
        is CardState.Ready -> {
            title = card.display + " — " + Strings.formatSize(card.sizeBytes)
            hint = if (card.writeProtected) Strings.CARD_LOCKED_HINT else Strings.CARD_READY_HINT
        }
        is CardState.Problem -> {
            title = Strings.CARD_PROBLEM
            hint = card.message
        }
    }
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(PanelShape)
            .background(Palette.Surface)
            .border(1.dp, Palette.Cyan, PanelShape)
            .padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(modifier = Modifier.weight(1f)) {
                Text(title, color = Palette.TextPrimary, fontSize = 16.sp, fontWeight = FontWeight.Bold)
                if (hint.isNotEmpty()) {
                    val hintColor = when (card) {
                        is CardState.Ready -> if (card.writeProtected) Palette.WarningFg else Palette.AvailableFg
                        is CardState.Problem, CardState.Several -> Palette.WarningFg
                        else -> Palette.TextSecondary
                    }
                    Text(hint, color = hintColor, fontSize = 13.sp)
                }
                if (detail.isNotEmpty()) {
                    Text(Strings.logDetail(detail), color = Palette.TextSecondary, fontSize = 11.sp, fontFamily = FontFamily.Monospace)
                }
            }
            Spacer(Modifier.width(8.dp))
            if (card is CardState.NeedsPermission) {
                PrimaryButton(Strings.CARD_ALLOW, enabled = !busy, onClick = onAllow)
            } else {
                SecondaryButton(Strings.REFRESH, enabled = !busy, onClick = onRefresh)
            }
        }
    }
}

// ----------------------------------------------------------------------
// Tuiles
// ----------------------------------------------------------------------

@Composable
private fun Tile(title: String, description: String, ready: Boolean, enabled: Boolean, onClick: () -> Unit) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .alpha(if (enabled) 1f else 0.45f)
            .clip(PanelShape)
            .background(Palette.Surface)
            .border(1.dp, Palette.Border, PanelShape)
            .clickable(enabled = enabled, onClick = onClick)
            .padding(14.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(title, color = Palette.TextPrimary, fontSize = 16.sp, fontWeight = FontWeight.Bold)
            Text(description, color = Palette.TextSecondary, fontSize = 13.sp)
        }
        Spacer(Modifier.width(10.dp))
        Badge(
            text = if (ready) Strings.BADGE_READY else Strings.BADGE_NO_CARD,
            background = if (ready) Palette.AvailableBg else Palette.NotRelevantBg,
            foreground = if (ready) Palette.AvailableFg else Palette.TextSecondary,
        )
    }
}

@Composable
internal fun Badge(text: String, background: Color, foreground: Color) {
    Box(
        modifier = Modifier
            .clip(CapsuleShape)
            .background(background)
            .padding(horizontal = 10.dp, vertical = 4.dp),
    ) {
        Text(text, color = foreground, fontSize = 11.sp, fontWeight = FontWeight.Bold)
    }
}

// ----------------------------------------------------------------------
// Journal de bord permanent
// ----------------------------------------------------------------------

@Composable
private fun LogPanel(op: OpState?, log: List<LogLine>, onCancel: () -> Unit) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .height(270.dp)
            .clip(PanelShape)
            .background(Palette.LogBg)
            .border(1.dp, Palette.Cyan, PanelShape)
            .padding(12.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    if (op != null) Strings.LOG_TITLE_ACTIVE else Strings.LOG_TITLE_IDLE,
                    color = Palette.Cyan,
                    fontSize = 11.sp,
                    fontWeight = FontWeight.Bold,
                )
                if (op != null) {
                    Text(op.title + " — " + op.phase, color = Palette.TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.Bold)
                }
            }
            if (op != null) {
                SecondaryButton(Strings.CANCEL, enabled = !op.cancelling, onClick = onCancel)
            }
        }

        if (op != null) {
            val fraction = if (op.total > 0) (op.done.toFloat() / op.total.toFloat()).coerceIn(0f, 1f) else 0f
            LinearProgressIndicator(
                progress = { fraction },
                modifier = Modifier
                    .fillMaxWidth()
                    .height(8.dp)
                    .clip(CapsuleShape),
                color = Palette.Cyan,
                trackColor = Palette.Border,
            )
            val details = StringBuilder()
            if (op.total > 0) details.append((fraction * 100).toInt()).append(" %")
            if (op.speed > 0) details.append("  ·  ").append(Strings.formatSpeed(op.speed))
            val elapsedMs = System.currentTimeMillis() - op.phaseStartMs
            if (op.total > 0 && op.done > 0 && op.done < op.total && elapsedMs > 3000) {
                val remaining = (elapsedMs.toDouble() * (op.total - op.done) / op.done / 1000).toLong()
                details.append("  ·  ").append(Strings.formatRemaining(remaining))
            }
            Text(details.toString(), color = Palette.TextSecondary, fontSize = 12.sp)
            Text(Strings.KEEP_OPEN, color = Palette.WarningFg, fontSize = 12.sp)
        }

        val listState = rememberLazyListState()
        LaunchedEffect(log.size) {
            if (log.isNotEmpty()) listState.scrollToItem(log.size - 1)
        }
        if (log.isEmpty()) {
            Text(Strings.LOG_EMPTY, color = Palette.TextSecondary, fontSize = 12.sp)
        } else {
            LazyColumn(state = listState, modifier = Modifier.fillMaxWidth().weight(1f)) {
                items(log) { line ->
                    val color = when (line.kind) {
                        LogKind.INFO -> Palette.LogText
                        LogKind.SUCCESS -> Palette.AvailableFg
                        LogKind.ERROR -> Palette.DangerFg
                        LogKind.DETAIL -> Palette.TextSecondary
                    }
                    Text(
                        line.time + " - " + line.text,
                        color = color,
                        fontSize = 12.sp,
                        fontFamily = FontFamily.Monospace,
                        fontWeight = if (line.kind == LogKind.ERROR || line.kind == LogKind.SUCCESS) FontWeight.Bold else FontWeight.Normal,
                    )
                }
            }
        }
    }
}

// ----------------------------------------------------------------------
// Fenêtres
// ----------------------------------------------------------------------

@Composable
private fun DialogPanel(
    onDismiss: () -> Unit,
    background: Color = Palette.Surface,
    borderColor: Color = Palette.Cyan,
    content: @Composable () -> Unit,
) {
    Dialog(onDismissRequest = onDismiss) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .clip(PanelShape)
                .background(background)
                .border(1.dp, borderColor, PanelShape)
                .padding(16.dp)
                .verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            content()
        }
    }
}

/** Fond rouge, case obligatoire jamais pré-cochée : dernier rempart avant l'écriture. */
@Composable
private fun ConfirmDestructiveDialog(
    key: DialogState,
    cardDisplay: String,
    cardBytes: Long,
    note: String,
    goLabel: String,
    onCancel: () -> Unit,
    onConfirm: () -> Unit,
) {
    var understood by remember(key) { mutableStateOf(false) }
    DialogPanel(onDismiss = onCancel, background = Palette.DangerBg, borderColor = Palette.DangerBorder) {
        Text(Strings.CONFIRM_TITLE, color = Palette.DangerFg, fontSize = 20.sp, fontWeight = FontWeight.Bold)
        Text(
            Strings.confirmErase(cardDisplay, cardBytes),
            color = Palette.TextPrimary,
            fontSize = 15.sp,
            fontWeight = FontWeight.Bold,
        )
        Text(note, color = Palette.TextSecondary, fontSize = 13.sp)
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .clickable { understood = !understood },
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Checkbox(
                checked = understood,
                onCheckedChange = { understood = it },
                colors = CheckboxDefaults.colors(
                    checkedColor = Palette.DangerFg,
                    uncheckedColor = Palette.DangerFg,
                    checkmarkColor = Palette.DangerBg,
                ),
            )
            Text(Strings.CONFIRM_CHECKBOX, color = Palette.TextPrimary, fontSize = 13.sp)
        }
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp, Alignment.End)) {
            SecondaryButton(Strings.CANCEL, enabled = true, onClick = onCancel)
            Button(
                onClick = onConfirm,
                enabled = understood,
                colors = ButtonDefaults.buttonColors(
                    containerColor = Palette.DangerFg,
                    contentColor = Palette.DangerBg,
                    disabledContainerColor = Palette.DangerBorder,
                    disabledContentColor = Palette.TextSecondary,
                ),
            ) {
                Text(goLabel, fontWeight = FontWeight.Bold)
            }
        }
    }
}

/** Un raccourci web : ouvre la page dans le navigateur du téléphone. */
@Composable
private fun WebTile(shortcut: WebShortcut, onClick: () -> Unit) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(PanelShape)
            .background(Palette.Surface)
            .border(1.dp, Palette.Border, PanelShape)
            .clickable(onClick = onClick)
            .padding(14.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(shortcut.name, color = Palette.TextPrimary, fontSize = 16.sp, fontWeight = FontWeight.Bold)
            Text(shortcut.url.removePrefix("https://"), color = Palette.TextSecondary, fontSize = 12.sp, maxLines = 1)
        }
        Text("↗", color = Palette.Cyan, fontSize = 20.sp)
    }
}

/** Réglage des raccourcis web (ouvert par appui long sur la ligne « Version »). */
@Composable
private fun WebEditorDialog(
    shortcuts: List<WebShortcut>,
    error: String?,
    onAdd: (String, String) -> Boolean,
    onRemove: (Int) -> Unit,
    onClose: () -> Unit,
) {
    var name by remember { mutableStateOf("") }
    var url by remember { mutableStateOf("") }
    DialogPanel(onDismiss = onClose) {
        Text(Strings.WEB_EDIT_TITLE, color = Palette.TextPrimary, fontSize = 20.sp, fontWeight = FontWeight.Bold)
        Text(Strings.WEB_EDIT_NOTE, color = Palette.TextSecondary, fontSize = 12.sp)
        shortcuts.forEachIndexed { index, shortcut ->
            Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(shortcut.name, color = Palette.TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.Bold)
                    Text(shortcut.url, color = Palette.TextSecondary, fontSize = 11.sp, maxLines = 1)
                }
                SecondaryButton(Strings.WEB_REMOVE, enabled = true, onClick = { onRemove(index) })
            }
        }
        OutlinedTextField(value = name, onValueChange = { name = it }, label = { Text(Strings.WEB_NAME) }, singleLine = true, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(
            value = url,
            onValueChange = { url = it },
            label = { Text(Strings.WEB_URL) },
            singleLine = true,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
            modifier = Modifier.fillMaxWidth(),
        )
        if (error != null) Text(error, color = Palette.DangerFg, fontSize = 13.sp)
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp, Alignment.End)) {
            SecondaryButton(Strings.WEB_CLOSE, enabled = true, onClick = onClose)
            PrimaryButton(Strings.WEB_ADD, enabled = url.isNotBlank(), onClick = {
                if (onAdd(name, url)) {
                    name = ""
                    url = ""
                }
            })
        }
    }
}

/** Copier des fichiers sur la carte : explicite, mais sans la fenêtre rouge (rien n'est effacé). */
@Composable
private fun ConfirmCopyDialog(dialog: DialogState.ConfirmCopy, onCancel: () -> Unit, onConfirm: (Boolean) -> Unit) {
    var replace by remember(dialog) { mutableStateOf(false) }
    DialogPanel(onDismiss = onCancel) {
        Text(Strings.CONFIRM_COPY_TITLE, color = Palette.TextPrimary, fontSize = 20.sp, fontWeight = FontWeight.Bold)
        for (item in dialog.items) {
            Text("${item.name} (${Strings.formatFileSize(item.sizeBytes)})", color = Palette.TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.Bold)
            if (item.alreadyOnCard) Text(Strings.CONFIRM_COPY_EXISTS, color = Palette.WarningFg, fontSize = 12.sp, fontWeight = FontWeight.Bold)
        }
        if (dialog.items.any { it.alreadyOnCard }) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .clickable { replace = !replace },
                verticalAlignment = Alignment.CenterVertically,
            ) {
                // Jamais pré-cochée : remplacer efface l'ancien fichier.
                Checkbox(
                    checked = replace,
                    onCheckedChange = { replace = it },
                    colors = CheckboxDefaults.colors(checkedColor = Palette.WarningFg, uncheckedColor = Palette.WarningFg),
                )
                Text(Strings.CONFIRM_COPY_REPLACE, color = Palette.TextPrimary, fontSize = 13.sp)
            }
        }
        Text(Strings.confirmCopyWhere(dialog.space, dialog.folder), color = Palette.Cyan, fontSize = 13.sp)
        Text(Strings.CONFIRM_COPY_NOTE, color = Palette.TextSecondary, fontSize = 13.sp)
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp, Alignment.End)) {
            SecondaryButton(Strings.CANCEL, enabled = true, onClick = onCancel)
            PrimaryButton(Strings.CONFIRM_COPY_GO, enabled = true, onClick = { onConfirm(replace) })
        }
    }
}

/** Supprimer un fichier : fenêtre rouge, comme toute action qui efface. */
@Composable
private fun ConfirmDeleteDialog(dialog: DialogState.ConfirmDelete, onCancel: () -> Unit, onConfirm: () -> Unit) {
    DialogPanel(onDismiss = onCancel, background = Palette.DangerBg, borderColor = Palette.DangerBorder) {
        Text(Strings.CONFIRM_DELETE_TITLE, color = Palette.DangerFg, fontSize = 20.sp, fontWeight = FontWeight.Bold)
        Text("${dialog.name} (${Strings.formatFileSize(dialog.sizeBytes)})", color = Palette.TextPrimary, fontSize = 15.sp, fontWeight = FontWeight.Bold)
        Text(Strings.confirmCopyWhere(dialog.space, dialog.folder), color = Palette.TextSecondary, fontSize = 13.sp)
        Text(Strings.CONFIRM_DELETE_NOTE, color = Palette.TextSecondary, fontSize = 13.sp)
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp, Alignment.End)) {
            SecondaryButton(Strings.CANCEL, enabled = true, onClick = onCancel)
            Button(
                onClick = onConfirm,
                colors = ButtonDefaults.buttonColors(containerColor = Palette.DangerFg, contentColor = Palette.DangerBg),
            ) {
                Text(Strings.CONFIRM_DELETE_GO, fontWeight = FontWeight.Bold)
            }
        }
    }
}

/** R36S ROM STORE : un fichier ajouté dans « ports », rien d'effacé, donc pas de fenêtre rouge. */
@Composable
private fun ConfirmRomStoreDialog(onCancel: () -> Unit, onConfirm: () -> Unit) {
    DialogPanel(onDismiss = onCancel) {
        Text(Strings.CONFIRM_ROM_STORE_TITLE, color = Palette.TextPrimary, fontSize = 20.sp, fontWeight = FontWeight.Bold)
        Text(Strings.CONFIRM_ROM_STORE_TEXT, color = Palette.TextPrimary, fontSize = 14.sp)
        Text(Strings.CONFIRM_ROM_STORE_NOTE, color = Palette.TextSecondary, fontSize = 13.sp)
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp, Alignment.End)) {
            SecondaryButton(Strings.CANCEL, enabled = true, onClick = onCancel)
            PrimaryButton(Strings.CONFIRM_ROM_STORE_GO, enabled = true, onClick = onConfirm)
        }
    }
}

@Composable
private fun ConfirmDownloadsDialog(dialog: DialogState.ConfirmDownloads, onCancel: () -> Unit, onConfirm: () -> Unit) {
    DialogPanel(onDismiss = onCancel) {
        Text(Strings.confirmDownloadsTitle(dialog.games.size), color = Palette.TextPrimary, fontSize = 20.sp, fontWeight = FontWeight.Bold)
        Column(modifier = Modifier.height(220.dp).verticalScroll(rememberScrollState())) {
            for (game in dialog.games) {
                Text("${game.name} → ${game.folder}", color = Palette.TextPrimary, fontSize = 13.sp)
            }
        }
        if (dialog.skipped.isNotEmpty()) {
            Text(Strings.confirmDownloadsSkipped(dialog.skipped.size), color = Palette.TextSecondary, fontSize = 13.sp)
        }
        Text(Strings.CONFIRM_DOWNLOADS_NOTE, color = Palette.TextSecondary, fontSize = 13.sp)
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp, Alignment.End)) {
            SecondaryButton(Strings.CANCEL, enabled = true, onClick = onCancel)
            PrimaryButton(Strings.CONFIRM_DOWNLOADS_GO, enabled = true, onClick = onConfirm)
        }
    }
}

@Composable
private fun MessageDialog(text: String, onDismiss: () -> Unit) {
    DialogPanel(onDismiss = onDismiss) {
        Text(text, color = Palette.TextPrimary, fontSize = 15.sp)
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
            PrimaryButton(Strings.OK, enabled = true, onClick = onDismiss)
        }
    }
}

// ----------------------------------------------------------------------
// Boutons
// ----------------------------------------------------------------------

@Composable
internal fun PrimaryButton(text: String, enabled: Boolean, onClick: () -> Unit) {
    Button(
        onClick = onClick,
        enabled = enabled,
        colors = ButtonDefaults.buttonColors(
            containerColor = Palette.Cyan,
            contentColor = Palette.BgDark,
            disabledContainerColor = Palette.Border,
            disabledContentColor = Palette.TextSecondary,
        ),
    ) {
        Text(text, fontWeight = FontWeight.Bold)
    }
}

@Composable
internal fun SecondaryButton(text: String, enabled: Boolean, onClick: () -> Unit) {
    OutlinedButton(
        onClick = onClick,
        enabled = enabled,
        border = BorderStroke(1.dp, if (enabled) Palette.Cyan else Palette.Border),
        colors = ButtonDefaults.outlinedButtonColors(
            contentColor = Palette.Cyan,
            disabledContentColor = Palette.TextSecondary,
        ),
    ) {
        Text(text)
    }
}
