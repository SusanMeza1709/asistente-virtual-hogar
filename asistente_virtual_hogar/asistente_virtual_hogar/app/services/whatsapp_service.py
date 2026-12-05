import base64
import os
import json
import urllib.parse
import urllib.request


class WhatsAppService:
    @staticmethod
    def _normalize_phone(phone: str) -> str:
        digits = "".join(ch for ch in str(phone or "") if ch.isdigit())
        if not digits:
            return ""
        # Assume Peru if local mobile number is provided (9 digits)
        if len(digits) == 9 and digits.startswith("9"):
            digits = "51" + digits
        return digits

    @staticmethod
    def can_send_automatically() -> bool:
        return all(
            os.getenv(var, "").strip()
            for var in ("META_WHATSAPP_ACCESS_TOKEN", "META_WHATSAPP_PHONE_NUMBER_ID")
        )

    @staticmethod
    def send_message(message: str, to_number: str, media_url: str | None = None) -> tuple[bool, str]:
        token = os.getenv("META_WHATSAPP_ACCESS_TOKEN", "").strip()
        phone_number_id = os.getenv("META_WHATSAPP_PHONE_NUMBER_ID", "").strip()
        api_version = os.getenv("META_WHATSAPP_API_VERSION", "v23.0").strip().strip("/")

        if not token or not phone_number_id:
            return (
                False,
                "Faltan credenciales de Meta (META_WHATSAPP_ACCESS_TOKEN y META_WHATSAPP_PHONE_NUMBER_ID). Configúralas en Render -> Environment.",
            )

        recipient = WhatsAppService._normalize_phone(to_number)
        if not recipient:
            return False, "No pude interpretar el número de destino para WhatsApp."

        url = f"https://graph.facebook.com/{api_version}/{phone_number_id}/messages"

        if media_url:
            payload = {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": recipient,
                "type": "document",
                "document": {
                    "link": media_url,
                    "filename": "reporte.pdf",
                    "caption": message,
                },
            }
        else:
            payload = {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": recipient,
                "type": "text",
                "text": {"preview_url": False, "body": message},
            }

        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(url, data=body, method="POST")
        request.add_header("Authorization", f"Bearer {token}")
        request.add_header("Content-Type", "application/json")

        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                if 200 <= response.status < 300:
                    return True, "Mensaje enviado por WhatsApp con Meta."
                return False, f"Meta respondió con estado {response.status}."
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            return False, f"Meta rechazó el envío: {detail[:300]}"
        except Exception as exc:
            return False, f"No se pudo enviar por WhatsApp con Meta: {exc}"
