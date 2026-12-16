"""ports.Messenger: WhatsApp to the user's own phone through the free CallMeBot API (docs/research.md)."""
import re
import urllib.parse
import urllib.request

from ..domain.policy import whatsapp_accepted

API_URL = "https://api.callmebot.com/whatsapp.php"
TIMEOUT_SECONDS = 20
MAX_INFO = 200


class CallMeBotMessenger:
    def __init__(self, urlopen=urllib.request.urlopen):
        self.urlopen = urlopen

    def send(self, text, phone, apikey):
        phone, apikey = (phone or "").strip(), (apikey or "").strip()
        if not phone or not apikey:
            return False, "phone number or API key missing"
        url = API_URL + "?" + urllib.parse.urlencode({"phone": phone, "text": text, "apikey": apikey})
        try:
            with self.urlopen(url, timeout=TIMEOUT_SECONDS) as response:
                body = response.read().decode("utf-8", "replace")
        except Exception as error:  # no network, DNS, timeout, HTTP error
            return False, f"request failed: {_without_key(str(error), apikey)}"
        info = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body)).strip()[:MAX_INFO]
        return whatsapp_accepted(body), _without_key(info, apikey)


def _without_key(text, apikey):
    """Error texts may contain the URL; the API key must never be shown or logged."""
    return text.replace(apikey, "***") if apikey else text
