"""Open the ANDRCOOKS add-on once, as soon as the home screen is ready."""
import xbmc
import xbmcaddon
import xbmcgui

ADDON = xbmcaddon.Addon()
TARGET = "ActivateWindow(Videos,plugin://plugin.video.andrcooks/,return)"


def ready():
    # The home screen is showing and no box (like a first-start note) is open over it.
    return (xbmc.getCondVisibility("Window.IsActive(home)")
            and not xbmc.getCondVisibility("System.HasActiveModalDialog"))


def main():
    if not ADDON.getSettingBool("open_on_start"):
        return
    monitor = xbmc.Monitor()
    xbmc.log("[service.andrcooks.autostart] waiting for the home screen", xbmc.LOGINFO)
    # On the very first start the skin shows a help note first; ANDRCOOKS
    # opens once it is closed. Give up after ten minutes.
    for n in range(1200):
        if monitor.waitForAbort(0.5):
            return
        if n % 60 == 0:
            xbmc.log("[service.andrcooks.autostart] window %s, dialog %s, home %s, modal %s, busy %s" % (
                xbmcgui.getCurrentWindowId(), xbmcgui.getCurrentWindowDialogId(),
                xbmc.getCondVisibility("Window.IsActive(home)"),
                xbmc.getCondVisibility("System.HasActiveModalDialog"),
                xbmc.getCondVisibility("Window.IsActive(busydialog) | Window.IsActive(busydialognocancel)")), xbmc.LOGINFO)
        if ready():
            # Give the home screen a moment to finish loading.
            if monitor.waitForAbort(1.0):
                return
            if ready():
                xbmc.log("[service.andrcooks.autostart] opening ANDRCOOKS", xbmc.LOGINFO)
                xbmc.executebuiltin(TARGET)
                return
    xbmc.log("[service.andrcooks.autostart] home screen not ready, ANDRCOOKS not opened", xbmc.LOGINFO)


main()
