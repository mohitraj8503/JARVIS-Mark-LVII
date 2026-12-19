
"""Screen-verified WhatsApp desktop transport.
Never sends to an unverified chat.
"""

import re


def _normalise(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


class WhatsAppDesktop:

    def __init__(self, screenview, screenact):
        self.view = screenview
        self.act = screenact

    def send_message_to(self, receiver, message):
        try:
            # Validate receiver and message first.
            receiver = str(receiver or "").strip()
            message = str(message or "").strip()

            if not receiver:
                return False, "Receiver name is required."

            if not message:
                return False, "Message cannot be empty."

            # Check whether screen control is available.
            ok, reason = self.act.available()

            if not ok:
                return False, f"Screen control unavailable: {reason}"

            # Focus WhatsApp.
            focused = self.act.focus_app("WhatsApp")

            if not focused.ok:
                return False, "Could not focus WhatsApp: " + focused.error

            # Read the WhatsApp screen.
            view = self.view.wait_stable(timeout_s=5)

            if view.degraded:
                return False, "WhatsApp screen could not be read safely."

            visible = " ".join(
                [view.title] +
                [f"{e.name} {e.value}" for e in view.elements]
            )

            # Verify that the correct receiver is visible.
            if _normalise(receiver) not in _normalise(visible):
                return False, f"Could not verify WhatsApp chat for {receiver}."

            # Find the message input box.
            composer = None

            for element in view.elements:
                label = _normalise(f"{element.name} {element.value}")
                role = _normalise(element.role)

                if (
                    element.interactable
                    and (
                        "message" in label
                        or "textbox" in role
                        or "textfield" in role
                        or "entry" in role
                    )
                ):
                    composer = element
                    break

            if composer is None:
                return False, "Could not identify the WhatsApp message box."

            # Type the message.
            typed = self.act.type_text(message, target=composer)

            if not typed.ok:
                return False, "Could not type the message: " + typed.error

            # Verify that the message appears in the composer.
            check = self.view.look()

            if not check.contains_text(message):
                return False, "Message text could not be verified in the composer."

            # Find the Send button.
            send_button = None

            for element in check.elements:
                if (
                    element.interactable
                    and _normalise(element.role) == "button"
                    and _normalise(element.name) == "send"
                ):
                    send_button = element
                    break

            if send_button is None:
                return False, "Send button not found; message was not submitted."

            # Click Send.
            clicked = self.act.click(send_button)

            if not clicked.ok:
                return False, "Send button click failed: " + clicked.error

            # Verify the message after sending.
            after = self.view.wait_stable(timeout_s=4)

            if not after.contains_text(message):
                return False, "Message submission could not be verified."

            remaining = after.by_id(composer.eid)

            if remaining and str(remaining.value or "").strip():
                return False, "Message remains in the composer; submission is unverified."

            return True, "Message appeared in the verified WhatsApp conversation."

        except Exception as exc:
            return False, f"WhatsApp desktop driver error: {exc}"


def get():
    try:
        from core import screenact, screenview

        ok, reason = screenact.available()

        if not ok:
            return None, reason

        return WhatsAppDesktop(screenview, screenact), ""

    except Exception as exc:
        return None, str(exc)
