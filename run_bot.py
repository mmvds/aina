#!/usr/bin/env python3
"""
Script to run the Telegram bot
"""
import asyncio
import logging
from dotenv import load_dotenv
from server.bot.bot import HRBot

# Load environment variables
load_dotenv()

# Disable httpx logging globally to prevent token/API key leakage
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

if __name__ == "__main__":
    import nest_asyncio
    nest_asyncio.apply()  # Allow nested event loops

    bot = HRBot()
    asyncio.run(bot.run())
