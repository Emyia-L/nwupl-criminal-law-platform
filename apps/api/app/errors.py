"""Safe application errors shared by HTTP, services and streaming readers."""


class ApiFailure(Exception):
    def __init__(self, code, status, message):
        self.code, self.status, self.message = code, status, message
        super().__init__(code)
