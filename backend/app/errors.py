"""An error the user can act on. main.py turns it into `{"detail": message}`."""


class Refused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message
