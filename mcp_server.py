"""wat_mcp entry point (PyInstaller: wat_mcp.exe next to the program). Same as python -m src.mcp."""

from src.mcp.server import main

if __name__ == "__main__":
    main()
