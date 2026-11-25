VERSION = "0.1.0"


def _running_as_msix() -> bool:
    """True inside an MSIX (Microsoft Store) package: Windows gives packaged
    processes a package identity. Updates then come from the Store only."""
    import sys
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        length = ctypes.c_uint32(0)
        # ERROR_INSUFFICIENT_BUFFER (122) = has a package; APPMODEL_ERROR_NO_PACKAGE (15700) = not packaged
        rc = ctypes.windll.kernel32.GetCurrentPackageFullName(ctypes.byref(length), None)
        return rc == 122
    except Exception:
        return False


# The Store (MSIX) build never downloads updates itself.
STORE_BUILD = _running_as_msix()
