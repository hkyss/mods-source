from ..basic_game import BasicGame


class SoulstormGame(BasicGame):
    Name = "Dawn of War Soulstorm Support Plugin"
    Author = "hkyss"
    Version = "0.1.0"

    GameName = "Dawn of War Soulstorm"
    GameShortName = "soulstorm"
    GameSteamId = 9450
    GameBinary = "Soulstorm.exe"
    GameDataPath = ""
    GameDocumentsDirectory = "%GAME_PATH%"
    GameSavesDirectory = "%GAME_PATH%/Profiles"
    GameSaveExtension = "sga"
