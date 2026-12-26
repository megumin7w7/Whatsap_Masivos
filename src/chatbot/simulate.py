"""Punto de entrada: python -m chatbot.simulate [--chats 50] [--seed 7]. Ver chatbot.simulator."""

import sys

from chatbot.simulator import main

if __name__ == "__main__":
    sys.exit(main())
