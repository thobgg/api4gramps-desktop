"""Übersetzung der Texte (englisch im Code, weitere Sprachen über locale/<sprache>/LC_MESSAGES/addon.mo)."""
try:
    from gramps.gen.const import GRAMPS_LOCALE as glocale
    _ = glocale.get_addon_translator(__file__).gettext
except Exception:  # ohne Gramps (z. B. Tests): Englisch
    def _(text):
        return text
