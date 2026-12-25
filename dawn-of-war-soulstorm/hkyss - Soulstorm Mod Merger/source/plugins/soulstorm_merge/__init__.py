import os
import sys

import mobase
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QMessageBox

from . import merge

PATCH = "merged-patch"
NAMES = os.path.join(os.path.dirname(os.path.abspath(merge.__file__)), "names.txt")


def log(message):
    print("[Soulstorm] " + message, file=sys.stderr)


class SoulstormModMerger(mobase.IPluginFileMapper):
    def name(self):
        return "Soulstorm Mod Merger"

    def author(self):
        return "hkyss"

    def description(self):
        return "Merge changes to shared Soulstorm RGD files and AI scripts before launch."

    def version(self):
        return mobase.VersionInfo(1, 2, 0)

    def settings(self):
        return []

    def init(self, organizer):
        self._organizer = organizer
        organizer.onAboutToRun(self._before_run)
        return True

    def _game(self):
        game = self._organizer.managedGame()
        if game and game.gameShortName() == "soulstorm" and self._organizer.isPluginEnabled(self.name()):
            return game
        return None

    def _patch_dir(self) -> str:
        return os.path.join(self._organizer.profilePath(), PATCH)

    def _inputs(self):
        mods = self._organizer.modList()
        found = []
        for name in mods.allModsByProfilePriority():
            if not mods.state(name) & mobase.ModState.ACTIVE:
                continue
            mod = mods.getMod(name)
            if mod is None or mod.isSeparator() or mod.isForeign():
                continue
            found.append((name, mod.absolutePath()))
        return found

    def _before_run(self, path: str) -> bool:
        game = self._game()
        if not game or os.path.basename(path).lower() != "soulstorm.exe":
            return True
        out = self._patch_dir()
        log("merging mods into " + out)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            result = merge.build(
                game.gameDirectory().absolutePath(),
                self._inputs(),
                out,
                merge.Names(NAMES),
            )
        except Exception as exc:
            log("merge failed: %r" % exc)
            merge.clear(out)
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(
                None,
                "Dawn of War Soulstorm",
                "Mods could not be merged, so they load the usual way, "
                "where the mod placed lower in the list wins a whole file.\n\n" + str(exc),
            )
            return True
        QApplication.restoreOverrideCursor()
        if result is None:
            log("mods unchanged since the last merge")
        else:
            log(
                "merged %d files and %d AI scripts, %d fields changed by more than one mod, "
                "%d mods left out of a script, %d failed"
                % (
                    len(result["merged"]),
                    len(result["scripts"]),
                    len(result["conflicts"]),
                    len(result["left_out"]),
                    len(result["failed"]),
                )
            )
        return True

    def mappings(self) -> list[mobase.Mapping]:
        game = self._game()
        if not game:
            return []
        data = os.path.join(self._patch_dir(), merge.DATA)
        if not os.path.isdir(data):
            return []
        target = os.path.normpath(game.dataDirectory().absolutePath())
        log("mapping " + data + " over " + target)
        return [mobase.Mapping(os.path.normpath(data), target, True, False)]


def createPlugin():
    return SoulstormModMerger()
