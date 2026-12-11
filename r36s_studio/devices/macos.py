# Copyright (c) 2026 Arétro
# Licence : PolyForm Strict 1.0.0, voir LICENSE

"""Détection des périphériques sous macOS, via `diskutil`.

Un lecteur de carte SD intégré (MacBook) est classé "internal" par diskutil :
`diskutil list -plist external physical` ne le retourne donc jamais. On
interroge tous les disques physiques (`physical`, sans le filtre `external`),
puis on détermine l'amovibilité réelle via les champs dédiés de
`diskutil info` plutôt que via `Internal`. On exclut au passage les disk
images (montage d'un `.dmg`), qui ne sont pas de vrais disques.

**Bug corrigé (mode développement, `allow_disk_image`)** : le filtre
`physical` de `diskutil list` exclut les disk images *avant même* qu'elles
soient énumérées — une image montée via `hdiutil attach -imagekey
diskimage-class=CRawDiskImage` n'apparaît jamais dans
`diskutil list -plist physical`, quel que soit `_is_disk_image()` plus loin.
`allow_disk_image=True` levait bien l'exclusion en aval (`_is_disk_image`)
mais l'image n'atteignait jamais ce point : elle restait invisible, avec
l'avertissement de mode développement affiché pour rien. `_list_disk_ids`
doit donc aussi élargir l'énumération elle-même (retirer le filtre
`physical`) quand `allow_disk_image` est actif.

**Points de montage (2026-12-11)** : `diskutil info` d'un disque entier ne
donne pas ceux de ses partitions (vide pour une carte partitionnée). Ils
viennent de `diskutil list -plist` sans filtre, qui liste aussi les
conteneurs APFS avec leur « Physical Store » : le disque qui porte `/` est
le disque de démarrage, même externe. Structure relevée sur de vrais Mac
(CI GitHub, macOS 15 Intel et 26 Apple Silicon)."""

from __future__ import annotations

import plistlib
import re
import subprocess

from .base import Device, DeviceProvider


class MacDeviceProvider(DeviceProvider):
    def list_devices(self, allow_disk_image: bool = False) -> list[Device]:
        devices = []
        disk_ids = self._list_disk_ids(allow_disk_image=allow_disk_image)
        mounts = self._mountpoints_by_whole_disk()
        for disk_id in disk_ids:
            info = self._disk_info(disk_id)
            if info is None:
                continue
            if not allow_disk_image and self._is_disk_image(info):
                continue
            devices.append(self._to_device(disk_id, info, mounts.get(disk_id, [])))
        return devices

    @staticmethod
    def _mountpoints_by_whole_disk() -> dict[str, list[str]]:
        """Points de montage de chaque disque entier : ceux de ses
        partitions, et ceux des volumes APFS (instantané système `/`
        compris) des conteneurs dont il est le « Physical Store »."""
        result = subprocess.run(["diskutil", "list", "-plist"], capture_output=True, check=True)
        by_disk: dict[str, list[str]] = {}
        for entry in plistlib.loads(result.stdout).get("AllDisksAndPartitions", []):
            points = [entry.get("MountPoint")] + [p.get("MountPoint") for p in entry.get("Partitions", [])]
            for volume in entry.get("APFSVolumes", []):
                points.append(volume.get("MountPoint"))
                points += [s.get("SnapshotMountPoint") for s in volume.get("MountedSnapshots") or []]
            stores = [s.get("DeviceIdentifier") or "" for s in entry.get("APFSPhysicalStores", [])]
            for store in stores or [entry.get("DeviceIdentifier") or ""]:
                # disk0s2 -> disk0 (partition -> disque entier)
                by_disk.setdefault(re.sub(r"(s\d+)+$", "", store), []).extend(p for p in points if p)
        return {disk: list(dict.fromkeys(points)) for disk, points in by_disk.items()}

    @staticmethod
    def _list_disk_ids(allow_disk_image: bool = False) -> list[str]:
        # Le filtre "physical" exclut les disk images de l'énumération
        # elle-même (voir note de module) : sans ce paramètre, une image
        # virtuelle n'atteint jamais `_is_disk_image()` pour que
        # `allow_disk_image` puisse lever son exclusion.
        filter_args = [] if allow_disk_image else ["physical"]
        result = subprocess.run(
            ["diskutil", "list", "-plist", *filter_args],
            capture_output=True,
            check=True,
        )
        data = plistlib.loads(result.stdout)
        return list(data.get("WholeDisks", []))

    @staticmethod
    def _disk_info(disk_id: str) -> dict | None:
        try:
            result = subprocess.run(
                ["diskutil", "info", "-plist", disk_id],
                capture_output=True,
                check=True,
            )
        except subprocess.CalledProcessError:
            return None
        return plistlib.loads(result.stdout)

    @staticmethod
    def _is_disk_image(info: dict) -> bool:
        """Un fichier .dmg monté (ex. disk2) apparaît dans la liste des
        disques physiques mais n'est pas un vrai disque."""
        if info.get("VirtualOrPhysical") == "Virtual":
            return True
        return (info.get("BusProtocol") or "").strip().lower() == "disk image"

    @staticmethod
    def _resolve_removable(info: dict) -> bool:
        """`Internal` ne dit rien de l'amovibilité réelle (un lecteur de
        carte SD intégré est "internal" mais bien éjectable) : on préfère
        RemovableMediaOrExternalDevice, avec repli sur Removable puis
        Ejectable."""
        for key in ("RemovableMediaOrExternalDevice", "RemovableMedia", "Ejectable"):
            value = info.get(key)
            if value is not None:
                return bool(value)
        return False

    @classmethod
    def _to_device(cls, disk_id: str, info: dict, partition_mountpoints: list[str] = ()) -> Device:
        mountpoints = list(dict.fromkeys([p for p in [info.get("MountPoint"), *partition_mountpoints] if p]))
        removable = cls._resolve_removable(info)
        # Un disque interne non amovible héberge potentiellement le système ;
        # un lecteur de carte SD intégré est "Internal" mais éjectable, donc
        # ne doit pas être traité comme un disque système. `/` monté depuis
        # ce disque : disque de démarrage, même externe.
        is_system = "/" in mountpoints or (bool(info.get("Internal")) and not removable)

        return Device(
            path=f"/dev/{disk_id}",
            display=info.get("MediaName") or disk_id,
            size_bytes=int(info.get("TotalSize") or 0),
            removable=removable,
            bus=(info.get("BusProtocol") or "").upper(),
            is_system=is_system,
            mountpoints=mountpoints,
        )
