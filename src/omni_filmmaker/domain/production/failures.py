"""Allowlisted production failure explanations safe to show to project owners."""

FAILURE_MESSAGES = {
    "provider_video_input_failed": "Google could not process the uploaded previous video clip. The next video-generation request was not submitted. Wait for recovery, then retry or clear the failed attempt.",
    "provider_image_input_failed": "Google could not process the uploaded reference image. The next video-generation request was not submitted. Try replacing the reference image before starting again.",
    "provider_children_blocked": "Google blocked the video input because it detected photorealistic children. The input may be the reference image or a previous generated clip. Retrying the same inputs may fail again. Use Edit video inputs to choose a different reference, or send feedback to Google if this detection is incorrect.",
    "provider_content_blocked": "Google blocked the video input under its content policy. Use Edit video inputs to review the reference image and description before creating another video. Retrying the same inputs may fail again.",
    "provider_request_rejected": "Google rejected the video request as invalid. No video was created by this request. The request configuration needs to be checked before retrying.",
    "provider_auth_rejected": "Google rejected the generation credentials or permissions. Check the server's Google API configuration before retrying.",
}


class GenerationRejected(ValueError):
    """Carry an allowlisted code for a conclusively rejected provider request.

    Args:
        code: Public failure code present in FAILURE_MESSAGES.
    """

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(FAILURE_MESSAGES[code])


class OutputUnavailable(RuntimeError):
    """The output of a paid, completed interaction is provably unrecoverable.

    Raised only when the provider marked its delivery file failed and the
    stored interaction definitively holds no video bytes. Ambiguous download
    failures never use this class, because only a proven loss may authorize a
    replacement generation.
    """
