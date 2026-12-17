NMS Savecraft -- portable kit for Windows
=========================================

A No Man's Sky save editor built around moving things between saves. Every save is kept in
the NMS Save Vault vault before Savecraft changes it, and almost every change can be undone.
https://github.com/GoodGuysFree/nms-savecraft

  ######################################################################
  #   COPY YOUR SAVE FOLDER BEFORE YOU RUN THIS PROGRAM.               #
  ######################################################################

  Steam and GOG keep the saves in:
      %APPDATA%\HelloGames\NMS
  Xbox (Game Pass on PC) keeps them in:
      %LOCALAPPDATA%\Packages\HelloGames.NoMansSky_bs190hzg1sesy\SystemAppData\wgs
  Paste the path into File Explorer's address bar, then copy the folder somewhere else.

To start: run NMSSavecraft.exe in this folder. Nothing is installed: delete the folder to
remove it. HOW-TO-USE.md says how to use it.

Or run install.bat: it copies this folder to %LOCALAPPDATA%\Programs\NMSSavecraft and offers a
Desktop shortcut and a Start Menu entry. uninstall.bat (also in that folder) removes them again.
Your saves, your vault and Savecraft's settings are never in the program folder: neither one
touches them.

Close No Man's Sky before changing a save (and the Xbox app, for an Xbox save).

The game data it carries (item names, icons, pictures and tables from No Man's Sky) belongs to
Hello Games and is not covered by Savecraft's GPL-3.0 license (LICENSE.txt).
