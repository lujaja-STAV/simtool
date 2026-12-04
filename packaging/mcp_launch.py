"""Entry point of simtool-mcp.exe: the Claude bridge on stdin/stdout (REQ-AST-002).

A separate console executable: the Claude applications talk to it through its standard input and output, which a
windowed executable (simtool.exe) does not have on Windows. The Claude applications start it without a window.
"""
from simtool.mcp import main

if __name__ == "__main__":
    main()
