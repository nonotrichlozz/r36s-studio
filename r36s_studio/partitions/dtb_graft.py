# Copyright (c) 2026 Arétro
# Licence : PolyForm Strict 1.0.0, voir LICENSE

"""Greffe des réglages d'écran d'un .dtb dans un autre (carte KNULLI R36S).

Cas réel (R36S noire d'origine, 2026-10-20) : KNULLI démarrait (musique)
mais l'écran restait noir ; remplacer tout `boot/rk3326-rg351mp-linux.dtb`
par le .dtb noyau d'usine (méthode de l'issue #64 de knulli-linux) empêchait
complètement le démarrage (plus de musique). Ce qui a marché : garder le
.dtb de KNULLI et n'y remplacer **que** les propriétés du nœud de l'écran
(`panel@…` sous le contrôleur DSI : `panel-init-sequence`, délais,
`display-timings/*`), par celles du .dtb d'usine. Les `phandle` ne sont
jamais copiés (ils désignent des nœuds du .dtb de KNULLI, `native-mode`
pointe dessus).

Seules les propriétés présentes **des deux côtés**, au même chemin relatif
au nœud de l'écran, sont remplacées : aucun nœud ni propriété n'est ajouté
ni supprimé, le reste du .dtb est recopié octet pour octet.

Format : Flattened Device Tree (spécification devicetree.org, v17), lu et
réécrit ici sans dépendance (pas de `dtc` sur les machines des
utilisateurs)."""

from __future__ import annotations

import struct
from typing import Dict, List, Optional, Tuple

FDT_MAGIC = 0xD00DFEED
FDT_BEGIN_NODE = 1
FDT_END_NODE = 2
FDT_PROP = 3
FDT_NOP = 4
FDT_END = 9
HEADER_SIZE = 40

# Propriété qui distingue le nœud d'un écran DSI des autres `panel@…`.
PANEL_MARKER = "panel-init-sequence"
# `native-mode` désigne un nœud par son phandle : celui du .dtb de KNULLI.
NEVER_COPIED = ("phandle", "linux,phandle", "native-mode")


class InvalidDtb(ValueError):
    """Le fichier n'est pas un .dtb lisible."""


def _align4(n: int) -> int:
    return (n + 3) & ~3


def _header(data: bytes) -> Tuple[int, ...]:
    if len(data) < HEADER_SIZE:
        raise InvalidDtb("fichier trop court")
    fields = struct.unpack(">10I", data[:HEADER_SIZE])
    magic, total, off_struct, off_strings, off_rsv, _ver, _lcv, _boot, size_strings, size_struct = fields
    if magic != FDT_MAGIC:
        raise InvalidDtb("signature absente")
    if total > len(data) or off_struct + size_struct > len(data) or off_strings + size_strings > len(data):
        raise InvalidDtb("tailles incohérentes")
    if not off_rsv <= off_struct <= off_strings:
        raise InvalidDtb("ordre des blocs inattendu")
    return fields


def _string(data: bytes, off_strings: int, size_strings: int, offset: int) -> str:
    start = off_strings + offset
    end = data.find(b"\0", start, off_strings + size_strings)
    if offset >= size_strings or end < 0:
        raise InvalidDtb("nom de propriété hors limites")
    return data[start:end].decode("ascii", errors="replace")


def _walk(data: bytes):
    """Parcourt le bloc de structure : (jeton, chemin, nom, valeur, début, fin)."""
    _magic, _total, off_struct, off_strings, _rsv, _v, _l, _b, size_strings, size_struct = _header(data)
    end_struct = off_struct + size_struct
    i = off_struct
    stack: List[str] = []
    while i + 4 <= end_struct:
        start = i
        token = struct.unpack(">I", data[i : i + 4])[0]
        i += 4
        if token == FDT_BEGIN_NODE:
            name_end = data.find(b"\0", i, end_struct)
            if name_end < 0:
                raise InvalidDtb("nom de nœud non terminé")
            stack.append(data[i:name_end].decode("ascii", errors="replace"))
            i = _align4(name_end + 1)
            yield token, "/".join(stack), None, None, start, i
        elif token == FDT_END_NODE:
            if not stack:
                raise InvalidDtb("fin de nœud sans début")
            stack.pop()
            yield token, "/".join(stack), None, None, start, i
        elif token == FDT_PROP:
            if i + 8 > end_struct:
                raise InvalidDtb("propriété tronquée")
            length, name_off = struct.unpack(">II", data[i : i + 8])
            value = data[i + 8 : i + 8 + length]
            if len(value) != length:
                raise InvalidDtb("valeur tronquée")
            i = _align4(i + 8 + length)
            name = _string(data, off_strings, size_strings, name_off)
            yield token, "/".join(stack), name, value, start, i
        elif token == FDT_NOP:
            yield token, "/".join(stack), None, None, start, i
        elif token == FDT_END:
            yield token, "/".join(stack), None, None, start, i
            return
        else:
            raise InvalidDtb(f"jeton inconnu {token}")
    raise InvalidDtb("fin de structure absente")


def properties(data: bytes) -> Dict[Tuple[str, str], bytes]:
    """{(chemin du nœud, nom): valeur} -- chemin sans le nœud racine vide."""
    return {(path, name): value for token, path, name, value, _s, _e in _walk(data) if token == FDT_PROP}


def root_compatible(data: bytes) -> Optional[str]:
    """Premier `compatible` du nœud racine (identifiant de carte mère),
    `None` si le fichier n'est pas un .dtb lisible ou n'en a pas -- ex.
    fichier abîmé lu sur une carte d'origine défaillante."""
    try:
        value = properties(data).get(("", "compatible"))
    except InvalidDtb:
        return None
    if not value:
        return None
    return value.split(b"\0", 1)[0].decode("ascii", errors="replace") or None


def panel_node(props: Dict[Tuple[str, str], bytes]) -> Optional[str]:
    """Chemin du nœud de l'écran (`…/panel@…` portant `panel-init-sequence`),
    `None` s'il n'y en a pas exactement un."""
    found = sorted({path for path, name in props if name == PANEL_MARKER and path.rsplit("/", 1)[-1].startswith("panel")})
    return found[0] if len(found) == 1 else None


def has_panel(data: bytes) -> bool:
    try:
        return panel_node(properties(data)) is not None
    except InvalidDtb:
        return False


def _panel_settings(props: Dict[Tuple[str, str], bytes], node: str) -> Dict[Tuple[str, str], bytes]:
    """Propriétés du nœud de l'écran et de ses sous-nœuds, chemin relatif."""
    result = {}
    for (path, name), value in props.items():
        if name in NEVER_COPIED:
            continue
        if path == node or path.startswith(node + "/"):
            result[(path[len(node) :], name)] = value
    return result


def graft_panel(base: bytes, donor: bytes) -> Optional[bytes]:
    """`base` (le .dtb de KNULLI) avec les réglages d'écran de `donor` (le
    .dtb d'usine). `None` si l'un des deux n'a pas de nœud d'écran
    reconnaissable ou n'est pas un .dtb lisible -- jamais de greffe à moitié."""
    try:
        base_props = properties(base)
        donor_props = properties(donor)
    except InvalidDtb:
        return None
    base_node, donor_node = panel_node(base_props), panel_node(donor_props)
    if base_node is None or donor_node is None:
        return None
    wanted = _panel_settings(donor_props, donor_node)

    fields = _header(base)
    magic, _total, off_struct, off_strings, off_rsv, version, last_comp, boot_cpu, size_strings, size_struct = fields
    out = bytearray()
    for token, path, name, value, start, end in _walk(base):
        if token != FDT_PROP:
            out += base[start:end]
            continue
        relative = None
        if path == base_node or path.startswith(base_node + "/"):
            relative = (path[len(base_node) :], name)
        if relative is not None and name not in NEVER_COPIED and relative in wanted:
            value = wanted[relative]
            name_off = struct.unpack(">I", base[start + 8 : start + 12])[0]
            out += struct.pack(">III", FDT_PROP, len(value), name_off) + value + b"\0" * (_align4(len(value)) - len(value))
        else:
            out += base[start:end]

    new_off_struct = off_struct
    new_off_strings = new_off_struct + len(out)
    strings = base[off_strings : off_strings + size_strings]
    total = new_off_strings + len(strings)
    header = struct.pack(
        ">10I", magic, total, new_off_struct, new_off_strings, off_rsv, version, last_comp, boot_cpu, len(strings), len(out)
    )
    return header + base[HEADER_SIZE:off_struct] + bytes(out) + strings


# --- Fichier d'écran ZyperOS (overlay `rocknix,generic-dsi`, 2026-12-19) ---
#
# ZyperOS (noyau ROCKNIX) ne lit pas l'écran dans un .dtb : son `boot.scr`
# pose `overlays/mipi-panel.dtbo` (quand `r36s-boot.txt` ne nomme aucun
# `zy_panel`) sur son propre .dtb. Cet overlay décrit la dalle en lignes de
# texte (`panel_description`, pilote generic-dsi de ROCKNIX) : G (globaux),
# M (un mode), I (une commande d'initialisation). Format relevé sur les
# `overlays/panel-*.dtbo` de l'image ZyperOS 1.1.2 et dans la doc de leur
# script `r36s-panel.py` (GPL : rien n'en est recopié, seulement le format).
# Délais G et drapeau 0x400 (horloge DSI non continue) : ceux de tous leurs
# overlays R36S, les délais du .dtb d'usine étant comptés autrement par le
# pilote du constructeur.
_ZY_DELAYS = "20,150,20,120,20"
_ZY_FORMATS = {0: "rgb888", 1: "rgb666", 2: "rgb666_packed", 3: "rgb565"}
_DSI_CLOCK_NON_CONTINUOUS = 0x400


def _u32(props: Dict[Tuple[str, str], bytes], node: str, name: str, default: int) -> int:
    value = props.get((node, name))
    return struct.unpack(">I", value[:4])[0] if value and len(value) >= 4 else default


def panel_description(stock: bytes) -> Optional[List[str]]:
    """Lignes `panel_description` de l'écran décrit par un .dtb d'usine,
    `None` si le fichier n'a pas d'écran lisible (séquence tronquée, aucun
    mode)."""
    try:
        props = properties(stock)
    except InvalidDtb:
        return None
    node = panel_node(props)
    if node is None:
        return None
    seq = props[(node, PANEL_MARKER)]
    init, i = [], 0
    while i + 3 <= len(seq):  # chaque commande : type, attente (ms), longueur, octets
        delay, n = seq[i + 1], seq[i + 2]
        data = seq[i + 3 : i + 3 + n]
        if len(data) < n or n == 0:
            return None
        init.append(f"I seq={data.hex()}" + (f" wait={delay:x}" if delay else ""))
        i += 3 + n
    if i != len(seq) or not init:
        return None

    timings = node + "/display-timings"
    modes = sorted({path for path, _name in props if path.startswith(timings + "/")})
    best = None
    for mode in modes:
        get = lambda name: _u32(props, mode, name, 0)  # noqa: E731
        h = (get("hactive"), get("hfront-porch"), get("hsync-len"), get("hback-porch"))
        v = (get("vactive"), get("vfront-porch"), get("vsync-len"), get("vback-porch"))
        clock = get("clock-frequency")
        if not (clock and h[0] and v[0]):
            continue
        # Le mode le plus proche de 60 Hz (certains .dtb d'usine ont un mode
        # natif à 68-78 Hz et un autre à 60 Hz, celui que veulent les jeux).
        gap = abs(clock / (sum(h) * sum(v)) - 60)
        if best is None or gap < best[0]:
            best = (gap, clock // 1000, h, v)
    if best is None:
        return None
    _gap, khz, h, v = best
    fmt = _ZY_FORMATS.get(_u32(props, node, "dsi,format", 0), "rgb888")
    flags = _u32(props, node, "dsi,flags", 3) | _DSI_CLOCK_NON_CONTINUOUS
    return [
        f"G size={_u32(props, node, 'width-mm', 52)},{_u32(props, node, 'height-mm', 70)} delays={_ZY_DELAYS} "
        f"format={fmt} lanes={_u32(props, node, 'dsi,lanes', 4)} flags=0x{flags:x}",
        f"M clock={khz} horizontal={','.join(map(str, h))} vertical={','.join(map(str, v))} default=1",
    ] + init


def _fdt(tree: List[Tuple[str, List[Tuple[str, bytes]], list]]) -> bytes:
    """.dtb minimal (v17, table de réservation vide) : `tree` = liste de
    (nom du nœud, [(propriété, valeur)], enfants), racine comprise."""
    struct_block, strings = bytearray(), bytearray()
    offsets: Dict[str, int] = {}

    def node(name, props, children):
        nonlocal struct_block
        raw = name.encode() + b"\0"
        struct_block += struct.pack(">I", FDT_BEGIN_NODE) + raw + b"\0" * (_align4(len(raw)) - len(raw))
        for prop, value in props:
            if prop not in offsets:
                offsets[prop] = len(strings)
                strings.extend(prop.encode() + b"\0")
            struct_block += struct.pack(">III", FDT_PROP, len(value), offsets[prop])
            struct_block += value + b"\0" * (_align4(len(value)) - len(value))
        for child in children:
            node(*child)
        struct_block += struct.pack(">I", FDT_END_NODE)

    for root in tree:
        node(*root)
    struct_block += struct.pack(">I", FDT_END)
    off_rsv = HEADER_SIZE
    off_struct = off_rsv + 16
    off_strings = off_struct + len(struct_block)
    total = off_strings + len(strings)
    header = struct.pack(">10I", FDT_MAGIC, total, off_struct, off_strings, off_rsv, 17, 16, 0, len(strings), len(struct_block))
    return header + b"\0" * 16 + bytes(struct_block) + bytes(strings)


def zyperos_panel_overlay(stock: bytes) -> Optional[bytes]:
    """`overlays/mipi-panel.dtbo` pour ZyperOS à partir du .dtb d'usine de la
    console, `None` si son écran n'est pas lisible. Même structure que les
    `panel-*.dtbo` de ZyperOS (cible `internal_display` par `__fixups__`)."""
    lines = panel_description(stock)
    if lines is None:
        return None
    description = b"".join(line.encode("ascii") + b"\0" for line in lines)
    overlay = [("__overlay__", [("compatible", b"rocknix,generic-dsi\0"), ("panel_description", description)], [])]
    return _fdt(
        [
            (
                "",
                [],
                [
                    ("fragment@0", [("target", b"\xff\xff\xff\xff")], overlay),
                    ("__fixups__", [("internal_display", b"/fragment@0:target:0\0")], []),
                ],
            )
        ]
    )


__all__ = [
    "InvalidDtb",
    "graft_panel",
    "has_panel",
    "panel_description",
    "panel_node",
    "properties",
    "root_compatible",
    "zyperos_panel_overlay",
]
