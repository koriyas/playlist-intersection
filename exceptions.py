class AppError(Exception):
    """Base application error."""


class AuthenticationError(AppError):
    """Authentication failed."""


class InvalidPlaylistUrlError(AppError):
    """Playlist URL is invalid."""


class PlaylistAccessError(AppError):
    """Playlist is not accessible."""


class EmptyPlaylistError(AppError):
    """Playlist contains no tracks."""


class PlaylistCreationError(AppError):
    """Playlist creation or update failed."""


class NetworkError(AppError):
    """API or network error."""


class ReportError(AppError):
    """Report generation failed."""
