"""Open the ANDRCOOKS add-on once, as soon as the home screen is ready."""
import xbmc
import xbmcaddon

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
    for _ in range(240):  # up to two minutes
        if monitor.waitForAbort(0.5):
            return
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
