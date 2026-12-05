"""Typed application failures independent of HTTP."""


class ApplicationError(Exception):
    """A public-safe error code/message and optional field errors.

    Args:
        code: Stable machine-readable failure category.
        message: Public explanation without secrets.
        fields: Optional field-specific correction messages.
    """

    def __init__(
        self,
        code: str,
        message: str,
        fields: dict[str, str] | None = None,
        retry_after: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.fields = fields
        self.retry_after = retry_after
