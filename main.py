import sys


def _set_taskbar_identity():
    """Gives the app its own taskbar icon/grouping on Windows instead of the Python one."""
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LyraIntelligence.HardwareScannerPro")
    except Exception:
        pass


def main():
    _set_taskbar_identity()
    from ui_app import HardwareScannerProApp
    app = HardwareScannerProApp()
    app.mainloop()


if __name__ == "__main__":
    sys.exit(main())
