"""Only sources that work and may be read automatically. Meta forbids automated collection without written
permission and TikTok refuses a plain browser, so ads from them are added by hand in the app."""
from . import google

ADAPTERS = {"google": google.collect}
